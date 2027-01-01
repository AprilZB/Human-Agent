from flask import Blueprint, jsonify, request, send_file
from sqlalchemy import func, or_, and_
from datetime import datetime, timedelta
import calendar
from app.core.database import SessionLocal
from app.models.production import BizProductionOrder, BizProductionConfirmation, BizEmployeeAttendance, BizEmployeeDailyGrade
from app.models.master_data import BaseEmployee, BaseMaterial

report_bp = Blueprint('report', __name__)

def clean_dict(d):
    ret = d.__dict__.copy()
    ret.pop('_sa_instance_state', None)
    for k, v in ret.items():
        if hasattr(v, 'isoformat'):
            ret[k] = v.isoformat()
        elif isinstance(v, (bool, int)):
            ret[k] = v
        elif hasattr(v, '__float__'):
            ret[k] = float(v)
    return ret

def _calc_workshop_efficiency_index(
    db,
    workshop_code: str,
    start_date_str: str,
    end_date_str: str,
    actual_inbound: float,
    inbound_by_material: dict = None,
) -> dict:
    """
    计算车间效率系数：
      效率系数 = 实际入库 / 车间员工出勤工时 × 效率系数
    支持双层级系数：
      - 优先按物料主数据 base_material.efficiency_coefficient 分物料加权求和：sum(物料实际入库 × 物料系数) / 车间出勤工时；
      - 未维护物料级系数时，回退使用车间级 base_workshop.efficiency_coefficient（如后部备件=0.18、中包装车间=0.172）。
    """
    from app.models.master_data import BaseWorkshop
    from app.services.workshop_mapping import get_material_efficiency_map

    ws_code = (workshop_code or "").strip()
    if not ws_code:
        return {
            "efficiency_index": None,
            "workshop_coef": None,
            "attendance_hours": 0.0,
            "efficiency_hint": "请选择具体车间计算",
        }

    ws = db.query(BaseWorkshop).filter(BaseWorkshop.workshop_code == ws_code).first()
    ws_coef = float(ws.efficiency_coefficient) if (ws and ws.efficiency_coefficient is not None) else None

    mat_coef_map = {}
    if inbound_by_material:
        mat_coef_map = get_material_efficiency_map(db, list(inbound_by_material.keys()))

    if ws_coef is None and not mat_coef_map:
        return {
            "efficiency_index": None,
            "workshop_coef": None,
            "attendance_hours": 0.0,
            "efficiency_hint": f"车间【{ws_code}】暂未维护效率系数",
        }

    emps = (
        db.query(BaseEmployee.employee_id)
        .filter(
            BaseEmployee.status == "在职",
            BaseEmployee.workshop_code == ws_code,
        )
        .all()
    )
    eids = [e[0] for e in emps]
    att_hours = 0.0
    if eids:
        att_q = db.query(BizEmployeeAttendance).filter(BizEmployeeAttendance.employee_id.in_(eids))
        if start_date_str:
            att_q = att_q.filter(BizEmployeeAttendance.attendance_date >= start_date_str[:10])
        if end_date_str:
            att_q = att_q.filter(BizEmployeeAttendance.attendance_date <= end_date_str[:10])
        for a in att_q.all():
            pin = a.actual_punch_in
            pout = a.actual_punch_out
            if isinstance(pin, datetime) and isinstance(pout, datetime) and pout > pin:
                raw_h = (pout - pin).total_seconds() / 3600.0
                if a.is_holiday:
                    att_hours += raw_h
                else:
                    att_hours += max(0.0, raw_h - 1.25)

    att_hours = round(att_hours, 2)
    if att_hours <= 0:
        return {
            "efficiency_index": None,
            "workshop_coef": ws_coef,
            "attendance_hours": 0.0,
            "efficiency_hint": f"系数 {ws_coef if ws_coef is not None else '物料级'}，筛选期暂无出勤工时",
        }

    if mat_coef_map and inbound_by_material:
        weighted_sum = 0.0
        used_mat_cnt = 0
        for mc, qty in inbound_by_material.items():
            c = mat_coef_map.get(mc)
            if c is not None:
                used_mat_cnt += 1
                weighted_sum += float(qty or 0.0) * c
            elif ws_coef is not None:
                weighted_sum += float(qty or 0.0) * ws_coef
        eff_val = round(weighted_sum / att_hours, 4)
        return {
            "efficiency_index": eff_val,
            "workshop_coef": ws_coef,
            "attendance_hours": att_hours,
            "efficiency_hint": f"按物料系数({used_mat_cnt}项)加权 / 出勤 {att_hours}H",
        }

    eff_val = round((float(actual_inbound or 0.0) / att_hours) * ws_coef, 4)
    return {
        "efficiency_index": eff_val,
        "workshop_coef": ws_coef,
        "attendance_hours": att_hours,
        "efficiency_hint": f"实际入库 {round(float(actual_inbound or 0), 2)} / 出勤 {att_hours}H × 系数 {ws_coef}",
    }


@report_bp.route("/production/options", methods=["GET"])
def get_production_report_options():
    """返回生产报表筛选选项：工厂列表、本系统正式车间（含物料归属数与已映射SAP工作中心）及SAP工作中心清单"""
    from app.models.master_data import BaseWorkshop
    from app.services.workshop_mapping import (
        get_all_workshop_sap_mappings,
        get_distinct_sap_work_centers,
        get_workshop_material_counts,
    )

    db = SessionLocal()
    try:
        fac_rows = (
            db.query(BizProductionOrder.factory_no)
            .filter(BizProductionOrder.factory_no.isnot(None), BizProductionOrder.factory_no != "")
            .distinct()
            .order_by(BizProductionOrder.factory_no.asc())
            .all()
        )
        factories = [r[0] for r in fac_rows]

        ws_map = get_all_workshop_sap_mappings(db)
        mat_cnt_map = get_workshop_material_counts(db)
        workshops = []
        for w in db.query(BaseWorkshop).order_by(BaseWorkshop.workshop_code.asc()).all():
            wcs = ws_map.get(w.workshop_code, [])
            mcnt = mat_cnt_map.get(w.workshop_code, 0)
            workshops.append({
                "workshop_code": w.workshop_code,
                "workshop_name": w.workshop_name or w.workshop_code,
                "sap_work_centers": wcs,
                "mapped_count": len(wcs),
                "material_count": mcnt,
            })

        sap_work_centers = get_distinct_sap_work_centers(db, limit=200)
        return jsonify({
            "factories": factories,
            "workshops": workshops,
            "sap_work_centers": sap_work_centers,
        })
    finally:
        db.close()


