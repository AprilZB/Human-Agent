from flask import Blueprint, jsonify, request
from app.core.database import SessionLocal
from app.models.production import BizProductionOrder, BizWorkOrder, TaskPersonnelAssignment, BaseProcess
from app.models.master_data import BaseEmployee, BaseEmployeeSkill
from sqlalchemy import or_
from app.services.dispatch_service import decompose_production_order
from app.services.match_service import run_intelligent_matching, batch_generate_recommendations
from app.services.dingtalk_service import batch_send_by_employee_ids
from app.services.aphr_service import resolve_operator_personnel_scope
from app.api.auth import _get_current_user_from_request
import asyncio
from datetime import datetime

production_bp = Blueprint('production', __name__)


def _get_operator_scope(db, requested_workshop=None):
    """基于当前请求 JWT Token 解析操作者所属车间及向下覆盖权限"""
    user = _get_current_user_from_request(db)
    return resolve_operator_personnel_scope(db, user=user, requested_workshop=requested_workshop)


@production_bp.route("/operator-scope", methods=["GET"])
def get_operator_scope():
    """返回当前登录操作者的可见车间列表与向下管辖范围"""
    db = SessionLocal()
    try:
        req_ws = (request.args.get("workshop_code") or "").strip()
        scope = _get_operator_scope(db, requested_workshop=req_ws)
        vis_cnt = (
            db.query(BaseEmployee).filter(BaseEmployee.status == "在职").count()
            if scope["allowed_employee_ids"] is None
            else len(scope["allowed_employee_ids"])
        )
        return jsonify({
            "role": scope["role"],
            "operator_name": scope["operator_name"],
            "operator_employee_id": scope["operator_employee_id"],
            "is_all": scope["is_all"],
            "can_view_all": scope["can_view_all"],
            "allowed_workshops": scope["allowed_workshops"],
            "active_workshop": scope["active_workshop"],
            "scope_label": scope["scope_label"],
            "visible_employee_count": vis_cnt,
        })
    finally:
        db.close()

@production_bp.route("/orders", methods=["GET"])
def get_orders():
    db = SessionLocal()
    try:
        limit = min(int(request.args.get("limit", 500)), 2000)
        orders = (
            db.query(BizProductionOrder)
            .order_by(BizProductionOrder.plan_start_time.desc(), BizProductionOrder.order_code.desc())
            .limit(limit)
            .all()
        )
        return jsonify([{
            "order_code": o.order_code,
            "factory_no": o.factory_no,
            "material_code": o.material_code,
            "target_quantity": float(o.target_quantity or 0),
            "status": o.status,
            "sap_status_codes": o.sap_status_codes,
        } for o in orders])
    finally:
        db.close()

