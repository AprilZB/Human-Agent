import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional

from sqlalchemy import or_
from app.core.database import Base, engine
from app.models.knowledge import BizAiChatSession, BizAiChatMessage, BizKnowledgeDoc, BizKnowledgeAsset
from app.services.kb_infra_service import (
    upload_asset_bytes,
    read_asset_bytes,
    run_paddle_ocr,
    sync_doc_to_dify,
    retrieve_from_dify,
    sync_kb_file_to_minio,
    delete_kb_file_from_minio,
)

# 知识库物理根目录：D:\DEV\Human-Agent\knowledge_base
KB_ROOT = Path(__file__).resolve().parents[3] / "knowledge_base"

CATEGORY_META: Dict[str, Dict[str, str]] = {
    "AI_CHAT": {"dir": "01_AI对话记录", "label": "AI 对话记录", "desc": "按提问员工账号隔离保存的甲丁智能体业务问答归档"},
    "STATION_SKILL": {"dir": "02_岗位技能知识", "label": "岗位技能知识", "desc": "工序技能认证、关键岗 SOP、新人上岗与替补要求"},
    "DEFECT_SOLUTION": {"dir": "03_不良操作方案知识", "label": "不良操作方案知识", "desc": "制程不良 TOP 原因分析、拦截方案与现场改善措施"},
    "EQUIPMENT_MAINT": {"dir": "04_设备运维知识", "label": "设备运维知识", "desc": "非IoT设备人工点检规程、保养周期与故障处理指引"},
    "ARCHIVE": {"dir": "05_归档库", "label": "归档整理库", "desc": "已整理归档的历史问答沉淀与专题汇总文档"},
    "ANOMALY_WORKFLOW": {"dir": "06_生产异常流程归档", "label": "生产异常流程归档", "desc": "钉钉《生产异常汇报》审批结案（8D真因分析与长期预防措施）自动归档案例库"},
}

