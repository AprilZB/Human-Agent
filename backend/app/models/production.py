from sqlalchemy import Column, Integer, String, TIMESTAMP, text, DATETIME, DATE, Boolean, JSON, ForeignKey, DECIMAL, Enum
from sqlalchemy.orm import relationship
from app.core.database import Base

class BaseProcess(Base):
    __tablename__ = 'base_process'
    __table_args__ = {"comment": "标准工序档案表（按工厂+工作中心+标准文本码+工序描述去重聚合，保留人工维护的技能矩阵）"}
    process_code = Column(String(50), primary_key=True, comment="标准工序唯一编码（如工厂-工作中心-标准文本码）")
    factory_no = Column(String(20), default='4110', index=True, comment="工厂编码")
    work_center_code = Column(String(64), index=True, comment="SAP工作中心编码")
    work_center_name = Column(String(150), comment="SAP工作中心描述")
    standard_text_key = Column(String(64), index=True, comment="SAP标准文本码（Standard_Text_Key）")
    process_name = Column(String(150), nullable=False, comment="标准工序名称/描述")
    control_key = Column(String(32), comment="SAP默认控制码")
    unit = Column(String(32), comment="默认计量单位")
    required_skills = Column(JSON, nullable=False, comment="该工序要求的人员技能标签列表（同步不覆盖人工配置）")
    standard_time_min = Column(DECIMAL(12, 4), comment="参考标准工时（分钟/件，同工序多物料均值）")
    standard_time_sec = Column(Integer, comment="参考标准工时（秒/件）")
    bound_bom_code = Column(String(50), comment="绑定的BOM编码")
    data_source = Column(String(20), default='MANUAL', comment="数据来源（SAP/MANUAL）")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="本地创建时间")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地最后同步更新时间",
    )

class BizProductionOrder(Base):
    """生产订单主档案表（由SAP订单工序表头拆出并关联订单状态，兼容手工导入订单）"""
    __tablename__ = 'biz_production_order'
    __table_args__ = (
        {'comment': '生产订单主档案表（由SAP mt_production_order_operation表头拆出+订单状态联合，兼容手工订单）'},
    )

    order_code = Column(String(50), primary_key=True, comment='生产订单号（SAP AUFNR，主键）')
    factory_no = Column(String(20), index=True, comment='工厂编码（WERKS）')
    material_code = Column(String(100), nullable=False, index=True, comment='父件物料编码（MATNR）')
    order_type = Column(String(32), index=True, comment='SAP订单类型（如MP01标准单/MP06返工单）')
    batch_no = Column(String(64), index=True, comment='生产批次号（CHARG）')
    routing_code = Column(String(100), comment='工艺路线编码（组/计数器或本地路线编码）')
    routing_version = Column(String(64), comment='工艺路线版本')
    storage_location = Column(String(64), comment='入库库存地点')
    target_quantity = Column(DECIMAL(14, 3), nullable=False, default=0, comment='计划总产量（GAMNG）')
    base_unit = Column(String(32), comment='基本计量单位')
    release_date = Column(DATE, comment='订单下达日期')
    plan_start_time = Column(DATETIME, index=True, comment='计划开始时间')
    plan_end_time = Column(DATETIME, comment='计划结束时间')
    sap_create_date = Column(DATE, comment='SAP创建日期')
    sap_creator = Column(String(64), comment='SAP创建者')
    sap_change_date = Column(DATE, comment='SAP最后修改日期')
    sap_last_changed_by = Column(String(64), comment='SAP最后修改者')
    operation_count = Column(Integer, default=0, comment='订单包含工序行数')
    work_centers = Column(String(255), comment='涉及工作中心编码汇总（逗号分隔）')
    status = Column(String(32), default='RELEASED', index=True, comment='本系统映射主状态（CREATED/RELEASED/IN_PROGRESS/CONFIRMED/DELIVERED/TECO/SETTLED/DELETED）')
    sap_status_codes = Column(String(255), comment='SAP当前生效状态短码集合（如REL,GMPS,PCNF）')
    sap_status_desc = Column(String(500), comment='SAP当前生效状态中文描述集合')
    status_updated_at = Column(DATETIME, comment='订单状态最近变更时间')
    data_source = Column(String(20), nullable=False, default='MANUAL', index=True, comment='数据来源（SAP/MANUAL）')
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment='本地创建时间')
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment='本地最后同步更新时间',
    )

