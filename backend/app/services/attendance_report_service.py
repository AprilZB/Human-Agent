import html
import logging
import smtplib
from collections import defaultdict
from datetime import date, datetime, timedelta
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr
from typing import Dict, List, Optional, Tuple

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, engine
from app.models.master_data import (
    BaseEmployee,
    BaseEmployeeSkill,
    BaseWorkshop,
    BaseWorkshopManager,
)
from app.models.production import BizEmployeeAttendance
from app.models.system import SysConfig, SysEmailSendLog

logger = logging.getLogger(__name__)

email_report_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")

LEAVE_KEYWORDS = ("请假", "病假", "事假", "年假", "调休", "婚假", "产假", "陪产假", "丧假", "探亲假", "公假")
NON_ATTEND_KEYWORDS = LEAVE_KEYWORDS + ("旷工", "缺勤", "休息")

DEFAULT_EMAIL_CONFIGS = {
    "EMAIL_REPORT_ENABLED": "false",
    "EMAIL_REPORT_SEND_TIME": "09:00",
    "EMAIL_SMTP_HOST": "",
    "EMAIL_SMTP_PORT": "465",
    "EMAIL_SMTP_USE_SSL": "true",
    "EMAIL_SMTP_USE_TLS": "false",
    "EMAIL_SMTP_USERNAME": "",
    "EMAIL_SMTP_PASSWORD": "",
    "EMAIL_SENDER_NAME": "智能生产调度平台",
    "EMAIL_SENDER_ADDRESS": "",
    "EMAIL_LAST_RUN_TIME": "",
    "EMAIL_LAST_RUN_SUMMARY": "",
}


def ensure_email_report_tables():
    """幂等创建 sys_email_send_log 表"""
    try:
        SysEmailSendLog.__table__.create(bind=engine, checkfirst=True)
    except Exception as e:
        logger.error(f"初始化邮件发送日志表失败: {e}")


def get_email_config_dict(db: Session, mask_password: bool = False) -> dict:
    res = DEFAULT_EMAIL_CONFIGS.copy()
    rows = db.query(SysConfig).filter(SysConfig.config_key.like("EMAIL_%")).all()
    for r in rows:
        if r.config_value is not None:
            res[r.config_key] = r.config_value
    if mask_password and res.get("EMAIL_SMTP_PASSWORD"):
        res["EMAIL_SMTP_PASSWORD_SET"] = True
        res["EMAIL_SMTP_PASSWORD"] = "********"
    else:
        res["EMAIL_SMTP_PASSWORD_SET"] = bool(res.get("EMAIL_SMTP_PASSWORD"))
    return res


def save_email_config_dict(db: Session, payload: dict) -> dict:
    for k, v in payload.items():
        if not k.startswith("EMAIL_"):
            continue
        if k == "EMAIL_SMTP_PASSWORD" and (v is None or str(v) == "********"):
            continue
        val_str = str(v).strip() if v is not None else ""
        if isinstance(v, bool):
            val_str = "true" if v else "false"
        row = db.query(SysConfig).filter(SysConfig.config_key == k).first()
        if row:
            row.config_value = val_str
        else:
            db.add(SysConfig(config_key=k, config_value=val_str, description=f"出勤日报邮件配置 - {k}"))
    db.commit()
    cfg = get_email_config_dict(db, mask_password=False)
    update_email_scheduler(
        enabled=cfg.get("EMAIL_REPORT_ENABLED", "false").lower() == "true",
        send_time=cfg.get("EMAIL_REPORT_SEND_TIME", "09:00"),
    )
    return get_email_config_dict(db, mask_password=True)


def _get_max_overtime_hours(db: Session) -> float:
    cfg = db.query(SysConfig).filter(SysConfig.config_key == "MAX_OVERTIME_HOURS_PER_MONTH").first()
    try:
        return float(cfg.config_value) if cfg and cfg.config_value else 36.0
    except Exception:
        return 36.0


def _is_leave_record(att: Optional[BizEmployeeAttendance]) -> bool:
    if not att:
        return False
    combined = f"{att.attendance_type or ''} {att.attendance_status or ''}"
    return any(k in combined for k in LEAVE_KEYWORDS)


def _is_attended_record(att: Optional[BizEmployeeAttendance]) -> bool:
    """根据打卡记录判断是否已出勤：有签到或签退打卡，且非请假/旷工/休息"""
    if not att:
        return False
    if _is_leave_record(att):
        return False
    combined = f"{att.attendance_type or ''} {att.attendance_status or ''}"
    if any(k in combined for k in ("旷工", "缺勤", "休息")):
        return False
    return bool(att.actual_punch_in is not None or att.actual_punch_out is not None)