@production_bp.route("/work-orders", methods=["GET"])
def get_work_orders():
    db = SessionLocal()
    try:
        start_date_str = (request.args.get('start_date') or '').strip()
        end_date_str = (request.args.get('end_date') or '').strip()
        date_str = (request.args.get('date') or '').strip()
        factory_no = (request.args.get('factory_no') or '').strip()
        work_center = (request.args.get('work_center') or '').strip()
        keyword = (request.args.get('keyword') or '').strip()
        limit = min(max(int(request.args.get('limit', 300)), 20), 1000)

        query = db.query(BizWorkOrder, BizProductionOrder).join(
            BizProductionOrder, BizWorkOrder.order_code == BizProductionOrder.order_code
        )

        if date_str:
            try:
                target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
                query = query.filter(
                    BizProductionOrder.plan_start_time >= datetime.combine(target_date, datetime.min.time()),
                    BizProductionOrder.plan_start_time <= datetime.combine(target_date, datetime.max.time())
                )
            except ValueError:
                pass
        else:
            if start_date_str:
                try:
                    target_start = datetime.strptime(start_date_str, '%Y-%m-%d').date()
                    query = query.filter(BizProductionOrder.plan_start_time >= datetime.combine(target_start, datetime.min.time()))
                except ValueError:
                    pass
            if end_date_str:
                try:
                    target_end = datetime.strptime(end_date_str, '%Y-%m-%d').date()
                    query = query.filter(BizProductionOrder.plan_start_time <= datetime.combine(target_end, datetime.max.time()))
                except ValueError:
                    pass

        status_filter = (request.args.get('status') or '').strip()
        if status_filter:
            statuses = [s.strip() for s in status_filter.split(',') if s.strip()]
            query = query.filter(BizWorkOrder.status.in_(statuses))
        else:
            query = query.filter(BizWorkOrder.status.in_(['PENDING', 'UNASSIGNED']))

        if factory_no:
            query = query.filter(or_(
                BizWorkOrder.factory_no == factory_no,
                BizProductionOrder.factory_no == factory_no,
            ))
        if work_center:
            query = query.filter(BizWorkOrder.work_center_code == work_center)
        if keyword:
            query = query.filter(or_(
                BizWorkOrder.work_order_code.like(f"%{keyword}%"),
                BizWorkOrder.order_code.like(f"%{keyword}%"),
                BizProductionOrder.material_code.like(f"%{keyword}%"),
                BizWorkOrder.operation_desc.like(f"%{keyword}%"),
                BizWorkOrder.work_center_code.like(f"%{keyword}%"),
            ))

        query = query.order_by(
            BizWorkOrder.work_order_code.asc(),
            BizWorkOrder.operation_line.asc(),
        )
        pairs = query.limit(limit).all()

        # 批量加载工序、已生成推荐/派工记录及员工姓名（零 N+1 查询，不在列表 GET 中同步阻塞调用 LLM）
        wo_codes = [wo.work_order_code for wo, _ in pairs]
        proc_codes = list({wo.process_code for wo, _ in pairs if wo.process_code})
        proc_map = {}
        if proc_codes:
            for p in db.query(BaseProcess).filter(BaseProcess.process_code.in_(proc_codes)).all():
                proc_map[p.process_code] = p

        # 基于当前登录操作者解析可见人员范围（本车间 + 上级向下覆盖）
        req_ws = (request.args.get('workshop_code') or '').strip()
        scope = _get_operator_scope(db, requested_workshop=req_ws)
        allowed_eids = scope["allowed_employee_ids"]

        assign_map = {}
        emp_ids = set()
        if wo_codes:
            for a in db.query(TaskPersonnelAssignment).filter(TaskPersonnelAssignment.work_order_code.in_(wo_codes)).all():
                assign_map.setdefault(a.work_order_code, []).append(a)
                if a.employee_id:
                    emp_ids.add(a.employee_id)

        # 自动为当前查询到的未生成（或超出当前操作者车间范围的）待派工单批量生成 AI 推荐
        need_match_codes = []
        for wo, _ in pairs:
            if wo.status not in ('PENDING', 'UNASSIGNED'):
                continue
            existing = assign_map.get(wo.work_order_code) or []
            if not existing:
                need_match_codes.append(wo.work_order_code)
            elif allowed_eids is not None:
                # 若既有 AI_RECOMMENDED 推荐人不在当前操作者管辖车间内，按操作者范围即时生成（不破坏全局持久化记录）
                if any(a.status == 'AI_RECOMMENDED' and a.employee_id not in allowed_eids for a in existing):
                    need_match_codes.append(wo.work_order_code)

        if need_match_codes:
            try:
                persist_flag = scope["is_all"]
                created_map = batch_generate_recommendations(
                    db,
                    need_match_codes,
                    allowed_employee_ids=allowed_eids,
                    persist=persist_flag,
                    use_llm=False,
                )
                for wcode in need_match_codes:
                    asgns = created_map.get(wcode, [])
                    assign_map[wcode] = asgns
                    for a in asgns:
                        if a.employee_id:
                            emp_ids.add(a.employee_id)
            except Exception as ex:
                print(f"Batch auto-match warning: {ex}")

        emp_map = {}
        if emp_ids:
            for e in db.query(BaseEmployee.employee_id, BaseEmployee.name).filter(BaseEmployee.employee_id.in_(list(emp_ids))).all():
                emp_map[e.employee_id] = e.name

        result = []
        for wo, po in pairs:
            proc = proc_map.get(wo.process_code) if wo.process_code else None
            emps = []
            for a in assign_map.get(wo.work_order_code, []):
                emp_name = emp_map.get(a.employee_id) or a.employee_id
                emps.append({
                    "employee_id": a.employee_id,
                    "employee_name": emp_name,
                    "name": emp_name,
                    "reason": a.recommend_reason
                })

            qty = wo.operation_qty if wo.operation_qty is not None else (po.target_quantity if po else 0)
            result.append({
                "work_order_code": wo.work_order_code,
                "order_code": wo.order_code,
                "factory_no": wo.factory_no or (po.factory_no if po else None),
                "work_center_code": wo.work_center_code,
                "work_center_name": wo.work_center_name or (proc.work_center_name if proc else None),
                "operation_line": wo.operation_line,
                "material_code": po.material_code if po else '未知产品',
                "target_quantity": float(qty or 0),
                "unit": wo.unit or (po.base_unit if po else ''),
                "process_code": wo.process_code,
                "process_name": wo.operation_desc or (proc.process_name if proc else '未知工序'),
                "required_count": wo.required_count or 1,
                "status": wo.status,
                "order_status": po.status if po else None,
                "sap_op_status": wo.sap_op_status,
                "sap_op_status_codes": wo.sap_op_status_codes,
                "plan_start_date": po.plan_start_time.strftime('%Y-%m-%d') if (po and po.plan_start_time) else None,
                "data_source": wo.data_source,
                "created_at": wo.created_at.strftime('%Y-%m-%d %H:%M:%S') if wo.created_at else None,
                "assignments": emps
            })
        return jsonify(result)
    finally:
        db.close()

