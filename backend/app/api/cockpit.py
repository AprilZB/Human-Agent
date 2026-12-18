from flask import Blueprint, jsonify, request, send_file, Response
from sqlalchemy import func, or_
from datetime import datetime, date, timedelta
import asyncio
import hashlib
import mimetypes
import urllib.parse
import urllib.request
import httpx
import os

from collections import Counter, defaultdict
from app.core.database import SessionLocal, engine, Base
from app.models.master_data import BaseEmployee, BaseEmployeeSkill, BaseWorkshop, BaseTeam, BaseDefectReason
from app.models.production import (
    BizProductionOrder,
    BizWorkOrder,
    BizProductionConfirmation,
    BizEmployeeAttendance,
    BizEmployeeDailyGrade,
    TaskPersonnelAssignment,
    BaseProcess,
    BizEquipment,
    BizProcessDefectLog,
    BizWorkstationStatus,
    BizAlertMarquee,
)
from app.models.dingtalk_anomaly import BizDingtalkAnomaly
from app.models.sap_sync import SapOdsOrderOperation
from app.models.system import SysConfig
from app.services.dingtalk_anomaly_service import (
    get_marquee_alerts_for_cockpit,
    get_anomaly_detail_dict,
)

cockpit_bp = Blueprint('cockpit', __name__)

DEFAULT_TARGET_FPY = 98.50


def ensure_cockpit_tables():
    """仅确保看板业务表结构存在，不再注入演示种子数据"""
    try:
        Base.metadata.create_all(bind=engine)
    except Exception as ex:
        print(f"Create cockpit tables warning: {ex}")


def _parse_date(date_str: str) -> date:
    if date_str:
        try:
            return datetime.strptime(date_str[:10], '%Y-%m-%d').date()
        except ValueError:
            pass
    return date.today()


def _match_workshop_filter(workshop_code: str):
    """匹配员工 workshop_code（支持多车间逗号分隔精确匹配）"""
    return or_(
        BaseEmployee.workshop_code == workshop_code,
        BaseEmployee.workshop_code.like(f"{workshop_code},%"),
        BaseEmployee.workshop_code.like(f"%,{workshop_code}"),
        BaseEmployee.workshop_code.like(f"%,{workshop_code},%"),
    )


def _get_real_workshops_summary(db):
    """
    基于正式车间主数据 BaseWorkshop(is_active=True) 与在职员工汇总全厂正式车间清单，按在职人数降序返回：
    [{ workshop_code, workshop_name, business_units, headcount, manager_name, valid_health, valid_work }]
    """
    formal_ws_list = (
        db.query(BaseWorkshop)
        .filter(BaseWorkshop.is_active == True)
        .order_by(BaseWorkshop.workshop_code.asc())
        .all()
    )
    active_emps = db.query(BaseEmployee).filter(BaseEmployee.status == '在职').all()
    ws_emps = defaultdict(list)
    for e in active_emps:
        if not e.workshop_code:
            continue
        tokens = [t.strip() for t in str(e.workshop_code).split(',') if t.strip()]
        for tk in tokens:
            ws_emps[tk].append(e)

    res = []
    if formal_ws_list:
        for ws in formal_ws_list:
            wcode = ws.workshop_code
            emps = ws_emps.get(wcode, [])
            mgr_name = ws.manager_name or ws.supervisor_name or ws.dept_head_name or '-'
            res.append({
                "workshop_code": wcode,
                "workshop_name": ws.workshop_name or wcode,
                "business_units": ws.business_units or "",
                "headcount": len(emps),
                "manager_name": mgr_name,
                "employee_ids": [e.employee_id for e in emps],
                "valid_health": sum(1 for e in emps if e.health_cert_status == '有效'),
                "valid_work": sum(1 for e in emps if e.work_cert_status == '有效'),
            })
    else:
        for ws_name, emps in ws_emps.items():
            mgr_counter = Counter(e.department_head_name for e in emps if e.department_head_name)
            mgr_name = mgr_counter.most_common(1)[0][0] if mgr_counter else '-'
            res.append({
                "workshop_code": ws_name,
                "workshop_name": ws_name,
                "business_units": "",
                "headcount": len(emps),
                "manager_name": mgr_name,
                "employee_ids": [e.employee_id for e in emps],
                "valid_health": sum(1 for e in emps if e.health_cert_status == '有效'),
                "valid_work": sum(1 for e in emps if e.work_cert_status == '有效'),
            })
    res.sort(key=lambda x: (-x["headcount"], x["workshop_name"]))
    return res


def _get_workshop_employees(db, workshop_code: str):
    """获取指定正式车间的全部在职员工（严格以正式所属车间 workshop_code 为准）"""
    ws = (workshop_code or '').strip()
    if not ws or ws == '全厂事业部':
        return []
    return (
        db.query(BaseEmployee)
        .filter(
            BaseEmployee.status == '在职',
            _match_workshop_filter(ws),
        )
        .order_by(BaseEmployee.employee_id.asc())
        .all()
    )


def _get_team_employees(db, workshop_code: str, team_code: str, employee_id: str = ''):
    """
    获取班组长/车间管理范围内的全部在职人员：
    - 业务规则：一个车间不分班组，直接组长可查看所属/管辖车间内的所有作业员进行派工。
    """
    if workshop_code and workshop_code != '全厂事业部':
        return _get_workshop_employees(db, workshop_code)
    return []


def _calc_production_stats(db, target_date: date, month_mode: bool = False):
    """严格汇总真实生产计划产量、报工良品、报废、达成率与FPY直通良率（无数据时返回 0 / None，不造假兜底）"""
    if month_mode:
        start_dt = datetime.combine(target_date.replace(day=1), datetime.min.time())
        end_dt = datetime.combine(target_date, datetime.max.time())
    else:
        start_dt = datetime.combine(target_date, datetime.min.time())
        end_dt = datetime.combine(target_date, datetime.max.time())

    orders = db.query(BizProductionOrder).filter(
        BizProductionOrder.plan_start_time >= start_dt,
        BizProductionOrder.plan_start_time <= end_dt
    ).all()

    total_target = sum(int(o.target_quantity or 0) for o in orders)
    order_codes = [o.order_code for o in orders]

    if order_codes:
        agg_row = db.query(
            func.coalesce(func.sum(BizProductionConfirmation.yield_quantity), 0),
            func.coalesce(func.sum(BizProductionConfirmation.scrap_quantity), 0),
        ).filter(
            BizProductionConfirmation.order_code.in_(order_codes),
            BizProductionConfirmation.reversed_flag == 'N',
            BizProductionConfirmation.cancel_flag == 'N',
        ).first()
    else:
        agg_row = db.query(
            func.coalesce(func.sum(BizProductionConfirmation.yield_quantity), 0),
            func.coalesce(func.sum(BizProductionConfirmation.scrap_quantity), 0),
        ).filter(
            BizProductionConfirmation.exec_datetime >= start_dt,
            BizProductionConfirmation.exec_datetime <= end_dt,
            BizProductionConfirmation.reversed_flag == 'N',
            BizProductionConfirmation.cancel_flag == 'N',
        ).first()

    total_yield = float(agg_row[0] or 0) if agg_row else 0.0
    total_scrap = float(agg_row[1] or 0) if agg_row else 0.0

    defect_q = db.query(BizProcessDefectLog).filter(
        BizProcessDefectLog.record_date >= start_dt.date(),
        BizProcessDefectLog.record_date <= end_dt.date(),
    )
    manual_defect_qty = sum(int(d.defect_qty or 0) for d in defect_q.all())

    effective_scrap = total_scrap + manual_defect_qty
    total_output = total_yield + effective_scrap
    fpy = round((total_yield / total_output * 100), 2) if total_output > 0 else None
    achievement_rate = round((total_yield / total_target * 100), 1) if total_target > 0 else None

    # 仅统计该时间范围关联的工单状态
    if order_codes:
        pending_wos = db.query(BizWorkOrder).filter(
            BizWorkOrder.order_code.in_(order_codes),
            BizWorkOrder.status.in_(['PENDING', 'UNASSIGNED'])
        ).count()
        assigned_wos = db.query(BizWorkOrder).filter(
            BizWorkOrder.order_code.in_(order_codes),
            BizWorkOrder.status == 'ASSIGNED'
        ).count()
    else:
        pending_wos = 0
        assigned_wos = 0

    main_material = orders[0].material_code if orders else ''

    return {
        "order_count": len(orders),
        "total_target": total_target,
        "total_yield": int(total_yield),
        "total_scrap": int(effective_scrap),
        "fpy": fpy,
        "target_fpy": DEFAULT_TARGET_FPY,
        "achievement_rate": achievement_rate,
        "pending_wo_count": pending_wos,
        "assigned_wo_count": assigned_wos,
        "main_material": main_material,
    }


@cockpit_bp.route("/alerts", methods=["GET"])
def get_cockpit_alerts():
    """通用走马灯预警接口（供派工工作台等页面读取真实预警，无演示假数据）"""
    ensure_cockpit_tables()
    db = SessionLocal()
    try:
        role = (request.args.get('role') or 'TEAM_LEADER').strip()
        workshop_code = (request.args.get('workshop_code') or '').strip()
        alerts, _scope = get_marquee_alerts_for_cockpit(db, role=role, workshop_code=workshop_code)
        return jsonify({"alerts": alerts})
    finally:
        db.close()


