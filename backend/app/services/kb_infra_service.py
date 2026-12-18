import base64
import io
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

import httpx
from app.core.database import SessionLocal
from app.models.system import SysConfig

KB_ASSETS_LOCAL_ROOT = Path(__file__).resolve().parents[3] / "knowledge_base" / "assets"

KB_INFRA_DEFAULTS: Dict[str, Tuple[str, str]] = {
    "OCR_ENABLED": ("true", "是否启用内网 PaddleOCR 图文识别"),
    "OCR_SERVICE_URL": ("http://10.11.100.238:8081/ocr", "内网 PaddleOCR 接口地址"),
    "MINIO_ENABLED": ("false", "是否启用 MinIO 对象存储（关闭时自动回退本地分桶存储）"),
    "MINIO_ENDPOINT": ("", "MinIO S3 API 地址，例如 10.11.100.xxx:9000"),
    "MINIO_ACCESS_KEY": ("admin", "MinIO Access Key"),
    "MINIO_SECRET_KEY": ("", "MinIO Secret Key"),
    "MINIO_BUCKET": ("accupath", "MinIO 对象存储桶名称"),
    "MINIO_PREFIX": ("human-agent/knowledge-base", "MinIO 知识库目录前缀（全公司共享桶按系统隔离）"),
    "MINIO_SECURE": ("false", "MinIO 是否启用 HTTPS"),
    "DIFY_RAG_ENABLED": ("false", "是否启用 Dify 知识库 RAG 向量检索"),
    "DIFY_BASE_URL": ("http://10.11.100.155:8082", "内网 Dify 服务地址"),
    "DIFY_DATASET_ID": ("", "Dify 共享业务知识库 Dataset ID"),
    "DIFY_DATASET_API_KEY": ("", "Dify 知识库 Dataset API Key"),
}


def ensure_kb_infra_defaults(db) -> None:
    keys = list(KB_INFRA_DEFAULTS.keys())
    existing = {
        r.config_key: r
        for r in db.query(SysConfig).filter(SysConfig.config_key.in_(keys)).all()
    }
    changed = False
    for k, (val, desc) in KB_INFRA_DEFAULTS.items():
        if k not in existing:
            db.add(SysConfig(config_key=k, config_value=val, description=desc))
            changed = True
    if changed:
        db.commit()


def get_kb_infra_config(db=None) -> Dict[str, str]:
    own = db is None
    if own:
        db = SessionLocal()
    try:
        ensure_kb_infra_defaults(db)
        rows = db.query(SysConfig).filter(SysConfig.config_key.in_(list(KB_INFRA_DEFAULTS.keys()))).all()
        res = {k: v[0] for k, v in KB_INFRA_DEFAULTS.items()}
        for r in rows:
            if r.config_value is not None:
                res[r.config_key] = r.config_value.strip()
        return res
    finally:
        if own:
            db.close()


def save_kb_infra_config(db, payload: Dict[str, Any]) -> Dict[str, str]:
    ensure_kb_infra_defaults(db)
    for k, (_, desc) in KB_INFRA_DEFAULTS.items():
        if k in payload:
            val = str(payload[k] if payload[k] is not None else "").strip()
            row = db.query(SysConfig).filter(SysConfig.config_key == k).first()
            if row:
                row.config_value = val
            else:
                db.add(SysConfig(config_key=k, config_value=val, description=desc))
    db.commit()
    return get_kb_infra_config(db)


def _normalize_prefix(prefix: str) -> str:
    return (prefix or "").replace("\\", "/").strip().strip("/")


def _build_minio_key(cfg: Dict[str, str], sub_path: str) -> str:
    clean_sub = (sub_path or "").replace("\\", "/").lstrip("/")
    prefix = _normalize_prefix(cfg.get("MINIO_PREFIX", ""))
    if prefix and not clean_sub.startswith(f"{prefix}/") and clean_sub != prefix:
        return f"{prefix}/{clean_sub}" if clean_sub else prefix
    return clean_sub


def _build_minio_client(cfg: Dict[str, str]):
    from minio import Minio

    endpoint = (cfg.get("MINIO_ENDPOINT") or "").replace("http://", "").replace("https://", "").strip("/")
    secure = str(cfg.get("MINIO_SECURE", "false")).lower() == "true"
    return Minio(
        endpoint,
        access_key=cfg.get("MINIO_ACCESS_KEY", ""),
        secret_key=cfg.get("MINIO_SECRET_KEY", ""),
        secure=secure,
    )