def _fmt_dt(dt_val) -> str:
    if not dt_val:
        return "-"
    if isinstance(dt_val, datetime):
        return dt_val.strftime("%H:%M:%S")
    return str(dt_val)


def compute_attendance_and_focus_metrics(
    db: Session,
    employees: List[BaseEmployee],
    target_date: date,
) -> dict:
    """
    统一计算 4 项核心指标及其明细清单（三大驾驶舱与每日 09:00 独立邮件共用，保证口径 100% 一致）：
      1. 出勤人数 (attended_count)：根据打卡记录计算已打卡人数
      2. 出勤率 (attendance_rate)：已打卡人数 / 总人数 * 100%
      3. 请假人数 (leave_count)：当日请假状态人数
      4. 特别关注 (focus_count)：加班已超时、加班即将超时、无健康证/过期、技能/上岗证过期（去重）
    """
    total_headcount = len(employees)
    max_ot = _get_max_overtime_hours(db)
    warn_ot = round(max_ot * 0.8, 1)
    month_start = target_date.replace(day=1)

    eids = [e.employee_id for e in employees]
    att_by_emp: Dict[str, BizEmployeeAttendance] = {}
    ot_by_emp: Dict[str, float] = {}
    expired_skills_by_emp: Dict[str, List[str]] = defaultdict(list)
    has_any_att = False

    if eids:
        att_rows = (
            db.query(BizEmployeeAttendance)
            .filter(
                BizEmployeeAttendance.attendance_date == target_date,
                BizEmployeeAttendance.employee_id.in_(eids),
            )
            .all()
        )
        has_any_att = len(att_rows) > 0
        for a in att_rows:
            prev = att_by_emp.get(a.employee_id)
            if prev is None or (a.actual_punch_in is not None and prev.actual_punch_in is None):
                att_by_emp[a.employee_id] = a

        # 当月累计加班工时
        for eid, total_ot in (
            db.query(
                BizEmployeeAttendance.employee_id,
                func.sum(BizEmployeeAttendance.calculated_overtime),
            )
            .filter(
                BizEmployeeAttendance.employee_id.in_(eids),
                BizEmployeeAttendance.attendance_date >= month_start,
                BizEmployeeAttendance.attendance_date <= target_date,
            )
            .group_by(BizEmployeeAttendance.employee_id)
            .all()
        ):
            ot_by_emp[eid] = round(float(total_ot or 0), 1)

        # 个人上岗证技能过期明细
        for sk in (
            db.query(BaseEmployeeSkill)
            .filter(BaseEmployeeSkill.employee_id.in_(eids))
            .all()
        ):
            is_exp = (sk.status == "过期") or (sk.end_date is not None and sk.end_date < target_date)
            if is_exp and sk.position_name:
                exp_str = f"{sk.position_name}({sk.end_date.isoformat()})" if sk.end_date else sk.position_name
                if exp_str not in expired_skills_by_emp[sk.employee_id]:
                    expired_skills_by_emp[sk.employee_id].append(exp_str)

    attended_list = []
    leave_list = []
    all_attendance_list = []
    focus_list = []

    for emp in employees:
        eid = emp.employee_id
        att = att_by_emp.get(eid)
        is_leave = _is_leave_record(att)
        is_attended = _is_attended_record(att)

        if is_attended:
            att_state = "已出勤"
        elif is_leave:
            att_state = "请假"
        else:
            att_state = "未打卡"

        base_row = {
            "employee_id": eid,
            "name": emp.name,
            "prod_position": emp.prod_position or emp.position or "作业员",
            "workshop_code": emp.workshop_code or "-",
            "prod_dept_name": emp.prod_dept_name or emp.department_name or "-",
            "cost_center": emp.cost_center or "-",
            "shift_code": (att.shift_code if att and att.shift_code else "-"),
            "punch_in": _fmt_dt(att.actual_punch_in) if att else "-",
            "punch_out": _fmt_dt(att.actual_punch_out) if att else "-",
            "attendance_type": (att.attendance_type if att and att.attendance_type else "-"),
            "attendance_status": (att.attendance_status if att and att.attendance_status else "-"),
            "state": att_state,
        }
        all_attendance_list.append(base_row)
        if is_attended:
            attended_list.append(base_row)
        if is_leave:
            leave_list.append(base_row)

        # 特别关注 4 类风险判定
        ot_h = ot_by_emp.get(eid, 0.0)
        risk_tags = []
        risk_details = []

        if ot_h >= max_ot:
            risk_tags.append("加班已超时")
            risk_details.append(f"本月累计加班 {ot_h}H（已达/超过 {int(max_ot)}H 红线）")
        elif ot_h >= warn_ot:
            risk_tags.append("加班即将超时")
            risk_details.append(f"本月累计加班 {ot_h}H（接近 {int(max_ot)}H 上限）")

        hc_status = (emp.health_cert_status or "无健康证").strip()
        hc_expired_by_date = emp.health_cert_expiry is not None and emp.health_cert_expiry < target_date
        if hc_status != "有效" or hc_expired_by_date:
            risk_tags.append("无健康证/过期")
            exp_txt = f"，到期日 {emp.health_cert_expiry.isoformat()}" if emp.health_cert_expiry else ""
            risk_details.append(f"健康证状态：{hc_status}{exp_txt}")

        wc_status = (emp.work_cert_status or "无上岗证").strip()
        exp_skills = expired_skills_by_emp.get(eid, [])
        if wc_status != "有效" or len(exp_skills) > 0:
            risk_tags.append("无上岗证/技能过期")
            if exp_skills:
                risk_details.append(f"上岗证/技能异常({wc_status})，过期技能：{'、'.join(exp_skills[:4])}" + (" 等" if len(exp_skills) > 4 else ""))
            else:
                risk_details.append(f"上岗证状态：{wc_status}")

        if risk_tags:
            focus_list.append(
                {
                    **base_row,
                    "overtime_hours": ot_h,
                    "max_overtime_hours": max_ot,
                    "health_cert_status": hc_status,
                    "work_cert_status": wc_status,
                    "risk_tags": risk_tags,
                    "risk_reason": "；".join(risk_details),
                }
            )

    attended_count = len(attended_list)
    leave_count = len(leave_list)
    focus_count = len(focus_list)
    attendance_rate = round(attended_count / total_headcount * 100, 1) if total_headcount > 0 else 0.0

    # 排序：特别关注按严重程度（加班已超时 > 加班即将超时 > 健康证 > 技能过期）
    def _focus_sort_key(item):
        tags = item["risk_tags"]
        return (
            0 if "加班已超时" in tags else 1,
            0 if "加班即将超时" in tags else 1,
            0 if "无健康证/过期" in tags else 1,
            -item["overtime_hours"],
            item["employee_id"],
        )

    focus_list.sort(key=_focus_sort_key)

    return {
        "target_date": target_date.isoformat(),
        "has_attendance_data": has_any_att,
        "total_headcount": total_headcount,
        "attended_count": attended_count,
        "attendance_rate": attendance_rate,
        "leave_count": leave_count,
        "focus_count": focus_count,
        "unpunched_count": max(0, total_headcount - attended_count - leave_count),
        "max_overtime_hours": max_ot,
        "details": {
            "attended": attended_list,
            "all": all_attendance_list,
            "leave": leave_list,
            "focus": focus_list,
        },
    }


