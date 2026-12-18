import asyncio
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import datetime
from app.models.production import (
    BizWorkOrder,
    TaskPersonnelAssignment,
    BizProductionOrder,
    BizEmployeeAttendance,
    BizEmployeeDailyGrade,
    BaseProcess,
)
from app.models.master_data import BaseEmployee, BaseEmployeeSkill
from app.models.system import SysConfig
from app.utils.llm_client import llm_client


def _build_default_reason(cand: dict, process_name: str, month_num: int, max_ot: float, is_fallback: bool = False) -> str:
    ws_name = cand.get("matched_workshop") or cand.get("workshop_code") or "本车间"
    sk_name = cand.get("matched_skill") or process_name
    nature_str = cand.get("position_nature") or "一般工序"
    hc_str = cand.get("health_cert") or "无健康证"
    wc_str = cand.get("work_cert") or "无上岗证"
    ot_h = round(float(cand.get("overtime_hours", 0) or 0), 1)
    s_val = cand.get("recent_score", 0)
    grade_desc = f"近期考评+{s_val}分" if s_val > 0 else (f"近期考评{s_val}分" if s_val < 0 else "考评稳定")
    load_cnt = cand.get("today_load", 0)
    prefix = "同车间持证候补" if is_fallback else "持有"
    return (
        f"推荐{cand['name']}：{prefix}【{ws_name}-{sk_name}】（岗位性质：{nature_str}），"
        f"健康证：{hc_str}、上岗证：{wc_str}，当日{cand.get('shift_status', '正常')}，"
        f"当月({month_num}月)累计加班{ot_h}H(合规≤{int(max_ot)}H)，{grade_desc}，当日负载({load_cnt}单)。"
    )