@cockpit_bp.route("/team-leader", methods=["GET"])
def get_team_leader_cockpit():
    ensure_cockpit_tables()
    db = SessionLocal()
    try:
        req_workshop = (request.args.get('workshop_code') or '').strip()
        team_code = (request.args.get('team_code') or '').strip()
        employee_id = (request.args.get('employee_id') or '').strip()
        date_str = request.args.get('date', '')
        period = request.args.get('period', '1m')  # today, 1m, 3m, 6m
        anomaly_tab = request.args.get('anomaly_tab', 'person')  # person, station
        anomaly_scope = request.args.get('anomaly_scope', 'all')  # key, non_key, all

        target_date = _parse_date(date_str)

        real_workshops = _get_real_workshops_summary(db)
        real_ws_names = [w["workshop_code"] for w in real_workshops]
        workshop_code = req_workshop
        if (not workshop_code or workshop_code == '全厂事业部' or workshop_code == '中包车间') and real_ws_names:
            workshop_code = real_ws_names[0]

        # 可选班组：优先取该车间 BaseTeam，否则按该车间在职员工的真实直属上级自动分组
        ws_emps = _get_workshop_employees(db, workshop_code) if workshop_code else []
        available_teams = []
        db_teams = db.query(BaseTeam).filter_by(workshop_code=workshop_code).all() if workshop_code else []
        if db_teams:
            for t in db_teams:
                available_teams.append({"team_code": t.team_code, "team_name": t.team_name})
        else:
            mgr_groups = defaultdict(list)
            for e in ws_emps:
                if e.direct_manager_id and e.direct_manager_name:
                    mgr_groups[(e.direct_manager_id, e.direct_manager_name)].append(e)
            for (mid, mname), lst in sorted(mgr_groups.items(), key=lambda x: -len(x[1])):
                available_teams.append({
                    "team_code": f"MGR:{mid}",
                    "team_name": f"{mname}班组 ({len(lst)}人)"
                })

        if team_code == 'ZB_TEAM_1' or (team_code and available_teams and not any(t["team_code"] == team_code for t in available_teams)):
            team_code = available_teams[0]["team_code"] if available_teams else ''
        elif not team_code and available_teams:
            team_code = available_teams[0]["team_code"]

        team_name = next((t["team_name"] for t in available_teams if t["team_code"] == team_code), workshop_code or '未分配班组')

        managed_teams = available_teams

        # 1. 班组真实在职人员、出勤、加班与考评分析
        members = _get_team_employees(db, workshop_code, team_code, employee_id=employee_id)
        member_ids = [m.employee_id for m in members]

        max_ot_cfg = db.query(SysConfig).filter_by(config_key='MAX_OVERTIME_HOURS_PER_MONTH').first()
        max_ot = float(max_ot_cfg.config_value) if max_ot_cfg else 36.0

        ot_map = {}
        today_atts = []
        grades = []
        if member_ids:
            att_rows = db.query(
                BizEmployeeAttendance.employee_id,
                func.sum(BizEmployeeAttendance.calculated_overtime).label('ot')
            ).filter(
                BizEmployeeAttendance.employee_id.in_(member_ids),
                BizEmployeeAttendance.attendance_date >= target_date.replace(day=1),
                BizEmployeeAttendance.attendance_date <= target_date
            ).group_by(BizEmployeeAttendance.employee_id).all()
            ot_map = {r[0]: float(r[1] or 0) for r in att_rows}

            today_atts = db.query(BizEmployeeAttendance).filter(
                BizEmployeeAttendance.employee_id.in_(member_ids),
                BizEmployeeAttendance.attendance_date == target_date
            ).all()

            grades = db.query(BizEmployeeDailyGrade).filter(
                BizEmployeeDailyGrade.employee_id.in_(member_ids),
                BizEmployeeDailyGrade.grade_date >= target_date.replace(day=1),
                BizEmployeeDailyGrade.grade_date <= target_date
            ).all()

        absent_count = sum(1 for a in today_atts if a.attendance_status in ['请假', '旷工', '缺勤', '休息'])
        has_today_att = len(today_atts) > 0

        emp_grade_deltas = {eid: 0 for eid in member_ids}
        emp_neg_counts = {eid: 0 for eid in member_ids}
        for g in grades:
            val = g.score if g.score is not None else 0
            if val >= 50:
                val = val - 86
            emp_grade_deltas[g.employee_id] = emp_grade_deltas.get(g.employee_id, 0) + val
            if val < 0:
                emp_neg_counts[g.employee_id] = emp_neg_counts.get(g.employee_id, 0) + 1

        standard_headcount = len(members)
        actual_headcount = max(0, len(today_atts) - absent_count) if has_today_att else 0
        new_emp_count = sum(1 for m in members if m.health_cert_status != '有效' or m.work_cert_status != '有效')
        special_focus_count = sum(
            1 for m in members
            if (m.health_cert_status != '有效' or m.work_cert_status != '有效'
                or ot_map.get(m.employee_id, 0) >= max_ot * 0.8
                or emp_neg_counts.get(m.employee_id, 0) > 0)
        )
        ot_warn_count = sum(1 for eid in member_ids if ot_map.get(eid, 0) >= max_ot * 0.8)

        # 2. 当日生产与良率数据（严格按真实当天查询，无数据则返回 0 / None）
        prod_stats = _calc_production_stats(db, target_date, month_mode=False)

        # 3. 工位矩阵（严格按真实车间查询，不兜底 ZB_TEAM_1）
        stations = []
        if workshop_code:
            st_q = db.query(BizWorkstationStatus).filter_by(workshop_code=workshop_code)
            if team_code and not team_code.startswith('MGR:'):
                st_q = st_q.filter_by(team_code=team_code)
            stations = st_q.all()
        emp_station_map = {s.current_employee_id: s for s in stations if s.current_employee_id}

        anomalies = []
        if anomaly_tab == 'station':
            for idx, st in enumerate(stations, 1):
                if anomaly_scope == 'key' and not st.is_key_station:
                    continue
                if anomaly_scope == 'non_key' and st.is_key_station:
                    continue
                cnt = 1 if st.station_tag in ['NEW', 'FOCUS', 'GAP'] else 0
                anomalies.append({
                    "rank": idx,
                    "code": st.station_code,
                    "name": st.station_name,
                    "metric": st.current_employee_name or '未分配',
                    "anomaly_count": cnt,
                    "tag": st.station_tag,
                    "detail": st.remark or '工位运行正常'
                })
        else:
            for idx, m in enumerate(members, 1):
                st = emp_station_map.get(m.employee_id)
                is_key = st.is_key_station if st else ('组长' in (m.position or '') or '主管' in (m.position or ''))
                if anomaly_scope == 'key' and not is_key:
                    continue
                if anomaly_scope == 'non_key' and is_key:
                    continue
                ot_h = round(ot_map.get(m.employee_id, 0), 1)
                neg_c = emp_neg_counts.get(m.employee_id, 0)
                cert_issue = (m.health_cert_status != '有效' or m.work_cert_status != '有效')
                total_anom = neg_c + (1 if ot_h >= max_ot * 0.8 else 0) + (1 if cert_issue else 0)
                monthly_score = 80 + emp_grade_deltas.get(m.employee_id, 0)

                reasons = []
                if cert_issue:
                    reasons.append(f"资质提示(健康证:{m.health_cert_status or '无健康证'}, 上岗证:{m.work_cert_status or '无上岗证'})")
                if ot_h >= max_ot * 0.8:
                    reasons.append(f"当月累计加班 {ot_h}H 临近{int(max_ot)}H上限")
                if neg_c > 0:
                    reasons.append(f"本月日考评出现 {neg_c} 次扣分")
                if not reasons:
                    reasons.append("双证有效，当月无异常记录")

                metric_label = f"考评{monthly_score}分" if grades else ("双证待完善" if cert_issue else "资质有效")
                if ot_h >= max_ot * 0.8:
                    metric_label = f"加班{ot_h}H"

                anomalies.append({
                    "rank": idx,
                    "code": m.employee_id,
                    "name": m.name,
                    "metric": metric_label,
                    "anomaly_count": total_anom,
                    "monthly_score": monthly_score,
                    "overtime_hours": ot_h,
                    "detail": "；".join(reasons)
                })
            anomalies.sort(key=lambda x: (-x['anomaly_count'], x['rank']))
            for i, item in enumerate(anomalies, 1):
                item['rank'] = i

        # 4. 设备台账（严格按真实车间查询，不兜底演示设备）
        eq_list = []
        if workshop_code:
            eq_q = db.query(BizEquipment).filter_by(workshop_code=workshop_code)
            if team_code and not team_code.startswith('MGR:'):
                eq_q = eq_q.filter_by(team_code=team_code)
            eq_list = eq_q.all()

        eq_total = len(eq_list)
        eq_inspected = sum(1 for e in eq_list if e.today_inspected and e.last_inspect_time and e.last_inspect_time.date() == target_date)
        eq_maint_due = sum(1 for e in eq_list if e.status == 'MAINT_DUE')
        eq_repairing = sum(1 for e in eq_list if e.status == 'REPAIRING')
        eq_repair_hours = sum(float(e.est_repair_hours or 0) for e in eq_list if e.status == 'REPAIRING')

        cat_counts = {}
        for e in eq_list:
            cat_counts[e.category] = cat_counts.get(e.category, 0) + 1
        equipment_distribution = [{"name": k, "value": v} for k, v in cat_counts.items()]

        # 5. 制程不良 TOP10（严格按真实车间与时间窗口查询，不兜底全表）
        days_map = {'today': 0, '1m': 30, '3m': 90, '6m': 180}
        delta_days = days_map.get(period, 30)
        since_date = target_date - timedelta(days=delta_days)
        defect_rows = []
        if workshop_code:
            defect_rows = db.query(BizProcessDefectLog).filter(
                BizProcessDefectLog.workshop_code == workshop_code,
                BizProcessDefectLog.record_date >= since_date,
                BizProcessDefectLog.record_date <= target_date
            ).order_by(BizProcessDefectLog.defect_qty.desc()).limit(10).all()

        top_defects = []
        for idx, d in enumerate(defect_rows, 1):
            denom = d.total_inspected_qty if d.total_inspected_qty and d.total_inspected_qty > 0 else 0
            rate = f"{round(d.defect_qty / denom * 100, 2)}%" if denom > 0 else "-"
            top_defects.append({
                "rank": idx,
                "id": d.id,
                "defect_code": d.defect_code,
                "defect_name": d.defect_name,
                "defect_rate": rate,
                "defect_qty": d.defect_qty,
                "root_cause": d.root_cause or '待分析',
                "action_taken": d.action_taken or '持续跟踪',
                "record_date": str(d.record_date),
                "recorded_by": d.recorded_by or '-'
            })

        # 6. 产线对应成员表（真实班组上级/部门负责人 + 班组骨干，不写死测试工号）
        line_members = []
        seen_lm = set()
        # 加入真实直属上级和部门负责人
        lead_ids = []
        for m in members:
            if m.direct_manager_id and m.direct_manager_id not in lead_ids:
                lead_ids.append(m.direct_manager_id)
            if m.department_head_id and m.department_head_id not in lead_ids:
                lead_ids.append(m.department_head_id)
            if len(lead_ids) >= 3:
                break
        if lead_ids:
            lead_emps = db.query(BaseEmployee).filter(BaseEmployee.employee_id.in_(lead_ids)).all()
            for s in lead_emps:
                seen_lm.add(s.employee_id)
                line_members.append({
                    "department": s.prod_dept_name or s.department_name or workshop_code,
                    "role": s.prod_position or s.position or '负责人',
                    "name": s.name,
                    "employee_id": s.employee_id,
                    "contact": s.employee_id,
                    "status_label": "上级/负责人",
                    "online": True
                })
        for m in members[:8]:
            if m.employee_id in seen_lm:
                continue
            seen_lm.add(m.employee_id)
            line_members.append({
                "department": m.prod_dept_name or m.department_name or workshop_code,
                "role": m.prod_position or m.position or '作业员',
                "name": m.name,
                "employee_id": m.employee_id,
                "contact": m.employee_id,
                "status_label": "双证有效" if (m.health_cert_status == '有效' and m.work_cert_status == '有效') else "资质待补",
                "online": True
            })

        # 7. 当日待派工最新一条工单快捷摘要
        start_dt = datetime.combine(target_date, datetime.min.time())
        end_dt = datetime.combine(target_date, datetime.max.time())
        next_pending_wo = (
            db.query(BizWorkOrder)
            .join(BizProductionOrder, BizWorkOrder.order_code == BizProductionOrder.order_code)
            .filter(
                BizWorkOrder.status.in_(['PENDING', 'UNASSIGNED']),
                BizProductionOrder.plan_start_time >= start_dt,
                BizProductionOrder.plan_start_time <= end_dt,
            )
            .order_by(BizWorkOrder.created_at.desc())
            .first()
        )
        quick_wo = None
        if next_pending_wo:
            proc = db.query(BaseProcess).filter_by(process_code=next_pending_wo.process_code).first()
            assigns = db.query(TaskPersonnelAssignment).filter_by(work_order_code=next_pending_wo.work_order_code).all()
            rec_names = []
            for a in assigns:
                emp = db.query(BaseEmployee).filter_by(employee_id=a.employee_id).first()
                rec_names.append(emp.name if emp else a.employee_id)
            quick_wo = {
                "work_order_code": next_pending_wo.work_order_code,
                "order_code": next_pending_wo.order_code,
                "process_name": proc.process_name if proc else next_pending_wo.process_code,
                "required_count": next_pending_wo.required_count or 1,
                "recommended_names": rec_names,
                "recommended_ids": [a.employee_id for a in assigns]
            }

        # 8. 走马灯预警列表（真实钉钉异常 + 人工公告）
        alerts, _marquee_scope = get_marquee_alerts_for_cockpit(
            db, role='TEAM_LEADER', workshop_code=workshop_code
        )

        # 9. AI 生产指南（严格基于真实数据生成，无数据明确提示待录入）
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        maint_due_names = [e.equipment_code for e in eq_list if e.status == 'MAINT_DUE']
        repairing_names = [e.equipment_code for e in eq_list if e.status == 'REPAIRING']
        top1_defect = top_defects[0]['defect_name'] if top_defects else ''
        att_text = (
            f"{actual_headcount}/{standard_headcount} ({round(actual_headcount / max(1, standard_headcount) * 100)}%)"
            if has_today_att and standard_headcount > 0
            else f"未同步/{standard_headcount}"
        )

        ai_guides = {
            "personnel": {
                "title": "人员指南",
                "update_time": now_str,
                "items": [
                    f"本班组在职编制 {standard_headcount} 人；今日考勤记录 {'已同步 ' + str(actual_headcount) + ' 人在岗' if has_today_att else '暂无当日考勤数据（待同步盖雅考勤）'}。",
                    f"双证待完善 {new_emp_count} 人，重点关注 {special_focus_count} 人，本月加班临近红线 {ot_warn_count} 人。",
                    f"本月日考评记录 {len(grades)} 条{'（待班组长在员工考评页录入）' if not grades else ''}。"
                ]
            },
            "product": {
                "title": "产品指南 (良率分析)",
                "update_time": now_str,
                "items": [
                    f"当日直通良率 (FPY): {(str(prod_stats['fpy']) + '%') if prod_stats['fpy'] is not None else '暂无当日报工数据'} | 目标: {prod_stats['target_fpy']}%",
                    f"当日报工良品 {prod_stats['total_yield']} 件，报废/不良 {prod_stats['total_scrap']} 件。",
                    f"周期内首要制程不良：{top1_defect if top1_defect else '暂无制程不良记录（可在人工数据维护中登记）'}。"
                ]
            },
            "equipment": {
                "title": "设备指南 (人工点检+台账)",
                "update_time": now_str,
                "items": [
                    f"车间【{workshop_code or '-'}】当前建档设备 {eq_total} 台{'（暂无设备记录，请业务在人工数据维护中录入）' if eq_total == 0 else f'，今日已点检 {eq_inspected}/{eq_total} 台'}。",
                    f"维修中设备 {eq_repairing} 台{('：' + ', '.join(repairing_names)) if repairing_names else ''}。",
                    f"待保养设备 {eq_maint_due} 台{('：' + ', '.join(maint_due_names)) if maint_due_names else ''}。"
                ]
            },
            "progress": {
                "title": "生产进度 (达成率)",
                "update_time": now_str,
                "items": [
                    f"当日计划订单 {prod_stats['order_count']} 单，计划总产量 {prod_stats['total_target']} 件，报工良品 {prod_stats['total_yield']} 件。",
                    f"当日计划达成率: {(str(prod_stats['achievement_rate']) + '%') if prod_stats['achievement_rate'] is not None else '暂无当日排产数据'}。",
                    f"当日已派工 {prod_stats['assigned_wo_count']} 单，待派工 {prod_stats['pending_wo_count']} 单。"
                ]
            },
            "advice": {
                "title": "生产建议与主动决策",
                "update_time": now_str,
                "items": [
                    f"1.【派工状态】当日待派工任务 {prod_stats['pending_wo_count']} 笔{'，请前往派工工作台确认派发' if prod_stats['pending_wo_count'] > 0 else '（暂无当日待派工单）'}。",
                    f"2.【数据完善】{'当前车间尚未维护设备台账与工位分布，请业务人员通过【人工数据维护】补录基础台账。' if eq_total == 0 or len(stations) == 0 else '设备与工位台账已建档，请按班次保持每日人工点检更新。'}",
                    f"3.【资质关注】当前班组有 {new_emp_count} 人健康证或上岗证未生效，请安排合规复核。"
                ]
            }
        }

        from app.services.attendance_report_service import compute_attendance_and_focus_metrics
        att_metrics = compute_attendance_and_focus_metrics(db, members, target_date)

        return jsonify({
            "context": {
                "workshop_code": workshop_code,
                "team_code": team_code,
                "team_name": team_name,
                "managed_teams": managed_teams,
                "available_teams": available_teams,
                "workshop_options": [{"workshop_code": w["workshop_code"], "workshop_name": w["workshop_name"], "headcount": w["headcount"]} for w in real_workshops],
                "main_material": prod_stats['main_material'] or '-',
                "date": target_date.strftime('%Y-%m-%d'),
                "attendance_text": att_text
            },
            "pedestals": {
                "attended_count": att_metrics["attended_count"],
                "attendance_rate": att_metrics["attendance_rate"],
                "leave_count": att_metrics["leave_count"],
                "focus_count": att_metrics["focus_count"],
                "total_headcount": att_metrics["total_headcount"],
                "has_attendance_data": att_metrics["has_attendance_data"],
                "standard_count": standard_headcount,
                "new_count": new_emp_count,
                "gap_count": absent_count,
            },
            "pedestal_details": att_metrics,
            "rings": {
                "quality_alert_count": len([d for d in top_defects if d['defect_qty'] >= 5]),
                "overdue_order_count": 1 if (prod_stats['achievement_rate'] is not None and prod_stats['achievement_rate'] < 95) else 0,
                "pending_dispatch_count": prod_stats['pending_wo_count'],
                "overtime_warn_count": ot_warn_count
            },
            "alerts": alerts,
            "anomalies": anomalies,
            "workstations": [{
                "station_code": s.station_code,
                "station_name": s.station_name,
                "station_tag": s.station_tag,
                "is_key_station": s.is_key_station,
                "current_employee_id": s.current_employee_id,
                "current_employee_name": s.current_employee_name,
                "remark": s.remark
            } for s in stations],
            "quick_work_order": quick_wo,
            "line_members": line_members,
            "ai_guides": ai_guides,
            "top_defects": top_defects,
            "equipment_summary": {
                "total": eq_total,
                "inspected": eq_inspected,
                "maint_due": eq_maint_due,
                "repairing": eq_repairing,
                "est_repair_hours": round(eq_repair_hours, 2),
                "distribution": equipment_distribution
            }
        })
    finally:
        db.close()


