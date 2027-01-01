import io
import re
import logging
from collections import defaultdict
from typing import Dict, List, Optional, Set, Tuple, Union

import openpyxl
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, engine
from app.core.security import DEFAULT_USER_PASSWORD, hash_password
from app.models.master_data import (
    BaseEmployee,
    BaseProdPosition,
    BaseTeam,
    BaseWorkshop,
    BaseWorkshopAlias,
    BaseWorkshopManager,
)
from app.models.system import SysUser

logger = logging.getLogger(__name__)

# 角色优先级（一人身兼多职/多车间时取最高系统角色）
ROLE_PRIORITY = {
    "SYS_ADMIN": 100,
    "PLANT_DIRECTOR": 80,
    "EXECUTIVE_VIEWER": 70,
    "WORKSHOP_MANAGER": 60,
    "TEAM_LEADER": 40,
    "DATA_ADMIN": 30,
    "EMPLOYEE": 10,
}

MANAGE_LEVEL_TO_ROLE = {
    "DIRECT_LEADER": "TEAM_LEADER",
    "SUPERVISOR": "WORKSHOP_MANAGER",
    "MANAGER": "WORKSHOP_MANAGER",
    "DEPT_HEAD": "PLANT_DIRECTOR",
}

MANAGE_LEVEL_LABELS = {
    "DIRECT_LEADER": "直接组长",
    "SUPERVISOR": "直属主管",
    "MANAGER": "直属经理",
    "DEPT_HEAD": "部门负责人",
}

DEFAULT_PROD_POSITIONS = [
    {"position_code": "OPERATOR", "position_name": "作业员", "default_role_code": "EMPLOYEE", "sort_order": 10, "remark": "车间一线作业员"},
    {"position_code": "TEAM_LEADER", "position_name": "组长", "default_role_code": "TEAM_LEADER", "sort_order": 20, "remark": "车间直接组长，按是否开通权限授予班组长角色"},
    {"position_code": "OWNER", "position_name": "负责人", "default_role_code": "TEAM_LEADER", "sort_order": 30, "remark": "车间/产线负责人，按是否开通权限授予班组长角色"},
    {"position_code": "MATERIAL_LEADER", "position_name": "物料组长", "default_role_code": "EMPLOYEE", "sort_order": 40, "remark": "车间物料组长，按是否开通权限决定是否具备班组长角色"},
]

# 默认 APHR 上岗证车间名 -> 正式车间编码对照（经 365 名正式员工有效上岗证交叉验证）
DEFAULT_APHR_WORKSHOP_ALIASES = [
    ("GYL车间", "GYL车间", "同名直映"),
    ("SXS车间", "SXS车间", "同名直映"),
    ("球囊车间", "球囊车间", "同名直映"),
    ("前部车间", "前部导管车间", "APHR上岗证简称映射"),
    ("后部备件车间", "后部备件", "APHR上岗证全称映射"),
    ("NPI-CLZ车间", "NPI车间", "NPI子线体归并"),
    ("NPI-HDL车间", "NPI车间", "NPI子线体归并"),
    ("NPI-PN车间", "NPI车间", "NPI子线体归并"),
    ("NPI-UB车间", "NPI车间", "NPI子线体归并"),
    ("NPI-UD车间", "NPI车间", "NPI子线体归并"),
    ("PI注册人车间", "注册人车间", "注册人子车间归并"),
    ("QL注册人车间", "注册人车间", "注册人子车间归并"),
    ("注册人", "中包装车间", "APHR上岗证注册人主要对应中包装车间"),
]


def _clean_cell(val) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    if s in ("/", "-", "--", "无", "None", "null", "NULL"):
        return ""
    return s


def _split_names(raw: str) -> List[str]:
    text_val = _clean_cell(raw)
    if not text_val:
        return []
    parts = re.split(r"[、/,，;；\s]+", text_val)
    result = []
    for p in parts:
        p = p.strip()
        if p and p not in ("/", "-", "无") and p not in result:
            result.append(p)
    return result