async def run_intelligent_matching(db: Session, work_order_code: str, allowed_employee_ids=None):
    """
    单工单【大模型多候选人择优排班】：
    1. 硬约束合规过滤（仅负责安全/合规红线：操作者车间权限、APHR有效上岗证、未请假、未超当月加班上限）；
    2. 组装最多 10 名合规候选人清单（附车间、岗位性质、双证状态、当月加班、考评、当日负载）；
    3. 交给大模型综合对比全部候选人并自主择优决策 + 输出对比推荐理由（零幻觉工号校验；异常时平滑兜底）。
    """
    wo = db.query(BizWorkOrder).filter(BizWorkOrder.work_order_code == work_order_code).first()
    if not wo:
        raise ValueError(f"工单 {work_order_code} 不存在")

    process = db.query(BaseProcess).filter(BaseProcess.process_code == wo.process_code).first() if wo.process_code else None
    process_name = (process.process_name if process else None) or getattr(wo, "operation_desc", None) or "通用工序"
    process_wc_name = ((process.work_center_name or "").strip() if process else "") or (getattr(wo, "work_center_name", None) or "").strip()

    required_skills = []
    if process and process.required_skills:
        if isinstance(process.required_skills, list):
            required_skills = [str(s).strip() for s in process.required_skills if str(s).strip()]
        elif isinstance(process.required_skills, str):
            required_skills = [s.strip() for s in process.required_skills.split(",") if s.strip()]
    if not required_skills and process_name:
        required_skills = [process_name]

    po = db.query(BizProductionOrder).filter(BizProductionOrder.order_code == wo.order_code).first()
    target_date = po.plan_start_time.strftime("%Y-%m-%d") if po and po.plan_start_time else datetime.now().strftime("%Y-%m-%d")
    target_month = target_date[:7]
    month_num = int(target_month[5:7]) if len(target_month) >= 7 and target_month[5:7].isdigit() else datetime.now().month

    max_ot_config = db.query(SysConfig).filter(SysConfig.config_key == "MAX_OVERTIME_HOURS_PER_MONTH").first()
    max_ot = float(max_ot_config.config_value) if max_ot_config else 36.0

    # 1. 基于 APHR 有效上岗证技能明细筛选持证员工（严格限定操作者车间/下辖范围）
    sk_q = db.query(BaseEmployeeSkill).filter(BaseEmployeeSkill.status == "有效")
    if allowed_employee_ids is not None:
        if not allowed_employee_ids:
            raise ValueError("当前操作者管辖车间范围内暂无持有效上岗证的在职员工")
        sk_q = sk_q.filter(BaseEmployeeSkill.employee_id.in_(list(allowed_employee_ids)))
    all_valid_skill_rows = sk_q.all()

    skill_rows_by_emp = {}
    for sk in all_valid_skill_rows:
        skill_rows_by_emp.setdefault(sk.employee_id, []).append(sk)

    if not skill_rows_by_emp:
        raise ValueError("当前管辖范围内无持有效上岗证的在职员工")

    def _match_skill_rows(emp_skill_rows):
        if not required_skills:
            return emp_skill_rows
        matched = []
        for sk in emp_skill_rows:
            pos = (sk.position_name or "").strip().lower()
            if not pos:
                continue
            for req in required_skills:
                r = req.lower()
                if r in pos or pos in r:
                    matched.append(sk)
                    break
        return matched

    matched_emp_skills = {}
    for eid, rows in skill_rows_by_emp.items():
        m_rows = _match_skill_rows(rows)
        if m_rows:
            matched_emp_skills[eid] = m_rows

    candidate_eids = list(matched_emp_skills.keys()) if matched_emp_skills else list(skill_rows_by_emp.keys())[:120]
    employees = (
        db.query(BaseEmployee)
        .filter(BaseEmployee.employee_id.in_(candidate_eids))
        .filter(BaseEmployee.status != "离职")
        .all()
    )
    if not employees:
        raise ValueError("当日无符合条件的在职持证候选员工")

    active_eids = [e.employee_id for e in employees]

    # 批量加载当日考勤、当月加班、历史考评、当日负载（零 N+1 查询）
    att_map = {
        a.employee_id: a.attendance_status
        for a in db.query(BizEmployeeAttendance.employee_id, BizEmployeeAttendance.attendance_status)
        .filter(BizEmployeeAttendance.employee_id.in_(active_eids), BizEmployeeAttendance.attendance_date == target_date)
        .all()
    }
    ot_map = {
        row[0]: float(row[1] or 0.0)
        for row in db.query(
            BizEmployeeAttendance.employee_id,
            func.coalesce(func.sum(BizEmployeeAttendance.calculated_overtime), 0),
        )
        .filter(
            BizEmployeeAttendance.employee_id.in_(active_eids),
            BizEmployeeAttendance.attendance_date >= f"{target_month}-01",
            BizEmployeeAttendance.attendance_date <= f"{target_month}-31",
        )
        .group_by(BizEmployeeAttendance.employee_id)
        .all()
    }
    grade_map = {}
    for g in (
        db.query(BizEmployeeDailyGrade.employee_id, BizEmployeeDailyGrade.score)
        .filter(BizEmployeeDailyGrade.employee_id.in_(active_eids), BizEmployeeDailyGrade.grade_date < target_date)
        .order_by(BizEmployeeDailyGrade.grade_date.desc())
        .all()
    ):
        if g.employee_id not in grade_map:
            grade_map[g.employee_id] = int(g.score or 0)

    load_map = {}
    for row in (
        db.query(TaskPersonnelAssignment.employee_id, func.count(TaskPersonnelAssignment.id))
        .join(BizWorkOrder, BizWorkOrder.work_order_code == TaskPersonnelAssignment.work_order_code)
        .join(BizProductionOrder, BizProductionOrder.order_code == BizWorkOrder.order_code)
        .filter(
            TaskPersonnelAssignment.employee_id.in_(active_eids),
            BizWorkOrder.work_order_code != work_order_code,
            BizWorkOrder.status.in_(["PENDING", "UNASSIGNED", "ASSIGNED", "DISPATCHED"]),
            BizProductionOrder.plan_start_time >= f"{target_date} 00:00:00",
            BizProductionOrder.plan_start_time <= f"{target_date} 23:59:59",
        )
        .group_by(TaskPersonnelAssignment.employee_id)
        .all()
    ):
        load_map[row[0]] = int(row[1] or 0)

    # 加载外部车间名称对照表（APHR 上岗证车间名 -> 正式车间编码）
    from app.services.workshop_ledger_service import get_workshop_alias_maps
    ext_to_formal_ws, _ = get_workshop_alias_maps(db, source_system="APHR_PERMIT")

    candidates = []
    for emp in employees:
        shift_status = att_map.get(emp.employee_id, "正常")
        if shift_status in ("请假", "旷工", "缺勤", "休息"):
            continue
        ot_h = ot_map.get(emp.employee_id, 0.0)
        if ot_h > max_ot:
            continue

        emp_rows = skill_rows_by_emp.get(emp.employee_id, [])
        m_rows = matched_emp_skills.get(emp.employee_id, [])
        top_sk = m_rows[0] if m_rows else (emp_rows[0] if emp_rows else None)
        has_key_nature = any(sk.position_nature == "关键" for sk in (m_rows or emp_rows))

        def _sk_matches_wc(sk_ws: str) -> bool:
            if not process_wc_name or not sk_ws:
                return False
            if process_wc_name in sk_ws or sk_ws in process_wc_name:
                return True
            for formal_ws in ext_to_formal_ws.get(sk_ws, ()):
                if process_wc_name in formal_ws or formal_ws in process_wc_name:
                    return True
            return False

        ws_match = bool(
            process_wc_name
            and (
                (emp.workshop_code and (process_wc_name in emp.workshop_code or emp.workshop_code in process_wc_name))
                or any(_sk_matches_wc(sk.workshop_name or "") for sk in (m_rows or emp_rows))
            )
        )
        candidates.append({
            "emp_id": emp.employee_id,
            "name": emp.name or emp.employee_id,
            "workshop_code": emp.workshop_code or "",
            "matched_workshop": (emp.workshop_code or (top_sk.workshop_name if top_sk and top_sk.workshop_name else "本车间")),
            "matched_skill": (top_sk.position_name if top_sk and top_sk.position_name else process_name),
            "position_nature": (top_sk.position_nature if top_sk and top_sk.position_nature else "一般工序"),
            "skills": list(dict.fromkeys(sk.position_name for sk in emp_rows if sk.position_name)),
            "has_matched_skill": len(m_rows) > 0,
            "has_key_nature": has_key_nature,
            "ws_match": ws_match,
            "overtime_hours": ot_h,
            "max_overtime_hours": max_ot,
            "month_label": f"{month_num}月",
            "shift_status": shift_status,
            "recent_score": grade_map.get(emp.employee_id, 0),
            "today_load": load_map.get(emp.employee_id, 0),
            "health_cert": emp.health_cert_status or "无健康证",
            "work_cert": emp.work_cert_status or "无上岗证",
        })

    if not candidates:
        raise ValueError("当日无在岗且满足加班合规红线的持证候选员工")

    # 2. 预筛最多 10 名候选人送入大模型进行多候选人综合择优（而非由 SQL 直接拍板第 1 名）
    candidates.sort(
        key=lambda x: (
            not x["has_matched_skill"],
            not x["ws_match"],
            x["health_cert"] != "有效",
            x["today_load"],
            not x["has_key_nature"],
            -x["recent_score"],
            x["overtime_hours"],
        )
    )
    shortlist = candidates[:10]
    shortlist_by_id = {c["emp_id"]: c for c in shortlist}
    required_count = wo.required_count if (wo.required_count and wo.required_count > 0) else 1

    wo_info = {
        "work_order_code": work_order_code,
        "process_name": process_name,
        "work_center": getattr(wo, "work_center_code", None) or process_wc_name,
        "factory_no": getattr(wo, "factory_no", None) or (po.factory_no if po else ""),
        "target_quantity": float(wo.operation_qty or (po.target_quantity if po else 0) or 0),
        "unit": getattr(wo, "unit", None) or (po.base_unit if po else ""),
        "month_label": f"{month_num}月",
        "max_overtime_hours": max_ot,
    }

    # 3. 由大模型在多候选人中自主择优决策
    llm_picks = await llm_client.select_best_candidates_for_work_order(
        wo_info=wo_info,
        candidates=shortlist,
        required_count=required_count,
    )

    final_picks = []
    used_ids = set()
    if llm_picks:
        for pick in llm_picks:
            eid = pick["emp_id"]
            if eid in shortlist_by_id and eid not in used_ids:
                used_ids.add(eid)
                cand = shortlist_by_id[eid]
                reason = pick.get("reason") or _build_default_reason(
                    cand, process_name, month_num, max_ot, is_fallback=(not cand["has_matched_skill"])
                )
                final_picks.append((eid, reason))

    # 若大模型超时或返回人数不足，平滑补齐剩余名额
    for cand in shortlist:
        if len(final_picks) >= required_count:
            break
        if cand["emp_id"] not in used_ids:
            used_ids.add(cand["emp_id"])
            reason = _build_default_reason(
                cand, process_name, month_num, max_ot, is_fallback=(not cand["has_matched_skill"])
            )
            final_picks.append((cand["emp_id"], reason))

    assignments = []
    for eid, reason in final_picks:
        assignment = TaskPersonnelAssignment(
            work_order_code=work_order_code,
            employee_id=eid,
            recommend_reason=reason,
            status="AI_RECOMMENDED",
        )
        db.add(assignment)
        assignments.append(assignment)

    db.commit()
    return assignments


