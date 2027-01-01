import os
import logging
from datetime import datetime
from typing import Optional
import httpx
from flask import Blueprint, jsonify, request
from sqlalchemy import func, or_

from app.core.database import SessionLocal
from app.core.security import (
    DEFAULT_USER_PASSWORD,
    create_access_token,
    decode_jwt_unverified,
    hash_password,
    verify_access_token,
    verify_password,
)
from app.models.master_data import BaseEmployee
from app.models.system import SysConfig, SysRole, SysUser
from app.services.aphr_service import (
    classify_employee_access,
    get_user_managed_scope,
    reclassify_unlocked_users,
)

logger = logging.getLogger(__name__)
auth_bp = Blueprint("auth", __name__)

# 默认参照 APHR 系统的 CASDoor 配置，同时支持通过环境变量或 sys_config 覆盖
DEFAULT_CASDOOR_ENDPOINT = os.getenv("CASDOOR_ENDPOINT", "https://sso.0401.me")
DEFAULT_CASDOOR_INTERNAL_ENDPOINT = os.getenv(
    "CASDOOR_INTERNAL_ENDPOINT", "http://10.11.100.250:8000"
)
DEFAULT_CASDOOR_CLIENT_ID = os.getenv("CASDOOR_CLIENT_ID", "95666f1668a36c0fc35d")
DEFAULT_CASDOOR_CLIENT_SECRET = os.getenv(
    "CASDOOR_CLIENT_SECRET", "ef5a5ea21ba872b7e3028b7512908b2bbbfc9b4c"
)
DEFAULT_CASDOOR_ORG = os.getenv("CASDOOR_ORGANIZATION", "microport")

ADMIN_ROLES = {"SYS_ADMIN", "PLANT_DIRECTOR"}

PERMISSION_CATALOG = [
    {"code": "dashboard", "label": "智能看板", "group": "生产管理驾驶舱"},
    {"code": "dispatch", "label": "派工工作台", "group": "生产管理驾驶舱"},
    {"code": "report:production", "label": "生产报表", "group": "生产管理驾驶舱"},
    {"code": "report:overtime", "label": "加班报表", "group": "生产管理驾驶舱"},
    {"code": "grading", "label": "员工考评", "group": "生产管理驾驶舱"},
    {"code": "data", "label": "主数据维护", "group": "后台与知识库"},
    {"code": "settings", "label": "系统设置与权限管理", "group": "后台与知识库"},
    {"code": "knowledge", "label": "企业知识库中心", "group": "后台与知识库"},
    {"code": "self:output", "label": "我的产量 (员工自助)", "group": "员工自助平台 (预留)"},
    {"code": "self:attendance", "label": "我的出勤 (员工自助)", "group": "员工自助平台 (预留)"},
    {"code": "self:performance", "label": "我的绩效 (员工自助)", "group": "员工自助平台 (预留)"},
]


def _get_casdoor_config(db):
    cfg = {
        "endpoint": DEFAULT_CASDOOR_ENDPOINT,
        "internal_endpoint": DEFAULT_CASDOOR_INTERNAL_ENDPOINT,
        "client_id": DEFAULT_CASDOOR_CLIENT_ID,
        "client_secret": DEFAULT_CASDOOR_CLIENT_SECRET,
        "organization": DEFAULT_CASDOOR_ORG,
    }
    rows = db.query(SysConfig).filter(SysConfig.config_key.like("CASDOOR_%")).all()
    key_map = {
        "CASDOOR_ENDPOINT": "endpoint",
        "CASDOOR_INTERNAL_ENDPOINT": "internal_endpoint",
        "CASDOOR_CLIENT_ID": "client_id",
        "CASDOOR_CLIENT_SECRET": "client_secret",
        "CASDOOR_ORGANIZATION": "organization",
    }
    for row in rows:
        target = key_map.get(row.config_key)
        if target and row.config_value and row.config_value.strip():
            cfg[target] = row.config_value.strip()
    return cfg


def _get_role_map(db) -> dict:
    return {r.role_code: r for r in db.query(SysRole).all()}