def _render_daily_report_html(
    scope_label: str,
    scope_type: str,
    report_date_str: str,
    metrics: dict,
    workshop_breakdown: Optional[List[dict]] = None,
) -> str:
    """渲染高可读性 HTML 邮件正文（内联样式，兼容 Outlook / 企微 / 钉钉邮箱）"""
    esc = html.escape
    scope_badge = "事业部出勤日报" if scope_type == "BUSINESS_UNIT" else "车间出勤日报"
    no_att_banner = ""
    if not metrics["has_attendance_data"]:
        no_att_banner = (
            "<div style='margin:12px 0;padding:10px 14px;background:#fff7ed;border-left:4px solid #f59e0b;"
            "color:#92400e;font-size:13px;'>提示：系统暂未检测到该日期的打卡记录同步数据，请核实考勤同步状态。</div>"
        )

    ws_breakdown_html = ""
    if workshop_breakdown:
        rows_html = []
        for wb in workshop_breakdown:
            rows_html.append(
                "<tr>"
                f"<td style='padding:8px 10px;border:1px solid #e5e7eb;font-weight:600;'>{esc(wb['workshop_code'])}</td>"
                f"<td style='padding:8px 10px;border:1px solid #e5e7eb;text-align:center;'>{wb['total_headcount']}</td>"
                f"<td style='padding:8px 10px;border:1px solid #e5e7eb;text-align:center;color:#059669;font-weight:600;'>{wb['attended_count']}</td>"
                f"<td style='padding:8px 10px;border:1px solid #e5e7eb;text-align:center;color:#2563eb;font-weight:600;'>{wb['attendance_rate']}%</td>"
                f"<td style='padding:8px 10px;border:1px solid #e5e7eb;text-align:center;color:#d97706;'>{wb['leave_count']}</td>"
                f"<td style='padding:8px 10px;border:1px solid #e5e7eb;text-align:center;color:#dc2626;font-weight:600;'>{wb['focus_count']}</td>"
                "</tr>"
            )
        ws_breakdown_html = (
            "<h3 style='margin:20px 0 10px;font-size:15px;color:#1f2937;'>一、本事业部各车间出勤汇总（仅含本事业部归属人员）</h3>"
            "<table style='width:100%;border-collapse:collapse;font-size:13px;'>"
            "<thead><tr style='background:#f3f4f6;color:#374151;'>"
            "<th style='padding:8px 10px;border:1px solid #e5e7eb;text-align:left;'>车间</th>"
            "<th style='padding:8px 10px;border:1px solid #e5e7eb;'>总人数</th>"
            "<th style='padding:8px 10px;border:1px solid #e5e7eb;'>出勤人数</th>"
            "<th style='padding:8px 10px;border:1px solid #e5e7eb;'>出勤率</th>"
            "<th style='padding:8px 10px;border:1px solid #e5e7eb;'>请假人数</th>"
            "<th style='padding:8px 10px;border:1px solid #e5e7eb;'>特别关注</th>"
            "</tr></thead><tbody>"
            + "".join(rows_html)
            + "</tbody></table>"
        )

    # 请假明细
    leave_rows = metrics["details"]["leave"]
    if leave_rows:
        lr_html = "".join(
            "<tr>"
            f"<td style='padding:7px 10px;border:1px solid #e5e7eb;'>{esc(r['employee_id'])}</td>"
            f"<td style='padding:7px 10px;border:1px solid #e5e7eb;font-weight:600;'>{esc(r['name'])}</td>"
            f"<td style='padding:7px 10px;border:1px solid #e5e7eb;'>{esc(r['workshop_code'])}</td>"
            f"<td style='padding:7px 10px;border:1px solid #e5e7eb;'>{esc(r['prod_position'])}</td>"
            f"<td style='padding:7px 10px;border:1px solid #e5e7eb;color:#d97706;'>{esc(r['attendance_type'] if r['attendance_type'] != '-' else r['attendance_status'])}</td>"
            "</tr>"
            for r in leave_rows
        )
        leave_section = (
            "<table style='width:100%;border-collapse:collapse;font-size:13px;'>"
            "<thead><tr style='background:#f3f4f6;color:#374151;'>"
            "<th style='padding:7px 10px;border:1px solid #e5e7eb;text-align:left;'>工号</th>"
            "<th style='padding:7px 10px;border:1px solid #e5e7eb;text-align:left;'>姓名</th>"
            "<th style='padding:7px 10px;border:1px solid #e5e7eb;text-align:left;'>所属车间</th>"
            "<th style='padding:7px 10px;border:1px solid #e5e7eb;text-align:left;'>职位</th>"
            "<th style='padding:7px 10px;border:1px solid #e5e7eb;text-align:left;'>请假类型/状态</th>"
            "</tr></thead><tbody>" + lr_html + "</tbody></table>"
        )
    else:
        leave_section = "<p style='color:#6b7280;font-size:13px;margin:6px 0;'>当日无请假人员。</p>"

    # 特别关注明细
    focus_rows = metrics["details"]["focus"]
    if focus_rows:
        fr_html = "".join(
            "<tr>"
            f"<td style='padding:7px 10px;border:1px solid #e5e7eb;'>{esc(r['employee_id'])}</td>"
            f"<td style='padding:7px 10px;border:1px solid #e5e7eb;font-weight:600;'>{esc(r['name'])}</td>"
            f"<td style='padding:7px 10px;border:1px solid #e5e7eb;'>{esc(r['workshop_code'])}</td>"
            f"<td style='padding:7px 10px;border:1px solid #e5e7eb;color:#dc2626;font-weight:600;'>{esc('、'.join(r['risk_tags']))}</td>"
            f"<td style='padding:7px 10px;border:1px solid #e5e7eb;color:#4b5563;'>{esc(r['risk_reason'])}</td>"
            "</tr>"
            for r in focus_rows[:80]
        )
        more_tip = (
            f"<p style='color:#6b7280;font-size:12px;'>注：共 {len(focus_rows)} 人，邮件展示前 80 条，完整明细请登录系统驾驶舱点击【特别关注】查看。</p>"
            if len(focus_rows) > 80
            else ""
        )
        focus_section = (
            "<table style='width:100%;border-collapse:collapse;font-size:13px;'>"
            "<thead><tr style='background:#fef2f2;color:#991b1b;'>"
            "<th style='padding:7px 10px;border:1px solid #e5e7eb;text-align:left;'>工号</th>"
            "<th style='padding:7px 10px;border:1px solid #e5e7eb;text-align:left;'>姓名</th>"
            "<th style='padding:7px 10px;border:1px solid #e5e7eb;text-align:left;'>所属车间</th>"
            "<th style='padding:7px 10px;border:1px solid #e5e7eb;text-align:left;'>关注类型</th>"
            "<th style='padding:7px 10px;border:1px solid #e5e7eb;text-align:left;'>风险详情</th>"
            "</tr></thead><tbody>" + fr_html + "</tbody></table>" + more_tip
        )
    else:
        focus_section = "<p style='color:#059669;font-size:13px;margin:6px 0;'>无特别关注异常人员，整体合规良好。</p>"

    return f"""
    <div style="font-family:'Microsoft YaHei',Arial,sans-serif;max-width:860px;margin:0 auto;color:#1f2937;background:#ffffff;border:1px solid #e5e7eb;border-radius:8px;overflow:hidden;">
      <div style="background:linear-gradient(135deg,#0f172a,#1e3a8a);color:#ffffff;padding:18px 24px;">
        <div style="font-size:12px;opacity:0.85;letter-spacing:1px;">{esc(scope_badge)} · 独立数据推送</div>
        <h2 style="margin:6px 0 4px;font-size:20px;">{esc(scope_label)} — {esc(report_date_str)} 出勤与特别关注汇总</h2>
        <div style="font-size:12px;opacity:0.8;">数据范围严格隔离，仅包含【{esc(scope_label)}】在职人员（总编制 {metrics['total_headcount']} 人）</div>
      </div>
      <div style="padding:20px 24px;">
        {no_att_banner}
        <table style="width:100%;border-collapse:separate;border-spacing:10px 0;margin:0 -10px 16px;">
          <tr>
            <td style="width:25%;background:#ecfeff;border:1px solid #a5f3fc;border-radius:6px;padding:12px;text-align:center;">
              <div style="font-size:24px;font-weight:700;color:#0891b2;">{metrics['attended_count']}</div>
              <div style="font-size:12px;color:#475569;margin-top:4px;">出勤人数 / {metrics['total_headcount']}人</div>
            </td>
            <td style="width:25%;background:#eff6ff;border:1px solid #bfdbfe;border-radius:6px;padding:12px;text-align:center;">
              <div style="font-size:24px;font-weight:700;color:#2563eb;">{metrics['attendance_rate']}%</div>
              <div style="font-size:12px;color:#475569;margin-top:4px;">出勤率</div>
            </td>
            <td style="width:25%;background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:12px;text-align:center;">
              <div style="font-size:24px;font-weight:700;color:#d97706;">{metrics['leave_count']}</div>
              <div style="font-size:12px;color:#475569;margin-top:4px;">请假人数</div>
            </td>
            <td style="width:25%;background:#fef2f2;border:1px solid #fecaca;border-radius:6px;padding:12px;text-align:center;">
              <div style="font-size:24px;font-weight:700;color:#dc2626;">{metrics['focus_count']}</div>
              <div style="font-size:12px;color:#475569;margin-top:4px;">特别关注人数</div>
            </td>
          </tr>
        </table>
        {ws_breakdown_html}
        <h3 style="margin:20px 0 10px;font-size:15px;color:#1f2937;">请假人员明细（{metrics['leave_count']}人）</h3>
        {leave_section}
        <h3 style="margin:20px 0 10px;font-size:15px;color:#1f2937;">特别关注人员明细（{metrics['focus_count']}人：加班超限/临近、健康证异常、技能过期）</h3>
        {focus_section}
        <div style="margin-top:24px;padding-top:12px;border-top:1px solid #e5e7eb;font-size:12px;color:#9ca3af;">
          本邮件由智能生产调度平台于每日 09:00 自动推送（统计前一日出勤数据）。车间与事业部数据严格独立发送，请勿跨范围转发敏感信息。
        </div>
      </div>
    </div>
    """


