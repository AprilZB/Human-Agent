import json
import time
import logging
import threading
from datetime import datetime, date, timedelta
from decimal import Decimal
from collections import defaultdict

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import func, desc

from app.core.database import SessionLocal, engine
from app.models.alert_engine import SysAlertRule, BizAlertEvent
from app.models.master_data import BaseEmployee, BaseEmployeeSkill
from app.models.system import SysUser, SysConfig
from app.models.production import (
    BizEmployeeAttendance,
    BizWorkstationStatus,
    BizWorkOrder,
    BaseProcess,
    BizEquipment,
    BizProductionConfirmation,
    BizProcessDefectLog,
)
from app.services.dingtalk_service import batch_send_by_employee_ids

logger = logging.getLogger(__name__)

alert_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
_scan_lock = threading.Lock()
_alert_tables_ready = False

BUILTIN_ALERT_RULES = [
    {
        "rule_code": "CERT_MISSING_OR_EXPIRED",
        "rule_name": "生产人员无证或证件已过期",
        "category": "人员资质",
        "description": "校验在职生产部门及车间持证员工是否缺少健康证/上岗证或证件已过期（排除行政/研发等非生产部门防误报）",
        "is_enabled": True,
        "default_severity": "CRITICAL",
        "threshold_warn": 0,
        "threshold_critical": 0,
        "threshold_unit": "天",
        "scope_role": "ALL",
        "show_in_marquee": True,
        "notify_dingtalk": False,
        "cooldown_minutes": 720,
        "sort_order": 1,
    },
    {
        "rule_code": "CERT_EXPIRING_SOON",
        "rule_name": "健康证/上岗证即将过期预警",
        "category": "人员资质",
        "description": "提前预警生产员工健康证或有效上岗证临近有效期，默认提前 30 天橙灯预警、7 天内红灯告警",
        "is_enabled": True,
        "default_severity": "WARNING",
        "threshold_warn": 30,
        "threshold_critical": 7,
        "threshold_unit": "天",
        "scope_role": "ALL",
        "show_in_marquee": True,
        "notify_dingtalk": False,
        "cooldown_minutes": 1440,
        "sort_order": 2,
    },
    {
        "rule_code": "OVERTIME_THRESHOLD",
        "rule_name": "员工月度加班超临界值",
        "category": "考勤合规",
        "description": "监控员工当月累计加班工时，达到预警线（默认30H）橙灯提示防疲劳，达到/超过合规上限（默认36H）红灯告警",
        "is_enabled": True,
        "default_severity": "WARNING",
        "threshold_warn": 30,
        "threshold_critical": 36,
        "threshold_unit": "小时",
        "scope_role": "ALL",
        "show_in_marquee": True,
        "notify_dingtalk": False,
        "cooldown_minutes": 720,
        "sort_order": 3,
    },
    {
        "rule_code": "CONSECUTIVE_WORK_DAYS",
        "rule_name": "员工连续上班天数超限",
        "category": "考勤合规",
        "description": "监控员工连续出勤未休假天数，超过阈值（默认6天）触发防疲劳合规预警",
        "is_enabled": True,
        "default_severity": "WARNING",
        "threshold_warn": 6,
        "threshold_critical": 8,
        "threshold_unit": "天",
        "scope_role": "ALL",
        "show_in_marquee": True,
        "notify_dingtalk": False,
        "cooldown_minutes": 720,
        "sort_order": 4,
    },
    {
        "rule_code": "KEY_STATION_LEAVE_OR_GAP",
        "rule_name": "关键岗位请假/缺员或人手不足",
        "category": "关键岗位",
        "description": "监控关键工位人员请假/缺勤/空缺，以及待派工工单匹配到的有效持证在岗人手不足所需人数",
        "is_enabled": True,
        "default_severity": "CRITICAL",
        "threshold_warn": 1,
        "threshold_critical": 1,
        "threshold_unit": "人",
        "scope_role": "ALL",
        "show_in_marquee": True,
        "notify_dingtalk": False,
        "cooldown_minutes": 180,
        "sort_order": 5,
    },
    {
        "rule_code": "EQUIPMENT_FAULT_CAPACITY",
        "rule_name": "设备故障停机或漏点检影响产能",
        "category": "设备运行",
        "description": "监控设备台账中处于维修停机（REPAIRING）或当日漏做早班点检的设备，及时提示产能影响",
        "is_enabled": True,
        "default_severity": "CRITICAL",
        "threshold_warn": 1,
        "threshold_critical": 1,
        "threshold_unit": "台",
        "scope_role": "ALL",
        "show_in_marquee": True,
        "notify_dingtalk": False,
        "cooldown_minutes": 180,
        "sort_order": 6,
    },
    {
        "rule_code": "EQUIPMENT_REPAIR_OVERTIME",
        "rule_name": "设备维修时间过长预警",
        "category": "设备运行",
        "description": "监控维修中设备的预计或实际持续停机时长，超 2 小时橙灯预警、超 4 小时红灯升级",
        "is_enabled": True,
        "default_severity": "WARNING",
        "threshold_warn": 2,
        "threshold_critical": 4,
        "threshold_unit": "小时",
        "scope_role": "ALL",
        "show_in_marquee": True,
        "notify_dingtalk": False,
        "cooldown_minutes": 120,
        "sort_order": 7,
    },
    {
        "rule_code": "EQUIPMENT_MAINT_OVERDUE",
        "rule_name": "设备保养到期/超期未确认",
        "category": "设备运行",
        "description": "监控状态为待保养（MAINT_DUE）或下次保养日期已到期的非IoT设备，防止带病运行",
        "is_enabled": True,
        "default_severity": "WARNING",
        "threshold_warn": 0,
        "threshold_critical": 3,
        "threshold_unit": "天",
        "scope_role": "ALL",
        "show_in_marquee": True,
        "notify_dingtalk": False,
        "cooldown_minutes": 720,
        "sort_order": 8,
    },
    {
        "rule_code": "QUALITY_FPY_LOW",
        "rule_name": "直通良率(FPY)低于目标线",
        "category": "品质良率",
        "description": "监控报工良品率与制程不良汇总，综合直通良率低于目标线（默认98.5%橙灯/97.0%红灯）触发品质预警",
        "is_enabled": True,
        "default_severity": "WARNING",
        "threshold_warn": 98.5,
        "threshold_critical": 97.0,
        "threshold_unit": "%",
        "scope_role": "ALL",
        "show_in_marquee": True,
        "notify_dingtalk": False,
        "cooldown_minutes": 360,
        "sort_order": 9,
    },
]

