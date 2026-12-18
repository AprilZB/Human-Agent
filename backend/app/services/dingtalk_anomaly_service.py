import json
import time
import logging
import threading
import urllib.request
import urllib.parse
from datetime import datetime, timedelta
from decimal import Decimal

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import or_, desc

from app.core.database import SessionLocal, engine
from app.models.dingtalk_anomaly import BizDingtalkAnomaly
from app.models.master_data import BaseEmployee, BaseWorkshop
from app.models.production import BizAlertMarquee
from app.models.knowledge import BizKnowledgeDoc
from app.models.system import SysConfig
from app.services.dingtalk_service import get_dingtalk_service_url
from app.services.knowledge_service import (
    CATEGORY_META,
    _sanitize_filename,
    _write_markdown_file,
    refresh_index_json,
    ensure_knowledge_tables_and_seed,
)

logger = logging.getLogger(__name__)

anomaly_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
_anomaly_sync_lock = threading.Lock()
_table_ready = False

ANOMALY_CATEGORIES = ["工艺异常", "质量异常", "物料异常", "设备异常", "其它"]

CATEGORY_COLORS = {
    "质量异常": "#f87171",
    "工艺异常": "#fbbf24",
    "设备异常": "#fb923c",
    "物料异常": "#38bdf8",
    "其它": "#a78bfa",
}

OP_TYPE_LABELS = {
    "START_PROCESS_INSTANCE": "发起流程",
    "EXECUTE_TASK_NORMAL": "审批处理",
    "EXECUTE_TASK_AGENT": "代审处理",
    "APPEND_TASK_BEFORE": "前加签",
    "APPEND_TASK_AFTER": "后加签",
    "REDIRECT_TASK": "转交",
    "PROCESS_CC": "抄送",
    "ADD_REMARK": "评论/系统催办",
    "TERMINATE_PROCESS_INSTANCE": "终止流程",
}

OP_RESULT_LABELS = {
    "AGREE": "同意",
    "REFUSE": "拒绝",
    "NONE": "",
}


def ensure_anomaly_table():
    global _table_ready
    if _table_ready:
        return
    BizDingtalkAnomaly.__table__.create(bind=engine, checkfirst=True)
    _table_ready = True


def _clean_val(val):
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("null", "none", "[]", "{}"):
        return None
    return s


def _normalize_anomaly_type(raw_type: str) -> str:
    s = _clean_val(raw_type) or ""
    if not s:
        return "其它"
    if s in ("工艺", "工艺异常"):
        return "工艺异常"
    if s in ("质量", "质量异常", "品质异常"):
        return "质量异常"
    if s in ("物料", "物料异常"):
        return "物料异常"
    if s in ("设备", "设备异常"):
        return "设备异常"
    if s in ("其他", "其它"):
        return "其它"
    return s


def _parse_dt(raw_local, iso_utc=None):
    """优先解析 rawData 中的北京时间 YYYY-MM-DD HH:MM:SS，否则将 ISO UTC 转北京时间"""
    if raw_local:
        s = str(raw_local).strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(s[:19], fmt)
            except Exception:
                pass
    if iso_utc:
        s = str(iso_utc).strip()
        try:
            if s.endswith("Z"):
                dt = datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
                return dt + timedelta(hours=8)
            return datetime.fromisoformat(s[:19])
        except Exception:
            pass
    return None


def _parse_json_list(val):
    s = _clean_val(val)
    if not s:
        return []
    try:
        parsed = json.loads(s)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def _extract_contact_userid(ext_value):
    arr = _parse_json_list(ext_value)
    if arr and isinstance(arr[0], dict):
        return _clean_val(arr[0].get("emplId") or arr[0].get("userId") or arr[0].get("itemId"))
    return None


def _parse_float_safe(val):
    s = _clean_val(val)
    if not s:
        return None
    try:
        return Decimal(str(round(float(s), 2)))
    except Exception:
        return None


def _parse_int_safe(val):
    s = _clean_val(val)
    if not s:
        return None
    try:
        return int(float(s))
    except Exception:
        return None


def _map_workshop_code(ws_name: str, local_workshops: list) -> str:
    if not ws_name:
        return None
    for w in local_workshops:
        if ws_name == w.workshop_code or ws_name == w.workshop_name:
            return w.workshop_code
    # 常见模糊匹配（如 百通PI注册人 -> BT0004 Pioneer注册人车间）
    low = ws_name.lower()
    if "pi注册人" in low or "pioneer" in low:
        for w in local_workshops:
            if "pioneer" in (w.workshop_name or "").lower() or w.workshop_code == "BT0004":
                return w.workshop_code
    if "中包" in ws_name:
        return "中包车间"
    return ws_name[:100]


