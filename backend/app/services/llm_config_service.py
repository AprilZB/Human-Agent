import os
import time
import httpx
from typing import Dict, Any, Optional
from app.core.database import SessionLocal
from app.models.system import SysConfig

LLM_PRESETS: Dict[str, Dict[str, str]] = {
    "qwen2.5-14b": {
        "key": "qwen2.5-14b",
        "label": "Qwen2.5-14B-Instruct-AWQ (默认推荐 · 8001端口)",
        "api_base": "http://10.11.68.243:8001/v1",
        "model_name": "qwen2.5-14b",
        "description": "10.11.68.243:8001，8K上下文，推理速度快，适合日常生产问答与智能派工推荐"
    },
    "gemma4-31b": {
        "key": "gemma4-31b",
        "label": "Gemma4-31B-it-AWQ (高精度推理 · 8002端口)",
        "api_base": "http://10.11.68.243:8002/v1",
        "model_name": "gemma4-31b",
        "description": "10.11.68.243:8002，8K上下文，参数规模更大，适合复杂工艺根因分析与经营建议"
    },
}

DEFAULT_PROFILE = "qwen2.5-14b"
DEFAULT_API_BASE = "http://10.11.68.243:8001/v1"
DEFAULT_MODEL_NAME = "qwen2.5-14b"

LEGACY_BROKEN_BASES = {"http://localhost:8000/v1", "http://127.0.0.1:8000/v1", ""}
LEGACY_BROKEN_MODELS = {"qwen2.5-14b-awq", ""}


def _upsert_config(db, key: str, value: str, description: str) -> None:
    row = db.query(SysConfig).filter(SysConfig.config_key == key).first()
    if row:
        row.config_value = str(value)
        if not row.description:
            row.description = description
    else:
        db.add(SysConfig(config_key=key, config_value=str(value), description=description))


def ensure_llm_config_defaults(db) -> None:
    """确保 SysConfig 中存在可用的默认 vLLM(14B) 配置，并自动迁移旧的 localhost:8000 失效默认值"""
    changed = False

    env_base = os.getenv("VLLM_API_BASE", "").strip()
    env_model = os.getenv("VLLM_MODEL_NAME", "").strip()
    init_base = DEFAULT_API_BASE if env_base in LEGACY_BROKEN_BASES else env_base
    init_model = DEFAULT_MODEL_NAME if env_model in LEGACY_BROKEN_MODELS else env_model
    init_profile = init_model if init_model in LLM_PRESETS else DEFAULT_PROFILE

    profile_row = db.query(SysConfig).filter(SysConfig.config_key == "LLM_ACTIVE_PROFILE").first()
    base_row = db.query(SysConfig).filter(SysConfig.config_key == "VLLM_API_BASE").first()
    model_row = db.query(SysConfig).filter(SysConfig.config_key == "VLLM_MODEL_NAME").first()

    if not profile_row:
        db.add(SysConfig(config_key="LLM_ACTIVE_PROFILE", config_value=init_profile, description="当前后台启用的vLLM大模型档位"))
        changed = True
    if not base_row:
        db.add(SysConfig(config_key="VLLM_API_BASE", config_value=init_base, description="vLLM 服务 API Base 地址"))
        changed = True
    elif base_row.config_value in LEGACY_BROKEN_BASES:
        base_row.config_value = DEFAULT_API_BASE
        changed = True

    if not model_row:
        db.add(SysConfig(config_key="VLLM_MODEL_NAME", config_value=init_model, description="当前使用的 vLLM 模型 ID"))
        changed = True
    elif model_row.config_value in LEGACY_BROKEN_MODELS:
        model_row.config_value = DEFAULT_MODEL_NAME
        changed = True

    if changed:
        db.commit()


def get_active_llm_config(db=None) -> Dict[str, Any]:
    """实时读取后台启用的 vLLM 配置（默认 14B @ 10.11.68.243:8001）"""
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        ensure_llm_config_defaults(db)
        rows = db.query(SysConfig).filter(
            SysConfig.config_key.in_(["LLM_ACTIVE_PROFILE", "VLLM_API_BASE", "VLLM_MODEL_NAME"])
        ).all()
        cfg_map = {r.config_key: (r.config_value or "").strip() for r in rows}

        api_base = (cfg_map.get("VLLM_API_BASE") or os.getenv("VLLM_API_BASE") or DEFAULT_API_BASE).rstrip("/")
        model_name = cfg_map.get("VLLM_MODEL_NAME") or os.getenv("VLLM_MODEL_NAME") or DEFAULT_MODEL_NAME
        active_profile = cfg_map.get("LLM_ACTIVE_PROFILE") or DEFAULT_PROFILE

        if api_base in LEGACY_BROKEN_BASES:
            api_base = DEFAULT_API_BASE
        if model_name in LEGACY_BROKEN_MODELS:
            model_name = DEFAULT_MODEL_NAME

        return {
            "active_profile": active_profile,
            "api_base": api_base,
            "model_name": model_name,
            "presets": list(LLM_PRESETS.values()),
        }
    finally:
        if own_session:
            db.close()