SEVERITY_COLORS = {
    "CRITICAL": "#ef4444",
    "WARNING": "#f59e0b",
    "INFO": "#38bdf8",
}

SEVERITY_LABELS = {
    "CRITICAL": "严重",
    "WARNING": "警告",
    "INFO": "提示",
}


def ensure_alert_tables_and_rules():
    """幂等建表并初始化内置 9 条可扩展预警规则"""
    global _alert_tables_ready
    if not _alert_tables_ready:
        SysAlertRule.__table__.create(bind=engine, checkfirst=True)
        BizAlertEvent.__table__.create(bind=engine, checkfirst=True)
        _alert_tables_ready = True

    db = SessionLocal()
    try:
        for rdef in BUILTIN_ALERT_RULES:
            exists = db.query(SysAlertRule).filter(SysAlertRule.rule_code == rdef["rule_code"]).first()
            if not exists:
                db.add(SysAlertRule(**rdef))
        db.commit()
    finally:
        db.close()


# ==============================================================================
# 可插拔规则评估器注册表（未来新增任意新规则只需加一个评估函数即可自动接入）
# ==============================================================================

_EVALUATORS = {}


def register_evaluator(rule_code: str):
    def decorator(fn):
        _EVALUATORS[rule_code] = fn
        return fn
    return decorator


def _get_production_employees(db):
    """获取在职生产部门员工或已持证/已分车间的一线员工（过滤行政/财务/研发等非生产人员防误报）"""
    prod_user_eids = {
        r[0]
        for r in db.query(SysUser.employee_id)
        .filter(SysUser.is_production_dept == True, SysUser.employee_id.isnot(None))
        .all()
    }
    certified_eids = {
        r[0] for r in db.query(BaseEmployeeSkill.employee_id).distinct().all()
    }
    target_eids = prod_user_eids | certified_eids
    if not target_eids:
        return db.query(BaseEmployee).filter(BaseEmployee.status != "离职").all()
    return (
        db.query(BaseEmployee)
        .filter(BaseEmployee.employee_id.in_(list(target_eids)))
        .filter(BaseEmployee.status != "离职")
        .all()
    )


@register_evaluator("CERT_MISSING_OR_EXPIRED")
def _eval_cert_missing_or_expired(db, rule: SysAlertRule):
    """规则1：生产人员无健康证/上岗证，或证件已过期"""
    today = date.today()
    emps = _get_production_employees(db)
    findings = []
    for e in emps:
        issues = []
        hc = (e.health_cert_status or "").strip()
        wc = (e.work_cert_status or "").strip()
        if hc != "有效":
            issues.append(f"健康证:{hc or '无健康证'}")
        elif e.health_cert_expiry and e.health_cert_expiry < today:
            issues.append(f"健康证已过期({e.health_cert_expiry})")
        if wc != "有效":
            issues.append(f"上岗证:{wc or '无上岗证'}")

        if not issues:
            continue
        ws = (e.workshop_code or e.department_name or "生产部门").split(",")[0].strip()
        issue_text = "、".join(issues)
        findings.append({
            "dedup_key": f"CERT_MISSING:{e.employee_id}",
            "severity": "CRITICAL" if ("过期" in issue_text or len(issues) >= 2) else "WARNING",
            "workshop_code": ws[:100],
            "target_type": "EMPLOYEE",
            "target_id": e.employee_id,
            "target_name": e.name,
            "metric_value": issue_text[:100],
            "threshold_value": "双证有效",
            "title": f"{e.name}({e.employee_id}) 资质异常：{issue_text}",
            "detail": (
                f"员工 {e.name}（工号 {e.employee_id}，部门：{e.department_name or '-'}，车间：{e.workshop_code or '未分配'}）"
                f"当前存在资质缺陷：{issue_text}。请督促尽快补办或在 APHR 上岗证/健康证台账完成复审登记。"
            ),
            "extra_data": {
                "department": e.department_name,
                "position": e.position,
                "health_cert_status": hc,
                "health_cert_expiry": str(e.health_cert_expiry) if e.health_cert_expiry else None,
                "work_cert_status": wc,
            },
        })
    return findings