def _fetch_instances_page(base_url: str, page: int = 1, limit: int = 100, status: str = None):
    params = {"page": page, "limit": limit}
    if status:
        params["status"] = status
    qs = urllib.parse.urlencode(params)
    url = f"{base_url.rstrip('/')}/api/workflow/instances?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": "Human-Agent/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _build_anomaly_markdown(rec: BizDingtalkAnomaly) -> str:
    """将已结案的生产异常流程转化为标准 8D 知识库 Markdown 文档"""
    title_text = rec.anomaly_theme or rec.title
    create_s = rec.create_time.strftime("%Y-%m-%d %H:%M") if rec.create_time else "-"
    finish_s = rec.finish_time.strftime("%Y-%m-%d %H:%M") if rec.finish_time else "-"
    dur_h = round((rec.duration_min or 0) / 60.0, 1)

    lines = [
        f"# {title_text}",
        "",
        "## 1. 异常流程基本信息",
        f"- **流程编号**：`{rec.business_id or rec.instance_id}`",
        f"- **异常细分类**：{rec.anomaly_type} ｜ **异常等级**：{rec.anomaly_level or '-'} ｜ **是否重复发生**：{rec.is_recurring or '-'}",
        f"- **事业部 / 车间 / 异常工序**：{rec.division_name or '-'} / {rec.workshop_name or '-'} / {rec.process_name_step or '-'}",
        f"- **发起汇报人**：{rec.originator_name or '-'}" + (f"（{rec.originator_emp_id}）" if rec.originator_emp_id else ""),
        f"- **责任单位 / 责任人**：{rec.resp_dept or '-'} / {rec.resp_name or '-'}" + (f"（{rec.resp_emp_id}）" if rec.resp_emp_id else ""),
        f"- **发起时间**：{create_s} ｜ **结案时间**：{finish_s} ｜ **处理历时**：{dur_h} 小时",
        f"- **异常影响时长**：{rec.impact_hours if rec.impact_hours is not None else '-'} 小时",
    ]
    if rec.order_no or rec.material_code or rec.equipment_code:
        lines.append(
            f"- **关联生产对象**：订单 `{rec.order_no or '-'}` ｜ 物料 `{rec.material_code or '-'}` ｜ 设备 `{rec.equipment_code or '-'}`"
        )

    lines.extend([
        "",
        "## 2. 异常现象描述",
        rec.anomaly_desc or "（发起人未填写详细描述）",
        "",
        "## 3. 初步原因与临时处置措施",
        f"- **初步原因**：{rec.preliminary_cause or '未填写'}",
        f"- **临时措施**：{rec.temp_action or '未填写'}",
        "",
        "## 4. 真因分析（Root Cause）与长期预防措施",
        f"- **真因分析**：{rec.root_cause or '未填写'}",
        f"- **长期预防措施**：{rec.long_term_action or '未填写'}",
        f"- **预计完成日期**：{rec.expected_finish_date or '-'}",
        "",
        "## 5. 闭环效果确认",
        f"- **申请人确认效果**：{rec.applicant_confirm or '未填写'}",
        f"- **质量 QA 确认效果**：{rec.qa_confirm or '未填写'}",
        f"- **异常关闭确认时间**：{rec.close_confirm_time or finish_s}",
    ])

    if rec.photo_urls:
        lines.extend(["", "## 6. 现场图片记录"])
        for idx, purl in enumerate(rec.photo_urls, 1):
            lines.append(f"- 现场照片 {idx}：{purl}")

    if rec.attachments:
        lines.extend(["", "## 7. 钉钉云盘附件清单"])
        for att in rec.attachments:
            if isinstance(att, dict):
                fname = att.get("fileName") or att.get("name") or "未命名附件"
                fsize = att.get("fileSize")
                size_str = f"（{round(fsize / 1024, 1)} KB）" if isinstance(fsize, (int, float)) else ""
                lines.append(f"- `{fname}`{size_str}（钉钉云盘 SpaceID: `{att.get('spaceId', '-')}`, FileID: `{att.get('fileId', '-')}`）")

    # 关键审批与催办记录（过滤空抄送）
    meaningful_ops = [
        o for o in (rec.operation_records or [])
        if o.get("operation_type") != "PROCESS_CC"
    ]
    if meaningful_ops:
        lines.extend(["", "## 8. 流程审批与闭环记录"])
        for o in meaningful_ops:
            dt_s = o.get("date") or ""
            uname = o.get("user_name") or o.get("userid") or "-"
            otype = o.get("operation_label") or o.get("operation_type") or ""
            ores = o.get("result_label") or ""
            rem = (o.get("remark") or "").strip()
            res_part = f"【{ores}】" if ores else ""
            rem_part = f"：{rem}" if rem else ""
            lines.append(f"- `{dt_s}` **{uname}** {otype}{res_part}{rem_part}")

    return "\n".join(lines)