SEED_DOCS = [
    {
        "doc_uid": "KB-SKILL-001",
        "title": "中包装核心工序与双证准入规范",
        "category": "STATION_SKILL",
        "tags": ["中包装", "双证有效", "关键岗", "技能矩阵"],
        "summary": "明确中包装 ZB01~ZB08 工序人员健康证、上岗证双证核验要求与关键岗替补规则。",
        "content_md": """# 中包装核心工序与双证准入规范

## 1. 适用范围
适用于中包车间 **ZB01 热封主岗、ZB02 热封副岗、ZB03 灭菌装箱、ZB04 自动贴标、A11 IPQC质检** 等关键与常规工位。

## 2. 双证核验硬性约束
- 上岗人员必须同时持有有效的 **《健康证》** 与 **《岗位上岗证》**。
- 新员工（入职 30 天内或状态为“待核验”）原则上不得独立担任 `*ZB01`、`*ZB03`、`*A11` 关键岗，必须由班组长安排双证齐全骨干带教。
- 当智能派工检测到“双证待完善”时，系统在「人员岗位关注」面板自动高亮提醒，派工匹配引擎自动降低权重或提示风险。

## 3. 加班与轮岗合规红线
- 单人月累计加班预警线 **30 小时**，合规上限 **36 小时**；接近 30H 的员工禁止继续高负荷连班。
""",
    },
    {
        "doc_uid": "KB-SKILL-002",
        "title": "热封贴标关键岗实操 SOP 要点",
        "category": "STATION_SKILL",
        "tags": ["热封", "自动贴标", "SOP", "新人培训"],
        "summary": "针对 ZB01 热封与 ZB04 自动贴标工位的首件确认、参数点检与防错操作要点。",
        "content_md": """# 热封贴标关键岗实操 SOP 要点

## 1. ZB01 热封主岗
1. 开班前核对热封温度（设定值 ±2℃）、热封压力及传送带速度，填写人工点检台账。
2. 每批首件必须做剥离强度与密封完整性测试，确认无虚封、过热烫伤或气泡。

## 2. ZB04 自动贴标
1. 核对物料代码与标签版本完全一致后方可开机贴标。
2. 巡线重点检查标签偏移、划痕及激光喷码清晰度，发现连续 2 件异常立即停机校正导向轨。
""",
    },
    {
        "doc_uid": "KB-DEFECT-001",
        "title": "连接件与外盒损伤制程不良处置方案",
        "category": "DEFECT_SOLUTION",
        "tags": ["连接件/外盒损伤", "制程不良TOP1", "装盒导向轨"],
        "summary": "针对中包车间制程不良 TOP1（连接件/外盒损伤）的根因排查与现场纠偏方案。",
        "content_md": """# 连接件与外盒损伤制程不良处置方案

## 1. 常见现象与诱因
- **外盒折痕/边角挤压**：自动装盒机导向轨间隙偏窄或推杆同步节拍滞后。
- **连接件磕碰损伤**：灭菌转运框堆叠超高或传送网带过渡挡板磨损。

## 2. 现场处置步骤
1. **立即拦截**：由 IPQC 与 ZB04/ZB05 岗位隔离当前批次可疑品，复检前 15 分钟产出。
2. **工装调校**：联系机修人员调整装盒机导向轨间隙（保留 0.8~1.2mm 裕量）并校准推盒气压。
3. **人员督导**：重点加强新人贴标/装盒工位巡线频次，严禁暴力压盒入箱。
""",
    },
    {
        "doc_uid": "KB-DEFECT-002",
        "title": "外膜微裂纹与热封气泡/温控波动排查指南",
        "category": "DEFECT_SOLUTION",
        "tags": ["外膜微裂纹", "热封气泡", "温控波动", "FPY改善"],
        "summary": "解决包材热封膜微裂纹、热封气泡引起的直通良率 (FPY) 下降问题。",
        "content_md": """# 外膜微裂纹与热封气泡排查指南

## 1. 排查清单
- 检查热封刀表面特氟龙防粘胶带是否破损、积碳或存在局部异物。
- 检查热电偶温控模块读数稳定性（若温度波动 > ±3℃，需人工登记设备故障报修并切换备用线）。
- 核对来料卷膜储存温湿度，避免受潮或低温脆化导致外膜拉伸微裂纹。

## 2. 闭环记录要求
出现异常批次后，班组长需在「人工数据维护 → 不良录入」登记不良数量与根因，同步沉淀至本知识库。
""",
    },
    {
        "doc_uid": "KB-EQUIP-001",
        "title": "非 IoT 设备早班人工点检与保养台账规范",
        "category": "EQUIPMENT_MAINT",
        "tags": ["非IoT设备", "人工点检", "预防性保养", "台账规范"],
        "summary": "规范尚未全量联网的非 IoT 生产设备每日早班点检、报修挂牌与周期保养闭环流程。",
        "content_md": """# 非 IoT 设备早班人工点检与保养台账规范

## 1. 适用设备清单
涵盖电子称重台、激光喷码机、视觉检测仪、工业扫码枪、自动贴标机、中包热封机（EQ-ZB 系列）、灭菌传输窗（EQ-TB 系列）及自动装盒机。

## 2. 班前人工点检要求
1. 每日 **08:00 开班前** 完成本班组所辖设备点检，通过「人工数据维护 → 设备点检/保养」录入点检状态。
2. 若发现异响、温控漂移、机械卡滞，须立即登记为 **REPAIRING（维修中）**，严禁带病开机生产。
3. 临近保养周期（status = `MAINT_DUE`，如 EQ-TB-02、EQ-WS-02）的设备，须在当班结束前完成人工保养确认并更新台账。
""",
    },
    {
        "doc_uid": "KB-EQUIP-002",
        "title": "中包热封机 EQ-ZB 系列日常巡检与故障恢复手册",
        "category": "EQUIPMENT_MAINT",
        "tags": ["EQ-ZB", "热封机", "故障恢复", "设备运维"],
        "summary": "EQ-ZB 系列中包热封机温控异常处理、气压检查及故障恢复登记标准动作。",
        "content_md": """# 中包热封机 EQ-ZB 系列日常巡检与故障恢复手册

## 1. 巡检关键指标
- 压缩空气主路气压：**0.55 ~ 0.65 MPa**。
- 上下热封模温度稳态偏差：**≤ ±2℃**。
- 急停按钮、安全光栅防护触发灵敏度正常。

## 2. 常见故障处理与恢复闭环
- 若发生温控报警，先切换断电复位并核查固态继电器与热电偶接线；修复后在「设备预警 → 维修登记/恢复」点击 **恢复正常**，确保驾驶舱设备状态实时同步。
""",
    },
]