@cockpit_bp.route("/workshop-manager", methods=["GET"])
def get_workshop_manager_cockpit():
    ensure_cockpit_tables()
    db = SessionLocal()
    try:
        req_workshop = (request.args.get('workshop_code') or '').strip()
        target_date = _parse_date(request.args.get('date', ''))
        month_start = target_date.replace(day=1)

        real_workshops = _get_real_workshops_summary(db)
        real_ws_names = [w["workshop_code"] for w in real_workshops]
        workshop_code = req_workshop
        if (not workshop_code or workshop_code == '全厂事业部' or workshop_code == '中包车间') and real_ws_names:
            workshop_code = real_ws_names[0]

        ws_emps = _get_workshop_employees(db, workshop_code) if workshop_code else []
        ws_eids = [e.employee_id for e in ws_emps]

        max_ot_cfg = db.query(SysConfig).filter_by(config_key='MAX_OVERTIME_HOURS_PER_MONTH').first()
        max_ot = float(max_ot_cfg.config_value) if max_ot_cfg else 36.0

        # 当月考勤、加班与考评（严格按真实数据，不造假）
        ot_map = {}
        today_att_map = {}
        grade_delta_map = {}
        if ws_eids:
            for eid, ot in db.query(
                BizEmployeeAttendance.employee_id,
                func.sum(BizEmployeeAttendance.calculated_overtime)
            ).filter(
                BizEmployeeAttendance.employee_id.in_(ws_eids),
                BizEmployeeAttendance.attendance_date >= month_start,
                BizEmployeeAttendance.attendance_date <= target_date
            ).group_by(BizEmployeeAttendance.employee_id).all():
                ot_map[eid] = float(ot or 0)

            for a in db.query(BizEmployeeAttendance).filter(
                BizEmployeeAttendance.employee_id.in_(ws_eids),
                BizEmployeeAttendance.attendance_date == target_date
            ).all():
                today_att_map[a.employee_id] = a.attendance_status

            for g in db.query(BizEmployeeDailyGrade).filter(
                BizEmployeeDailyGrade.employee_id.in_(ws_eids),
                BizEmployeeDailyGrade.grade_date >= month_start,
                BizEmployeeDailyGrade.grade_date <= target_date
            ).all():
                val = g.score if g.score is not None else 0
                if val >= 50:
                    val = val - 86
                grade_delta_map[g.employee_id] = grade_delta_map.get(g.employee_id, 0) + val

        eq_all = db.query(BizEquipment).filter_by(workshop_code=workshop_code).all() if workshop_code else []
        prod_stats = _calc_production_stats(db, target_date, month_mode=True)

        # 构建班组列表：优先 BaseTeam，否则按真实直属上级聚合
        db_teams = db.query(BaseTeam).filter_by(workshop_code=workshop_code).all() if workshop_code else []
        team_cards = []
        if db_teams:
            for t in db_teams:
                t_members = [e for e in ws_emps if t.leader_id and e.direct_manager_id == t.leader_id]
                t_eids = [e.employee_id for e in t_members]
                t_eqs = [e for e in eq_all if e.team_code == t.team_code]
                t_eq_ok = sum(1 for e in t_eqs if e.today_inspected and e.last_inspect_time and e.last_inspect_time.date() == target_date)
                t_atts = [today_att_map[eid] for eid in t_eids if eid in today_att_map]
                t_actual = sum(1 for s in t_atts if s not in ['请假', '旷工', '缺勤', '休息']) if t_atts else 0
                t_ot_vals = [ot_map.get(eid, 0) for eid in t_eids]
                ot_avg = round(sum(t_ot_vals) / len(t_ot_vals), 1) if t_ot_vals else 0.0
                leader_emp = db.query(BaseEmployee).filter_by(employee_id=t.leader_id).first() if t.leader_id else None
                team_cards.append({
                    "team_code": t.team_code,
                    "team_name": t.team_name,
                    "leader_name": leader_emp.name if leader_emp else (t.leader_id or '-'),
                    "headcount": len(t_members),
                    "actual_count": t_actual,
                    "achievement_rate": None,
                    "fpy": None,
                    "pending_wo": 0,
                    "eq_inspected_text": f"{t_eq_ok}/{len(t_eqs)}" if t_eqs else "未录入",
                    "ot_avg": ot_avg,
                    "ot_load_pct": min(100, round(ot_avg / max_ot * 100)) if ot_avg > 0 else 0,
                    "score_avg": round(sum(80 + grade_delta_map.get(eid, 0) for eid in t_eids) / len(t_eids), 1) if (t_eids and grade_delta_map) else None,
                    "status": "normal",
                    "note": f"在职 {len(t_members)} 人，持有效上岗证 {sum(1 for e in t_members if e.work_cert_status == '有效')} 人"
                })
        else:
            mgr_groups = defaultdict(list)
            for e in ws_emps:
                key = (e.direct_manager_id or 'UNASSIGNED', e.direct_manager_name or '未指定上级')
                mgr_groups[key].append(e)
            for (mid, mname), t_members in sorted(mgr_groups.items(), key=lambda x: -len(x[1])):
                t_eids = [e.employee_id for e in t_members]
                t_atts = [today_att_map[eid] for eid in t_eids if eid in today_att_map]
                t_actual = sum(1 for s in t_atts if s not in ['请假', '旷工', '缺勤', '休息']) if t_atts else 0
                t_ot_vals = [ot_map.get(eid, 0) for eid in t_eids]
                ot_avg = round(sum(t_ot_vals) / len(t_ot_vals), 1) if t_ot_vals else 0.0
                valid_w = sum(1 for e in t_members if e.work_cert_status == '有效')
                valid_h = sum(1 for e in t_members if e.health_cert_status == '有效')
                team_cards.append({
                    "team_code": f"MGR:{mid}",
                    "team_name": f"{mname}班组",
                    "leader_name": mname,
                    "headcount": len(t_members),
                    "actual_count": t_actual,
                    "achievement_rate": None,
                    "fpy": None,
                    "pending_wo": 0,
                    "eq_inspected_text": "未录入",
                    "ot_avg": ot_avg,
                    "ot_load_pct": min(100, round(ot_avg / max_ot * 100)) if ot_avg > 0 else 0,
                    "score_avg": round(sum(80 + grade_delta_map.get(eid, 0) for eid in t_eids) / len(t_eids), 1) if (t_eids and grade_delta_map) else None,
                    "status": "normal",
                    "note": f"健康证有效 {valid_h}/{len(t_members)}，上岗证有效 {valid_w}/{len(t_members)}"
                })

        total_hc = len(ws_emps)
        total_actual = sum(1 for s in today_att_map.values() if s not in ['请假', '旷工', '缺勤', '休息']) if today_att_map else 0
        ot_warn_people = sum(1 for eid in ws_eids if ot_map.get(eid, 0) >= max_ot * 0.8)

        eq_inspected_cnt = sum(1 for e in eq_all if e.today_inspected and e.last_inspect_time and e.last_inspect_time.date() == target_date)
        eq_maint_due_cnt = sum(1 for e in eq_all if e.status == 'MAINT_DUE')
        eq_repair_cnt = sum(1 for e in eq_all if e.status == 'REPAIRING')

        # 近 7 天真实 FPY 走势（SQL聚合剔除冲销/取消单，无报工日为 null，不造假）
        fpy_trend = []
        for offset in range(6, -1, -1):
            d = target_date - timedelta(days=offset)
            day_start = datetime.combine(d, datetime.min.time())
            day_end = datetime.combine(d, datetime.max.time())
            day_row = db.query(
                func.coalesce(func.sum(BizProductionConfirmation.yield_quantity), 0),
                func.coalesce(func.sum(BizProductionConfirmation.scrap_quantity), 0),
            ).filter(
                BizProductionConfirmation.exec_datetime >= day_start,
                BizProductionConfirmation.exec_datetime <= day_end,
                BizProductionConfirmation.reversed_flag == 'N',
                BizProductionConfirmation.cancel_flag == 'N',
            ).first()
            dy = float(day_row[0] or 0) if day_row else 0.0
            ds = float(day_row[1] or 0) if day_row else 0.0
            day_fpy = round(dy / (dy + ds) * 100, 2) if (dy + ds) > 0 else None
            fpy_trend.append({"day": d.strftime('%m-%d'), "fpy": day_fpy})

        alerts, _marquee_scope = get_marquee_alerts_for_cockpit(
            db, role='WORKSHOP_MANAGER', workshop_code=workshop_code
        )

        from app.services.attendance_report_service import compute_attendance_and_focus_metrics
        ws_att_metrics = compute_attendance_and_focus_metrics(db, ws_emps, target_date)

        return jsonify({
            "workshop_code": workshop_code,
            "workshop_options": [{"workshop_code": w["workshop_code"], "workshop_name": w["workshop_name"], "headcount": w["headcount"]} for w in real_workshops],
            "date": target_date.strftime('%Y-%m-%d'),
            "pedestals": {
                "attended_count": ws_att_metrics["attended_count"],
                "attendance_rate": ws_att_metrics["attendance_rate"],
                "leave_count": ws_att_metrics["leave_count"],
                "focus_count": ws_att_metrics["focus_count"],
                "total_headcount": ws_att_metrics["total_headcount"],
                "has_attendance_data": ws_att_metrics["has_attendance_data"],
                "total_headcount_legacy": total_hc,
                "actual_headcount": total_actual,
                "has_attendance": len(today_att_map) > 0,
                "team_count": len(team_cards),
                "coord_count": eq_maint_due_cnt + eq_repair_cnt
            },
            "pedestal_details": ws_att_metrics,
            "rings": {
                "achievement_rate": prod_stats['achievement_rate'],
                "fpy": prod_stats['fpy'],
                "lagging_teams": sum(1 for c in team_cards if c['achievement_rate'] is not None and c['achievement_rate'] < 90),
                "overtime_warn_people": ot_warn_people
            },
            "alerts": alerts,
            "teams": team_cards,
            "fpy_trend": fpy_trend,
            "equipment_summary": {
                "total": len(eq_all),
                "inspected": eq_inspected_cnt,
                "maint_due": eq_maint_due_cnt,
                "repairing": eq_repair_cnt,
                "checklist": [{
                    "equipment_code": e.equipment_code,
                    "equipment_name": e.equipment_name,
                    "team_code": e.team_code,
                    "status": e.status,
                    "today_inspected": bool(e.today_inspected and e.last_inspect_time and e.last_inspect_time.date() == target_date),
                    "inspector_name": e.inspector_name or '-',
                    "next_maint_date": str(e.next_maint_date) if e.next_maint_date else '-',
                    "remark": e.remark
                } for e in eq_all[:20]]
            },
            "ai_guides": {
                "team_coord": f"车间【{workshop_code}】在职 {total_hc} 人，按直属上级汇总 {len(team_cards)} 个班组；今日考勤{'已同步 ' + str(total_actual) + ' 人' if today_att_map else '暂无当日考勤数据'}。",
                "quality": f"本月综合直通良率 FPY：{(str(prod_stats['fpy']) + '%') if prod_stats['fpy'] is not None else '暂无本月报工数据'}。",
                "equipment": f"当前车间建档设备 {len(eq_all)} 台{'（尚未录入本车间设备记录，请业务维护）' if len(eq_all) == 0 else f'，今日点检 {eq_inspected_cnt}/{len(eq_all)} 台，待保养 {eq_maint_due_cnt} 台，维修中 {eq_repair_cnt} 台'}。",
                "delivery": f"本月计划订单 {prod_stats['order_count']} 单，达成率：{(str(prod_stats['achievement_rate']) + '%') if prod_stats['achievement_rate'] is not None else '暂无本月生产订单数据'}。",
                "advice": f"1. 当前车间设备台账 {'已建档 ' + str(len(eq_all)) + ' 台' if eq_all else '为空，建议在【人工数据维护】录入本车间设备'}；2. 点击左侧任意班组卡片可下钻查看对应班组长现场看板。"
            }
        })
    finally:
        db.close()


