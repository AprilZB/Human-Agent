from sqlalchemy import (
    Column,
    Integer,
    BigInteger,
    String,
    Text,
    Boolean,
    DATETIME,
    TIMESTAMP,
    JSON,
    Numeric,
    Index,
    text,
)
from app.core.database import Base


class SysAlertRule(Base):
    """异常预警规则配置表（支持自定义阈值、预警级别、启停开关及按规则独立控制钉钉推送）"""
    __tablename__ = "sys_alert_rule"
    __table_args__ = (
        Index("idx_alert_rule_cat", "category"),
        {"comment": "异常预警规则配置表（可扩展规则引擎元数据，支持后台动态调参）"},
    )

    rule_code = Column(String(64), primary_key=True, comment="规则唯一编码")
    rule_name = Column(String(120), nullable=False, comment="规则名称")
    category = Column(String(50), nullable=False, comment="预警分类（人员资质/考勤合规/关键岗位/设备运行/品质良率）")
    description = Column(String(400), comment="规则触发条件与业务说明")
    is_enabled = Column(Boolean, nullable=False, default=True, comment="是否启用本规则（1启用/0停用）")
    default_severity = Column(String(20), nullable=False, default="WARNING", comment="默认级别（CRITICAL严重红/WARNING警告橙/INFO提示黄）")
    threshold_warn = Column(Numeric(10, 2), comment="预警阈值（黄/橙灯，如30天、30小时、2小时、98.5%）")
    threshold_critical = Column(Numeric(10, 2), comment="严重告警阈值（红灯，如0天、36小时、4小时、97.0%）")
    threshold_unit = Column(String(32), comment="阈值单位（天/小时/人/%/件）")
    scope_role = Column(String(50), default="ALL", comment="默认可见角色范围（ALL/TEAM_LEADER/WORKSHOP_MANAGER/PLANT_DIRECTOR）")
    show_in_marquee = Column(Boolean, nullable=False, default=True, comment="是否推送至驾驶舱顶部走马灯（1是/0否）")
    notify_dingtalk = Column(Boolean, nullable=False, default=False, comment="是否自动推送钉钉工作通知（默认关闭防刷屏，可按规则单独开启）")
    notify_target_ids = Column(String(300), comment="钉钉自动推送默认接收人工号列表（逗号分隔，空则按车间/主管路由）")
    cooldown_minutes = Column(Integer, nullable=False, default=240, comment="同一预警钉钉重复推送冷却时间（分钟）")
    sort_order = Column(Integer, nullable=False, default=10, comment="展示排序权重")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="规则最后修改时间",
    )


class BizAlertEvent(Base):
    """统一异常预警事件台账表（巡检自动生成、去重防抖、支持人工确认/处置/条件恢复自动销警及钉钉催办）"""
    __tablename__ = "biz_alert_event"
    __table_args__ = (
        Index("idx_alert_evt_status_sev", "status", "severity"),
        Index("idx_alert_evt_rule", "rule_code"),
        Index("idx_alert_evt_cat", "category"),
        Index("idx_alert_evt_ws", "workshop_code"),
        Index("idx_alert_evt_last_det", "last_detected_at"),
        {"comment": "统一异常预警事件台账表（闭环管理：OPEN待处理/ACKED已确认/RESOLVED已处置/AUTO_RESOLVED自动销警/IGNORED忽略）"},
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="预警事件自增主键")
    dedup_key = Column(String(180), unique=True, nullable=False, comment="去重唯一键（规则编码+对象标识+周期，防重复刷屏）")
    rule_code = Column(String(64), nullable=False, comment="触发规则编码（关联sys_alert_rule）")
    category = Column(String(50), nullable=False, comment="预警分类（人员资质/考勤合规/关键岗位/设备运行/品质良率）")
    severity = Column(String(20), nullable=False, default="WARNING", comment="严重级别（CRITICAL严重红/WARNING警告橙/INFO提示黄）")
    status = Column(String(20), nullable=False, default="OPEN", comment="闭环状态（OPEN待处理/ACKED已确认/RESOLVED已处置/AUTO_RESOLVED自动销警/IGNORED已忽略）")

    workshop_code = Column(String(100), comment="所属车间")
    team_code = Column(String(64), comment="所属班组")
    target_type = Column(String(40), comment="异常对象类型（EMPLOYEE/WORKSTATION/EQUIPMENT/WORK_ORDER/QUALITY）")
    target_id = Column(String(100), comment="异常对象编号（工号/工位号/设备号/工单号）")
    target_name = Column(String(150), comment="异常对象名称")
    metric_value = Column(String(100), comment="当前触发指标实测值（如：剩余12天、38.5H、维修3.2H）")
    threshold_value = Column(String(100), comment="对应判定阈值（如：≤30天、≥36H、≥2H）")

    title = Column(String(250), nullable=False, comment="预警标题（走马灯与列表展示）")
    detail = Column(Text, comment="异常详细诊断信息与建议处置动作")
    extra_data = Column(JSON, comment="结构化扩展上下文JSON（如具体证书清单、涉及工单、推荐替补人员）")

    first_detected_at = Column(DATETIME, nullable=False, comment="首次触发时间")
    last_detected_at = Column(DATETIME, nullable=False, comment="最近一次巡检命中时间")
    hit_count = Column(Integer, nullable=False, default=1, comment="累计巡检命中次数")

    dingtalk_notified = Column(Boolean, nullable=False, default=False, comment="是否已发过钉钉工作通知")
    last_notified_at = Column(DATETIME, comment="最近一次钉钉推送时间")
    notified_targets = Column(String(300), comment="最近一次钉钉推送接收人")

    handled_by = Column(String(100), comment="确认/处置人姓名或工号")
    handled_at = Column(DATETIME, comment="确认/处置时间")
    handle_note = Column(String(500), comment="处置说明或忽略原因")
    resolved_at = Column(DATETIME, comment="销警/闭环完成时间")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="最后更新时间",
    )