def _serialize_user(
    user: SysUser,
    role_map: Optional[dict] = None,
    emp: Optional[BaseEmployee] = None,
    managed_scope: Optional[dict] = None,
) -> dict:
    role_obj = role_map.get(user.role) if role_map else None
    payload = {
        "id": user.id,
        "username": user.username,
        "employee_id": user.employee_id,
        "name": user.name,
        "role": user.role,
        "role_name": role_obj.role_name if role_obj else user.role,
        "data_scope": role_obj.data_scope if role_obj else "SELF",
        "menu_permissions": (role_obj.menu_permissions or []) if role_obj else [],
        "workshop_code": user.workshop_code or ("全厂事业部" if user.role in ("SYS_ADMIN", "PLANT_DIRECTOR", "EXECUTIVE_VIEWER") else ""),
        "managed_business_units": user.managed_business_units or "",
        "department_name": user.department_name or "",
        "position": user.position or "",
        "phone": user.phone or "",
        "email": user.email or "",
        "dingtalk_userid": user.dingtalk_userid or "",
        "direct_manager_id": (emp.direct_manager_id or "") if emp else "",
        "direct_manager_name": (emp.direct_manager_name or "") if emp else "",
        "department_head_id": (emp.department_head_id or "") if emp else "",
        "department_head_name": (emp.department_head_name or "") if emp else "",
        "bu_head_id": (emp.bu_head_id or "") if emp else "",
        "bu_head_name": (emp.bu_head_name or "") if emp else "",
        "is_production_dept": bool(user.is_production_dept),
        "can_login": bool(user.can_login),
        "role_locked": bool(user.role_locked),
        "is_active": bool(user.is_active),
        "last_login_at": user.last_login_at.strftime("%Y-%m-%d %H:%M:%S") if user.last_login_at else None,
    }
    if managed_scope is not None:
        payload["managed_scope"] = managed_scope
    return payload


def _check_login_allowed(db, user: SysUser) -> tuple[bool, str]:
    """
    统一登录准入检查：
    1. 账号必须在职/启用 (is_active=True)
    2. 系统管理员 admin 始终放行
    3. 用户被显式授予 can_login=True（含生产管理人员、高层管理者、管理员手动授权的非生产人员）-> 放行
    4. 若角色为 EMPLOYEE 且角色管理中已开启 EMPLOYEE 的 allow_login（未来开放员工自助平台）-> 放行
    5. 其他情况拒绝登录，并给出清晰提示
    """
    if not user.is_active:
        return False, "该账号已停用或员工已离职，请联系系统管理员"

    if user.username.lower() == "admin" or user.role == "SYS_ADMIN":
        return True, ""

    role_obj = db.query(SysRole).filter(SysRole.role_code == user.role).first()

    if user.can_login:
        # 若对应角色被全局禁止登录且非人工单独授权锁定，也予以提示
        if role_obj and not role_obj.allow_login and not user.role_locked:
            return False, f"角色【{role_obj.role_name}】当前未开放系统登录，请联系系统管理员"
        return True, ""

    # 员工自助平台统一开关：只要在角色管理中开启 EMPLOYEE 的 allow_login，在职员工即可自助登录
    if user.role == "EMPLOYEE" and role_obj and role_obj.allow_login:
        return True, ""

    if not user.is_production_dept:
        return (
            False,
            "非生产部门人员默认无权登录本系统；如需开通高层看板或管理权限，请联系系统管理员在【用户与角色管理】中授权",
        )
    return (
        False,
        "员工自助平台暂未开放，当前仅限生产管理人员及管理员授权人员登录；如需开通请联系系统管理员",
    )