@cockpit_bp.route("/plant-director", methods=["GET"])
def get_plant_director_cockpit():
    ensure_cockpit_tables()
    db = SessionLocal()
    try:
        target_date = _parse_date(request.args.get('date', ''))
        month_start = target_date.replace(day=1)

        total_emp = db.query(BaseEmployee).filter(BaseEmployee.status == '在职').count()
        valid_health = db.query(BaseEmployee).filter(BaseEmployee.status == '在职', BaseEmployee.health_cert_status == '有效').count()
        valid_work = db.query(BaseEmployee).filter(BaseEmployee.status == '在职', BaseEmployee.work_cert_status == '有效').count()

        # 真实当月日考评月度分分布（无数据则为 0，不兜底 68/212/88/12）
        grades_raw = db.query(
            BizEmployeeDailyGrade.employee_id,
            func.sum(BizEmployeeDailyGrade.score).label('delta')
        ).filter(
            BizEmployeeDailyGrade.grade_date >= month_start,
            BizEmployeeDailyGrade.grade_date <= target_date
        ).group_by(BizEmployeeDailyGrade.employee_id).all()
        s_cnt, a_cnt, b_cnt, c_cnt = 0, 0, 0, 0
        for _, d in grades_raw:
            score = 80 + int(d or 0)
            if score >= 95:
                s_cnt += 1
            elif score >= 85:
                a_cnt += 1
            elif score >= 80:
                b_cnt += 1
            else:
                c_cnt += 1

        # 真实当月加班合规分布
        ot_rows = db.query(
            BizEmployeeAttendance.employee_id,
            func.sum(BizEmployeeAttendance.calculated_overtime).label('ot')
        ).filter(
            BizEmployeeAttendance.attendance_date >= month_start,
            BizEmployeeAttendance.attendance_date <= target_date
        ).group_by(BizEmployeeAttendance.employee_id).all()
        safe_ot, warn_ot, crit_ot = 0, 0, 0
        for _, ot in ot_rows:
            v = float(ot or 0)
            if v >= 33:
                crit_ot += 1
            elif v >= 25:
                warn_ot += 1
            else:
                safe_ot += 1
        ot_total_people = safe_ot + warn_ot + crit_ot
        overtime_compliance_rate = round((safe_ot + warn_ot) / ot_total_people * 100, 1) if ot_total_people > 0 else None

        # 真实当日全厂出勤率（无考勤记录则返回 None）
        today_att_rows = db.query(BizEmployeeAttendance).filter(
            BizEmployeeAttendance.attendance_date == target_date
        ).all()
        today_att_map = {a.employee_id: a.attendance_status for a in today_att_rows}
        if today_att_rows:
            present_cnt = sum(1 for a in today_att_rows if a.attendance_status not in ['请假', '旷工', '缺勤', '休息'])
            attendance_rate = round(present_cnt / len(today_att_rows) * 100, 1)
        else:
            attendance_rate = None

        prod_stats = _calc_production_stats(db, target_date, month_mode=True)

        # 真实全厂车间总览（来自 APHR 在职员工所属车间）
        real_workshops = _get_real_workshops_summary(db)
        eq_all = db.query(BizEquipment).all()
        eq_by_ws = defaultdict(list)
        for e in eq_all:
            if e.workshop_code:
                eq_by_ws[e.workshop_code].append(e)

        # 统计各车间下真实班组数（按直属上级去重）
        active_mgr_ws = (
            db.query(BaseEmployee.direct_manager_id)
            .filter(
                BaseEmployee.status == '在职',
                BaseEmployee.workshop_code.isnot(None),
                BaseEmployee.workshop_code != '',
                BaseEmployee.direct_manager_id.isnot(None),
                BaseEmployee.direct_manager_id != '',
            )
            .distinct()
            .count()
        )

        workshop_cards = []
        for w in real_workshops:
            w_code = w["workshop_code"]
            w_eids = w["employee_ids"]
            w_atts = [today_att_map[eid] for eid in w_eids if eid in today_att_map]
            if w_atts:
                w_present = sum(1 for s in w_atts if s not in ['请假', '旷工', '缺勤', '休息'])
                att_str = f"{w_present}/{w['headcount']}"
            else:
                att_str = f"-/{w['headcount']}"
            w_eqs = eq_by_ws.get(w_code, [])
            workshop_cards.append({
                "workshop_code": w_code,
                "workshop_name": w["workshop_name"],
                "manager_name": w["manager_name"],
                "headcount": w["headcount"],
                "attendance": att_str,
                "achievement_rate": None,
                "fpy": None,
                "health_cert_rate": round(w["valid_health"] / max(1, w["headcount"]) * 100, 1),
                "work_cert_rate": round(w["valid_work"] / max(1, w["headcount"]) * 100, 1),
                "equipment_count": len(w_eqs),
                "status": "待录入设备" if len(w_eqs) == 0 else "运行中"
            })

        real_ws_eqs = [e for w in real_workshops for e in eq_by_ws.get(w["workshop_code"], [])]
        eq_inspected = sum(1 for e in real_ws_eqs if e.today_inspected and e.last_inspect_time and e.last_inspect_time.date() == target_date)
        eq_maint_due = sum(1 for e in real_ws_eqs if e.status == 'MAINT_DUE')

        sap_ods_ops = db.query(SapOdsOrderOperation).count() or 0
        anomaly_total = db.query(BizDingtalkAnomaly).count() or 0
        month_att_cnt = db.query(BizEmployeeAttendance).filter(
            BizEmployeeAttendance.attendance_date >= month_start,
            BizEmployeeAttendance.attendance_date <= target_date
        ).count() or 0

        alerts, _marquee_scope = get_marquee_alerts_for_cockpit(db, role='PLANT_DIRECTOR')

        from app.services.attendance_report_service import compute_attendance_and_focus_metrics
        prod_active_emps = (
            db.query(BaseEmployee)
            .filter(
                BaseEmployee.status == '在职',
                BaseEmployee.workshop_code.isnot(None),
                BaseEmployee.workshop_code != '',
            )
            .order_by(BaseEmployee.employee_id.asc())
            .all()
        )
        plant_att_metrics = compute_attendance_and_focus_metrics(db, prod_active_emps, target_date)

        return jsonify({
            "date": target_date.strftime('%Y-%m-%d'),
            "month": target_date.strftime('%Y-%m'),
            "pedestals": {
                "attended_count": plant_att_metrics["attended_count"],
                "attendance_rate": plant_att_metrics["attendance_rate"],
                "leave_count": plant_att_metrics["leave_count"],
                "focus_count": plant_att_metrics["focus_count"],
                "total_headcount": plant_att_metrics["total_headcount"],
                "has_attendance_data": plant_att_metrics["has_attendance_data"],
                "total_employees": total_emp,
                "workshop_count": len(real_workshops),
                "team_count": active_mgr_ws
            },
            "pedestal_details": plant_att_metrics,
            "rings": {
                "plant_achievement_rate": prod_stats['achievement_rate'],
                "plant_fpy": prod_stats['fpy'],
                "otd_rate": None,
                "overtime_compliance_rate": overtime_compliance_rate
            },
            "alerts": alerts,
            "workshops": workshop_cards,
            "hr_compliance": {
                "grade_dist": {"S": s_cnt, "A": a_cnt, "B": b_cnt, "C": c_cnt},
                "overtime_dist": {"safe": safe_ot, "warn": warn_ot, "critical": crit_ot},
                "health_cert_rate": round(valid_health / max(1, total_emp) * 100, 1) if total_emp else 0.0,
                "work_cert_rate": round(valid_work / max(1, total_emp) * 100, 1) if total_emp else 0.0
            },
            "integrations": [
                {"name": "APHR 人事主数据系统", "status": "ONLINE", "desc": f"已同步在职员工 {total_emp} 人 | 覆盖 {len(real_workshops)} 个车间，健康证有效 {valid_health} 人、上岗证有效 {valid_work} 人"},
                {"name": "SAP ERP 主数据与工单", "status": "ONLINE" if sap_ods_ops > 0 else "PENDING", "desc": f"SAP ODS 工序明细 {sap_ods_ops:,} 条 | 当月业务排产订单 {prod_stats['order_count']} 单"},
                {"name": "盖雅考勤排班同步", "status": "ONLINE" if month_att_cnt > 0 else "PENDING", "desc": f"当月考勤记录 {month_att_cnt} 条{'（当月尚未同步考勤数据）' if month_att_cnt == 0 else ''}"},
                {"name": "钉钉 8D 异常与设备台账", "status": "ONLINE", "desc": f"已同步钉钉生产异常 {anomaly_total} 条 | 真实车间设备建档 {len(real_ws_eqs)} 台"}
            ],
            "ai_guides": {
                "org": f"全厂在职员工 {total_emp} 人，分布于 {len(real_workshops)} 个车间（{active_mgr_ws} 位一线直属主管）；健康证有效率 {round(valid_health / max(1, total_emp) * 100, 1)}%，上岗证有效率 {round(valid_work / max(1, total_emp) * 100, 1)}%。",
                "quality": f"当月直通良率 FPY：{(str(prod_stats['fpy']) + '%') if prod_stats['fpy'] is not None else '暂无当月报工数据（待接入报工或业务录入）'}；钉钉生产异常累计 {anomaly_total} 条。",
                "equipment": f"当前真实车间已建档设备 {len(real_ws_eqs)} 台{'（尚未录入真实车间设备台账，请各车间通过人工数据维护建档）' if len(real_ws_eqs) == 0 else f'，今日点检 {eq_inspected}/{len(real_ws_eqs)} 台，待保养 {eq_maint_due} 台'}。",
                "delivery": f"当月排产订单 {prod_stats['order_count']} 单，报工良品 {prod_stats['total_yield']} 件{'（暂无当月业务排产/报工数据）' if prod_stats['order_count'] == 0 else ''}。",
                "advice": f"1. 点击左侧任意真实车间可下钻查看车间经理与班组长视图；2. 当前缺失当月排产订单、报工、考勤及各车间设备/工位台账，请业务按需同步或录入。"
            }
        })
    finally:
        db.close()