@production_bp.route("/workshop-employees", methods=["GET"])
def get_workshop_employees():
    """
    返回当前登录操作者管辖车间内的全部在职人员（直接组长看本车间所有作业员，不分班组）。
    预留排班过滤钩子：支持 shift_date / shift_code / only_scheduled 参数，待出勤排班同步后按排班记录自动区分当日可选人员。
    """
    from app.models.production import BizEmployeeAttendance
    db = SessionLocal()
    try:
        workshop_code = (request.args.get('workshop_code') or '').strip()
        shift_date = (request.args.get('shift_date') or '').strip()
        shift_code = (request.args.get('shift_code') or '').strip()
        only_scheduled = str(request.args.get('only_scheduled') or 'false').lower() in ('true', '1', 'yes')

        scope = _get_operator_scope(db, requested_workshop=workshop_code)
        allowed_eids = scope["allowed_employee_ids"]

        q = db.query(BaseEmployee).filter(BaseEmployee.status == '在职')
        if allowed_eids is not None:
            if not allowed_eids:
                return jsonify([])
            q = q.filter(BaseEmployee.employee_id.in_(list(allowed_eids)))
        else:
            q = q.filter(BaseEmployee.workshop_code.isnot(None), BaseEmployee.workshop_code != '')

        emps = q.order_by(BaseEmployee.employee_id.asc()).limit(1000).all()
        eids = [e.employee_id for e in emps]

        # 预留：按出勤排班记录关联班次与在岗状态
        att_map = {}
        if eids and shift_date:
            att_q = db.query(BizEmployeeAttendance).filter(
                BizEmployeeAttendance.employee_id.in_(eids),
                BizEmployeeAttendance.attendance_date == shift_date,
            )
            if shift_code:
                att_q = att_q.filter(BizEmployeeAttendance.shift_code == shift_code)
            for a in att_q.all():
                att_map[a.employee_id] = a

        sk_map = {}
        if eids:
            for sk in db.query(BaseEmployeeSkill).filter(
                BaseEmployeeSkill.employee_id.in_(eids),
                BaseEmployeeSkill.status == '有效',
            ).all():
                sk_map.setdefault(sk.employee_id, []).append(sk)

        result = []
        for e in emps:
            att = att_map.get(e.employee_id)
            att_st = (att.attendance_status or att.attendance_type or '') if att else ''
            if only_scheduled and shift_date:
                if not att or any(k in att_st for k in ('请假', '病假', '事假', '年假', '调休', '婚假', '产假', '陪产假', '丧假', '旷工', '缺勤', '休息')):
                    continue
            sk_rows = sk_map.get(e.employee_id, [])
            has_key = any(s.position_nature == '关键' for s in sk_rows)
            nature_label = '关键' if has_key else ('一般工序' if sk_rows else '无上岗证')
            ws_disp = e.workshop_code or ''
            result.append({
                "employee_id": e.employee_id,
                "name": e.name,
                "workshop_code": ws_disp,
                "department_name": e.prod_dept_name or e.department_name or ws_disp or '',
                "position": e.prod_position or e.position or '作业员',
                "prod_position": e.prod_position or '作业员',
                "cost_center": e.cost_center or '',
                "position_nature": nature_label,
                "health_cert_status": e.health_cert_status or '无健康证',
                "work_cert_status": e.work_cert_status or '无上岗证',
                "skills": e.skills or [],
                "shift_code": (att.shift_code if att else ''),
                "attendance_status": att_st,
            })
        return jsonify(result)
    finally:
        db.close()