def _find_or_provision_user(
    db,
    identifier: str,
    phone: Optional[str] = None,
    email: Optional[str] = None,
    dingtalk_id: Optional[str] = None,
    display_name: Optional[str] = None,
    allow_auto_create_external: bool = False,
) -> Optional[SysUser]:
    """多通道定位系统用户（域账号 -> 工号 -> 手机号 -> 钉钉ID -> 邮箱 -> BaseEmployee）"""
    clean_id = (identifier or "").strip()
    clean_phone = (phone or "").strip()
    clean_email = (email or "").strip()
    clean_dt = (dingtalk_id or "").strip()

    user = None
    if clean_id:
        user = (
            db.query(SysUser)
            .filter(func.lower(SysUser.username) == clean_id.lower())
            .first()
        )
        if not user:
            user = db.query(SysUser).filter(SysUser.employee_id == clean_id).first()

    if not user and clean_phone:
        user = db.query(SysUser).filter(SysUser.phone == clean_phone).first()
    if not user and clean_dt:
        user = db.query(SysUser).filter(SysUser.dingtalk_userid == clean_dt).first()
    if not user and clean_email:
        user = (
            db.query(SysUser)
            .filter(func.lower(SysUser.email) == clean_email.lower())
            .first()
        )
    if user:
        return user

    # 从 BaseEmployee 反查（APHR 已同步人员）
    emp = None
    if clean_id:
        emp = (
            db.query(BaseEmployee)
            .filter(func.lower(BaseEmployee.ad_account) == clean_id.lower())
            .first()
        )
        if not emp:
            emp = (
                db.query(BaseEmployee)
                .filter(BaseEmployee.employee_id == clean_id)
                .first()
            )
    if not emp and clean_phone:
        emp = db.query(BaseEmployee).filter(BaseEmployee.phone == clean_phone).first()
    if not emp and clean_dt:
        emp = (
            db.query(BaseEmployee)
            .filter(BaseEmployee.dingtalk_userid == clean_dt)
            .first()
        )
    if not emp and clean_email:
        emp = (
            db.query(BaseEmployee)
            .filter(func.lower(BaseEmployee.email) == clean_email.lower())
            .first()
        )

    if emp:
        existing_by_emp = (
            db.query(SysUser).filter(SysUser.employee_id == emp.employee_id).first()
        )
        if existing_by_emp:
            return existing_by_emp

        uname = (emp.ad_account or emp.employee_id).strip()
        if (
            db.query(SysUser)
            .filter(func.lower(SysUser.username) == uname.lower())
            .first()
        ):
            uname = emp.employee_id

        is_prod, auto_role, auto_can_login = classify_employee_access(
            emp.department_name or "", emp.position or "", emp.job_title or ""
        )
        new_user = SysUser(
            username=uname,
            employee_id=emp.employee_id,
            name=emp.name,
            hashed_password=hash_password(DEFAULT_USER_PASSWORD),
            role=auto_role,
            workshop_code=emp.workshop_code,
            department_name=emp.department_name,
            position=emp.position,
            phone=emp.phone or clean_phone or None,
            email=emp.email or clean_email or None,
            dingtalk_userid=emp.dingtalk_userid or clean_dt or None,
            is_production_dept=is_prod,
            can_login=auto_can_login,
            role_locked=False,
            is_active=(emp.status != "离职"),
        )
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        return new_user

    if allow_auto_create_external and (clean_id or clean_phone or clean_dt):
        uname = clean_id or clean_phone or clean_dt
        new_user = SysUser(
            username=uname,
            employee_id=uname,
            name=(display_name or uname).strip(),
            hashed_password=hash_password(DEFAULT_USER_PASSWORD),
            role="EMPLOYEE",
            phone=clean_phone or None,
            email=clean_email or None,
            dingtalk_userid=clean_dt or None,
            is_production_dept=False,
            can_login=False,
            role_locked=False,
            is_active=True,
        )
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        return new_user

    return None


def _get_current_user_from_request(db) -> Optional[SysUser]:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    token = auth_header[7:].strip()
    payload = verify_access_token(token)
    if not payload or not payload.get("sub"):
        return None
    try:
        uid = int(payload["sub"])
    except (TypeError, ValueError):
        return None
    return db.query(SysUser).filter(SysUser.id == uid).first()


def _is_admin_request(db) -> bool:
    """校验管理员权限（兼容真实 JWT Token 角色及前端测试切换的 X-User-Role 头）"""
    header_role = (request.headers.get("X-User-Role") or "").strip()
    if header_role in ADMIN_ROLES:
        return True
    user = _get_current_user_from_request(db)
    if user and user.role in ADMIN_ROLES:
        return True
    return False


# ================= 认证与单点登录接口 =================

@auth_bp.route("/sso-config", methods=["GET"])
def get_sso_config():
    """返回前端发起 CASDoor / 钉钉单点登录所需的公开配置（不含 Secret）"""
    db = SessionLocal()
    try:
        cfg = _get_casdoor_config(db)
        return jsonify(
            {
                "endpoint": cfg["endpoint"].rstrip("/"),
                "client_id": cfg["client_id"],
                "organization": cfg["organization"],
            }
        )
    finally:
        db.close()


@auth_bp.route("/login", methods=["POST"])
def login_by_account():
    """域账号/工号 + 密码登录（默认密码 Accu@1126）"""
    data = request.get_json(silent=True) or request.form or {}
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")

    if not username or not password:
        return jsonify({"detail": "请输入域账号和密码"}), 400

    db = SessionLocal()
    try:
        user = _find_or_provision_user(db, identifier=username)
        if not user or not verify_password(password, user.hashed_password):
            return jsonify({"detail": "域账号或密码错误"}), 401

        allowed, reason = _check_login_allowed(db, user)
        if not allowed:
            return jsonify({"detail": reason}), 403

        user.last_login_at = datetime.now()
        db.commit()

        role_map = _get_role_map(db)
        emp = db.query(BaseEmployee).filter(BaseEmployee.employee_id == user.employee_id).first() if user.employee_id else None
        scope = get_user_managed_scope(db, user.employee_id) if user.employee_id else None
        token = create_access_token(
            subject=user.id,
            extra_claims={"username": user.username, "role": user.role},
        )
        return jsonify(
            {
                "access_token": token,
                "token_type": "bearer",
                "user": _serialize_user(user, role_map, emp=emp, managed_scope=scope),
            }
        )
    finally:
        db.close()