def _archive_anomaly_to_kb(db, rec: BizDingtalkAnomaly) -> bool:
    """将单个已审批通过结案（COMPLETED + agree）的异常归档至 06_生产异常流程归档"""
    if rec.status != "COMPLETED" or (rec.result or "").lower() != "agree":
        return False

    doc_uid = f"KB-ANOM-{rec.business_id or rec.instance_id}"[:64]
    cat_info = CATEGORY_META["ANOMALY_WORKFLOW"]
    cat_dir = cat_info["dir"]
    sub_cat = _sanitize_filename(rec.anomaly_type or "其它", max_len=20)
    ym = rec.create_time.strftime("%Y-%m") if rec.create_time else datetime.now().strftime("%Y-%m")
    theme_clean = _sanitize_filename(rec.anomaly_theme or rec.title or rec.business_id, max_len=40)
    rel_path = f"{cat_dir}/{sub_cat}/{ym}/{rec.business_id or rec.instance_id}_{theme_clean}.md"

    title_full = f"[{rec.anomaly_type}] {rec.anomaly_theme or rec.title}"[:200]
    tags = []
    for t in [rec.anomaly_type, rec.workshop_name, rec.process_name_step, f"{rec.anomaly_level}级" if rec.anomaly_level else None, rec.is_recurring]:
        if t and t not in tags:
            tags.append(t)

    cause_snip = (rec.root_cause or rec.preliminary_cause or rec.anomaly_desc or "").replace("\n", " ").strip()
    summary = f"【{rec.workshop_name or '-'} / {rec.process_name_step or '-'}】{rec.anomaly_theme or rec.title}"
    if cause_snip:
        summary += f" ｜ 真因：{cause_snip}"
    summary = summary[:490]

    content_md = _build_anomaly_markdown(rec)

    _write_markdown_file(
        rel_path=rel_path,
        title=title_full,
        meta={
            "doc_uid": doc_uid,
            "category": "ANOMALY_WORKFLOW",
            "owner_user_id": rec.originator_emp_id or "DINGTALK_SYNC",
            "owner_user_name": rec.originator_name or "钉钉异常归档",
            "tags": tags,
            "status": "ACTIVE",
        },
        body_md=content_md,
        db=db,
    )

    existing_doc = db.query(BizKnowledgeDoc).filter(BizKnowledgeDoc.doc_uid == doc_uid).first()
    if existing_doc:
        existing_doc.title = title_full
        existing_doc.tags = tags
        existing_doc.summary = summary
        existing_doc.content_md = content_md
        existing_doc.file_path = rel_path
        existing_doc.owner_user_id = rec.originator_emp_id or existing_doc.owner_user_id
        existing_doc.owner_user_name = rec.originator_name or existing_doc.owner_user_name
    else:
        db.add(
            BizKnowledgeDoc(
                doc_uid=doc_uid,
                title=title_full,
                category="ANOMALY_WORKFLOW",
                category_dir=cat_dir,
                owner_user_id=rec.originator_emp_id,
                owner_user_name=rec.originator_name or "钉钉异常归档",
                source_session_uid=rec.business_id,
                tags=tags,
                summary=summary,
                content_md=content_md,
                file_path=rel_path,
                status="ACTIVE",
            )
        )

    rec.kb_archived = True
    rec.kb_doc_uid = doc_uid
    return True


def _set_anomaly_sys_config(db, updates: dict):
    for k, v in updates.items():
        c = db.query(SysConfig).filter(SysConfig.config_key == k).first()
        if c:
            c.config_value = str(v)
        else:
            db.add(SysConfig(config_key=k, config_value=str(v), description=f"钉钉生产异常同步 - {k}"))