# ================= 非完全IoT 人工维护接口 =================

ALLOWED_MEDIA_HOSTS = {
    "static.dingtalk.com",
    "static-legacy.dingtalk.com",
    "gw.alicdn.com",
}
MEDIA_CACHE_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "cache", "dingtalk_media")
)


@cockpit_bp.route("/anomalies/media-proxy", methods=["GET"])
def proxy_dingtalk_anomaly_media():
    """代理并本地缓存钉钉生产异常现场图片，解决内网/跨域/Referer 导致无法直接打开的问题"""
    raw_url = (request.args.get("url") or "").strip()
    as_download = request.args.get("download") in ("1", "true", "yes")
    if not raw_url:
        return jsonify({"error": "缺少图片 URL 参数"}), 400

    parsed = urllib.parse.urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in ALLOWED_MEDIA_HOSTS:
        return jsonify({"error": "不允许代理非钉钉官方媒体域名"}), 403

    os.makedirs(MEDIA_CACHE_DIR, exist_ok=True)
    url_hash = hashlib.sha256(raw_url.encode("utf-8")).hexdigest()[:32]
    path_name = os.path.basename(parsed.path) or f"{url_hash}.jpg"
    ext = os.path.splitext(path_name)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"):
        ext = ".jpg"

    cache_path = os.path.join(MEDIA_CACHE_DIR, f"{url_hash}{ext}")
    if not os.path.exists(cache_path) or os.path.getsize(cache_path) == 0:
        try:
            req = urllib.request.Request(
                raw_url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Human-Agent/1.0"},
            )
            with urllib.request.urlopen(req, timeout=20) as upstream:
                content = upstream.read()
                if not content:
                    return jsonify({"error": "远端图片内容为空"}), 502
                tmp_path = cache_path + ".tmp"
                with open(tmp_path, "wb") as f:
                    f.write(content)
                os.replace(tmp_path, cache_path)
        except Exception as ex:
            return jsonify({"error": f"拉取钉钉现场图片失败: {ex}"}), 502

    mime_type = mimetypes.guess_type(cache_path)[0] or "image/jpeg"
    resp = send_file(
        cache_path,
        mimetype=mime_type,
        as_attachment=as_download,
        download_name=path_name,
    )
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


