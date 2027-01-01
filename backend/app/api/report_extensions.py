"""
报表与考评扩展接口：
1. 月度考评汇总按车间提交 & 车间管理矩阵审批流（直属主管 -> 直属经理 -> 部门负责人，空节点自动跳过）
2. SAP 物料库存报表（同步、多维查询、近效期预警、Excel导出）
3. WIP 在制品报表（15列 + 绿/黄/白三色状态、入库量自动关联SAP 101收货、Excel导出）
"""
import io
import calendar
from datetime import datetime, date, timedelta
from flask import Blueprint, request, jsonify, send_file
from sqlalchemy import func, or_, desc
import openpyxl

from app.core.database import SessionLocal
from app.models.master_data import BaseEmployee, BaseWorkshop, BaseMaterial
from app.models.production import (
    BizEmployeeDailyGrade,
    BizGradingMonthlyBatch,
    BizGradingMonthlyItem,
    BizGradingApprovalLog,
    BizProductionOrder,
    BizProductionConfirmation,
)
from app.models.sap_sync import SapOdsMaterialInventory, SapOdsOrderOperation, SapOdsOperationStatus
from app.services.aphr_service import resolve_operator_personnel_scope
from app.services.workshop_mapping import resolve_material_workshop, load_workshop_mapping_context
from app.services.inventory_sync_service import sync_sap_material_inventory, fetch_order_receipt_qty_map
from app.api.report import _get_current_report_user

report_ext_bp = Blueprint("report_ext", __name__)


# ==============================================================================
# 1. 月度考评汇总按车间一键提交 & 车间管理矩阵审批流
# ==============================================================================
def _build_workshop_approval_chain(ws: BaseWorkshop):
    """根据车间管理矩阵解析审批链（直属主管 -> 直属经理 -> 部门负责人，为空自动跳过）"""
    chain = []
    if ws.supervisor_id and str(ws.supervisor_id).strip():
        chain.append({
            "step": len(chain) + 1,
            "level": "SUPERVISOR",
            "level_label": "直属主管",
            "approver_id": str(ws.supervisor_id).strip(),
            "approver_name": ws.supervisor_name or str(ws.supervisor_id).strip(),
        })
    if ws.manager_id and str(ws.manager_id).strip():
        cid = str(ws.manager_id).strip()
        if not chain or chain[-1]["approver_id"] != cid:
            chain.append({
                "step": len(chain) + 1,
                "level": "MANAGER",
                "level_label": "直属经理",
                "approver_id": cid,
                "approver_name": ws.manager_name or cid,
            })
    if ws.dept_head_id and str(ws.dept_head_id).strip():
        cid = str(ws.dept_head_id).strip()
        if not chain or chain[-1]["approver_id"] != cid:
            chain.append({
                "step": len(chain) + 1,
                "level": "DEPT_HEAD",
                "level_label": "部门负责人/总监",
                "approver_id": cid,
                "approver_name": ws.dept_head_name or cid,
            })
    return chain


def _serialize_batch(b: BizGradingMonthlyBatch, cur_emp_id: str = "", is_admin: bool = False):
    can_approve = (
        b.status == "PENDING"
        and (is_admin or (cur_emp_id and str(b.current_approver_id or "").strip() == cur_emp_id))
    )
    return {
        "id": b.id,
        "grade_month": b.grade_month,
        "workshop_code": b.workshop_code,
        "submitted_by": b.submitted_by,
        "submitted_by_name": b.submitted_by_name or b.submitted_by,
        "submitted_at": b.submitted_at.strftime("%Y-%m-%d %H:%M") if b.submitted_at else "",
        "status": b.status,
        "current_step": b.current_step,
        "current_approver_id": b.current_approver_id,
        "current_approver_name": b.current_approver_name,
        "current_approver_level": b.current_approver_level,
        "approval_chain": b.approval_chain_json or [],
        "employee_count": b.employee_count or 0,
        "avg_score": float(b.avg_score) if b.avg_score is not None else 80.0,
        "reject_reason": b.reject_reason or "",
        "aphr_sync_status": b.aphr_sync_status or "PENDING_SYNC",
        "approved_at": b.approved_at.strftime("%Y-%m-%d %H:%M") if b.approved_at else "",
        "can_approve": can_approve,
    }