_kb_initialized = False


def _sanitize_filename(name: str, max_len: int = 48) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (name or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("._ ")
    return (cleaned or "untitled")[:max_len]


def _write_markdown_file(rel_path: str, title: str, meta: Dict[str, Any], body_md: str, db=None) -> None:
    target = KB_ROOT / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    tags_str = ", ".join(meta.get("tags") or [])
    header = [
        "---",
        f"doc_uid: {meta.get('doc_uid', '')}",
        f"title: {title}",
        f"category: {meta.get('category', '')}",
        f"category_label: {CATEGORY_META.get(meta.get('category', ''), {}).get('label', '')}",
        f"owner_user_id: {meta.get('owner_user_id') or 'SHARED'}",
        f"owner_user_name: {meta.get('owner_user_name') or '工厂共享知识'}",
        f"tags: [{tags_str}]",
        f"status: {meta.get('status', 'ACTIVE')}",
        f"updated_at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "---",
        "",
    ]
    full_text = "\n".join(header) + body_md.strip() + "\n"
    target.write_text(full_text, encoding="utf-8")
    sync_kb_file_to_minio(db, rel_path, full_text.encode("utf-8"), "text/markdown; charset=utf-8")


def _write_readme_and_dirs() -> None:
    KB_ROOT.mkdir(parents=True, exist_ok=True)
    for info in CATEGORY_META.values():
        (KB_ROOT / info["dir"]).mkdir(parents=True, exist_ok=True)

    readme = KB_ROOT / "README.md"
    if not readme.exists():
        readme.write_text(
            """# 数字员工 + 甲丁智能体 企业知识库目录

本知识库由系统自动记录、人工维护与归档整理共同驱动，所有文件均同步持久化至 MySQL (`biz_knowledge_doc`) 与本地 Markdown 目录：

## 目录结构说明
- `01_AI对话记录/`：按 `YYYY-MM/<工号>_<姓名>/<会话UID>.md` 隔离存储每个员工与甲丁大模型的真实问答归档（前台严格按登录员工本人过滤隔离）。
- `02_岗位技能知识/`：工序技能矩阵、SOP 标准作业要点、双证准入及新人带教知识。
- `03_不良操作方案知识/`：制程不良 TOP 根因排查、质量拦截方案与现场改善案例。
- `04_设备运维知识/`：非 IoT 设备人工点检规程、预防性保养台账与常见故障处置手册。
- `05_归档库/`：已整理归档的历史问答沉淀与周期专题报告。
- `index.json`：系统自动维护的全量知识库索引清单。
""",
            encoding="utf-8",
        )


def refresh_index_json(db) -> Dict[str, Any]:
    """重新生成 knowledge_base/index.json 统一目录索引"""
    _write_readme_and_dirs()
    docs = db.query(BizKnowledgeDoc).order_by(BizKnowledgeDoc.updated_at.desc()).all()
    items = []
    counts: Dict[str, int] = {k: 0 for k in CATEGORY_META}
    for d in docs:
        counts[d.category] = counts.get(d.category, 0) + 1
        items.append(
            {
                "doc_uid": d.doc_uid,
                "title": d.title,
                "category": d.category,
                "category_dir": d.category_dir,
                "owner_user_id": d.owner_user_id,
                "owner_user_name": d.owner_user_name,
                "tags": d.tags or [],
                "summary": d.summary or "",
                "file_path": d.file_path,
                "status": d.status,
                "updated_at": d.updated_at.strftime("%Y-%m-%d %H:%M:%S") if d.updated_at else "",
            }
        )
    payload = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_docs": len(items),
        "category_counts": counts,
        "documents": items,
    }
    index_text = json.dumps(payload, ensure_ascii=False, indent=2)
    (KB_ROOT / "index.json").write_text(index_text, encoding="utf-8")
    sync_kb_file_to_minio(db, "index.json", index_text.encode("utf-8"), "application/json; charset=utf-8")
    return payload