def upload_asset_bytes(db, object_key: str, data_bytes: bytes, content_type: str = "image/png") -> str:
    """上传附件至 MinIO；若未开启或不可用则无缝回退本地 knowledge_base/assets/ 分桶存储"""
    cfg = get_kb_infra_config(db)
    use_minio = str(cfg.get("MINIO_ENABLED", "false")).lower() == "true" and bool(cfg.get("MINIO_ENDPOINT"))
    if use_minio:
        try:
            client = _build_minio_client(cfg)
            bucket = (cfg.get("MINIO_BUCKET") or "accupath").strip()
            if not client.bucket_exists(bucket):
                client.make_bucket(bucket)
            sub = (object_key or "").replace("\\", "/").lstrip("/")
            prefix = _normalize_prefix(cfg.get("MINIO_PREFIX", ""))
            if not sub.startswith("assets/") and not (prefix and sub.startswith(f"{prefix}/")):
                sub = f"assets/{sub}"
            minio_key = _build_minio_key(cfg, sub)
            client.put_object(
                bucket,
                minio_key,
                io.BytesIO(data_bytes),
                length=len(data_bytes),
                content_type=content_type or "application/octet-stream",
            )
            return "MINIO"
        except Exception as e:
            print(f"[KB-MINIO] Upload failed, falling back to local bucket: {e}")

    local_target = KB_ASSETS_LOCAL_ROOT / object_key
    local_target.parent.mkdir(parents=True, exist_ok=True)
    local_target.write_bytes(data_bytes)
    return "LOCAL"


def read_asset_bytes(db, storage_type: str, object_key: str) -> Optional[bytes]:
    if storage_type == "MINIO":
        cfg = get_kb_infra_config(db)
        try:
            client = _build_minio_client(cfg)
            bucket = (cfg.get("MINIO_BUCKET") or "accupath").strip()
            sub = (object_key or "").replace("\\", "/").lstrip("/")
            prefix = _normalize_prefix(cfg.get("MINIO_PREFIX", ""))
            asset_sub = sub if (sub.startswith("assets/") or (prefix and sub.startswith(f"{prefix}/"))) else f"assets/{sub}"
            primary_key = _build_minio_key(cfg, asset_sub)
            candidate_keys = [primary_key]
            if sub and sub != primary_key:
                candidate_keys.append(sub)
            for key in candidate_keys:
                try:
                    resp = client.get_object(bucket, key)
                    try:
                        return resp.read()
                    finally:
                        resp.close()
                        resp.release_conn()
                except Exception:
                    continue
        except Exception as e:
            print(f"[KB-MINIO] Read failed ({object_key}): {e}")

    local_target = KB_ASSETS_LOCAL_ROOT / object_key
    if local_target.exists():
        return local_target.read_bytes()
    return None


def sync_kb_file_to_minio(
    db,
    rel_path: str,
    data_bytes: bytes,
    content_type: str = "text/markdown; charset=utf-8",
) -> bool:
    """将知识库 Markdown 或 index.json 双写同步至 MinIO（失败仅打日志，不阻断本地主流程）"""
    own = db is None
    if own:
        db = SessionLocal()
    try:
        cfg = get_kb_infra_config(db)
        use_minio = str(cfg.get("MINIO_ENABLED", "false")).lower() == "true" and bool(cfg.get("MINIO_ENDPOINT"))
        if not use_minio:
            return False
        client = _build_minio_client(cfg)
        bucket = (cfg.get("MINIO_BUCKET") or "accupath").strip()
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)
        minio_key = _build_minio_key(cfg, rel_path)
        client.put_object(
            bucket,
            minio_key,
            io.BytesIO(data_bytes),
            length=len(data_bytes),
            content_type=content_type or "application/octet-stream",
        )
        return True
    except Exception as e:
        print(f"[KB-MINIO] Sync file failed ({rel_path}): {e}")
        return False
    finally:
        if own:
            db.close()