@register_evaluator("CERT_EXPIRING_SOON")
def _eval_cert_expiring_soon(db, rule: SysAlertRule):
    """规则2：健康证或有效上岗证即将过期（默认 <= 30天）"""
    today = date.today()
    warn_days = int(float(rule.threshold_warn or 30))
    crit_days = int(float(rule.threshold_critical or 7))

    emps = _get_production_employees(db)
    emp_map = {e.employee_id: e for e in emps}
    findings = []

    # 2a. 健康证即将过期
    for e in emps:
        if e.health_cert_status == "有效" and e.health_cert_expiry:
            days_left = (e.health_cert_expiry - today).days
            if 0 <= days_left <= warn_days:
                ws = (e.workshop_code or e.department_name or "生产部门").split(",")[0].strip()
                sev = "CRITICAL" if days_left <= crit_days else "WARNING"
                findings.append({
                    "dedup_key": f"CERT_EXP_HC:{e.employee_id}:{e.health_cert_expiry}",
                    "severity": sev,
                    "workshop_code": ws[:100],
                    "target_type": "EMPLOYEE",
                    "target_id": e.employee_id,
                    "target_name": e.name,
                    "metric_value": f"健康证剩{days_left}天",
                    "threshold_value": f"≤{warn_days}天",
                    "title": f"{e.name}({e.employee_id}) 健康证将于 {e.health_cert_expiry} 到期（剩{days_left}天）",
                    "detail": f"员工 {e.name}（{e.employee_id}，{ws}）健康证有效期至 {e.health_cert_expiry}，仅剩 {days_left} 天，请及时安排体检续证。",
                    "extra_data": {"cert_type": "健康证", "end_date": str(e.health_cert_expiry), "days_left": days_left},
                })

    # 2b. 上岗证技能即将过期（按员工聚合近到期技能）
    expiring_skills = (
        db.query(BaseEmployeeSkill)
        .filter(
            BaseEmployeeSkill.status == "有效",
            BaseEmployeeSkill.end_date.isnot(None),
            BaseEmployeeSkill.end_date >= today,
            BaseEmployeeSkill.end_date <= today + timedelta(days=warn_days),
        )
        .all()
    )
    by_emp = defaultdict(list)
    for sk in expiring_skills:
        by_emp[sk.employee_id].append(sk)

    for eid, sks in by_emp.items():
        emp = emp_map.get(eid) or db.query(BaseEmployee).filter(BaseEmployee.employee_id == eid).first()
        if not emp or emp.status == "离职":
            continue
        min_end = min(s.end_date for s in sks)
        days_left = (min_end - today).days
        sev = "CRITICAL" if days_left <= crit_days else "WARNING"
        ws = sks[0].workshop_name or (emp.workshop_code or "生产部门").split(",")[0].strip()
        skill_desc = "、".join(f"{s.position_name}({s.end_date})" for s in sks[:5])
        if len(sks) > 5:
            skill_desc += f" 等{len(sks)}项"
        findings.append({
            "dedup_key": f"CERT_EXP_WP:{eid}:{min_end}",
            "severity": sev,
            "workshop_code": ws[:100],
            "target_type": "EMPLOYEE",
            "target_id": eid,
            "target_name": emp.name,
            "metric_value": f"上岗证剩{days_left}天({len(sks)}项)",
            "threshold_value": f"≤{warn_days}天",
            "title": f"{emp.name}({eid}) 有 {len(sks)} 项上岗证即将到期（最早 {min_end}，剩{days_left}天）",
            "detail": f"员工 {emp.name}（{eid}，车间：{ws}）以下有效上岗证临近过期：{skill_desc}。请提前在 APHR 安排复审考核。",
            "extra_data": {
                "cert_type": "上岗证",
                "days_left": days_left,
                "skills": [{"workshop": s.workshop_name, "position": s.position_name, "nature": s.position_nature, "end_date": str(s.end_date)} for s in sks],
            },
        })
    return findings


@register_evaluator("OVERTIME_THRESHOLD")
def _eval_overtime_threshold(db, rule: SysAlertRule):
    """规则3：员工月度累计加班时长超过临界值"""
    warn_h = float(rule.threshold_warn or 30.0)
    crit_h = float(rule.threshold_critical or 36.0)

    # 检测当前月份；若当前月份尚未导入盖雅考勤，则自动检查最近有数据的月份
    latest_date = db.query(func.max(BizEmployeeAttendance.attendance_date)).scalar()
    if not latest_date:
        return []
    month_prefix = latest_date.strftime("%Y-%m")
    month_start = latest_date.replace(day=1)

    rows = (
        db.query(
            BizEmployeeAttendance.employee_id,
            func.sum(BizEmployeeAttendance.calculated_overtime).label("total_ot"),
        )
        .filter(
            BizEmployeeAttendance.attendance_date >= month_start,
            BizEmployeeAttendance.attendance_date <= latest_date,
        )
        .group_by(BizEmployeeAttendance.employee_id)
        .having(func.sum(BizEmployeeAttendance.calculated_overtime) >= warn_h)
        .all()
    )
    if not rows:
        return []

    eids = [r[0] for r in rows]
    emp_map = {e.employee_id: e for e in db.query(BaseEmployee).filter(BaseEmployee.employee_id.in_(eids)).all()}
    findings = []
    for eid, total_ot in rows:
        ot_val = round(float(total_ot or 0), 1)
        emp = emp_map.get(eid)
        ename = emp.name if emp else eid
        ws = (emp.workshop_code or emp.department_name or "生产车间").split(",")[0].strip() if emp else "生产车间"
        is_crit = ot_val >= crit_h
        findings.append({
            "dedup_key": f"OVERTIME:{eid}:{month_prefix}",
            "severity": "CRITICAL" if is_crit else "WARNING",
            "workshop_code": ws[:100],
            "target_type": "EMPLOYEE",
            "target_id": eid,
            "target_name": ename,
            "metric_value": f"{ot_val}H",
            "threshold_value": f"≥{crit_h}H红灯 / ≥{warn_h}H预警",
            "title": f"{ename}({eid}) {month_prefix} 累计加班 {ot_val}H（{'已超法定红线' if is_crit else '逼近加班临界值'}）",
            "detail": (
                f"员工 {ename}（工号 {eid}，车间：{ws}）在 {month_prefix} 累计核算加班已达 {ot_val} 小时"
                f"（预警线 {warn_h}H，红线 {crit_h}H）。建议智能派工暂停为其安排加班，优先安排轮休防疲劳。"
            ),
            "extra_data": {"month": month_prefix, "overtime_hours": ot_val, "warn_h": warn_h, "crit_h": crit_h},
        })
    return findings