@report_ext_bp.route("/grading/batches", methods=["GET"])
def list_grading_batches():
    db = SessionLocal()
    try:
        month_str = (request.args.get("month") or "").strip()
        only_my_pending = (request.args.get("only_my_pending") or "").lower() in ("1", "true")
        cur_user = _get_current_report_user(db)
        cur_emp_id = str(cur_user.employee_id or "").strip() if cur_user else ""
        is_admin = bool(cur_user and cur_user.role == "SYS_ADMIN")

        q = db.query(BizGradingMonthlyBatch)
        if month_str:
            q = q.filter(BizGradingMonthlyBatch.grade_month == month_str)
        if only_my_pending:
            q = q.filter(BizGradingMonthlyBatch.status == "PENDING")
            if not is_admin:
                q = q.filter(BizGradingMonthlyBatch.current_approver_id == cur_emp_id)

        batches = q.order_by(desc(BizGradingMonthlyBatch.id)).limit(200).all()

        # 统计当前用户待审总数
        pending_q = db.query(func.count(BizGradingMonthlyBatch.id)).filter(
            BizGradingMonthlyBatch.status == "PENDING"
        )
        if not is_admin:
            pending_q = pending_q.filter(BizGradingMonthlyBatch.current_approver_id == cur_emp_id)
        my_pending_count = int(pending_q.scalar() or 0)

        return jsonify({
            "my_pending_count": my_pending_count,
            "items": [_serialize_batch(b, cur_emp_id, is_admin) for b in batches],
        })
    finally:
        db.close()


@report_ext_bp.route("/grading/batches/submit", methods=["POST"])
def submit_grading_batch():
    db = SessionLocal()
    try:
        data = request.json or {}
        month_str = str(data.get("month") or "").strip()
        workshop_code = str(data.get("workshop_code") or "").strip()
        if not month_str or not workshop_code:
            return jsonify({"error": "请指定考评月份与车间"}), 400

        try:
            year, month = map(int, month_str.split("-"))
            start_date = date(year, month, 1)
            _, last_day = calendar.monthrange(year, month)
            end_date = date(year, month, last_day)
        except Exception:
            return jsonify({"error": "月份格式应为 YYYY-MM"}), 400

        ws = db.query(BaseWorkshop).filter(BaseWorkshop.workshop_code == workshop_code).first()
        if not ws:
            return jsonify({"error": f"未找到正式车间：{workshop_code}"}), 404

        # 检查是否已存在审批中或已通过的批次
        existing = (
            db.query(BizGradingMonthlyBatch)
            .filter(
                BizGradingMonthlyBatch.grade_month == month_str,
                BizGradingMonthlyBatch.workshop_code == workshop_code,
                BizGradingMonthlyBatch.status.in_(["PENDING", "APPROVED"]),
            )
            .first()
        )
        if existing:
            return jsonify({"error": f"【{workshop_code}】{month_str} 已提交审批（当前状态：{existing.status}），不可重复提交"}), 409

        cur_user = _get_current_report_user(db)
        submitter_id = (cur_user.employee_id or cur_user.username) if cur_user else "SYSTEM"
        submitter_name = (cur_user.name or submitter_id) if cur_user else "系统管理员"

        # 拉取该车间全部在职人员与当月每日评分
        emps = (
            db.query(BaseEmployee)
            .filter(BaseEmployee.status == "在职", BaseEmployee.workshop_code == workshop_code)
            .order_by(BaseEmployee.employee_id.asc())
            .all()
        )
        if not emps:
            return jsonify({"error": f"车间【{workshop_code}】暂无在职员工"}), 400

        emp_ids = [e.employee_id for e in emps]
        grades = (
            db.query(BizEmployeeDailyGrade)
            .filter(
                BizEmployeeDailyGrade.employee_id.in_(emp_ids),
                BizEmployeeDailyGrade.grade_date >= start_date,
                BizEmployeeDailyGrade.grade_date <= end_date,
            )
            .all()
        )
        grade_by_emp = {}
        for g in grades:
            s = g.score
            if s is not None and s >= 50:
                s = s - 86
            grade_by_emp.setdefault(g.employee_id, []).append({
                "date": str(g.grade_date),
                "score": s,
                "remark": (g.remark or "").strip(),
            })

        chain = _build_workshop_approval_chain(ws)
        now_dt = datetime.now()
        if chain:
            first_node = chain[0]
            batch_status = "PENDING"
            cur_step = 1
            cur_appr_id = first_node["approver_id"]
            cur_appr_name = first_node["approver_name"]
            cur_appr_lvl = first_node["level"]
            approved_at = None
            aphr_sync = "PENDING_SYNC"
        else:
            batch_status = "APPROVED"
            cur_step = 0
            cur_appr_id = None
            cur_appr_name = None
            cur_appr_lvl = None
            approved_at = now_dt
            aphr_sync = "READY_FOR_APHR"

        scores_sum = 0
        items_to_add = []
        for e in emps:
            elist = grade_by_emp.get(e.employee_id, [])
            delta = sum(int(x["score"]) for x in elist if isinstance(x["score"], (int, float)))
            m_score = 80 + delta
            scores_sum += m_score
            non_zero_details = [x for x in elist if x["score"] not in (0, None)]
            items_to_add.append({
                "employee_id": e.employee_id,
                "employee_name": e.name or e.employee_id,
                "total_delta": delta,
                "monthly_score": m_score,
                "remark_count": len(non_zero_details),
                "detail_json": non_zero_details,
            })

        batch = BizGradingMonthlyBatch(
            grade_month=month_str,
            workshop_code=workshop_code,
            submitted_by=submitter_id,
            submitted_by_name=submitter_name,
            submitted_at=now_dt,
            status=batch_status,
            current_step=cur_step,
            current_approver_id=cur_appr_id,
            current_approver_name=cur_appr_name,
            current_approver_level=cur_appr_lvl,
            approval_chain_json=chain,
            employee_count=len(emps),
            avg_score=round(scores_sum / len(emps), 2) if emps else 80.0,
            aphr_sync_status=aphr_sync,
            approved_at=approved_at,
        )
        db.add(batch)
        db.flush()

        for it in items_to_add:
            db.add(BizGradingMonthlyItem(
                batch_id=batch.id,
                grade_month=month_str,
                workshop_code=workshop_code,
                employee_id=it["employee_id"],
                employee_name=it["employee_name"],
                base_score=80,
                total_delta=it["total_delta"],
                monthly_score=it["monthly_score"],
                remark_count=it["remark_count"],
                detail_json=it["detail_json"],
            ))

        db.add(BizGradingApprovalLog(
            batch_id=batch.id,
            step_no=0,
            approver_level="SUBMITTER",
            approver_id=submitter_id,
            approver_name=submitter_name,
            action="SUBMIT",
            comment=f"提交【{workshop_code}】{month_str} 月度考评汇总（共 {len(emps)} 人）",
            acted_at=now_dt,
        ))
        db.commit()
        return jsonify({
            "message": "提交成功" + (f"，已送审至 {cur_appr_name}" if cur_appr_name else "（无上级节点，自动审批通过）"),
            "batch": _serialize_batch(batch, str(submitter_id), bool(cur_user and cur_user.role == "SYS_ADMIN")),
        })
    finally:
        db.close()