@production_bp.route("/work-orders/batch-ai-match", methods=["POST"])
def batch_ai_match_work_orders():
    """显式触发大模型多候选人批量联合择优排班（按当前操作者车间范围并发调用 LLM 重算推荐）"""
    db = SessionLocal()
    try:
        data = request.get_json(silent=True) or {}
        wo_codes = [str(c).strip() for c in (data.get("work_order_codes") or []) if str(c).strip()]
        req_ws = (data.get("workshop_code") or "").strip()
        if not wo_codes:
            return jsonify({"detail": "没有需要排班的待派工单"}), 400

        wo_codes = wo_codes[:120]
        scope = _get_operator_scope(db, requested_workshop=req_ws)

        # 仅清除待派工单的旧 AI_RECOMMENDED 记录（不影响已人工确认派工的工单）
        pending_rows = (
            db.query(BizWorkOrder.work_order_code)
            .filter(
                BizWorkOrder.work_order_code.in_(wo_codes),
                BizWorkOrder.status.in_(["PENDING", "UNASSIGNED"]),
            )
            .all()
        )
        pending_codes = [r[0] for r in pending_rows]
        if not pending_codes:
            return jsonify({"matched_orders": 0, "assignments_map": {}})

        persist_flag = scope["is_all"]
        if persist_flag:
            db.query(TaskPersonnelAssignment).filter(
                TaskPersonnelAssignment.work_order_code.in_(pending_codes),
                TaskPersonnelAssignment.status == "AI_RECOMMENDED",
            ).delete(synchronize_session=False)
            db.commit()

        created_map = batch_generate_recommendations(
            db,
            pending_codes,
            allowed_employee_ids=scope["allowed_employee_ids"],
            persist=persist_flag,
            use_llm=True,
            llm_max_orders=len(pending_codes),
        )

        emp_ids = {a.employee_id for asgns in created_map.values() for a in asgns if a.employee_id}
        emp_map = {}
        if emp_ids:
            for e in db.query(BaseEmployee.employee_id, BaseEmployee.name).filter(BaseEmployee.employee_id.in_(list(emp_ids))).all():
                emp_map[e.employee_id] = e.name

        out_map = {}
        for wcode, asgns in created_map.items():
            out_map[wcode] = [
                {
                    "employee_id": a.employee_id,
                    "employee_name": emp_map.get(a.employee_id) or a.employee_id,
                    "name": emp_map.get(a.employee_id) or a.employee_id,
                    "reason": a.recommend_reason,
                }
                for a in asgns
            ]
        return jsonify({
            "message": f"大模型已完成 {len(out_map)} 张工单的多候选人择优排班",
            "matched_orders": len(out_map),
            "assignments_map": out_map,
        })
    finally:
        db.close()