ATTACHMENT_CACHE_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "cache", "dingtalk_attachments")
)


@cockpit_bp.route("/anomalies/<instance_id>/attachments/<file_id>/download", methods=["GET"])
def download_dingtalk_anomaly_attachment(instance_id, file_id):
    """代理下载/预览钉钉云盘附件（支持 inline=1 内嵌预览图片/PDF，并自动本地缓存加速）"""
    inline = request.args.get("inline") in ("1", "true", "yes")
    db = SessionLocal()
    try:
        detail = get_anomaly_detail_dict(db, instance_id)
        if not detail:
            return jsonify({"error": "未找到对应的生产异常流程记录"}), 404

        target_att = None
        for att in (detail.get("attachments") or []):
            if isinstance(att, dict) and str(att.get("fileId") or "") == str(file_id):
                target_att = att
                break
        if not target_att:
            return jsonify({"error": "未找到对应的附件元数据"}), 404

        fname = target_att.get("fileName") or target_att.get("name") or f"attachment_{file_id}"
        direct_url = target_att.get("downloadUrl") or target_att.get("download_url") or target_att.get("url")
        space_id = target_att.get("spaceId") or ""
        real_instance_id = detail.get("instance_id") or instance_id

        os.makedirs(ATTACHMENT_CACHE_DIR, exist_ok=True)
        cache_key = hashlib.sha256(f"{real_instance_id}:{file_id}".encode("utf-8")).hexdigest()[:24]
        ext = os.path.splitext(fname)[1].lower()
        if not ext and target_att.get("fileType"):
            ext = "." + str(target_att.get("fileType")).lower().lstrip(".")
        if len(ext) > 10 or "/" in ext or "\\" in ext:
            ext = ".bin"
        cache_path = os.path.join(ATTACHMENT_CACHE_DIR, f"{cache_key}{ext}")
        ct_path = cache_path + ".ct"

        body = None
        ctype = None
        if os.path.exists(cache_path) and os.path.getsize(cache_path) > 0:
            with open(cache_path, "rb") as f:
                body = f.read()
            if os.path.exists(ct_path):
                with open(ct_path, "r", encoding="utf-8") as f:
                    ctype = f.read().strip() or None

        last_err = None
        if body is None:
            candidate_urls = []
            if direct_url and str(direct_url).startswith(("http://", "https://")):
                candidate_urls.append(str(direct_url))

            mp_base = (os.getenv("DINGTALK_SERVICE_URL") or "http://10.11.100.154:8089").rstrip("/")
            qs = urllib.parse.urlencode({"spaceId": space_id})
            candidate_urls.append(
                f"{mp_base}/api/workflow/instances/{urllib.parse.quote(str(real_instance_id))}/attachments/{urllib.parse.quote(str(file_id))}/download?{qs}"
            )

            for url in candidate_urls:
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "Human-Agent/1.0"})
                    with urllib.request.urlopen(req, timeout=30) as upstream:
                        up_ctype = upstream.headers.get("Content-Type", "application/octet-stream")
                        if "text/html" in up_ctype.lower():
                            last_err = "中台返回了 HTML 页面而非文件流"
                            continue
                        data = upstream.read()
                        if not data:
                            last_err = "远端返回空文件内容"
                            continue
                        body = data
                        ctype = up_ctype
                        tmp_path = cache_path + ".tmp"
                        with open(tmp_path, "wb") as f:
                            f.write(body)
                        os.replace(tmp_path, cache_path)
                        with open(ct_path, "w", encoding="utf-8") as f:
                            f.write(ctype)
                        break
                except Exception as ex:
                    last_err = str(ex)
                    continue

        if body is None:
            return jsonify({
                "error": f"拉取钉钉云盘附件失败: {last_err or '未知错误'}",
                "file_name": fname,
                "file_id": file_id,
                "space_id": space_id,
                "instance_id": real_instance_id,
            }), 502

        final_ctype = ctype or mimetypes.guess_type(fname)[0] or "application/octet-stream"
        encoded_name = urllib.parse.quote(fname)
        disposition = "inline" if inline else "attachment"
        return Response(
            body,
            mimetype=final_ctype,
            headers={
                "Content-Disposition": f"{disposition}; filename*=UTF-8''{encoded_name}",
                "Cache-Control": "private, max-age=3600",
            },
        )
    finally:
        db.close()


@cockpit_bp.route("/anomalies/<instance_id>", methods=["GET"])
def get_cockpit_anomaly_detail(instance_id):
    """根据钉钉流程实例ID/编号从本地库秒级读取完整 8D 异常详情与审批流"""
    db = SessionLocal()
    try:
        detail = get_anomaly_detail_dict(db, instance_id)
        if not detail:
            return jsonify({"error": "未找到对应的生产异常流程记录"}), 404
        return jsonify(detail)
    finally:
        db.close()