class BizWorkOrder(Base):
    """生产派工任务工单表（由未关闭SAP生产订单的未完工工序自动拆出，兼容手工派工单）"""
    __tablename__ = 'biz_work_order'
    __table_args__ = (
        {'comment': '生产派工任务工单表（关联生产订单与标准工序，供派工工作台AI人员匹配与派发）'},
    )

    work_order_code = Column(String(50), primary_key=True, comment='派工单号（SAP自动拆单格式：WO-订单号-工序行）')
    order_code = Column(String(50), ForeignKey('biz_production_order.order_code'), index=True, comment='关联生产订单号')
    factory_no = Column(String(20), index=True, comment='工厂编码（WERKS）')
    operation_line = Column(String(32), comment='SAP工序行号（VORNR，如0010/0020）')
    work_center_code = Column(String(64), index=True, comment='SAP工作中心编码（ARBPL）')
    work_center_name = Column(String(150), comment='SAP工作中心描述')
    process_code = Column(String(50), ForeignKey('base_process.process_code'), nullable=True, comment='关联标准工序编码（可空）')
    operation_desc = Column(String(255), comment='工序名称/描述（SAP工序描述或标准工序名）')
    operation_qty = Column(DECIMAL(14, 3), comment='工序计划数量')
    unit = Column(String(32), comment='工序计量单位')
    team_code = Column(String(50), comment='分配班组编码')
    required_count = Column(Integer, default=1, comment='建议/需求作业人数')
    status = Column(String(20), default='PENDING', index=True, comment='派工状态（PENDING待派工/UNASSIGNED未指派/ASSIGNED已派工/COMPLETED已完成）')
    sap_op_status = Column(String(32), comment='对应SAP工序映射主状态')
    sap_op_status_codes = Column(String(255), comment='对应SAP工序当前生效状态短码集合')
    data_source = Column(String(20), nullable=False, default='MANUAL', index=True, comment='数据来源（SAP/MANUAL）')
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment='本地创建时间')
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment='本地最后同步更新时间',
    )

    process = relationship("BaseProcess")

class TaskPersonnelAssignment(Base):
    __tablename__ = 'task_personnel_assignment'
    id = Column(Integer, primary_key=True, autoincrement=True)
    work_order_code = Column(String(50), ForeignKey('biz_work_order.work_order_code'))
    employee_id = Column(String(50), nullable=False)
    recommend_reason = Column(String(1000))
    status = Column(String(20), default='AI_RECOMMENDED')
    confirmed_by = Column(String(50))
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))