def sync_dingtalk_anomalies(mode: str = "incremental"):
    """
    从钉钉工作流中台 (10.11.100.154:8089) 同步《生产异常汇报》流程至本地 biz_dingtalk_anomaly，
    并自动将已审批结案（COMPLETED + agree）的流程归档至知识库 06_生产异常流程归档。
    """
    if not _anomaly_sync_lock.acquire(blocking=False):
        raise RuntimeError("钉钉生产异常同步任务正在执行中，请稍后再试")

    t0 = time.time()
    ensure_anomaly_table()
    db = SessionLocal()
    try:
        ensure_knowledge_tables_and_seed(db)
        base_url = get_dingtalk_service_url()

        local_count = db.query(BizDingtalkAnomaly).count()
        is_full = (mode or "incremental").lower() == "full" or local_count == 0

        # 预加载本地员工 dingtalk_userid -> (employee_id, name) 映射
        emp_by_dt = {}
        for e in db.query(BaseEmployee).filter(BaseEmployee.dingtalk_userid.isnot(None)).all():
            if e.dingtalk_userid:
                emp_by_dt[str(e.dingtalk_userid).strip()] = (e.employee_id, e.name)
        local_workshops = db.query(BaseWorkshop).all()

        # 收集待处理的本地 RUNNING 实例 ID（增量时确保追踪其是否结案）
        local_running_ids = {
            r[0]
            for r in db.query(BizDingtalkAnomaly.instance_id)
            .filter(BizDingtalkAnomaly.status == "RUNNING")
            .all()
        }

        raw_instances = []
        seen_ids = set()

        # 分页拉取中台实例
        first_page = _fetch_instances_page(base_url, page=1, limit=200)
        total_remote = int(first_page.get("total") or 0)
        total_pages = int(first_page.get("totalPages") or 1)
        for it in first_page.get("items") or []:
            iid = it.get("instanceId")
            if iid and iid not in seen_ids:
                seen_ids.add(iid)
                raw_instances.append(it)

        # 全量模式：拉取所有分页；增量模式：若还有未在第一页看到的本地 RUNNING 单，则继续翻页追踪
        unresolved_running = local_running_ids - seen_ids
        if is_full or unresolved_running:
            for p in range(2, total_pages + 1):
                pg = _fetch_instances_page(base_url, page=p, limit=200)
                for it in pg.get("items") or []:
                    iid = it.get("instanceId")
                    if iid and iid not in seen_ids:
                        seen_ids.add(iid)
                        raw_instances.append(it)
                if not is_full:
                    unresolved_running = local_running_ids - seen_ids
                    if not unresolved_running:
                        break

        # 预加载已存在的本地记录
        existing_map = {
            r.instance_id: r
            for r in db.query(BizDingtalkAnomaly)
            .filter(BizDingtalkAnomaly.instance_id.in_(list(seen_ids)))
            .all()
        } if seen_ids else {}

        inserted = 0
        updated = 0
        archived_count = 0
        now_dt = datetime.now()

        for it in raw_instances:
            iid = _clean_val(it.get("instanceId"))
            if not iid:
                continue
            raw = it.get("rawData") or {}
            fcvs = raw.get("form_component_values") or []
            form_map = {}
            form_ext_map = {}
            for f in fcvs:
                fname = _clean_val(f.get("name"))
                if fname:
                    form_map[fname] = f.get("value")
                    form_ext_map[fname] = f.get("ext_value")

            def _fv(*names):
                for n in names:
                    v = _clean_val(form_map.get(n))
                    if v is not None:
                        return v
                return None

            ws_name = _fv("车间")
            mapped_ws = _map_workshop_code(ws_name, local_workshops)
            anom_type = _normalize_anomaly_type(it.get("anomalyType") or _fv("异常类别"))
            orig_uid = _clean_val(it.get("originatorUserId") or raw.get("originator_userid"))
            orig_emp_id, orig_emp_name = emp_by_dt.get(orig_uid, (None, None))
            orig_name = _clean_val(it.get("originatorName")) or _fv("汇报人") or orig_emp_name

            resp_uid = _extract_contact_userid(form_ext_map.get("责任人"))
            resp_emp_id, resp_emp_name = emp_by_dt.get(resp_uid, (None, None)) if resp_uid else (None, None)
            resp_name = _fv("责任人") or resp_emp_name

            # 翻译审批流与当前待办人姓名
            ops_translated = []
            for o in raw.get("operation_records") or []:
                uid = _clean_val(o.get("userid"))
                eid_m, ename_m = emp_by_dt.get(uid, (None, None)) if uid else (None, None)
                otype = o.get("operation_type") or ""
                ores = o.get("operation_result") or ""
                ops_translated.append({
                    "date": o.get("date"),
                    "userid": uid,
                    "employee_id": eid_m,
                    "user_name": ename_m or (orig_name if uid == orig_uid else (resp_name if uid == resp_uid else uid)),
                    "operation_type": otype,
                    "operation_label": OP_TYPE_LABELS.get(otype, otype),
                    "operation_result": ores,
                    "result_label": OP_RESULT_LABELS.get(ores, ores),
                    "remark": o.get("remark") or "",
                })

            tasks_translated = []
            for tk in raw.get("tasks") or []:
                uid = _clean_val(tk.get("userid"))
                eid_m, ename_m = emp_by_dt.get(uid, (None, None)) if uid else (None, None)
                tasks_translated.append({
                    "taskid": tk.get("taskid"),
                    "activity_id": tk.get("activity_id"),
                    "userid": uid,
                    "employee_id": eid_m,
                    "user_name": ename_m or (orig_name if uid == orig_uid else (resp_name if uid == resp_uid else uid)),
                    "task_status": tk.get("task_status"),
                    "task_result": tk.get("task_result"),
                    "create_time": tk.get("create_time"),
                    "finish_time": tk.get("finish_time"),
                })

            c_time = _parse_dt(raw.get("create_time"), it.get("createTime"))
            f_time = _parse_dt(raw.get("finish_time"), it.get("finishTime"))
            status = _clean_val(it.get("status") or raw.get("status")) or "RUNNING"
            result = _clean_val(it.get("result") or raw.get("result")) or ""

            fields = dict(
                business_id=_clean_val(it.get("businessId") or raw.get("business_id")),
                process_code=_clean_val(it.get("processCode")),
                process_name="生产异常汇报",
                title=(_clean_val(it.get("title") or raw.get("title")) or iid)[:300],
                status=status,
                result=result,
                duration_min=int(it.get("durationMin") or 0),
                create_time=c_time,
                finish_time=f_time,
                division_name=_fv("产业事业部"),
                dept_name=_fv("所属部门") or _clean_val(raw.get("originator_dept_name")),
                workshop_name=ws_name,
                mapped_workshop_code=mapped_ws,
                process_name_step=_fv("异常工序"),
                anomaly_type=anom_type,
                anomaly_theme=(_fv("异常主题") or _clean_val(it.get("title")))[:300] if (_fv("异常主题") or it.get("title")) else None,
                other_anomaly_note=_fv("其它异常说明"),
                anomaly_level=_fv("异常等级"),
                is_recurring=_clean_val(it.get("isRecurring")) or _fv("是否重复发生的异常"),
                impact_hours=_parse_float_safe(_fv("异常影响时长")),
                report_date_str=_fv("日期"),
                # 预留字段（中台补充后自动兼容）
                order_no=_clean_val(it.get("orderNo")) or _fv("SAP生产订单号", "生产订单号", "订单号"),
                batch_no=_clean_val(it.get("batchNo")) or _fv("生产批次号", "批次号"),
                material_code=_clean_val(it.get("materialCode")) or _fv("产品物料编码", "物料编码", "产品编码"),
                equipment_code=_clean_val(it.get("equipmentCode")) or _fv("异常设备编码", "设备编码", "设备编号"),
                defect_qty=_parse_int_safe(it.get("defectQty") or _fv("不良品数量", "异常数量", "不良数量")),
                originator_userid=orig_uid,
                originator_emp_id=orig_emp_id,
                originator_name=orig_name,
                resp_dept=_fv("责任单位"),
                resp_userid=resp_uid,
                resp_emp_id=resp_emp_id,
                resp_name=resp_name,
                has_related_resp=_fv("是否有相关责任人"),
                related_resp_depts=_parse_json_list(form_map.get("相关责任单位")),
                related_resp_names=_fv("相关责任人"),
                qa_approver_name=_fv("请选择质量QA审批人"),
                anomaly_desc=_fv("异常描述"),
                preliminary_cause=_fv("初步原因"),
                temp_action=_fv("临时措施"),
                root_cause=_fv("真因"),
                long_term_action=_fv("长期预防措施"),
                expected_finish_date=_fv("预计完成日期"),
                applicant_confirm=_fv("申请人确认效果"),
                qa_confirm=_fv("质量QA确认效果"),
                close_confirm_time=_fv("异常关闭时间确认"),
                photo_urls=_parse_json_list(form_map.get("异常情况图片")),
                attachments=_parse_json_list(form_map.get("异常情况附件")),
                operation_records=ops_translated,
                active_tasks=tasks_translated,
                raw_form_json=form_map,
                synced_at=now_dt,
            )

            rec = existing_map.get(iid)
            need_archive = False
            if rec:
                prev_status = rec.status
                prev_archived = rec.kb_archived
                for k, v in fields.items():
                    setattr(rec, k, v)
                updated += 1
                if status == "COMPLETED" and result.lower() == "agree" and (not prev_archived or prev_status != "COMPLETED" or is_full):
                    need_archive = True
            else:
                rec = BizDingtalkAnomaly(instance_id=iid, **fields)
                db.add(rec)
                existing_map[iid] = rec
                inserted += 1
                if status == "COMPLETED" and result.lower() == "agree":
                    need_archive = True

            if need_archive:
                if _archive_anomaly_to_kb(db, rec):
                    archived_count += 1

        db.commit()

        # 仅当本次有归档变动时统一刷新一次 knowledge_base/index.json
        if archived_count > 0:
            refresh_index_json(db)

        total_local = db.query(BizDingtalkAnomaly).count()
        running_local = db.query(BizDingtalkAnomaly).filter(BizDingtalkAnomaly.status == "RUNNING").count()
        archived_total = db.query(BizDingtalkAnomaly).filter(BizDingtalkAnomaly.kb_archived == True).count()
        duration = round(time.time() - t0, 2)

        report = {
            "status": "SUCCESS",
            "mode": "FULL" if is_full else "INCREMENTAL",
            "remote_total": total_remote,
            "fetched": len(raw_instances),
            "inserted": inserted,
            "updated": updated,
            "archived_this_run": archived_count,
            "local_total": total_local,
            "running_total": running_local,
            "kb_archived_total": archived_total,
            "duration_sec": duration,
            "sync_time": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
        }

        _set_anomaly_sys_config(
            db,
            {
                "DT_ANOMALY_LAST_SYNC_TIME": report["sync_time"],
                "DT_ANOMALY_LAST_SYNC_STATUS": "SUCCESS",
                "DT_ANOMALY_LAST_SYNC_REPORT": json.dumps(report, ensure_ascii=False),
            },
        )
        db.commit()
        logger.info(f"钉钉生产异常同步与知识库归档完成: {report}")
        return report
    except Exception as e:
        db.rollback()
        err_msg = str(e)
        logger.error(f"钉钉生产异常同步失败: {err_msg}", exc_info=True)
        try:
            _set_anomaly_sys_config(
                db,
                {
                    "DT_ANOMALY_LAST_SYNC_TIME": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "DT_ANOMALY_LAST_SYNC_STATUS": "FAILED",
                    "DT_ANOMALY_LAST_SYNC_REPORT": json.dumps({"status": "FAILED", "error": err_msg}, ensure_ascii=False),
                },
            )
            db.commit()
        except Exception:
            pass
        raise e
    finally:
        db.close()
        _anomaly_sync_lock.release()