@register_evaluator("CONSECUTIVE_WORK_DAYS")
def _eval_consecutive_work_days(db, rule: SysAlertRule):
    """规则4：员工连续上班天数超过阈值"""
    warn_days = int(float(rule.threshold_warn or 6))
    crit_days = int(float(rule.threshold_critical or 8))
    latest_date = db.query(func.max(BizEmployeeAttendance.attendance_date)).scalar()
    if not latest_date:
        return []

    start_win = latest_date - timedelta(days=20)
    atts = (
        db.query(BizEmployeeAttendance.employee_id, BizEmployeeAttendance.attendance_date, BizEmployeeAttendance.attendance_status)
        .filter(
            BizEmployeeAttendance.attendance_date >= start_win,
            BizEmployeeAttendance.attendance_date <= latest_date,
        )
        .order_by(BizEmployeeAttendance.employee_id, BizEmployeeAttendance.attendance_date.desc())
        .all()
    )
    dates_by_emp = defaultdict(set)
    for eid, adate, astatus in atts:
        if (astatus or "正常") not in ("请假", "旷工", "缺勤", "休息"):
            dates_by_emp[eid].add(adate)

    breaches = []
    for eid, dset in dates_by_emp.items():
        streak = 0
        cur_d = latest_date
        while cur_d in dset:
            streak += 1
            cur_d -= timedelta(days=1)
        if streak > warn_days:
            breaches.append((eid, streak))

    if not breaches:
        return []
    emp_map = {e.employee_id: e for e in db.query(BaseEmployee).filter(BaseEmployee.employee_id.in_([b[0] for b in breaches])).all()}
    findings = []
    for eid, streak in breaches:
        emp = emp_map.get(eid)
        ename = emp.name if emp else eid
        ws = (emp.workshop_code or emp.department_name or "生产车间").split(",")[0].strip() if emp else "生产车间"
        findings.append({
            "dedup_key": f"CONSEC_DAYS:{eid}:{latest_date}",
            "severity": "CRITICAL" if streak >= crit_days else "WARNING",
            "workshop_code": ws[:100],
            "target_type": "EMPLOYEE",
            "target_id": eid,
            "target_name": ename,
            "metric_value": f"连班{streak}天",
            "threshold_value": f">{warn_days}天",
            "title": f"{ename}({eid}) 截至 {latest_date} 已连续上班 {streak} 天（超 {warn_days} 天红线）",
            "detail": f"员工 {ename}（工号 {eid}，车间：{ws}）连续出勤已达 {streak} 天，超过最大连续上班天数（{warn_days}天），请及时安排调休。",
            "extra_data": {"streak_days": streak, "as_of_date": str(latest_date)},
        })
    return findings


@register_evaluator("KEY_STATION_LEAVE_OR_GAP")
def _eval_key_station_leave_or_gap(db, rule: SysAlertRule):
    """规则5：关键岗位请假/缺员，或待派工工单可匹配持证人手不足"""
    findings = []
    latest_att_date = db.query(func.max(BizEmployeeAttendance.attendance_date)).scalar()

    # 5a. 关键工位人员请假 / 缺岗
    key_stations = (
        db.query(BizWorkstationStatus)
        .filter((BizWorkstationStatus.is_key_station == True) | (BizWorkstationStatus.station_tag == "GAP"))
        .all()
    )
    leave_map = {}
    if latest_att_date:
        leave_rows = (
            db.query(BizEmployeeAttendance)
            .filter(
                BizEmployeeAttendance.attendance_date == latest_att_date,
                BizEmployeeAttendance.attendance_status.in_(["请假", "旷工", "缺勤", "休息"]),
            )
            .all()
        )
        leave_map = {r.employee_id: r.attendance_status for r in leave_rows}

    for st in key_stations:
        eid = (st.current_employee_id or "").strip()
        if st.station_tag == "GAP" or not eid:
            findings.append({
                "dedup_key": f"KEY_STATION_GAP:{st.station_code}",
                "severity": "CRITICAL",
                "workshop_code": st.workshop_code or "中包车间",
                "team_code": st.team_code,
                "target_type": "WORKSTATION",
                "target_id": st.station_code,
                "target_name": st.station_name,
                "metric_value": "工位空缺",
                "threshold_value": "关键岗满编",
                "title": f"关键工位【{st.station_code} {st.station_name}】当前缺员无人顶岗",
                "detail": f"车间 {st.workshop_code or '-'} / 班组 {st.team_code or '-'} 的关键工位 {st.station_code}（{st.station_name}）当前处于缺岗状态，请立即从多能工池调度替补人员。",
                "extra_data": {"station_code": st.station_code, "team_code": st.team_code},
            })
        elif eid in leave_map:
            l_status = leave_map[eid]
            findings.append({
                "dedup_key": f"KEY_STATION_LEAVE:{st.station_code}:{latest_att_date}",
                "severity": "CRITICAL",
                "workshop_code": st.workshop_code or "中包车间",
                "team_code": st.team_code,
                "target_type": "WORKSTATION",
                "target_id": st.station_code,
                "target_name": f"{st.station_name}({st.current_employee_name or eid})",
                "metric_value": f"关键岗{l_status}",
                "threshold_value": "关键岗在岗",
                "title": f"关键工位【{st.station_code} {st.station_name}】主岗 {st.current_employee_name or eid} {l_status}（{latest_att_date}）",
                "detail": f"关键工位 {st.station_code}（{st.station_name}）主岗人员 {st.current_employee_name or eid} 于 {latest_att_date} 状态为【{l_status}】，请立即安排持有效上岗证的替补骨干顶岗。",
                "extra_data": {"employee_id": eid, "leave_status": l_status, "date": str(latest_att_date)},
            })

    # 5b. 待派工工单人手缺口评估（按工序统计持有效上岗证且未请假员工数）
    pending_wos = (
        db.query(BizWorkOrder)
        .filter(BizWorkOrder.status.in_(["PENDING", "UNASSIGNED"]))
        .limit(50)
        .all()
    )
    if pending_wos:
        proc_codes = list({w.process_code for w in pending_wos if w.process_code})
        proc_map = {p.process_code: p for p in db.query(BaseProcess).filter(BaseProcess.process_code.in_(proc_codes)).all()}
        valid_skills = db.query(BaseEmployeeSkill).filter(BaseEmployeeSkill.status == "有效").all()

        # 按工序汇总待派工总需求人数 vs 可用持证人数
        need_by_proc = defaultdict(int)
        wos_by_proc = defaultdict(list)
        for w in pending_wos:
            need_by_proc[w.process_code] += int(w.required_count or 1)
            wos_by_proc[w.process_code].append(w.work_order_code)

        for pcode, total_need in need_by_proc.items():
            proc = proc_map.get(pcode)
            if not proc:
                continue
            reqs = proc.required_skills if isinstance(proc.required_skills, list) else ([str(proc.required_skills)] if proc.required_skills else [])
            reqs_clean = [str(r).strip().lower() for r in reqs if str(r).strip()]
            if not reqs_clean:
                continue
            matched_eids = set()
            for sk in valid_skills:
                pos = (sk.position_name or "").strip().lower()
                if any(r in pos or pos in r for r in reqs_clean):
                    if sk.employee_id not in leave_map:
                        matched_eids.add(sk.employee_id)
            avail = len(matched_eids)
            if avail < total_need:
                gap = total_need - avail
                findings.append({
                    "dedup_key": f"WO_STAFF_GAP:{pcode}",
                    "severity": "CRITICAL" if avail == 0 else "WARNING",
                    "workshop_code": proc.work_center_name or "生产车间",
                    "target_type": "WORK_ORDER",
                    "target_id": pcode,
                    "target_name": proc.process_name,
                    "metric_value": f"可用{avail}人/需{total_need}人",
                    "threshold_value": f"缺口{gap}人",
                    "title": f"工序【{proc.process_name}】待派工 {len(wos_by_proc[pcode])} 单需 {total_need} 人，持证可用仅 {avail} 人（缺口{gap}人）",
                    "detail": (
                        f"工序 {proc.process_name}（编码 {pcode}，技能要求：{', '.join(reqs)}）当前共有 {len(wos_by_proc[pcode])} 张待派工工单，"
                        f"总需 {total_need} 人，但 APHR 有效上岗证在岗可用人手仅 {avail} 人（缺口 {gap} 人）。建议启用跨车间多能工支援或调整排产顺序。"
                    ),
                    "extra_data": {"process_code": pcode, "work_orders": wos_by_proc[pcode][:10], "required": total_need, "available": avail},
                })

    return findings