class BizProductionConfirmation(Base):
    """生产工单报工确认档案表（SAP中台accupath_ods_order_confirmation同步+手工导入兼容）"""
    __tablename__ = 'biz_production_confirmation'
    __table_args__ = (
        {'comment': '生产工单报工确认档案表（SAP中台同步+手工导入兼容，待生产订单同步后支持联合关联）'},
    )

    id = Column(Integer, primary_key=True, autoincrement=True, comment='本地自增主键')
    sap_id = Column(String(128), unique=True, index=True, comment='SAP报工唯一主键（确认单号-计数器）')
    order_code = Column(String(64), nullable=False, index=True, comment='SAP生产订单号（AUFNR）')
    material_code = Column(String(100), nullable=False, index=True, comment='物料编码（MATNR）')
    operation_activity = Column(String(32), comment='操作/活动工序行号（VORNR）')
    work_center_code = Column(String(64), index=True, comment='工作中心编码（ARBPL）')
    batch_no = Column(String(64), comment='生产批次号（优先匹配订单工序ODS）')
    yield_quantity = Column(DECIMAL(14, 3), default=0, comment='产量/合格品数量（LMNGA）')
    scrap_quantity = Column(DECIMAL(14, 3), default=0, comment='报废数量（XMNGA）')
    unit = Column(String(32), comment='基本计量单位（MEINH）')
    confirmation_unit = Column(String(32), comment='确认计量单位（GMEIN）')
    confirmation_no = Column(String(64), index=True, comment='SAP确认单号（RUECK）')
    counter = Column(String(32), comment='SAP确认计数器（RMZHL）')
    plant = Column(String(32), index=True, comment='工厂编码（WERKS）')
    exec_datetime = Column(DATETIME, index=True, comment='实际执行开始时间')
    finish_datetime = Column(DATETIME, comment='实际完成时间')
    posting_date = Column(DATE, index=True, comment='SAP记账日期（BUDAT）')
    cancel_flag = Column(Enum('Y', 'N'), default='N', comment='取消确认标识（Y表示冲销抵消记录/N正常）')
    reversed_flag = Column(Enum('Y', 'N'), default='N', comment='已冲销标识（Y表示该确认已被冲销/N正常）')
    canceled_confirmation = Column(String(32), comment='取消的确认计数器（STZHL）')
    final_confirmation = Column(String(16), comment='最终确认标识（X表示最终确认）')
    process_code = Column(String(64), comment='工序编码/操作活动号')
    process_name = Column(String(150), comment='工序名称（优先关联标准工序/订单工序描述）')
    employee_id = Column(String(64), comment='报工人/SAP输入者账号（ERNAM）')
    employee_name = Column(String(100), comment='报工人姓名')
    work_hours = Column(DECIMAL(14, 3), comment='实际工时数值')
    work_hours_unit = Column(String(20), comment='工时单位（如MIN分钟/MS）')
    deviation_reason = Column(String(64), comment='差异原因编码（GRUND）')
    deviation_reason_desc = Column(String(255), comment='差异原因描述')
    confirmation_text = Column(String(255), comment='确认文本备注')
    object_identifier = Column(String(64), comment='SAP对象标识（ARBID）')
    operation_task_list_no = Column(String(64), comment='工序的任务清单号（AUFPL，预留关联生产订单）')
    general_order_counter = Column(String(32), comment='订单的通用计数器（APLZL，预留关联生产订单）')
    entry_datetime = Column(DATETIME, comment='SAP输入时间')
    last_changed_date = Column(DATE, comment='SAP上次更改日期')
    last_changed_by = Column(String(64), comment='SAP上次更改者账号')
    data_source = Column(String(20), nullable=False, default='MANUAL', comment='数据来源（SAP/MANUAL）')
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment='本地创建时间')
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment='本地最后同步更新时间',
    )




class BizEmployeeAttendance(Base):
    __tablename__ = 'biz_employee_attendance'
    id = Column(Integer, primary_key=True, autoincrement=True)
    attendance_date = Column(DATE, nullable=False) # 工作日期
    employee_id = Column(String(50), nullable=False) # 工号
    shift_code = Column(String(100)) # 排班（优先盖雅权威排班）
    is_holiday = Column(Boolean, default=False)
    actual_punch_in = Column(DATETIME) # 签到时间（APHR打卡同步）
    actual_punch_out = Column(DATETIME) # 签退时间（APHR打卡同步）
    actual_work_hours = Column(DECIMAL(10, 2), default=0) # 实际打卡工时（APHR）
    calculated_overtime = Column(DECIMAL(10, 2), default=0) # 核算加班工时
    attendance_type = Column(String(50)) # 出勤类型（正常/请假/出差/休息等）
    attendance_status = Column(String(50)) # 状态
    gaia_org_name = Column(String(150)) # 盖雅组织名称
    gaia_shift_name = Column(String(100)) # 盖雅原始排班班次名称
    gaia_leave_hours = Column(DECIMAL(10, 2), default=0) # 盖雅请假折算小时数
    gaia_overtime_hours = Column(DECIMAL(10, 2), default=0) # 盖雅加班单合计小时数
    gaia_overtime_status = Column(String(32)) # 盖雅加班单状态（审批中/完成）
    leaves_json = Column(JSON) # 盖雅请假单明细列表
    trips_json = Column(JSON) # 盖雅出差/外出单明细列表
    overtimes_json = Column(JSON) # 盖雅加班单明细列表
    gaia_sync_time = Column(DATETIME) # 盖雅明细同步时间
    sync_time = Column(DATETIME) # 同步时间
    external_source = Column(String(50), default='GaiaWorks') # 数据来源
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))