# ==============================================================================
# 驾驶舱走马灯融合查询 & 单条 8D 详情读取（纯本地库毫秒级响应）
# ==============================================================================

def _format_duration_cn(minutes: int) -> str:
    m = int(minutes or 0)
    if m < 60:
        return f"{m}分钟"
    hours = m // 60
    rem_m = m % 60
    if hours < 24:
        return f"{hours}小时{rem_m}分"
    days = hours // 24
    rem_h = hours % 24
    return f"{days}天{rem_h}小时"


def _anomaly_to_marquee_item(a: BizDingtalkAnomaly) -> dict:
    is_running = a.status == "RUNNING"
    status_label = "处理中" if is_running else ("已结案" if a.status == "COMPLETED" else "已终止")
    level_str = f"·{a.anomaly_level}级" if a.anomaly_level else ""
    ws_part = a.workshop_name or a.division_name or "全厂"
    proc_part = f"/{a.process_name_step}" if a.process_name_step else ""
    dur_str = _format_duration_cn(a.duration_min)
    theme = a.anomaly_theme or a.title

    if a.anomaly_level == "黑":
        color = "#ef4444"
    elif is_running:
        color = CATEGORY_COLORS.get(a.anomaly_type, "#fbbf24")
    else:
        color = "#4ade80"

    content = f"【{status_label}{level_str}】【{ws_part}{proc_part}】{theme}（{a.originator_name or '-'} · 历时{dur_str}）"
    detail_brief = a.anomaly_desc or theme
    if a.root_cause:
        detail_brief += f"\n真因：{a.root_cause}"
    if a.long_term_action:
        detail_brief += f"\n长期措施：{a.long_term_action}"

    return {
        "id": a.instance_id,
        "instance_id": a.instance_id,
        "business_id": a.business_id,
        "source": "DINGTALK_ANOMALY",
        "type": a.anomaly_type or "其它",
        "status": a.status,
        "status_label": status_label,
        "level": a.anomaly_level or "",
        "is_recurring": a.is_recurring or "",
        "workshop_name": a.workshop_name or "",
        "process_name": a.process_name_step or "",
        "originator_name": a.originator_name or "",
        "resp_name": a.resp_name or "",
        "duration_text": dur_str,
        "create_time": a.create_time.strftime("%Y-%m-%d %H:%M") if a.create_time else "",
        "color": color,
        "content": content,
        "detail": detail_brief,
        "kb_doc_uid": a.kb_doc_uid,
    }