@register_evaluator("EQUIPMENT_FAULT_CAPACITY")
def _eval_equipment_fault_capacity(db, rule: SysAlertRule):
    """规则6：设备故障停机（REPAIRING）或漏做早班人工点检影响产能"""
    eqs = db.query(BizEquipment).all()
    findings = []
    for eq in eqs:
        if eq.status == "REPAIRING":
            est_h = float(eq.est_repair_hours or 0)
            findings.append({
                "dedup_key": f"EQUIP_FAULT:{eq.equipment_code}",
                "severity": "CRITICAL",
                "workshop_code": eq.workshop_code or "中包车间",
                "team_code": eq.team_code,
                "target_type": "EQUIPMENT",
                "target_id": eq.equipment_code,
                "target_name": eq.equipment_name,
                "metric_value": f"故障停机(预计{est_h}H)",
                "threshold_value": "正常运行",
                "title": f"设备故障停机【{eq.equipment_code} {eq.equipment_name}】影响工位 {eq.station_code or '-'} 产能",
                "detail": (
                    f"车间 {eq.workshop_code or '-'} 设备 {eq.equipment_code}（{eq.equipment_name}，关联工位 {eq.station_code or '-'}）"
                    f"当前处于维修停机状态，预计维修 {est_h} 小时，可能直接影响当班排产达成率。备注：{eq.remark or '无'}"
                ),
                "extra_data": {"station_code": eq.station_code, "est_repair_hours": est_h, "category": eq.category},
            })
        elif not eq.today_inspected and eq.status != "STANDBY":
            findings.append({
                "dedup_key": f"EQUIP_UNINSPECTED:{eq.equipment_code}:{date.today()}",
                "severity": "WARNING",
                "workshop_code": eq.workshop_code or "中包车间",
                "team_code": eq.team_code,
                "target_type": "EQUIPMENT",
                "target_id": eq.equipment_code,
                "target_name": eq.equipment_name,
                "metric_value": "未点检",
                "threshold_value": "早班必检",
                "title": f"非IoT设备【{eq.equipment_code} {eq.equipment_name}】今日尚未完成人工点检",
                "detail": f"车间 {eq.workshop_code or '-'} / 班组 {eq.team_code or '-'} 的设备 {eq.equipment_code}（{eq.equipment_name}）尚未完成今日班前点检登记，存在隐患风险。备注：{eq.remark or '无'}",
                "extra_data": {"station_code": eq.station_code, "status": eq.status},
            })
    return findings


@register_evaluator("EQUIPMENT_REPAIR_OVERTIME")
def _eval_equipment_repair_overtime(db, rule: SysAlertRule):
    """规则7：设备维修时间过长预警（默认 >= 2H 预警，>= 4H 严重）"""
    warn_h = float(rule.threshold_warn or 2.0)
    crit_h = float(rule.threshold_critical or 4.0)
    now_dt = datetime.now()

    repairing_eqs = db.query(BizEquipment).filter(BizEquipment.status == "REPAIRING").all()
    findings = []
    for eq in repairing_eqs:
        est_h = float(eq.est_repair_hours or 0)
        elapsed_h = 0.0
        if eq.updated_at:
            elapsed_h = round(max(0.0, (now_dt - eq.updated_at).total_seconds() / 3600.0), 1)
        repair_h = max(est_h, elapsed_h)
        if repair_h >= warn_h:
            is_crit = repair_h >= crit_h
            findings.append({
                "dedup_key": f"EQUIP_REPAIR_OT:{eq.equipment_code}",
                "severity": "CRITICAL" if is_crit else "WARNING",
                "workshop_code": eq.workshop_code or "中包车间",
                "team_code": eq.team_code,
                "target_type": "EQUIPMENT",
                "target_id": eq.equipment_code,
                "target_name": eq.equipment_name,
                "metric_value": f"维修{repair_h}H",
                "threshold_value": f"≥{crit_h}H红灯 / ≥{warn_h}H预警",
                "title": f"设备维修超时【{eq.equipment_code} {eq.equipment_name}】已达 {repair_h} 小时（阈值 {warn_h}H）",
                "detail": (
                    f"设备 {eq.equipment_code}（{eq.equipment_name}，车间：{eq.workshop_code or '-'}）维修耗时已达 {repair_h} 小时"
                    f"（预计 {est_h}H / 已持续 {elapsed_h}H），超出维修时限阈值。请升级通知设备科/ME工程师现场支援或启用备用机。"
                ),
                "extra_data": {"est_repair_hours": est_h, "elapsed_hours": elapsed_h},
            })
    return findings