@report_bp.route("/production", methods=["GET"])
def get_production_report():
    """
    生产报表（基于生产订单 + 报工确认 + 订单状态联合查询，支持按工厂/正式车间/SAP工作中心分页与筛选期全局KPI聚合）。
    口径说明：
    - 剔除已冲销（reversed_flag='Y'）与取消抵消（cancel_flag='Y'）的报工记录；
    - 多工序订单的“报工良品”取该订单末道有有效报工工序的累计良品（避免每道工序重复累加导致达成率虚高）；
    - “报工废品”汇总该订单全部工序的有效报废之和；
    - 按正式车间（workshop_code）筛选时，通过 BaseWorkshop.sap_work_center_code 及 BaseWorkshopAlias(SAP) 映射为 SAP 工作中心集合进行精准过滤。
    """
    from app.models.sap_sync import SapOdsOrderOperation
    from app.services.workshop_mapping import (
        resolve_workshop_order_filter,
        get_sap_wc_to_workshop_map,
        parse_work_center_codes,
    )

    db = SessionLocal()
    try:
        start_date = (request.args.get('start_date') or '').strip()
        end_date = (request.args.get('end_date') or '').strip()
        product_code = (request.args.get('product_code') or '').strip()
        factory_no = (request.args.get('factory_no') or '').strip()
        workshop_code = (request.args.get('workshop_code') or '').strip()
        work_center = (request.args.get('work_center') or '').strip().upper()
        status = (request.args.get('status') or '').strip()
        page = max(int(request.args.get('page', 1)), 1)
        size = min(max(int(request.args.get('size', 50)), 10), 200)

        q = db.query(BizProductionOrder)
        if start_date:
            q = q.filter(BizProductionOrder.plan_start_time >= start_date)
        if end_date:
            q = q.filter(BizProductionOrder.plan_start_time <= (end_date + " 23:59:59"))
        if factory_no:
            q = q.filter(BizProductionOrder.factory_no == factory_no)
        if status:
            q = q.filter(or_(
                BizProductionOrder.status == status,
                BizProductionOrder.sap_status_codes.like(f"%{status}%"),
            ))
        if product_code:
            q = q.filter(or_(
                BizProductionOrder.material_code.like(f"%{product_code}%"),
                BizProductionOrder.order_code.like(f"%{product_code}%"),
            ))

        unmapped_workshop = False
        mapping_hint = ""
        if workshop_code:
            mode, mat_codes, mapped_wcs = resolve_workshop_order_filter(db, workshop_code)
            if mode == "material":
                q = q.filter(BizProductionOrder.material_code.in_(mat_codes))
            elif mode == "work_center":
                wc_order_subq = (
                    db.query(SapOdsOrderOperation.order_no)
                    .filter(SapOdsOrderOperation.work_center.in_(mapped_wcs))
                    .distinct()
                    .subquery()
                )
                q = q.filter(BizProductionOrder.order_code.in_(wc_order_subq))
            else:
                unmapped_workshop = True
                mapping_hint = (
                    f"车间【{workshop_code}】尚未在「物料档案」维护所属车间，也未在「车间与管理矩阵」配置 SAP 工作中心。"
                )
                return jsonify({
                    "total": 0,
                    "page": page,
                    "size": size,
                    "unmapped_workshop": True,
                    "mapping_hint": mapping_hint,
                    "summary": {
                        "total_orders": 0,
                        "total_target": 0,
                        "total_actual_output": 0,
                        "total_completed": 0,
                        "total_scrap": 0,
                        "achievement_rate": 0.0,
                        "yield_rate": None,
                        "efficiency_index": None,
                        "workshop_coef": None,
                        "attendance_hours": 0.0,
                        "efficiency_hint": "暂未配置映射",
                    },
                    "records": [],
                })
        elif work_center:
            wc_order_subq = (
                db.query(SapOdsOrderOperation.order_no)
                .filter(SapOdsOrderOperation.work_center == work_center)
                .distinct()
                .subquery()
            )
            q = q.filter(BizProductionOrder.order_code.in_(wc_order_subq))

        total = q.count()

        # 筛选期全局 KPI 聚合（单条 SQL 汇总，不依赖单页数据）
        order_subq = q.with_entities(
            BizProductionOrder.order_code.label("order_code"),
            BizProductionOrder.material_code.label("material_code"),
            BizProductionOrder.target_quantity.label("target_quantity"),
        ).subquery()

        total_target_period = float(
            db.query(func.coalesce(func.sum(order_subq.c.target_quantity), 0)).scalar() or 0
        )

        # 按 (order_code, operation_activity) 聚合筛选期全部有效报工（一次性SQL，毫秒级）
        per_op_rows = (
            db.query(
                BizProductionConfirmation.order_code,
                order_subq.c.material_code,
                BizProductionConfirmation.operation_activity,
                func.coalesce(func.sum(BizProductionConfirmation.yield_quantity), 0).label("y_sum"),
                func.coalesce(func.sum(BizProductionConfirmation.scrap_quantity), 0).label("s_sum"),
            )
            .join(order_subq, BizProductionConfirmation.order_code == order_subq.c.order_code)
            .filter(
                BizProductionConfirmation.reversed_flag == 'N',
                BizProductionConfirmation.cancel_flag == 'N',
            )
            .group_by(BizProductionConfirmation.order_code, order_subq.c.material_code, BizProductionConfirmation.operation_activity)
            .all()
        )

        # 按订单归集：末道有报工工序的良品作为订单产出，全工序废品累加
        order_agg = {}
        for r in per_op_rows:
            oc = r.order_code
            mc = r.material_code or ""
            op_key = str(r.operation_activity or "")
            yv = float(r.y_sum or 0)
            sv = float(r.s_sum or 0)
            entry = order_agg.get(oc)
            if entry is None:
                order_agg[oc] = {"max_op": op_key, "completed": yv, "scrap": sv, "material_code": mc}
            else:
                entry["scrap"] += sv
                if (op_key > entry["max_op"] and yv > 0) or (entry["completed"] == 0 and yv > 0):
                    entry["max_op"] = op_key
                    entry["completed"] = yv

        inbound_by_mat = {}
        for v in order_agg.values():
            mc = v.get("material_code") or ""
            if mc:
                inbound_by_mat[mc] = inbound_by_mat.get(mc, 0.0) + float(v["completed"] or 0.0)

        total_completed_period = round(sum(v["completed"] for v in order_agg.values()), 2)
        total_scrap_period = round(sum(v["scrap"] for v in order_agg.values()), 2)
        period_out = round(total_completed_period + total_scrap_period, 2)
        # 计划达成率 = 实际产出(良品+不良品) / 计划产出 × 100%
        period_ach = round((period_out / total_target_period * 100), 1) if total_target_period > 0 else 0.0
        # 合格率 = 良品 / 实际产出 × 100%
        period_fpy = round((total_completed_period / period_out * 100), 2) if period_out > 0 else None
        eff_info = _calc_workshop_efficiency_index(
            db, workshop_code, start_date, end_date, total_completed_period, inbound_by_material=inbound_by_mat
        )

        # 当前页订单明细
        orders = (
            q.order_by(BizProductionOrder.plan_start_time.desc(), BizProductionOrder.order_code.desc())
            .offset((page - 1) * size)
            .limit(size)
            .all()
        )
        mat_codes = list({o.material_code for o in orders if o.material_code})
        mat_map = {}
        fac_mat_map = {}
        if mat_codes:
            mats = db.query(BaseMaterial.factory_no, BaseMaterial.material_code, BaseMaterial.material_desc).filter(
                BaseMaterial.material_code.in_(mat_codes)
            ).all()
            for m in mats:
                fac_mat_map[(m.factory_no, m.material_code)] = m.material_desc
                mat_map[m.material_code] = m.material_desc

        # 批量查询当前页订单的当前工序（优先生产中/部分确认 -> 首道未完工工序 -> 末道工序）
        page_order_codes = [o.order_code for o in orders if o.order_code]
        current_op_map = {}
        if page_order_codes:
            from app.models.sap_sync import SapOdsOrderOperation, SapOdsOperationStatus
            op_rows = (
                db.query(
                    SapOdsOrderOperation.order_no,
                    SapOdsOrderOperation.operation_line,
                    SapOdsOrderOperation.operation_des,
                )
                .filter(SapOdsOrderOperation.order_no.in_(page_order_codes))
                .order_by(SapOdsOrderOperation.order_no.asc(), SapOdsOrderOperation.operation_line.asc())
                .all()
            )
            op_st_rows = (
                db.query(
                    SapOdsOperationStatus.order_number,
                    SapOdsOperationStatus.operation_number,
                    SapOdsOperationStatus.primary_status,
                )
                .filter(SapOdsOperationStatus.order_number.in_(page_order_codes))
                .all()
            )
            op_st_map = {
                (r.order_number, str(r.operation_number or "").strip()): (r.primary_status or "")
                for r in op_st_rows
            }
            ops_by_order = {}
            for r in op_rows:
                ops_by_order.setdefault(r.order_no, []).append((
                    str(r.operation_line or "").strip(),
                    str(r.operation_des or "").strip(),
                ))

            done_statuses = {"CONFIRMED", "TECO", "DELIVERED", "SETTLED", "DELETED"}
            for oc, olist in ops_by_order.items():
                picked = None
                # 1. 优先取正在进行中的工序
                for line, desc in olist:
                    st = op_st_map.get((oc, line), "")
                    if st in ("IN_PROGRESS", "PARTIAL_DLV"):
                        picked = (line, desc)
                        break
                # 2. 其次取首道未完工工序
                if not picked:
                    for line, desc in olist:
                        st = op_st_map.get((oc, line), "")
                        if st not in done_statuses:
                            picked = (line, desc)
                            break
                # 3. 若全部已完工，取末道工序
                if not picked and olist:
                    picked = olist[-1]
                if picked:
                    line, desc = picked
                    current_op_map[oc] = f"[{line}] {desc}".strip() if line else (desc or "-")

        wc_to_ws = get_sap_wc_to_workshop_map(db)
        records = []
        for o in orders:
            agg = order_agg.get(o.order_code, {"completed": 0.0, "scrap": 0.0})
            completed = round(agg["completed"], 2)
            scrap = round(agg["scrap"], 2)
            target_qty = float(o.target_quantity or 0)
            total_out = round(completed + scrap, 2)
            # 计划达成率 = 实际产出 / 计划产量 × 100%
            achievement_rate = round((total_out / target_qty * 100), 1) if target_qty > 0 else 0.0
            # 合格率 = 良品 / 实际产出 × 100%
            yield_rate = round((completed / total_out * 100), 2) if total_out > 0 else None

            mapped_ws_names = []
            for wc in parse_work_center_codes(o.work_centers or ""):
                for wn in wc_to_ws.get(wc, []):
                    if wn not in mapped_ws_names:
                        mapped_ws_names.append(wn)

            d = clean_dict(o)
            d['current_operation'] = current_op_map.get(o.order_code, '-')
            d['material_desc'] = fac_mat_map.get((o.factory_no, o.material_code)) or mat_map.get(o.material_code, '')
            d['workshop_code'] = o.work_centers or '-'
            d['mapped_workshop'] = '、'.join(mapped_ws_names) if mapped_ws_names else ''
            d['scheduled_start_date'] = o.plan_start_time.strftime('%Y-%m-%d') if o.plan_start_time else ''
            d['actual_output'] = total_out
            d['total_completed'] = completed
            d['total_scrap'] = scrap
            d['achievement_rate'] = achievement_rate
            d['yield_rate'] = yield_rate
            records.append(d)

        return jsonify({
            "total": total,
            "page": page,
            "size": size,
            "unmapped_workshop": unmapped_workshop,
            "mapping_hint": mapping_hint,
            "summary": {
                "total_orders": total,
                "total_target": round(total_target_period, 2),
                "total_actual_output": period_out,
                "total_completed": total_completed_period,
                "total_scrap": total_scrap_period,
                "achievement_rate": period_ach,
                "yield_rate": period_fpy,
                "efficiency_index": eff_info["efficiency_index"],
                "workshop_coef": eff_info["workshop_coef"],
                "attendance_hours": eff_info["attendance_hours"],
                "efficiency_hint": eff_info["efficiency_hint"],
            },
            "records": records,
        })
    finally:
        db.close()


@report_bp.route("/production/<order_code>/confirmations", methods=["GET"])
def get_order_confirmations(order_code):
    db = SessionLocal()
    try:
        confs = (
            db.query(BizProductionConfirmation)
            .filter_by(order_code=order_code)
            .order_by(BizProductionConfirmation.operation_activity.asc(), BizProductionConfirmation.exec_datetime.desc())
            .all()
        )
        res = []
        for c in confs:
            d = clean_dict(c)
            d['confirmation_code'] = c.confirmation_no
            d['actual_date'] = c.exec_datetime.strftime('%Y-%m-%d %H:%M') if c.exec_datetime else ''
            d['employee_id'] = c.employee_name or c.employee_id
            res.append(d)
        return jsonify(res)
    finally:
        db.close()

def _get_current_report_user(db):
    """复用 auth 模块统一解析当前登录 SysUser"""
    from app.api.auth import _get_current_user_from_request
    return _get_current_user_from_request(db)


def _query_overtime_summary_rows(db, user, start_date=None, end_date=None, req_ws="", keyword=""):
    from sqlalchemy import case
    from app.services.aphr_service import resolve_operator_personnel_scope
    from app.services.gaia_service import ensure_gaia_tables_and_columns

    ensure_gaia_tables_and_columns()
    scope = resolve_operator_personnel_scope(db, user=user, requested_workshop=req_ws)
    allowed_eids = scope.get("allowed_employee_ids")

    leave_cond = or_(
        BizEmployeeAttendance.gaia_leave_hours > 0,
        BizEmployeeAttendance.attendance_status.like("%请假%"),
        BizEmployeeAttendance.attendance_type.like("%假%"),
    )
    trip_cond = or_(
        BizEmployeeAttendance.attendance_status.like("%出差%"),
        BizEmployeeAttendance.attendance_type.like("%出差%"),
        BizEmployeeAttendance.attendance_type.like("%外出%"),
    )
    punch_cond = or_(
        BizEmployeeAttendance.actual_punch_in.isnot(None),
        BizEmployeeAttendance.actual_punch_out.isnot(None),
    )

    q = db.query(
        BizEmployeeAttendance.employee_id,
        BaseEmployee.name,
        BaseEmployee.workshop_code,
        func.max(BizEmployeeAttendance.gaia_org_name).label("gaia_org_name"),
        func.max(BizEmployeeAttendance.shift_code).label("latest_shift"),
        func.sum(case((punch_cond, 1), else_=0)).label("punch_days"),
        func.sum(case((leave_cond, 1), else_=0)).label("leave_days"),
        func.sum(case((trip_cond, 1), else_=0)).label("trip_days"),
        func.coalesce(func.sum(BizEmployeeAttendance.calculated_overtime), 0).label("total_overtime"),
        func.coalesce(func.sum(BizEmployeeAttendance.gaia_overtime_hours), 0).label("gaia_overtime_hours"),
    ).outerjoin(
        BaseEmployee, BizEmployeeAttendance.employee_id == BaseEmployee.employee_id
    )

    if allowed_eids is not None:
        if not allowed_eids:
            return [], scope
        q = q.filter(BizEmployeeAttendance.employee_id.in_(list(allowed_eids)))
    else:
        if req_ws:
            q = q.filter(or_(
                BaseEmployee.workshop_code == req_ws,
                BaseEmployee.workshop_code.like(f"%{req_ws}%"),
                BizEmployeeAttendance.gaia_org_name.like(f"%{req_ws}%"),
            ))
        else:
            # 管理员/全厂视角：展示正式生产车间人员及已从盖雅接口直接拉取到的员工
            q = q.filter(or_(
                and_(BaseEmployee.workshop_code.isnot(None), BaseEmployee.workshop_code != ''),
                BizEmployeeAttendance.gaia_sync_time.isnot(None),
            ))

    if keyword:
        lk = f"%{keyword}%"
        q = q.filter(or_(
            BizEmployeeAttendance.employee_id.like(lk),
            BaseEmployee.name.like(lk),
            BaseEmployee.workshop_code.like(lk),
            BizEmployeeAttendance.gaia_org_name.like(lk),
            BizEmployeeAttendance.shift_code.like(lk),
        ))

    if start_date:
        q = q.filter(BizEmployeeAttendance.attendance_date >= start_date)
    if end_date:
        q = q.filter(BizEmployeeAttendance.attendance_date <= end_date)

    q = q.group_by(
        BizEmployeeAttendance.employee_id,
        BaseEmployee.name,
        BaseEmployee.workshop_code,
    ).order_by(
        func.coalesce(func.sum(BizEmployeeAttendance.gaia_overtime_hours), 0).desc(),
        func.coalesce(func.sum(BizEmployeeAttendance.calculated_overtime), 0).desc(),
        BizEmployeeAttendance.employee_id.asc(),
    )

    res = []
    for row in q.all():
        res.append({
            "employee_id": row[0],
            "employee_name": row[1] or row[0],
            "workshop_code": row[2] or row[3] or "-",
            "gaia_org_name": row[3] or "",
            "latest_shift": row[4] or "-",
            "punch_days": int(row[5] or 0),
            "leave_days": int(row[6] or 0),
            "trip_days": int(row[7] or 0),
            "total_overtime": round(float(row[8] or 0), 2),
            "gaia_overtime_hours": round(float(row[9] or 0), 2),
        })
    return res, scope


@report_bp.route("/overtime", methods=["GET"])
def get_overtime_report():
    db = SessionLocal()
    try:
        start_date = (request.args.get('start_date') or '').strip() or None
        end_date = (request.args.get('end_date') or '').strip() or None
        req_ws = (request.args.get('workshop_code') or '').strip()
        keyword = (request.args.get('keyword') or '').strip()

        user = _get_current_report_user(db)
        rows, _ = _query_overtime_summary_rows(
            db, user=user, start_date=start_date, end_date=end_date, req_ws=req_ws, keyword=keyword
        )
        return jsonify(rows)
    finally:
        db.close()