def ensure_workshop_matrix_tables_and_columns():
    """幂等确保车间管理矩阵、本系统职位主数据、外部车间对照表及扩展字段已创建"""
    try:
        insp = inspect(engine)
        tables = set(insp.get_table_names())

        # 1. 扩展 base_employee 生产专属字段
        if "base_employee" in tables:
            emp_cols = {c["name"] for c in insp.get_columns("base_employee")}
            emp_alters = [
                ("prod_dept_name", "VARCHAR(150) NULL COMMENT '生产台账所属部门/事业部'"),
                ("prod_position", "VARCHAR(100) NULL COMMENT '本系统职位（独立于APHR职位职级）'"),
                ("cost_center", "VARCHAR(50) NULL COMMENT '成本中心编码'"),
                ("work_center_code", "VARCHAR(100) NULL COMMENT '所属工作中心编码（为空表示不报工）'"),
                ("has_leader_auth", "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否开通班组长权限'"),
                ("workshop_source", "VARCHAR(20) NOT NULL DEFAULT 'APHR' COMMENT '所属车间来源(LEDGER/MANUAL/APHR)'"),
            ]
            with engine.begin() as conn:
                for col_name, col_ddl in emp_alters:
                    if col_name not in emp_cols:
                        conn.execute(text(f"ALTER TABLE base_employee ADD COLUMN {col_name} {col_ddl}"))
                        logger.info(f"已为 base_employee 自动补充字段: {col_name}")
                existing_idx = {ix["name"] for ix in insp.get_indexes("base_employee")}
                for idx_name, col_name in [
                    ("idx_base_emp_prod_pos", "prod_position"),
                    ("idx_base_emp_cost_center", "cost_center"),
                    ("idx_base_emp_prod_dept", "prod_dept_name"),
                ]:
                    if idx_name not in existing_idx:
                        try:
                            conn.execute(text(f"CREATE INDEX {idx_name} ON base_employee ({col_name})"))
                        except Exception:
                            pass

        # 2. 扩展 base_workshop 三级汇报线与事业部/成本中心字段
        if "base_workshop" in tables:
            ws_cols = {c["name"] for c in insp.get_columns("base_workshop")}
            ws_alters = [
                ("business_units", "VARCHAR(255) NULL COMMENT '所属事业部/生产部（逗号分隔）'"),
                ("cost_centers", "VARCHAR(255) NULL COMMENT '关联成本中心（逗号分隔）'"),
                ("supervisor_id", "VARCHAR(50) NULL COMMENT 'L1直属主管工号（为空跳过）'"),
                ("supervisor_name", "VARCHAR(100) NULL COMMENT 'L1直属主管姓名'"),
                ("manager_name", "VARCHAR(100) NULL COMMENT 'L2直属经理姓名'"),
                ("dept_head_id", "VARCHAR(50) NULL COMMENT 'L3部门负责人工号（为空跳过）'"),
                ("dept_head_name", "VARCHAR(100) NULL COMMENT 'L3部门负责人姓名'"),
                ("efficiency_coefficient", "DECIMAL(10,4) NULL COMMENT '车间效率系数'"),
                ("is_active", "TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否启用'"),
                ("updated_at", "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间'"),
            ]
            with engine.begin() as conn:
                for col_name, col_ddl in ws_alters:
                    if col_name not in ws_cols:
                        conn.execute(text(f"ALTER TABLE base_workshop ADD COLUMN {col_name} {col_ddl}"))
                        logger.info(f"已为 base_workshop 自动补充字段: {col_name}")

        # 2.5 扩展 base_material 所属车间与物料级效率系数
        if "base_material" in tables:
            mat_cols = {c["name"] for c in insp.get_columns("base_material")}
            mat_alters = [
                ("workshop_code", "VARCHAR(50) NULL COMMENT '归属正式车间编码（物料不跨车间）'"),
                ("efficiency_coefficient", "DECIMAL(10,4) NULL COMMENT '物料级效率系数'"),
            ]
            with engine.begin() as conn:
                for col_name, col_ddl in mat_alters:
                    if col_name not in mat_cols:
                        conn.execute(text(f"ALTER TABLE base_material ADD COLUMN {col_name} {col_ddl}"))
                        logger.info(f"已为 base_material 自动补充字段: {col_name}")
                mat_idx = {ix["name"] for ix in insp.get_indexes("base_material")}
                if "idx_base_mat_ws" not in mat_idx:
                    try:
                        conn.execute(text("CREATE INDEX idx_base_mat_ws ON base_material (workshop_code)"))
                    except Exception:
                        pass

        # 3. 创建新表
        BaseProdPosition.__table__.create(bind=engine, checkfirst=True)
        BaseWorkshop.__table__.create(bind=engine, checkfirst=True)
        BaseWorkshopManager.__table__.create(bind=engine, checkfirst=True)
        BaseWorkshopAlias.__table__.create(bind=engine, checkfirst=True)

        # 4. 初始化默认本系统职位字典
        db = SessionLocal()
        try:
            for pos in DEFAULT_PROD_POSITIONS:
                exists = (
                    db.query(BaseProdPosition)
                    .filter(
                        (BaseProdPosition.position_code == pos["position_code"])
                        | (BaseProdPosition.position_name == pos["position_name"])
                    )
                    .first()
                )
                if not exists:
                    db.add(BaseProdPosition(**pos))
            db.commit()
        finally:
            db.close()
    except Exception as e:
        logger.error(f"初始化车间管理矩阵表结构异常: {e}")