@production_bp.route("/work-orders/<wo_code>/match", methods=["POST"])
def intelligent_match(wo_code):
    db = SessionLocal()
    try:
        data = request.get_json(silent=True) or {}
        req_ws = (data.get("workshop_code") or request.args.get("workshop_code") or "").strip()
        scope = _get_operator_scope(db, requested_workshop=req_ws)

        db.query(TaskPersonnelAssignment).filter(TaskPersonnelAssignment.work_order_code == wo_code).delete()
        db.commit()

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        assignments = loop.run_until_complete(
            run_intelligent_matching(db, wo_code, allowed_employee_ids=scope["allowed_employee_ids"])
        )

        result = []
        for a in assignments:
            emp = db.query(BaseEmployee).filter(BaseEmployee.employee_id == a.employee_id).first()
            emp_name = emp.name if emp and emp.name else a.employee_id
            result.append({
                "employee_id": a.employee_id,
                "employee_name": emp_name,
                "name": emp_name,
                "reason": a.recommend_reason
            })
        return jsonify({"message": "Intelligent matching completed", "matched_count": len(result), "assignments": result})
    except ValueError as e:
        return jsonify({"detail": str(e)}), 400
    finally:
        db.close()

@production_bp.route("/work-orders/<wo_code>/confirm-dispatch", methods=["POST"])
def confirm_dispatch(wo_code):
    db = SessionLocal()
    try:
        data = request.json or {}
        final_employees = data.get('employees', [])
        scope = _get_operator_scope(db)
        if scope["allowed_employee_ids"] is not None:
            out_of_scope = [eid for eid in final_employees if str(eid) not in scope["allowed_employee_ids"]]
            if out_of_scope:
                return jsonify({"detail": f"以下员工不在当前操作者管辖车间范围内，无法指派: {', '.join(out_of_scope)}"}), 403
        
        wo = db.query(BizWorkOrder).filter(BizWorkOrder.work_order_code == wo_code).first()
        if not wo:
            return jsonify({"detail": "Work order not found"}), 404
            
        wo.status = 'ASSIGNED'
        
        db.query(TaskPersonnelAssignment).filter(TaskPersonnelAssignment.work_order_code == wo_code).delete()
        
        for emp_id in final_employees:
            assignment = TaskPersonnelAssignment(
                work_order_code=wo_code,
                employee_id=emp_id,
                status='CONFIRMED',
                recommend_reason='Manual adjustment / Confirmed'
            )
            db.add(assignment)
            
        db.commit()
        return jsonify({"message": "Dispatch confirmed successfully"})
    finally:
        db.close()