def ensure_knowledge_tables_and_seed(db) -> None:
    global _kb_initialized
    if not _kb_initialized:
        Base.metadata.create_all(
            bind=engine,
            tables=[
                BizAiChatSession.__table__,
                BizAiChatMessage.__table__,
                BizKnowledgeDoc.__table__,
                BizKnowledgeAsset.__table__,
            ],
        )
        _kb_initialized = True

    _write_readme_and_dirs()

    seeded_any = False
    for item in SEED_DOCS:
        exists = db.query(BizKnowledgeDoc).filter(BizKnowledgeDoc.doc_uid == item["doc_uid"]).first()
        if not exists:
            cat_dir = CATEGORY_META[item["category"]]["dir"]
            rel_path = f"{cat_dir}/{_sanitize_filename(item['title'])}.md"
            doc = BizKnowledgeDoc(
                doc_uid=item["doc_uid"],
                title=item["title"],
                category=item["category"],
                category_dir=cat_dir,
                owner_user_id=None,
                owner_user_name="系统知识库",
                tags=item["tags"],
                summary=item["summary"],
                content_md=item["content_md"].strip(),
                file_path=rel_path,
                status="ACTIVE",
            )
            db.add(doc)
            _write_markdown_file(
                rel_path,
                item["title"],
                {
                    "doc_uid": item["doc_uid"],
                    "category": item["category"],
                    "tags": item["tags"],
                    "status": "ACTIVE",
                },
                item["content_md"],
                db=db,
            )
            seeded_any = True

    if seeded_any or not (KB_ROOT / "index.json").exists():
        db.commit()
        refresh_index_json(db)


def _render_session_markdown(session: BizAiChatSession, messages: List[BizAiChatMessage]) -> str:
    lines = [
        f"# {session.title}",
        "",
        f"- **会话编号**：`{session.session_uid}`",
        f"- **所属人员**：{session.user_name} (`{session.user_id}`)",
        f"- **业务视角**：{session.user_role} / {session.workshop_code}",
        f"- **推理模型**：{session.model_used}",
        f"- **消息轮次**：{len(messages)} 条",
        "",
        "---",
        "",
    ]
    for m in messages:
        ts = m.created_at.strftime("%Y-%m-%d %H:%M:%S") if m.created_at else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if m.role == "user":
            lines.append(f"### 🧑 提问 ({session.user_name} · {ts})")
            lines.append("")
            lines.append(m.content)
            lines.append("")
        else:
            src_label = f" · 来源: {m.source}" if m.source else ""
            lines.append(f"### 🤖 甲丁智能体回答 ({ts}{src_label})")
            lines.append("")
            lines.append(m.content)
            lines.append("")
    return "\n".join(lines)