class BizGaiaOvertimeSubmission(Base):
    """盖雅批量加班提交记录表（关联 POST /api/Microport/overtime/submit 审批流程号 FormNo）"""
    __tablename__ = 'biz_gaia_overtime_submission'
    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_no = Column(String(40), nullable=False, index=True, comment='本地提交批次号')
    company_code = Column(String(32), nullable=False, default='1000', comment='盖雅公司代码')
    employee_id = Column(String(50), nullable=False, index=True, comment='员工工号 EmpId')
    employee_name = Column(String(100), comment='员工姓名')
    workshop_code = Column(String(100), index=True, comment='所属车间')
    ot_date = Column(DATE, nullable=False, index=True, comment='排班日期 OTDate')
    ot_actual_date = Column(DATE, nullable=False, comment='实际加班日期 OTActualDate')
    start_time = Column(String(16), nullable=False, comment='开始时间 HH:mm')
    end_time = Column(String(16), nullable=False, comment='结束时间 HH:mm')
    planned_hours = Column(DECIMAL(10, 2), default=0, comment='申报加班时长(小时)')
    remark = Column(String(255), comment='加班说明')
    submit_status = Column(String(20), nullable=False, default='PENDING', index=True, comment='SUCCESS/FAIL')
    gaia_form_no = Column(String(64), index=True, comment='盖雅流程单号 FormNo')
    gaia_form_title = Column(String(255), comment='盖雅流程标题 FormTitle')
    gaia_total_hours = Column(String(32), comment='盖雅返回该员工合并总时数 TotalHours')
    gaia_date_range = Column(String(64), comment='盖雅返回日期范围 DateRange')
    error_message = Column(String(500), comment='失败原因 ErrorMessage')
    submitted_by = Column(String(100), comment='提交操作人')
    submitted_at = Column(DATETIME, nullable=False, index=True, comment='提交时间')


class BizEmployeeDailyGrade(Base):
    __tablename__ = 'biz_employee_daily_grade'
    id = Column(Integer, primary_key=True, autoincrement=True)
    grade_date = Column(DATE, nullable=False)
    employee_id = Column(String(50), nullable=False)
    score = Column(Integer, default=0) # -4, -2, 0, 2, 4
    remark = Column(String(255))
    graded_by = Column(String(50))
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))


class BizGradingMonthlyBatch(Base):
    """月度考评汇总提交单（按月 + 车间提交，按车间管理矩阵三级审批线流转）"""
    __tablename__ = 'biz_grading_monthly_batch'
    id = Column(Integer, primary_key=True, autoincrement=True)
    grade_month = Column(String(16), nullable=False, index=True)              # YYYY-MM
    workshop_code = Column(String(64), nullable=False, index=True)            # 所属正式车间
    submitted_by = Column(String(50), nullable=False)                         # 提交人工号/账号
    submitted_by_name = Column(String(100))                                   # 提交人姓名
    submitted_at = Column(DATETIME, nullable=False)
    status = Column(String(24), nullable=False, default='PENDING', index=True)  # PENDING / APPROVED / REJECTED
    current_step = Column(Integer, default=1)                                 # 当前待审节点序号（1..N）
    current_approver_id = Column(String(50), index=True)                      # 当前待审人工号
    current_approver_name = Column(String(100))                               # 当前待审人姓名
    current_approver_level = Column(String(32))                               # SUPERVISOR / MANAGER / DEPT_HEAD
    approval_chain_json = Column(JSON)                                        # 解析后的审批链快照
    employee_count = Column(Integer, default=0)
    avg_score = Column(DECIMAL(10, 2), default=80)
    reject_reason = Column(String(500))
    aphr_sync_status = Column(String(32), default='PENDING_SYNC')             # PENDING_SYNC / SYNCED（预留后期回写APHR）
    approved_at = Column(DATETIME, nullable=True)
    updated_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), onupdate=text("CURRENT_TIMESTAMP"))


