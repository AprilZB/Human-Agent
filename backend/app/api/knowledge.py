from flask import Blueprint, jsonify, request, Response
from sqlalchemy import or_
from app.core.database import SessionLocal
from app.models.knowledge import BizAiChatSession, BizAiChatMessage, BizKnowledgeDoc, BizKnowledgeAsset
from app.services.knowledge_service import (
    KB_ROOT,
    CATEGORY_META,
    ensure_knowledge_tables_and_seed,
    archive_session_to_knowledge,
    save_knowledge_document,
    move_archive_document,
    refresh_index_json,
    upload_knowledge_asset,
)
from app.services.kb_infra_service import read_asset_bytes, delete_kb_file_from_minio

knowledge_bp = Blueprint("knowledge", __name__)


def _req_user_id() -> str:
    return (
        request.args.get("user_id")
        or (request.json.get("user_id") if request.is_json and isinstance(request.json, dict) else None)
        or request.headers.get("X-User-Id")
        or ""
    ).strip()


@knowledge_bp.route("/sessions", methods=["GET"])
def list_user_sessions():
    """严格按登录员工 user_id 返回本人历史 AI 对话会话"""
    db = SessionLocal()
    try:
        ensure_knowledge_tables_and_seed(db)
        user_id = _req_user_id()
        if not user_id:
            return jsonify({"sessions": []})

        rows = (
            db.query(BizAiChatSession)
            .filter(BizAiChatSession.user_id == user_id)
            .order_by(BizAiChatSession.updated_at.desc(), BizAiChatSession.id.desc())
            .limit(40)
            .all()
        )
        return jsonify({
            "user_id": user_id,
            "sessions": [
                {
                    "session_uid": s.session_uid,
                    "user_id": s.user_id,
                    "user_name": s.user_name,
                    "workshop_code": s.workshop_code,
                    "title": s.title,
                    "model_used": s.model_used,
                    "message_count": s.message_count,
                    "file_path": s.file_path,
                    "is_archived": bool(s.is_archived),
                    "updated_at": s.updated_at.strftime("%Y-%m-%d %H:%M:%S") if s.updated_at else "",
                }
                for s in rows
            ],
        })
    finally:
        db.close()


@knowledge_bp.route("/sessions/<session_uid>", methods=["GET"])
def get_user_session_detail(session_uid):
    """获取本人某次 AI 会话的完整消息记录（禁止越权读取他人对话）"""
    db = SessionLocal()
    try:
        ensure_knowledge_tables_and_seed(db)
        user_id = _req_user_id()
        if not user_id:
            return jsonify({"error": "缺少用户标识 user_id"}), 400

        sess = db.query(BizAiChatSession).filter_by(session_uid=session_uid, user_id=user_id).first()
        if not sess:
            return jsonify({"error": "对话记录不存在或无权查看其他人员对话"}), 404

        msgs = (
            db.query(BizAiChatMessage)
            .filter_by(session_uid=session_uid, user_id=user_id)
            .order_by(BizAiChatMessage.id.asc())
            .all()
        )
        return jsonify({
            "session": {
                "session_uid": sess.session_uid,
                "user_id": sess.user_id,
                "user_name": sess.user_name,
                "title": sess.title,
                "model_used": sess.model_used,
                "file_path": sess.file_path,
                "is_archived": bool(sess.is_archived),
            },
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "source": m.source,
                    "model_used": m.model_used,
                    "created_at": m.created_at.strftime("%Y-%m-%d %H:%M:%S") if m.created_at else "",
                }
                for m in msgs
            ],
        })
    finally:
        db.close()


@knowledge_bp.route("/sessions/<session_uid>/archive", methods=["POST"])
def archive_user_session(session_uid):
    """将本人对话记录沉淀归档到知识库指定分类目录"""
    db = SessionLocal()
    try:
        data = request.json or {}
        user_id = (data.get("user_id") or request.headers.get("X-User-Id") or "").strip()
        if not user_id:
            return jsonify({"error": "缺少用户标识 user_id"}), 400

        res = archive_session_to_knowledge(
            db,
            session_uid=session_uid,
            user_id=user_id,
            target_category=data.get("target_category", "ARCHIVE"),
            title=data.get("title"),
            tags=data.get("tags"),
        )
        return jsonify({"message": "对话已归档至知识库目录", "doc": res})
    except ValueError as e:
        return jsonify({"error": str(e)}), 403
    finally:
        db.close()