@report_ext_bp.route("/grading/batches/<int:batch_id>", methods=["GET"])
def get_grading_batch_detail(batch_id: int):
    db = SessionLocal()
    try:
        batch = db.query(BizGradingMonthlyBatch).filter(BizGradingMonthlyBatch.id == batch_id).first()
        if not batch:
            return jsonify({"error": "审批单不存在"}), 404
        cur_user = _get_current_report_user(db)
        cur_emp_id = str(cur_user.employee_id or "").strip() if cur_user else ""
        is_admin = bool(cur_user and cur_user.role == "SYS_ADMIN")

        items = (
            db.query(BizGradingMonthlyItem)
            .filter(BizGradingMonthlyItem.batch_id == batch_id)
            .order_by(BizGradingMonthlyItem.employee_id.asc())
            .all()
        )
        logs = (
            db.query(BizGradingApprovalLog)
            .filter(BizGradingApprovalLog.batch_id == batch_id)
            .order_by(BizGradingApprovalLog.id.asc())
            .all()
        )
        return jsonify({
            "batch": _serialize_batch(batch, cur_emp_id, is_admin),
            "items": [
                {
                    "employee_id": it.employee_id,
                    "employee_name": it.employee_name,
                    "base_score": it.base_score,
                    "total_delta": it.total_delta,
                    "monthly_score": it.monthly_score,
                    "remark_count": it.remark_count,
                    "details": it.detail_json or [],
                }
                for it in items
            ],
            "logs": [
                {
                    "step_no": lg.step_no,
                    "approver_level": lg.approver_level,
                    "approver_name": lg.approver_name,
                    "action": lg.action,
                    "comment": lg.comment or "",
                    "acted_at": lg.acted_at.strftime("%Y-%m-%d %H:%M") if lg.acted_at else "",
                }
                for lg in logs
            ],
        })
    finally:
        db.close()