def delete_kb_file_from_minio(db, rel_path: str) -> bool:
    """删除 MinIO 中对应的知识库文件（失败仅打日志，不阻断主流程）"""
    own = db is None
    if own:
        db = SessionLocal()
    try:
        cfg = get_kb_infra_config(db)
        use_minio = str(cfg.get("MINIO_ENABLED", "false")).lower() == "true" and bool(cfg.get("MINIO_ENDPOINT"))
        if not use_minio or not rel_path:
            return False
        client = _build_minio_client(cfg)
        bucket = (cfg.get("MINIO_BUCKET") or "accupath").strip()
        minio_key = _build_minio_key(cfg, rel_path)
        client.remove_object(bucket, minio_key)
        return True
    except Exception as e:
        print(f"[KB-MINIO] Delete file failed ({rel_path}): {e}")
        return False
    finally:
        if own:
            db.close()


def run_paddle_ocr(db, file_bytes: bytes, filename: str = "image.png") -> Dict[str, Any]:
    """调用内网 PaddleOCR (10.11.100.238:8081/ocr) 提取图片或 PDF 文字"""
    cfg = get_kb_infra_config(db)
    if str(cfg.get("OCR_ENABLED", "true")).lower() != "true":
        return {"success": False, "text": "", "lines": [], "message": "OCR 未启用"}

    ocr_url = cfg.get("OCR_SERVICE_URL") or "http://10.11.100.238:8081/ocr"
    file_type = 0 if (filename or "").lower().endswith(".pdf") else 1
    b64_data = base64.b64encode(file_bytes).decode("ascii")
    t0 = time.time()
    try:
        with httpx.Client(timeout=25.0, trust_env=False) as client:
            resp = client.post(ocr_url, json={"file": b64_data, "fileType": file_type})
        latency_ms = int((time.time() - t0) * 1000)
        if resp.status_code != 200:
            return {"success": False, "latency_ms": latency_ms, "text": "", "lines": [], "error": f"HTTP {resp.status_code}"}

        data = resp.json()
        lines: List[str] = []
        # 兼容 PaddleX AIStudio 返回格式：result.ocrResults[].prunedResult.rec_texts
        ocr_results = ((data.get("result") or {}).get("ocrResults")) if isinstance(data, dict) else None
        if isinstance(ocr_results, list):
            for page_res in ocr_results:
                pruned = (page_res or {}).get("prunedResult") or {}
                rec_texts = pruned.get("rec_texts") or []
                for t in rec_texts:
                    s = str(t).strip()
                    if s:
                        lines.append(s)
        elif isinstance(data, dict) and isinstance(data.get("rec_texts"), list):
            lines = [str(t).strip() for t in data["rec_texts"] if str(t).strip()]

        return {
            "success": True,
            "latency_ms": latency_ms,
            "lines": lines,
            "text": "\n".join(lines),
        }
    except Exception as e:
        return {"success": False, "latency_ms": int((time.time() - t0) * 1000), "text": "", "lines": [], "error": str(e)}


def sync_doc_to_dify(db, title: str, content_md: str) -> Dict[str, Any]:
    """将共享知识文档同步至 Dify Dataset（绝不同步个人隐私 AI_CHAT）"""
    cfg = get_kb_infra_config(db)
    if str(cfg.get("DIFY_RAG_ENABLED", "false")).lower() != "true":
        return {"synced": False, "reason": "DIFY_RAG_ENABLED=false"}
    base_url = (cfg.get("DIFY_BASE_URL") or "").rstrip("/")
    dataset_id = cfg.get("DIFY_DATASET_ID") or ""
    api_key = cfg.get("DIFY_DATASET_API_KEY") or ""
    if not base_url or not dataset_id or not api_key:
        return {"synced": False, "reason": "缺少 Dify Dataset ID 或 API Key"}

    try:
        with httpx.Client(timeout=15.0, trust_env=False) as client:
            resp = client.post(
                f"{base_url}/v1/datasets/{dataset_id}/document/create_by_text",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "name": title[:120],
                    "text": content_md,
                    "indexing_technique": "high_quality",
                    "process_rule": {"mode": "automatic"},
                },
            )
            if resp.status_code in (200, 201):
                return {"synced": True, "dify_doc_id": (resp.json().get("document") or {}).get("id")}
            return {"synced": False, "reason": f"HTTP {resp.status_code}: {resp.text[:160]}"}
    except Exception as e:
        return {"synced": False, "reason": str(e)}