@auth_bp.route("/casdoor", methods=["POST"])
def login_with_casdoor():
    """CASDoor SSO & 钉钉统一回调换取本地 JWT Token（参照 APHR 实现）"""
    data = request.get_json(silent=True) or {}
    code = str(data.get("code") or "").strip()
    if not code:
        return jsonify({"detail": "缺少授权码 code"}), 400

    db = SessionLocal()
    try:
        cfg = _get_casdoor_config(db)
        candidate_endpoints = []
        if cfg.get("internal_endpoint"):
            candidate_endpoints.append(cfg["internal_endpoint"].rstrip("/"))
        if cfg.get("endpoint") and cfg["endpoint"].rstrip("/") not in candidate_endpoints:
            candidate_endpoints.append(cfg["endpoint"].rstrip("/"))

        token_data = None
        last_error = None
        for ep in candidate_endpoints:
            token_url = f"{ep}/api/login/oauth/access_token"
            try:
                with httpx.Client(verify=False, trust_env=False, timeout=10.0) as client:
                    resp = client.post(
                        token_url,
                        data={
                            "grant_type": "authorization_code",
                            "client_id": cfg["client_id"],
                            "client_secret": cfg["client_secret"],
                            "code": code,
                        },
                    )
                token_data = resp.json()
                break
            except Exception as e:
                last_error = e
                logger.warning(f"连接 CASDoor ({token_url}) 失败，尝试下一个地址: {e}")

        if token_data is None:
            logger.error(f"连接 CASDoor SSO 服务全部失败: {last_error}")
            return jsonify({"detail": f"无法连接 SSO 认证服务器: {str(last_error)}"}), 502

        casdoor_token = token_data.get("access_token")
        if not casdoor_token:
            err_desc = (
                token_data.get("error_description")
                or token_data.get("error")
                or "未获取到 access_token"
            )
            return jsonify({"detail": f"CASDoor 认证失败: {err_desc}"}), 400

        try:
            payload = decode_jwt_unverified(casdoor_token)
        except Exception as e:
            return jsonify({"detail": f"CASDoor Token 解析失败: {str(e)}"}), 400

        username = str(payload.get("name") or "").strip()
        display_name = str(payload.get("displayName") or "").strip()
        phone = str(payload.get("phone") or "").strip()
        email = str(payload.get("email") or "").strip()
        dingtalk_id = str(
            payload.get("dingtalk")
            or (payload.get("properties") or {}).get("dingtalk")
            or ""
        ).strip()

        if not username and not phone and not dingtalk_id:
            return jsonify({"detail": "CASDoor Token 解析失败：缺失用户身份信息"}), 400

        user = _find_or_provision_user(
            db,
            identifier=username,
            phone=phone,
            email=email,
            dingtalk_id=dingtalk_id,
            display_name=display_name,
            allow_auto_create_external=True,
        )
        if not user:
            return jsonify({"detail": "未匹配到有效系统账号，请联系管理员"}), 403

        allowed, reason = _check_login_allowed(db, user)
        if not allowed:
            return jsonify({"detail": reason}), 403

        user.last_login_at = datetime.now()
        db.commit()

        role_map = _get_role_map(db)
        local_token = create_access_token(
            subject=user.id,
            extra_claims={"username": user.username, "role": user.role},
        )
        emp = db.query(BaseEmployee).filter(BaseEmployee.employee_id == user.employee_id).first() if user.employee_id else None
        scope = get_user_managed_scope(db, user.employee_id) if user.employee_id else None
        return jsonify(
            {
                "access_token": local_token,
                "token_type": "bearer",
                "user": _serialize_user(user, role_map, emp=emp, managed_scope=scope),
            }
        )
    finally:
        db.close()