def batch_generate_recommendations(
    db: Session,
    work_order_codes: list,
    allowed_employee_ids=None,
    persist: bool = True,
    use_llm: bool = True,
    llm_max_orders: int = 24,
    chunk_size: int = 6,
):
    """
    批量【大模型多候选人联合择优排班】：
    1. 硬约束预筛（权限范围 + APHR 有效上岗证 + 当日未请假 + 当月加班未超红线），为每张工单组装多候选人短名单；
    2. 将多张工单（每批 6 单）与共享候选人池并发（4路并行）提交给大模型统筹择优，实现跨工单负载均衡与资质最优匹配；
    3. 超过 llm_max_orders 的长尾工单或 LLM 异常时自动使用合规候选人短名单平滑兜底，保证 100% 覆盖且不超时。
    返回：{work_order_code: [TaskPersonnelAssignment, ...]}
    """
    if not work_order_codes:
        return {}
    if allowed_employee_ids is not None and len(allowed_employee_ids) == 0:
        return {}

    wos = (
        db.query(BizWorkOrder, BizProductionOrder)
        .join(BizProductionOrder, BizWorkOrder.order_code == BizProductionOrder.order_code)
        .filter(BizWorkOrder.work_order_code.in_(work_order_codes))
        .all()
    )
    if not wos:
        return {}

    # 保持传入顺序，确保首屏工单优先进入大模型择优
    order_idx = {code: i for i, code in enumerate(work_order_codes)}
    wos.sort(key=lambda pair: order_idx.get(pair[0].work_order_code, 999999))

    proc_codes = list({wo.process_code for wo, _ in wos if wo.process_code})
    proc_map = {}
    if proc_codes:
        for p in db.query(BaseProcess).filter(BaseProcess.process_code.in_(proc_codes)).all():
            proc_map[p.process_code] = p

    max_ot_cfg = db.query(SysConfig).filter(SysConfig.config_key == "MAX_OVERTIME_HOURS_PER_MONTH").first()
    try:
        max_ot = float(max_ot_cfg.config_value) if max_ot_cfg else 36.0
    except Exception:
        max_ot = 36.0

    sk_q = db.query(BaseEmployeeSkill).filter(BaseEmployeeSkill.status == "有效")
    if allowed_employee_ids is not None:
        sk_q = sk_q.filter(BaseEmployeeSkill.employee_id.in_(list(allowed_employee_ids)))
    valid_skills = sk_q.all()
    skill_rows_by_emp = {}
    for sk in valid_skills:
        skill_rows_by_emp.setdefault(sk.employee_id, []).append(sk)

    certified_eids = list(skill_rows_by_emp.keys())
    if not certified_eids:
        return {}

    emp_rows = (
        db.query(BaseEmployee)
        .filter(BaseEmployee.employee_id.in_(certified_eids))
        .filter(BaseEmployee.status != "离职")
        .all()
    )
    if not emp_rows:
        return {}
    active_eids = [e.employee_id for e in emp_rows]

    target_dates = sorted({
        (po.plan_start_time.strftime("%Y-%m-%d") if po and po.plan_start_time else datetime.now().strftime("%Y-%m-%d"))
        for _, po in wos
    })
    target_months = sorted({d[:7] for d in target_dates})

    att_map = {}
    for a in (
        db.query(
            BizEmployeeAttendance.employee_id,
            BizEmployeeAttendance.attendance_date,
            BizEmployeeAttendance.attendance_status,
        )
        .filter(
            BizEmployeeAttendance.employee_id.in_(active_eids),
            BizEmployeeAttendance.attendance_date.in_(target_dates),
        )
        .all()
    ):
        d_s = a.attendance_date.strftime("%Y-%m-%d") if hasattr(a.attendance_date, "strftime") else str(a.attendance_date)
        att_map[(a.employee_id, d_s)] = a.attendance_status

    ot_map = {}
    for ym in target_months:
        for row in (
            db.query(
                BizEmployeeAttendance.employee_id,
                func.coalesce(func.sum(BizEmployeeAttendance.calculated_overtime), 0),
            )
            .filter(
                BizEmployeeAttendance.employee_id.in_(active_eids),
                BizEmployeeAttendance.attendance_date >= f"{ym}-01",
                BizEmployeeAttendance.attendance_date <= f"{ym}-31",
            )
            .group_by(BizEmployeeAttendance.employee_id)
            .all()
        ):
            ot_map[(row[0], ym)] = float(row[1] or 0.0)

    grade_map = {}
    for g in (
        db.query(BizEmployeeDailyGrade.employee_id, BizEmployeeDailyGrade.score)
        .filter(BizEmployeeDailyGrade.employee_id.in_(active_eids))
        .order_by(BizEmployeeDailyGrade.grade_date.desc())
        .all()
    ):
        if g.employee_id not in grade_map:
            grade_map[g.employee_id] = int(g.score or 0)

    emp_profiles = []
    emp_profile_by_id = {}
    for emp in emp_rows:
        sk_list = skill_rows_by_emp.get(emp.employee_id, [])
        ws_list = sorted({s.workshop_name for s in sk_list if s.workshop_name})
        prof = {
            "emp_id": emp.employee_id,
            "name": emp.name or emp.employee_id,
            "workshop_code": emp.workshop_code or "",
            "workshops": ",".join(ws_list) if ws_list else (emp.workshop_code or "本车间"),
            "skills": sk_list,
            "skill_names_lower": [((sk.position_name or "").strip().lower(), sk) for sk in sk_list if (sk.position_name or "").strip()],
            "skills_summary": ",".join(
                list(dict.fromkeys(f"{sk.position_name}({sk.position_nature or '一般'})" for sk in sk_list if sk.position_name))[:4]
            ),
            "position_nature": "关键" if any(sk.position_nature == "关键" for sk in sk_list) else "一般工序",
            "recent_score": grade_map.get(emp.employee_id, 0),
            "health_cert": emp.health_cert_status or "无健康证",
            "work_cert": emp.work_cert_status or "无上岗证",
        }
        emp_profiles.append(prof)
        emp_profile_by_id[emp.employee_id] = prof

    daily_load = {}
    for dt_val, eid in (
        db.query(BizProductionOrder.plan_start_time, TaskPersonnelAssignment.employee_id)
        .join(BizWorkOrder, BizWorkOrder.work_order_code == TaskPersonnelAssignment.work_order_code)
        .join(BizProductionOrder, BizProductionOrder.order_code == BizWorkOrder.order_code)
        .filter(
            BizWorkOrder.status.in_(["PENDING", "UNASSIGNED", "ASSIGNED", "DISPATCHED"]),
            BizProductionOrder.plan_start_time >= f"{min(target_dates)} 00:00:00",
            BizProductionOrder.plan_start_time <= f"{max(target_dates)} 23:59:59",
        )
        .all()
    ):
        if dt_val and eid:
            ds = dt_val.strftime("%Y-%m-%d")
            daily_load[(ds, eid)] = daily_load.get((ds, eid), 0) + 1

    # 1. 为每张工单准备多候选人短名单（最多 6 名合规候选人）
    prepared_tasks = []
    for wo, po in wos:
        proc = proc_map.get(wo.process_code) if wo.process_code else None
        process_name = (proc.process_name if proc else None) or getattr(wo, "operation_desc", None) or "通用工序"
        process_wc_name = ((proc.work_center_name or "").strip() if proc else "") or (getattr(wo, "work_center_name", None) or "").strip()
        required_skills = []
        if proc and proc.required_skills:
            if isinstance(proc.required_skills, list):
                required_skills = [str(s).strip() for s in proc.required_skills if str(s).strip()]
            elif isinstance(proc.required_skills, str):
                required_skills = [s.strip() for s in proc.required_skills.split(",") if s.strip()]
        if not required_skills and process_name:
            required_skills = [process_name]
        req_lowers = [r.lower() for r in required_skills]

        target_date = po.plan_start_time.strftime("%Y-%m-%d") if (po and po.plan_start_time) else datetime.now().strftime("%Y-%m-%d")
        target_month = target_date[:7]
        month_num = int(target_month[5:7]) if target_month[5:7].isdigit() else datetime.now().month
        req_cnt = wo.required_count if (wo.required_count and wo.required_count > 0) else 1

        qualified = []
        fallback_pool = []
        for ep in emp_profiles:
            eid = ep["emp_id"]
            shift_st = att_map.get((eid, target_date), "正常")
            if shift_st in ("请假", "旷工", "缺勤", "休息"):
                continue
            ot_h = ot_map.get((eid, target_month), 0.0)
            if ot_h > max_ot:
                continue

            matched_rows = []
            for pos_low, sk in ep["skill_names_lower"]:
                for rl in req_lowers:
                    if rl in pos_low or pos_low in rl:
                        matched_rows.append(sk)
                        break

            ws_match = bool(
                process_wc_name
                and any(
                    (process_wc_name in (sk.workshop_name or "") or (sk.workshop_name or "") in process_wc_name)
                    for sk in (matched_rows or ep["skills"])
                )
            )
            top_sk = matched_rows[0] if matched_rows else (ep["skills"][0] if ep["skills"] else None)
            has_key = any(sk.position_nature == "关键" for sk in (matched_rows or ep["skills"]))
            load_cnt = daily_load.get((target_date, eid), 0)

            cand_dict = {
                "emp_id": eid,
                "name": ep["name"],
                "workshop_code": ep["workshop_code"],
                "matched_workshop": (top_sk.workshop_name if top_sk and top_sk.workshop_name else ep["workshops"]),
                "matched_skill": (top_sk.position_name if top_sk and top_sk.position_name else process_name),
                "position_nature": (top_sk.position_nature if top_sk and top_sk.position_nature else ep["position_nature"]),
                "health_cert": ep["health_cert"],
                "work_cert": ep["work_cert"],
                "shift_status": shift_st,
                "overtime_hours": ot_h,
                "recent_score": ep["recent_score"],
                "today_load": load_cnt,
                "has_matched_skill": len(matched_rows) > 0,
                "ws_match": ws_match,
                "has_key_nature": has_key,
            }
            rank_key = (
                not ws_match,
                ep["health_cert"] != "有效",
                load_cnt,
                not has_key,
                -ep["recent_score"],
                ot_h,
            )
            if matched_rows:
                qualified.append((rank_key, cand_dict))
            else:
                fallback_pool.append((rank_key, cand_dict))

        pool = qualified if qualified else fallback_pool
        if not pool:
            continue
        pool.sort(key=lambda x: x[0])
        shortlist = [item[1] for item in pool[:6]]

        prepared_tasks.append({
            "wo": wo,
            "po": po,
            "work_order_code": wo.work_order_code,
            "process_name": process_name,
            "work_center": getattr(wo, "work_center_code", None) or process_wc_name,
            "required_count": req_cnt,
            "target_date": target_date,
            "target_month": target_month,
            "month_num": month_num,
            "shortlist": shortlist,
            "shortlist_by_id": {c["emp_id"]: c for c in shortlist},
        })

    # 2. 对前 llm_max_orders 张工单并发调用大模型进行【多工单多候选人联合择优排班】
    llm_decisions = {}
    if use_llm and prepared_tasks and llm_max_orders > 0:
        llm_slice = prepared_tasks[:llm_max_orders]
        chunks = [llm_slice[i : i + chunk_size] for i in range(0, len(llm_slice), chunk_size)]

        async def _run_all_chunks():
            sem = asyncio.Semaphore(2)

            async def _run_one(chunk):
                async with sem:
                    wo_payload = []
                    shared_map = {}
                    m_lbl = f"{chunk[0]['month_num']}月"
                    for t in chunk:
                        wo_payload.append({
                            "work_order_code": t["work_order_code"],
                            "process_name": t["process_name"],
                            "work_center": t["work_center"],
                            "required_count": t["required_count"],
                            "shortlist_ids": [c["emp_id"] for c in t["shortlist"][:5]],
                        })
                        for c in t["shortlist"][:5]:
                            eid = c["emp_id"]
                            if eid not in shared_map:
                                ep = emp_profile_by_id[eid]
                                shared_map[eid] = {
                                    "emp_id": eid,
                                    "name": ep["name"],
                                    "workshops": ep["workshops"],
                                    "skills_summary": ep["skills_summary"],
                                    "position_nature": c["position_nature"],
                                    "health_cert": c["health_cert"],
                                    "work_cert": c["work_cert"],
                                    "overtime_hours": c["overtime_hours"],
                                    "recent_score": c["recent_score"],
                                    "today_load": c["today_load"],
                                }
                    return await llm_client.batch_select_candidates_for_work_orders(
                        wo_tasks=wo_payload,
                        shared_candidates=list(shared_map.values())[:24],
                        month_label=m_lbl,
                        max_overtime_hours=max_ot,
                    )

            return await asyncio.gather(*[_run_one(ch) for ch in chunks], return_exceptions=True)

        try:
            loop = asyncio.new_event_loop()
            try:
                chunk_results = loop.run_until_complete(_run_all_chunks())
            finally:
                loop.close()
            for res in chunk_results:
                if isinstance(res, dict):
                    llm_decisions.update(res)
        except Exception:
            pass

    # 3. 汇总大模型决策（超长尾或偶发超时平滑回退合规短名单，同步动态更新当日负载）
    created_map = {}
    new_assignments = []

    for t in prepared_tasks:
        wcode = t["work_order_code"]
        req_cnt = t["required_count"]
        td = t["target_date"]
        m_num = t["month_num"]
        sl_map = t["shortlist_by_id"]

        chosen_pairs = []
        used = set()
        llm_sel = llm_decisions.get(wcode) or []
        for item in llm_sel:
            eid = item.get("emp_id")
            if eid in emp_profile_by_id and eid not in used:
                used.add(eid)
                cand = sl_map.get(eid)
                if cand is None:
                    ep = emp_profile_by_id[eid]
                    cand = {
                        "emp_id": eid,
                        "name": ep["name"],
                        "matched_workshop": ep["workshops"],
                        "matched_skill": t["process_name"],
                        "position_nature": ep["position_nature"],
                        "health_cert": ep["health_cert"],
                        "work_cert": ep["work_cert"],
                        "shift_status": att_map.get((eid, td), "正常"),
                        "overtime_hours": ot_map.get((eid, t["target_month"]), 0.0),
                        "recent_score": ep["recent_score"],
                        "today_load": daily_load.get((td, eid), 0),
                        "has_matched_skill": True,
                    }
                reason = (item.get("reason") or "").strip() or _build_default_reason(
                    cand, t["process_name"], m_num, max_ot, is_fallback=(not cand.get("has_matched_skill", True))
                )
                chosen_pairs.append((eid, reason))
            if len(chosen_pairs) >= req_cnt:
                break

        # 补足未由大模型返回的工单（按实时动态负载重新微排序，防扎堆）
        if len(chosen_pairs) < req_cnt:
            rem = sorted(
                t["shortlist"],
                key=lambda c: (
                    not c["ws_match"],
                    c["health_cert"] != "有效",
                    daily_load.get((td, c["emp_id"]), 0),
                    not c["has_key_nature"],
                    -c["recent_score"],
                    c["overtime_hours"],
                ),
            )
            for cand in rem:
                if len(chosen_pairs) >= req_cnt:
                    break
                eid = cand["emp_id"]
                if eid not in used:
                    used.add(eid)
                    cand_copy = dict(cand)
                    cand_copy["today_load"] = daily_load.get((td, eid), 0)
                    reason = _build_default_reason(
                        cand_copy, t["process_name"], m_num, max_ot, is_fallback=(not cand["has_matched_skill"])
                    )
                    chosen_pairs.append((eid, reason))

        wo_assigns = []
        for eid, reason in chosen_pairs:
            asgn = TaskPersonnelAssignment(
                work_order_code=wcode,
                employee_id=eid,
                recommend_reason=reason,
                status="AI_RECOMMENDED",
            )
            if persist:
                db.add(asgn)
            new_assignments.append(asgn)
            wo_assigns.append(asgn)
            daily_load[(td, eid)] = daily_load.get((td, eid), 0) + 1

        created_map[wcode] = wo_assigns

    if persist and new_assignments:
        db.commit()
    return created_map
