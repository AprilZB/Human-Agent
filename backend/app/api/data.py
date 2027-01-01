from flask import Blueprint, jsonify, request
from app.core.database import SessionLocal
import app.models.master_data as md
import app.models.production as prod
from sqlalchemy import or_, func, cast, String

data_bp = Blueprint('data', __name__)

TAB_HEADER_OVERRIDE = {
    "routings": {
        "路线编码": "routing_code",
        "SAP对照码": "sap_routing_code",
        "sap对照码": "sap_routing_code",
        "路线名称": "routing_name",
        "关联物料": "material_code",
        "版本": "version",
    },
    "confirmations": {
        "生产单号": "order_code",
        "生产批次号": "batch_no",
        "品号": "material_code",
        "工作中心": "work_center_code",
        "合格品数": "yield_quantity",
        "报废品数": "scrap_quantity",
        "不合格数": "scrap_quantity",
        "工序ID": "process_code",
        "工序id": "process_code",
        "工序名称": "process_name",
        "更新人编号": "employee_id",
        "创建者": "employee_id",
        "更新人名称": "employee_name",
        "建立者用户.1": "employee_name",
        "报工工时": "work_hours",
        "lbl_fb_id": "confirmation_no",
        "报工日期": "exec_datetime",
        "工厂": "plant",
        "工厂ID": "plant",
        "工厂id": "plant",
    },
    "material-groups": {
        "本地物料组编码": "group_code",
        "SAP对照码": "sap_group_code",
        "sap对照码": "sap_group_code",
        "物料组名称": "group_name",
    },
    "boms": {
        "BOM编码": "bom_code",
        "bom编码": "bom_code",
        "父件编码": "product_code",
        "子件编码": "component_code",
        "用量": "quantity",
        "替代物料同行号": "alt_group",
        "同行号": "alt_group",
        "替代组": "alt_group",
        "ALT_group": "alt_group",
        "alt_group": "alt_group",
    }
}

HEADER_MAPPING = {
    "生产订单号": "order_code",
    "订单编号": "order_code",
    "物料编码": "material_code",
    "目标数量": "target_quantity",
    "计划开始时间": "plan_start_time",
    "计划开始": "plan_start_time",
    "计划结束时间": "plan_end_time",
    "计划结束": "plan_end_time",
    "状态": "status",
    "工艺路线": "routing_code",
    
    # 员工出勤
    "考勤日期": "attendance_date",
    "工作日期": "attendance_date",
    "工号": "employee_id",
    "排班": "shift_code",
    "班次": "shift_code",
    "签到时间": "actual_punch_in",
    "签退时间": "actual_punch_out",
    "实际工时": "actual_work_hours",
    "出勤类型": "attendance_type",
    
    # 物料
    "物料描述": "material_desc",
    "基本单位": "base_uom",
    "物料组": "material_group_code",
    
    # 确认单
    "确认单号": "confirmation_no",
    "批次号": "batch_no",
    "工厂": "plant",
    "合格数量": "yield_quantity",
    "报废数量": "scrap_quantity",
    "执行日期": "exec_datetime",
    
    # 员工基本信息
    "姓名": "name",
    "车间": "workshop_code",
    "健康证状态": "health_cert_status",
    "上岗证状态": "work_cert_status",
    "健康证状态/有效期": "health_cert_status",
    "上岗证状态/有效期": "work_cert_status",
    "技能矩阵": "skills",

    # BOM与工艺
    "BOM编码": "bom_code",
    "bom编码": "bom_code",
    "父件编码": "product_code",
    "子件编码": "component_code",
    "用量": "quantity",
    "替代物料同行号": "alt_group",
    "同行号": "alt_group",
    "替代组": "alt_group",
    "ALT_group": "alt_group",
    "alt_group": "alt_group",
    "本地不良代码": "defect_code",
    "SAP不良代码": "sap_defect_code",
    "不良名称": "defect_name",
    "描述": "description",
    "工序代码": "process_code",
    "工序名称": "process_name",
    "标准工时(秒)": "standard_time_sec",
    "所需技能": "required_skills",
    "排班班次": "shift_code",
    "是否节假日": "is_holiday",
    "实际签到": "actual_punch_in",
    "实际签退": "actual_punch_out",
    "考勤状态": "attendance_status",
    "核算加班(H)": "calculated_overtime",
    "工作中心": "work_center_code",
    "生产批次号": "batch_no",
    "生产单号": "order_code",
    "品号": "material_code",
    "合格品数": "yield_quantity",
    "不合格数": "scrap_quantity",
    "报废品数": "scrap_quantity",
    "本地物料组编码": "group_code",
    "SAP对照码": "sap_group_code",
    "物料组名称": "group_name",
    "车间编码": "workshop_code",
    "所属车间": "workshop_code",
    "效率系数": "efficiency_coefficient",
    "车间名称": "workshop_name",
    "SAP工作中心对照": "sap_work_center_code",
    "路线编码": "routing_code",
    "路线名称": "routing_name",
    "关联物料": "material_code",
    "版本": "version"
}