def get_marquee_alerts_for_cockpit(db, role: str = "PLANT_DIRECTOR", workshop_code: str = None, include_all_workshops: bool = False):
    """
    统一构造驾驶舱走马灯预警列表：
    1. 钉钉生产异常：包含【近 7 天内全部异常（任意状态）】+【超过 7 天但仍处于 RUNNING 未结案的滞留异常】
    2. 角色车间视角：厂长看全厂；车间经理/班组长优先看本车间（若本车间当前无异常则自动兜底展示全厂）
    3. 与本系统人工发布的走马灯公告（BizAlertMarquee）合并输出，支持按原始细分类筛选
    """
    ensure_anomaly_table()
    cutoff = datetime.now() - timedelta(days=7)

    # 拉取全厂符合时间/滞留条件的异常
    all_anoms = (
        db.query(BizDingtalkAnomaly)
        .filter(or_(BizDingtalkAnomaly.create_time >= cutoff, BizDingtalkAnomaly.status == "RUNNING"))
        .order_by(
            # RUNNING 优先，再按发起时间倒序
            (BizDingtalkAnomaly.status != "RUNNING").asc(),
            desc(BizDingtalkAnomaly.create_time),
        )
        .limit(80)
        .all()
    )

    selected_anoms = all_anoms
    scope_mode = "ALL_PLANT"

    if not include_all_workshops and role in ("TEAM_LEADER", "WORKSHOP_MANAGER") and workshop_code:
        ws_clean = workshop_code.strip()
        ws_matched = [
            a
            for a in all_anoms
            if (a.mapped_workshop_code and (a.mapped_workshop_code == ws_clean or ws_clean in a.mapped_workshop_code))
            or (a.workshop_name and (ws_clean in a.workshop_name or a.workshop_name in ws_clean))
        ]
        if ws_matched:
            selected_anoms = ws_matched
            scope_mode = "WORKSHOP"
        else:
            selected_anoms = all_anoms
            scope_mode = "ALL_FALLBACK"

    alerts = [_anomaly_to_marquee_item(a) for a in selected_anoms]

    # 融合规则引擎自动检出的主动异常预警（人员资质、加班超限、关键岗缺员/请假、设备故障/维修超时、良率）
    try:
        from app.services.alert_engine_service import get_rule_alerts_for_marquee
        rule_alerts = get_rule_alerts_for_marquee(db, role=role, workshop_code=workshop_code)
        alerts.extend(rule_alerts)
    except Exception as ex:
        logger.warning(f"加载预警引擎走马灯条目异常: {ex}")

    # 合并本系统人工发布的活跃走马灯公告
    manual_q = db.query(BizAlertMarquee).filter(BizAlertMarquee.is_active == True)
    if role == "TEAM_LEADER":
        manual_q = manual_q.filter(or_(BizAlertMarquee.scope_role == "ALL", BizAlertMarquee.scope_role == "TEAM_LEADER"))
    manual_rows = manual_q.order_by(BizAlertMarquee.id.desc()).limit(6).all()
    for m in manual_rows:
        alerts.append({
            "id": f"MANUAL-{m.id}",
            "source": "MANUAL",
            "type": m.alert_type or "系统公告",
            "category_group": "系统公告",
            "status": "ACTIVE",
            "status_label": "公告",
            "color": m.color or "#38bdf8",
            "content": m.content,
            "detail": m.detail or m.content,
            "created_by": m.created_by,
        })

    return alerts, scope_mode