def save_llm_config(
    db,
    active_profile: Optional[str] = None,
    api_base: Optional[str] = None,
    model_name: Optional[str] = None,
) -> Dict[str, Any]:
    """后台保存 vLLM 大模型切换配置"""
    profile_key = (active_profile or "").strip() or DEFAULT_PROFILE
    if profile_key in LLM_PRESETS and not api_base and not model_name:
        preset = LLM_PRESETS[profile_key]
        final_base = preset["api_base"]
        final_model = preset["model_name"]
    else:
        preset = LLM_PRESETS.get(profile_key, {})
        final_base = (api_base or preset.get("api_base") or DEFAULT_API_BASE).strip().rstrip("/")
        final_model = (model_name or preset.get("model_name") or DEFAULT_MODEL_NAME).strip()

    _upsert_config(db, "LLM_ACTIVE_PROFILE", profile_key, "当前后台启用的vLLM大模型档位")
    _upsert_config(db, "VLLM_API_BASE", final_base, "vLLM 服务 API Base 地址")
    _upsert_config(db, "VLLM_MODEL_NAME", final_model, "当前使用的 vLLM 模型 ID")
    db.commit()
    return get_active_llm_config(db)


def test_llm_connection(api_base: str, model_name: str) -> Dict[str, Any]:
    """直连测试指定 vLLM 模型接口与对话生成可用性（动态应用 CONN_TEST 提示词并记录运行日志）"""
    base = (api_base or "").strip().rstrip("/")
    model = (model_name or "").strip()
    if not base or not model:
        return {"success": False, "error": "缺少 API Base 或模型 ID"}

    from app.services.llm_prompt_service import get_prompt_runtime_config, record_prompt_run

    p_cfg = get_prompt_runtime_config("CONN_TEST")
    sys_prompt = p_cfg["system_prompt"]
    usr_prompt = p_cfg["user_prompt_template"] or "请简短回复：连接测试正常。"
    temp = float(p_cfg["temperature"])
    max_tok = int(p_cfg["max_tokens"])
    timeout_s = float(p_cfg["timeout_sec"])

    t0 = time.time()
    try:
        with httpx.Client(timeout=timeout_s, trust_env=False) as client:
            models_resp = client.get(f"{base}/models")
            if models_resp.status_code != 200:
                lat = int((time.time() - t0) * 1000)
                record_prompt_run(
                    prompt_code="CONN_TEST",
                    version_no=p_cfg["version_no"],
                    model_name=model,
                    api_base=base,
                    status="ERROR",
                    latency_ms=lat,
                    rendered_system_prompt=sys_prompt,
                    rendered_user_prompt=usr_prompt,
                    parsed_summary=f"/models 返回状态码 {models_resp.status_code}",
                    biz_ref=f"连通测试 ({model})",
                    temperature=temp,
                    max_tokens=max_tok,
                )
                return {
                    "success": False,
                    "latency_ms": lat,
                    "error": f"/models 返回状态码 {models_resp.status_code}",
                }
            models_data = models_resp.json().get("data") or []
            available_ids = [m.get("id") for m in models_data if isinstance(m, dict)]

            msgs = []
            if sys_prompt:
                msgs.append({"role": "system", "content": sys_prompt})
            msgs.append({"role": "user", "content": usr_prompt})

            chat_resp = client.post(
                f"{base}/chat/completions",
                json={
                    "model": model,
                    "messages": msgs,
                    "temperature": temp,
                    "max_tokens": max_tok,
                },
            )
            latency_ms = int((time.time() - t0) * 1000)
            if chat_resp.status_code != 200:
                record_prompt_run(
                    prompt_code="CONN_TEST",
                    version_no=p_cfg["version_no"],
                    model_name=model,
                    api_base=base,
                    status="ERROR",
                    latency_ms=latency_ms,
                    rendered_system_prompt=sys_prompt,
                    rendered_user_prompt=usr_prompt,
                    raw_output=chat_resp.text[:300],
                    parsed_summary=f"/chat/completions 返回状态码 {chat_resp.status_code}",
                    biz_ref=f"连通测试 ({model})",
                    temperature=temp,
                    max_tokens=max_tok,
                )
                return {
                    "success": False,
                    "latency_ms": latency_ms,
                    "available_models": available_ids,
                    "error": f"/chat/completions 返回状态码 {chat_resp.status_code}: {chat_resp.text[:200]}",
                }
            msg_obj = chat_resp.json()["choices"][0]["message"]
            reply = (msg_obj.get("content") or msg_obj.get("reasoning") or "").strip()
            record_prompt_run(
                prompt_code="CONN_TEST",
                version_no=p_cfg["version_no"],
                model_name=model,
                api_base=base,
                status="SUCCESS",
                latency_ms=latency_ms,
                rendered_system_prompt=sys_prompt,
                rendered_user_prompt=usr_prompt,
                raw_output=reply,
                parsed_summary=f"连通响应成功 ({latency_ms}ms)",
                biz_ref=f"连通测试 ({model})",
                temperature=temp,
                max_tokens=max_tok,
            )
            return {
                "success": True,
                "latency_ms": latency_ms,
                "api_base": base,
                "model_name": model,
                "available_models": available_ids,
                "reply_preview": reply,
            }
    except Exception as e:
        lat = int((time.time() - t0) * 1000)
        record_prompt_run(
            prompt_code="CONN_TEST",
            version_no=p_cfg["version_no"],
            model_name=model,
            api_base=base,
            status="ERROR",
            latency_ms=lat,
            rendered_system_prompt=sys_prompt,
            rendered_user_prompt=usr_prompt,
            parsed_summary=str(e),
            biz_ref=f"连通测试 ({model})",
            temperature=temp,
            max_tokens=max_tok,
        )
        return {
            "success": False,
            "latency_ms": lat,
            "error": str(e),
        }