def build_independent_daily_email_jobs(db: Session, report_date: date) -> List[dict]:
    """
    构建当日所有严格隔离的独立出勤日报邮件任务列表：
      - 车间级：每个正式车间独立 1 份数据，收件人为该车间的 直属主管 + 直属经理（任一级为空跳过，同人去重），绝不跨车间混发。
      - 事业部级：每个事业部（prod_dept_name）独立 1 份数据，严格按员工归属事业部切分，收件人为该事业部对应的部门负责人，绝不跨事业部混发。
    """
    report_date_str = report_date.isoformat()
    active_emps = db.query(BaseEmployee).filter(BaseEmployee.status == "在职").all()
    emp_by_id = {e.employee_id: e for e in active_emps}
    formal_workshops = (
        db.query(BaseWorkshop)
        .filter(BaseWorkshop.is_active == True)
        .order_by(BaseWorkshop.workshop_code.asc())
        .all()
    )

    jobs: List[dict] = []

    # 1. 车间维度独立任务（直属主管 + 直属经理均发送，为空跳过）
    for ws in formal_workshops:
        wcode = ws.workshop_code
        ws_emps = [
            e for e in active_emps
            if e.workshop_code and wcode in [t.strip() for t in str(e.workshop_code).split(",") if t.strip()]
        ]
        metrics = compute_attendance_and_focus_metrics(db, ws_emps, report_date)
        subject = f"【车间出勤日报】{wcode} {report_date_str} 出勤与特别关注汇总（出勤率 {metrics['attendance_rate']}%）"
        html_body = _render_daily_report_html(
            scope_label=wcode,
            scope_type="WORKSHOP",
            report_date_str=report_date_str,
            metrics=metrics,
        )

        # 收集该车间的直属主管 + 直属经理（为空跳过，同人去重）
        recipients = []
        seen_ids = set()
        for role_label, pid, pname in [
            ("直属主管", ws.supervisor_id, ws.supervisor_name),
            ("直属经理", ws.manager_id, ws.manager_name),
        ]:
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            person = emp_by_id.get(pid) or db.query(BaseEmployee).filter(BaseEmployee.employee_id == pid).first()
            email_addr = (person.email or "").strip() if person else ""
            recipients.append(
                {
                    "employee_id": pid,
                    "name": (person.name if person else pname) or pid,
                    "role_label": role_label,
                    "email": email_addr,
                }
            )

        jobs.append(
            {
                "report_date": report_date_str,
                "scope_type": "WORKSHOP",
                "scope_key": wcode,
                "subject": subject,
                "html_body": html_body,
                "recipients": recipients,
                "summary": {
                    "total_headcount": metrics["total_headcount"],
                    "attended_count": metrics["attended_count"],
                    "attendance_rate": metrics["attendance_rate"],
                    "leave_count": metrics["leave_count"],
                    "focus_count": metrics["focus_count"],
                    "employee_ids_count": len(ws_emps),
                },
                "employee_ids": [e.employee_id for e in ws_emps],
            }
        )

    # 2. 事业部维度独立任务（严格按 prod_dept_name 切分，不混发其它事业部）
    bu_to_emps: Dict[str, List[BaseEmployee]] = defaultdict(list)
    for e in active_emps:
        if e.workshop_code and e.prod_dept_name:
            bu_to_emps[e.prod_dept_name.strip()].append(e)

    ws_by_code = {w.workshop_code: w for w in formal_workshops}
    for bu_name in sorted(bu_to_emps.keys()):
        bu_emps = bu_to_emps[bu_name]
        metrics = compute_attendance_and_focus_metrics(db, bu_emps, report_date)

        # 本事业部下各车间分项汇总（严格只含本事业部员工）
        ws_groups: Dict[str, List[BaseEmployee]] = defaultdict(list)
        dept_head_candidates = []
        seen_dh = set()
        for e in bu_emps:
            wcode = (e.workshop_code or "").split(",")[0].strip()
            if wcode:
                ws_groups[wcode].append(e)
                ws_obj = ws_by_code.get(wcode)
                if ws_obj and ws_obj.dept_head_id and ws_obj.dept_head_id not in seen_dh:
                    seen_dh.add(ws_obj.dept_head_id)
                    dept_head_candidates.append((ws_obj.dept_head_id, ws_obj.dept_head_name))

        ws_breakdown = []
        for wcode in sorted(ws_groups.keys()):
            sub_m = compute_attendance_and_focus_metrics(db, ws_groups[wcode], report_date)
            ws_breakdown.append(
                {
                    "workshop_code": wcode,
                    "total_headcount": sub_m["total_headcount"],
                    "attended_count": sub_m["attended_count"],
                    "attendance_rate": sub_m["attendance_rate"],
                    "leave_count": sub_m["leave_count"],
                    "focus_count": sub_m["focus_count"],
                }
            )

        recipients = []
        for dh_id, dh_name in dept_head_candidates:
            person = emp_by_id.get(dh_id) or db.query(BaseEmployee).filter(BaseEmployee.employee_id == dh_id).first()
            email_addr = (person.email or "").strip() if person else ""
            recipients.append(
                {
                    "employee_id": dh_id,
                    "name": (person.name if person else dh_name) or dh_id,
                    "role_label": "事业部/部门负责人",
                    "email": email_addr,
                }
            )

        subject = f"【事业部出勤日报】{bu_name} {report_date_str} 出勤与特别关注汇总（出勤率 {metrics['attendance_rate']}%）"
        html_body = _render_daily_report_html(
            scope_label=bu_name,
            scope_type="BUSINESS_UNIT",
            report_date_str=report_date_str,
            metrics=metrics,
            workshop_breakdown=ws_breakdown,
        )
        jobs.append(
            {
                "report_date": report_date_str,
                "scope_type": "BUSINESS_UNIT",
                "scope_key": bu_name,
                "subject": subject,
                "html_body": html_body,
                "recipients": recipients,
                "summary": {
                    "total_headcount": metrics["total_headcount"],
                    "attended_count": metrics["attended_count"],
                    "attendance_rate": metrics["attendance_rate"],
                    "leave_count": metrics["leave_count"],
                    "focus_count": metrics["focus_count"],
                    "workshops_count": len(ws_breakdown),
                },
                "employee_ids": [e.employee_id for e in bu_emps],
            }
        )

    return jobs