def get_anomaly_detail_dict(db, instance_id: str):
    """按 instance_id 或 business_id 从本地库秒级读取完整 8D 异常详情与审批流"""
    ensure_anomaly_table()
    rec = (
        db.query(BizDingtalkAnomaly)
        .filter(or_(BizDingtalkAnomaly.instance_id == instance_id, BizDingtalkAnomaly.business_id == instance_id))
        .first()
    )
    if not rec:
        return None
    return {
        "instance_id": rec.instance_id,
        "business_id": rec.business_id,
        "process_name": rec.process_name,
        "title": rec.title,
        "status": rec.status,
        "status_label": "处理中" if rec.status == "RUNNING" else ("已结案" if rec.status == "COMPLETED" else "已终止"),
        "result": rec.result,
        "duration_min": rec.duration_min,
        "duration_text": _format_duration_cn(rec.duration_min),
        "create_time": rec.create_time.strftime("%Y-%m-%d %H:%M:%S") if rec.create_time else None,
        "finish_time": rec.finish_time.strftime("%Y-%m-%d %H:%M:%S") if rec.finish_time else None,
        "division_name": rec.division_name,
        "dept_name": rec.dept_name,
        "workshop_name": rec.workshop_name,
        "mapped_workshop_code": rec.mapped_workshop_code,
        "process_name_step": rec.process_name_step,
        "anomaly_type": rec.anomaly_type,
        "anomaly_theme": rec.anomaly_theme,
        "other_anomaly_note": rec.other_anomaly_note,
        "anomaly_level": rec.anomaly_level,
        "is_recurring": rec.is_recurring,
        "impact_hours": float(rec.impact_hours) if rec.impact_hours is not None else None,
        "report_date_str": rec.report_date_str,
        "order_no": rec.order_no,
        "batch_no": rec.batch_no,
        "material_code": rec.material_code,
        "equipment_code": rec.equipment_code,
        "defect_qty": rec.defect_qty,
        "originator_emp_id": rec.originator_emp_id,
        "originator_name": rec.originator_name,
        "resp_dept": rec.resp_dept,
        "resp_emp_id": rec.resp_emp_id,
        "resp_name": rec.resp_name,
        "has_related_resp": rec.has_related_resp,
        "related_resp_depts": rec.related_resp_depts or [],
        "related_resp_names": rec.related_resp_names,
        "qa_approver_name": rec.qa_approver_name,
        "anomaly_desc": rec.anomaly_desc,
        "preliminary_cause": rec.preliminary_cause,
        "temp_action": rec.temp_action,
        "root_cause": rec.root_cause,
        "long_term_action": rec.long_term_action,
        "expected_finish_date": rec.expected_finish_date,
        "applicant_confirm": rec.applicant_confirm,
        "qa_confirm": rec.qa_confirm,
        "close_confirm_time": rec.close_confirm_time,
        "photo_urls": rec.photo_urls or [],
        "attachments": rec.attachments or [],
        "operation_records": rec.operation_records or [],
        "active_tasks": rec.active_tasks or [],
        "kb_archived": bool(rec.kb_archived),
        "kb_doc_uid": rec.kb_doc_uid,
        "synced_at": rec.synced_at.strftime("%Y-%m-%d %H:%M:%S") if rec.synced_at else None,
    }