def seed_default_workshop_aliases(db: Session) -> int:
    """为当前已存在的正式车间幂等初始化 APHR 上岗证车间对照关系"""
    existing_ws = {w.workshop_code for w in db.query(BaseWorkshop.workshop_code).all()}
    existing_pairs = {
        (a.source_system, a.external_workshop_name, a.workshop_code)
        for a in db.query(BaseWorkshopAlias).all()
    }
    added = 0
    for ext_name, ws_code, remark in DEFAULT_APHR_WORKSHOP_ALIASES:
        if ws_code not in existing_ws:
            continue
        key = ("APHR_PERMIT", ext_name, ws_code)
        if key not in existing_pairs:
            db.add(
                BaseWorkshopAlias(
                    source_system="APHR_PERMIT",
                    external_workshop_name=ext_name,
                    workshop_code=ws_code,
                    remark=remark,
                )
            )
            existing_pairs.add(key)
            added += 1
    return added


def get_workshop_alias_maps(db: Session, source_system: str = "APHR_PERMIT") -> Tuple[Dict[str, Set[str]], Dict[str, List[str]]]:
    """
    返回车间名称对照映射：
      - ext_to_formal: { external_workshop_name: {formal_workshop_code, ...} }
      - formal_to_ext: { formal_workshop_code: [external_workshop_name, ...] }
    """
    ext_to_formal: Dict[str, Set[str]] = defaultdict(set)
    formal_to_ext: Dict[str, List[str]] = defaultdict(list)
    q = db.query(BaseWorkshopAlias)
    if source_system:
        q = q.filter(BaseWorkshopAlias.source_system == source_system)
    for row in q.all():
        ext = (row.external_workshop_name or "").strip()
        ws = (row.workshop_code or "").strip()
        if ext and ws:
            ext_to_formal[ext].add(ws)
            if ext not in formal_to_ext[ws]:
                formal_to_ext[ws].append(ext)
    return ext_to_formal, formal_to_ext


def get_workshop_reporting_chain(
    db: Session,
    workshop_code: Optional[str] = None,
    employee_id: Optional[str] = None,
) -> dict:
    """
    获取车间的标准化三级汇报线（直属主管 -> 直属经理 -> 部门负责人，为空自动跳过，同人去重）。
    若仅传入 employee_id，则自动取该员工的正式所属车间。
    """
    emp = None
    ws_code = (workshop_code or "").strip()
    if employee_id:
        emp = db.query(BaseEmployee).filter(BaseEmployee.employee_id == str(employee_id).strip()).first()
        if emp and not ws_code:
            raw_ws = (emp.workshop_code or "").strip()
            ws_code = raw_ws.split(",")[0].strip() if raw_ws else ""

    ws = db.query(BaseWorkshop).filter(BaseWorkshop.workshop_code == ws_code).first() if ws_code else None
    if not ws:
        return {
            "workshop_code": ws_code,
            "workshop_name": ws_code,
            "business_units": [],
            "cost_centers": [],
            "direct_leaders": [],
            "supervisor": None,
            "manager": None,
            "dept_head": None,
            "steps": [],
        }

    # 读取该车间的直接组长列表
    leader_rows = (
        db.query(BaseWorkshopManager)
        .filter(
            BaseWorkshopManager.workshop_code == ws.workshop_code,
            BaseWorkshopManager.manage_level == "DIRECT_LEADER",
        )
        .order_by(BaseWorkshopManager.id.asc())
        .all()
    )

    # 批量补全人员详细信息（域账号/钉钉ID/岗位）
    lookup_ids = {r.employee_id for r in leader_rows if r.employee_id}
    for pid in (ws.supervisor_id, ws.manager_id, ws.dept_head_id):
        if pid:
            lookup_ids.add(pid)
    person_map = {}
    if lookup_ids:
        for p in db.query(BaseEmployee).filter(BaseEmployee.employee_id.in_(list(lookup_ids))).all():
            person_map[p.employee_id] = p

    def _pack(pid: Optional[str], pname: Optional[str]):
        pid = (pid or "").strip()
        pname = (pname or "").strip()
        if not pid and not pname:
            return None
        obj = person_map.get(pid)
        if obj:
            return {
                "employee_id": obj.employee_id,
                "name": obj.name,
                "ad_account": obj.ad_account or "",
                "dingtalk_userid": obj.dingtalk_userid or "",
                "department_name": obj.prod_dept_name or obj.department_name or "",
                "position": obj.prod_position or obj.position or "",
            }
        return {
            "employee_id": pid,
            "name": pname,
            "ad_account": "",
            "dingtalk_userid": "",
            "department_name": "",
            "position": "",
        }

    direct_leaders = []
    for r in leader_rows:
        packed = _pack(r.employee_id, r.employee_name)
        if packed:
            direct_leaders.append(packed)

    supervisor = _pack(ws.supervisor_id, ws.supervisor_name)
    manager = _pack(ws.manager_id, ws.manager_name)
    dept_head = _pack(ws.dept_head_id, ws.dept_head_name)

    # 三级汇报线：为空自动跳过，同人去重
    steps = []
    seen = set()
    for role_code, role_label, sys_role, person in [
        ("supervisor", "直属主管", "WORKSHOP_MANAGER", supervisor),
        ("manager", "直属经理", "WORKSHOP_MANAGER", manager),
        ("dept_head", "部门负责人", "PLANT_DIRECTOR", dept_head),
    ]:
        if not person:
            continue
        key = person["employee_id"] or person["name"]
        if (emp and key == emp.employee_id) or key in seen:
            continue
        seen.add(key)
        steps.append(
            {
                "level": len(steps) + 1,
                "role": role_code,
                "role_label": role_label,
                "system_role": sys_role,
                **person,
            }
        )

    return {
        "workshop_code": ws.workshop_code,
        "workshop_name": ws.workshop_name,
        "business_units": [b.strip() for b in (ws.business_units or "").split(",") if b.strip()],
        "cost_centers": [c.strip() for c in (ws.cost_centers or "").split(",") if c.strip()],
        "direct_leaders": direct_leaders,
        "supervisor": supervisor,
        "manager": manager,
        "dept_head": dept_head,
        "steps": steps,
    }


