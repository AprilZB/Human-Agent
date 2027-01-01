from sqlalchemy import Column, Integer, String, Text, TIMESTAMP, text, JSON
from app.core.database import Base

class SysConfig(Base):
    __tablename__ = "sys_config"

    id = Column(Integer, primary_key=True, index=True)
    config_key = Column(String(100), unique=True, nullable=False)
    config_value = Column(Text, nullable=False)
    description = Column(String(255))


from sqlalchemy import DECIMAL, Boolean, Time

class SysAttendanceRule(Base):
    __tablename__ = 'sys_attendance_rule'
    shift_code = Column(String(50), primary_key=True)
    shift_name = Column(String(100), nullable=False)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    is_cross_day = Column(Boolean, default=False)
    meal_break_hours = Column(DECIMAL(10, 2), default=1.25)
    standard_work_hours = Column(DECIMAL(10, 2), default=8.0)
    is_overtime_counted = Column(Boolean, default=True)
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))


class SysRole(Base):
    """系统角色与权限定义表（支持生产管理、高管观察员及未来员工自助平台扩展）"""
    __tablename__ = 'sys_role'

    role_code = Column(String(50), primary_key=True)                          # 角色编码
    role_name = Column(String(100), nullable=False)                           # 角色名称
    description = Column(String(255), nullable=True)                          # 角色说明
    data_scope = Column(String(50), default='SELF', nullable=False)           # ALL / WORKSHOP / TEAM / SELF
    menu_permissions = Column(JSON, nullable=True)                            # 菜单及自助能力权限列表
    allow_login = Column(Boolean, default=True, nullable=False)               # 该角色是否默认开放登录
    is_system = Column(Boolean, default=False, nullable=False)                # 内置角色不可删除
    sort_order = Column(Integer, default=0, nullable=False)
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )


class SysUser(Base):
    """系统登录账号表（由 APHR 人员域账号自动同步，默认密码 Accu@1126）"""
    __tablename__ = 'sys_user'

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(100), unique=True, index=True, nullable=False)   # 域账号（无域账号时回退工号）
    employee_id = Column(String(50), index=True, nullable=True)               # 关联 APHR 工号
    name = Column(String(100), nullable=False)                                # 员工姓名
    hashed_password = Column(String(255), nullable=False)                     # 密码哈希
    role = Column(String(50), default='EMPLOYEE', nullable=False)             # 系统角色编码（对应 sys_role.role_code）
    workshop_code = Column(String(100), nullable=True)                        # 所属车间
    managed_business_units = Column(String(500), nullable=True)               # 管辖事业部（逗号分隔，供总监/副总按事业部隔离查看）
    department_name = Column(String(200), nullable=True)                      # 所属部门
    position = Column(String(100), nullable=True)                             # 岗位
    phone = Column(String(50), index=True, nullable=True)                     # 手机号（用于钉钉/CASDoor匹配）
    email = Column(String(150), nullable=True)                                # 邮箱
    dingtalk_userid = Column(String(100), index=True, nullable=True)          # 钉钉 UserID
    is_production_dept = Column(Boolean, default=False, nullable=False)       # 是否生产部门（由 APHR 部门路径自动判定）
    can_login = Column(Boolean, default=False, nullable=False)                # 是否允许登录系统（非生产部门默认禁止，高层与人工授权放行）
    role_locked = Column(Boolean, default=False, nullable=False)              # 管理员手动修改过角色/权限后锁定，APHR 同步不覆盖
    is_active = Column(Boolean, default=True, nullable=False)                 # 是否启用（离职自动禁用）
    last_login_at = Column(TIMESTAMP, nullable=True)
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )


class SysEmailSendLog(Base):
    """出勤日报邮件发送日志（用于幂等防重、审计追溯与失败排查）"""
    __tablename__ = 'sys_email_send_log'

    id = Column(Integer, primary_key=True, autoincrement=True)
    report_date = Column(String(20), index=True, nullable=False)        # 统计日期 YYYY-MM-DD (T-1)
    scope_type = Column(String(30), index=True, nullable=False)         # WORKSHOP / BUSINESS_UNIT / TEST
    scope_key = Column(String(120), index=True, nullable=False)         # 车间名或事业部名
    recipient_id = Column(String(50), nullable=True)                    # 收件人工号
    recipient_name = Column(String(100), nullable=True)                 # 收件人姓名
    recipient_email = Column(String(150), index=True, nullable=False)   # 收件邮箱
    subject = Column(String(255), nullable=False)                       # 邮件主题
    summary_json = Column(JSON, nullable=True)                          # 当次统计KPI快照
    status = Column(String(20), index=True, nullable=False)             # SENT / FAILED / SKIPPED
    error_msg = Column(Text, nullable=True)                             # 失败原因
    trigger_type = Column(String(20), default='SCHEDULED', nullable=False)  # SCHEDULED / MANUAL / TEST
    sent_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))
