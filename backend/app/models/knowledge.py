from sqlalchemy import Column, Integer, String, Text, Boolean, TIMESTAMP, JSON, text
from app.core.database import Base


class BizAiChatSession(Base):
    __tablename__ = "biz_ai_chat_session"

    id = Column(Integer, primary_key=True, index=True)
    session_uid = Column(String(64), unique=True, index=True, nullable=False)
    user_id = Column(String(64), index=True, nullable=False)
    user_name = Column(String(100), nullable=False)
    user_role = Column(String(50), default="TEAM_LEADER")
    workshop_code = Column(String(64), default="中包车间")
    title = Column(String(200), default="新建业务问答")
    model_used = Column(String(80), default="qwen2.5-14b")
    message_count = Column(Integer, default=0)
    file_path = Column(String(350), nullable=True)
    is_archived = Column(Boolean, default=False)
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"))


class BizAiChatMessage(Base):
    __tablename__ = "biz_ai_chat_message"

    id = Column(Integer, primary_key=True, index=True)
    session_uid = Column(String(64), index=True, nullable=False)
    user_id = Column(String(64), index=True, nullable=False)
    role = Column(String(20), nullable=False)  # 'user' | 'assistant'
    content = Column(Text, nullable=False)
    source = Column(String(120), nullable=True)
    model_used = Column(String(80), nullable=True)
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))


class BizKnowledgeDoc(Base):
    __tablename__ = "biz_knowledge_doc"

    id = Column(Integer, primary_key=True, index=True)
    doc_uid = Column(String(64), unique=True, index=True, nullable=False)
    title = Column(String(200), nullable=False)
    category = Column(String(50), index=True, nullable=False)  # AI_CHAT | STATION_SKILL | DEFECT_SOLUTION | EQUIPMENT_MAINT | ARCHIVE
    category_dir = Column(String(100), nullable=False)
    owner_user_id = Column(String(64), index=True, nullable=True)
    owner_user_name = Column(String(100), nullable=True)
    source_session_uid = Column(String(64), nullable=True)
    tags = Column(JSON, nullable=True)
    summary = Column(String(500), nullable=True)
    content_md = Column(Text, nullable=False)
    file_path = Column(String(350), nullable=False)
    status = Column(String(30), default="ACTIVE")  # ACTIVE | ARCHIVED
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"))


class BizKnowledgeAsset(Base):
    __tablename__ = "biz_knowledge_asset"

    id = Column(Integer, primary_key=True, index=True)
    asset_uid = Column(String(64), unique=True, index=True, nullable=False)
    doc_uid = Column(String(64), index=True, nullable=True)
    file_name = Column(String(200), nullable=False)
    mime_type = Column(String(100), default="image/png")
    storage_type = Column(String(20), default="LOCAL")  # MINIO | LOCAL
    object_key = Column(String(350), nullable=False)
    caption = Column(String(300), nullable=True)
    ocr_text = Column(Text, nullable=True)
    owner_user_id = Column(String(64), index=True, nullable=True)
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))