class BizGradingMonthlyItem(Base):
    """月度考评汇总单明细快照（每员工一条，后期供审批查看及回写APHR）"""
    __tablename__ = 'biz_grading_monthly_item'
    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_id = Column(Integer, nullable=False, index=True)
    grade_month = Column(String(16), nullable=False, index=True)
    workshop_code = Column(String(64), nullable=False)
    employee_id = Column(String(50), nullable=False, index=True)
    employee_name = Column(String(100), nullable=False)
    base_score = Column(Integer, default=80)
    total_delta = Column(Integer, default=0)
    monthly_score = Column(Integer, default=80)
    remark_count = Column(Integer, default=0)
    detail_json = Column(JSON)                                                # 当月加减分日期、分值与说明摘要


class BizGradingApprovalLog(Base):
    """月度考评审批节点流转日志"""
    __tablename__ = 'biz_grading_approval_log'
    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_id = Column(Integer, nullable=False, index=True)
    step_no = Column(Integer, default=1)
    approver_level = Column(String(32))
    approver_id = Column(String(50))
    approver_name = Column(String(100))
    action = Column(String(24), nullable=False)                               # SUBMIT / APPROVE / REJECT
    comment = Column(String(500))
    acted_at = Column(DATETIME, nullable=False)


class BizEquipment(Base):
    """设备台账与非完全IoT人工点检/维保记录"""
    __tablename__ = 'biz_equipment'
    equipment_code = Column(String(50), primary_key=True)
    equipment_name = Column(String(120), nullable=False)
    category = Column(String(80), nullable=False)
    workshop_code = Column(String(50), default='中包车间')
    team_code = Column(String(50), default='ZB_TEAM_1')
    station_code = Column(String(50))
    status = Column(String(30), default='RUNNING')  # RUNNING, MAINT_DUE, REPAIRING, STANDBY
    today_inspected = Column(Boolean, default=True)
    last_inspect_time = Column(DATETIME)
    inspector_name = Column(String(100))
    next_maint_date = Column(DATE)
    est_repair_hours = Column(DECIMAL(10, 2), default=0)
    repair_count_shift = Column(Integer, default=0)
    remark = Column(String(500))
    updated_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))


class BizProcessDefectLog(Base):
    """制程不良明细记录 (SAP废品 + 人工抽检补录)"""
    __tablename__ = 'biz_process_defect_log'
    id = Column(Integer, primary_key=True, autoincrement=True)
    defect_code = Column(String(50), nullable=False)
    defect_name = Column(String(120), nullable=False)
    workshop_code = Column(String(50), default='中包车间')
    team_code = Column(String(50), default='ZB_TEAM_1')
    order_code = Column(String(50))
    defect_qty = Column(Integer, default=0)
    total_inspected_qty = Column(Integer, default=1000)
    root_cause = Column(String(500))
    action_taken = Column(String(500))
    record_date = Column(DATE, nullable=False)
    recorded_by = Column(String(100))
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))


class BizWorkstationStatus(Base):
    """工位分布与人员岗位关注状态"""
    __tablename__ = 'biz_workstation_status'
    station_code = Column(String(50), primary_key=True)
    station_name = Column(String(100), nullable=False)
    workshop_code = Column(String(50), default='中包车间')
    team_code = Column(String(50), default='ZB_TEAM_1')
    station_tag = Column(String(30), default='NORMAL')  # KEY, SUPPORT, NEW, GAP, FOCUS, NORMAL
    is_key_station = Column(Boolean, default=False)
    current_employee_id = Column(String(50))
    current_employee_name = Column(String(100))
    status = Column(String(30), default='ACTIVE')
    remark = Column(String(255))
    updated_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))


class BizAlertMarquee(Base):
    """走马灯异常预警公告 (系统自动聚合 + 人工发布)"""
    __tablename__ = 'biz_alert_marquee'
    id = Column(Integer, primary_key=True, autoincrement=True)
    alert_type = Column(String(50), nullable=False)
    color = Column(String(30), default='#38bdf8')
    scope_role = Column(String(30), default='ALL')  # ALL, TEAM_LEADER, WORKSHOP_MANAGER, PLANT_DIRECTOR
    workshop_code = Column(String(50), default='中包车间')
    team_code = Column(String(50), default='ZB_TEAM_1')
    content = Column(String(500), nullable=False)
    detail = Column(String(1000))
    is_active = Column(Boolean, default=True)
    created_by = Column(String(100), default='系统引擎')
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"))