@report_ext_bp.route("/grading/batches/<int:batch_id>/approve", methods=["POST"])
def approve_grading_batch(batch_id: int):
    db = SessionLocal()
    try:
        batch = db.query(BizGradingMonthlyBatch).filter(BizGradingMonthlyBatch.id == batch_id).first()
        if not batch:
            return jsonify({"error": "审批单不存在"}), 404
        if batch.status != "PENDING":
            return jsonify({"error": f"当前状态为 {batch.status}，无法审批"}), 400

        cur_user = _get_current_report_user(db)
        cur_emp_id = str(cur_user.employee_id or "").strip() if cur_user else ""
        cur_name = (cur_user.name or cur_emp_id or "管理员") if cur_user else "管理员"
        is_admin = bool(cur_user and cur_user.role == "SYS_ADMIN")
        if not is_admin and cur_emp_id != str(batch.current_approver_id or "").strip():
            return jsonify({"error": "您不是当前审批节点负责人，无权审批"}), 403

        comment = str((request.json or {}).get("comment") or "同意").strip()
        chain = batch.approval_chain_json or []
        now_dt = datetime.now()

        db.add(BizGradingApprovalLog(
            batch_id=batch.id,
            step_no=batch.current_step or 1,
            approver_level=batch.current_approver_level or "APPROVER",
            approver_id=cur_emp_id or "SYS_ADMIN",
            approver_name=cur_name,
            action="APPROVE",
            comment=comment,
            acted_at=now_dt,
        ))

        next_idx = int(batch.current_step or 1)  # 1-based step -> next index in 0-based chain
        if next_idx < len(chain):
            nxt = chain[next_idx]
            batch.current_step = next_idx + 1
            batch.current_approver_id = nxt["approver_id"]
            batch.current_approver_name = nxt["approver_name"]
            batch.current_approver_level = nxt["level"]
            msg = f"已审批通过，流转至下一节点：{nxt['approver_name']}（{nxt.get('level_label', '')}）"
        else:
            batch.status = "APPROVED"
            batch.current_approver_id = None
            batch.current_approver_name = None
            batch.current_approver_level = None
            batch.approved_at = now_dt
            batch.aphr_sync_status = "READY_FOR_APHR"
            msg = "终审通过！已归档待回写 APHR 一线员工考核"

        db.commit()
        return jsonify({"message": msg, "batch": _serialize_batch(batch, cur_emp_id, is_admin)})
    finally:
        db.close()


@report_ext_bp.route("/grading/batches/<int:batch_id>/reject", methods=["POST"])
def reject_grading_batch(batch_id: int):
    db = SessionLocal()
    try:
        batch = db.query(BizGradingMonthlyBatch).filter(BizGradingMonthlyBatch.id == batch_id).first()
        if not batch:
            return jsonify({"error": "审批单不存在"}), 404
        if batch.status != "PENDING":
            return jsonify({"error": f"当前状态为 {batch.status}，无法驳回"}), 400

        cur_user = _get_current_report_user(db)
        cur_emp_id = str(cur_user.employee_id or "").strip() if cur_user else ""
        cur_name = (cur_user.name or cur_emp_id or "管理员") if cur_user else "管理员"
        is_admin = bool(cur_user and cur_user.role == "SYS_ADMIN")
        if not is_admin and cur_emp_id != str(batch.current_approver_id or "").strip():
            return jsonify({"error": "您不是当前审批节点负责人，无权驳回"}), 403

        reason = str((request.json or {}).get("reason") or "").strip()
        if not reason:
            return jsonify({"error": "驳回时必须填写驳回原因"}), 400

        now_dt = datetime.now()
        batch.status = "REJECTED"
        batch.reject_reason = reason
        batch.current_approver_id = None
        batch.current_approver_name = None
        batch.current_approver_level = None

        db.add(BizGradingApprovalLog(
            batch_id=batch.id,
            step_no=batch.current_step or 1,
            approver_level=batch.current_approver_level or "APPROVER",
            approver_id=cur_emp_id or "SYS_ADMIN",
            approver_name=cur_name,
            action="REJECT",
            comment=reason,
            acted_at=now_dt,
        ))
        db.commit()
        return jsonify({"message": "已驳回，该车间考评已解锁可修改重提", "batch": _serialize_batch(batch, cur_emp_id, is_admin)})
    finally:
        db.close()