def get_anomaly_sync_status(db):
    ensure_anomaly_table()
    total = db.query(BizDingtalkAnomaly).count()
    running = db.query(BizDingtalkAnomaly).filter(BizDingtalkAnomaly.status == "RUNNING").count()
    completed = db.query(BizDingtalkAnomaly).filter(BizDingtalkAnomaly.status == "COMPLETED").count()
    archived = db.query(BizDingtalkAnomaly).filter(BizDingtalkAnomaly.kb_archived == True).count()
    cutoff = datetime.now() - timedelta(days=7)
    marquee_count = (
        db.query(BizDingtalkAnomaly)
        .filter(or_(BizDingtalkAnomaly.create_time >= cutoff, BizDingtalkAnomaly.status == "RUNNING"))
        .count()
    )

    cfgs = {
        c.config_key: c.config_value
        for c in db.query(SysConfig).filter(SysConfig.config_key.like("DT_ANOMALY_%")).all()
    }
    job = anomaly_scheduler.get_job("dingtalk_anomaly_sync_job") if anomaly_scheduler.running else None
    next_run = job.next_run_time.strftime("%Y-%m-%d %H:%M:%S") if (job and job.next_run_time) else None

    return {
        "local_total": total,
        "running_total": running,
        "completed_total": completed,
        "kb_archived_total": archived,
        "marquee_active_count": marquee_count,
        "last_sync_time": cfgs.get("DT_ANOMALY_LAST_SYNC_TIME", ""),
        "last_sync_status": cfgs.get("DT_ANOMALY_LAST_SYNC_STATUS", "PENDING"),
        "scheduler_running": bool(anomaly_scheduler.running and job is not None),
        "interval_minutes": 60,
        "next_run_time": next_run,
        "is_syncing_now": _anomaly_sync_lock.locked(),
    }


# ==============================================================================
# 每 1 小时定时同步调度器
# ==============================================================================

def scheduled_anomaly_sync_job():
    logger.info("触发钉钉《生产异常汇报》每小时定时同步任务...")
    try:
        sync_dingtalk_anomalies(mode="incremental")
    except Exception as e:
        logger.error(f"钉钉生产异常定时同步失败: {e}")


def init_dingtalk_anomaly_scheduler():
    if anomaly_scheduler.running:
        return
    ensure_anomaly_table()
    try:
        anomaly_scheduler.add_job(
            scheduled_anomaly_sync_job,
            trigger="interval",
            minutes=60,
            id="dingtalk_anomaly_sync_job",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        anomaly_scheduler.start()
        logger.info("钉钉《生产异常汇报》定时同步调度器已启动（每 60 分钟自动同步与归档）")
    except Exception as e:
        logger.error(f"初始化钉钉生产异常调度器异常: {e}")