@report_bp.route("/overtime/export", methods=["GET"])
def export_overtime_report():
    import io
    import openpyxl

    db = SessionLocal()
    try:
        start_date = (request.args.get('start_date') or '').strip() or None
        end_date = (request.args.get('end_date') or '').strip() or None
        req_ws = (request.args.get('workshop_code') or '').strip()
        keyword = (request.args.get('keyword') or '').strip()

        user = _get_current_report_user(db)
        rows, _ = _query_overtime_summary_rows(
            db, user=user, start_date=start_date, end_date=end_date, req_ws=req_ws, keyword=keyword
        )
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "考勤假勤与加班统计"
        ws.append(["工号", "姓名", "车间/组织", "排班班次", "打卡天数", "请假天数", "出差天数", "核算加班(H)", "盖雅单据加班(H)"])
        for r in rows:
            ws.append([
                r["employee_id"],
                r["employee_name"],
                r["workshop_code"],
                r["latest_shift"],
                r["punch_days"],
                r["leave_days"],
                r["trip_days"],
                r["total_overtime"],
                r["gaia_overtime_hours"],
            ])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        tag = f"{start_date or ''}_{end_date or ''}".strip("_") or datetime.now().strftime("%Y%m%d")
        return send_file(
            buf,
            as_attachment=True,
            download_name=f"考勤与盖雅加班统计_{tag}.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    finally:
        db.close()


@report_bp.route("/overtime/<employee_id>", methods=["GET"])
def get_employee_overtime_detail(employee_id):
    import json as _json
    from app.services.aphr_service import resolve_operator_personnel_scope
    from app.services.gaia_service import ensure_gaia_tables_and_columns

    ensure_gaia_tables_and_columns()
    db = SessionLocal()
    try:
        user = _get_current_report_user(db)
        if user:
            scope = resolve_operator_personnel_scope(db, user=user)
            allowed_eids = scope.get("allowed_employee_ids")
            if allowed_eids is not None and employee_id not in allowed_eids:
                return jsonify({"error": "无权查看其他车间或非管辖人员的考勤加班明细"}), 403

        confs = db.query(BizEmployeeAttendance).filter(
            BizEmployeeAttendance.employee_id == employee_id
        ).order_by(BizEmployeeAttendance.attendance_date.desc()).limit(180).all()

        out = []
        for c in confs:
            d = clean_dict(c)
            for jf in ("leaves_json", "trips_json", "overtimes_json"):
                val = d.get(jf)
                if isinstance(val, str):
                    try:
                        d[jf] = _json.loads(val)
                    except Exception:
                        d[jf] = []
                elif val is None:
                    d[jf] = []
            out.append(d)
        return jsonify(out)
    finally:
        db.close()


def get_target_team_member_ids(db, start_date=None, end_date=None, team_leader_id=None):
    """
    获取当前管理范围内的人员列表：
    1. 优先从车间管理矩阵 base_workshop_manager 解析该登录人管辖的全部正式车间，带出所属车间全部在职人员（直接组长看全车间，主管/经理/厂长看下辖全部车间）；
    2. 若未在矩阵中，尝试按本人所属正式车间或 APHR 直属下属/部门负责人回退；
    3. 若为 SYS_ADMIN 或未传 team_leader_id，返回所有正式生产车间在职人员。
    """
    from app.models.master_data import BaseWorkshopManager

    leader_subordinate_ids = []
    lid = str(team_leader_id or "").strip()

    if lid and lid != 'SYS_ADMIN':
        # 1. 优先查车间管理矩阵（支持直接组长、直属主管、直属经理、部门负责人，支持一人多车间）
        managed_ws = sorted({
            r[0] for r in db.query(BaseWorkshopManager.workshop_code)
            .filter(BaseWorkshopManager.employee_id == lid)
            .all() if r[0]
        })
        if not managed_ws:
            # 若不在管理矩阵中，回退取本人正式所属车间
            me = db.query(BaseEmployee).filter(BaseEmployee.employee_id == lid).first()
            if me and me.workshop_code:
                managed_ws = [w.strip() for w in str(me.workshop_code).split(',') if w.strip()]

        if managed_ws:
            ws_conds = []
            for w in managed_ws:
                ws_conds.extend([
                    BaseEmployee.workshop_code == w,
                    BaseEmployee.workshop_code.like(f"{w},%"),
                    BaseEmployee.workshop_code.like(f"%,{w}"),
                    BaseEmployee.workshop_code.like(f"%,{w},%"),
                ])
            ws_emps = (
                db.query(BaseEmployee.employee_id)
                .filter(BaseEmployee.status == '在职', or_(*ws_conds))
                .order_by(BaseEmployee.workshop_code.asc(), BaseEmployee.employee_id.asc())
                .limit(500)
                .all()
            )
            leader_subordinate_ids = [e[0] for e in ws_emps]

        if not leader_subordinate_ids:
            leader_emps = db.query(BaseEmployee.employee_id).filter(
                BaseEmployee.status == '在职',
                or_(
                    BaseEmployee.direct_manager_id == lid,
                    BaseEmployee.department_head_id == lid,
                )
            ).order_by(BaseEmployee.employee_id.asc()).limit(150).all()
            leader_subordinate_ids = [e[0] for e in leader_emps]
    else:
        # SYS_ADMIN 或全局查看：仅返回正式生产车间（base_workshop）在职员工，排除历史废弃旧部门
        from app.models.master_data import BaseWorkshop
        formal_ws = [r[0] for r in db.query(BaseWorkshop.workshop_code).all() if r[0]]
        prod_q = db.query(BaseEmployee.employee_id).filter(BaseEmployee.status == '在职')
        if formal_ws:
            prod_q = prod_q.filter(BaseEmployee.workshop_code.in_(formal_ws))
        else:
            prod_q = prod_q.filter(
                BaseEmployee.workshop_code.isnot(None),
                BaseEmployee.workshop_code != '',
            )
        prod_emps = (
            prod_q
            .order_by(BaseEmployee.workshop_code.asc(), BaseEmployee.employee_id.asc())
            .limit(500)
            .all()
        )
        leader_subordinate_ids = [e[0] for e in prod_emps]

    att_eids = []
    grade_eids = []
    if not leader_subordinate_ids and start_date and end_date:
        att_eids = [
            r[0] for r in db.query(BizEmployeeAttendance.employee_id).filter(
                BizEmployeeAttendance.attendance_date >= start_date,
                BizEmployeeAttendance.attendance_date <= end_date
            ).distinct().all()
        ]
        grade_eids = [
            r[0] for r in db.query(BizEmployeeDailyGrade.employee_id).filter(
                BizEmployeeDailyGrade.grade_date >= start_date,
                BizEmployeeDailyGrade.grade_date <= end_date
            ).distinct().all()
        ]

    res = []
    seen = set()
    pool = leader_subordinate_ids if leader_subordinate_ids else (att_eids + grade_eids)
    for eid in pool:
        # 业务硬性规则：自己不可评自己，考评列表中自动剔除当前考评人本人
        if lid and lid != 'SYS_ADMIN' and eid == lid:
            continue
        if eid and eid not in seen:
            seen.add(eid)
            res.append(eid)
    return res

@report_bp.route("/grading", methods=["GET"])
def get_grading_report():
    db = SessionLocal()
    try:
        month_str = request.args.get('month') or datetime.now().strftime('%Y-%m')
        
        year, month = map(int, month_str.split('-'))
        start_date = datetime(year, month, 1).date()
        _, last_day = calendar.monthrange(year, month)
        end_date = datetime(year, month, last_day).date()

        team_leader_id = request.args.get('team_leader_id')
        if not team_leader_id:
            cur_user = _get_current_report_user(db)
            if cur_user and cur_user.employee_id and cur_user.role != 'SYS_ADMIN':
                team_leader_id = cur_user.employee_id
        member_ids = get_target_team_member_ids(db, start_date, end_date, team_leader_id)
        
        employees = db.query(BaseEmployee).filter(BaseEmployee.employee_id.in_(member_ids)).all()
        emp_dict = {e.employee_id: e for e in employees}
        sorted_employees = [emp_dict[eid] for eid in member_ids if eid in emp_dict]

        # Get grades for the month
        grades = db.query(BizEmployeeDailyGrade).filter(
            BizEmployeeDailyGrade.employee_id.in_(member_ids),
            BizEmployeeDailyGrade.grade_date >= start_date,
            BizEmployeeDailyGrade.grade_date <= end_date
        ).all()

        grade_map = {}
        remark_map = {}
        for g in grades:
            d_str = str(g.grade_date)
            if g.employee_id not in grade_map:
                grade_map[g.employee_id] = {}
                remark_map[g.employee_id] = {}
            score = g.score
            if score is not None and score >= 50:
                score = score - 86
            grade_map[g.employee_id][d_str] = score
            if g.remark and str(g.remark).strip():
                remark_map[g.employee_id][d_str] = str(g.remark).strip()

        # 查询该月考勤排班与盖雅请假/出差记录（一次性批量查询，供每日评分单元格展示真实排班）
        import json as _json
        att_rows = db.query(BizEmployeeAttendance).filter(
            BizEmployeeAttendance.employee_id.in_(member_ids),
            BizEmployeeAttendance.attendance_date >= start_date,
            BizEmployeeAttendance.attendance_date <= end_date,
        ).all()

        schedule_map = {}
        for a in att_rows:
            d_str = str(a.attendance_date)[:10]
            shift_raw = (a.gaia_shift_name or a.shift_code or "").strip()
            att_st = (a.attendance_status or a.attendance_type or "").strip()
            leaves = a.leaves_json
            if isinstance(leaves, str):
                try:
                    leaves = _json.loads(leaves)
                except Exception:
                    leaves = []
            trips = a.trips_json
            if isinstance(trips, str):
                try:
                    trips = _json.loads(trips)
                except Exception:
                    trips = []

            leave_txt = "；".join(
                f"{x.get('type', '请假')}({x.get('duration', '')}{x.get('unit', '')}/{x.get('status', '')})"
                for x in (leaves or []) if isinstance(x, dict)
            )
            trip_txt = "；".join(
                f"{x.get('type', '出差')}({x.get('duration', '')}{x.get('unit', '')}/{x.get('status', '')})"
                for x in (trips or []) if isinstance(x, dict)
            )

            short_label = ""
            sched_kind = ""
            if leaves or any(k in att_st for k in ("请假", "病假", "事假", "年假", "调休", "婚假", "产假", "陪产假", "丧假")):
                short_label = "假"
                sched_kind = "leave"
            elif trips or any(k in att_st for k in ("出差", "外出")):
                short_label = "差"
                sched_kind = "trip"
            elif shift_raw in ("休息", "休", "OFF", "公休", "法定假") or att_st == "休息":
                short_label = "休"
                sched_kind = "rest"
            elif shift_raw:
                if any(k in shift_raw for k in ("夜", "晚班", "20:00-08:00", "21:00-05:00", "2000-0800")):
                    short_label = "夜"
                    sched_kind = "night"
                else:
                    short_label = "白"
                    sched_kind = "day"
            elif a.actual_punch_in or a.actual_punch_out:
                short_label = "白"
                sched_kind = "day"

            if short_label:
                punch_in_s = a.actual_punch_in.strftime("%H:%M") if isinstance(a.actual_punch_in, datetime) else ""
                punch_out_s = a.actual_punch_out.strftime("%H:%M") if isinstance(a.actual_punch_out, datetime) else ""
                schedule_map.setdefault(a.employee_id, {})[d_str] = {
                    "short": short_label,
                    "kind": sched_kind,
                    "shift": shift_raw or att_st or "在岗",
                    "status": att_st,
                    "punch": f"{punch_in_s}~{punch_out_s}".strip("~") if (punch_in_s or punch_out_s) else "",
                    "leave": leave_txt,
                    "trip": trip_txt,
                }

        # 查询该月已提交审批批次状态（按车间锁定控制）
        from app.models.production import BizGradingMonthlyBatch
        ws_batch_map = {}
        batches = (
            db.query(BizGradingMonthlyBatch)
            .filter(BizGradingMonthlyBatch.grade_month == month_str)
            .order_by(BizGradingMonthlyBatch.id.desc())
            .all()
        )
        for b in batches:
            if b.workshop_code not in ws_batch_map:
                ws_batch_map[b.workshop_code] = b

        res = []
        for e in sorted_employees:
            e_grades = grade_map.get(e.employee_id, {})
            e_remarks = remark_map.get(e.employee_id, {})
            e_schedules = schedule_map.get(e.employee_id, {})
            month_delta = sum(v for v in e_grades.values() if isinstance(v, (int, float)))
            ws_code = e.workshop_code or ""
            b_obj = ws_batch_map.get(ws_code)
            b_status = b_obj.status if b_obj else "DRAFT"
            res.append({
                "employee_id": e.employee_id,
                "employee_name": e.name,
                "workshop_code": ws_code,
                "grades": e_grades,
                "remarks": e_remarks,
                "schedules": e_schedules,
                "total_delta": month_delta,
                "monthly_score": 80 + month_delta,
                "batch_status": b_status,
                "batch_locked": b_status in ("PENDING", "APPROVED"),
            })
        return jsonify(res)
    finally:
        db.close()

@report_bp.route("/grading", methods=["POST"])
def save_daily_grade():
    db = SessionLocal()
    try:
        data = request.json or {}
        employee_id = str(data.get('employee_id') or '').strip()
        grade_date = str(data.get('grade_date') or '').strip()
        score = data.get('score')
        remark = str(data.get('remark') or '').strip()

        cur_user = _get_current_report_user(db)
        if cur_user and cur_user.employee_id and str(cur_user.employee_id).strip() == employee_id:
            return jsonify({"error": "自己不可对自己进行考评打分"}), 403

        try:
            score_num = int(score)
        except Exception:
            return jsonify({"error": "分值格式不正确"}), 400

        # 业务规则：有加分或扣分（score != 0）必须录入加减分说明
        if score_num != 0 and not remark:
            return jsonify({"error": "加分或扣分必须填写加减分说明"}), 400

        # 锁定校验：若该员工所属车间该月已提交审批或已审批通过，禁止修改
        emp = db.query(BaseEmployee).filter(BaseEmployee.employee_id == employee_id).first()
        if emp and emp.workshop_code and len(grade_date) >= 7:
            from app.models.production import BizGradingMonthlyBatch
            month_str = grade_date[:7]
            locked = (
                db.query(BizGradingMonthlyBatch)
                .filter(
                    BizGradingMonthlyBatch.grade_month == month_str,
                    BizGradingMonthlyBatch.workshop_code == emp.workshop_code,
                    BizGradingMonthlyBatch.status.in_(["PENDING", "APPROVED"]),
                )
                .first()
            )
            if locked:
                return jsonify({"error": f"【{emp.workshop_code}】{month_str} 考评已提交审批（{locked.status}），已锁定不可修改"}), 403

        grader = (cur_user.employee_id or cur_user.username) if cur_user else None
        grade = db.query(BizEmployeeDailyGrade).filter_by(employee_id=employee_id, grade_date=grade_date).first()
        if grade:
            grade.score = score_num
            grade.remark = remark
            if grader:
                grade.graded_by = grader
        else:
            grade = BizEmployeeDailyGrade(
                employee_id=employee_id,
                grade_date=grade_date,
                score=score_num,
                remark=remark,
                graded_by=grader,
            )
            db.add(grade)

        db.commit()
        return jsonify({"message": "success", "remark": remark})
    finally:
        db.close()

@report_bp.route("/grading", methods=["DELETE"])
def delete_daily_grade():
    db = SessionLocal()
    try:
        emp_id = str(request.args.get('employee_id') or '').strip()
        g_date = str(request.args.get('grade_date') or '').strip()
        if emp_id and g_date:
            emp = db.query(BaseEmployee).filter(BaseEmployee.employee_id == emp_id).first()
            if emp and emp.workshop_code and len(g_date) >= 7:
                from app.models.production import BizGradingMonthlyBatch
                month_str = g_date[:7]
                locked = (
                    db.query(BizGradingMonthlyBatch)
                    .filter(
                        BizGradingMonthlyBatch.grade_month == month_str,
                        BizGradingMonthlyBatch.workshop_code == emp.workshop_code,
                        BizGradingMonthlyBatch.status.in_(["PENDING", "APPROVED"]),
                    )
                    .first()
                )
                if locked:
                    return jsonify({"error": f"【{emp.workshop_code}】{month_str} 考评已提交审批，已锁定不可修改"}), 403
            db.query(BizEmployeeDailyGrade).filter_by(employee_id=emp_id, grade_date=g_date).delete()
            db.commit()
        return jsonify({"message": "success"})
    finally:
        db.close()

@report_bp.route("/grading/template", methods=["GET"])
def download_grading_template():
    import io
    import openpyxl
    month_str = request.args.get('month') or datetime.now().strftime('%Y-%m')
    try:
        year, month = map(int, month_str.split('-'))
    except Exception:
        now = datetime.now()
        year, month = now.year, now.month
        month_str = now.strftime('%Y-%m')

    _, days_count = calendar.monthrange(year, month)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"{month}月考评矩阵"

    headers = ["工号", "姓名"] + [f"{d}" for d in range(1, days_count + 1)] + ["月度分数"]
    ws.append(headers)

    db = SessionLocal()
    try:
        member_ids = get_target_team_member_ids(db)
        emps = db.query(BaseEmployee).filter(BaseEmployee.employee_id.in_(member_ids)).all()
        emp_dict = {e.employee_id: e for e in emps}
        sorted_emps = [emp_dict[eid] for eid in member_ids if eid in emp_dict]

        for e in sorted_emps:
            sample_scores = [""] * days_count
            formula = f"=80+SUM(C{ws.max_row+1}:{openpyxl.utils.get_column_letter(days_count+2)}{ws.max_row+1})"
            ws.append([e.employee_id, e.name] + sample_scores + [formula])
    finally:
        db.close()

    # Sheet 2: 清单明细格式
    ws2 = wb.create_sheet(title="清单格式(可选)")
    ws2.append(["工号", "姓名", "考评日期", "加减分(-4到4)", "备注"])
    ws2.append(["示例工号", "示例姓名", f"{year}-{month:02d}-01", 0, "表现平稳"])

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return send_file(out, download_name=f"员工考评导入模板_{month_str}.xlsx", as_attachment=True)


@report_bp.route("/grading/export", methods=["GET"])
def export_grading_data():
    import io
    import openpyxl
    month_str = request.args.get('month') or datetime.now().strftime('%Y-%m')
    try:
        year, month = map(int, month_str.split('-'))
    except Exception:
        now = datetime.now()
        year, month = now.year, now.month
        month_str = now.strftime('%Y-%m')

    start_date = datetime(year, month, 1).date()
    _, days_count = calendar.monthrange(year, month)
    end_date = datetime(year, month, days_count).date()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"{month}月考评表"

    headers = ["工号", "姓名"] + [f"{d}" for d in range(1, days_count + 1)] + ["月度分数"]
    ws.append(headers)

    db = SessionLocal()
    try:
        member_ids = get_target_team_member_ids(db, start_date, end_date)
        employees = db.query(BaseEmployee).filter(BaseEmployee.employee_id.in_(member_ids)).all()
        emp_dict = {e.employee_id: e for e in employees}
        sorted_emps = [emp_dict[eid] for eid in member_ids if eid in emp_dict]

        grades = db.query(BizEmployeeDailyGrade).filter(
            BizEmployeeDailyGrade.employee_id.in_(member_ids),
            BizEmployeeDailyGrade.grade_date >= start_date,
            BizEmployeeDailyGrade.grade_date <= end_date
        ).all()

        grade_map = {}
        for g in grades:
            d_str = str(g.grade_date)
            if g.employee_id not in grade_map:
                grade_map[g.employee_id] = {}
            score = g.score
            if score is not None and score >= 50:
                score = score - 86
            grade_map[g.employee_id][d_str] = score

        for e in sorted_emps:
            row_data = [e.employee_id, e.name]
            e_grades = grade_map.get(e.employee_id, {})
            total_delta = 0
            for d in range(1, days_count + 1):
                d_str = f"{year}-{month:02d}-{d:02d}"
                val = e_grades.get(d_str, "")
                if val != "" and val is not None:
                    row_data.append(val)
                    if isinstance(val, (int, float)):
                        total_delta += val
                else:
                    row_data.append("")
            row_data.append(80 + total_delta)
            ws.append(row_data)
    finally:
        db.close()

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return send_file(out, download_name=f"员工考评数据_{month_str}.xlsx", as_attachment=True)


@report_bp.route("/grading/import", methods=["POST"])
def import_grading_data():
    if 'file' not in request.files:
        return jsonify({"error": "请选择要上传的 Excel 文件"}), 400

    file = request.files['file']
    month_str = request.args.get('month') or datetime.now().strftime('%Y-%m')
    try:
        year, month = map(int, month_str.split('-'))
    except Exception:
        now = datetime.now()
        year, month = now.year, now.month

    import openpyxl
    from datetime import date
    try:
        wb = openpyxl.load_workbook(file, data_only=True)
    except Exception as e:
        return jsonify({"error": f"无法读取 Excel 文件: {str(e)}"}), 400

    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return jsonify({"error": "工作表为空，无法导入"}), 400

    db = SessionLocal()
    success = 0
    fail = 0
    errors = []
    records = []

    try:
        # Case A: AI每日评价.xlsx (Cell A1 is an employee name, Row 2 has dates)
        first_cell = str(rows[0][0]).strip() if rows[0][0] is not None else ""
        row2_vals = rows[1] if len(rows) > 1 else []
        is_date_row = any(isinstance(v, (datetime, date)) or (isinstance(v, str) and '-' in v) for v in row2_vals[:5] if v)

        if is_date_row and (len(first_cell) > 0 and not first_cell.isdigit() and first_cell not in ['工号', 'employee_id', '姓名']):
            emp = db.query(BaseEmployee).filter((BaseEmployee.name == first_cell) | (BaseEmployee.employee_id == first_cell)).first()
            emp_id = emp.employee_id if emp else '404201195'

            dates = []
            for col_idx, cell in enumerate(row2_vals):
                if cell:
                    if isinstance(cell, (datetime, date)):
                        dates.append((col_idx, cell.strftime('%Y-%m-%d')))
                    elif isinstance(cell, str) and '-' in cell:
                        dates.append((col_idx, cell.split(' ')[0]))

            score_row_idx = None
            for r_idx in range(len(rows) - 1, 1, -1):
                numeric_count = sum(1 for v in rows[r_idx] if isinstance(v, (int, float)))
                if numeric_count > 5:
                    score_row_idx = r_idx
                    break

            if score_row_idx is not None:
                score_row = rows[score_row_idx]
                for col_idx, d_str in dates:
                    if col_idx < len(score_row):
                        val = score_row[col_idx]
                        try:
                            score = int(float(val)) if val is not None else 0
                            records.append({
                                "employee_id": emp_id,
                                "grade_date": d_str,
                                "score": score,
                                "remark": "Excel指标汇总导入"
                            })
                        except:
                            pass
        else:
            headers = [str(c).strip() if c is not None else "" for c in rows[0]]
            date_col_idx = None
            score_col_idx = None
            emp_id_col_idx = None
            emp_name_col_idx = None
            remark_col_idx = None

            for idx, h in enumerate(headers):
                if h in ['考评日期', '日期', 'grade_date']:
                    date_col_idx = idx
                elif h in ['得分', '分数', '考评分数', 'score']:
                    score_col_idx = idx
                elif h in ['工号', '员工工号', 'employee_id']:
                    emp_id_col_idx = idx
                elif h in ['姓名', '员工姓名', 'name']:
                    emp_name_col_idx = idx
                elif h in ['备注', 'remark']:
                    remark_col_idx = idx

            if date_col_idx is not None and score_col_idx is not None:
                # Case C: 清单明细列表
                for r in rows[1:]:
                    if not any(r): continue
                    eid = str(r[emp_id_col_idx]).strip() if emp_id_col_idx is not None and r[emp_id_col_idx] else ""
                    name = str(r[emp_name_col_idx]).strip() if emp_name_col_idx is not None and r[emp_name_col_idx] else ""
                    if not eid and name:
                        emp = db.query(BaseEmployee).filter_by(name=name).first()
                        if emp: eid = emp.employee_id
                    if not eid: continue

                    raw_d = r[date_col_idx]
                    if isinstance(raw_d, (datetime, date)):
                        d_str = raw_d.strftime('%Y-%m-%d')
                    else:
                        d_str = str(raw_d).strip()

                    try:
                        score = int(float(r[score_col_idx]))
                    except:
                        score = 0
                    rem = str(r[remark_col_idx]).strip() if remark_col_idx is not None and r[remark_col_idx] else "清单明细导入"
                    records.append({
                        "employee_id": eid,
                        "grade_date": d_str,
                        "score": score,
                        "remark": rem
                    })
            else:
                # Case B: 矩阵打分表格式
                for r in rows[1:]:
                    if not any(r): continue
                    eid = str(r[emp_id_col_idx]).strip() if emp_id_col_idx is not None and r[emp_id_col_idx] else ""
                    name = str(r[emp_name_col_idx]).strip() if emp_name_col_idx is not None and r[emp_name_col_idx] else ""
                    if not eid and name:
                        emp = db.query(BaseEmployee).filter_by(name=name).first()
                        if emp: eid = emp.employee_id
                    if not eid:
                        if r[0] and str(r[0]).strip().isdigit():
                            eid = str(r[0]).strip()
                        elif r[0]:
                            emp = db.query(BaseEmployee).filter_by(name=str(r[0]).strip()).first()
                            if emp: eid = emp.employee_id
                    if not eid: continue

                    for idx, h in enumerate(headers):
                        day_str = h.replace('日', '').strip()
                        if day_str.isdigit():
                            day_int = int(day_str)
                            if 1 <= day_int <= 31:
                                val = r[idx] if idx < len(r) else None
                                d_str = f"{year:04d}-{month:02d}-{day_int:02d}"
                                if val in ['休', 'OFF', '-', '/', None, '']:
                                    score = 0
                                else:
                                    try:
                                        score = int(float(val))
                                    except:
                                        score = 0
                                records.append({
                                    "employee_id": eid,
                                    "grade_date": d_str,
                                    "score": score,
                                    "remark": "月度矩阵导入"
                                })

        for rec in records:
            try:
                with db.begin_nested():
                    existing = db.query(BizEmployeeDailyGrade).filter_by(
                        employee_id=rec['employee_id'],
                        grade_date=rec['grade_date']
                    ).first()
                    if existing:
                        existing.score = rec['score']
                        existing.remark = rec['remark']
                    else:
                        g = BizEmployeeDailyGrade(
                            employee_id=rec['employee_id'],
                            grade_date=rec['grade_date'],
                            score=rec['score'],
                            remark=rec['remark'],
                            graded_by='班组长'
                        )
                        db.add(g)
                    db.flush()
                success += 1
            except Exception as e:
                fail += 1
                errors.append(str(e))

        db.commit()
        return jsonify({
            "message": "Import finished",
            "total_read": len(records),
            "success": success,
            "fail": fail,
            "errors": errors[:5]
        })
    finally:
        db.close()


# ==============================================================================
# 厂长经营报表中心（支持 日报 / 周报 / 月报，按 事业部 / 车间 灵活筛选）
# ==============================================================================

def _calc_period_range(period: str, ref_date_str: str):
    """根据 period (day/week/month) 与基准日期计算 (start_date, end_date, period_suffix)"""
    from datetime import date as dt_date, timedelta
    try:
        ref_d = dt_date.fromisoformat((ref_date_str or "").strip()[:10])
    except Exception:
        ref_d = dt_date.today()

    p = (period or "day").strip().lower()
    if p == "week":
        start_d = ref_d - timedelta(days=ref_d.weekday())
        end_d = start_d + timedelta(days=6)
        return start_d, end_d, "周报"
    if p == "month":
        start_d = ref_d.replace(day=1)
        _, last_day = calendar.monthrange(ref_d.year, ref_d.month)
        end_d = ref_d.replace(day=last_day)
        return start_d, end_d, "月报"
    return ref_d, ref_d, "日报"


@report_bp.route("/executive/options", methods=["GET"])
def get_executive_report_options():
    """获取经营报表可选的事业部列表、车间列表与报表目录（严格按当前登录人权限范围过滤，不得越界）"""
    from app.models.master_data import BaseWorkshop
    from app.services.aphr_service import resolve_operator_personnel_scope

    db = SessionLocal()
    try:
        user = _get_current_report_user(db)
        scope = resolve_operator_personnel_scope(db, user=user)
        can_view_all = bool(scope.get("can_view_all"))
        allowed_ws = list(scope.get("allowed_workshops") or [])

        ws_q = db.query(BaseWorkshop).filter(BaseWorkshop.is_active == True)
        if not can_view_all:
            if allowed_ws:
                ws_q = ws_q.filter(BaseWorkshop.workshop_code.in_(allowed_ws))
            else:
                ws_q = ws_q.filter(False)
        workshops = ws_q.order_by(BaseWorkshop.workshop_code.asc()).all()

        bu_set = set()
        ws_list = []
        for w in workshops:
            bus = [b.strip() for b in (w.business_units or "").split(",") if b.strip()]
            for b in bus:
                bu_set.add(b)
            ws_list.append({
                "workshop_code": w.workshop_code,
                "workshop_name": w.workshop_name or w.workshop_code,
                "business_units": bus,
                "cost_centers": [c.strip() for c in (w.cost_centers or "").split(",") if c.strip()],
            })
        if can_view_all:
            for (pd,) in db.query(BaseEmployee.prod_dept_name).distinct().all():
                if pd and str(pd).strip():
                    bu_set.add(str(pd).strip())
        elif allowed_ws:
            for (pd,) in (
                db.query(BaseEmployee.prod_dept_name)
                .filter(BaseEmployee.workshop_code.in_(allowed_ws))
                .distinct()
                .all()
            ):
                if pd and str(pd).strip():
                    bu_set.add(str(pd).strip())

        return jsonify({
            "can_view_all": can_view_all,
            "role": scope.get("role", ""),
            "default_workshop": ws_list[0]["workshop_code"] if (not can_view_all and len(ws_list) == 1) else "",
            "business_units": sorted(bu_set),
            "workshops": ws_list,
            "report_types": [
                {"code": "production", "name": "生产报表", "desc": "订单计划、报工良品、报废与直通良率"},
                {"code": "efficiency", "name": "生产效率报表", "desc": "SAP报工工时与考勤工时对比及工时利用率"},
                {"code": "attendance", "name": "出勤报表", "desc": "在职编制、出勤人数/率、请假与特别关注"},
                {"code": "anomaly", "name": "异常报表", "desc": "钉钉生产异常汇报与系统预警闭环统计"},
                {"code": "compliance", "name": "人员资质合规", "desc": "健康证与上岗证/技能有效期合规统计"},
            ],
        })
    finally:
        db.close()


@report_bp.route("/executive", methods=["GET"])
def get_executive_report():
    """统一经营报表查询接口（生产/效率/出勤/异常/资质合规 × 日/周/月 × 事业部/车间，严格校验登录人数据权限范围）"""
    from collections import defaultdict
    from app.models.master_data import BaseWorkshop
    from app.models.dingtalk_anomaly import BizDingtalkAnomaly
    from app.models.alert_engine import BizAlertEvent
    from app.models.sap_sync import SapOdsOrderOperation
    from app.services.attendance_report_service import compute_attendance_and_focus_metrics
    from app.services.aphr_service import resolve_operator_personnel_scope
    from app.services.workshop_mapping import get_workshop_sap_work_centers

    report_type = (request.args.get("report_type") or "production").strip().lower()
    period = (request.args.get("period") or "day").strip().lower()
    ref_date_str = (request.args.get("ref_date") or "").strip()
    business_unit = (request.args.get("business_unit") or "").strip()
    workshop_code = (request.args.get("workshop_code") or "").strip()

    start_d, end_d, period_suffix = _calc_period_range(period, ref_date_str)
    start_dt = datetime.combine(start_d, datetime.min.time())
    end_dt = datetime.combine(end_d, datetime.max.time())
    period_label = start_d.isoformat() if start_d == end_d else f"{start_d.isoformat()} ~ {end_d.isoformat()}"

    db = SessionLocal()
    try:
        # 0. 严格解析当前登录人权限范围（班组长仅本车间、车间经理仅下辖车间、厂长按矩阵管辖，绝不越界）
        user = _get_current_report_user(db)
        scope = resolve_operator_personnel_scope(db, user=user, requested_workshop=workshop_code)
        can_view_all = bool(scope.get("can_view_all"))
        allowed_ws_list = list(scope.get("allowed_workshops") or [])
        allowed_ws_set = set(allowed_ws_list)
        allowed_eids = scope.get("allowed_employee_ids")

        if not can_view_all:
            if workshop_code and workshop_code not in allowed_ws_set:
                return jsonify({"error": f"无权查看车间【{workshop_code}】的经营报表数据"}), 403
            if not workshop_code and len(allowed_ws_list) == 1:
                workshop_code = allowed_ws_list[0]

        # 1. 解析当前筛选范围下的车间与人员集合
        ws_q = db.query(BaseWorkshop).filter(BaseWorkshop.is_active == True)
        if not can_view_all:
            if allowed_ws_list:
                ws_q = ws_q.filter(BaseWorkshop.workshop_code.in_(allowed_ws_list))
            else:
                ws_q = ws_q.filter(False)
        if business_unit:
            ws_q = ws_q.filter(BaseWorkshop.business_units.like(f"%{business_unit}%"))
        if workshop_code:
            ws_q = ws_q.filter(BaseWorkshop.workshop_code == workshop_code)
        scoped_workshops = ws_q.order_by(BaseWorkshop.workshop_code.asc()).all()
        scoped_ws_codes = [w.workshop_code for w in scoped_workshops]

        emp_q = db.query(BaseEmployee).filter(
            BaseEmployee.status == "在职",
            BaseEmployee.workshop_code.isnot(None),
            BaseEmployee.workshop_code != "",
        )
        if not can_view_all:
            if allowed_eids is not None:
                if allowed_eids:
                    emp_q = emp_q.filter(BaseEmployee.employee_id.in_(list(allowed_eids)))
                else:
                    emp_q = emp_q.filter(False)
            elif allowed_ws_list:
                emp_q = emp_q.filter(BaseEmployee.workshop_code.in_(allowed_ws_list))
            else:
                emp_q = emp_q.filter(False)
        if business_unit:
            emp_q = emp_q.filter(BaseEmployee.prod_dept_name == business_unit)
        if workshop_code:
            emp_q = emp_q.filter(BaseEmployee.workshop_code == workshop_code)
        scoped_emps = emp_q.order_by(BaseEmployee.workshop_code.asc(), BaseEmployee.employee_id.asc()).all()

        scope_parts = []
        if business_unit:
            scope_parts.append(business_unit)
        if workshop_code:
            scope_parts.append(workshop_code)
        elif not can_view_all:
            scope_parts.append("、".join(scoped_ws_codes) if scoped_ws_codes else "无管辖车间")
        scope_label = " / ".join(scope_parts) if scope_parts else "全部事业部 · 全部正式车间"

        # 汇总所选车间对应的 SAP 工作中心编码集合
        sap_wcs = set()
        for w in scoped_workshops:
            for wc in get_workshop_sap_work_centers(db, w.workshop_code):
                sap_wcs.add(wc)
        need_ws_sap_filter = bool(workshop_code or (not can_view_all))

        # ================= A. 生产日报 / 周报 / 月报 =================
        if report_type == "production":
            title = f"生产{period_suffix}"
            if need_ws_sap_filter and not sap_wcs:
                orders = []
                confs = []
                scope_label = f"{scope_label}（暂未配置SAP工作中心映射）"
            else:
                ord_q = db.query(BizProductionOrder).filter(
                    BizProductionOrder.plan_start_time >= start_dt,
                    BizProductionOrder.plan_start_time <= end_dt,
                )
                conf_q = db.query(BizProductionConfirmation).filter(
                    BizProductionConfirmation.posting_date >= start_d,
                    BizProductionConfirmation.posting_date <= end_d,
                    or_(BizProductionConfirmation.cancel_flag.is_(None), BizProductionConfirmation.cancel_flag != "Y"),
                    or_(BizProductionConfirmation.reversed_flag.is_(None), BizProductionConfirmation.reversed_flag != "Y"),
                )
                if need_ws_sap_filter and sap_wcs:
                    wc_order_subq = (
                        db.query(SapOdsOrderOperation.order_no)
                        .filter(SapOdsOrderOperation.work_center.in_(list(sap_wcs)))
                        .distinct()
                        .subquery()
                    )
                    ord_q = ord_q.filter(BizProductionOrder.order_code.in_(wc_order_subq))
                    conf_q = conf_q.filter(BizProductionConfirmation.work_center_code.in_(list(sap_wcs)))

                orders = ord_q.order_by(BizProductionOrder.plan_start_time.desc()).limit(500).all()
                confs = conf_q.order_by(BizProductionConfirmation.posting_date.desc(), BizProductionConfirmation.id.desc()).limit(500).all()

            total_plan = round(sum(float(o.target_quantity or 0) for o in orders), 2)
            # 按订单末道有效报工工序统计良品，防止多工序重复累加导致达成率虚高
            per_ord_op = {}
            for c in confs:
                oc = c.order_code or ""
                opk = str(c.operation_activity or "")
                per_ord_op.setdefault((oc, opk), [0.0, 0.0])
                per_ord_op[(oc, opk)][0] += float(c.yield_quantity or 0)
                per_ord_op[(oc, opk)][1] += float(c.scrap_quantity or 0)
            ord_agg = {}
            for (oc, opk), (yv, sv) in per_ord_op.items():
                entry = ord_agg.get(oc)
                if entry is None:
                    ord_agg[oc] = {"max_op": opk, "good": yv, "scrap": sv}
                else:
                    entry["scrap"] += sv
                    if (opk > entry["max_op"] and yv > 0) or (entry["good"] == 0 and yv > 0):
                        entry["max_op"] = opk
                        entry["good"] = yv
            total_good = round(sum(v["good"] for v in ord_agg.values()), 2)
            total_scrap = round(sum(v["scrap"] for v in ord_agg.values()), 2)
            total_actual_out = round(total_good + total_scrap, 2)
            ach_rate = round(total_actual_out / total_plan * 100, 1) if total_plan > 0 else 0.0
            fpy = round(total_good / total_actual_out * 100, 1) if total_actual_out > 0 else 100.0
            eff_info = _calc_workshop_efficiency_index(db, workshop_code, start_d.isoformat(), end_d.isoformat(), total_good)

            # 按工厂+工作中心汇总
            wc_agg = defaultdict(lambda: {"orders": set(), "good": 0.0, "scrap": 0.0, "hours": 0.0, "conf_cnt": 0})
            for c in confs:
                key = (c.plant or "-", c.work_center_code or "-")
                wc_agg[key]["conf_cnt"] += 1
                if c.order_code:
                    wc_agg[key]["orders"].add(c.order_code)
                wc_agg[key]["good"] += float(c.yield_quantity or 0)
                wc_agg[key]["scrap"] += float(c.scrap_quantity or 0)
                wc_agg[key]["hours"] += float(c.work_hours or 0)

            summary_rows = []
            for (plant, wc), st in sorted(wc_agg.items(), key=lambda x: -x[1]["good"]):
                g = round(st["good"], 2)
                sc = round(st["scrap"], 2)
                rate = round(g / (g + sc) * 100, 1) if (g + sc) > 0 else 100.0
                summary_rows.append({
                    "plant": plant,
                    "work_center_code": wc,
                    "order_count": len(st["orders"]),
                    "conf_count": st["conf_cnt"],
                    "good_qty": g,
                    "scrap_qty": sc,
                    "fpy": f"{rate}%",
                })

            detail_rows = [
                {
                    "posting_date": c.posting_date.isoformat() if c.posting_date else "-",
                    "plant": c.plant or "-",
                    "order_code": c.order_code or "-",
                    "material_code": c.material_code or "-",
                    "work_center_code": c.work_center_code or "-",
                    "process_name": c.process_name or c.operation_activity or "-",
                    "yield_quantity": round(float(c.yield_quantity or 0), 2),
                    "scrap_quantity": round(float(c.scrap_quantity or 0), 2),
                    "unit": c.unit or "PC",
                }
                for c in confs[:200]
            ]

            return jsonify({
                "title": title,
                "report_type": report_type,
                "period": period,
                "period_label": period_label,
                "scope_label": scope_label,
                "kpis": [
                    {"label": "计划订单数", "value": len(orders), "unit": "单", "tone": "cyan"},
                    {"label": "报工良品数", "value": total_good, "unit": "件", "tone": "green"},
                    {"label": "不良品数", "value": total_scrap, "unit": "件", "tone": "amber"},
                    {"label": "合格率", "value": f"{fpy}%", "unit": "", "tone": "blue"},
                    {"label": "计划达成率", "value": f"{ach_rate}%", "unit": "", "tone": "purple"},
                    {
                        "label": "效率系数",
                        "value": eff_info["efficiency_index"] if eff_info["efficiency_index"] is not None else "-",
                        "unit": "",
                        "tone": "cyan",
                    },
                ],
                "summary_title": "按工厂与工作中心产出汇总",
                "summary_columns": [
                    {"prop": "plant", "label": "工厂", "width": 90},
                    {"prop": "work_center_code", "label": "工作中心", "width": 130},
                    {"prop": "order_count", "label": "涉及订单", "width": 100},
                    {"prop": "conf_count", "label": "报工笔数", "width": 100},
                    {"prop": "good_qty", "label": "良品产出", "width": 120},
                    {"prop": "scrap_qty", "label": "报废数", "width": 100},
                    {"prop": "fpy", "label": "直通良率", "width": 100},
                ],
                "summary_rows": summary_rows,
                "detail_title": f"报工确认明细（展示最新 {len(detail_rows)} 条）",
                "detail_columns": [
                    {"prop": "posting_date", "label": "记账日期", "width": 110},
                    {"prop": "plant", "label": "工厂", "width": 80},
                    {"prop": "order_code", "label": "生产订单号", "width": 145},
                    {"prop": "material_code", "label": "物料编码", "width": 130},
                    {"prop": "work_center_code", "label": "工作中心", "width": 110},
                    {"prop": "process_name", "label": "工序", "width": 140},
                    {"prop": "yield_quantity", "label": "良品", "width": 90},
                    {"prop": "scrap_quantity", "label": "报废", "width": 85},
                    {"prop": "unit", "label": "单位", "width": 70},
                ],
                "detail_rows": detail_rows,
            })

        # ================= A2. 生产效率日报 / 周报 / 月报（SAP报工工时 vs 考勤工时） =================
        if report_type == "efficiency":
            title = f"生产效率{period_suffix}"

            def _to_hours(val, unit):
                v = float(val or 0)
                if v == 0:
                    return 0.0
                u = str(unit or "").strip().upper()
                if u in ("MIN", "M", "MINUTE", "MINUTES", "分", "分钟"):
                    return v / 60.0
                if u in ("S", "SEC", "SECOND", "SECONDS", "秒"):
                    return v / 3600.0
                if u in ("MS", "MSEC", "MILLISECOND"):
                    return v / 3600000.0
                # H / HR / 小时 / 空 默认按小时
                return v

            if need_ws_sap_filter and not sap_wcs:
                confs = []
                scope_label = f"{scope_label}（暂未配置SAP工作中心映射）"
            else:
                conf_q = db.query(BizProductionConfirmation).filter(
                    BizProductionConfirmation.posting_date >= start_d,
                    BizProductionConfirmation.posting_date <= end_d,
                    or_(BizProductionConfirmation.cancel_flag.is_(None), BizProductionConfirmation.cancel_flag != "Y"),
                    or_(BizProductionConfirmation.reversed_flag.is_(None), BizProductionConfirmation.reversed_flag != "Y"),
                )
                if need_ws_sap_filter and sap_wcs:
                    conf_q = conf_q.filter(BizProductionConfirmation.work_center_code.in_(list(sap_wcs)))
                confs = conf_q.all()

            eids = [e.employee_id for e in scoped_emps]
            atts = (
                db.query(BizEmployeeAttendance)
                .filter(
                    BizEmployeeAttendance.employee_id.in_(eids),
                    BizEmployeeAttendance.attendance_date >= start_d,
                    BizEmployeeAttendance.attendance_date <= end_d,
                )
                .all()
                if eids
                else []
            )

            # 按日聚合 SAP 报工工时与考勤工时
            day_agg = defaultdict(lambda: {
                "sap_hours": 0.0,
                "good_qty": 0.0,
                "conf_cnt": 0,
                "att_std_hours": 0.0,
                "att_ot_hours": 0.0,
                "att_emp_ids": set(),
            })
            wc_agg = defaultdict(lambda: {
                "orders": set(),
                "conf_cnt": 0,
                "sap_hours": 0.0,
                "good_qty": 0.0,
                "scrap_qty": 0.0,
            })

            for c in confs:
                h = _to_hours(c.work_hours, c.work_hours_unit)
                g = float(c.yield_quantity or 0)
                sc = float(c.scrap_quantity or 0)
                dkey = c.posting_date.isoformat() if c.posting_date else start_d.isoformat()
                day_agg[dkey]["sap_hours"] += h
                day_agg[dkey]["good_qty"] += g
                day_agg[dkey]["conf_cnt"] += 1

                wkey = (c.plant or "-", c.work_center_code or "-")
                wc_agg[wkey]["conf_cnt"] += 1
                if c.order_code:
                    wc_agg[wkey]["orders"].add(c.order_code)
                wc_agg[wkey]["sap_hours"] += h
                wc_agg[wkey]["good_qty"] += g
                wc_agg[wkey]["scrap_qty"] += sc

            for a in atts:
                dkey = a.attendance_date.isoformat() if a.attendance_date else start_d.isoformat()
                day_agg[dkey]["att_std_hours"] += float(a.actual_work_hours or 0)
                day_agg[dkey]["att_ot_hours"] += float(a.calculated_overtime or 0)
                if a.employee_id:
                    day_agg[dkey]["att_emp_ids"].add(a.employee_id)

            total_sap_h = round(sum(v["sap_hours"] for v in day_agg.values()), 2)
            total_att_std = round(sum(v["att_std_hours"] for v in day_agg.values()), 2)
            total_att_ot = round(sum(v["att_ot_hours"] for v in day_agg.values()), 2)
            total_att_h = round(total_att_std + total_att_ot, 2)
            total_good = round(sum(v["good_qty"] for v in day_agg.values()), 2)
            eff_rate = f"{round(total_sap_h / total_att_h * 100, 1)}%" if total_att_h > 0 else "待同步考勤"
            uph = round(total_good / total_sap_h, 2) if total_sap_h > 0 else 0.0

            summary_rows = []
            for dkey in sorted(day_agg.keys(), reverse=True):
                v = day_agg[dkey]
                sh = round(v["sap_hours"], 2)
                std_h = round(v["att_std_hours"], 2)
                ot_h = round(v["att_ot_hours"], 2)
                att_tot = round(std_h + ot_h, 2)
                diff_h = round(sh - att_tot, 2)
                rate_str = f"{round(sh / att_tot * 100, 1)}%" if att_tot > 0 else "-"
                d_uph = round(v["good_qty"] / sh, 2) if sh > 0 else 0.0
                summary_rows.append({
                    "date": dkey,
                    "sap_hours": sh,
                    "att_std_hours": std_h,
                    "att_ot_hours": ot_h,
                    "att_total_hours": att_tot,
                    "hours_diff": diff_h,
                    "efficiency_rate": rate_str,
                    "good_qty": round(v["good_qty"], 2),
                    "uph": d_uph,
                })

            detail_rows = []
            for (plant, wc), st in sorted(wc_agg.items(), key=lambda x: -x[1]["sap_hours"]):
                sh = round(st["sap_hours"], 2)
                g = round(st["good_qty"], 2)
                detail_rows.append({
                    "plant": plant,
                    "work_center_code": wc,
                    "order_count": len(st["orders"]),
                    "conf_count": st["conf_cnt"],
                    "sap_hours": sh,
                    "good_qty": g,
                    "scrap_qty": round(st["scrap_qty"], 2),
                    "uph": round(g / sh, 2) if sh > 0 else 0.0,
                })

            return jsonify({
                "title": title,
                "report_type": report_type,
                "period": period,
                "period_label": period_label,
                "scope_label": scope_label,
                "kpis": [
                    {"label": "SAP报工工时", "value": total_sap_h, "unit": "H", "tone": "cyan"},
                    {"label": "考勤投入总工时", "value": total_att_h, "unit": "H", "tone": "blue"},
                    {"label": "综合工时效率", "value": eff_rate, "unit": "", "tone": "green"},
                    {"label": "工时差额(报工-考勤)", "value": round(total_sap_h - total_att_h, 2), "unit": "H", "tone": "amber"},
                    {"label": "单位工时产出(UPH)", "value": uph, "unit": "件/H", "tone": "purple"},
                ],
                "summary_title": "按日 SAP报工工时 vs 考勤工时 效率对比",
                "summary_columns": [
                    {"prop": "date", "label": "日期", "width": 110},
                    {"prop": "sap_hours", "label": "SAP报工工时(H)", "width": 130},
                    {"prop": "att_std_hours", "label": "考勤正班(H)", "width": 110},
                    {"prop": "att_ot_hours", "label": "考勤加班(H)", "width": 110},
                    {"prop": "att_total_hours", "label": "考勤总工时(H)", "width": 125},
                    {"prop": "hours_diff", "label": "工时差额(H)", "width": 110},
                    {"prop": "efficiency_rate", "label": "工时效率", "width": 100},
                    {"prop": "good_qty", "label": "报工良品", "width": 105},
                    {"prop": "uph", "label": "单位工时产出", "width": 115},
                ],
                "summary_rows": summary_rows,
                "detail_title": f"按工厂/工作中心报工工时与人效明细（{len(detail_rows)} 个工作中心）",
                "detail_columns": [
                    {"prop": "plant", "label": "工厂", "width": 85},
                    {"prop": "work_center_code", "label": "工作中心", "width": 130},
                    {"prop": "order_count", "label": "涉及订单", "width": 95},
                    {"prop": "conf_count", "label": "报工笔数", "width": 95},
                    {"prop": "sap_hours", "label": "SAP报工工时(H)", "width": 135},
                    {"prop": "good_qty", "label": "良品产出", "width": 115},
                    {"prop": "scrap_qty", "label": "报废数", "width": 95},
                    {"prop": "uph", "label": "单位工时产出(件/H)", "width": 145},
                ],
                "detail_rows": detail_rows,
            })

        # ================= B. 出勤日报 / 周报 / 月报 =================
        if report_type == "attendance":
            title = f"出勤{period_suffix}"
            # 单日直接复用统一引擎；周/月按区间聚合出勤人次、请假人次与末尾日特别关注
            base_metrics = compute_attendance_and_focus_metrics(db, scoped_emps, end_d)
            eids = [e.employee_id for e in scoped_emps]
            period_atts = (
                db.query(BizEmployeeAttendance)
                .filter(
                    BizEmployeeAttendance.employee_id.in_(eids),
                    BizEmployeeAttendance.attendance_date >= start_d,
                    BizEmployeeAttendance.attendance_date <= end_d,
                )
                .all()
                if eids
                else []
            )

            emp_att_days = defaultdict(int)
            emp_leave_days = defaultdict(int)
            emp_ot_hours = defaultdict(float)
            for a in period_atts:
                st = f"{a.attendance_type or ''} {a.attendance_status or ''}"
                if any(k in st for k in ("请假", "病假", "事假", "年假", "调休")):
                    emp_leave_days[a.employee_id] += 1
                elif (a.actual_punch_in is not None or a.actual_punch_out is not None) and not any(k in st for k in ("旷工", "缺勤", "休息")):
                    emp_att_days[a.employee_id] += 1
                emp_ot_hours[a.employee_id] += float(a.calculated_overtime or 0)

            ws_groups = defaultdict(list)
            for e in scoped_emps:
                w = (e.workshop_code or "-").split(",")[0].strip()
                ws_groups[w].append(e)

            summary_rows = []
            for wname in sorted(ws_groups.keys()):
                wemps = ws_groups[wname]
                wm = compute_attendance_and_focus_metrics(db, wemps, end_d)
                p_att_cnt = sum(emp_att_days[e.employee_id] for e in wemps)
                p_leave_cnt = sum(emp_leave_days[e.employee_id] for e in wemps)
                p_ot = round(sum(emp_ot_hours[e.employee_id] for e in wemps), 1)
                summary_rows.append({
                    "workshop_code": wname,
                    "headcount": len(wemps),
                    "attended_count": wm["attended_count"] if period == "day" else p_att_cnt,
                    "attendance_rate": f"{wm['attendance_rate']}%",
                    "leave_count": wm["leave_count"] if period == "day" else p_leave_cnt,
                    "overtime_hours": p_ot,
                    "focus_count": wm["focus_count"],
                })

            detail_rows = []
            for r in base_metrics["details"]["all"]:
                eid = r["employee_id"]
                detail_rows.append({
                    "employee_id": eid,
                    "name": r["name"],
                    "workshop_code": r["workshop_code"],
                    "prod_dept_name": r["prod_dept_name"],
                    "prod_position": r["prod_position"],
                    "att_days": emp_att_days[eid],
                    "leave_days": emp_leave_days[eid],
                    "overtime_hours": round(emp_ot_hours[eid], 1),
                    "state": r["state"],
                })

            return jsonify({
                "title": title,
                "report_type": report_type,
                "period": period,
                "period_label": period_label,
                "scope_label": scope_label,
                "kpis": [
                    {"label": "在职编制", "value": base_metrics["total_headcount"], "unit": "人", "tone": "cyan"},
                    {"label": "出勤人数" if period == "day" else "累计出勤人次", "value": base_metrics["attended_count"] if period == "day" else sum(emp_att_days.values()), "unit": "人" if period == "day" else "人次", "tone": "green"},
                    {"label": "出勤率", "value": f"{base_metrics['attendance_rate']}%", "unit": "", "tone": "blue"},
                    {"label": "请假人数" if period == "day" else "累计请假人次", "value": base_metrics["leave_count"] if period == "day" else sum(emp_leave_days.values()), "unit": "人" if period == "day" else "人次", "tone": "amber"},
                    {"label": "特别关注", "value": base_metrics["focus_count"], "unit": "人", "tone": "red"},
                ],
                "summary_title": "分车间出勤与特别关注汇总",
                "summary_columns": [
                    {"prop": "workshop_code", "label": "所属车间", "width": 135},
                    {"prop": "headcount", "label": "在职编制", "width": 95},
                    {"prop": "attended_count", "label": "出勤人数" if period == "day" else "出勤人次", "width": 100},
                    {"prop": "attendance_rate", "label": "基准日出勤率", "width": 115},
                    {"prop": "leave_count", "label": "请假人数" if period == "day" else "请假人次", "width": 100},
                    {"prop": "overtime_hours", "label": "周期加班(H)", "width": 110},
                    {"prop": "focus_count", "label": "特别关注", "width": 95},
                ],
                "summary_rows": summary_rows,
                "detail_title": f"人员出勤明细（共 {len(detail_rows)} 人）",
                "detail_columns": [
                    {"prop": "employee_id", "label": "工号", "width": 110},
                    {"prop": "name", "label": "姓名", "width": 90},
                    {"prop": "workshop_code", "label": "所属车间", "width": 125},
                    {"prop": "prod_dept_name", "label": "事业部", "width": 165},
                    {"prop": "prod_position", "label": "职位", "width": 90},
                    {"prop": "att_days", "label": "出勤天数", "width": 90},
                    {"prop": "leave_days", "label": "请假天数", "width": 90},
                    {"prop": "overtime_hours", "label": "加班(H)", "width": 90},
                    {"prop": "state", "label": "基准日状态", "width": 100},
                ],
                "detail_rows": detail_rows,
            })

        # ================= C. 异常日报 / 周报 / 月报 =================
        if report_type == "anomaly":
            title = f"异常{period_suffix}"
            dt_q = db.query(BizDingtalkAnomaly).filter(
                BizDingtalkAnomaly.create_time >= start_dt,
                BizDingtalkAnomaly.create_time <= end_dt,
            )
            al_q = db.query(BizAlertEvent).filter(
                BizAlertEvent.last_detected_at >= start_dt,
                BizAlertEvent.last_detected_at <= end_dt,
            )
            if workshop_code:
                dt_q = dt_q.filter(or_(
                    BizDingtalkAnomaly.mapped_workshop_code == workshop_code,
                    BizDingtalkAnomaly.workshop_name == workshop_code,
                ))
                al_q = al_q.filter(BizAlertEvent.workshop_code == workshop_code)
            elif not can_view_all:
                if scoped_ws_codes:
                    dt_q = dt_q.filter(or_(
                        BizDingtalkAnomaly.mapped_workshop_code.in_(scoped_ws_codes),
                        BizDingtalkAnomaly.workshop_name.in_(scoped_ws_codes),
                    ))
                    al_q = al_q.filter(BizAlertEvent.workshop_code.in_(scoped_ws_codes))
                else:
                    dt_q = dt_q.filter(False)
                    al_q = al_q.filter(False)
            elif business_unit and scoped_ws_codes:
                dt_q = dt_q.filter(or_(
                    BizDingtalkAnomaly.mapped_workshop_code.in_(scoped_ws_codes),
                    BizDingtalkAnomaly.division_name.like(f"%{business_unit.split('-')[0]}%"),
                ))
                al_q = al_q.filter(BizAlertEvent.workshop_code.in_(scoped_ws_codes))

            dt_rows = dt_q.order_by(BizDingtalkAnomaly.create_time.desc()).limit(300).all()
            al_rows = al_q.order_by(BizAlertEvent.last_detected_at.desc()).limit(300).all()

            open_cnt = sum(1 for r in dt_rows if r.status == "RUNNING") + sum(1 for a in al_rows if a.status in ("OPEN", "ACKED"))
            closed_cnt = sum(1 for r in dt_rows if r.status != "RUNNING") + sum(1 for a in al_rows if a.status not in ("OPEN", "ACKED"))
            impact_h = round(sum(float(r.impact_hours or 0) for r in dt_rows), 1)

            type_agg = defaultdict(lambda: {"total": 0, "open": 0, "closed": 0, "impact_hours": 0.0})
            for r in dt_rows:
                t = r.anomaly_type or "钉钉生产异常"
                type_agg[t]["total"] += 1
                if r.status == "RUNNING":
                    type_agg[t]["open"] += 1
                else:
                    type_agg[t]["closed"] += 1
                type_agg[t]["impact_hours"] += float(r.impact_hours or 0)
            for a in al_rows:
                t = f"系统预警·{a.category or '通用'}"
                type_agg[t]["total"] += 1
                if a.status in ("OPEN", "ACKED"):
                    type_agg[t]["open"] += 1
                else:
                    type_agg[t]["closed"] += 1

            summary_rows = [
                {
                    "category": k,
                    "total": v["total"],
                    "open": v["open"],
                    "closed": v["closed"],
                    "close_rate": f"{round(v['closed'] / max(1, v['total']) * 100, 1)}%",
                    "impact_hours": round(v["impact_hours"], 1),
                }
                for k, v in sorted(type_agg.items(), key=lambda x: -x[1]["total"])
            ]

            detail_rows = []
            for r in dt_rows:
                detail_rows.append({
                    "time": r.create_time.strftime("%Y-%m-%d %H:%M") if r.create_time else "-",
                    "source": "钉钉异常汇报",
                    "workshop": r.mapped_workshop_code or r.workshop_name or "-",
                    "category": r.anomaly_type or "其它",
                    "title": r.anomaly_theme or r.title,
                    "owner": r.originator_name or "-",
                    "status": "处理中" if r.status == "RUNNING" else "已闭环",
                    "impact_hours": round(float(r.impact_hours or 0), 1),
                })
            for a in al_rows:
                detail_rows.append({
                    "time": a.last_detected_at.strftime("%Y-%m-%d %H:%M") if a.last_detected_at else "-",
                    "source": "系统智能预警",
                    "workshop": a.workshop_code or "-",
                    "category": a.category or "预警",
                    "title": a.title,
                    "owner": a.target_name or "-",
                    "status": "待处置" if a.status in ("OPEN", "ACKED") else "已销警",
                    "impact_hours": 0.0,
                })
            detail_rows.sort(key=lambda x: x["time"], reverse=True)

            return jsonify({
                "title": title,
                "report_type": report_type,
                "period": period,
                "period_label": period_label,
                "scope_label": scope_label,
                "kpis": [
                    {"label": "异常事件总数", "value": len(dt_rows) + len(al_rows), "unit": "件", "tone": "cyan"},
                    {"label": "钉钉生产异常", "value": len(dt_rows), "unit": "件", "tone": "amber"},
                    {"label": "待处理/运行中", "value": open_cnt, "unit": "件", "tone": "red"},
                    {"label": "已闭环/销警", "value": closed_cnt, "unit": "件", "tone": "green"},
                    {"label": "异常影响工时", "value": impact_h, "unit": "H", "tone": "purple"},
                ],
                "summary_title": "按异常分类闭环汇总",
                "summary_columns": [
                    {"prop": "category", "label": "异常分类", "width": 180},
                    {"prop": "total", "label": "总数", "width": 90},
                    {"prop": "open", "label": "待处理", "width": 95},
                    {"prop": "closed", "label": "已闭环", "width": 95},
                    {"prop": "close_rate", "label": "闭环率", "width": 100},
                    {"prop": "impact_hours", "label": "影响工时(H)", "width": 115},
                ],
                "summary_rows": summary_rows,
                "detail_title": f"异常事件明细（共 {len(detail_rows)} 条）",
                "detail_columns": [
                    {"prop": "time", "label": "发生时间", "width": 145},
                    {"prop": "source", "label": "来源", "width": 115},
                    {"prop": "workshop", "label": "所属车间", "width": 125},
                    {"prop": "category", "label": "分类", "width": 110},
                    {"prop": "title", "label": "异常主题", "width": 260},
                    {"prop": "owner", "label": "汇报人/对象", "width": 105},
                    {"prop": "status", "label": "状态", "width": 90},
                    {"prop": "impact_hours", "label": "影响(H)", "width": 85},
                ],
                "detail_rows": detail_rows[:200],
            })

        # ================= D. 资质合规日报 / 周报 / 月报（公司无月36小时加班红线限制） =================
        title = f"人员资质合规{period_suffix}"
        m = compute_attendance_and_focus_metrics(db, scoped_emps, end_d)
        focus_list = m["details"]["focus"]
        hc_bad = sum(1 for x in focus_list if "无健康证/过期" in x["risk_tags"])
        wc_bad = sum(1 for x in focus_list if "无上岗证/技能过期" in x["risk_tags"])

        ws_comp = defaultdict(lambda: {"headcount": 0, "hc_bad": 0, "wc_bad": 0, "focus": 0})
        for e in scoped_emps:
            w = (e.workshop_code or "-").split(",")[0].strip()
            ws_comp[w]["headcount"] += 1
        for x in focus_list:
            w = (x["workshop_code"] or "-").split(",")[0].strip()
            ws_comp[w]["focus"] += 1
            if "无健康证/过期" in x["risk_tags"]:
                ws_comp[w]["hc_bad"] += 1
            if "无上岗证/技能过期" in x["risk_tags"]:
                ws_comp[w]["wc_bad"] += 1

        summary_rows = [
            {"workshop_code": k, **v}
            for k, v in sorted(ws_comp.items(), key=lambda x: -x[1]["focus"])
        ]
        detail_rows = [
            {
                "employee_id": x["employee_id"],
                "name": x["name"],
                "workshop_code": x["workshop_code"],
                "prod_dept_name": x["prod_dept_name"],
                "risk_tags": "、".join(x["risk_tags"]),
                "risk_reason": x["risk_reason"],
            }
            for x in focus_list
        ]

        return jsonify({
            "title": title,
            "report_type": report_type,
            "period": period,
            "period_label": period_label,
            "scope_label": scope_label,
            "kpis": [
                {"label": "评估总人数", "value": m["total_headcount"], "unit": "人", "tone": "cyan"},
                {"label": "特别关注合计", "value": m["focus_count"], "unit": "人", "tone": "amber"},
                {"label": "健康证异常", "value": hc_bad, "unit": "人", "tone": "purple"},
                {"label": "上岗证/技能异常", "value": wc_bad, "unit": "人", "tone": "blue"},
            ],
            "summary_title": "分车间资质合规风险分布",
            "summary_columns": [
                {"prop": "workshop_code", "label": "所属车间", "width": 145},
                {"prop": "headcount", "label": "在职人数", "width": 100},
                {"prop": "focus", "label": "特别关注", "width": 100},
                {"prop": "hc_bad", "label": "健康证异常", "width": 115},
                {"prop": "wc_bad", "label": "上岗证/技能异常", "width": 140},
            ],
            "summary_rows": summary_rows,
            "detail_title": f"资质合规风险人员明细（共 {len(detail_rows)} 人）",
            "detail_columns": [
                {"prop": "employee_id", "label": "工号", "width": 110},
                {"prop": "name", "label": "姓名", "width": 90},
                {"prop": "workshop_code", "label": "所属车间", "width": 125},
                {"prop": "prod_dept_name", "label": "事业部", "width": 165},
                {"prop": "risk_tags", "label": "风险标签", "width": 185},
                {"prop": "risk_reason", "label": "风险详情", "width": 280},
            ],
            "detail_rows": detail_rows,
        })
    finally:
        db.close()


@report_bp.route("/executive/attendance-daily-detail", methods=["GET"])
def get_attendance_daily_detail():
    """
    出勤报表-每日打卡明细接口（默认当天，可选任意某一天查询，严格按当前登录人权限范围隔离）：
    输出字段：工号、姓名、所属车间、日期、班次、首次打卡时间、末次打卡时间、实际出勤时长(小时)、加班时长(小时)、迟到/早退标记、异常说明。
    """
    from app.services.aphr_service import resolve_operator_personnel_scope, _parse_shift_window

    date_str = (request.args.get("date") or "").strip()
    business_unit = (request.args.get("business_unit") or "").strip()
    workshop_code = (request.args.get("workshop_code") or "").strip()

    try:
        target_d = datetime.strptime(date_str[:10], "%Y-%m-%d").date() if date_str else datetime.now().date()
    except Exception:
        target_d = datetime.now().date()
    target_date_str = target_d.isoformat()

    db = SessionLocal()
    try:
        user = _get_current_report_user(db)
        scope = resolve_operator_personnel_scope(db, user=user, requested_workshop=workshop_code)
        can_view_all = bool(scope.get("can_view_all"))
        allowed_ws_list = list(scope.get("allowed_workshops") or [])
        allowed_ws_set = set(allowed_ws_list)
        allowed_eids = scope.get("allowed_employee_ids")

        if not can_view_all:
            if workshop_code and workshop_code not in allowed_ws_set:
                return jsonify({"error": f"无权查看车间【{workshop_code}】的每日打卡明细"}), 403
            if not workshop_code and len(allowed_ws_list) == 1:
                workshop_code = allowed_ws_list[0]

        emp_q = db.query(BaseEmployee).filter(
            BaseEmployee.status == "在职",
            BaseEmployee.workshop_code.isnot(None),
            BaseEmployee.workshop_code != "",
        )
        if not can_view_all:
            if allowed_eids is not None:
                if allowed_eids:
                    emp_q = emp_q.filter(BaseEmployee.employee_id.in_(list(allowed_eids)))
                else:
                    emp_q = emp_q.filter(False)
            elif allowed_ws_list:
                emp_q = emp_q.filter(BaseEmployee.workshop_code.in_(allowed_ws_list))
            else:
                emp_q = emp_q.filter(False)
        if business_unit:
            emp_q = emp_q.filter(BaseEmployee.prod_dept_name == business_unit)
        if workshop_code:
            emp_q = emp_q.filter(BaseEmployee.workshop_code == workshop_code)

        emps = emp_q.order_by(BaseEmployee.workshop_code.asc(), BaseEmployee.employee_id.asc()).all()
        eids = [e.employee_id for e in emps]

        att_map = {}
        if eids:
            att_rows = (
                db.query(BizEmployeeAttendance)
                .filter(
                    BizEmployeeAttendance.attendance_date == target_d,
                    BizEmployeeAttendance.employee_id.in_(eids),
                )
                .all()
            )
            for a in att_rows:
                att_map[a.employee_id] = a

        leave_kw = ("请假", "病假", "事假", "年假", "调休", "婚假", "产假", "陪产假", "丧假")

        def _fmt_hhmm(dt_val, base_d):
            if not dt_val:
                return "-"
            if isinstance(dt_val, datetime):
                prefix = "次日 " if dt_val.date() > base_d else ""
                return f"{prefix}{dt_val.strftime('%H:%M')}"
            s = str(dt_val)
            return s[11:16] if len(s) >= 16 else s

        rows = []
        cnt_attended = 0
        cnt_normal = 0
        cnt_late_early = 0
        cnt_leave = 0
        cnt_unpunched = 0

        for e in emps:
            att = att_map.get(e.employee_id)
            if not att:
                cnt_unpunched += 1
                rows.append({
                    "employee_id": e.employee_id,
                    "name": e.name or e.employee_id,
                    "workshop_code": e.workshop_code or "-",
                    "attendance_date": target_date_str,
                    "shift_code": "-",
                    "first_punch": "-",
                    "last_punch": "-",
                    "actual_attendance_hours": 0.0,
                    "overtime_hours": 0.0,
                    "late_early_flag": "未打卡",
                    "anomaly_remark": "当日无打卡记录",
                })
                continue

            pin = att.actual_punch_in
            pout = att.actual_punch_out
            combined_st = f"{att.attendance_type or ''} {att.attendance_status or ''}"
            is_leave = any(k in combined_st for k in leave_kw)
            shift_label, shift_start_dt, shift_end_dt = _parse_shift_window(
                att.shift_code or "", target_date_str, pin if isinstance(pin, datetime) else None
            )

            # 计算实际出勤时长（小时）：工作日扣除 1.25H 吃饭时间，周末/国假按实际在岗时长；单边打卡记 0
            actual_att_h = 0.0
            if isinstance(pin, datetime) and isinstance(pout, datetime) and pout > pin:
                raw_h = (pout - pin).total_seconds() / 3600.0
                if att.is_holiday:
                    actual_att_h = round(raw_h, 2)
                else:
                    actual_att_h = round(max(0.0, raw_h - 1.25), 2)

            ot_h = round(float(att.calculated_overtime or 0.0), 2)

            if is_leave:
                cnt_leave += 1
                flag = "请假"
                remark = (att.attendance_type or att.attendance_status or "请假").strip()
            elif not pin and not pout:
                cnt_unpunched += 1
                flag = "未打卡"
                remark = "当日无打卡记录"
            else:
                cnt_attended += 1
                reasons = []
                is_late = False
                is_early = False
                if isinstance(pin, datetime) and shift_start_dt and pin > shift_start_dt:
                    is_late = True
                    late_min = int((pin - shift_start_dt).total_seconds() // 60)
                    if late_min > 0:
                        reasons.append(f"迟到{late_min}分钟")
                    else:
                        reasons.append("上班迟到")
                if isinstance(pout, datetime) and shift_end_dt and pout < shift_end_dt:
                    is_early = True
                    early_min = int((shift_end_dt - pout).total_seconds() // 60)
                    if early_min > 0:
                        reasons.append(f"早退{early_min}分钟")
                    else:
                        reasons.append("下班早退")

                if is_late and is_early:
                    flag = "迟到/早退"
                    cnt_late_early += 1
                elif is_late:
                    flag = "迟到"
                    cnt_late_early += 1
                elif is_early:
                    flag = "早退"
                    cnt_late_early += 1
                else:
                    flag = "正常"
                    cnt_normal += 1

                if pin and not pout:
                    reasons.append("缺下班卡" if target_d < datetime.now().date() else "待下班打卡")
                elif pout and not pin:
                    reasons.append("缺上班卡")

                remark = "；".join(reasons) if reasons else "无"

            rows.append({
                "employee_id": e.employee_id,
                "name": e.name or e.employee_id,
                "workshop_code": e.workshop_code or "-",
                "attendance_date": target_date_str,
                "shift_code": att.shift_code or shift_label or "-",
                "first_punch": _fmt_hhmm(pin, target_d),
                "last_punch": _fmt_hhmm(pout, target_d),
                "actual_attendance_hours": actual_att_h,
                "overtime_hours": ot_h,
                "late_early_flag": flag,
                "anomaly_remark": remark,
            })

        scope_parts = []
        if business_unit:
            scope_parts.append(business_unit)
        if workshop_code:
            scope_parts.append(workshop_code)
        elif not can_view_all:
            scope_parts.append("、".join(allowed_ws_list) if allowed_ws_list else "无管辖车间")
        scope_label = " / ".join(scope_parts) if scope_parts else "全部事业部 · 全部正式车间"

        return jsonify({
            "date": target_date_str,
            "scope_label": scope_label,
            "summary": {
                "total": len(emps),
                "attended": cnt_attended,
                "normal": cnt_normal,
                "late_early": cnt_late_early,
                "leave": cnt_leave,
                "unpunched": cnt_unpunched,
            },
            "columns": [
                {"prop": "employee_id", "label": "工号", "width": 105},
                {"prop": "name", "label": "姓名", "width": 85},
                {"prop": "workshop_code", "label": "所属车间", "width": 115},
                {"prop": "attendance_date", "label": "日期", "width": 105},
                {"prop": "shift_code", "label": "班次", "width": 120},
                {"prop": "first_punch", "label": "首次打卡时间", "width": 110},
                {"prop": "last_punch", "label": "末次打卡时间", "width": 110},
                {"prop": "actual_attendance_hours", "label": "实际出勤时长(小时)", "width": 140},
                {"prop": "overtime_hours", "label": "加班时长(小时)", "width": 120},
                {"prop": "late_early_flag", "label": "迟到/早退标记", "width": 115},
                {"prop": "anomaly_remark", "label": "异常说明", "width": 175},
            ],
            "rows": rows,
        })
    finally:
        db.close()