# ==============================================================================
# 2. SAP 物料库存报表（基于 sap_ods_material_inventory）
# ==============================================================================
def _build_inventory_query(db, args):
    q = db.query(SapOdsMaterialInventory)
    factory_no = (args.get("factory_no") or "").strip()
    workshop_code = (args.get("workshop_code") or "").strip()
    inv_loc = (args.get("inventory_location") or "").strip()
    inv_type = (args.get("inventory_type") or "").strip()
    keyword = (args.get("keyword") or "").strip()
    expiry_filter = (args.get("expiry_filter") or "").strip()  # expired / 30 / 90

    if factory_no:
        q = q.filter(SapOdsMaterialInventory.factory_no == factory_no)
    if workshop_code:
        q = q.filter(SapOdsMaterialInventory.workshop_code == workshop_code)
    if inv_loc:
        q = q.filter(SapOdsMaterialInventory.inventory_location == inv_loc)
    if inv_type:
        q = q.filter(SapOdsMaterialInventory.inventory_type == inv_type)
    if keyword:
        like_kw = f"%{keyword}%"
        q = q.filter(or_(
            SapOdsMaterialInventory.material_code.like(like_kw),
            SapOdsMaterialInventory.material_desc.like(like_kw),
            SapOdsMaterialInventory.batch_no.like(like_kw),
        ))
    today_s = date.today().strftime("%Y-%m-%d")
    if expiry_filter == "expired":
        q = q.filter(SapOdsMaterialInventory.expiry_date != "", SapOdsMaterialInventory.expiry_date < today_s)
    elif expiry_filter in ("30", "90"):
        end_s = (date.today() + timedelta(days=int(expiry_filter))).strftime("%Y-%m-%d")
        q = q.filter(
            SapOdsMaterialInventory.expiry_date != "",
            SapOdsMaterialInventory.expiry_date >= today_s,
            SapOdsMaterialInventory.expiry_date <= end_s,
        )
    return q


@report_ext_bp.route("/inventory/options", methods=["GET"])
def get_inventory_options():
    db = SessionLocal()
    try:
        factories = [r[0] for r in db.query(SapOdsMaterialInventory.factory_no).distinct().order_by(SapOdsMaterialInventory.factory_no).all() if r[0]]
        workshops = [r[0] for r in db.query(BaseWorkshop.workshop_code).filter(BaseWorkshop.is_active == True).order_by(BaseWorkshop.workshop_code).all() if r[0]]
        locations = [
            {"code": r[0], "name": r[1] or r[0]}
            for r in db.query(SapOdsMaterialInventory.inventory_location, SapOdsMaterialInventory.inventory_location_name)
            .distinct()
            .order_by(SapOdsMaterialInventory.inventory_location)
            .limit(200)
            .all()
            if r[0]
        ]
        inv_types = [r[0] for r in db.query(SapOdsMaterialInventory.inventory_type).distinct().order_by(SapOdsMaterialInventory.inventory_type).all() if r[0]]
        snap_date = db.query(func.max(SapOdsMaterialInventory.snapshot_date)).scalar() or ""
        return jsonify({
            "snapshot_date": snap_date,
            "factories": factories,
            "workshops": workshops,
            "locations": locations,
            "inventory_types": inv_types,
        })
    finally:
        db.close()