@auth_bp.route("/me", methods=["GET"])
def get_me():
    """校验 Token 并获取当前登录用户信息"""
    db = SessionLocal()
    try:
        user = _get_current_user_from_request(db)
        if not user:
            return jsonify({"detail": "未登录或登录已过期"}), 401
        allowed, reason = _check_login_allowed(db, user)
        if not allowed:
            return jsonify({"detail": reason}), 403
        role_map = _get_role_map(db)
        emp = db.query(BaseEmployee).filter(BaseEmployee.employee_id == user.employee_id).first() if user.employee_id else None
        scope = get_user_managed_scope(db, user.employee_id) if user.employee_id else None
        return jsonify(_serialize_user(user, role_map, emp=emp, managed_scope=scope))
    finally:
        db.close()


@auth_bp.route("/change-password", methods=["POST"])
def change_password():
    """修改当前登录用户密码"""
    db = SessionLocal()
    try:
        user = _get_current_user_from_request(db)
        if not user:
            return jsonify({"detail": "未登录或登录已过期"}), 401
        data = request.get_json(silent=True) or {}
        old_password = str(data.get("old_password") or "")
        new_password = str(data.get("new_password") or "")
        if not old_password or not new_password:
            return jsonify({"detail": "请输入原密码和新密码"}), 400
        if len(new_password) < 6:
            return jsonify({"detail": "新密码长度不能少于 6 位"}), 400
        if not verify_password(old_password, user.hashed_password):
            return jsonify({"detail": "原密码不正确"}), 400

        user.hashed_password = hash_password(new_password)
        db.commit()
        return jsonify({"message": "密码修改成功"})
    finally:
        db.close()


# ================= 用户管理接口 =================

@auth_bp.route("/users", methods=["GET"])
def list_users():
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可访问用户管理"}), 403

        page = max(1, int(request.args.get("page", 1)))
        size = min(100, max(1, int(request.args.get("size", 15))))
        keyword = (request.args.get("keyword") or "").strip()
        role_filter = (request.args.get("role") or "").strip()
        can_login_filter = (request.args.get("can_login") or "").strip()
        prod_filter = (request.args.get("is_production_dept") or "").strip()
        active_filter = (request.args.get("is_active") or "").strip()

        q = db.query(SysUser)
        if keyword:
            q = q.filter(
                or_(
                    SysUser.username.like(f"%{keyword}%"),
                    SysUser.name.like(f"%{keyword}%"),
                    SysUser.employee_id.like(f"%{keyword}%"),
                    SysUser.department_name.like(f"%{keyword}%"),
                    SysUser.position.like(f"%{keyword}%"),
                )
            )
        if role_filter:
            q = q.filter(SysUser.role == role_filter)
        if can_login_filter in ("true", "1"):
            q = q.filter(SysUser.can_login == True)
        elif can_login_filter in ("false", "0"):
            q = q.filter(SysUser.can_login == False)
        if prod_filter in ("true", "1"):
            q = q.filter(SysUser.is_production_dept == True)
        elif prod_filter in ("false", "0"):
            q = q.filter(SysUser.is_production_dept == False)
        if active_filter in ("true", "1"):
            q = q.filter(SysUser.is_active == True)
        elif active_filter in ("false", "0"):
            q = q.filter(SysUser.is_active == False)

        total = q.count()
        items = (
            q.order_by(SysUser.can_login.desc(), SysUser.is_active.desc(), SysUser.id.asc())
            .offset((page - 1) * size)
            .limit(size)
            .all()
        )
        role_map = _get_role_map(db)
        eids = [u.employee_id for u in items if u.employee_id]
        emp_map = (
            {e.employee_id: e for e in db.query(BaseEmployee).filter(BaseEmployee.employee_id.in_(eids)).all()}
            if eids else {}
        )

        stats = {
            "total_users": db.query(SysUser).count(),
            "active_users": db.query(SysUser).filter(SysUser.is_active == True).count(),
            "login_enabled": db.query(SysUser).filter(SysUser.is_active == True, SysUser.can_login == True).count(),
            "production_active": db.query(SysUser).filter(SysUser.is_active == True, SysUser.is_production_dept == True).count(),
            "non_production_active": db.query(SysUser).filter(SysUser.is_active == True, SysUser.is_production_dept == False).count(),
            "locked_users": db.query(SysUser).filter(SysUser.role_locked == True).count(),
        }

        return jsonify(
            {
                "total": total,
                "page": page,
                "size": size,
                "stats": stats,
                "records": [_serialize_user(u, role_map, emp=emp_map.get(u.employee_id)) for u in items],
            }
        )
    finally:
        db.close()