def paginate(query):
    try:
        page = max(1, int(request.args.get('page', 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        size = max(1, min(500, int(request.args.get('size', 20))))
    except (TypeError, ValueError):
        size = 20
    total = query.count()
    items = query.offset((page - 1) * size).limit(size).all()
    return {"total": total, "page": page, "size": size, "records": [item.__dict__ for item in items]}

import datetime
from decimal import Decimal

def clean_dict(d):
    res = {}
    for k, v in d.items():
        if not k.startswith('_'):
            if isinstance(v, (datetime.datetime, datetime.date)):
                res[k] = v.isoformat()
            elif isinstance(v, Decimal):
                res[k] = float(v)
            else:
                res[k] = v
    return res

@data_bp.route("/factories", methods=["GET"])
def get_factories():
    db = SessionLocal()
    try:
        rows = db.query(md.BaseMaterial.factory_no).distinct().order_by(md.BaseMaterial.factory_no.asc()).all()
        factories = [r[0] for r in rows if r[0]]
        return jsonify({"factories": factories})
    finally:
        db.close()


@data_bp.route("/materials", methods=["GET"])
def get_materials():
    db = SessionLocal()
    try:
        q = db.query(md.BaseMaterial)
        factory_no = request.args.get('factory_no', '').strip()
        data_source = request.args.get('data_source', '').strip()
        workshop_code = request.args.get('workshop_code', '').strip()
        keyword = request.args.get('keyword', '').strip()
        if factory_no:
            q = q.filter(md.BaseMaterial.factory_no == factory_no)
        if data_source:
            q = q.filter(md.BaseMaterial.data_source == data_source)
        if workshop_code == '__UNMAPPED__':
            q = q.filter(or_(md.BaseMaterial.workshop_code.is_(None), md.BaseMaterial.workshop_code == ''))
        elif workshop_code:
            q = q.filter(md.BaseMaterial.workshop_code == workshop_code)
        if keyword:
            q = q.filter(or_(
                md.BaseMaterial.material_code.like(f"%{keyword}%"),
                md.BaseMaterial.material_desc.like(f"%{keyword}%"),
                md.BaseMaterial.material_group_code.like(f"%{keyword}%"),
                md.BaseMaterial.material_group_desc.like(f"%{keyword}%"),
                md.BaseMaterial.dimension.like(f"%{keyword}%"),
            ))
        q = q.order_by(md.BaseMaterial.factory_no.asc(), md.BaseMaterial.material_code.asc())
        res = paginate(q)
        res['records'] = [clean_dict(r) for r in res['records']]
        return jsonify(res)
    finally:
        db.close()


@data_bp.route("/materials/<factory_no>/<path:material_code>", methods=["PUT"])
def update_material_workshop_attrs(factory_no, material_code):
    """维护物料主数据的归属正式车间（物料不跨车间）及物料级效率系数"""
    data = request.get_json(silent=True) or {}
    ws_code = str(data.get("workshop_code") or "").strip() or None
    raw_coef = data.get("efficiency_coefficient")
    if raw_coef is None or str(raw_coef).strip() == "":
        coef_val = None
    else:
        try:
            coef_val = round(float(raw_coef), 4)
        except Exception:
            return jsonify({"error": "效率系数必须为有效数字"}), 400
    sync_all_factories = bool(data.get("sync_all_factories", True))

    db = SessionLocal()
    try:
        if sync_all_factories:
            rows = db.query(md.BaseMaterial).filter(md.BaseMaterial.material_code == material_code).all()
        else:
            rows = db.query(md.BaseMaterial).filter(
                md.BaseMaterial.factory_no == factory_no,
                md.BaseMaterial.material_code == material_code,
            ).all()
        if not rows:
            return jsonify({"error": "未找到对应物料记录"}), 404
        for r in rows:
            r.workshop_code = ws_code
            r.efficiency_coefficient = coef_val
        db.commit()
        return jsonify({
            "message": f"已更新 {len(rows)} 条工厂物料记录",
            "updated": len(rows),
            "workshop_code": ws_code,
            "efficiency_coefficient": coef_val,
        })
    finally:
        db.close()

def _build_department_tree(dept_counts):
    """将 '一级部门 - 二级部门 - ...' 结构的部门列表构建为树状结构（含聚合人数）"""
    root = {}
    for raw_name, cnt in dept_counts:
        if not raw_name or not str(raw_name).strip():
            continue
        parts = [p.strip() for p in str(raw_name).split(' - ') if p.strip()]
        if not parts:
            continue
        curr_map = root
        path_acc = []
        for part in parts:
            path_acc.append(part)
            full_path = ' - '.join(path_acc)
            if part not in curr_map:
                curr_map[part] = {
                    "value": full_path,
                    "label": full_path,
                    "short_label": part,
                    "count": 0,
                    "_children": {},
                }
            curr_map[part]["count"] += int(cnt or 0)
            curr_map = curr_map[part]["_children"]

    def _to_list(node_map):
        res = []
        for key in sorted(node_map.keys()):
            item = node_map[key]
            children = _to_list(item["_children"])
            node = {
                "value": item["value"],
                "label": item["label"],
                "short_label": item["short_label"],
                "count": item["count"],
            }
            if children:
                node["children"] = children
            res.append(node)
        return res

    return _to_list(root)


def _apply_employee_filters(q, db, args):
    """员工档案统一筛选逻辑（列表查询与导出共用）"""
    keyword = (args.get('keyword') or '').strip()
    if keyword:
        q = q.filter(or_(
            md.BaseEmployee.employee_id.like(f"%{keyword}%"),
            md.BaseEmployee.name.like(f"%{keyword}%"),
            md.BaseEmployee.workshop_code.like(f"%{keyword}%"),
            md.BaseEmployee.department_name.like(f"%{keyword}%"),
            md.BaseEmployee.prod_dept_name.like(f"%{keyword}%"),
            md.BaseEmployee.prod_position.like(f"%{keyword}%"),
            md.BaseEmployee.cost_center.like(f"%{keyword}%"),
        ))

    workshop = (args.get('workshop') or '').strip()
    if workshop:
        if workshop == '__NONE__':
            q = q.filter(or_(
                md.BaseEmployee.workshop_code.is_(None),
                md.BaseEmployee.workshop_code == '',
            ))
        elif workshop == '__ALL_PROD__':
            q = q.filter(
                md.BaseEmployee.workshop_code.isnot(None),
                md.BaseEmployee.workshop_code != '',
            )
        else:
            q = q.filter(or_(
                md.BaseEmployee.workshop_code == workshop,
                md.BaseEmployee.workshop_code.like(f"{workshop},%"),
                md.BaseEmployee.workshop_code.like(f"%,{workshop}"),
                md.BaseEmployee.workshop_code.like(f"%,{workshop},%"),
            ))

    prod_position = (args.get('prod_position') or '').strip()
    if prod_position:
        q = q.filter(md.BaseEmployee.prod_position == prod_position)

    cost_center = (args.get('cost_center') or '').strip()
    if cost_center:
        q = q.filter(md.BaseEmployee.cost_center == cost_center)

    prod_dept = (args.get('prod_dept') or '').strip()
    if prod_dept:
        q = q.filter(md.BaseEmployee.prod_dept_name == prod_dept)

    has_leader_auth = (args.get('has_leader_auth') or '').strip().lower()
    if has_leader_auth in ('true', '1', 'yes', '是'):
        q = q.filter(md.BaseEmployee.has_leader_auth == True)
    elif has_leader_auth in ('false', '0', 'no', '否'):
        q = q.filter(or_(md.BaseEmployee.has_leader_auth == False, md.BaseEmployee.has_leader_auth.is_(None)))

    skill = (args.get('skill') or '').strip()
    if skill:
        skill_exists = (
            db.query(md.BaseEmployeeSkill.id)
            .filter(
                md.BaseEmployeeSkill.employee_id == md.BaseEmployee.employee_id,
                or_(
                    md.BaseEmployeeSkill.position_name.like(f"%{skill}%"),
                    md.BaseEmployeeSkill.position_nature.like(f"%{skill}%"),
                ),
            )
            .exists()
        )
        q = q.filter(or_(
            skill_exists,
            cast(md.BaseEmployee.skills, String(2000)).like(f"%{skill}%"),
        ))

    department = (args.get('department') or '').strip()
    if department:
        dept_mode = (args.get('department_mode') or 'fuzzy').strip()
        if dept_mode == 'tree':
            q = q.filter(or_(
                md.BaseEmployee.department_name == department,
                md.BaseEmployee.department_name.like(f"{department} - %"),
            ))
        else:
            q = q.filter(md.BaseEmployee.department_name.like(f"%{department}%"))

    health_cert_status = (args.get('health_cert_status') or '').strip()
    if health_cert_status:
        if health_cert_status == '无健康证':
            q = q.filter(or_(
                md.BaseEmployee.health_cert_status.is_(None),
                md.BaseEmployee.health_cert_status == '',
                md.BaseEmployee.health_cert_status == '无健康证',
            ))
        else:
            q = q.filter(md.BaseEmployee.health_cert_status == health_cert_status)

    work_cert_status = (args.get('work_cert_status') or '').strip()
    if work_cert_status:
        if work_cert_status == '无上岗证':
            q = q.filter(or_(
                md.BaseEmployee.work_cert_status.is_(None),
                md.BaseEmployee.work_cert_status == '',
                md.BaseEmployee.work_cert_status == '无上岗证',
            ))
        else:
            q = q.filter(md.BaseEmployee.work_cert_status == work_cert_status)

    emp_status = (args.get('status') or '').strip()
    if emp_status:
        q = q.filter(md.BaseEmployee.status == emp_status)

    direct_manager = (args.get('direct_manager') or '').strip()
    if direct_manager:
        q = q.filter(or_(
            md.BaseEmployee.direct_manager_name.like(f"%{direct_manager}%"),
            md.BaseEmployee.direct_manager_id.like(f"%{direct_manager}%"),
        ))

    department_head = (args.get('department_head') or '').strip()
    if department_head:
        q = q.filter(or_(
            md.BaseEmployee.department_head_name.like(f"%{department_head}%"),
            md.BaseEmployee.department_head_id == department_head,
        ))

    return q


@data_bp.route("/employees/filter-options", methods=["GET"])
def get_employee_filter_options():
    db = SessionLocal()
    try:
        emp_status = (request.args.get('status') or '').strip()

        # 正式车间优先以 base_workshop(is_active=True) 为准
        formal_ws = [
            w.workshop_code
            for w in db.query(md.BaseWorkshop)
            .filter(md.BaseWorkshop.is_active == True)
            .order_by(md.BaseWorkshop.workshop_code.asc())
            .all()
        ]
        ws_set = set(formal_ws)
        if not ws_set:
            ws_q = db.query(md.BaseEmployee.workshop_code)
            if emp_status:
                ws_q = ws_q.filter(md.BaseEmployee.status == emp_status)
            for (w,) in ws_q.distinct().all():
                if w:
                    for part in str(w).split(','):
                        part = part.strip()
                        if part:
                            ws_set.add(part)

        prod_positions = [
            p.position_name
            for p in db.query(md.BaseProdPosition)
            .filter(md.BaseProdPosition.is_active == True)
            .order_by(md.BaseProdPosition.sort_order.asc(), md.BaseProdPosition.position_name.asc())
            .all()
        ]
        cost_centers = sorted({
            str(cc).strip()
            for (cc,) in db.query(md.BaseEmployee.cost_center).distinct().all()
            if cc and str(cc).strip()
        })
        prod_depts = sorted({
            str(pd).strip()
            for (pd,) in db.query(md.BaseEmployee.prod_dept_name).distinct().all()
            if pd and str(pd).strip()
        })

        dept_q = db.query(md.BaseEmployee.department_name, func.count(md.BaseEmployee.employee_id))
        if emp_status:
            dept_q = dept_q.filter(md.BaseEmployee.status == emp_status)
        dept_counts = dept_q.group_by(md.BaseEmployee.department_name).all()
        department_tree = _build_department_tree(dept_counts)

        raw_statuses = [
            str(s).strip()
            for (s,) in db.query(md.BaseEmployee.status).distinct().all()
            if s and str(s).strip()
        ]
        ordered_statuses = [s for s in ["在职", "离职"] if s in raw_statuses or s in ("在职", "离职")]
        for s in sorted(raw_statuses):
            if s not in ordered_statuses:
                ordered_statuses.append(s)

        dh_q = db.query(
            md.BaseEmployee.department_head_id,
            md.BaseEmployee.department_head_name,
            func.count(md.BaseEmployee.employee_id),
        ).filter(
            md.BaseEmployee.department_head_name.isnot(None),
            md.BaseEmployee.department_head_name != '',
        )
        if emp_status:
            dh_q = dh_q.filter(md.BaseEmployee.status == emp_status)
        dh_rows = (
            dh_q.group_by(md.BaseEmployee.department_head_id, md.BaseEmployee.department_head_name)
            .order_by(func.count(md.BaseEmployee.employee_id).desc(), md.BaseEmployee.department_head_name.asc())
            .all()
        )
        department_heads = [
            {
                "id": hid or hname,
                "name": hname,
                "count": int(cnt or 0),
            }
            for hid, hname, cnt in dh_rows
        ]

        return jsonify({
            "workshops": sorted(ws_set),
            "prod_positions": prod_positions,
            "cost_centers": cost_centers,
            "prod_depts": prod_depts,
            "department_tree": department_tree,
            "department_heads": department_heads,
            "employment_statuses": ordered_statuses,
            "health_cert_statuses": ["有效", "即将过期", "过期", "无健康证"],
            "work_cert_statuses": ["有效", "过期", "无上岗证"],
        })
    finally:
        db.close()


@data_bp.route("/employees/<employee_id>/approval-chain", methods=["GET"])
def get_employee_approval_chain_api(employee_id):
    """获取员工标准三级审批链（直属上级 -> 部门负责人 -> 事业部/分管负责人）"""
    from app.services.aphr_service import get_employee_approval_chain
    db = SessionLocal()
    try:
        chain = get_employee_approval_chain(db, employee_id)
        if not chain:
            return jsonify({"error": "未找到对应员工档案"}), 404
        return jsonify(chain)
    finally:
        db.close()


@data_bp.route("/employees", methods=["GET"])
def get_employees():
    db = SessionLocal()
    try:
        q = _apply_employee_filters(db.query(md.BaseEmployee), db, request.args)
        q = q.order_by(md.BaseEmployee.employee_id.asc())
        res = paginate(q)
        records = [clean_dict(r) for r in res['records']]
        eids = [r.get('employee_id') for r in records if r.get('employee_id')]
        sk_map = {}
        if eids:
            sk_rows = (
                db.query(md.BaseEmployeeSkill)
                .filter(md.BaseEmployeeSkill.employee_id.in_(eids))
                .order_by(md.BaseEmployeeSkill.workshop_name.asc(), md.BaseEmployeeSkill.position_name.asc())
                .all()
            )
            for sk in sk_rows:
                sk_map.setdefault(sk.employee_id, []).append({
                    "position_name": sk.position_name,
                    "position_nature": sk.position_nature or "一般工序",
                    "workshop_name": sk.workshop_name or "",
                    "end_date": sk.end_date.isoformat() if sk.end_date else None,
                    "status": sk.status or "有效",
                })
        # 关联车间的管理矩阵汇报线与外部车间别名映射
        ws_map = {w.workshop_code: w for w in db.query(md.BaseWorkshop).all()}
        ws_leaders_map = {}
        for mr in db.query(md.BaseWorkshopManager).filter(md.BaseWorkshopManager.manage_level == 'DIRECT_LEADER').all():
            ws_leaders_map.setdefault(mr.workshop_code, []).append(mr.employee_name)

        for r in records:
            r['skill_details'] = sk_map.get(r.get('employee_id'), [])
            wcode = (r.get('workshop_code') or '').split(',')[0].strip()
            ws_obj = ws_map.get(wcode)
            if ws_obj:
                r['workshop_direct_leaders'] = ws_leaders_map.get(wcode, [])
                r['workshop_supervisor_name'] = ws_obj.supervisor_name or ''
                r['workshop_manager_name'] = ws_obj.manager_name or ''
                r['workshop_dept_head_name'] = ws_obj.dept_head_name or ''
            else:
                r['workshop_direct_leaders'] = []
                r['workshop_supervisor_name'] = ''
                r['workshop_manager_name'] = ''
                r['workshop_dept_head_name'] = ''
        res['records'] = records
        return jsonify(res)
    finally:
        db.close()

@data_bp.route("/production-orders", methods=["GET"])
def get_production_orders():
    db = SessionLocal()
    try:
        from app.services.workshop_mapping import load_workshop_mapping_context, resolve_material_workshop
        q = db.query(prod.BizProductionOrder)
        keyword = (request.args.get('keyword') or '').strip()
        factory_no = (request.args.get('factory_no') or '').strip()
        data_source = (request.args.get('data_source') or '').strip()
        order_type = (request.args.get('order_type') or '').strip()
        status = (request.args.get('status') or '').strip()
        workshop_code = (request.args.get('workshop_code') or '').strip()
        start_date = (request.args.get('start_date') or '').strip()
        end_date = (request.args.get('end_date') or '').strip()

        if factory_no:
            q = q.filter(prod.BizProductionOrder.factory_no == factory_no)
        if data_source:
            q = q.filter(prod.BizProductionOrder.data_source == data_source)
        if order_type:
            q = q.filter(prod.BizProductionOrder.order_type == order_type)
        if status:
            q = q.filter(or_(
                prod.BizProductionOrder.status == status,
                prod.BizProductionOrder.sap_status_codes.like(f"%{status}%"),
            ))
        if start_date:
            q = q.filter(prod.BizProductionOrder.plan_start_time >= start_date)
        if end_date:
            q = q.filter(prod.BizProductionOrder.plan_start_time <= f"{end_date} 23:59:59")
        if workshop_code:
            # 优先匹配该车间归属物料，兜底匹配该车间配置的 SAP 工作中心
            ws_mats = [
                r[0] for r in db.query(md.BaseMaterial.material_code)
                .filter(md.BaseMaterial.workshop_code == workshop_code)
                .distinct().all() if r[0]
            ]
            ws_obj = db.query(md.BaseWorkshop).filter(md.BaseWorkshop.workshop_code == workshop_code).first()
            wcs = [
                c.strip() for c in str(ws_obj.sap_work_center_code or "").split(",") if c.strip()
            ] if ws_obj else []
            conds = []
            if ws_mats:
                conds.append(prod.BizProductionOrder.material_code.in_(ws_mats))
            for wc in wcs:
                conds.append(prod.BizProductionOrder.work_centers.like(f"%{wc}%"))
            if conds:
                q = q.filter(or_(*conds))
            else:
                q = q.filter(prod.BizProductionOrder.order_code == "__NONE__")
        if keyword:
            q = q.filter(or_(
                prod.BizProductionOrder.order_code.like(f"%{keyword}%"),
                prod.BizProductionOrder.material_code.like(f"%{keyword}%"),
                prod.BizProductionOrder.batch_no.like(f"%{keyword}%"),
                prod.BizProductionOrder.work_centers.like(f"%{keyword}%"),
            ))

        q = q.order_by(prod.BizProductionOrder.plan_start_time.desc(), prod.BizProductionOrder.order_code.desc())
        res = paginate(q)
        recs = [clean_dict(r) for r in res['records']]

        # 补齐物料描述与归属车间
        ws_ctx = load_workshop_mapping_context(db)
        mat_codes = list({r.get('material_code') for r in recs if r.get('material_code')})
        if mat_codes:
            mats = db.query(
                md.BaseMaterial.factory_no,
                md.BaseMaterial.material_code,
                md.BaseMaterial.material_desc,
                md.BaseMaterial.workshop_code,
            ).filter(
                md.BaseMaterial.material_code.in_(mat_codes)
            ).all()
            fac_mat_desc = {(m.factory_no, m.material_code): m.material_desc for m in mats}
            any_mat_desc = {m.material_code: m.material_desc for m in mats}
            for r in recs:
                r['material_desc'] = fac_mat_desc.get((r.get('factory_no'), r.get('material_code'))) or any_mat_desc.get(r.get('material_code'), '')
                r['workshop_code'] = resolve_material_workshop(
                    material_code=r.get('material_code'),
                    factory_no=r.get('factory_no'),
                    work_center_code=r.get('work_centers'),
                    ctx=ws_ctx,
                ) or ''
        res['records'] = recs
        return jsonify(res)
    finally:
        db.close()


@data_bp.route("/production-orders/<order_code>/detail", methods=["GET"])
def get_production_order_detail(order_code):
    """获取单张生产订单360°联合视图：表头+订单状态+工序行(含工序状态及报工汇总)+订单实际BOM组件+报工确认明细"""
    from app.models.sap_sync import (
        SapOdsOrderOperation,
        SapOdsOrderComponent,
        SapOdsOrderStatus,
        SapOdsOperationStatus,
    )
    from sqlalchemy import func as sa_func

    db = SessionLocal()
    try:
        order = db.query(prod.BizProductionOrder).filter(prod.BizProductionOrder.order_code == order_code).first()
        if not order:
            return jsonify({"error": "未找到对应的生产订单"}), 404

        header = clean_dict(order.__dict__)
        mat = db.query(md.BaseMaterial).filter(
            md.BaseMaterial.material_code == order.material_code
        ).order_by(
            (md.BaseMaterial.factory_no != order.factory_no)
        ).first()
        header["material_desc"] = mat.material_desc if mat else ""

        # 1. 订单状态明细快照
        ord_st = db.query(SapOdsOrderStatus).filter(SapOdsOrderStatus.order_number == order_code).first()
        header["status_detail"] = (ord_st.status_detail_json or []) if ord_st else []
        header["primary_status_label"] = ord_st.primary_status_label if ord_st else order.status

        # 2. 订单工序行 + 工序状态 + 按工序行聚合有效报工
        ops = (
            db.query(SapOdsOrderOperation)
            .filter(SapOdsOrderOperation.order_no == order_code)
            .order_by(SapOdsOrderOperation.operation_line.asc())
            .all()
        )
        op_sts = (
            db.query(SapOdsOperationStatus)
            .filter(SapOdsOperationStatus.order_number == order_code)
            .all()
        )
        op_st_map = {s.operation_number: s for s in op_sts}

        conf_agg_rows = (
            db.query(
                prod.BizProductionConfirmation.operation_activity,
                sa_func.count(prod.BizProductionConfirmation.id).label("cnt"),
                sa_func.coalesce(sa_func.sum(prod.BizProductionConfirmation.yield_quantity), 0).label("y_qty"),
                sa_func.coalesce(sa_func.sum(prod.BizProductionConfirmation.scrap_quantity), 0).label("s_qty"),
                sa_func.coalesce(sa_func.sum(prod.BizProductionConfirmation.work_hours), 0).label("wh"),
            )
            .filter(
                prod.BizProductionConfirmation.order_code == order_code,
                prod.BizProductionConfirmation.reversed_flag == "N",
                prod.BizProductionConfirmation.cancel_flag == "N",
            )
            .group_by(prod.BizProductionConfirmation.operation_activity)
            .all()
        )
        conf_agg_map = {
            (r.operation_activity or ""): {
                "conf_count": int(r.cnt or 0),
                "confirmed_yield": float(r.y_qty or 0),
                "confirmed_scrap": float(r.s_qty or 0),
                "confirmed_hours": float(r.wh or 0),
            }
            for r in conf_agg_rows
        }

        operations_out = []
        for op in ops:
            st = op_st_map.get(op.operation_line)
            agg = conf_agg_map.get(op.operation_line or "", {})
            operations_out.append({
                "operation_line": op.operation_line,
                "work_center": op.work_center,
                "work_center_des": op.work_center_des,
                "control_key": op.control_key,
                "standard_text_key": op.standard_text_key,
                "operation_des": op.operation_des,
                "operation_qty": float(op.operation_qty or 0),
                "unit": op.unit,
                "standard_time": float(op.standard_time or 0),
                "completion_confirmation_no": op.completion_confirmation_no,
                "primary_status": st.primary_status if st else None,
                "primary_status_label": st.primary_status_label if st else "-",
                "active_status_codes": st.active_status_codes if st else "",
                "active_status_descs": st.active_status_descs if st else "",
                "status_detail": (st.status_detail_json or []) if st else [],
                "conf_count": agg.get("conf_count", 0),
                "confirmed_yield": agg.get("confirmed_yield", 0.0),
                "confirmed_scrap": agg.get("confirmed_scrap", 0.0),
                "confirmed_hours": agg.get("confirmed_hours", 0.0),
            })

        # 3. 订单实际BOM组件清单（sap_ods_order_component）
        comps = (
            db.query(SapOdsOrderComponent)
            .filter(SapOdsOrderComponent.order_no == order_code)
            .order_by(SapOdsOrderComponent.operation.asc(), SapOdsOrderComponent.component_line.asc())
            .all()
        )
        comp_mats = list({c.material_no for c in comps if c.material_no})
        comp_desc_map = {}
        if comp_mats:
            c_rows = db.query(md.BaseMaterial.material_code, md.BaseMaterial.material_desc).filter(
                md.BaseMaterial.material_code.in_(comp_mats)
            ).all()
            comp_desc_map = {c.material_code: c.material_desc for c in c_rows}

        components_out = [{
            "component_line": c.component_line,
            "operation": c.operation,
            "material_no": c.material_no,
            "material_desc": comp_desc_map.get(c.material_no, ""),
            "required_qty": float(c.required_qty or 0),
            "unit": c.unit,
            "storage_location": c.storage_location,
            "movement_type": c.movement_type,
            "reservation_no": c.reservation_no,
            "reservation_item": c.reservation_item,
            "phantom_item_indicator": c.phantom_item_indicator,
            "backflushing_indicator": c.backflushing_indicator,
            "deletion_indicator": c.deletion_indicator,
            "final_delivery_indicator": c.final_delivery_indicator,
        } for c in comps]

        # 4. 关联报工确认明细
        confs = (
            db.query(prod.BizProductionConfirmation)
            .filter(prod.BizProductionConfirmation.order_code == order_code)
            .order_by(prod.BizProductionConfirmation.operation_activity.asc(), prod.BizProductionConfirmation.exec_datetime.desc())
            .all()
        )
        confirmations_out = [clean_dict(c.__dict__) for c in confs]

        return jsonify({
            "order": header,
            "operations": operations_out,
            "components": components_out,
            "confirmations": confirmations_out,
        })
    finally:
        db.close()

@data_bp.route("/workshops", methods=["GET"])
def get_workshops():
    """获取车间与管理矩阵联合视图（含事业部、成本中心、在职人数、多直接组长、三级汇报线、外部车间别名）"""
    from app.services.workshop_ledger_service import get_workshop_alias_maps
    db = SessionLocal()
    try:
        keyword = (request.args.get('keyword') or '').strip()
        business_unit = (request.args.get('business_unit') or '').strip()
        q = db.query(md.BaseWorkshop)
        if keyword:
            q = q.filter(or_(
                md.BaseWorkshop.workshop_code.like(f"%{keyword}%"),
                md.BaseWorkshop.workshop_name.like(f"%{keyword}%"),
                md.BaseWorkshop.business_units.like(f"%{keyword}%"),
                md.BaseWorkshop.cost_centers.like(f"%{keyword}%"),
                md.BaseWorkshop.supervisor_name.like(f"%{keyword}%"),
                md.BaseWorkshop.manager_name.like(f"%{keyword}%"),
                md.BaseWorkshop.dept_head_name.like(f"%{keyword}%"),
            ))
        if business_unit:
            q = q.filter(md.BaseWorkshop.business_units.like(f"%{business_unit}%"))
        q = q.order_by(md.BaseWorkshop.workshop_code.asc())
        res = paginate(q)

        # 统计各车间在职人数
        emp_counts = {}
        for wcode, cnt in (
            db.query(md.BaseEmployee.workshop_code, func.count(md.BaseEmployee.employee_id))
            .filter(md.BaseEmployee.status == '在职', md.BaseEmployee.workshop_code.isnot(None))
            .group_by(md.BaseEmployee.workshop_code)
            .all()
        ):
            if wcode:
                for part in str(wcode).split(','):
                    p = part.strip()
                    if p:
                        emp_counts[p] = emp_counts.get(p, 0) + int(cnt or 0)

        # 读取管理矩阵
        mgr_by_ws = {}
        for mr in db.query(md.BaseWorkshopManager).order_by(md.BaseWorkshopManager.id.asc()).all():
            mgr_by_ws.setdefault(mr.workshop_code, []).append(mr)

        _, formal_to_ext = get_workshop_alias_maps(db, source_system=None)

        # 计算当前登录人可维护车间权限（班组长/车间经理仅可编辑自己管辖的车间）
        from app.api.report import _get_current_report_user
        from app.services.aphr_service import resolve_operator_personnel_scope
        cur_user = _get_current_report_user(db)
        scope = resolve_operator_personnel_scope(db, cur_user) if cur_user else {"allowed_workshops": None}
        allowed_ws = scope.get("allowed_workshops")
        cur_role = (cur_user.role if cur_user else "SYS_ADMIN") or ""
        is_high_role = cur_role in ("SYS_ADMIN", "PLANT_DIRECTOR")

        records = []
        for w in res['records']:
            d = clean_dict(w if isinstance(w, dict) else w.__dict__)
            wcode = d.get('workshop_code') or ''
            mgrs = mgr_by_ws.get(wcode, [])
            direct_leaders = [
                {"employee_id": m.employee_id, "name": m.employee_name}
                for m in mgrs if m.manage_level == 'DIRECT_LEADER'
            ]
            steps = []
            if d.get('supervisor_name'):
                steps.append({"level": "L1", "role_label": "直属主管", "employee_id": d.get('supervisor_id') or "", "name": d.get('supervisor_name')})
            if d.get('manager_name'):
                steps.append({"level": "L2", "role_label": "直属经理", "employee_id": d.get('manager_id') or "", "name": d.get('manager_name')})
            if d.get('dept_head_name'):
                steps.append({"level": "L3", "role_label": "部门负责人", "employee_id": d.get('dept_head_id') or "", "name": d.get('dept_head_name')})

            d['headcount'] = emp_counts.get(wcode, 0)
            d['direct_leaders'] = direct_leaders
            d['reporting_steps'] = steps
            d['aliases'] = formal_to_ext.get(wcode, [])
            in_my_scope = (allowed_ws is None) or (wcode in allowed_ws)
            d['can_edit'] = is_high_role or (cur_role in ("WORKSHOP_MANAGER", "TEAM_LEADER") and in_my_scope)
            d['can_toggle'] = is_high_role or (cur_role == "WORKSHOP_MANAGER" and in_my_scope)
            records.append(d)

        res['records'] = records
        return jsonify(res)
    finally:
        db.close()


@data_bp.route("/workshops", methods=["POST"])
@data_bp.route("/workshops/<path:workshop_code>", methods=["PUT"])
def upsert_workshop_matrix(workshop_code=None):
    """新增或更新车间及管理矩阵（支持多直接组长、三级汇报线、事业部与成本中心维护，并自动同步 SysUser 角色）"""
    from app.services.workshop_ledger_service import (
        MANAGE_LEVEL_TO_ROLE,
        sync_workshop_manager_user_roles,
    )
    from app.api.report import _get_current_report_user
    from app.services.aphr_service import resolve_operator_personnel_scope
    data = request.get_json(silent=True) or {}
    wcode = (workshop_code or data.get("workshop_code") or data.get("workshop_name") or "").strip()
    if not wcode:
        return jsonify({"error": "车间名称/编码不能为空"}), 400

    db = SessionLocal()
    try:
        # 权限校验：班组长/车间经理仅可编辑自己管辖的车间；新增车间需经理及以上或管理员
        cur_user = _get_current_report_user(db)
        if cur_user and cur_user.role not in ("SYS_ADMIN", "PLANT_DIRECTOR"):
            scope = resolve_operator_personnel_scope(db, cur_user)
            allowed_ws = scope.get("allowed_workshops") or set()
            if request.method == "POST" and not workshop_code:
                return jsonify({"error": "仅系统管理员或总监可新增车间"}), 403
            if wcode not in allowed_ws:
                return jsonify({"error": f"您无权维护车间【{wcode}】，仅可编辑自己管辖的车间信息"}), 403
        ws_obj = db.query(md.BaseWorkshop).filter(md.BaseWorkshop.workshop_code == wcode).first()
        if not ws_obj:
            ws_obj = md.BaseWorkshop(workshop_code=wcode, workshop_name=wcode)
            db.add(ws_obj)

        ws_obj.workshop_name = (data.get("workshop_name") or wcode).strip()
        if "business_units" in data:
            bu = data["business_units"]
            ws_obj.business_units = ",".join(bu) if isinstance(bu, list) else (str(bu or "").strip() or None)
        if "cost_centers" in data:
            cc = data["cost_centers"]
            ws_obj.cost_centers = ",".join(cc) if isinstance(cc, list) else (str(cc or "").strip() or None)
        if "sap_work_center_code" in data:
            ws_obj.sap_work_center_code = str(data.get("sap_work_center_code") or "").strip() or None
        if "efficiency_coefficient" in data:
            raw_coef = data.get("efficiency_coefficient")
            if raw_coef is None or str(raw_coef).strip() == "":
                ws_obj.efficiency_coefficient = None
            else:
                try:
                    ws_obj.efficiency_coefficient = round(float(raw_coef), 4)
                except Exception:
                    return jsonify({"error": "效率系数必须为有效数字"}), 400
        if "is_active" in data:
            ws_obj.is_active = bool(data["is_active"])

        # 解析人员工号与姓名（支持传工号或姓名）
        def _resolve_emp(raw_id, raw_name):
            rid = str(raw_id or "").strip()
            rnm = str(raw_name or "").strip()
            if not rid and not rnm:
                return None, None
            emp = None
            if rid:
                emp = db.query(md.BaseEmployee).filter(md.BaseEmployee.employee_id == rid).first()
            if not emp and rnm:
                emp = (
                    db.query(md.BaseEmployee)
                    .filter(md.BaseEmployee.name == rnm, md.BaseEmployee.status == '在职')
                    .first()
                )
            if emp:
                return emp.employee_id, emp.name
            return rid or None, rnm or None

        if "supervisor_id" in data or "supervisor_name" in data:
            ws_obj.supervisor_id, ws_obj.supervisor_name = _resolve_emp(data.get("supervisor_id"), data.get("supervisor_name"))
        if "manager_id" in data or "manager_name" in data:
            ws_obj.manager_id, ws_obj.manager_name = _resolve_emp(data.get("manager_id"), data.get("manager_name"))
        if "dept_head_id" in data or "dept_head_name" in data:
            ws_obj.dept_head_id, ws_obj.dept_head_name = _resolve_emp(data.get("dept_head_id"), data.get("dept_head_name"))

        db.flush()

        # 更新该车间的管理矩阵
        old_mgrs = db.query(md.BaseWorkshopManager).filter(md.BaseWorkshopManager.workshop_code == wcode).all()
        affected_eids = {m.employee_id for m in old_mgrs if m.employee_id}

        # 如果传入了 direct_leaders，则刷新 DIRECT_LEADER；同时始终刷新三级汇报线
        if "direct_leaders" in data:
            db.query(md.BaseWorkshopManager).filter(
                md.BaseWorkshopManager.workshop_code == wcode,
                md.BaseWorkshopManager.manage_level == 'DIRECT_LEADER',
            ).delete()
            seen_dl = set()
            for item in (data.get("direct_leaders") or []):
                if isinstance(item, dict):
                    dl_id, dl_name = _resolve_emp(item.get("employee_id"), item.get("name"))
                else:
                    dl_id, dl_name = _resolve_emp(str(item), str(item))
                if dl_id and dl_name and dl_id not in seen_dl:
                    seen_dl.add(dl_id)
                    db.add(md.BaseWorkshopManager(
                        workshop_code=wcode,
                        employee_id=dl_id,
                        employee_name=dl_name,
                        manage_level='DIRECT_LEADER',
                        system_role='TEAM_LEADER',
                        source='MANUAL',
                    ))
                    affected_eids.add(dl_id)

        db.query(md.BaseWorkshopManager).filter(
            md.BaseWorkshopManager.workshop_code == wcode,
            md.BaseWorkshopManager.manage_level.in_(['SUPERVISOR', 'MANAGER', 'DEPT_HEAD']),
        ).delete()
        for lvl, pid, pnm in [
            ('SUPERVISOR', ws_obj.supervisor_id, ws_obj.supervisor_name),
            ('MANAGER', ws_obj.manager_id, ws_obj.manager_name),
            ('DEPT_HEAD', ws_obj.dept_head_id, ws_obj.dept_head_name),
        ]:
            if pid and pnm:
                db.add(md.BaseWorkshopManager(
                    workshop_code=wcode,
                    employee_id=pid,
                    employee_name=pnm,
                    manage_level=lvl,
                    system_role=MANAGE_LEVEL_TO_ROLE[lvl],
                    source='MANUAL',
                ))
                affected_eids.add(pid)

        db.flush()
        sync_res = sync_workshop_manager_user_roles(db, employee_ids=affected_eids)
        db.commit()
        return jsonify({"success": True, "workshop_code": wcode, "user_role_sync": sync_res})
    except Exception as e:
        db.rollback()
        return jsonify({"error": f"保存车间矩阵失败: {str(e)}"}), 500
    finally:
        db.close()


@data_bp.route("/workshops/<path:workshop_code>/status", methods=["PATCH"])
def toggle_workshop_status(workshop_code):
    """启用或停用车间（管理员/总监/本车间经理可操作）"""
    from app.api.report import _get_current_report_user
    from app.services.aphr_service import resolve_operator_personnel_scope
    db = SessionLocal()
    try:
        ws = db.query(md.BaseWorkshop).filter(md.BaseWorkshop.workshop_code == workshop_code).first()
        if not ws:
            return jsonify({"error": f"车间不存在：{workshop_code}"}), 404
        cur_user = _get_current_report_user(db)
        if cur_user and cur_user.role not in ("SYS_ADMIN", "PLANT_DIRECTOR"):
            scope = resolve_operator_personnel_scope(db, cur_user)
            allowed_ws = scope.get("allowed_workshops") or set()
            if cur_user.role != "WORKSHOP_MANAGER" or workshop_code not in allowed_ws:
                return jsonify({"error": "无权启停该车间（仅管理员、总监或本车间经理可操作）"}), 403
        data = request.get_json(silent=True) or {}
        if "is_active" in data:
            ws.is_active = bool(data["is_active"])
        else:
            ws.is_active = not bool(ws.is_active)
        db.commit()
        return jsonify({"success": True, "workshop_code": workshop_code, "is_active": bool(ws.is_active)})
    finally:
        db.close()


@data_bp.route("/workshops/<path:workshop_code>/reporting-chain", methods=["GET"])
def get_workshop_reporting_chain_api(workshop_code):
    """获取指定车间的三级汇报线（为空自动跳过）"""
    from app.services.workshop_ledger_service import get_workshop_reporting_chain
    db = SessionLocal()
    try:
        return jsonify(get_workshop_reporting_chain(db, workshop_code=workshop_code))
    finally:
        db.close()


@data_bp.route("/workshop-ledger/import", methods=["POST"])
def import_workshop_ledger_api():
    """导入正式《车间人员台账.xlsx》（默认增量模式供后续事业部补录；传 reset_workshops=true 重置旧车间）"""
    from app.services.workshop_ledger_service import import_workshop_ledger_excel
    if "file" not in request.files:
        return jsonify({"error": "请上传 Excel 文件 (字段名 file)"}), 400
    f = request.files["file"]
    reset_flag = str(request.form.get("reset_workshops") or request.args.get("reset_workshops") or "false").lower() in ("true", "1", "yes")
    try:
        content = f.read()
        report = import_workshop_ledger_excel(content, reset_workshops=reset_flag)
        return jsonify(report)
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400
    except Exception as e:
        return jsonify({"error": f"导入车间人员台账失败: {str(e)}"}), 500


@data_bp.route("/prod-positions", methods=["GET"])
def list_prod_positions():
    """获取本系统生产职位主数据列表（独立于 APHR 职位职级）"""
    db = SessionLocal()
    try:
        rows = (
            db.query(md.BaseProdPosition)
            .order_by(md.BaseProdPosition.sort_order.asc(), md.BaseProdPosition.position_name.asc())
            .all()
        )
        emp_counts = dict(
            db.query(md.BaseEmployee.prod_position, func.count(md.BaseEmployee.employee_id))
            .filter(md.BaseEmployee.status == '在职', md.BaseEmployee.prod_position.isnot(None))
            .group_by(md.BaseEmployee.prod_position)
            .all()
        )
        items = []
        for r in rows:
            d = clean_dict(r.__dict__)
            d["employee_count"] = int(emp_counts.get(r.position_name, 0))
            items.append(d)
        return jsonify({"records": items, "total": len(items)})
    finally:
        db.close()


@data_bp.route("/prod-positions", methods=["POST"])
@data_bp.route("/prod-positions/<position_code>", methods=["PUT"])
def upsert_prod_position(position_code=None):
    """新增或更新本系统生产职位主数据"""
    data = request.get_json(silent=True) or {}
    pname = (data.get("position_name") or "").strip()
    if not pname:
        return jsonify({"error": "职位名称不能为空"}), 400
    db = SessionLocal()
    try:
        pcode = (position_code or data.get("position_code") or "").strip()
        if not pcode:
            cnt = db.query(md.BaseProdPosition).count()
            pcode = f"POS_{cnt + 1:03d}"
        obj = db.query(md.BaseProdPosition).filter(md.BaseProdPosition.position_code == pcode).first()
        if not obj:
            dup = db.query(md.BaseProdPosition).filter(md.BaseProdPosition.position_name == pname).first()
            if dup:
                return jsonify({"error": f"职位名称【{pname}】已存在"}), 400
            obj = md.BaseProdPosition(position_code=pcode, position_name=pname)
            db.add(obj)
        else:
            old_name = obj.position_name
            obj.position_name = pname
            if old_name != pname:
                db.query(md.BaseEmployee).filter(md.BaseEmployee.prod_position == old_name).update(
                    {md.BaseEmployee.prod_position: pname}, synchronize_session=False
                )
        obj.default_role_code = (data.get("default_role_code") or "").strip() or None
        obj.sort_order = int(data.get("sort_order") or 0)
        obj.is_active = bool(data.get("is_active", True))
        obj.remark = (data.get("remark") or "").strip() or None
        db.commit()
        return jsonify({"success": True, "record": clean_dict(obj.__dict__)})
    except Exception as e:
        db.rollback()
        return jsonify({"error": f"保存职位主数据失败: {str(e)}"}), 500
    finally:
        db.close()


@data_bp.route("/prod-positions/<position_code>", methods=["DELETE"])
def delete_prod_position(position_code):
    db = SessionLocal()
    try:
        obj = db.query(md.BaseProdPosition).filter(md.BaseProdPosition.position_code == position_code).first()
        if not obj:
            return jsonify({"error": "未找到该职位"}), 404
        in_use = db.query(md.BaseEmployee).filter(md.BaseEmployee.prod_position == obj.position_name).count()
        if in_use > 0:
            return jsonify({"error": f"该职位下仍有 {in_use} 名员工，无法删除（可改为停用）"}), 400
        db.delete(obj)
        db.commit()
        return jsonify({"success": True})
    finally:
        db.close()


@data_bp.route("/workshop-aliases", methods=["GET"])
def list_workshop_aliases():
    """获取外部车间名称对照表（APHR上岗证/钉钉/SAP -> 正式车间）"""
    db = SessionLocal()
    try:
        source_system = (request.args.get("source_system") or "").strip()
        workshop_code = (request.args.get("workshop_code") or "").strip()
        q = db.query(md.BaseWorkshopAlias)
        if source_system:
            q = q.filter(md.BaseWorkshopAlias.source_system == source_system)
        if workshop_code:
            q = q.filter(md.BaseWorkshopAlias.workshop_code == workshop_code)
        rows = q.order_by(md.BaseWorkshopAlias.workshop_code.asc(), md.BaseWorkshopAlias.external_workshop_name.asc()).all()

        # 同时统计 APHR 上岗证中出现的所有外部车间名，便于前端下拉选择未映射项
        aphr_ws_names = sorted({
            str(w).strip()
            for (w,) in db.query(md.BaseEmployeeSkill.workshop_name).distinct().all()
            if w and str(w).strip()
        })
        return jsonify({
            "records": [clean_dict(r.__dict__) for r in rows],
            "total": len(rows),
            "aphr_workshop_candidates": aphr_ws_names,
        })
    finally:
        db.close()


@data_bp.route("/workshop-aliases", methods=["POST"])
def create_workshop_alias():
    """新增外部车间名称对照关系"""
    data = request.get_json(silent=True) or {}
    source_system = (data.get("source_system") or "APHR_PERMIT").strip()
    ext_name = (data.get("external_workshop_name") or "").strip()
    ws_code = (data.get("workshop_code") or "").strip()
    remark = (data.get("remark") or "").strip() or None
    if not ext_name or not ws_code:
        return jsonify({"error": "外部车间名称和正式车间编码均不能为空"}), 400
    db = SessionLocal()
    try:
        if not db.query(md.BaseWorkshop).filter(md.BaseWorkshop.workshop_code == ws_code).first():
            return jsonify({"error": f"正式车间【{ws_code}】不存在"}), 404
        exists = (
            db.query(md.BaseWorkshopAlias)
            .filter(
                md.BaseWorkshopAlias.source_system == source_system,
                md.BaseWorkshopAlias.external_workshop_name == ext_name,
                md.BaseWorkshopAlias.workshop_code == ws_code,
            )
            .first()
        )
        if exists:
            exists.remark = remark
            db.commit()
            return jsonify({"success": True, "record": clean_dict(exists.__dict__)})
        obj = md.BaseWorkshopAlias(
            source_system=source_system,
            external_workshop_name=ext_name,
            workshop_code=ws_code,
            remark=remark,
        )
        db.add(obj)
        db.commit()
        return jsonify({"success": True, "record": clean_dict(obj.__dict__)})
    except Exception as e:
        db.rollback()
        return jsonify({"error": f"保存车间对照关系失败: {str(e)}"}), 500
    finally:
        db.close()


@data_bp.route("/workshop-aliases/<int:alias_id>", methods=["DELETE"])
def delete_workshop_alias(alias_id):
    db = SessionLocal()
    try:
        obj = db.query(md.BaseWorkshopAlias).filter(md.BaseWorkshopAlias.id == alias_id).first()
        if not obj:
            return jsonify({"error": "未找到该对照记录"}), 404
        db.delete(obj)
        db.commit()
        return jsonify({"success": True})
    finally:
        db.close()


@data_bp.route("/employees/<employee_id>/prod-profile", methods=["PUT"])
def update_employee_prod_profile(employee_id):
    """在线维护单个员工的本系统生产属性（职位、正式车间、成本中心、生产归属部门、是否开通班组长权限）"""
    from app.services.workshop_ledger_service import sync_workshop_manager_user_roles
    data = request.get_json(silent=True) or {}
    db = SessionLocal()
    try:
        emp = db.query(md.BaseEmployee).filter(md.BaseEmployee.employee_id == employee_id).first()
        if not emp:
            return jsonify({"error": "未找到该员工"}), 404
        if "prod_position" in data:
            emp.prod_position = str(data.get("prod_position") or "").strip() or None
        if "prod_dept_name" in data:
            emp.prod_dept_name = str(data.get("prod_dept_name") or "").strip() or None
        if "cost_center" in data:
            emp.cost_center = str(data.get("cost_center") or "").strip() or None
        if "workshop_code" in data:
            emp.workshop_code = str(data.get("workshop_code") or "").strip() or None
            emp.workshop_source = "MANUAL" if emp.workshop_code else "APHR"
        if "has_leader_auth" in data:
            emp.has_leader_auth = bool(data["has_leader_auth"])
            # 若开启/关闭班组长权限且已有正式车间，自动同步到管理矩阵
            wcode = (emp.workshop_code or "").split(",")[0].strip()
            if wcode and db.query(md.BaseWorkshop).filter(md.BaseWorkshop.workshop_code == wcode).first():
                existing_dl = (
                    db.query(md.BaseWorkshopManager)
                    .filter(
                        md.BaseWorkshopManager.workshop_code == wcode,
                        md.BaseWorkshopManager.employee_id == emp.employee_id,
                        md.BaseWorkshopManager.manage_level == 'DIRECT_LEADER',
                    )
                    .first()
                )
                if emp.has_leader_auth and not existing_dl:
                    db.add(md.BaseWorkshopManager(
                        workshop_code=wcode,
                        employee_id=emp.employee_id,
                        employee_name=emp.name,
                        manage_level='DIRECT_LEADER',
                        system_role='TEAM_LEADER',
                        source='MANUAL',
                    ))
                elif not emp.has_leader_auth and existing_dl:
                    db.delete(existing_dl)
        db.flush()
        sync_workshop_manager_user_roles(db, employee_ids={emp.employee_id})
        db.commit()
        return jsonify({"success": True, "record": clean_dict(emp.__dict__)})
    except Exception as e:
        db.rollback()
        return jsonify({"error": f"更新员工生产信息失败: {str(e)}"}), 500
    finally:
        db.close()

@data_bp.route("/defect-reasons", methods=["GET"])
def get_defect_reasons():
    db = SessionLocal()
    try:
        q = db.query(md.BaseDefectReason)
        res = paginate(q)
        res['records'] = [clean_dict(r) for r in res['records']]
        return jsonify(res)
    finally:
        db.close()

@data_bp.route("/material-groups", methods=["GET"])
def get_material_groups():
    db = SessionLocal()
    try:
        q = db.query(md.BaseMaterialGroup)
        keyword = request.args.get('keyword', '')
        if keyword:
            q = q.filter(or_(md.BaseMaterialGroup.group_code.like(f"%{keyword}%"), md.BaseMaterialGroup.group_name.like(f"%{keyword}%")))
        res = paginate(q)
        res['records'] = [clean_dict(r) for r in res['records']]
        return jsonify(res)
    finally:
        db.close()

@data_bp.route("/routings", methods=["GET"])
def get_routings():
    db = SessionLocal()
    try:
        q = db.query(md.BaseRouting)
        factory_no = request.args.get('factory_no', '').strip()
        data_source = request.args.get('data_source', '').strip()
        keyword = request.args.get('keyword', '').strip()
        if factory_no:
            q = q.filter(md.BaseRouting.factory_no == factory_no)
        if data_source:
            q = q.filter(md.BaseRouting.data_source == data_source)
        if keyword:
            q = q.filter(or_(
                md.BaseRouting.routing_code.like(f"%{keyword}%"),
                md.BaseRouting.sap_routing_code.like(f"%{keyword}%"),
                md.BaseRouting.routing_name.like(f"%{keyword}%"),
                md.BaseRouting.material_code.like(f"%{keyword}%"),
                md.BaseRouting.source_order_no.like(f"%{keyword}%"),
            ))
        q = q.order_by(md.BaseRouting.factory_no.asc(), md.BaseRouting.material_code.asc())
        res = paginate(q)
        res['records'] = [clean_dict(r) for r in res['records']]
        return jsonify(res)
    finally:
        db.close()


@data_bp.route("/routings/<path:routing_code>/details", methods=["GET"])
def get_routing_details(routing_code):
    db = SessionLocal()
    try:
        items = (
            db.query(md.BaseRoutingDetail)
            .filter(md.BaseRoutingDetail.routing_code == routing_code)
            .order_by(md.BaseRoutingDetail.step_seq.asc())
            .all()
        )
        return jsonify({"routing_code": routing_code, "records": [clean_dict(i.__dict__) for i in items]})
    finally:
        db.close()


@data_bp.route("/processes", methods=["GET"])
def get_processes():
    db = SessionLocal()
    try:
        q = db.query(prod.BaseProcess)
        factory_no = request.args.get('factory_no', '').strip()
        data_source = request.args.get('data_source', '').strip()
        keyword = request.args.get('keyword', '').strip()
        if factory_no:
            q = q.filter(prod.BaseProcess.factory_no == factory_no)
        if data_source:
            q = q.filter(prod.BaseProcess.data_source == data_source)
        if keyword:
            routing_proc_codes = [
                r[0]
                for r in db.query(md.BaseRoutingDetail.process_code)
                .filter(or_(
                    md.BaseRoutingDetail.routing_code.like(f"%{keyword}%"),
                    md.BaseRoutingDetail.material_code.like(f"%{keyword}%"),
                ))
                .distinct()
                .all()
                if r[0]
            ]
            conds = [
                prod.BaseProcess.process_code.like(f"%{keyword}%"),
                prod.BaseProcess.process_name.like(f"%{keyword}%"),
                prod.BaseProcess.work_center_code.like(f"%{keyword}%"),
                prod.BaseProcess.work_center_name.like(f"%{keyword}%"),
                prod.BaseProcess.standard_text_key.like(f"%{keyword}%"),
            ]
            if routing_proc_codes:
                conds.append(prod.BaseProcess.process_code.in_(routing_proc_codes))
            q = q.filter(or_(*conds))
        q = q.order_by(prod.BaseProcess.factory_no.asc(), prod.BaseProcess.work_center_code.asc(), prod.BaseProcess.process_code.asc())
        res = paginate(q)
        res['records'] = [clean_dict(r) for r in res['records']]
        return jsonify(res)
    finally:
        db.close()


@data_bp.route("/boms", methods=["GET"])
def get_boms():
    db = SessionLocal()
    try:
        q = db.query(md.BaseBom)
        factory_no = request.args.get('factory_no', '').strip()
        data_source = request.args.get('data_source', '').strip()
        keyword = request.args.get('keyword', '').strip()
        if factory_no:
            q = q.filter(md.BaseBom.factory_no == factory_no)
        if data_source:
            q = q.filter(md.BaseBom.data_source == data_source)
        if keyword:
            q = q.filter(or_(
                md.BaseBom.product_code.like(f"%{keyword}%"),
                md.BaseBom.component_code.like(f"%{keyword}%"),
                md.BaseBom.bom_code.like(f"%{keyword}%"),
                md.BaseBom.alt_group.like(f"%{keyword}%"),
                md.BaseBom.source_order_no.like(f"%{keyword}%"),
            ))
        q = q.order_by(md.BaseBom.factory_no.asc(), md.BaseBom.product_code.asc(), md.BaseBom.operation_line.asc(), md.BaseBom.component_line.asc())
        res = paginate(q)
        res['records'] = [clean_dict(r) for r in res['records']]
        return jsonify(res)
    finally:
        db.close()

from flask import send_file
import pandas as pd
import io

# Generic Import/Export Map
TAB_MODEL_MAP = {
    "materials": md.BaseMaterial,
    "production-orders": prod.BizProductionOrder,
    "employees": md.BaseEmployee,
    "workshops": md.BaseWorkshop,
    "defect-reasons": md.BaseDefectReason,
    "material-groups": md.BaseMaterialGroup,
    "routings": md.BaseRouting,
    "processes": prod.BaseProcess,
    "boms": md.BaseBom,
    "confirmations": prod.BizProductionConfirmation,
    "attendances": prod.BizEmployeeAttendance
}

TEMPLATE_CONFIG = {
    "material-groups": {
        "filename": "物料组导入模板.xlsx",
        "sample": [
            {"本地物料组编码": "C.DF.02A", "SAP对照码": "D.0B.0QE-1", "物料组名称": "PIONEER球囊扩张导管（国内）PI11515"},
            {"本地物料组编码": "N.0.0499", "SAP对照码": "D.0B.0QE-1", "物料组名称": "FB2封口标签"}
        ]
    },
    "routings": {
        "filename": "工艺路线导入模板.xlsx",
        "sample": [
            {"路线编码": "OMP0010", "SAP对照码": "D.0B.13E-1", "路线名称": "中包装", "关联物料": "C.DF.26A", "版本": "/"},
            {"路线编码": "OMP0006", "SAP对照码": "C.DF.26A", "路线名称": "灭菌装箱", "关联物料": "/", "版本": "/"}
        ]
    },
    "confirmations": {
        "filename": "确认报工导入模板.xlsx",
        "sample": [{
            "工厂": "4110", "工作中心": "BT003", "生产单号": "13551286", "品号": "D.0B.0RE-1",
            "工序ID": "OMP0010", "工序名称": "中包装", "合格品数": 152, "报废品数": 0,
            "报工工时": 3, "生产批次号": "260", "更新人编号": "hulx", "更新人名称": "胡兰心",
            "lbl_fb_id": "6AB54AEB362CF20100003283", "报工日期": "2026-09-24"
        }]
    },
    "boms": {
        "filename": "BOM档案导入模板.xlsx",
        "sample": [
            {"BOM编码": "10", "父件编码": "D.0B.13E-1", "子件编码": "C.DF.26A", "用量": 1.0, "替代物料同行号": "A1"},
            {"BOM编码": "10", "父件编码": "D.0B.13E-1", "子件编码": "N.0.0499", "用量": 1.0, "替代物料同行号": "A1"}
        ]
    },
    "materials": {
        "filename": "物料档案导入模板.xlsx",
        "sample": [{
            "物料编码": "C.DF.26A", "物料描述": "PIONEER球囊扩张导管（国内）PI13020",
            "所属车间": "中包装车间", "效率系数": 0.172,
            "物料组": "D.0B.13E-1", "基本单位": "PCS", "特定工厂状态": "01",
            "有效起始期": "2026-01-01", "安全库存": 100, "库存默认地点": "W01"
        }]
    },
    "production-orders": {
        "filename": "生产订单导入模板.xlsx",
        "sample": [{
            "订单编号": "13551286", "物料编码": "D.0B.0RE-1", "目标数量": 500,
            "计划开始时间": "2026-09-24 08:00:00", "计划结束时间": "2026-09-24 18:00:00",
            "状态": "RELEASED", "工艺路线": "OMP0010"
        }]
    },
    "employees": {
        "filename": "员工档案导入模板.xlsx",
        "sample": [{
            "工号": "hulx", "姓名": "胡兰心", "车间": "BT003",
            "健康证状态/有效期": "有效", "上岗证状态/有效期": "有效", "技能矩阵": "中包装"
        }]
    },
    "workshops": {
        "filename": "车间档案导入模板.xlsx",
        "sample": [{
            "车间编码": "BT003", "车间名称": "中包装车间",
            "SAP工作中心对照": "BT003", "负责人ID": "hulx"
        }]
    },
    "defect-reasons": {
        "filename": "不良原因导入模板.xlsx",
        "sample": [{
            "本地不良代码": "DEF-01", "SAP不良代码": "SAP-01",
            "不良名称": "封口破损", "描述": "外包装袋封口处漏气"
        }]
    },
    "processes": {
        "filename": "工序档案导入模板.xlsx",
        "sample": [{
            "工序代码": "10", "工序名称": "中包装", "所需技能": "PI中包装",
            "标准工时(秒)": 107, "绑定的BOM编码": "10"
        }]
    },
    "attendances": {
        "filename": "考勤记录导入模板.xlsx",
        "sample": [{
            "工作日期": "2026-09-24", "工号": "hulx", "排班班次": "早班",
            "是否节假日": "否", "实际签到": "2026-09-24 08:00:00", "实际签退": "2026-09-24 17:00:00",
            "实际工时": 8.0, "出勤类型": "正常", "考勤状态": "正常", "核算加班(H)": 0.0
        }]
    }
}

REVERSE_HEADER_MAPPING = {
    "materials": {
        "factory_no": "工厂编码", "material_code": "物料编码", "material_desc": "物料描述",
        "workshop_code": "所属车间", "efficiency_coefficient": "效率系数",
        "dimension": "大小/量纲", "material_group_code": "物料组", "material_group_desc": "物料组描述",
        "material_type": "物料类型", "base_uom": "基本单位", "plant_status": "特定工厂状态",
        "purchase_type": "采购类型", "special_purchase_type": "特殊采购类",
        "serial_number_profile": "序列号参数", "valid_from": "有效起始期",
        "sap_change_date": "SAP修改日期", "min_shelf_life": "最小剩余货架寿命",
        "total_shelf_life": "总货架寿命", "inspection_required": "是否需检验",
        "is_deleted_in_sap": "SAP删除标记", "safety_stock": "安全库存",
        "default_storage_loc": "库存默认地点", "data_source": "数据来源"
    },
    "production-orders": {
        "order_code": "订单编号", "material_code": "物料编码", "target_quantity": "目标数量",
        "plan_start_time": "计划开始时间", "plan_end_time": "计划结束时间", "status": "状态",
        "routing_code": "工艺路线"
    },
    "confirmations": {
        "order_code": "生产单号", "material_code": "品号", "work_center_code": "工作中心",
        "batch_no": "生产批次号", "yield_quantity": "合格品数", "scrap_quantity": "报废品数",
        "confirmation_no": "lbl_fb_id", "plant": "工厂", "exec_datetime": "报工日期",
        "process_code": "工序ID", "process_name": "工序名称", "employee_id": "更新人编号",
        "employee_name": "更新人名称", "work_hours": "报工工时"
    },
    "employees": {
        "employee_id": "工号", "name": "姓名", "status": "在职状态", "department_name": "所属部门",
        "direct_manager_name": "直属上级", "direct_manager_id": "直属上级工号",
        "department_head_name": "部门负责人", "department_head_id": "部门负责人工号",
        "bu_head_name": "事业部负责人", "bu_head_id": "事业部负责人工号",
        "workshop_code": "车间", "health_cert_status": "健康证状态", "work_cert_status": "上岗证状态", "skills": "技能矩阵"
    },
    "workshops": {
        "workshop_code": "车间编码", "workshop_name": "车间名称", "sap_work_center_code": "SAP工作中心对照",
        "manager_id": "负责人ID"
    },
    "defect-reasons": {
        "defect_code": "本地不良代码", "sap_defect_code": "SAP不良代码", "defect_name": "不良名称",
        "description": "描述"
    },
    "material-groups": {
        "group_code": "本地物料组编码", "sap_group_code": "SAP对照码", "group_name": "物料组名称",
        "data_source": "数据来源"
    },
    "routings": {
        "factory_no": "工厂编码", "routing_code": "路线编码", "sap_routing_code": "SAP工艺路线组",
        "routing_name": "路线名称", "material_code": "关联物料", "group_counter": "计数器",
        "version": "版本", "source_order_no": "来源订单号", "data_source": "数据来源"
    },
    "processes": {
        "factory_no": "工厂编码", "process_code": "工序代码", "work_center_code": "工作中心",
        "work_center_name": "工作中心描述", "standard_text_key": "标准文本码",
        "process_name": "工序名称", "standard_time_min": "标准工时(分)",
        "standard_time_sec": "标准工时(秒)", "required_skills": "所需技能",
        "bound_bom_code": "绑定的BOM编码", "data_source": "数据来源"
    },
    "boms": {
        "factory_no": "工厂编码", "bom_code": "BOM编码", "product_code": "父件编码",
        "operation_line": "投料工序行", "component_line": "组件行号", "component_code": "子件编码",
        "quantity": "单件用量", "unit": "单位", "alt_group": "替代物料同行号",
        "is_alternative": "备选替代料", "is_phantom": "虚拟件", "is_backflush": "反冲标识",
        "storage_location": "发料库位", "source_order_no": "来源订单号", "data_source": "数据来源"
    },
    "attendances": {
        "attendance_date": "工作日期", "employee_id": "工号", "shift_code": "排班班次",
        "is_holiday": "是否节假日", "actual_punch_in": "实际签到", "actual_punch_out": "实际签退",
        "actual_work_hours": "实际工时", "attendance_type": "出勤类型", "attendance_status": "考勤状态",
        "calculated_overtime": "核算加班(H)"
    }
}

@data_bp.route("/confirmations", methods=["GET"])
def get_confirmations():
    db = SessionLocal()
    try:
        q = db.query(prod.BizProductionConfirmation)
        keyword = (request.args.get('keyword') or '').strip()
        factory_no = (request.args.get('factory_no') or request.args.get('plant') or '').strip()
        data_source = (request.args.get('data_source') or '').strip()
        valid_only = (request.args.get('valid_only') or '').strip().lower() in ('1', 'true', 'yes')
        view_mode = (request.args.get('view_mode') or 'merged').strip().lower()  # merged(默认按订单+工序合并数量和工时) | raw(SAP原始流水)

        if factory_no:
            q = q.filter(prod.BizProductionConfirmation.plant == factory_no)
        if data_source:
            q = q.filter(prod.BizProductionConfirmation.data_source == data_source)
        if valid_only or view_mode == 'merged':
            q = q.filter(
                or_(prod.BizProductionConfirmation.reversed_flag.is_(None), prod.BizProductionConfirmation.reversed_flag.in_(['', 'N', '0'])),
                or_(prod.BizProductionConfirmation.cancel_flag.is_(None), prod.BizProductionConfirmation.cancel_flag.in_(['', 'N', '0'])),
            )
        if keyword:
            q = q.filter(or_(
                prod.BizProductionConfirmation.order_code.like(f"%{keyword}%"),
                prod.BizProductionConfirmation.material_code.like(f"%{keyword}%"),
                prod.BizProductionConfirmation.confirmation_no.like(f"%{keyword}%"),
                prod.BizProductionConfirmation.work_center_code.like(f"%{keyword}%"),
                prod.BizProductionConfirmation.employee_name.like(f"%{keyword}%"),
                prod.BizProductionConfirmation.process_name.like(f"%{keyword}%"),
            ))

        if view_mode == 'merged':
            page = max(1, int(request.args.get('page', 1)))
            page_size = min(200, max(10, int(request.args.get('size') or request.args.get('page_size') or 20)))
            grouped = (
                q.with_entities(
                    prod.BizProductionConfirmation.plant.label("plant"),
                    prod.BizProductionConfirmation.order_code.label("order_code"),
                    prod.BizProductionConfirmation.operation_activity.label("operation_activity"),
                    func.max(prod.BizProductionConfirmation.material_code).label("material_code"),
                    func.max(prod.BizProductionConfirmation.process_name).label("process_name"),
                    func.max(prod.BizProductionConfirmation.work_center_code).label("work_center_code"),
                    func.sum(prod.BizProductionConfirmation.yield_quantity).label("yield_quantity"),
                    func.sum(prod.BizProductionConfirmation.scrap_quantity).label("scrap_quantity"),
                    func.max(prod.BizProductionConfirmation.confirmation_unit).label("confirmation_unit"),
                    func.max(prod.BizProductionConfirmation.unit).label("unit"),
                    func.sum(prod.BizProductionConfirmation.work_hours).label("work_hours"),
                    func.max(prod.BizProductionConfirmation.work_hours_unit).label("work_hours_unit"),
                    func.max(prod.BizProductionConfirmation.final_confirmation).label("final_confirmation"),
                    func.max(prod.BizProductionConfirmation.confirmation_no).label("confirmation_no"),
                    func.count(prod.BizProductionConfirmation.id).label("merged_count"),
                    func.max(prod.BizProductionConfirmation.posting_date).label("posting_date"),
                    func.max(prod.BizProductionConfirmation.exec_datetime).label("exec_datetime"),
                    func.max(prod.BizProductionConfirmation.employee_name).label("employee_name"),
                    func.max(prod.BizProductionConfirmation.deviation_reason_desc).label("deviation_reason_desc"),
                    func.max(prod.BizProductionConfirmation.data_source).label("data_source"),
                )
                .group_by(
                    prod.BizProductionConfirmation.plant,
                    prod.BizProductionConfirmation.order_code,
                    prod.BizProductionConfirmation.operation_activity,
                )
            )
            total = db.query(func.count()).select_from(grouped.subquery()).scalar() or 0
            rows = (
                grouped.order_by(func.max(prod.BizProductionConfirmation.exec_datetime).desc(), prod.BizProductionConfirmation.order_code.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
                .all()
            )
            recs = []
            for r in rows:
                recs.append({
                    "plant": r.plant,
                    "order_code": r.order_code,
                    "operation_activity": r.operation_activity,
                    "material_code": r.material_code,
                    "process_name": r.process_name,
                    "work_center_code": r.work_center_code,
                    "yield_quantity": float(r.yield_quantity or 0),
                    "scrap_quantity": float(r.scrap_quantity or 0),
                    "confirmation_unit": r.confirmation_unit,
                    "unit": r.unit,
                    "work_hours": float(r.work_hours or 0),
                    "work_hours_unit": r.work_hours_unit or "MIN",
                    "final_confirmation": r.final_confirmation,
                    "confirmation_no": r.confirmation_no,
                    "counter": f"合并{r.merged_count}笔",
                    "merged_count": int(r.merged_count or 1),
                    "posting_date": str(r.posting_date) if r.posting_date else "",
                    "exec_datetime": r.exec_datetime.isoformat() if hasattr(r.exec_datetime, 'isoformat') else (str(r.exec_datetime) if r.exec_datetime else ""),
                    "employee_name": r.employee_name,
                    "reversed_flag": "N",
                    "cancel_flag": "N",
                    "deviation_reason_desc": r.deviation_reason_desc,
                    "data_source": r.data_source,
                })
            return jsonify({"total": total, "page": page, "page_size": page_size, "records": recs, "view_mode": "merged"})

        q = q.order_by(prod.BizProductionConfirmation.exec_datetime.desc(), prod.BizProductionConfirmation.id.desc())
        res = paginate(q)
        res['records'] = [clean_dict(r) for r in res['records']]
        res['view_mode'] = 'raw'
        return jsonify(res)
    finally:
        db.close()

@data_bp.route("/<tab_name>/export", methods=["GET"])
def export_data(tab_name):
    if tab_name not in TAB_MODEL_MAP:
        return jsonify({"error": "Invalid tab"}), 400
        
    model = TAB_MODEL_MAP[tab_name]
    is_template = request.args.get('template') == '1'
    
    db = SessionLocal()
    try:
        if is_template:
            if tab_name in TEMPLATE_CONFIG:
                cfg = TEMPLATE_CONFIG[tab_name]
                df = pd.DataFrame(cfg['sample'])
                filename = cfg.get('filename', f"{tab_name}_template.xlsx")
            else:
                cols = [c.name for c in model.__table__.columns if c.name not in ['id', 'created_at']]
                df = pd.DataFrame(columns=cols)
                filename = f"{tab_name}_template.xlsx"
        else:
            q = db.query(model)
            if tab_name == 'employees':
                q = _apply_employee_filters(q, db, request.args)
            else:
                factory_no = request.args.get('factory_no', '').strip()
                if factory_no and hasattr(model, 'factory_no'):
                    q = q.filter(model.factory_no == factory_no)
            items = q.limit(50000).all()
            data = [clean_dict(item.__dict__) for item in items]
            df = pd.DataFrame(data)
            if tab_name in REVERSE_HEADER_MAPPING:
                df.rename(columns=REVERSE_HEADER_MAPPING[tab_name], inplace=True)
            filename = f"{tab_name}.xlsx"
            
        out = io.BytesIO()
        with pd.ExcelWriter(out, engine='openpyxl') as writer:
            df.to_excel(writer, index=False)
            
        out.seek(0)
        return send_file(out, download_name=filename, as_attachment=True)
    finally:
        db.close()

@data_bp.route("/<tab_name>/import", methods=["POST"])
def import_data(tab_name):
    if tab_name not in TAB_MODEL_MAP:
        return jsonify({"error": "Invalid tab"}), 400
        
    if 'file' not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
        
    file = request.files['file']
    model = TAB_MODEL_MAP[tab_name]
    
    try:
        import pandas as pd
        import math
        
        df = pd.read_excel(file)
        
        # Apply tab-specific header override first
        if tab_name in TAB_HEADER_OVERRIDE:
            df.rename(columns=TAB_HEADER_OVERRIDE[tab_name], inplace=True)
            
        # Rename columns based on global mapping
        df.rename(columns=HEADER_MAPPING, inplace=True)
        # Lowercase and strip
        df.columns = [str(c).strip().lower() for c in df.columns]
        
        # Deduplicate column names if any alias produced duplicates
        df = df.loc[:, ~df.columns.duplicated(keep='first')]
        
        if 'id' in df.columns:
            df.drop(columns=['id'], inplace=True)
            
        # Keep only columns that exist in the model
        model_cols = [c.name for c in model.__table__.columns]
        valid_cols = [c for c in df.columns if c in model_cols]
        if not valid_cols:
            return jsonify({"error": "No valid columns found in the uploaded file"}), 400
            
        df = df[valid_cols]
        
        # Handle nan -> None
        df = df.where(pd.notnull(df), None)
        
        records = df.to_dict(orient='records')
        
        # Determine column types from model
        bool_cols = {c.name for c in model.__table__.columns if str(c.type).upper().startswith('BOOL')}
        string_cols = {c.name for c in model.__table__.columns if 'VARCHAR' in str(c.type).upper() or 'TEXT' in str(c.type).upper() or 'STRING' in str(c.type).upper()}
        datetime_cols = {c.name for c in model.__table__.columns if 'DATETIME' in str(c.type).upper() or 'TIMESTAMP' in str(c.type).upper()}
        date_cols = {c.name for c in model.__table__.columns if str(c.type).upper().startswith('DATE')}

        import datetime

        # Universal value sanitizer
        for rec in records:
            # Extract date reference if available
            date_ref = None
            for d_key in ['attendance_date', 'exec_datetime', 'valid_from']:
                if rec.get(d_key):
                    d_val = rec[d_key]
                    if isinstance(d_val, (pd.Timestamp, datetime.date, datetime.datetime)):
                        date_ref = d_val.strftime('%Y-%m-%d')
                    elif str(d_val).strip() and str(d_val).strip() not in ['/', '-']:
                        date_ref = str(d_val).split(' ')[0].strip()
                    break

            for k, v in list(rec.items()):
                # Handle NaN / null placeholders
                if isinstance(v, float) and math.isnan(v):
                    rec[k] = None
                elif v in ['/', '-', 'NaN', 'nan', 'NULL', 'null', '']:
                    rec[k] = None
                    
                # Handle Booleans (e.g. 是/否, Y/N, True/False)
                elif k in bool_cols:
                    if isinstance(v, str):
                        rec[k] = True if v.strip() in ['是', 'Y', 'y', 'true', 'True', '1'] else False
                    else:
                        rec[k] = bool(v)
                        
                # Handle Time/Datetime
                elif isinstance(v, datetime.time):
                    if date_ref:
                        rec[k] = f"{date_ref} {v.strftime('%H:%M:%S')}"
                    else:
                        rec[k] = None
                elif isinstance(v, (pd.Timestamp, datetime.datetime)):
                    if k in date_cols:
                        rec[k] = v.strftime('%Y-%m-%d')
                    else:
                        rec[k] = v.strftime('%Y-%m-%d %H:%M:%S')
                elif isinstance(v, datetime.date):
                    rec[k] = v.strftime('%Y-%m-%d')
                    
                # Handle Strings (e.g. integer employee_id 404201195 -> '404201195')
                elif k in string_cols:
                    if isinstance(v, (int, float)):
                        if isinstance(v, float) and v.is_integer():
                            rec[k] = str(int(v))
                        else:
                            rec[k] = str(v)
                    elif isinstance(v, str):
                        rec[k] = v.strip()
                        
                # Handle JSON strings
                elif isinstance(v, str) and (v.strip().startswith('{') or v.strip().startswith('[')):
                    import json
                    try:
                        rec[k] = json.loads(v)
                    except:
                        pass
                        
            # Auto-calculate actual_work_hours if attendances and missing
            if tab_name == 'attendances':
                if rec.get('actual_work_hours') is None or rec.get('actual_work_hours') == 0:
                    pin = rec.get('actual_punch_in')
                    pout = rec.get('actual_punch_out')
                    if pin and pout:
                        try:
                            t1 = datetime.datetime.fromisoformat(str(pin))
                            t2 = datetime.datetime.fromisoformat(str(pout))
                            hrs = round((t2 - t1).total_seconds() / 3600.0, 2)
                            rec['actual_work_hours'] = max(0, hrs)
                        except:
                            pass
                        
        # Ensure default factory_no / data_source for manual Excel imports
        if tab_name in ('materials', 'processes', 'routings', 'boms'):
            for rec in records:
                if not rec.get('factory_no'):
                    rec['factory_no'] = '4110'
                if not rec.get('data_source'):
                    rec['data_source'] = 'MANUAL'
                if tab_name == 'boms':
                    if rec.get('operation_line') is None:
                        rec['operation_line'] = str(rec.get('bom_code') or '')
                    if rec.get('component_line') is None:
                        rec['component_line'] = ''

        pk_names = model.__table__.primary_key.columns.keys()

        # Deduplication / aggregation
        if tab_name == 'employees':
            emp_dict = {}
            for rec in records:
                eid = rec.get('employee_id')
                if eid not in emp_dict:
                    emp_dict[eid] = rec.copy()
                    skill = emp_dict[eid].get('skills')
                    if skill and isinstance(skill, str):
                        emp_dict[eid]['skills'] = [skill]
                    elif not skill:
                        emp_dict[eid]['skills'] = []
                else:
                    skill = rec.get('skills')
                    if skill and isinstance(skill, str):
                        if isinstance(emp_dict[eid].get('skills'), list):
                            emp_dict[eid]['skills'].append(skill)
            records = list(emp_dict.values())
        elif len(pk_names) == 1 and pk_names[0] == 'id':
            # For tables with auto-increment 'id' (e.g. confirmations, attendances)
            if tab_name == 'attendances':
                agg_dict = {}
                for rec in records:
                    key = (rec.get('attendance_date'), rec.get('employee_id'))
                    if all(k is not None for k in key):
                        agg_dict[key] = rec
                    else:
                        agg_dict[id(rec)] = rec
                records = list(agg_dict.values())
            elif any(r.get('confirmation_no') for r in records):
                agg_dict = {}
                for rec in records:
                    c_no = rec.get('confirmation_no')
                    if c_no:
                        agg_dict[c_no] = rec
                    else:
                        agg_dict[id(rec)] = rec
                records = list(agg_dict.values())
            # Otherwise keep all records
        else:
            # Generic aggregation for composite or single primary keys
            agg_dict = {}
            for rec in records:
                pval = tuple(rec.get(pk) for pk in pk_names)
                if all(p is not None for p in pval):
                    agg_dict[pval] = rec
            records = list(agg_dict.values())

        db = SessionLocal()
        success = 0
        fail = 0
        errors = []
        try:
            for i, rec in enumerate(records):
                try:
                    with db.begin_nested():
                        existing = None
                        if len(pk_names) == 1 and pk_names[0] == 'id':
                            if tab_name == 'boms':
                                existing = db.query(model).filter_by(
                                    factory_no=rec.get('factory_no', '4110'),
                                    product_code=rec.get('product_code'),
                                    operation_line=rec.get('operation_line', ''),
                                    component_line=rec.get('component_line', ''),
                                    component_code=rec.get('component_code'),
                                ).first()
                            elif tab_name == 'attendances':
                                if rec.get('attendance_date') and rec.get('employee_id'):
                                    existing = db.query(model).filter_by(
                                        attendance_date=rec['attendance_date'],
                                        employee_id=rec['employee_id']
                                    ).first()
                            elif rec.get('confirmation_no'):
                                existing = db.query(model).filter_by(confirmation_no=rec.get('confirmation_no')).first()
                            elif rec.get('order_code') and rec.get('batch_no'):
                                existing = db.query(model).filter_by(
                                    order_code=rec.get('order_code'),
                                    batch_no=rec.get('batch_no')
                                ).first()
                        elif all(rec.get(pk) is not None for pk in pk_names):
                            filters = [getattr(model, pk) == rec.get(pk) for pk in pk_names]
                            existing = db.query(model).filter(*filters).first()
                        
                        if existing:
                            for k, v in rec.items():
                                setattr(existing, k, v)
                        else:
                            obj = model(**rec)
                            db.add(obj)
                        db.flush()
                    success += 1
                except Exception as e:
                    fail += 1
                    errors.append(f"Row {i+1} failed: {str(e)}")
            
            db.commit()
            
            # Auto-generate Work Orders for Production Orders to make them show up in dispatch
            if tab_name == 'production-orders':
                import app.models.production as prod
                first_process = db.query(prod.BaseProcess).filter(
                    (prod.BaseProcess.process_code == '10') | (prod.BaseProcess.process_name.like('%中包%'))
                ).first() or db.query(prod.BaseProcess).first()
                if first_process:
                    for rec in records:
                        try:
                            with db.begin_nested():
                                order_code = rec.get('order_code')
                                existing_wo = db.query(prod.BizWorkOrder).filter_by(order_code=order_code).first()
                                if not existing_wo:
                                    wo = prod.BizWorkOrder(
                                        work_order_code=f"WO-{order_code}-01",
                                        order_code=order_code,
                                        process_code=first_process.process_code,
                                        required_count=2,
                                        status='PENDING'
                                    )
                                    db.add(wo)
                                db.flush()
                        except:
                            pass
                    db.commit()
            
            return jsonify({
                "message": "Import finished", 
                "total_read": len(records),
                "success": success,
                "fail": fail,
                "errors": errors[:10]
            })
        except Exception as e:
            db.rollback()
            return jsonify({"error": str(e)}), 500
        finally:
            db.close()
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@data_bp.route("/attendances", methods=["GET"])
def get_attendances():
    db = SessionLocal()
    try:
        q = db.query(prod.BizEmployeeAttendance)
        keyword = request.args.get('keyword', '')
        if keyword:
            q = q.filter(prod.BizEmployeeAttendance.employee_id.like(f"%{keyword}%"))
        res = paginate(q)
        res['records'] = [clean_dict(r) for r in res['records']]
        return jsonify(res)
    finally:
        db.close()