@production_bp.route("/work-orders/batch-confirm-dispatch", methods=["POST"])
def batch_confirm_dispatch():
    """批量一键确认当前页多张待派工单（严格校验操作者车间向下覆盖权限，单事务原子提交）"""
    db = SessionLocal()
    try:
        data = request.get_json(silent=True) or {}
        items = data.get("items") or []
        if not isinstance(items, list) or not items:
            return jsonify({"detail": "没有需要确认派工的工单"}), 400

        items = items[:500]
        scope = _get_operator_scope(db)
        allowed_eids = scope["allowed_employee_ids"]

        normalized = []
        all_target_eids = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            wcode = str(item.get("work_order_code") or "").strip()
            emps = [str(e).strip() for e in (item.get("employees") or []) if str(e).strip()]
            reasons_map = item.get("reasons") if isinstance(item.get("reasons"), dict) else {}
            if not wcode or not emps:
                continue
            # 去重保持顺序
            dedup_emps = list(dict.fromkeys(emps))
            all_target_eids.update(dedup_emps)
            normalized.append((wcode, dedup_emps, reasons_map))

        if not normalized:
            return jsonify({"detail": "当前待确认工单均暂无推荐人员，请先生成推荐或手动调配"}), 400

        if allowed_eids is not None:
            out_of_scope = sorted(eid for eid in all_target_eids if eid not in allowed_eids)
            if out_of_scope:
                preview = ", ".join(out_of_scope[:10])
                return jsonify({
                    "detail": f"以下员工不在当前操作者管辖车间范围内，无法批量派工: {preview}"
                }), 403

        wo_codes = [w for w, _, _ in normalized]
        wo_map = {
            wo.work_order_code: wo
            for wo in db.query(BizWorkOrder).filter(BizWorkOrder.work_order_code.in_(wo_codes)).all()
        }

        confirmed_codes = []
        skipped_count = len(items) - len(normalized)
        new_rows = []
        for wcode, emps, reasons_map in normalized:
            wo = wo_map.get(wcode)
            if not wo:
                skipped_count += 1
                continue
            wo.status = "ASSIGNED"
            confirmed_codes.append(wcode)
            for eid in emps:
                reason = str(reasons_map.get(eid) or "").strip() or "批量一键确认派工"
                new_rows.append(TaskPersonnelAssignment(
                    work_order_code=wcode,
                    employee_id=eid,
                    status="CONFIRMED",
                    recommend_reason=reason,
                ))

        if not confirmed_codes:
            return jsonify({"detail": "未找到可确认的有效工单"}), 404

        db.query(TaskPersonnelAssignment).filter(
            TaskPersonnelAssignment.work_order_code.in_(confirmed_codes)
        ).delete(synchronize_session=False)
        db.bulk_save_objects(new_rows)
        db.commit()

        return jsonify({
            "message": f"已一键确认派工 {len(confirmed_codes)} 张工单" + (f"（跳过 {skipped_count} 张无推荐工单）" if skipped_count else ""),
            "confirmed_count": len(confirmed_codes),
            "skipped_count": skipped_count,
            "confirmed_codes": confirmed_codes,
        })
    finally:
        db.close()

@production_bp.route("/dingtalk-push", methods=["POST"])
def dingtalk_push():
    data = request.json or {}
    employee_ids = data.get("employee_ids") or []
    if isinstance(employee_ids, str):
        employee_ids = [e.strip() for e in employee_ids.split(",") if e.strip()]
    if not employee_ids and data.get("employee_id"):
        employee_ids = [str(data.get("employee_id")).strip()]
        
    wo_code = data.get("work_order_code", "")
    message = data.get("message")
    
    # 若有工单编码但未选人员，从该工单已派工表中获取
    if not employee_ids and wo_code:
        db = SessionLocal()
        try:
            assignments = db.query(TaskPersonnelAssignment).filter_by(work_order_code=wo_code).all()
            employee_ids = [a.employee_id for a in assignments if a.employee_id]
        finally:
            db.close()
            
    if not employee_ids:
        return jsonify({"success": False, "message": "未指定接收推送的员工"}), 400
        
    if not message:
        message = f"【派工提醒】您已被分配至生产任务工单：{wo_code}，请按规范准时出勤开工。"
        
    report = batch_send_by_employee_ids(employee_ids, message, title="【生产现场派工提醒】")
    
    return jsonify({
        "success": report["success_count"] > 0,
        "message": f"成功向 {report['success_count']} 名员工发送钉钉工作通知",
        "report": report
    })