@report_ext_bp.route("/inventory", methods=["GET"])
def get_material_inventory_report():
    db = SessionLocal()
    try:
        page = max(1, int(request.args.get("page", 1)))
        page_size = min(200, max(10, int(request.args.get("page_size", 50))))
        q = _build_inventory_query(db, request.args)

        total = q.count()
        agg = q.with_entities(
            func.count(func.distinct(SapOdsMaterialInventory.material_code)),
            func.coalesce(func.sum(SapOdsMaterialInventory.quantity), 0),
            func.max(SapOdsMaterialInventory.snapshot_date),
        ).first()
        today_s = date.today().strftime("%Y-%m-%d")
        d30_s = (date.today() + timedelta(days=30)).strftime("%Y-%m-%d")
        expiring_cnt = q.filter(
            SapOdsMaterialInventory.expiry_date != "",
            SapOdsMaterialInventory.expiry_date <= d30_s,
        ).count()

        rows = (
            q.order_by(SapOdsMaterialInventory.factory_no.asc(), SapOdsMaterialInventory.material_code.asc(), SapOdsMaterialInventory.batch_no.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        items = []
        for r in rows:
            exp_status = "正常"
            if r.expiry_date:
                if r.expiry_date < today_s:
                    exp_status = "已过期"
                elif r.expiry_date <= d30_s:
                    exp_status = "30天内到期"
            items.append({
                "id": r.id,
                "snapshot_date": r.snapshot_date,
                "factory_no": r.factory_no,
                "workshop_code": r.workshop_code or "-",
                "material_code": r.material_code,
                "material_desc": r.material_desc or "-",
                "inventory_location": r.inventory_location or "-",
                "inventory_location_name": r.inventory_location_name or "",
                "batch_no": r.batch_no or "-",
                "inventory_type": r.inventory_type or "-",
                "quantity": float(r.quantity or 0),
                "unit": r.unit or "PC",
                "expiry_date": r.expiry_date or "-",
                "first_receipt_date": r.first_receipt_date or "-",
                "manufacture_date": r.manufacture_date or "-",
                "expiry_status": exp_status,
            })

        return jsonify({
            "total": total,
            "page": page,
            "page_size": page_size,
            "summary": {
                "snapshot_date": agg[2] or "",
                "sku_count": int(agg[0] or 0),
                "total_qty": round(float(agg[1] or 0), 2),
                "record_count": total,
                "expiring_30d_count": expiring_cnt,
            },
            "items": items,
        })
    finally:
        db.close()


@report_ext_bp.route("/inventory/sync", methods=["POST"])
def trigger_inventory_sync():
    res = sync_sap_material_inventory()
    if res.get("status") == "error":
        return jsonify(res), 500
    return jsonify(res)


@report_ext_bp.route("/inventory/export", methods=["GET"])
def export_material_inventory():
    db = SessionLocal()
    try:
        q = _build_inventory_query(db, request.args)
        rows = q.order_by(SapOdsMaterialInventory.factory_no.asc(), SapOdsMaterialInventory.material_code.asc()).limit(10000).all()
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "SAP物料库存报表"
        ws.append(["快照日期", "工厂", "归属车间", "物料编码", "物料描述", "库位", "库位名称", "批次号", "库存类型", "库存数量", "单位", "失效日期", "首次入库日期", "生产日期"])
        for r in rows:
            ws.append([
                r.snapshot_date, r.factory_no, r.workshop_code or "", r.material_code,
                r.material_desc or "", r.inventory_location or "", r.inventory_location_name or "",
                r.batch_no or "", r.inventory_type or "", float(r.quantity or 0), r.unit or "PC",
                r.expiry_date or "", r.first_receipt_date or "", r.manufacture_date or "",
            ])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=f"SAP物料库存报表_{date.today().strftime('%Y%m%d')}.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    finally:
        db.close()


# ==============================================================================
# 3. WIP 在制品报表（15 列 + 绿/黄/白三色状态，放入报表区）
# ==============================================================================
def _build_wip_rows(db, args):
    cur_user = _get_current_report_user(db)
    scope = resolve_operator_personnel_scope(db, cur_user)
    allowed_ws = scope.get("allowed_workshops")  # None means all

    req_ws = (args.get("workshop_code") or "").strip()
    req_bu = (args.get("business_unit") or "").strip()
    req_status = (args.get("status") or "").strip()
    keyword = (args.get("keyword") or "").strip()
    start_date = (args.get("start_date") or "").strip()
    end_date = (args.get("end_date") or "").strip()
    include_completed = (args.get("include_completed") or "").lower() in ("1", "true")

    # 若传了事业部，先求该事业部下属车间
    bu_ws_set = None
    if req_bu:
        bu_ws_set = {
            w.workshop_code
            for w in db.query(BaseWorkshop).filter(BaseWorkshop.business_units.like(f"%{req_bu}%")).all()
        }

    q = db.query(BizProductionOrder)
    if not include_completed:
        q = q.filter(or_(
            BizProductionOrder.status.is_(None),
            BizProductionOrder.status.notin_(["CLOSED", "DELETED", "TECO", "已关闭", "已删除"]),
        ))
    if start_date:
        q = q.filter(BizProductionOrder.plan_start_time >= start_date)
    if end_date:
        q = q.filter(BizProductionOrder.plan_start_time <= end_date + " 23:59:59")
    if keyword:
        lk = f"%{keyword}%"
        q = q.filter(or_(
            BizProductionOrder.order_code.like(lk),
            BizProductionOrder.material_code.like(lk),
            BizProductionOrder.batch_no.like(lk),
            BizProductionOrder.work_centers.like(lk),
        ))

    orders = q.order_by(desc(BizProductionOrder.plan_start_time), desc(BizProductionOrder.order_code)).limit(1200).all()
    if not orders:
        return [], {"total_orders": 0, "green_count": 0, "yellow_count": 0, "white_count": 0, "total_order_qty": 0, "total_qualified_qty": 0}

    ws_ctx = load_workshop_mapping_context(db)
    mat_codes = list({o.material_code for o in orders if o.material_code})
    mat_map = {}
    if mat_codes:
        for m in db.query(BaseMaterial).filter(BaseMaterial.material_code.in_(mat_codes)).all():
            mat_map[(m.factory_no, m.material_code)] = m
            if m.material_code not in mat_map:
                mat_map[m.material_code] = m

    # 过滤车间权限 & 筛选条件
    filtered_orders = []
    for o in orders:
        m = mat_map.get((o.factory_no, o.material_code)) or mat_map.get(o.material_code)
        ws_code = resolve_material_workshop(
            material_code=o.material_code,
            factory_no=o.factory_no,
            work_center_code=o.work_centers,
            ctx=ws_ctx,
        ) or (m.workshop_code if m else "") or ""
        if allowed_ws is not None and ws_code not in allowed_ws:
            continue
        if bu_ws_set is not None and ws_code not in bu_ws_set:
            continue
        if req_ws and ws_code != req_ws:
            continue
        filtered_orders.append((o, m, ws_code))

    if not filtered_orders:
        return [], {"total_orders": 0, "green_count": 0, "yellow_count": 0, "white_count": 0, "total_order_qty": 0, "total_qualified_qty": 0}

    ord_codes = [o.order_code for o, _, _ in filtered_orders]

    # 聚合每张订单的末道有效报工产出 & 最新报工工序
    conf_rows = (
        db.query(
            BizProductionConfirmation.order_code,
            BizProductionConfirmation.operation_activity,
            BizProductionConfirmation.process_name,
            func.sum(BizProductionConfirmation.yield_quantity).label("y_qty"),
            func.sum(BizProductionConfirmation.scrap_quantity).label("s_qty"),
            func.max(BizProductionConfirmation.posting_date).label("last_dt"),
        )
        .filter(
            BizProductionConfirmation.order_code.in_(ord_codes),
            or_(BizProductionConfirmation.cancel_flag.is_(None), BizProductionConfirmation.cancel_flag.in_(["", "N", "0"])),
            or_(BizProductionConfirmation.reversed_flag.is_(None), BizProductionConfirmation.reversed_flag.in_(["", "N", "0"])),
        )
        .group_by(
            BizProductionConfirmation.order_code,
            BizProductionConfirmation.operation_activity,
            BizProductionConfirmation.process_name,
        )
        .all()
    )
    order_conf_ops = {}
    for r in conf_rows:
        order_conf_ops.setdefault(r.order_code, []).append(r)

    # 拉取每张订单当前激活工序名称（作为 WIP 实时状态）
    op_rows = (
        db.query(
            SapOdsOrderOperation.order_no,
            SapOdsOrderOperation.operation_line,
            SapOdsOrderOperation.operation_des,
        )
        .filter(SapOdsOrderOperation.order_no.in_(ord_codes))
        .order_by(SapOdsOrderOperation.order_no.asc(), SapOdsOrderOperation.operation_line.asc())
        .all()
    )
    op_des_map = {}
    for r in op_rows:
        op_des_map.setdefault(r.order_no, []).append((str(r.operation_line or ""), str(r.operation_des or "")))

    op_st_rows = (
        db.query(
            SapOdsOperationStatus.order_number,
            SapOdsOperationStatus.operation_number,
            SapOdsOperationStatus.primary_status,
        )
        .filter(SapOdsOperationStatus.order_number.in_(ord_codes))
        .all()
    )
    op_st_map = {}
    for r in op_st_rows:
        op_st_map[(r.order_number, str(r.operation_number or ""))] = r.primary_status or ""

    # 从 SAP 101 收货表拉取入库量（单次批量查询）
    receipt_map = fetch_order_receipt_qty_map(db, ord_codes[:500])

    rows = []
    cnt_green = cnt_yellow = cnt_white = 0
    sum_order_qty = 0.0
    sum_qual_qty = 0.0

    for o, m, ws_code in filtered_orders:
        order_qty = float(o.target_quantity or 0)
        ops_conf = order_conf_ops.get(o.order_code, [])
        ops_conf_sorted = sorted(ops_conf, key=lambda x: str(x.operation_activity or ""))
        last_conf = ops_conf_sorted[-1] if ops_conf_sorted else None
        qual_qty = float(last_conf.y_qty or 0) if last_conf else None
        receipt_qty = receipt_map.get(o.order_code) or receipt_map.get(o.order_code.lstrip("0"))

        # 判定当前 WIP 状态与色阶（绿=待入库/报检中，黄=生产/检验中，白=待生产）
        wip_status = "待生产"
        tier = "white"
        order_ops = op_des_map.get(o.order_code, [])
        current_op_name = ""
        if order_ops:
            # 找到第一道尚未完全确认(CNF)的工序作为当前所在工序
            for op_no, op_name in order_ops:
                st = op_st_map.get((o.order_code, op_no), "")
                if st not in ("CONFIRMED", "CNF", "TECO", "CLOSED"):
                    current_op_name = op_name
                    break
            if not current_op_name:
                current_op_name = "待入库"

        if receipt_qty and receipt_qty > 0 and order_qty > 0 and receipt_qty >= order_qty * 0.9:
            wip_status = "待入库"
            tier = "green"
        elif current_op_name == "待入库" or (o.sap_status_codes and "DLV" in o.sap_status_codes):
            wip_status = "待入库"
            tier = "green"
        elif any(k in current_op_name for k in ("入库", "报检", "终检", "放行")):
            wip_status = "报检中" if "检" in current_op_name else "待入库"
            tier = "green"
        elif ops_conf_sorted or (o.sap_status_codes and ("PCNF" in o.sap_status_codes or "CNF" in o.sap_status_codes)):
            wip_status = f"{current_op_name}中" if current_op_name and not current_op_name.endswith("中") else (current_op_name or "生产中")
            tier = "yellow"
        else:
            wip_status = "待生产"
            tier = "white"

        if req_status and req_status != tier and req_status not in wip_status:
            continue

        yield_rate_str = ""
        if qual_qty is not None and order_qty > 0:
            yield_rate_str = f"{round(min(100.0, qual_qty / order_qty * 100), 1)}%"

        mat_desc = (m.material_desc if m else "") or ""
        spec = (m.dimension if m and m.dimension else "") or (mat_desc.split()[-1] if " " in mat_desc else "")
        prod_date = str(o.plan_start_time)[:10] if o.plan_start_time else (str(o.release_date)[:10] if o.release_date else "")

        if tier == "green":
            cnt_green += 1
        elif tier == "yellow":
            cnt_yellow += 1
        else:
            cnt_white += 1
        sum_order_qty += order_qty
        if qual_qty:
            sum_qual_qty += qual_qty

        rows.append({
            "production_date": prod_date,
            "order_code": o.order_code.lstrip("0") or o.order_code,
            "raw_order_code": o.order_code,
            "workshop_code": ws_code or "-",
            "product_spec": spec or "-",
            "product_name": mat_desc or o.material_code,
            "bare_balloon_batch": "",       # 待业务确认来源
            "batch_no": o.batch_no or "-",
            "order_qty": round(order_qty, 2),
            "qualified_qty": round(qual_qty, 2) if qual_qty is not None else "",
            "receipt_qty": round(float(receipt_qty), 2) if receipt_qty is not None else "",
            "yield_rate": yield_rate_str,
            "status": wip_status,
            "status_tier": tier,
            "material_code": o.material_code or "-",
            "customer_material_no": "",     # 待业务确认来源
            "inspect_date": "",             # 待业务确认来源
            "machine_no": "",               # 待业务确认来源
        })

    # 排序：绿色(待入库/报检中) -> 黄色(生产/检验中) -> 白色(待生产)
    tier_rank = {"green": 0, "yellow": 1, "white": 2}
    rows.sort(key=lambda r: (tier_rank.get(r["status_tier"], 9), r["production_date"] or "9999", r["order_code"]))

    summary = {
        "total_orders": len(rows),
        "green_count": cnt_green,
        "yellow_count": cnt_yellow,
        "white_count": cnt_white,
        "total_order_qty": round(sum_order_qty, 0),
        "total_qualified_qty": round(sum_qual_qty, 0),
    }
    return rows, summary


@report_ext_bp.route("/wip", methods=["GET"])
def get_wip_report():
    db = SessionLocal()
    try:
        rows, summary = _build_wip_rows(db, request.args)
        page = max(1, int(request.args.get("page", 1)))
        page_size = min(200, max(10, int(request.args.get("page_size", 50))))
        total = len(rows)
        paged = rows[(page - 1) * page_size : page * page_size]
        return jsonify({
            "total": total,
            "page": page,
            "page_size": page_size,
            "summary": summary,
            "items": paged,
        })
    finally:
        db.close()


@report_ext_bp.route("/wip/export", methods=["GET"])
def export_wip_report():
    db = SessionLocal()
    try:
        rows, _ = _build_wip_rows(db, request.args)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "WIP在制品报表"
        ws.append(["生产日期", "生产订单", "所属车间", "产品规格", "产品名称", "裸球囊批次", "生产批次", "订单数量", "合格量", "入库量", "合格率", "状态", "物料编码", "客户料号", "报检日期", "机台"])
        for r in rows:
            ws.append([
                r["production_date"], r["order_code"], r["workshop_code"], r["product_spec"],
                r["product_name"], r["bare_balloon_batch"], r["batch_no"], r["order_qty"],
                r["qualified_qty"], r["receipt_qty"], r["yield_rate"], r["status"],
                r["material_code"], r["customer_material_no"], r["inspect_date"], r["machine_no"],
            ])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=f"WIP在制品报表_{date.today().strftime('%Y%m%d')}.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    finally:
        db.close()