def send_smtp_html_email(cfg: dict, to_email: str, subject: str, html_body: str):
    """通过 SMTP 发送单封 HTML 邮件"""
    host = (cfg.get("EMAIL_SMTP_HOST") or "").strip()
    if not host:
        raise ValueError("尚未配置 SMTP 服务器地址（EMAIL_SMTP_HOST）")
    port = int(cfg.get("EMAIL_SMTP_PORT") or 465)
    use_ssl = str(cfg.get("EMAIL_SMTP_USE_SSL", "true")).lower() == "true"
    use_tls = str(cfg.get("EMAIL_SMTP_USE_TLS", "false")).lower() == "true"
    username = (cfg.get("EMAIL_SMTP_USERNAME") or "").strip()
    password = cfg.get("EMAIL_SMTP_PASSWORD") or ""
    sender_name = (cfg.get("EMAIL_SENDER_NAME") or "智能生产调度平台").strip()
    sender_addr = (cfg.get("EMAIL_SENDER_ADDRESS") or username).strip()
    if not sender_addr:
        raise ValueError("尚未配置发件人邮箱地址（EMAIL_SENDER_ADDRESS）")

    msg = MIMEMultipart("alternative")
    msg["From"] = formataddr((str(Header(sender_name, "utf-8")), sender_addr))
    msg["To"] = to_email
    msg["Subject"] = Header(subject, "utf-8")
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    if use_ssl:
        server = smtplib.SMTP_SSL(host, port, timeout=15)
    else:
        server = smtplib.SMTP(host, port, timeout=15)
    try:
        if not use_ssl and use_tls:
            server.starttls()
        if username:
            server.login(username, password)
        server.sendmail(sender_addr, [to_email], msg.as_string())
    finally:
        try:
            server.quit()
        except Exception:
            pass


