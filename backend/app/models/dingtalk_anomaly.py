from sqlalchemy import (
    Column,
    Integer,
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


class BizDingtalkAnomaly(Base):
    """钉钉《生产异常汇报》流程同步台账表（每小时从钉钉工作流中台全字段同步，驱动走马灯预警与知识库自动归档）"""
    __tablename__ = "biz_dingtalk_anomaly"
    __table_args__ = (
        Index("idx_dt_anom_status_time", "status", "create_time"),
        Index("idx_dt_anom_type", "anomaly_type"),
        Index("idx_dt_anom_ws", "workshop_name"),
        Index("idx_dt_anom_mapped_ws", "mapped_workshop_code"),
        Index("idx_dt_anom_create", "create_time"),
        {"comment": "钉钉《生产异常汇报》流程同步台账表（含29项表单字段、审批流及知识库归档关联）"},
    )

    instance_id = Column(String(128), primary_key=True, comment="钉钉流程实例ID（主键）")
    business_id = Column(String(64), unique=True, index=True, comment="钉钉流程编号（BusinessId）")
    process_code = Column(String(128), comment="钉钉审批模板编码（ProcessCode）")
    process_name = Column(String(100), default="生产异常汇报", comment="流程名称")
    title = Column(String(300), nullable=False, comment="流程实例标题")
    status = Column(String(32), nullable=False, comment="流程状态（RUNNING运行中/COMPLETED已完成/TERMINATED已终止）")
    result = Column(String(32), comment="审批结果（agree通过/refuse拒绝/空）")
    duration_min = Column(Integer, default=0, comment="流程运行时长（分钟）")
    create_time = Column(DATETIME, comment="流程发起时间（本地北京时间）")
    finish_time = Column(DATETIME, comment="流程完成时间（本地北京时间）")

    # 组织、工序与异常定性
    division_name = Column(String(100), comment="产业事业部")
    dept_name = Column(String(150), comment="所属部门")
    workshop_name = Column(String(100), comment="钉钉表单车间名称")
    mapped_workshop_code = Column(String(100), comment="映射本系统车间编码")
    process_name_step = Column(String(150), comment="异常工序名称")
    anomaly_type = Column(String(50), nullable=False, default="其它", comment="异常细分类（工艺异常/质量异常/物料异常/设备异常/其它）")
    anomaly_theme = Column(String(300), comment="异常主题")
    other_anomaly_note = Column(String(300), comment="其它异常说明")
    anomaly_level = Column(String(32), comment="异常等级（黑/黄/灰）")
    is_recurring = Column(String(32), comment="是否重复发生（首次/重复发生）")
    impact_hours = Column(Numeric(10, 2), comment="异常影响时长（小时）")
    report_date_str = Column(String(64), comment="表单填写异常发生日期")

    # 预留字段（待钉钉中台后续补充后自动落库与SAP/设备台账联动）
    order_no = Column(String(64), index=True, comment="关联SAP生产订单号（预留，待中台补充）")
    batch_no = Column(String(64), comment="关联生产批次号（预留，待中台补充）")
    material_code = Column(String(64), index=True, comment="关联产品物料编码（预留，待中台补充）")
    equipment_code = Column(String(64), comment="关联异常设备编码（预留，待中台补充）")
    defect_qty = Column(Integer, comment="异常/不良品数量（预留，待中台补充）")

    # 汇报人与责任人（自动通过 base_employee.dingtalk_userid 映射本系统工号）
    originator_userid = Column(String(100), comment="发起人钉钉UserID")
    originator_emp_id = Column(String(50), comment="发起人本系统工号")
    originator_name = Column(String(100), comment="发起人/汇报人姓名")
    resp_dept = Column(String(150), comment="责任单位")
    resp_userid = Column(String(100), comment="责任人钉钉UserID")
    resp_emp_id = Column(String(50), comment="责任人本系统工号")
    resp_name = Column(String(100), comment="责任人姓名")
    has_related_resp = Column(String(16), comment="是否有相关责任人（是/否）")
    related_resp_depts = Column(JSON, comment="相关责任单位列表JSON")
    related_resp_names = Column(String(200), comment="相关责任人姓名")
    qa_approver_name = Column(String(100), comment="指定质量QA审批人姓名")

    # 8D 根因分析、处置与闭环确认
    anomaly_desc = Column(Text, comment="异常现象详细描述")
    preliminary_cause = Column(Text, comment="初步原因分析")
    temp_action = Column(Text, comment="临时应急处置措施")
    root_cause = Column(Text, comment="真因分析（Root Cause）")
    long_term_action = Column(Text, comment="长期预防与改善措施")
    expected_finish_date = Column(String(64), comment="预计完成日期")
    applicant_confirm = Column(Text, comment="申请人确认效果")
    qa_confirm = Column(Text, comment="质量QA确认效果")
    close_confirm_time = Column(String(64), comment="异常关闭时间确认")

    # 现场图片、云盘附件、审批流与知识库归档追踪
    photo_urls = Column(JSON, comment="异常情况现场图片URL列表JSON")
    attachments = Column(JSON, comment="异常情况钉钉云盘附件元数据JSON")
    operation_records = Column(JSON, comment="已翻译姓名的审批及系统催办流水JSON")
    active_tasks = Column(JSON, comment="当前待办审批节点与卡点处理人JSON")
    raw_form_json = Column(JSON, comment="原始29项钉钉表单组件值备份JSON")
    kb_archived = Column(Boolean, nullable=False, default=False, comment="是否已自动归档至企业知识库（1是/0否）")
    kb_doc_uid = Column(String(64), index=True, comment="关联企业知识库文档UID")
    synced_at = Column(DATETIME, comment="本系统最近一次同步时间")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="本地创建时间")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地最后更新时间",
    )