@auth_bp.route("/users", methods=["POST"])
def create_user():
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可新增用户"}), 403

        data = request.get_json(silent=True) or {}
        username = str(data.get("username") or "").strip()
        name = str(data.get("name") or "").strip()
        if not username or not name:
            return jsonify({"detail": "域账号和姓名不能为空"}), 400

        exists = (
            db.query(SysUser)
            .filter(func.lower(SysUser.username) == username.lower())
            .first()
        )
        if exists:
            return jsonify({"detail": f"域账号 {username} 已存在"}), 400

        role_code = str(data.get("role") or "TEAM_LEADER").strip()
        if not db.query(SysRole).filter(SysRole.role_code == role_code).first():
            return jsonify({"detail": f"角色 {role_code} 不存在"}), 400

        password = str(data.get("password") or DEFAULT_USER_PASSWORD)
        user = SysUser(
            username=username,
            employee_id=str(data.get("employee_id") or username).strip(),
            name=name,
            hashed_password=hash_password(password),
            role=role_code,
            workshop_code=str(data.get("workshop_code") or "").strip() or None,
            managed_business_units=(
                ",".join(data["managed_business_units"])
                if isinstance(data.get("managed_business_units"), list)
                else (str(data.get("managed_business_units") or "").strip() or None)
            ),
            department_name=str(data.get("department_name") or "").strip() or None,
            position=str(data.get("position") or "").strip() or None,
            phone=str(data.get("phone") or "").strip() or None,
            email=str(data.get("email") or "").strip() or None,
            is_production_dept=bool(data.get("is_production_dept", False)),
            can_login=bool(data.get("can_login", True)),
            role_locked=True,
            is_active=bool(data.get("is_active", True)),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return jsonify({"message": "用户创建成功", "user": _serialize_user(user, _get_role_map(db))})
    finally:
        db.close()


@auth_bp.route("/users/<int:user_id>", methods=["PUT"])
def update_user(user_id):
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可修改用户权限"}), 403

        user = db.query(SysUser).filter(SysUser.id == user_id).first()
        if not user:
            return jsonify({"detail": "用户不存在"}), 404

        data = request.get_json(silent=True) or {}
        if user.username.lower() == "admin":
            if data.get("is_active") is False or data.get("can_login") is False:
                return jsonify({"detail": "内置系统管理员 admin 不可禁用登录"}), 400

        if "role" in data and data["role"]:
            role_code = str(data["role"]).strip()
            if not db.query(SysRole).filter(SysRole.role_code == role_code).first():
                return jsonify({"detail": f"角色 {role_code} 不存在"}), 400
            user.role = role_code
            user.role_locked = True

        if "can_login" in data:
            user.can_login = bool(data["can_login"])
            user.role_locked = True

        if "role_locked" in data:
            user.role_locked = bool(data["role_locked"])

        if "is_active" in data:
            user.is_active = bool(data["is_active"])

        if "managed_business_units" in data:
            mbu = data.get("managed_business_units")
            if isinstance(mbu, list):
                user.managed_business_units = ",".join([str(x).strip() for x in mbu if str(x).strip()]) or None
            else:
                user.managed_business_units = str(mbu or "").strip() or None
            user.role_locked = True

        for field in ("name", "workshop_code", "department_name", "position", "phone", "email"):
            if field in data and data[field] is not None:
                setattr(user, field, str(data[field]).strip() or None)

        db.commit()
        db.refresh(user)
        return jsonify({"message": "用户信息已更新", "user": _serialize_user(user, _get_role_map(db))})
    finally:
        db.close()


@auth_bp.route("/users/<int:user_id>/reset-password", methods=["POST"])
def reset_user_password(user_id):
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可重置密码"}), 403

        user = db.query(SysUser).filter(SysUser.id == user_id).first()
        if not user:
            return jsonify({"detail": "用户不存在"}), 404

        user.hashed_password = hash_password(DEFAULT_USER_PASSWORD)
        db.commit()
        return jsonify({"message": f"已将 {user.name} ({user.username}) 的密码重置为 {DEFAULT_USER_PASSWORD}"})
    finally:
        db.close()


@auth_bp.route("/users/reclassify", methods=["POST"])
def trigger_reclassify_users():
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可执行规则重算"}), 403
        res = reclassify_unlocked_users(db)
        return jsonify({"message": "已按 APHR 部门+岗位规则重算未锁定账号", **res})
    finally:
        db.close()


# ================= 角色与权限管理接口 =================

@auth_bp.route("/roles", methods=["GET"])
def list_roles():
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可访问角色管理"}), 403

        roles = db.query(SysRole).order_by(SysRole.sort_order.asc(), SysRole.role_code.asc()).all()
        user_counts = dict(
            db.query(SysUser.role, func.count(SysUser.id))
            .filter(SysUser.is_active == True)
            .group_by(SysUser.role)
            .all()
        )
        login_counts = dict(
            db.query(SysUser.role, func.count(SysUser.id))
            .filter(SysUser.is_active == True, SysUser.can_login == True)
            .group_by(SysUser.role)
            .all()
        )

        records = []
        for r in roles:
            records.append(
                {
                    "role_code": r.role_code,
                    "role_name": r.role_name,
                    "description": r.description or "",
                    "data_scope": r.data_scope,
                    "menu_permissions": r.menu_permissions or [],
                    "allow_login": bool(r.allow_login),
                    "is_system": bool(r.is_system),
                    "sort_order": r.sort_order,
                    "active_user_count": user_counts.get(r.role_code, 0),
                    "login_enabled_count": login_counts.get(r.role_code, 0),
                }
            )
        return jsonify({"roles": records, "permission_catalog": PERMISSION_CATALOG})
    finally:
        db.close()


@auth_bp.route("/roles", methods=["POST"])
def create_role():
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可新增角色"}), 403

        data = request.get_json(silent=True) or {}
        role_code = str(data.get("role_code") or "").strip().upper()
        role_name = str(data.get("role_name") or "").strip()
        if not role_code or not role_name:
            return jsonify({"detail": "角色编码和角色名称不能为空"}), 400

        if db.query(SysRole).filter(SysRole.role_code == role_code).first():
            return jsonify({"detail": f"角色编码 {role_code} 已存在"}), 400

        role = SysRole(
            role_code=role_code,
            role_name=role_name,
            description=str(data.get("description") or "").strip() or None,
            data_scope=str(data.get("data_scope") or "SELF").strip().upper(),
            menu_permissions=data.get("menu_permissions") or [],
            allow_login=bool(data.get("allow_login", True)),
            is_system=False,
            sort_order=int(data.get("sort_order", 50)),
        )
        db.add(role)
        db.commit()
        return jsonify({"message": "角色创建成功", "role_code": role.role_code})
    finally:
        db.close()


@auth_bp.route("/roles/<role_code>", methods=["PUT"])
def update_role(role_code):
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可修改角色"}), 403

        role = db.query(SysRole).filter(SysRole.role_code == role_code).first()
        if not role:
            return jsonify({"detail": "角色不存在"}), 404

        data = request.get_json(silent=True) or {}
        if role.role_code == "SYS_ADMIN" and data.get("allow_login") is False:
            return jsonify({"detail": "系统管理员角色不可关闭登录开关"}), 400

        if "role_name" in data and str(data["role_name"]).strip():
            role.role_name = str(data["role_name"]).strip()
        if "description" in data:
            role.description = str(data["description"] or "").strip()
        if "data_scope" in data and data["data_scope"]:
            role.data_scope = str(data["data_scope"]).strip().upper()
        if "menu_permissions" in data and isinstance(data["menu_permissions"], list):
            role.menu_permissions = data["menu_permissions"]
        if "allow_login" in data:
            role.allow_login = bool(data["allow_login"])
        if "sort_order" in data:
            role.sort_order = int(data["sort_order"])

        db.commit()
        return jsonify({"message": "角色配置已更新"})
    finally:
        db.close()


@auth_bp.route("/roles/<role_code>", methods=["DELETE"])
def delete_role(role_code):
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可删除角色"}), 403

        role = db.query(SysRole).filter(SysRole.role_code == role_code).first()
        if not role:
            return jsonify({"detail": "角色不存在"}), 404
        if role.is_system:
            return jsonify({"detail": "内置系统角色不可删除"}), 400

        used_count = db.query(SysUser).filter(SysUser.role == role_code).count()
        if used_count > 0:
            return jsonify({"detail": f"仍有 {used_count} 个用户绑定了该角色，请先调整用户角色"}), 400

        db.delete(role)
        db.commit()
        return jsonify({"message": "角色已删除"})
    finally:
        db.close()


@auth_bp.route("/roles/<role_code>/members", methods=["GET"])
def list_role_members(role_code):
    """查询指定角色下的成员列表（分页 + 关键词/在职筛选）"""
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可管理角色成员"}), 403

        role = db.query(SysRole).filter(SysRole.role_code == role_code).first()
        if not role:
            return jsonify({"detail": "角色不存在"}), 404

        page = max(1, int(request.args.get("page", 1)))
        size = min(100, max(1, int(request.args.get("size", 20))))
        keyword = (request.args.get("keyword") or "").strip()
        active_filter = (request.args.get("is_active") or "true").strip()

        q = db.query(SysUser).filter(SysUser.role == role_code)
        if active_filter in ("true", "1"):
            q = q.filter(SysUser.is_active == True)
        elif active_filter in ("false", "0"):
            q = q.filter(SysUser.is_active == False)

        if keyword:
            q = q.filter(
                or_(
                    SysUser.username.like(f"%{keyword}%"),
                    SysUser.name.like(f"%{keyword}%"),
                    SysUser.employee_id.like(f"%{keyword}%"),
                    SysUser.department_name.like(f"%{keyword}%"),
                    SysUser.position.like(f"%{keyword}%"),
                )
            )

        total = q.count()
        items = (
            q.order_by(SysUser.is_active.desc(), SysUser.can_login.desc(), SysUser.id.asc())
            .offset((page - 1) * size)
            .limit(size)
            .all()
        )
        role_map = _get_role_map(db)
        eids = [u.employee_id for u in items if u.employee_id]
        emp_map = (
            {e.employee_id: e for e in db.query(BaseEmployee).filter(BaseEmployee.employee_id.in_(eids)).all()}
            if eids else {}
        )

        return jsonify({
            "role_code": role.role_code,
            "role_name": role.role_name,
            "total": total,
            "page": page,
            "size": size,
            "records": [_serialize_user(u, role_map, emp=emp_map.get(u.employee_id)) for u in items],
        })
    finally:
        db.close()


@auth_bp.route("/roles/<role_code>/members", methods=["POST"])
def add_role_members(role_code):
    """批量向指定角色添加成员（自动锁定角色同步避免被 APHR 覆盖）"""
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可管理角色成员"}), 403

        role = db.query(SysRole).filter(SysRole.role_code == role_code).first()
        if not role:
            return jsonify({"detail": "角色不存在"}), 404

        data = request.get_json(silent=True) or {}
        raw_ids = data.get("user_ids") or []
        if not isinstance(raw_ids, list) or not raw_ids:
            return jsonify({"detail": "请至少选择一名用户"}), 400

        user_ids = []
        for uid in raw_ids:
            try:
                user_ids.append(int(uid))
            except (TypeError, ValueError):
                continue

        enable_login = bool(data.get("enable_login", role.allow_login))
        target_users = db.query(SysUser).filter(SysUser.id.in_(user_ids)).all()
        added = 0
        skipped_admin = False
        for u in target_users:
            if u.username.lower() == "admin" and role_code != "SYS_ADMIN":
                skipped_admin = True
                continue
            u.role = role_code
            u.role_locked = True
            if enable_login:
                u.can_login = True
            elif role_code == "EMPLOYEE" and not role.allow_login:
                u.can_login = False
            added += 1

        db.commit()
        msg = f"已添加 {added} 名成员至【{role.role_name}】（已自动锁定角色同步）"
        if skipped_admin:
            msg += "；内置 admin 账号已自动跳过"
        return jsonify({"message": msg, "added_count": added})
    finally:
        db.close()


@auth_bp.route("/roles/<role_code>/members/<int:user_id>", methods=["DELETE"])
def remove_role_member(role_code, user_id):
    """将成员从指定角色移出（回退至普通员工 EMPLOYEE 并锁定同步）"""
    db = SessionLocal()
    try:
        if not _is_admin_request(db):
            return jsonify({"detail": "仅系统管理员或厂长可管理角色成员"}), 403

        role = db.query(SysRole).filter(SysRole.role_code == role_code).first()
        if not role:
            return jsonify({"detail": "角色不存在"}), 404

        user = db.query(SysUser).filter(SysUser.id == user_id).first()
        if not user:
            return jsonify({"detail": "用户不存在"}), 404

        if user.username.lower() == "admin" and role_code == "SYS_ADMIN":
            return jsonify({"detail": "内置管理员 admin 不可移出系统管理员角色"}), 400

        if user.role != role_code:
            return jsonify({"detail": "该用户当前不属于此角色"}), 400

        if role_code == "EMPLOYEE":
            return jsonify({"detail": "普通员工为默认基础角色，请通过其他角色【添加成员】或用户管理变更其角色"}), 400

        emp_role = db.query(SysRole).filter(SysRole.role_code == "EMPLOYEE").first()
        user.role = "EMPLOYEE"
        user.can_login = bool(emp_role.allow_login) if emp_role else False
        user.role_locked = True
        db.commit()
        return jsonify({"message": f"已将 {user.name} ({user.username}) 移出【{role.role_name}】"})
    finally:
        db.close()