@cockpit_bp.route("/equipment", methods=["GET"])
def list_equipment():
    ensure_cockpit_tables()
    db = SessionLocal()
    try:
        workshop_code = (request.args.get('workshop_code') or '').strip()
        team_code = (request.args.get('team_code') or '').strip()
        q = db.query(BizEquipment)
        if workshop_code and workshop_code != '全厂事业部':
            q = q.filter(BizEquipment.workshop_code == workshop_code)
        if team_code and not team_code.startswith('MGR:'):
            q = q.filter(BizEquipment.team_code == team_code)
        rows = q.order_by(BizEquipment.equipment_code).all()
        today = date.today()
        return jsonify([{
            "equipment_code": r.equipment_code,
            "equipment_name": r.equipment_name,
            "category": r.category,
            "workshop_code": r.workshop_code,
            "team_code": r.team_code,
            "station_code": r.station_code,
            "status": r.status,
            "today_inspected": bool(r.today_inspected and r.last_inspect_time and r.last_inspect_time.date() == today),
            "last_inspect_time": r.last_inspect_time.strftime('%Y-%m-%d %H:%M:%S') if r.last_inspect_time else '',
            "inspector_name": r.inspector_name or '',
            "next_maint_date": str(r.next_maint_date) if r.next_maint_date else '',
            "est_repair_hours": float(r.est_repair_hours or 0),
            "repair_count_shift": r.repair_count_shift or 0,
            "remark": r.remark or ''
        } for r in rows])
    finally:
        db.close()


@cockpit_bp.route("/equipment/maintain", methods=["POST"])
def maintain_equipment():
    ensure_cockpit_tables()
    db = SessionLocal()
    try:
        data = request.json or {}
        eq_code = (data.get('equipment_code') or '').strip()
        action = data.get('action', 'inspect')  # inspect, repair, resolve, complete_maint, create
        if not eq_code:
            return jsonify({"error": "请提供设备编号"}), 400

        eq = db.query(BizEquipment).filter_by(equipment_code=eq_code).first()
        if not eq:
            eq = BizEquipment(
                equipment_code=eq_code,
                equipment_name=data.get('equipment_name') or eq_code,
                category=data.get('category') or '生产设备',
                workshop_code=data.get('workshop_code') or '',
                team_code=data.get('team_code') or '',
                station_code=data.get('station_code') or ''
            )
            db.add(eq)

        now_dt = datetime.now()
        inspector = (data.get('inspector_name') or '').strip()
        remark = data.get('remark')

        if action == 'inspect':
            eq.today_inspected = True
            eq.last_inspect_time = now_dt
            eq.inspector_name = inspector
            if data.get('status'):
                eq.status = data['status']
            elif eq.status == 'REPAIRING':
                eq.status = 'RUNNING'
        elif action == 'repair':
            eq.status = 'REPAIRING'
            eq.est_repair_hours = float(data.get('est_repair_hours', 0.5))
            eq.repair_count_shift = (eq.repair_count_shift or 0) + 1
            eq.inspector_name = inspector
            eq.last_inspect_time = now_dt
        elif action == 'resolve':
            eq.status = 'RUNNING'
            eq.est_repair_hours = 0
            eq.today_inspected = True
            eq.inspector_name = inspector
            eq.last_inspect_time = now_dt
        elif action == 'complete_maint':
            eq.status = 'RUNNING'
            eq.today_inspected = True
            eq.inspector_name = inspector
            eq.last_inspect_time = now_dt
            eq.next_maint_date = (now_dt + timedelta(days=30)).date()
        elif action == 'set_maint_due':
            eq.status = 'MAINT_DUE'
            eq.inspector_name = inspector

        if remark is not None:
            eq.remark = remark

        db.commit()
        return jsonify({"message": "设备人工维保台账已更新", "equipment_code": eq.equipment_code, "status": eq.status})
    finally:
        db.close()


@cockpit_bp.route("/defect/reasons", methods=["GET"])
def list_defect_reasons():
    db = SessionLocal()
    try:
        rows = db.query(BaseDefectReason).limit(50).all()
        return jsonify([{"defect_code": r.defect_code, "defect_name": r.defect_name} for r in rows])
    finally:
        db.close()


@cockpit_bp.route("/defect/record", methods=["POST"])
def record_process_defect():
    ensure_cockpit_tables()
    db = SessionLocal()
    try:
        data = request.json or {}
        defect_name = (data.get('defect_name') or '').strip()
        defect_code = data.get('defect_code', 'MANUAL')
        defect_qty = int(data.get('defect_qty', 1))
        if not defect_name:
            return jsonify({"error": "请填写不良项目名称"}), 400

        log = BizProcessDefectLog(
            defect_code=defect_code,
            defect_name=defect_name,
            workshop_code=data.get('workshop_code') or '',
            team_code=data.get('team_code') or '',
            order_code=data.get('order_code') or '',
            defect_qty=defect_qty,
            total_inspected_qty=int(data.get('total_inspected_qty', 0)),
            root_cause=data.get('root_cause') or '',
            action_taken=data.get('action_taken') or '',
            record_date=_parse_date(data.get('record_date', '')),
            recorded_by=data.get('recorded_by') or ''
        )
        db.add(log)
        db.commit()
        return jsonify({"message": "制程不良记录已登记", "id": log.id})
    finally:
        db.close()


@cockpit_bp.route("/station/update", methods=["POST"])
def update_workstation_status():
    ensure_cockpit_tables()
    db = SessionLocal()
    try:
        data = request.json or {}
        station_code = (data.get('station_code') or '').strip()
        if not station_code:
            return jsonify({"error": "缺少工位编码"}), 400

        st = db.query(BizWorkstationStatus).filter_by(station_code=station_code).first()
        if not st:
            st = BizWorkstationStatus(
                station_code=station_code,
                station_name=data.get('station_name') or station_code,
                workshop_code=data.get('workshop_code') or '',
                team_code=data.get('team_code') or '',
                station_tag=data.get('station_tag') or 'NORMAL',
                is_key_station=(data.get('station_tag') == 'KEY'),
                status='ACTIVE',
            )
            db.add(st)

        if 'station_name' in data and data['station_name']:
            st.station_name = data['station_name']
        if 'workshop_code' in data and data['workshop_code']:
            st.workshop_code = data['workshop_code']
        if 'team_code' in data and data['team_code']:
            st.team_code = data['team_code']
        if 'station_tag' in data:
            st.station_tag = data['station_tag']
            st.is_key_station = (data['station_tag'] == 'KEY')
        if 'current_employee_id' in data:
            st.current_employee_id = data['current_employee_id']
        if 'current_employee_name' in data:
            st.current_employee_name = data['current_employee_name']
        if 'remark' in data:
            st.remark = data['remark']

        db.commit()
        return jsonify({"message": "工位状态已保存"})
    finally:
        db.close()


@cockpit_bp.route("/marquee", methods=["POST"])
def add_marquee_alert():
    ensure_cockpit_tables()
    db = SessionLocal()
    try:
        data = request.json or {}
        content = data.get('content', '').strip()
        if not content:
            return jsonify({"error": "预警内容不能为空"}), 400

        alert_type = data.get('alert_type', '班组通知')
        color_map = {'生产': '#38bdf8', '设备': '#4ade80', '品质': '#a78bfa', '考勤': '#fbbf24', '紧急': '#f87171'}
        item = BizAlertMarquee(
            alert_type=alert_type,
            color=data.get('color') or color_map.get(alert_type, '#38bdf8'),
            scope_role=data.get('scope_role', 'ALL'),
            workshop_code=data.get('workshop_code') or '',
            team_code=data.get('team_code') or '',
            content=content,
            detail=data.get('detail') or content,
            is_active=True,
            created_by=data.get('created_by') or '人工发布'
        )
        db.add(item)
        db.commit()
        return jsonify({"message": "走马灯公告已发布", "id": item.id})
    finally:
        db.close()