def sync_workshop_manager_user_roles(db: Session, employee_ids: Optional[Set[str]] = None) -> dict:
    """
    根据 base_workshop_manager 车间管理矩阵，自动同步相关人员的 SysUser 角色、登录开关与管辖车间列表。
    规则：
      - 角色取最高优先级：PLANT_DIRECTOR > WORKSHOP_MANAGER > TEAM_LEADER
      - 保留 SYS_ADMIN 不降级
      - 为矩阵成员设置 can_login=True、role_locked=True（防止被 APHR 每日同步覆盖）
    """
    all_mgr_rows = db.query(BaseWorkshopManager).all()
    emp_roles: Dict[str, str] = {}
    emp_workshops: Dict[str, List[str]] = defaultdict(list)

    for r in all_mgr_rows:
        eid = (r.employee_id or "").strip()
        if not eid:
            continue
        sys_role = r.system_role or MANAGE_LEVEL_TO_ROLE.get(r.manage_level, "TEAM_LEADER")
        prev = emp_roles.get(eid)
        if not prev or ROLE_PRIORITY.get(sys_role, 0) > ROLE_PRIORITY.get(prev, 0):
            emp_roles[eid] = sys_role
        if r.workshop_code and r.workshop_code not in emp_workshops[eid]:
            emp_workshops[eid].append(r.workshop_code)

    target_eids = set(employee_ids) if employee_ids is not None else set(emp_roles.keys())
    if not target_eids:
        return {"users_updated": 0, "users_created": 0, "role_changes": []}

    emps = {
        e.employee_id: e
        for e in db.query(BaseEmployee).filter(BaseEmployee.employee_id.in_(list(target_eids))).all()
    }
    users_by_eid = {
        u.employee_id: u
        for u in db.query(SysUser).filter(SysUser.employee_id.in_(list(target_eids))).all()
        if u.employee_id
    }
    existing_usernames = {
        u.username.lower() for u in db.query(SysUser.username).all() if u.username
    }
    default_pwd_hash = hash_password(DEFAULT_USER_PASSWORD)

    users_updated = 0
    users_created = 0
    role_changes = []

    for eid in sorted(target_eids):
        emp = emps.get(eid)
        new_role = emp_roles.get(eid)
        ws_list = emp_workshops.get(eid, [])
        ws_str = ",".join(ws_list)[:255] if ws_list else ((emp.workshop_code if emp else None) or None)

        u = users_by_eid.get(eid)
        if new_role:
            if u:
                if u.username.lower() == "admin" or u.role == "SYS_ADMIN":
                    continue
                old_role = u.role
                u.role = new_role
                u.can_login = True
                u.role_locked = True
                u.is_production_dept = True
                u.workshop_code = ws_str
                if emp:
                    u.name = emp.name
                    u.position = emp.prod_position or emp.position or u.position
                    u.department_name = emp.prod_dept_name or emp.department_name or u.department_name
                    u.is_active = (emp.status or "在职") != "离职"
                users_updated += 1
                if old_role != new_role:
                    role_changes.append({"employee_id": eid, "name": u.name, "from": old_role, "to": new_role, "workshops": ws_list})
            elif emp:
                uname = (emp.ad_account or emp.employee_id).strip()
                if uname.lower() in existing_usernames:
                    uname = emp.employee_id
                if uname.lower() in existing_usernames:
                    continue
                new_u = SysUser(
                    username=uname,
                    employee_id=emp.employee_id,
                    name=emp.name,
                    hashed_password=default_pwd_hash,
                    role=new_role,
                    workshop_code=ws_str,
                    department_name=emp.prod_dept_name or emp.department_name,
                    position=emp.prod_position or emp.position,
                    phone=emp.phone,
                    email=emp.email,
                    dingtalk_userid=emp.dingtalk_userid,
                    is_production_dept=True,
                    can_login=True,
                    role_locked=True,
                    is_active=(emp.status or "在职") != "离职",
                )
                db.add(new_u)
                existing_usernames.add(uname.lower())
                users_created += 1
                role_changes.append({"employee_id": eid, "name": emp.name, "from": None, "to": new_role, "workshops": ws_list})
        else:
            # 该员工已从矩阵中移除：若原角色非管理员，则降级为普通员工
            if u and u.username.lower() != "admin" and u.role not in ("SYS_ADMIN", "DATA_ADMIN", "EXECUTIVE_VIEWER"):
                old_role = u.role
                u.role = "EMPLOYEE"
                u.can_login = False
                u.role_locked = False
                u.workshop_code = (emp.workshop_code if emp else None)
                users_updated += 1
                if old_role != "EMPLOYEE":
                    role_changes.append({"employee_id": eid, "name": u.name, "from": old_role, "to": "EMPLOYEE", "workshops": []})

    return {
        "users_updated": users_updated,
        "users_created": users_created,
        "role_changes": role_changes,
    }