@knowledge_bp.route("/sessions/<session_uid>", methods=["DELETE"])
def delete_user_session(session_uid):
    db = SessionLocal()
    try:
        ensure_knowledge_tables_and_seed(db)
        user_id = _req_user_id()
        if not user_id:
            return jsonify({"error": "缺少用户标识 user_id"}), 400
        sess = db.query(BizAiChatSession).filter_by(session_uid=session_uid, user_id=user_id).first()
        if not sess:
            return jsonify({"error": "记录不存在或无权删除"}), 404

        db.query(BizAiChatMessage).filter_by(session_uid=session_uid, user_id=user_id).delete()
        priv_doc = db.query(BizKnowledgeDoc).filter_by(doc_uid=f"KB-{session_uid}", owner_user_id=user_id).first()
        if priv_doc:
            fpath = KB_ROOT / priv_doc.file_path
            if fpath.exists():
                try:
                    fpath.unlink()
                except Exception:
                    pass
            delete_kb_file_from_minio(db, priv_doc.file_path)
            db.delete(priv_doc)
        db.delete(sess)
        db.commit()
        refresh_index_json(db)
        return jsonify({"message": "已删除本人对话记录"})
    finally:
        db.close()


@knowledge_bp.route("/docs", methods=["GET"])
def list_knowledge_docs():
    """浏览企业知识库目录：AI_CHAT 严格按当前 user_id 隔离过滤，其余分类共享可见"""
    db = SessionLocal()
    try:
        ensure_knowledge_tables_and_seed(db)
        user_id = _req_user_id()
        category = (request.args.get("category") or "ALL").strip()
        keyword = (request.args.get("keyword") or "").strip()

        q = db.query(BizKnowledgeDoc)
        # 严格前后台隔离：任何情况下 AI_CHAT 文档仅限本人查看
        if category == "AI_CHAT":
            if not user_id:
                return jsonify({"kb_root": str(KB_ROOT), "categories": [], "docs": []})
            q = q.filter(BizKnowledgeDoc.category == "AI_CHAT", BizKnowledgeDoc.owner_user_id == user_id)
        elif category in CATEGORY_META:
            q = q.filter(BizKnowledgeDoc.category == category)
        else:
            # ALL: 共享分类 + 仅当前用户自己的 AI_CHAT
            if user_id:
                q = q.filter(
                    or_(
                        BizKnowledgeDoc.category != "AI_CHAT",
                        BizKnowledgeDoc.owner_user_id == user_id,
                    )
                )
            else:
                q = q.filter(BizKnowledgeDoc.category != "AI_CHAT")

        if keyword:
            like = f"%{keyword}%"
            q = q.filter(
                or_(
                    BizKnowledgeDoc.title.like(like),
                    BizKnowledgeDoc.summary.like(like),
                    BizKnowledgeDoc.content_md.like(like),
                )
            )

        page = max(1, int(request.args.get("page", 1)))
        page_size = min(100, max(5, int(request.args.get("page_size", 20))))
        total = q.count()
        docs = (
            q.order_by(BizKnowledgeDoc.updated_at.desc(), BizKnowledgeDoc.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        # 统计各分类文档数量（AI_CHAT 只统计当前用户自己的）
        categories = []
        for key, meta in CATEGORY_META.items():
            cq = db.query(BizKnowledgeDoc).filter(BizKnowledgeDoc.category == key)
            if key == "AI_CHAT":
                cq = cq.filter(BizKnowledgeDoc.owner_user_id == user_id) if user_id else cq.filter(BizKnowledgeDoc.id == -1)
            categories.append({
                "key": key,
                "dir": meta["dir"],
                "label": meta["label"],
                "desc": meta["desc"],
                "count": cq.count(),
            })

        return jsonify({
            "kb_root": str(KB_ROOT),
            "user_id": user_id,
            "total": total,
            "page": page,
            "page_size": page_size,
            "categories": categories,
            "docs": [
                {
                    "doc_uid": d.doc_uid,
                    "title": d.title,
                    "category": d.category,
                    "category_label": CATEGORY_META.get(d.category, {}).get("label", d.category),
                    "category_dir": d.category_dir,
                    "owner_user_id": d.owner_user_id,
                    "owner_user_name": d.owner_user_name,
                    "tags": d.tags or [],
                    "summary": d.summary or "",
                    "file_path": d.file_path,
                    "status": d.status,
                    "updated_at": d.updated_at.strftime("%Y-%m-%d %H:%M:%S") if d.updated_at else "",
                }
                for d in docs
            ],
        })
    finally:
        db.close()


@knowledge_bp.route("/docs/<doc_uid>", methods=["GET"])
def get_knowledge_doc_detail(doc_uid):
    """按需加载单篇知识文档正文（10万级列表不回传正文，点击后再懒加载）"""
    db = SessionLocal()
    try:
        ensure_knowledge_tables_and_seed(db)
        user_id = _req_user_id()
        doc = db.query(BizKnowledgeDoc).filter_by(doc_uid=doc_uid).first()
        if not doc:
            return jsonify({"error": "知识文档不存在"}), 404
        if doc.category == "AI_CHAT" and doc.owner_user_id and doc.owner_user_id != user_id:
            return jsonify({"error": "无权查看其他人员的私人对话记录"}), 403

        return jsonify({
            "doc_uid": doc.doc_uid,
            "title": doc.title,
            "category": doc.category,
            "category_label": CATEGORY_META.get(doc.category, {}).get("label", doc.category),
            "category_dir": doc.category_dir,
            "owner_user_id": doc.owner_user_id,
            "owner_user_name": doc.owner_user_name,
            "tags": doc.tags or [],
            "summary": doc.summary or "",
            "content_md": doc.content_md,
            "file_path": doc.file_path,
            "status": doc.status,
            "updated_at": doc.updated_at.strftime("%Y-%m-%d %H:%M:%S") if doc.updated_at else "",
        })
    finally:
        db.close()


@knowledge_bp.route("/assets/upload", methods=["POST"])
def upload_asset():
    """上传知识图片或PDF：存 MinIO(或本地分桶回退) + 自动调用 10.11.100.238:8081/ocr 识别文本"""
    db = SessionLocal()
    try:
        if "file" not in request.files:
            return jsonify({"error": "缺少上传文件 file"}), 400
        f = request.files["file"]
        raw = f.read()
        if not raw:
            return jsonify({"error": "上传文件内容为空"}), 400

        caption = (request.form.get("caption") or f.filename or "现场知识配图").strip()
        user_id = (request.form.get("user_id") or request.headers.get("X-User-Id") or "").strip() or None
        doc_uid = (request.form.get("doc_uid") or "").strip() or None
        run_ocr = str(request.form.get("run_ocr", "true")).lower() != "false"

        res = upload_knowledge_asset(
            db,
            file_bytes=raw,
            filename=f.filename or "upload.png",
            mime_type=f.mimetype or "image/png",
            caption=caption,
            owner_user_id=user_id,
            doc_uid=doc_uid,
            run_ocr=run_ocr,
        )
        return jsonify({"message": "附件上传成功", "asset": res})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


@knowledge_bp.route("/assets/<asset_uid>", methods=["GET"])
def serve_asset(asset_uid):
    """统一代理输出知识库图片/附件（屏蔽底层 MinIO 或本地分桶差异）"""
    db = SessionLocal()
    try:
        ensure_knowledge_tables_and_seed(db)
        asset = db.query(BizKnowledgeAsset).filter_by(asset_uid=asset_uid).first()
        if not asset:
            return jsonify({"error": "附件不存在"}), 404
        raw = read_asset_bytes(db, asset.storage_type, asset.object_key)
        if raw is None:
            return jsonify({"error": "附件实体文件缺失"}), 404
        return Response(
            raw,
            mimetype=asset.mime_type or "application/octet-stream",
            headers={"Cache-Control": "public, max-age=86400"},
        )
    finally:
        db.close()


@knowledge_bp.route("/docs", methods=["POST"])
def create_or_update_doc():
    db = SessionLocal()
    try:
        data = request.json or {}
        title = (data.get("title") or "").strip()
        content_md = (data.get("content_md") or "").strip()
        if not title or not content_md:
            return jsonify({"error": "知识标题与正文内容不能为空"}), 400

        res = save_knowledge_document(
            db,
            title=title,
            category=data.get("category", "STATION_SKILL"),
            content_md=content_md,
            tags=data.get("tags"),
            summary=data.get("summary"),
            owner_user_id=data.get("user_id") or request.headers.get("X-User-Id"),
            owner_user_name=data.get("user_name"),
            doc_uid=data.get("doc_uid"),
        )
        return jsonify({"message": "知识文档已保存并同步归档至本地目录", "doc": res})
    finally:
        db.close()


@knowledge_bp.route("/docs/<doc_uid>/archive", methods=["POST"])
def archive_or_move_doc(doc_uid):
    db = SessionLocal()
    try:
        data = request.json or {}
        user_id = (data.get("user_id") or request.headers.get("X-User-Id") or "").strip()
        res = move_archive_document(
            db,
            doc_uid=doc_uid,
            target_category=data.get("target_category", "ARCHIVE"),
            current_user_id=user_id,
        )
        return jsonify({"message": "知识文件已归档整理并同步更新目录", "doc": res})
    except ValueError as e:
        return jsonify({"error": str(e)}), 403
    finally:
        db.close()


@knowledge_bp.route("/organize", methods=["POST"])
def organize_kb():
    db = SessionLocal()
    try:
        ensure_knowledge_tables_and_seed(db)
        idx = refresh_index_json(db)
        return jsonify({"message": "知识库目录及 index.json 索引整理完成", "index": idx})
    finally:
        db.close()