@register_evaluator("EQUIPMENT_MAINT_OVERDUE")
def _eval_equipment_maint_overdue(db, rule: SysAlertRule):
    """规则8：设备保养到期/超期未确认"""
    today = date.today()
    crit_days = int(float(rule.threshold_critical or 3))
    eqs = (
        db.query(BizEquipment)
        .filter((BizEquipment.status == "MAINT_DUE") | (BizEquipment.next_maint_date <= today))
        .all()
    )
    findings = []
    for eq in eqs:
        overdue_days = (today - eq.next_maint_date).days if eq.next_maint_date else 0
        sev = "CRITICAL" if overdue_days >= crit_days else "WARNING"
        findings.append({
            "dedup_key": f"EQUIP_MAINT:{eq.equipment_code}",
            "severity": sev,
            "workshop_code": eq.workshop_code or "中包车间",
            "team_code": eq.team_code,
            "target_type": "EQUIPMENT",
            "target_id": eq.equipment_code,
            "target_name": eq.equipment_name,
            "metric_value": f"超期{overdue_days}天" if overdue_days > 0 else "今日到期",
            "threshold_value": f"计划保养日 {eq.next_maint_date or '-'}",
            "title": f"设备【{eq.equipment_code} {eq.equipment_name}】保养已到期（计划日 {eq.next_maint_date or '-'}）",
            "detail": f"设备 {eq.equipment_code}（{eq.equipment_name}，车间：{eq.workshop_code or '-'}）保养计划日期为 {eq.next_maint_date or '-'}，当前状态待保养确认，请及时安排维保并在台账确认。备注：{eq.remark or '无'}",
            "extra_data": {"next_maint_date": str(eq.next_maint_date) if eq.next_maint_date else None, "overdue_days": overdue_days},
        })
    return findings


@register_evaluator("QUALITY_FPY_LOW")
def _eval_quality_fpy_low(db, rule: SysAlertRule):
    """规则9：综合直通良率 FPY 低于目标阈值（基于近30天有效报工聚合，剔除已冲销/取消记录）"""
    warn_fpy = float(rule.threshold_warn or 98.5)
    crit_fpy = float(rule.threshold_critical or 97.0)

    since_dt = datetime.now() - timedelta(days=30)
    row = (
        db.query(
            func.coalesce(func.sum(BizProductionConfirmation.yield_quantity), 0),
            func.coalesce(func.sum(BizProductionConfirmation.scrap_quantity), 0),
        )
        .filter(
            BizProductionConfirmation.exec_datetime >= since_dt,
            BizProductionConfirmation.reversed_flag == "N",
            BizProductionConfirmation.cancel_flag == "N",
        )
        .first()
    )
    defect_sum = (
        db.query(func.coalesce(func.sum(BizProcessDefectLog.defect_qty), 0))
        .filter(BizProcessDefectLog.record_date >= since_dt.date())
        .scalar()
        or 0
    )
    total_yield = float(row[0] or 0) if row else 0.0
    total_scrap = (float(row[1] or 0) if row else 0.0) + float(defect_sum)
    total_out = total_yield + total_scrap
    if total_out <= 0:
        return []
    fpy = round(total_yield / total_out * 100.0, 2)
    if fpy >= warn_fpy:
        return []

    return [{
        "dedup_key": f"QUALITY_FPY:PLANT:{date.today().strftime('%Y-%m')}",
        "severity": "CRITICAL" if fpy < crit_fpy else "WARNING",
        "workshop_code": "中包车间",
        "target_type": "QUALITY",
        "target_id": "FPY_OVERALL",
        "target_name": "综合直通良率(FPY)",
        "metric_value": f"{fpy}%",
        "threshold_value": f"目标≥{warn_fpy}%",
        "title": f"近30天制程直通良率(FPY)跌至 {fpy}%（低于目标线 {warn_fpy}%）",
        "detail": f"近30天有效报工累计良品 {int(total_yield)} 件、不良/报废 {int(total_scrap)} 件（已剔除SAP冲销/取消单），综合直通良率 {fpy}% 低于预警目标 {warn_fpy}%，请品质与工艺联合排查 TOP 不良原因。",
        "extra_data": {"fpy": fpy, "total_yield": int(total_yield), "total_scrap": int(total_scrap)},
    }]


# ==============================================================================
# 核心巡检编排引擎：去重更新 + 条件恢复自动销警 + 按规则可选钉钉推送
# ==============================================================================

