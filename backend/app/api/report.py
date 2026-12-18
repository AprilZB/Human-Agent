from flask import Blueprint, jsonify, request, send_file
from sqlalchemy import func, or_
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
        elif hasattr(v, '__float__'):
            ret[k] = float(v)
    return ret

@report_bp.route("/production", methods=["GET"])
def get_production_report():
    """
    生产报表（基于生产订单 + 报工确认 + 订单状态联合查询，支持分页与筛选期全局KPI聚合）。
    口径说明：
    - 剔除已冲销（reversed_flag='Y'）与取消抵消（cancel_flag='Y'）的报工记录；
    - 多工序订单的“报工良品”取该订单末道有有效报工工序的累计良品（避免每道工序重复累加导致达成率虚高）；
    - “报工废品”汇总该订单全部工序的有效报废之和。
    """
    db = SessionLocal()
    try:
        start_date = (request.args.get('start_date') or '').strip()
        end_date = (request.args.get('end_date') or '').strip()
        product_code = (request.args.get('product_code') or '').strip()
        factory_no = (request.args.get('factory_no') or '').strip()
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

        total = q.count()

        # 筛选期全局 KPI 聚合（单条 SQL 汇总，不依赖单页数据）
        order_subq = q.with_entities(
            BizProductionOrder.order_code.label("order_code"),
            BizProductionOrder.target_quantity.label("target_quantity"),
        ).subquery()

        total_target_period = float(
            db.query(func.coalesce(func.sum(order_subq.c.target_quantity), 0)).scalar() or 0
        )

        # 按 (order_code, operation_activity) 聚合筛选期全部有效报工（一次性SQL，毫秒级）
        per_op_rows = (
            db.query(
                BizProductionConfirmation.order_code,
                BizProductionConfirmation.operation_activity,
                func.coalesce(func.sum(BizProductionConfirmation.yield_quantity), 0).label("y_sum"),
                func.coalesce(func.sum(BizProductionConfirmation.scrap_quantity), 0).label("s_sum"),
            )
            .join(order_subq, BizProductionConfirmation.order_code == order_subq.c.order_code)
            .filter(
                BizProductionConfirmation.reversed_flag == 'N',
                BizProductionConfirmation.cancel_flag == 'N',
            )
            .group_by(BizProductionConfirmation.order_code, BizProductionConfirmation.operation_activity)
            .all()
        )

        # 按订单归集：末道有报工工序的良品作为订单产出，全工序废品累加
        order_agg = {}
        for r in per_op_rows:
            oc = r.order_code
            op_key = str(r.operation_activity or "")
            yv = float(r.y_sum or 0)
            sv = float(r.s_sum or 0)
            entry = order_agg.get(oc)
            if entry is None:
                order_agg[oc] = {"max_op": op_key, "completed": yv, "scrap": sv}
            else:
                entry["scrap"] += sv
                if (op_key > entry["max_op"] and yv > 0) or (entry["completed"] == 0 and yv > 0):
                    entry["max_op"] = op_key
                    entry["completed"] = yv

        total_completed_period = round(sum(v["completed"] for v in order_agg.values()), 2)
        total_scrap_period = round(sum(v["scrap"] for v in order_agg.values()), 2)
        period_out = total_completed_period + total_scrap_period
        period_ach = round((total_completed_period / total_target_period * 100), 1) if total_target_period > 0 else 0.0
        period_fpy = round((total_completed_period / period_out * 100), 2) if period_out > 0 else None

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

        records = []
        for o in orders:
            agg = order_agg.get(o.order_code, {"completed": 0.0, "scrap": 0.0})
            completed = round(agg["completed"], 2)
            scrap = round(agg["scrap"], 2)
            target_qty = float(o.target_quantity or 0)
            total_out = completed + scrap
            achievement_rate = round((completed / target_qty * 100), 1) if target_qty > 0 else 0.0
            yield_rate = round((completed / total_out * 100), 2) if total_out > 0 else None

            d = clean_dict(o)
            d['current_operation'] = current_op_map.get(o.order_code, '-')
            d['material_desc'] = fac_mat_map.get((o.factory_no, o.material_code)) or mat_map.get(o.material_code, '')
            d['workshop_code'] = o.work_centers or '-'
            d['scheduled_start_date'] = o.plan_start_time.strftime('%Y-%m-%d') if o.plan_start_time else ''
            d['total_completed'] = completed
            d['total_scrap'] = scrap
            d['achievement_rate'] = achievement_rate
            d['yield_rate'] = yield_rate
            records.append(d)

        return jsonify({
            "total": total,
            "page": page,
            "size": size,
            "summary": {
                "total_orders": total,
                "total_target": round(total_target_period, 2),
                "total_completed": total_completed_period,
                "total_scrap": total_scrap_period,
                "achievement_rate": period_ach,
                "yield_rate": period_fpy,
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


@report_bp.route("/overtime", methods=["GET"])
def get_overtime_report():
    from app.services.aphr_service import resolve_operator_personnel_scope
    db = SessionLocal()
    try:
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        req_ws = (request.args.get('workshop_code') or '').strip()

        user = _get_current_report_user(db)
        scope = resolve_operator_personnel_scope(db, user=user, requested_workshop=req_ws)
        allowed_eids = scope.get("allowed_employee_ids")

        q = db.query(
            BizEmployeeAttendance.employee_id,
            BaseEmployee.name,
            func.sum(BizEmployeeAttendance.calculated_overtime).label('total_overtime')
        ).outerjoin(
            BaseEmployee, BizEmployeeAttendance.employee_id == BaseEmployee.employee_id
        )

        # 严格按当前登录人权限范围隔离（班组长仅看所属/管辖车间，车间经理看下辖车间，绝不泄露全公司）
        if allowed_eids is not None:
            if not allowed_eids:
                return jsonify([])
            q = q.filter(BizEmployeeAttendance.employee_id.in_(list(allowed_eids)))
        else:
            # 管理员/全厂视角默认仅展示正式生产车间人员
            q = q.filter(BaseEmployee.workshop_code.isnot(None), BaseEmployee.workshop_code != '')

        if start_date:
            q = q.filter(BizEmployeeAttendance.attendance_date >= start_date)
        if end_date:
            q = q.filter(BizEmployeeAttendance.attendance_date <= end_date)
        
        q = q.group_by(BizEmployeeAttendance.employee_id, BaseEmployee.name).order_by(BizEmployeeAttendance.employee_id.asc())
        
        res = []
        for row in q.all():
            res.append({
                "employee_id": row[0],
                "employee_name": row[1] or 'Unknown',
                "total_overtime": round(float(row[2]), 2) if row[2] else 0.0
            })
        return jsonify(res)
    finally:
        db.close()

@report_bp.route("/overtime/<employee_id>", methods=["GET"])
def get_employee_overtime_detail(employee_id):
    from app.services.aphr_service import resolve_operator_personnel_scope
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
        ).order_by(BizEmployeeAttendance.attendance_date.desc()).all()

        return jsonify([clean_dict(c) for c in confs])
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
        # SYS_ADMIN 或全局查看：返回全部正式生产车间在职员工
        prod_emps = (
            db.query(BaseEmployee.employee_id)
            .filter(
                BaseEmployee.status == '在职',
                BaseEmployee.workshop_code.isnot(None),
                BaseEmployee.workshop_code != '',
            )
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
        for g in grades:
            d_str = str(g.grade_date)
            if g.employee_id not in grade_map:
                grade_map[g.employee_id] = {}
            score = g.score
            if score is not None and score >= 50:
                score = score - 86
            grade_map[g.employee_id][d_str] = score

        res = []
        for e in sorted_employees:
            e_grades = grade_map.get(e.employee_id, {})
            month_delta = sum(v for v in e_grades.values() if isinstance(v, (int, float)))
            res.append({
                "employee_id": e.employee_id,
                "employee_name": e.name,
                "grades": e_grades,
                "total_delta": month_delta,
                "monthly_score": 80 + month_delta
            })
        return jsonify(res)
    finally:
        db.close()

@report_bp.route("/grading", methods=["POST"])
def save_daily_grade():
    db = SessionLocal()
    try:
        data = request.json
        employee_id = str(data.get('employee_id') or '').strip()
        grade_date = data.get('grade_date')
        score = data.get('score')
        remark = data.get('remark', '')

        cur_user = _get_current_report_user(db)
        if cur_user and cur_user.employee_id and str(cur_user.employee_id).strip() == employee_id:
            return jsonify({"error": "自己不可对自己进行考评打分"}), 403
        
        # update or insert
        grade = db.query(BizEmployeeDailyGrade).filter_by(employee_id=employee_id, grade_date=grade_date).first()
        if grade:
            grade.score = score
            grade.remark = remark
        else:
            grade = BizEmployeeDailyGrade(employee_id=employee_id, grade_date=grade_date, score=score, remark=remark)
            db.add(grade)
        
        db.commit()
        return jsonify({"message": "success"})
    finally:
        db.close()

@report_bp.route("/grading", methods=["DELETE"])
def delete_daily_grade():
    db = SessionLocal()
    try:
        emp_id = request.args.get('employee_id')
        g_date = request.args.get('grade_date')
        if emp_id and g_date:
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
            sample_scores = [0] * days_count
            for d in range(1, days_count + 1):
                try:
                    wd = datetime(year, month, d).weekday()
                    if wd in (5, 6):
                        sample_scores[d - 1] = "休"
                except:
                    pass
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
                    row_data.append("休")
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
    """获取厂长经营报表可选的事业部列表、车间列表与报表目录"""
    from app.models.master_data import BaseWorkshop
    db = SessionLocal()
    try:
        workshops = (
            db.query(BaseWorkshop)
            .filter(BaseWorkshop.is_active == True)
            .order_by(BaseWorkshop.workshop_code.asc())
            .all()
        )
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
        for (pd,) in db.query(BaseEmployee.prod_dept_name).distinct().all():
            if pd and str(pd).strip():
                bu_set.add(str(pd).strip())

        return jsonify({
            "business_units": sorted(bu_set),
            "workshops": ws_list,
            "report_types": [
                {"code": "production", "name": "生产报表", "desc": "订单计划、报工良品、报废与直通良率"},
                {"code": "efficiency", "name": "生产效率报表", "desc": "SAP报工工时与考勤工时对比及工时利用率"},
                {"code": "attendance", "name": "出勤报表", "desc": "在职编制、出勤人数/率、请假与特别关注"},
                {"code": "anomaly", "name": "异常报表", "desc": "钉钉生产异常汇报与系统预警闭环统计"},
                {"code": "compliance", "name": "加班与资质合规", "desc": "累计加班红线、健康证与上岗证有效期"},
            ],
        })
    finally:
        db.close()


@report_bp.route("/executive", methods=["GET"])
def get_executive_report():
    """统一厂长经营报表查询接口（生产/出勤/异常/合规 × 日/周/月 × 事业部/车间）"""
    from collections import defaultdict
    from app.models.master_data import BaseWorkshop
    from app.models.dingtalk_anomaly import BizDingtalkAnomaly
    from app.models.alert_engine import BizAlertEvent
    from app.services.attendance_report_service import compute_attendance_and_focus_metrics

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
        # 1. 解析当前筛选范围下的车间与人员集合
        ws_q = db.query(BaseWorkshop).filter(BaseWorkshop.is_active == True)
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
        scope_label = " / ".join(scope_parts) if scope_parts else "全部事业部 · 全部正式车间"

        # ================= A. 生产日报 / 周报 / 月报 =================
        if report_type == "production":
            title = f"生产{period_suffix}"
            # 若选了车间，按车间关联的 SAP 工作中心过滤（若未配置工作中心对照则按全部/名称模糊匹配）
            sap_wcs = set()
            for w in scoped_workshops:
                if w.sap_work_center_code:
                    for tk in str(w.sap_work_center_code).split(","):
                        if tk.strip():
                            sap_wcs.add(tk.strip())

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
            if workshop_code and sap_wcs:
                wc_conds = [BizProductionOrder.work_centers.like(f"%{wc}%") for wc in sap_wcs]
                ord_q = ord_q.filter(or_(*wc_conds))
                conf_q = conf_q.filter(BizProductionConfirmation.work_center_code.in_(list(sap_wcs)))

            orders = ord_q.order_by(BizProductionOrder.plan_start_time.desc()).limit(500).all()
            confs = conf_q.order_by(BizProductionConfirmation.posting_date.desc(), BizProductionConfirmation.id.desc()).limit(500).all()

            total_plan = round(sum(float(o.target_quantity or 0) for o in orders), 2)
            total_good = round(sum(float(c.yield_quantity or 0) for c in confs), 2)
            total_scrap = round(sum(float(c.scrap_quantity or 0) for c in confs), 2)
            ach_rate = round(total_good / total_plan * 100, 1) if total_plan > 0 else 0.0
            fpy = round(total_good / (total_good + total_scrap) * 100, 1) if (total_good + total_scrap) > 0 else 100.0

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
                    {"label": "报废数量", "value": total_scrap, "unit": "件", "tone": "amber"},
                    {"label": "直通良率 (FPY)", "value": f"{fpy}%", "unit": "", "tone": "blue"},
                    {"label": "计划达成率", "value": f"{ach_rate}%", "unit": "", "tone": "purple"},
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

            sap_wcs = set()
            for w in scoped_workshops:
                if w.sap_work_center_code:
                    for tk in str(w.sap_work_center_code).split(","):
                        if tk.strip():
                            sap_wcs.add(tk.strip())

            conf_q = db.query(BizProductionConfirmation).filter(
                BizProductionConfirmation.posting_date >= start_d,
                BizProductionConfirmation.posting_date <= end_d,
                or_(BizProductionConfirmation.cancel_flag.is_(None), BizProductionConfirmation.cancel_flag != "Y"),
                or_(BizProductionConfirmation.reversed_flag.is_(None), BizProductionConfirmation.reversed_flag != "Y"),
            )
            if workshop_code and sap_wcs:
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

        # ================= D. 加班与双证合规日报 / 周报 / 月报 =================
        title = f"加班与资质合规{period_suffix}"
        m = compute_attendance_and_focus_metrics(db, scoped_emps, end_d)
        focus_list = m["details"]["focus"]
        ot_over = sum(1 for x in focus_list if "加班已超时" in x["risk_tags"])
        ot_warn = sum(1 for x in focus_list if "加班即将超时" in x["risk_tags"])
        hc_bad = sum(1 for x in focus_list if "无健康证/过期" in x["risk_tags"])
        wc_bad = sum(1 for x in focus_list if "无上岗证/技能过期" in x["risk_tags"])

        ws_comp = defaultdict(lambda: {"headcount": 0, "ot_over": 0, "ot_warn": 0, "hc_bad": 0, "wc_bad": 0, "focus": 0})
        for e in scoped_emps:
            w = (e.workshop_code or "-").split(",")[0].strip()
            ws_comp[w]["headcount"] += 1
        for x in focus_list:
            w = (x["workshop_code"] or "-").split(",")[0].strip()
            ws_comp[w]["focus"] += 1
            if "加班已超时" in x["risk_tags"]:
                ws_comp[w]["ot_over"] += 1
            if "加班即将超时" in x["risk_tags"]:
                ws_comp[w]["ot_warn"] += 1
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
                "overtime_hours": x["overtime_hours"],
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
                {"label": "加班超限/临近", "value": f"{ot_over}/{ot_warn}", "unit": "人", "tone": "red"},
                {"label": "健康证异常", "value": hc_bad, "unit": "人", "tone": "purple"},
                {"label": "上岗证/技能异常", "value": wc_bad, "unit": "人", "tone": "blue"},
            ],
            "summary_title": "分车间合规风险分布",
            "summary_columns": [
                {"prop": "workshop_code", "label": "所属车间", "width": 135},
                {"prop": "headcount", "label": "在职人数", "width": 95},
                {"prop": "focus", "label": "特别关注", "width": 95},
                {"prop": "ot_over", "label": "加班已超时", "width": 105},
                {"prop": "ot_warn", "label": "加班临近", "width": 95},
                {"prop": "hc_bad", "label": "健康证异常", "width": 105},
                {"prop": "wc_bad", "label": "上岗证/技能异常", "width": 130},
            ],
            "summary_rows": summary_rows,
            "detail_title": f"合规风险人员明细（共 {len(detail_rows)} 人）",
            "detail_columns": [
                {"prop": "employee_id", "label": "工号", "width": 110},
                {"prop": "name", "label": "姓名", "width": 90},
                {"prop": "workshop_code", "label": "所属车间", "width": 125},
                {"prop": "prod_dept_name", "label": "事业部", "width": 165},
                {"prop": "overtime_hours", "label": "本月加班(H)", "width": 105},
                {"prop": "risk_tags", "label": "风险标签", "width": 175},
                {"prop": "risk_reason", "label": "风险详情", "width": 260},
            ],
            "detail_rows": detail_rows,
        })
    finally:
        db.close()