@cockpit_bp.route("/ai-chat", methods=["POST"])
def ai_copilot_chat():
    """智能助手精准问答接口：聚合实时业务数据 + vLLM / 精准数据兜底"""
    ensure_cockpit_tables()
    db = SessionLocal()
    try:
        data = request.json or {}
        question = (data.get('question') or '').strip()
        workshop_code = (data.get('workshop_code') or '').strip()
        role = data.get('role', 'TEAM_LEADER')
        user_id = (data.get('user_id') or request.headers.get('X-User-Id') or 'ANON').strip()
        user_name = (data.get('user_name') or user_id).strip()
        session_uid = (data.get('session_uid') or '').strip() or None

        if not question:
            return jsonify({"answer": "请输入您想咨询的生产、良率、派工、设备或考勤问题。"})

        target_date = date.today()
        today_str = target_date.strftime('%Y-%m-%d')
        month_start = target_date.replace(day=1)
        prod_stats = _calc_production_stats(db, target_date, month_mode=True)
        eq_all = db.query(BizEquipment).filter_by(workshop_code=workshop_code).all() if workshop_code else []
        eq_inspected = sum(1 for e in eq_all if e.today_inspected and e.last_inspect_time and e.last_inspect_time.date() == target_date)
        eq_maint = [e for e in eq_all if e.status == 'MAINT_DUE']
        eq_repair = [e for e in eq_all if e.status == 'REPAIRING']
        top_defects = (
            db.query(BizProcessDefectLog)
            .filter(BizProcessDefectLog.record_date >= month_start)
            .order_by(BizProcessDefectLog.defect_qty.desc())
            .limit(3)
            .all()
        )

        members = _get_workshop_employees(db, workshop_code) if workshop_code else []
        member_ids = [m.employee_id for m in members]
        ot_map = {}
        if member_ids:
            ot_rows = db.query(
                BizEmployeeAttendance.employee_id,
                func.sum(BizEmployeeAttendance.calculated_overtime).label('ot')
            ).filter(
                BizEmployeeAttendance.employee_id.in_(member_ids),
                BizEmployeeAttendance.attendance_date >= month_start,
                BizEmployeeAttendance.attendance_date <= target_date,
            ).group_by(BizEmployeeAttendance.employee_id).all()
            ot_map = {r[0]: float(r[1] or 0) for r in ot_rows}
        high_ot = [(m.name, round(ot_map.get(m.employee_id, 0), 1)) for m in members if ot_map.get(m.employee_id, 0) >= 24]

        pending_wos = (
            db.query(BizWorkOrder)
            .join(BizProductionOrder, BizWorkOrder.order_code == BizProductionOrder.order_code)
            .filter(
                BizWorkOrder.status.in_(['PENDING', 'UNASSIGNED']),
                BizProductionOrder.plan_start_time >= datetime.combine(month_start, datetime.min.time()),
            )
            .limit(3)
            .all()
        )

        from app.services.knowledge_service import search_shared_knowledge, record_ai_chat_turn
        kb_hits = search_shared_knowledge(db, question, limit=2)
        kb_ctx = ""
        ref_images = []
        if kb_hits:
            kb_ctx = "\n企业知识库参考：\n" + "\n".join(
                f"- [{h['category_label']}] {h['title']}: {h['snippet']}" for h in kb_hits
            )
            for h in kb_hits:
                for img in h.get("images") or []:
                    if len(ref_images) < 4:
                        ref_images.append(img)

        fpy_str = f"{prod_stats['fpy']}%" if prod_stats['fpy'] is not None else "暂无当月报工数据"
        ach_str = f"{prod_stats['achievement_rate']}%" if prod_stats['achievement_rate'] is not None else "暂无当月排产数据"

        context_text = (
            f"当前视角: {role}, 车间: {workshop_code or '全厂'}, 日期: {today_str}。\n"
            f"当月生产与良率: 计划产量 {prod_stats['total_target']}, 报工良品 {prod_stats['total_yield']}, "
            f"报废/不良 {prod_stats['total_scrap']}, 计划达成率 {ach_str}, 实际直通良率 FPY {fpy_str} (目标{prod_stats['target_fpy']}%)。\n"
            f"当月派工状态: 待派工工单 {prod_stats['pending_wo_count']} 单, 已派工 {prod_stats['assigned_wo_count']} 单。\n"
            f"车间设备台账(人工点检): 共 {len(eq_all)} 台, 今日已点检 {eq_inspected} 台, 待保养 {len(eq_maint)} 台, 维修中 {len(eq_repair)} 台。\n"
            f"当月TOP不良: {', '.join(f'{d.defect_name}({d.defect_qty}件)' for d in top_defects) if top_defects else '暂无记录'}。\n"
            f"当月高加班人员(>=24H): {', '.join(f'{n}({h}H)' for n, h in high_ot) if high_ot else '暂无超过24H人员'}。"
            f"{kb_ctx}"
        )

        from app.services.llm_config_service import get_active_llm_config
        from app.services.llm_prompt_service import (
            get_prompt_runtime_config,
            render_prompt_template,
            record_prompt_run,
        )
        import time as _time
        llm_cfg = get_active_llm_config(db)
        vllm_base = llm_cfg["api_base"]
        vllm_model = llm_cfg["model_name"]
        p_cfg = get_prompt_runtime_config("COPILOT_CHAT", db)
        sys_prompt = p_cfg["system_prompt"]
        usr_prompt = render_prompt_template(
            p_cfg["user_prompt_template"],
            {"context_text": context_text, "question": question},
        )
        llm_answer = None
        _t0 = _time.time()
        try:
            with httpx.Client(timeout=float(p_cfg["timeout_sec"]), trust_env=False) as client:
                resp = client.post(
                    f"{vllm_base}/chat/completions",
                    json={
                        "model": vllm_model,
                        "messages": [
                            {"role": "system", "content": sys_prompt},
                            {"role": "user", "content": usr_prompt}
                        ],
                        "temperature": float(p_cfg["temperature"]),
                        "max_tokens": int(p_cfg["max_tokens"])
                    }
                )
                _lat_ms = int((_time.time() - _t0) * 1000)
                if resp.status_code == 200:
                    msg = resp.json()['choices'][0]['message']
                    llm_answer = (msg.get('content') or msg.get('reasoning') or '').strip()
                    record_prompt_run(
                        prompt_code="COPILOT_CHAT",
                        version_no=p_cfg["version_no"],
                        model_name=vllm_model,
                        api_base=vllm_base,
                        status="SUCCESS" if llm_answer else "PARSE_FAIL",
                        latency_ms=_lat_ms,
                        rendered_system_prompt=sys_prompt,
                        rendered_user_prompt=usr_prompt,
                        raw_output=llm_answer or "",
                        parsed_summary=f"问答生成成功 ({len(llm_answer)} 字)" if llm_answer else "模型返回内容为空",
                        biz_ref=f"[{workshop_code or '全厂'}] {question[:80]}",
                        temperature=float(p_cfg["temperature"]),
                        max_tokens=int(p_cfg["max_tokens"]),
                    )
                else:
                    record_prompt_run(
                        prompt_code="COPILOT_CHAT",
                        version_no=p_cfg["version_no"],
                        model_name=vllm_model,
                        api_base=vllm_base,
                        status="ERROR",
                        latency_ms=_lat_ms,
                        rendered_system_prompt=sys_prompt,
                        rendered_user_prompt=usr_prompt,
                        raw_output=resp.text[:500],
                        parsed_summary=f"HTTP {resp.status_code}",
                        biz_ref=f"[{workshop_code or '全厂'}] {question[:80]}",
                        temperature=float(p_cfg["temperature"]),
                        max_tokens=int(p_cfg["max_tokens"]),
                    )
        except Exception as e:
            _lat_ms = int((_time.time() - _t0) * 1000)
            print(f"[AI-CHAT] vLLM call failed ({vllm_base}, {vllm_model}): {e}")
            record_prompt_run(
                prompt_code="COPILOT_CHAT",
                version_no=p_cfg["version_no"],
                model_name=vllm_model,
                api_base=vllm_base,
                status="ERROR",
                latency_ms=_lat_ms,
                rendered_system_prompt=sys_prompt,
                rendered_user_prompt=usr_prompt,
                raw_output="",
                parsed_summary=f"调用异常: {str(e)}",
                biz_ref=f"[{workshop_code or '全厂'}] {question[:80]}",
                temperature=float(p_cfg["temperature"]),
                max_tokens=int(p_cfg["max_tokens"]),
            )
            llm_answer = None

        if llm_answer:
            saved = record_ai_chat_turn(
                db, user_id, user_name, role, workshop_code, session_uid,
                question, llm_answer, f"vLLM ({vllm_model}) + 实时业务库", vllm_model
            )
            return jsonify({
                "answer": llm_answer,
                "source": f"vLLM ({vllm_model}) + 实时业务库",
                "session_uid": saved["session_uid"],
                "doc_uid": saved["doc_uid"],
                "file_path": saved["file_path"],
                "images": ref_images,
            })

        q_lower = question.lower()
        parts = []
        if any(k in q_lower for k in ['良率', 'fpy', '不良', '质量', '达成', '产量', '进度']):
            parts.append(
                f"1.【良率与达成率】{workshop_code or '全厂'}当月计划总产量 {prod_stats['total_target']} 件，已报工良品 {prod_stats['total_yield']} 件，"
                f"计划达成率 **{ach_str}**；实际直通良率 **FPY：{fpy_str}**（目标 {prod_stats['target_fpy']}%）。"
            )
            if top_defects:
                parts.append(
                    f"2.【当月制程不良TOP】{'; '.join(f'{d.defect_name}({d.defect_qty}件，原因：{d.root_cause})' for d in top_defects)}。"
                )
            else:
                parts.append("2.【当月制程不良】暂无录入记录。")
        if any(k in q_lower for k in ['派工', '工单', '推荐', '岗位', '人']):
            wo_desc = ', '.join(w.work_order_code for w in pending_wos) if pending_wos else '暂无当月待派工单'
            parts.append(
                f"3.【智能派工】当月共有 {prod_stats['pending_wo_count']} 笔待派工工单（{wo_desc}），系统将依据APHR有效上岗证技能、健康证及加班负荷推荐人选。"
            )
        if any(k in q_lower for k in ['加班', '考勤', '工时', '36', '疲劳', '考评']):
            ot_desc = ', '.join(f'{n}({h}H)' for n, h in high_ot) if high_ot else '暂无当月超过24H的加班记录'
            parts.append(f"4.【加班合规与考勤】依据36H月度上限规则，重点关注人员：{ot_desc}。")
        if any(k in q_lower for k in ['设备', '点检', '保养', '维修', 'iot']):
            maint_desc = ', '.join(f'{e.equipment_code}({e.equipment_name})' for e in eq_maint) if eq_maint else '无待保养设备'
            parts.append(
                f"5.【设备人工点检】{workshop_code or '当前车间'}已建档 {len(eq_all)} 台设备，今日点检 {eq_inspected}/{len(eq_all)} 台；待保养：{maint_desc}；维修中：{len(eq_repair)} 台。"
            )

        if not parts:
            parts = [
                f"为您汇总 **{workshop_code or '全厂'}** 实时运行态势（{today_str}）：",
                f"• **当月生产与良率**：计划达成率 **{ach_str}**（{prod_stats['total_yield']}/{prod_stats['total_target']}），直通良率 **FPY：{fpy_str}**。",
                f"• **当月派工与人力**：待派工单 **{prod_stats['pending_wo_count']}** 笔；当前车间在职 **{len(members)}** 人。",
                f"• **设备人工台账**：已建档 **{len(eq_all)}** 台，今日点检 **{eq_inspected}** 台，待保养 **{len(eq_maint)}** 台。",
                f"• **当月质量记录**：TOP1不良为「{top_defects[0].defect_name if top_defects else '暂无'}」。"
            ]

        fallback_answer = "\n".join(parts)
        fallback_source = "实时业务聚合引擎 (SAP + APHR + 盖雅 + 人工台账)"
        saved = record_ai_chat_turn(
            db, user_id, user_name, role, workshop_code, session_uid,
            question, fallback_answer, fallback_source, "rule-fallback"
        )
        return jsonify({
            "answer": fallback_answer,
            "source": fallback_source,
            "session_uid": saved["session_uid"],
            "doc_uid": saved["doc_uid"],
            "file_path": saved["file_path"],
            "images": ref_images,
        })
    finally:
        db.close()