def record_ai_chat_turn(
    db,
    user_id: str,
    user_name: str,
    user_role: str,
    workshop_code: str,
    session_uid: Optional[str],
    question: str,
    answer: str,
    source: str,
    model_used: str,
) -> Dict[str, Any]:
    """严格按 user_id 隔离记录单轮 AI 对话，并同步归档 Markdown 到 01_AI对话记录/"""
    ensure_knowledge_tables_and_seed(db)
    uid = (user_id or "ANON").strip()
    uname = (user_name or uid).strip()

    sess = None
    if session_uid:
        sess = db.query(BizAiChatSession).filter_by(session_uid=session_uid, user_id=uid).first()

    if not sess:
        new_uid = session_uid or f"CHAT-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
        # 防止传入了别人的 session_uid 导致冲突或越权
        collision = db.query(BizAiChatSession).filter_by(session_uid=new_uid).first()
        if collision:
            new_uid = f"CHAT-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"

        short_title = (question or "业务问答").replace("\n", " ").strip()[:36]
        month_dir = datetime.now().strftime("%Y-%m")
        user_folder = f"{_sanitize_filename(uid, 24)}_{_sanitize_filename(uname, 24)}"
        rel_path = f"{CATEGORY_META['AI_CHAT']['dir']}/{month_dir}/{user_folder}/{new_uid}.md"

        sess = BizAiChatSession(
            session_uid=new_uid,
            user_id=uid,
            user_name=uname,
            user_role=user_role or "TEAM_LEADER",
            workshop_code=workshop_code or "中包车间",
            title=short_title,
            model_used=model_used or "qwen2.5-14b",
            message_count=0,
            file_path=rel_path,
            is_archived=False,
        )
        db.add(sess)
        db.flush()

    db.add(BizAiChatMessage(session_uid=sess.session_uid, user_id=uid, role="user", content=question, model_used=model_used))
    db.add(BizAiChatMessage(session_uid=sess.session_uid, user_id=uid, role="assistant", content=answer, source=source, model_used=model_used))
    sess.model_used = model_used or sess.model_used
    sess.message_count = (sess.message_count or 0) + 2
    db.flush()

    all_msgs = (
        db.query(BizAiChatMessage)
        .filter_by(session_uid=sess.session_uid, user_id=uid)
        .order_by(BizAiChatMessage.id.asc())
        .all()
    )
    md_body = _render_session_markdown(sess, all_msgs)
    rel_path = sess.file_path or f"{CATEGORY_META['AI_CHAT']['dir']}/{datetime.now().strftime('%Y-%m')}/{_sanitize_filename(uid, 24)}/{sess.session_uid}.md"
    sess.file_path = rel_path

    doc_uid = f"KB-{sess.session_uid}"
    summary = f"提问：{question[:100]} | 回答：{answer[:120]}"
    tags = ["AI对话", sess.workshop_code or "中包车间", sess.model_used or "qwen2.5-14b"]

    doc = db.query(BizKnowledgeDoc).filter_by(doc_uid=doc_uid).first()
    if doc:
        doc.title = sess.title
        doc.summary = summary[:480]
        doc.content_md = md_body
        doc.tags = tags
        doc.file_path = rel_path
    else:
        doc = BizKnowledgeDoc(
            doc_uid=doc_uid,
            title=sess.title,
            category="AI_CHAT",
            category_dir=CATEGORY_META["AI_CHAT"]["dir"],
            owner_user_id=uid,
            owner_user_name=uname,
            source_session_uid=sess.session_uid,
            tags=tags,
            summary=summary[:480],
            content_md=md_body,
            file_path=rel_path,
            status="ACTIVE",
        )
        db.add(doc)

    db.commit()

    _write_markdown_file(
        rel_path,
        sess.title,
        {
            "doc_uid": doc_uid,
            "category": "AI_CHAT",
            "owner_user_id": uid,
            "owner_user_name": uname,
            "tags": tags,
            "status": "ACTIVE",
        },
        md_body,
        db=db,
    )
    # 10万级优化：日常聊天以 MySQL 为主索引，不再每次全量重写 index.json

    return {
        "session_uid": sess.session_uid,
        "doc_uid": doc_uid,
        "file_path": rel_path,
    }