def dispatch_daily_attendance_emails(
    report_date: Optional[date] = None,
    trigger_type: str = "SCHEDULED",
    scope_type_filter: Optional[str] = None,
    scope_key_filter: Optional[str] = None,
    force_resend: bool = False,
) -> dict:
    """
    执行前一天（默认 T-1）出勤日报独立邮件推送（支持幂等防重与手工单发/重发）。
    """
    ensure_email_report_tables()
    target_d = report_date or (date.today() - timedelta(days=1))
    db = SessionLocal()
    try:
        cfg = get_email_config_dict(db, mask_password=False)
        jobs = build_independent_daily_email_jobs(db, target_d)

        sent_count = 0
        skipped_count = 0
        failed_count = 0
        details = []

        for job in jobs:
            if scope_type_filter and job["scope_type"] != scope_type_filter:
                continue
            if scope_key_filter and job["scope_key"] != scope_key_filter:
                continue

            for rec in job["recipients"]:
                email_addr = (rec.get("email") or "").strip()
                if not email_addr:
                    skipped_count += 1
                    db.add(
                        SysEmailSendLog(
                            report_date=job["report_date"],
                            scope_type=job["scope_type"],
                            scope_key=job["scope_key"],
                            recipient_id=rec.get("employee_id"),
                            recipient_name=rec.get("name"),
                            recipient_email="(无邮箱)",
                            subject=job["subject"],
                            summary_json=job["summary"],
                            status="SKIPPED",
                            error_msg="员工档案中未配置企业邮箱",
                            trigger_type=trigger_type,
                        )
                    )
                    details.append({"scope": job["scope_key"], "recipient": rec.get("name"), "status": "SKIPPED", "reason": "无邮箱"})
                    continue

                if not force_resend:
                    already_sent = (
                        db.query(SysEmailSendLog)
                        .filter(
                            SysEmailSendLog.report_date == job["report_date"],
                            SysEmailSendLog.scope_type == job["scope_type"],
                            SysEmailSendLog.scope_key == job["scope_key"],
                            SysEmailSendLog.recipient_email == email_addr,
                            SysEmailSendLog.status == "SENT",
                        )
                        .first()
                    )
                    if already_sent:
                        skipped_count += 1
                        details.append({"scope": job["scope_key"], "recipient": rec.get("name"), "email": email_addr, "status": "SKIPPED", "reason": "今日已发送"})
                        continue

                try:
                    send_smtp_html_email(cfg, email_addr, job["subject"], job["html_body"])
                    sent_count += 1
                    db.add(
                        SysEmailSendLog(
                            report_date=job["report_date"],
                            scope_type=job["scope_type"],
                            scope_key=job["scope_key"],
                            recipient_id=rec.get("employee_id"),
                            recipient_name=rec.get("name"),
                            recipient_email=email_addr,
                            subject=job["subject"],
                            summary_json=job["summary"],
                            status="SENT",
                            error_msg=None,
                            trigger_type=trigger_type,
                        )
                    )
                    details.append({"scope": job["scope_key"], "recipient": rec.get("name"), "email": email_addr, "status": "SENT"})
                except Exception as e:
                    failed_count += 1
                    err_str = str(e)
                    db.add(
                        SysEmailSendLog(
                            report_date=job["report_date"],
                            scope_type=job["scope_type"],
                            scope_key=job["scope_key"],
                            recipient_id=rec.get("employee_id"),
                            recipient_name=rec.get("name"),
                            recipient_email=email_addr,
                            subject=job["subject"],
                            summary_json=job["summary"],
                            status="FAILED",
                            error_msg=err_str[:500],
                            trigger_type=trigger_type,
                        )
                    )
                    details.append({"scope": job["scope_key"], "recipient": rec.get("name"), "email": email_addr, "status": "FAILED", "reason": err_str})

        summary_str = f"{target_d.isoformat()} 发送完成：成功 {sent_count}，跳过 {skipped_count}，失败 {failed_count}"
        for k, v in [
            ("EMAIL_LAST_RUN_TIME", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            ("EMAIL_LAST_RUN_SUMMARY", summary_str),
        ]:
            row = db.query(SysConfig).filter(SysConfig.config_key == k).first()
            if row:
                row.config_value = v
            else:
                db.add(SysConfig(config_key=k, config_value=v, description="出勤日报邮件运行状态"))

        db.commit()
        return {
            "report_date": target_d.isoformat(),
            "sent": sent_count,
            "skipped": skipped_count,
            "failed": failed_count,
            "summary": summary_str,
            "details": details,
        }
    finally:
        db.close()


def _parse_hhmm(time_str: str) -> Tuple[int, int]:
    try:
        parts = str(time_str or "09:00").strip().split(":")
        return max(0, min(23, int(parts[0]))), max(0, min(59, int(parts[1]))) if len(parts) > 1 else 0
    except Exception:
        return 9, 0


def scheduled_daily_email_job():
    logger.info("触发每日出勤日报独立邮件推送任务...")
    try:
        res = dispatch_daily_attendance_emails(trigger_type="SCHEDULED")
        logger.info(f"每日出勤日报推送结果: {res['summary']}")
    except Exception as e:
        logger.error(f"每日出勤日报推送异常: {e}")


def init_attendance_email_scheduler():
    """初始化每日 09:00 出勤日报推送调度器"""
    if email_report_scheduler.running:
        return
    db = SessionLocal()
    try:
        cfg = get_email_config_dict(db, mask_password=False)
        enabled = cfg.get("EMAIL_REPORT_ENABLED", "false").lower() == "true"
        send_time = cfg.get("EMAIL_REPORT_SEND_TIME", "09:00")
        hh, mm = _parse_hhmm(send_time)
        email_report_scheduler.add_job(
            scheduled_daily_email_job,
            trigger=CronTrigger(hour=hh, minute=mm, second=0, timezone="Asia/Shanghai"),
            id="daily_attendance_email_job",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        email_report_scheduler.start()
        if not enabled:
            email_report_scheduler.pause_job("daily_attendance_email_job")
            logger.info("每日出勤日报邮件调度器已就绪 (状态: 未启用，待配置SMTP后开启)")
        else:
            logger.info(f"每日出勤日报邮件调度器已启动 (每天 {hh:02d}:{mm:02d} 推送 T-1 出勤汇总)")
    except Exception as e:
        logger.error(f"初始化出勤日报邮件调度器异常: {e}")
    finally:
        db.close()


def update_email_scheduler(enabled: bool, send_time: str = "09:00"):
    if not email_report_scheduler.running:
        init_attendance_email_scheduler()
    hh, mm = _parse_hhmm(send_time)
    if email_report_scheduler.get_job("daily_attendance_email_job"):
        email_report_scheduler.reschedule_job(
            "daily_attendance_email_job",
            trigger=CronTrigger(hour=hh, minute=mm, second=0, timezone="Asia/Shanghai"),
        )
        if enabled:
            email_report_scheduler.resume_job("daily_attendance_email_job")
        else:
            email_report_scheduler.pause_job("daily_attendance_email_job")