def run_alert_scan(trigger_type: str = "MANUAL"):
    """执行全量启用的预警规则巡检"""
    if not _scan_lock.acquire(blocking=False):
        raise RuntimeError("异常预警巡检任务正在执行中，请稍后再试")

    t0 = time.time()
    ensure_alert_tables_and_rules()
    db = SessionLocal()
    try:
        rules = db.query(SysAlertRule).filter(SysAlertRule.is_enabled == True).order_by(SysAlertRule.sort_order.asc()).all()
        now_dt = datetime.now()

        total_detected = 0
        new_events = 0
        updated_events = 0
        auto_resolved = 0
        dingtalk_pushed = 0
        per_rule_stats = {}

        for rule in rules:
            evaluator = _EVALUATORS.get(rule.rule_code)
            if not evaluator:
                continue
            try:
                findings = evaluator(db, rule) or []
            except Exception as ex:
                logger.error(f"预警规则 [{rule.rule_code}] 评估异常: {ex}", exc_info=True)
                per_rule_stats[rule.rule_code] = {"error": str(ex)}
                continue

            active_keys = set()
            existing_rows = {
                ev.dedup_key: ev
                for ev in db.query(BizAlertEvent).filter(BizAlertEvent.rule_code == rule.rule_code).all()
            }

            r_new = 0
            r_upd = 0
            r_res = 0

            for f in findings:
                dkey = f["dedup_key"][:180]
                active_keys.add(dkey)
                total_detected += 1

                ev = existing_rows.get(dkey)
                if ev:
                    ev.severity = f.get("severity") or rule.default_severity
                    ev.workshop_code = f.get("workshop_code")
                    ev.team_code = f.get("team_code")
                    ev.target_name = f.get("target_name")
                    ev.metric_value = f.get("metric_value")
                    ev.threshold_value = f.get("threshold_value")
                    ev.title = f["title"][:250]
                    ev.detail = f.get("detail")
                    ev.extra_data = f.get("extra_data")
                    ev.last_detected_at = now_dt
                    ev.hit_count = int(ev.hit_count or 0) + 1
                    # 若之前已自动销警但异常再次复发，自动重新打开为 OPEN
                    if ev.status == "AUTO_RESOLVED":
                        ev.status = "OPEN"
                        ev.resolved_at = None
                    r_upd += 1
                    updated_events += 1
                else:
                    ev = BizAlertEvent(
                        dedup_key=dkey,
                        rule_code=rule.rule_code,
                        category=rule.category,
                        severity=f.get("severity") or rule.default_severity,
                        status="OPEN",
                        workshop_code=f.get("workshop_code"),
                        team_code=f.get("team_code"),
                        target_type=f.get("target_type"),
                        target_id=f.get("target_id"),
                        target_name=f.get("target_name"),
                        metric_value=f.get("metric_value"),
                        threshold_value=f.get("threshold_value"),
                        title=f["title"][:250],
                        detail=f.get("detail"),
                        extra_data=f.get("extra_data"),
                        first_detected_at=now_dt,
                        last_detected_at=now_dt,
                        hit_count=1,
                    )
                    db.add(ev)
                    existing_rows[dkey] = ev
                    r_new += 1
                    new_events += 1

                # 可选钉钉自动推送（默认所有规则均关闭，仅管理员主动开启 notify_dingtalk 时触发，并遵守冷却时间）
                if rule.notify_dingtalk and ev.status == "OPEN":
                    cooldown = int(rule.cooldown_minutes or 240)
                    can_push = (
                        ev.last_notified_at is None
                        or (now_dt - ev.last_notified_at).total_seconds() >= cooldown * 60
                    )
                    targets = [x.strip() for x in (rule.notify_target_ids or "").split(",") if x.strip()]
                    if can_push and targets:
                        try:
                            batch_send_by_employee_ids(
                                targets,
                                message=f"【异常预警-{rule.category}】{ev.title}\n详情：{ev.detail or ''}",
                                title=f"【{SEVERITY_LABELS.get(ev.severity, '预警')}】{rule.rule_name}",
                            )
                            ev.dingtalk_notified = True
                            ev.last_notified_at = now_dt
                            ev.notified_targets = ",".join(targets)
                            dingtalk_pushed += 1
                        except Exception as pe:
                            logger.warning(f"预警钉钉自动推送失败 ({dkey}): {pe}")

            # 自动销警：之前处于 OPEN/ACKED 但本次已不再命中的事件 -> AUTO_RESOLVED
            for dkey, ev in existing_rows.items():
                if dkey not in active_keys and ev.status in ("OPEN", "ACKED"):
                    ev.status = "AUTO_RESOLVED"
                    ev.resolved_at = now_dt
                    ev.handle_note = (ev.handle_note or "") + (" | " if ev.handle_note else "") + "巡检条件已恢复正常，系统自动销警"
                    r_res += 1
                    auto_resolved += 1

            per_rule_stats[rule.rule_code] = {
                "active_hits": len(findings),
                "new": r_new,
                "updated": r_upd,
                "auto_resolved": r_res,
            }

        db.commit()

        open_total = db.query(BizAlertEvent).filter(BizAlertEvent.status.in_(["OPEN", "ACKED"])).count()
        crit_total = db.query(BizAlertEvent).filter(BizAlertEvent.status.in_(["OPEN", "ACKED"]), BizAlertEvent.severity == "CRITICAL").count()
        duration = round(time.time() - t0, 2)

        report = {
            "status": "SUCCESS",
            "trigger_type": trigger_type,
            "scan_time": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "duration_sec": duration,
            "rules_executed": len(rules),
            "total_detected": total_detected,
            "new_events": new_events,
            "updated_events": updated_events,
            "auto_resolved": auto_resolved,
            "dingtalk_pushed": dingtalk_pushed,
            "open_total": open_total,
            "critical_open_total": crit_total,
            "per_rule": per_rule_stats,
        }
        # 记录最近一次巡检时间到 sys_config
        cfg = db.query(SysConfig).filter(SysConfig.config_key == "ALERT_ENGINE_LAST_SCAN_TIME").first()
        if cfg:
            cfg.config_value = report["scan_time"]
        else:
            db.add(SysConfig(config_key="ALERT_ENGINE_LAST_SCAN_TIME", config_value=report["scan_time"], description="异常预警引擎最近一次巡检时间"))
        db.commit()

        logger.info(f"异常预警巡检完成: detected={total_detected}, new={new_events}, auto_resolved={auto_resolved}, open={open_total} ({duration}s)")
        return report
    finally:
        db.close()
        _scan_lock.release()