def retrieve_from_dify(db, query: str, top_k: int = 3) -> List[Dict[str, str]]:
    """调用 Dify Dataset 检索 API 获取 Top-K 语义片段"""
    cfg = get_kb_infra_config(db)
    if str(cfg.get("DIFY_RAG_ENABLED", "false")).lower() != "true":
        return []
    base_url = (cfg.get("DIFY_BASE_URL") or "").rstrip("/")
    dataset_id = cfg.get("DIFY_DATASET_ID") or ""
    api_key = cfg.get("DIFY_DATASET_API_KEY") or ""
    if not base_url or not dataset_id or not api_key:
        return []

    try:
        with httpx.Client(timeout=6.0, trust_env=False) as client:
            resp = client.post(
                f"{base_url}/v1/datasets/{dataset_id}/retrieve",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"query": query, "retrieval_model": {"top_k": top_k}},
            )
            if resp.status_code != 200:
                return []
            records = resp.json().get("records") or []
            hits = []
            for rec in records[:top_k]:
                seg = rec.get("segment") or {}
                doc = seg.get("document") or {}
                content = (seg.get("content") or "").strip()
                if content:
                    hits.append({
                        "title": doc.get("name") or "Dify 知识片段",
                        "category_label": "Dify RAG 向量召回",
                        "snippet": content[:260],
                    })
            return hits
    except Exception:
        return []


def test_kb_infra(service: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    t0 = time.time()
    svc = (service or "").lower()
    if svc == "ocr":
        ocr_url = (payload.get("OCR_SERVICE_URL") or "http://10.11.100.238:8081/ocr").strip()
        health_url = ocr_url.rsplit("/ocr", 1)[0] + "/health"
        try:
            with httpx.Client(timeout=5.0, trust_env=False) as client:
                r = client.get(health_url)
            return {
                "success": r.status_code == 200,
                "latency_ms": int((time.time() - t0) * 1000),
                "message": f"PaddleOCR 健康检查正常 ({health_url})" if r.status_code == 200 else f"HTTP {r.status_code}",
            }
        except Exception as e:
            return {"success": False, "latency_ms": int((time.time() - t0) * 1000), "error": str(e)}

    if svc == "minio":
        endpoint = (payload.get("MINIO_ENDPOINT") or "").strip()
        if not endpoint:
            return {"success": False, "error": "请先填写 MinIO Endpoint（如 10.11.100.244:9000）"}
        try:
            client = _build_minio_client(payload)
            bucket = (payload.get("MINIO_BUCKET") or "accupath").strip()
            prefix = _normalize_prefix(payload.get("MINIO_PREFIX") or "human-agent/knowledge-base")
            exists = client.bucket_exists(bucket)
            if not exists:
                client.make_bucket(bucket)
            prefix_msg = f"（前缀 `{prefix}`）" if prefix else ""
            return {
                "success": True,
                "latency_ms": int((time.time() - t0) * 1000),
                "message": f"MinIO 连通正常，Bucket `{bucket}`{prefix_msg}已就绪",
            }
        except Exception as e:
            return {"success": False, "latency_ms": int((time.time() - t0) * 1000), "error": str(e)}

    if svc == "dify":
        base_url = (payload.get("DIFY_BASE_URL") or "http://10.11.100.155:8082").strip().rstrip("/")
        dataset_id = (payload.get("DIFY_DATASET_ID") or "").strip()
        api_key = (payload.get("DIFY_DATASET_API_KEY") or "").strip()
        try:
            with httpx.Client(timeout=6.0, trust_env=False) as client:
                if dataset_id and api_key:
                    r = client.post(
                        f"{base_url}/v1/datasets/{dataset_id}/retrieve",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json={"query": "测试", "retrieval_model": {"top_k": 1}},
                    )
                    if r.status_code == 200:
                        return {
                            "success": True,
                            "latency_ms": int((time.time() - t0) * 1000),
                            "message": f"Dify 知识库检索接口连通正常 (Dataset: {dataset_id[:8]}...)",
                        }
                    return {
                        "success": False,
                        "latency_ms": int((time.time() - t0) * 1000),
                        "error": f"Dify API 返回 HTTP {r.status_code}: {r.text[:160]}",
                    }
                r = client.get(base_url, follow_redirects=True)
                return {
                    "success": r.status_code == 200,
                    "latency_ms": int((time.time() - t0) * 1000),
                    "message": "Dify 服务在线（填入 Dataset ID 与 API Key 后可启用 RAG 检索）" if r.status_code == 200 else f"HTTP {r.status_code}",
                }
        except Exception as e:
            return {"success": False, "latency_ms": int((time.time() - t0) * 1000), "error": str(e)}

    return {"success": False, "error": f"未知服务类型: {service}"}