def import_workshop_ledger_excel(
    file_source: Union[str, bytes, io.BytesIO],
    reset_workshops: bool = False,
    db: Optional[Session] = None,
) -> dict:
    """
    解析并导入正式《车间人员台账.xlsx》：
      1. 自动忽略「序号」列
      2. 「职位」独立写入 base_prod_position 与 base_employee.prod_position，不与 APHR 职位职级混淆
      3. 「直接组长」「直属主管」「直属经理」「部门负责人」写入独立车间管理矩阵（base_workshop + base_workshop_manager）
      4. 「所属车间」以台账为准（reset_workshops=True 时废弃旧车间与演示班组，清空非台账人员历史车间）
      5. 记录「成本中心」至 base_employee.cost_center 与 base_workshop.cost_centers
      6. 「是否开通权限=是」及直接组长列 -> TEAM_LEADER；直属主管/直属经理 -> WORKSHOP_MANAGER；部门负责人 -> PLANT_DIRECTOR
      7. 支持一人负责多车间/多事业部，并支持后续其他事业部增量导入（reset_workshops=False）
      8. 工号未命中 APHR 时，按姓名精确匹配唯一在职员工自动纠偏并输出纠偏清单
    """
    ensure_workshop_matrix_tables_and_columns()

    own_session = db is None
    if own_session:
        db = SessionLocal()

    try:
        if isinstance(file_source, bytes):
            wb = openpyxl.load_workbook(io.BytesIO(file_source), data_only=True)
        elif isinstance(file_source, io.BytesIO):
            wb = openpyxl.load_workbook(file_source, data_only=True)
        else:
            wb = openpyxl.load_workbook(file_source, data_only=True)

        ws = wb.active
        raw_headers = [_clean_cell(ws.cell(1, j).value) for j in range(1, ws.max_column + 1)]
        required_cols = ["姓名", "工号", "职位", "所属部门", "所属车间"]
        missing_cols = [c for c in required_cols if c not in raw_headers]
        if missing_cols:
            raise ValueError(f"Excel 缺少必要列: {', '.join(missing_cols)}")

        col_idx = {h: idx for idx, h in enumerate(raw_headers)}

        def _get(vals, col_name):
            i = col_idx.get(col_name)
            return _clean_cell(vals[i]) if i is not None and i < len(vals) else ""

        parsed_rows = []
        for r_i in range(2, ws.max_row + 1):
            vals = [ws.cell(r_i, j).value for j in range(1, ws.max_column + 1)]
            if all(v is None or str(v).strip() == "" for v in vals):
                continue
            name = _get(vals, "姓名")
            emp_id = _get(vals, "工号")
            ws_name = _get(vals, "所属车间")
            if not name and not emp_id:
                continue
            parsed_rows.append(
                {
                    "row_no": r_i,
                    "name": name,
                    "raw_emp_id": emp_id,
                    "prod_position": _get(vals, "职位") or "作业员",
                    "prod_dept_name": _get(vals, "所属部门"),
                    "direct_leaders": _split_names(_get(vals, "直接组长")),
                    "supervisor_name": _get(vals, "直属主管"),
                    "manager_name": _get(vals, "直属经理"),
                    "dept_head_name": _get(vals, "部门负责人"),
                    "workshop_code": ws_name,
                    "cost_center": _get(vals, "成本中心"),
                    "has_leader_auth": _get(vals, "是否开通权限") in ("是", "Y", "YES", "true", "True", "1"),
                }
            )

        if not parsed_rows:
            raise ValueError("Excel 中未读取到有效人员记录")

        # 预加载现有员工（用于工号匹配、姓名纠偏与管理层工号解析）
        all_emps = db.query(BaseEmployee).all()
        emp_by_id: Dict[str, BaseEmployee] = {e.employee_id: e for e in all_emps}
        active_by_name: Dict[str, List[BaseEmployee]] = defaultdict(list)
        all_by_name: Dict[str, List[BaseEmployee]] = defaultdict(list)
        for e in all_emps:
            if e.name:
                all_by_name[e.name.strip()].append(e)
                if (e.status or "在职") == "在职":
                    active_by_name[e.name.strip()].append(e)

        # 1. 工号-姓名智能纠偏（例如 424266847 肖嘉轶 -> 404266847）
        corrected_employees = []
        excel_name_to_eid: Dict[str, str] = {}
        for row in parsed_rows:
            eid = row["raw_emp_id"]
            nm = row["name"]
            if eid in emp_by_id:
                row["employee_id"] = eid
            else:
                candidates = active_by_name.get(nm) or all_by_name.get(nm) or []
                if len(candidates) == 1:
                    matched = candidates[0]
                    row["employee_id"] = matched.employee_id
                    corrected_employees.append(
                        {
                            "row_no": row["row_no"],
                            "name": nm,
                            "excel_employee_id": eid,
                            "matched_employee_id": matched.employee_id,
                            "reason": "工号未在APHR命中，按姓名精确匹配唯一在职员工自动纠偏",
                        }
                    )
                else:
                    row["employee_id"] = eid
            if nm and row["employee_id"]:
                excel_name_to_eid[nm] = row["employee_id"]

        def _resolve_person_id_by_name(person_name: str) -> Tuple[Optional[str], str]:
            nm = (person_name or "").strip()
            if not nm:
                return None, ""
            if nm in excel_name_to_eid:
                return excel_name_to_eid[nm], nm
            cands = active_by_name.get(nm) or all_by_name.get(nm) or []
            if len(cands) == 1:
                return cands[0].employee_id, cands[0].name
            if len(cands) > 1:
                # 优先选择生产部员工
                prod_cands = [c for c in cands if "生产" in (c.department_name or "")]
                picked = prod_cands[0] if prod_cands else cands[0]
                return picked.employee_id, picked.name
            return None, nm

        # 2. 若启用 reset_workshops（首期废弃历史旧车间），清理旧演示班组与旧车间
        cleared_old_workshops = 0
        if reset_workshops:
            db.query(BaseTeam).delete()
            db.query(BaseWorkshopManager).delete()
            db.query(BaseWorkshopAlias).delete()
            cleared_old_workshops = db.query(BaseWorkshop).delete()
            # 清理历史演示/APHR杂乱车间归属（保留 base_employee_skill），同步内存对象避免 SQLAlchemy 脏检查跳过同名车间
            for e in all_emps:
                e.workshop_code = None
                e.has_leader_auth = False
            db.flush()

        # 3. 同步本系统职位字典（独立于 APHR 职位职级）
        existing_pos_names = {
            p.position_name for p in db.query(BaseProdPosition).all()
        }
        new_positions_added = []
        pos_sort = 50
        for row in parsed_rows:
            pname = row["prod_position"]
            if pname and pname not in existing_pos_names:
                code = f"POS_{len(existing_pos_names) + 1:03d}"
                db.add(
                    BaseProdPosition(
                        position_code=code,
                        position_name=pname,
                        default_role_code="TEAM_LEADER" if row["has_leader_auth"] else "EMPLOYEE",
                        sort_order=pos_sort,
                        is_active=True,
                        remark="台账导入自动新增",
                    )
                )
                existing_pos_names.add(pname)
                new_positions_added.append(pname)
                pos_sort += 10

        # 4. 聚合车间维度数据（事业部、成本中心、三级汇报线、直接组长集合）
        ws_agg = defaultdict(
            lambda: {
                "business_units": [],
                "cost_centers": [],
                "direct_leaders": [],  # list of (eid, name)
                "supervisor": None,    # (eid, name)
                "manager": None,       # (eid, name)
                "dept_head": None,     # (eid, name)
            }
        )
        unresolved_managers = []

        for row in parsed_rows:
            wcode = row["workshop_code"]
            if not wcode:
                continue
            agg = ws_agg[wcode]
            if row["prod_dept_name"] and row["prod_dept_name"] not in agg["business_units"]:
                agg["business_units"].append(row["prod_dept_name"])
            if row["cost_center"] and row["cost_center"] not in agg["cost_centers"]:
                agg["cost_centers"].append(row["cost_center"])

            # 4.1 该员工本人开通班组长权限 -> 绑定到其所属车间
            if row["has_leader_auth"] and row["employee_id"]:
                pair = (row["employee_id"], row["name"])
                if pair not in agg["direct_leaders"]:
                    agg["direct_leaders"].append(pair)

            # 4.2 该行填写的「直接组长」列 -> 绑定到该车间（支持跨车间如余传华/帅青管前后部车间）
            for dl_name in row["direct_leaders"]:
                dl_id, resolved_nm = _resolve_person_id_by_name(dl_name)
                if dl_id:
                    pair = (dl_id, resolved_nm)
                    if pair not in agg["direct_leaders"]:
                        agg["direct_leaders"].append(pair)
                else:
                    unresolved_managers.append({"workshop": wcode, "level": "DIRECT_LEADER", "name": dl_name})

            # 4.3 三级汇报线（直属主管 / 直属经理 / 部门负责人）
            for field_key, agg_key, lvl in [
                ("supervisor_name", "supervisor", "SUPERVISOR"),
                ("manager_name", "manager", "MANAGER"),
                ("dept_head_name", "dept_head", "DEPT_HEAD"),
            ]:
                pname = row[field_key]
                if pname and not agg[agg_key]:
                    pid, rname = _resolve_person_id_by_name(pname)
                    agg[agg_key] = (pid or "", rname)
                    if not pid:
                        unresolved_managers.append({"workshop": wcode, "level": lvl, "name": pname})

        # 5. Upsert 正式车间主数据 base_workshop 与 车间管理矩阵 base_workshop_manager
        workshops_upserted = 0
        matrix_rows_written = 0
        affected_manager_eids: Set[str] = set()

        for wcode, agg in ws_agg.items():
            ws_obj = db.query(BaseWorkshop).filter(BaseWorkshop.workshop_code == wcode).first()
            sup_id, sup_name = agg["supervisor"] if agg["supervisor"] else (None, None)
            mgr_id, mgr_name = agg["manager"] if agg["manager"] else (None, None)
            dh_id, dh_name = agg["dept_head"] if agg["dept_head"] else (None, None)

            if ws_obj:
                # 增量合并事业部与成本中心
                existing_bus = [b.strip() for b in (ws_obj.business_units or "").split(",") if b.strip()]
                for b in agg["business_units"]:
                    if b not in existing_bus:
                        existing_bus.append(b)
                existing_ccs = [c.strip() for c in (ws_obj.cost_centers or "").split(",") if c.strip()]
                for c in agg["cost_centers"]:
                    if c not in existing_ccs:
                        existing_ccs.append(c)
                ws_obj.workshop_name = wcode
                ws_obj.business_units = ",".join(existing_bus)[:255] or None
                ws_obj.cost_centers = ",".join(existing_ccs)[:255] or None
                ws_obj.supervisor_id = sup_id or None
                ws_obj.supervisor_name = sup_name or None
                ws_obj.manager_id = mgr_id or None
                ws_obj.manager_name = mgr_name or None
                ws_obj.dept_head_id = dh_id or None
                ws_obj.dept_head_name = dh_name or None
                ws_obj.is_active = True
            else:
                ws_obj = BaseWorkshop(
                    workshop_code=wcode,
                    workshop_name=wcode,
                    business_units=",".join(agg["business_units"])[:255] or None,
                    cost_centers=",".join(agg["cost_centers"])[:255] or None,
                    supervisor_id=sup_id or None,
                    supervisor_name=sup_name or None,
                    manager_id=mgr_id or None,
                    manager_name=mgr_name or None,
                    dept_head_id=dh_id or None,
                    dept_head_name=dh_name or None,
                    is_active=True,
                )
                db.add(ws_obj)
            workshops_upserted += 1
            db.flush()

            # 刷新本次涉及车间的管理矩阵记录（仅刷新本次导入的车间，不影响其它事业部）
            old_mgrs = db.query(BaseWorkshopManager).filter(BaseWorkshopManager.workshop_code == wcode).all()
            for om in old_mgrs:
                if om.employee_id:
                    affected_manager_eids.add(om.employee_id)
            db.query(BaseWorkshopManager).filter(BaseWorkshopManager.workshop_code == wcode).delete()

            seen_matrix = set()
            def _add_matrix(eid: Optional[str], ename: str, level: str):
                nonlocal matrix_rows_written
                if not eid or not ename:
                    return
                key = (wcode, eid, level)
                if key in seen_matrix:
                    return
                seen_matrix.add(key)
                db.add(
                    BaseWorkshopManager(
                        workshop_code=wcode,
                        employee_id=eid,
                        employee_name=ename,
                        manage_level=level,
                        system_role=MANAGE_LEVEL_TO_ROLE[level],
                        source="LEDGER",
                    )
                )
                affected_manager_eids.add(eid)
                matrix_rows_written += 1

            for dl_id, dl_name in agg["direct_leaders"]:
                _add_matrix(dl_id, dl_name, "DIRECT_LEADER")
            if sup_id and sup_name:
                _add_matrix(sup_id, sup_name, "SUPERVISOR")
            if mgr_id and mgr_name:
                _add_matrix(mgr_id, mgr_name, "MANAGER")
            if dh_id and dh_name:
                _add_matrix(dh_id, dh_name, "DEPT_HEAD")

        # 6. 更新 365 名员工的本系统生产字段
        employees_updated = 0
        employees_created = 0
        imported_eids: Set[str] = set()
        for row in parsed_rows:
            eid = row["employee_id"]
            if not eid:
                continue
            imported_eids.add(eid)
            emp = emp_by_id.get(eid)
            if emp:
                emp.prod_position = row["prod_position"]
                emp.prod_dept_name = row["prod_dept_name"] or emp.prod_dept_name
                emp.workshop_code = row["workshop_code"] or emp.workshop_code
                emp.cost_center = row["cost_center"] or emp.cost_center
                emp.has_leader_auth = bool(row["has_leader_auth"])
                emp.workshop_source = "LEDGER"
                employees_updated += 1
            else:
                new_emp = BaseEmployee(
                    employee_id=eid,
                    name=row["name"],
                    department_name=row["prod_dept_name"] or None,
                    prod_dept_name=row["prod_dept_name"] or None,
                    prod_position=row["prod_position"],
                    workshop_code=row["workshop_code"] or None,
                    cost_center=row["cost_center"] or None,
                    has_leader_auth=bool(row["has_leader_auth"]),
                    workshop_source="LEDGER",
                    status="在职",
                )
                db.add(new_emp)
                emp_by_id[eid] = new_emp
                employees_created += 1

        db.flush()

        # 7. 初始化默认外部车间名称对照表（APHR上岗证车间 -> 正式车间）
        aliases_added = seed_default_workshop_aliases(db)

        # 8. 同步管理矩阵成员及台账员工的 SysUser 角色与登录权限
        role_sync_targets = affected_manager_eids | imported_eids
        role_sync_res = sync_workshop_manager_user_roles(db, employee_ids=role_sync_targets)

        db.commit()

        # 去重未解析管理层
        dedup_unresolved = []
        seen_u = set()
        for u in unresolved_managers:
            k = (u["workshop"], u["level"], u["name"])
            if k not in seen_u:
                seen_u.add(k)
                dedup_unresolved.append(u)

        return {
            "success": True,
            "reset_workshops": reset_workshops,
            "cleared_old_workshops": cleared_old_workshops,
            "total_rows": len(parsed_rows),
            "employees_updated": employees_updated,
            "employees_created": employees_created,
            "workshops_upserted": workshops_upserted,
            "matrix_rows_written": matrix_rows_written,
            "new_positions_added": new_positions_added,
            "aliases_added": aliases_added,
            "corrected_employees": corrected_employees,
            "unresolved_managers": dedup_unresolved,
            "user_role_sync": role_sync_res,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        if own_session:
            db.close()