def get_rule_alerts_for_marquee(db, role: str = "PLANT_DIRECTOR", workshop_code: str = None):
    """
    生成注入驾驶舱走马灯的预警引擎告警条目：
    - 运营即时类（关键岗请假/缺员、设备故障/维修超时/到期保养、加班超限、直通良率）逐条高亮展示；
    - 大批量员工资质类（无证/过期、即将过期）按【规则+车间】智能聚合为一条高信号摘要，防止 100+ 员工把走马灯刷屏，同时弹窗列出前 15 名具体人员名单并支持跳转预警中心逐一处置！
    """
    ensure_alert_tables_and_rules()
    marquee_rule_codes = {
        r[0]
        for r in db.query(SysAlertRule.rule_code)
        .filter(SysAlertRule.is_enabled == True, SysAlertRule.show_in_marquee == True)
        .all()
    }
    if not marquee_rule_codes:
        return []

    active_events = (
        db.query(BizAlertEvent)
        .filter(
            BizAlertEvent.status.in_(["OPEN", "ACKED"]),
            BizAlertEvent.rule_code.in_(list(marquee_rule_codes)),
        )
        .order_by(
            (BizAlertEvent.severity != "CRITICAL").asc(),
            desc(BizAlertEvent.last_detected_at),
        )
        .all()
    )

    if role in ("TEAM_LEADER", "WORKSHOP_MANAGER") and workshop_code:
        ws_clean = workshop_code.strip()
        ws_matched = [
            e for e in active_events
            if e.workshop_code and (ws_clean in e.workshop_code or e.workshop_code in ws_clean)
        ]
        if ws_matched:
            active_events = ws_matched

    individual_items = []
    cert_groups = defaultdict(list)

    for ev in active_events:
        if ev.rule_code in ("CERT_MISSING_OR_EXPIRED", "CERT_EXPIRING_SOON"):
            cert_groups[(ev.rule_code, ev.workshop_code or "生产部门")].append(ev)
        else:
            sev_label = SEVERITY_LABELS.get(ev.severity, "预警")
            individual_items.append({
                "id": f"RULE-EVT-{ev.id}",
                "event_id": ev.id,
                "source": "RULE_ENGINE",
                "rule_code": ev.rule_code,
                "type": ev.category,
                "severity": ev.severity,
                "status": ev.status,
                "status_label": sev_label,
                "workshop_code": ev.workshop_code or "",
                "target_name": ev.target_name or "",
                "metric_value": ev.metric_value or "",
                "threshold_value": ev.threshold_value or "",
                "color": SEVERITY_COLORS.get(ev.severity, "#f59e0b"),
                "content": f"【{sev_label}】【{ev.workshop_code or '全厂'}】{ev.title}",
                "detail": ev.detail or ev.title,
                "last_detected_at": ev.last_detected_at.strftime("%Y-%m-%d %H:%M") if ev.last_detected_at else "",
            })

    # 将大批量证件告警按【规则+车间】聚合为高价值走马灯摘要（取人数最多的前 6 个车间分组）
    grouped_cert_items = []
    sorted_groups = sorted(cert_groups.items(), key=lambda kv: (-len(kv[1]), kv[0][0]))
    for (rcode, ws), ev_list in sorted_groups[:8]:
        is_missing = rcode == "CERT_MISSING_OR_EXPIRED"
        has_crit = any(e.severity == "CRITICAL" for e in ev_list)
        sev = "CRITICAL" if has_crit else "WARNING"
        sev_label = SEVERITY_LABELS[sev]
        sample_names = "、".join(f"{e.target_name}({e.metric_value})" for e in ev_list[:5])
        full_lines = "\n".join(f"- {e.target_name}({e.target_id})：{e.metric_value}" for e in ev_list[:20])
        if len(ev_list) > 20:
            full_lines += f"\n... 其余 {len(ev_list) - 20} 人请前往【系统设置 → 异常预警中心】查看完整清单并一键催办。"

        summary_title = (
            f"【{sev_label}】【{ws}】有 {len(ev_list)} 名生产员工无证或证件已过期（{sample_names}{' 等' if len(ev_list) > 5 else ''}）"
            if is_missing
            else f"【{sev_label}】【{ws}】有 {len(ev_list)} 名生产员工证件即将到期（{sample_names}{' 等' if len(ev_list) > 5 else ''}）"
        )
        grouped_cert_items.append({
            "id": f"RULE-GRP-{rcode}-{ws}",
            "event_id": ev_list[0].id if len(ev_list) == 1 else None,
            "source": "RULE_ENGINE",
            "rule_code": rcode,
            "type": "人员资质",
            "severity": sev,
            "status": "OPEN",
            "status_label": sev_label,
            "workshop_code": ws,
            "metric_value": f"{len(ev_list)}人",
            "threshold_value": "双证有效" if is_missing else "提前30天预警",
            "color": SEVERITY_COLORS[sev],
            "content": summary_title,
            "detail": f"车间/部门【{ws}】共检出 {len(ev_list)} 名在职生产员工存在资质预警：\n{full_lines}",
            "is_grouped": len(ev_list) > 1,
            "group_count": len(ev_list),
        })

    return individual_items[:20] + grouped_cert_items


def scheduled_alert_scan_job():
    try:
        run_alert_scan(trigger_type="SCHEDULED")
    except Exception as e:
        logger.error(f"定时异常预警巡检失败: {e}")


def init_alert_engine_scheduler():
    if alert_scheduler.running:
        return
    ensure_alert_tables_and_rules()
    try:
        alert_scheduler.add_job(
            scheduled_alert_scan_job,
            trigger="interval",
            minutes=15,
            id="alert_engine_scan_job",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        alert_scheduler.start()
        logger.info("统一异常预警巡检调度器已启动（每 15 分钟自动巡检全部启用规则）")
    except Exception as e:
        logger.error(f"初始化异常预警调度器失败: {e}")