def archive_session_to_knowledge(
    db,
    session_uid: str,
    user_id: str,
    target_category: str = "ARCHIVE",
    title: Optional[str] = None,
    tags: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """将本人某次 AI 对话整理归档/沉淀到指定知识分类目录"""
    ensure_knowledge_tables_and_seed(db)
    uid = (user_id or "").strip()
    sess = db.query(BizAiChatSession).filter_by(session_uid=session_uid, user_id=uid).first()
    if not sess:
        raise ValueError("未找到属于当前账号的对话记录，禁止跨账号操作")

    cat = target_category if target_category in CATEGORY_META and target_category != "AI_CHAT" else "ARCHIVE"
    cat_dir = CATEGORY_META[cat]["dir"]

    msgs = (
        db.query(BizAiChatMessage)
        .filter_by(session_uid=sess.session_uid, user_id=uid)
        .order_by(BizAiChatMessage.id.asc())
        .all()
    )
    final_title = (title or sess.title or "AI 问答归档").strip()
    doc_uid = f"KB-ARC-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4]}"
    rel_path = f"{cat_dir}/{_sanitize_filename(final_title)}_{doc_uid[-4:]}.md"
    md_body = _render_session_markdown(sess, msgs)
    final_tags = tags if tags else [CATEGORY_META[cat]["label"], "对话沉淀", sess.workshop_code or "中包车间"]
    summary = f"由 {sess.user_name} 从 AI 对话归档至【{CATEGORY_META[cat]['label']}】，共 {len(msgs)} 条交互"

    doc = BizKnowledgeDoc(
        doc_uid=doc_uid,
        title=final_title,
        category=cat,
        category_dir=cat_dir,
        owner_user_id=None,  # 沉淀至共享业务知识库供团队检索
        owner_user_name=sess.user_name,
        source_session_uid=sess.session_uid,
        tags=final_tags,
        summary=summary[:480],
        content_md=md_body,
        file_path=rel_path,
        status="ARCHIVED" if cat == "ARCHIVE" else "ACTIVE",
    )
    sess.is_archived = True
    db.add(doc)
    db.commit()

    _write_markdown_file(
        rel_path,
        final_title,
        {
            "doc_uid": doc_uid,
            "category": cat,
            "owner_user_name": sess.user_name,
            "tags": final_tags,
            "status": doc.status,
        },
        md_body,
        db=db,
    )
    dify_res = sync_doc_to_dify(db, final_title, md_body)
    return {
        "doc_uid": doc_uid,
        "title": final_title,
        "category": cat,
        "file_path": rel_path,
        "dify_sync": dify_res,
    }


def save_knowledge_document(
    db,
    title: str,
    category: str,
    content_md: str,
    tags: Optional[List[str]] = None,
    summary: Optional[str] = None,
    owner_user_id: Optional[str] = None,
    owner_user_name: Optional[str] = None,
    doc_uid: Optional[str] = None,
) -> Dict[str, Any]:
    """新建或更新知识文档（岗位技能 / 不良方案 / 设备运维 / 归档）并同步磁盘文件"""
    ensure_knowledge_tables_and_seed(db)
    cat = category if category in CATEGORY_META else "STATION_SKILL"
    cat_dir = CATEGORY_META[cat]["dir"]

    existing = db.query(BizKnowledgeDoc).filter_by(doc_uid=doc_uid).first() if doc_uid else None
    if existing:
        old_rel_path = existing.file_path
        old_path = KB_ROOT / existing.file_path
        new_uid = existing.doc_uid
        rel_path = f"{cat_dir}/{_sanitize_filename(title)}_{new_uid[-4:]}.md"
        if str(old_path) != str(KB_ROOT / rel_path):
            if old_path.exists():
                try:
                    old_path.unlink()
                except Exception:
                    pass
            delete_kb_file_from_minio(db, old_rel_path)
        existing.title = title.strip()
        existing.category = cat
        existing.category_dir = cat_dir
        existing.tags = tags if tags is not None else (existing.tags or [])
        existing.summary = (summary or content_md[:180].replace("#", "").replace("\n", " ")).strip()
        existing.content_md = content_md.strip()
        existing.file_path = rel_path
        existing.status = "ARCHIVED" if cat == "ARCHIVE" else "ACTIVE"
        doc = existing
    else:
        new_uid = f"KB-{cat[:4]}-{datetime.now().strftime('%m%d%H%M')}-{uuid.uuid4().hex[:4]}"
        rel_path = f"{cat_dir}/{_sanitize_filename(title)}_{new_uid[-4:]}.md"
        doc = BizKnowledgeDoc(
            doc_uid=new_uid,
            title=title.strip(),
            category=cat,
            category_dir=cat_dir,
            owner_user_id=owner_user_id if cat == "AI_CHAT" else None,
            owner_user_name=owner_user_name or "团队知识维护",
            tags=tags or [CATEGORY_META[cat]["label"]],
            summary=(summary or content_md[:180].replace("#", "").replace("\n", " ")).strip(),
            content_md=content_md.strip(),
            file_path=rel_path,
            status="ARCHIVED" if cat == "ARCHIVE" else "ACTIVE",
        )
        db.add(doc)

    db.commit()
    _write_markdown_file(
        doc.file_path,
        doc.title,
        {
            "doc_uid": doc.doc_uid,
            "category": doc.category,
            "owner_user_id": doc.owner_user_id,
            "owner_user_name": doc.owner_user_name,
            "tags": doc.tags or [],
            "status": doc.status,
        },
        doc.content_md,
        db=db,
    )
    dify_res = sync_doc_to_dify(db, doc.title, doc.content_md) if doc.category != "AI_CHAT" else {"synced": False}
    return {
        "doc_uid": doc.doc_uid,
        "title": doc.title,
        "category": doc.category,
        "file_path": doc.file_path,
        "dify_sync": dify_res,
    }


def move_archive_document(db, doc_uid: str, target_category: str, current_user_id: Optional[str] = None) -> Dict[str, Any]:
    """将知识文档归档或移动至目标目录，同步移动磁盘 Markdown 文件"""
    ensure_knowledge_tables_and_seed(db)
    doc = db.query(BizKnowledgeDoc).filter_by(doc_uid=doc_uid).first()
    if not doc:
        raise ValueError("知识文档不存在")
    if doc.category == "AI_CHAT" and doc.owner_user_id and current_user_id and doc.owner_user_id != current_user_id:
        raise ValueError("无权移动其他员工的私人对话记录")

    cat = target_category if target_category in CATEGORY_META else "ARCHIVE"
    cat_dir = CATEGORY_META[cat]["dir"]
    old_rel_path = doc.file_path
    old_file = KB_ROOT / doc.file_path
    new_rel = f"{cat_dir}/{_sanitize_filename(doc.title)}_{doc.doc_uid[-4:]}.md"

    if str(old_file) != str(KB_ROOT / new_rel):
        if old_file.exists():
            try:
                old_file.unlink()
            except Exception:
                pass
        delete_kb_file_from_minio(db, old_rel_path)

    doc.category = cat
    doc.category_dir = cat_dir
    doc.file_path = new_rel
    doc.status = "ARCHIVED" if cat == "ARCHIVE" else "ACTIVE"
    if cat != "AI_CHAT":
        doc.owner_user_id = None  # 归档或分类整理为团队共享知识

    db.commit()
    _write_markdown_file(
        doc.file_path,
        doc.title,
        {
            "doc_uid": doc.doc_uid,
            "category": doc.category,
            "owner_user_id": doc.owner_user_id,
            "owner_user_name": doc.owner_user_name,
            "tags": doc.tags or [],
            "status": doc.status,
        },
        doc.content_md,
        db=db,
    )
    refresh_index_json(db)
    return {"doc_uid": doc.doc_uid, "category": doc.category, "file_path": doc.file_path, "status": doc.status}


def _extract_images_from_md(content_md: str, doc_title: str) -> List[Dict[str, str]]:
    imgs: List[Dict[str, str]] = []
    for cap, url in re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", content_md or ""):
        u = url.strip()
        if u:
            imgs.append({"url": u, "caption": cap.strip() or doc_title, "doc_title": doc_title})
    return imgs


def upload_knowledge_asset(
    db,
    file_bytes: bytes,
    filename: str,
    mime_type: str = "image/png",
    caption: str = "",
    owner_user_id: Optional[str] = None,
    doc_uid: Optional[str] = None,
    run_ocr: bool = True,
) -> Dict[str, Any]:
    """上传知识图片/PDF至 MinIO（或本地分桶回退），自动调用 10.11.100.238:8081/ocr 提取文本"""
    ensure_knowledge_tables_and_seed(db)
    asset_uid = f"AST-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    safe_name = _sanitize_filename(filename or "upload.png", max_len=60)
    month_dir = datetime.now().strftime("%Y-%m")
    object_key = f"{month_dir}/{asset_uid}_{safe_name}"

    storage_type = upload_asset_bytes(db, object_key, file_bytes, mime_type or "image/png")
    ocr_res = run_paddle_ocr(db, file_bytes, filename) if run_ocr else {"success": False, "text": "", "lines": []}
    ocr_text = ocr_res.get("text") or ""

    asset = BizKnowledgeAsset(
        asset_uid=asset_uid,
        doc_uid=doc_uid,
        file_name=filename or safe_name,
        mime_type=mime_type or "image/png",
        storage_type=storage_type,
        object_key=object_key,
        caption=(caption or filename or "现场知识配图").strip(),
        ocr_text=ocr_text,
        owner_user_id=owner_user_id,
    )
    db.add(asset)
    db.commit()

    url = f"/api/v1/knowledge/assets/{asset_uid}"
    return {
        "asset_uid": asset_uid,
        "url": url,
        "file_name": asset.file_name,
        "mime_type": asset.mime_type,
        "storage_type": storage_type,
        "object_key": object_key,
        "caption": asset.caption,
        "ocr_success": bool(ocr_res.get("success")),
        "ocr_latency_ms": ocr_res.get("latency_ms", 0),
        "ocr_text": ocr_text,
        "ocr_lines": ocr_res.get("lines") or [],
        "markdown_image": f"![{asset.caption}]({url})",
    }


def search_shared_knowledge(db, query_text: str, limit: int = 2) -> List[Dict[str, Any]]:
    """优先调用 Dify RAG 向量检索，未启用时使用 SQL 限流预过滤检索共享知识（绝不跨人检索他人 AI_CHAT）"""
    ensure_knowledge_tables_and_seed(db)
    shared_cats = ["STATION_SKILL", "DEFECT_SOLUTION", "EQUIPMENT_MAINT", "ARCHIVE"]

    # 1. 若后台启用了 Dify RAG，优先走 Dify 向量检索
    dify_hits = retrieve_from_dify(db, query_text, top_k=limit)
    if dify_hits:
        for h in dify_hits:
            h.setdefault("images", [])
        return dify_hits

    # 2. SQL 预过滤（避免 10 万级全表扫描）
    q = (query_text or "").lower()
    tokens = list(dict.fromkeys(re.findall(r"[\u4e00-\u9fa5]{2,}|[a-z0-9\-_]{2,}", q)))[:8]

    sql_q = db.query(BizKnowledgeDoc).filter(BizKnowledgeDoc.category.in_(shared_cats))
    if tokens:
        conds = []
        for tk in tokens:
            like = f"%{tk}%"
            conds.append(BizKnowledgeDoc.title.like(like))
            conds.append(BizKnowledgeDoc.summary.like(like))
            conds.append(BizKnowledgeDoc.content_md.like(like))
        sql_q = sql_q.filter(or_(*conds))

    docs = sql_q.order_by(BizKnowledgeDoc.updated_at.desc()).limit(30).all()
    scored = []
    for d in docs:
        score = 0
        haystack = f"{d.title} {d.summary or ''} {' '.join(d.tags or [])} {d.content_md}".lower()
        for token in tokens:
            if token in haystack:
                score += 2 if token in d.title.lower() else 1
        if score > 0:
            scored.append((score, d))

    scored.sort(key=lambda x: x[0], reverse=True)
    results: List[Dict[str, Any]] = []
    for _, d in scored[:limit]:
        results.append(
            {
                "doc_uid": d.doc_uid,
                "title": d.title,
                "category_label": CATEGORY_META.get(d.category, {}).get("label", d.category),
                "snippet": (d.summary or d.content_md[:180]).strip(),
                "images": _extract_images_from_md(d.content_md, d.title),
            }
        )
    return results
