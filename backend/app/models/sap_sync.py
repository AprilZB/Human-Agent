from sqlalchemy import Column, Integer, BigInteger, String, TIMESTAMP, DATETIME, Float, Numeric, Text, JSON, Index, text
from app.core.database import Base


class SapOdsMaterialMain(Base):
    """SAP物料主数据ODS原始镜像表（来源：sap_inventory.mt_material_main）"""
    __tablename__ = "sap_ods_material_main"
    __table_args__ = (
        Index("idx_ods_mat_fac_mat", "factory_no", "material_no"),
        Index("idx_ods_mat_etl", "etl_time"),
        {"comment": "SAP物料主数据ODS原始镜像表（来源中台mt_material_main）"},
    )

    id = Column(String(128), primary_key=True, comment="中台拼接主键（工厂+物料）")
    factory_no = Column(String(32), comment="工厂编码")
    material_no = Column(String(100), comment="物料编码")
    material_des = Column(String(255), comment="物料描述")
    dimension = Column(String(255), comment="大小/量纲")
    base_unit = Column(String(32), comment="基本计量单位")
    material_group = Column(String(64), comment="物料组编码")
    material_group_des = Column(String(255), comment="物料组描述")
    material_status = Column(String(64), comment="特定工厂物料状态")
    time_unit = Column(String(32), comment="时间单位")
    min_shelf_life = Column(Integer, comment="最小剩余货架寿命")
    total_shelf_life = Column(Integer, comment="总货架寿命")
    if_inspection = Column(String(32), comment="是否需要检验标识")
    mark_del_material = Column(String(32), comment="工厂级标记要删除的物料标识")
    material_type = Column(String(64), comment="物料类型")
    purchase_type = Column(String(32), comment="采购类型")
    special_purchase_type = Column(String(32), comment="特殊采购类型")
    serial_number = Column(String(64), comment="序列号参数文件（是否启用序列号）")
    safety_stock = Column(Float, comment="安全库存")
    create_date = Column(String(32), comment="SAP创建日期（YYYYMMDD）")
    change_date = Column(String(32), comment="SAP修改日期（YYYYMMDD）")
    etl_time = Column(DATETIME, comment="中台ETL更新时间")
    local_sync_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地同步入库时间",
    )


class SapOdsOrderOperation(Base):
    """SAP生产订单工序ODS原始镜像表（来源：sap_inventory.mt_production_order_operation）"""
    __tablename__ = "sap_ods_order_operation"
    __table_args__ = (
        Index("idx_ods_op_fac_ord", "factory_no", "order_no"),
        Index("idx_ods_op_fac_mat_dt", "factory_no", "material_no", "create_date"),
        Index("idx_ods_op_conf", "completion_confirmation_no"),
        Index("idx_ods_op_etl", "etl_time"),
        {"comment": "SAP生产订单工序ODS原始镜像表（2026年起，来源中台mt_production_order_operation）"},
    )

    id = Column(String(128), primary_key=True, comment="中台拼接主键（工厂+订单号+工序行）")
    factory_no = Column(String(32), comment="工厂编码")
    order_no = Column(String(64), comment="SAP生产订单号")
    material_no = Column(String(100), comment="订单父件物料编码")
    order_type = Column(String(32), comment="订单类型（如MP01标准单/MP06返工单）")
    release_date = Column(String(32), comment="订单下达日期（YYYYMMDD）")
    start_date = Column(String(32), comment="计划开始日期（YYYYMMDD）")
    end_date = Column(String(32), comment="计划结束日期（YYYYMMDD）")
    total_qty = Column(Float, comment="订单总数量")
    base_unit = Column(String(32), comment="基本计量单位")
    batch_no = Column(String(64), comment="生产批次号")
    routing_group = Column(String(64), comment="工艺路线组")
    group_counter = Column(String(32), comment="工艺路线计数器")
    storage_location = Column(String(64), comment="入库库存地点")
    routing_version = Column(String(64), comment="工艺路线版本")
    create_date = Column(String(32), comment="订单创建日期（YYYYMMDD）")
    create_time = Column(String(32), comment="订单创建时间（HHMMSS）")
    creator = Column(String(64), comment="订单创建者")
    change_date = Column(String(32), comment="订单修改日期（YYYYMMDD）")
    change_time = Column(String(32), comment="订单修改时间（HHMMSS）")
    last_changed_by = Column(String(64), comment="最后修改者")
    operation_line = Column(String(32), comment="工序行号（如0010/0020）")
    work_center = Column(String(64), comment="工作中心编码")
    work_center_des = Column(String(150), comment="工作中心描述")
    control_key = Column(String(32), comment="控制码")
    operation_qty = Column(Float, comment="工序数量")
    unit = Column(String(32), comment="工序计量单位")
    standard_text_key = Column(String(64), comment="标准文本码")
    operation_des = Column(String(255), comment="工序描述")
    standard_time = Column(Float, comment="标准工时（SAP原值，单位分钟/件）")
    operation_factory = Column(String(32), comment="工序所属工厂")
    order_routing_no = Column(String(64), comment="订单中工序的工艺路线号（AUFPL）")
    general_counter = Column(String(32), comment="订单的通用计数器（APLZL）")
    completion_confirmation_no = Column(String(64), comment="操作完成的确认编号（RUECK）")
    confirmation_counter = Column(String(32), comment="确认计数器（RMZHL）")
    etl_time = Column(DATETIME, comment="中台ETL更新时间")
    local_sync_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地同步入库时间",
    )


class SapOdsOrderComponent(Base):
    """SAP生产订单组件ODS原始镜像表（来源：sap_inventory.mt_production_order_component）"""
    __tablename__ = "sap_ods_order_component"
    __table_args__ = (
        Index("idx_ods_comp_fac_ord", "factory_no", "order_no"),
        Index("idx_ods_comp_resv", "reservation_no", "reservation_item"),
        Index("idx_ods_comp_mat", "material_no"),
        Index("idx_ods_comp_etl", "etl_time"),
        {"comment": "SAP生产订单组件ODS原始镜像表（2026年起，来源中台mt_production_order_component）"},
    )

    id = Column(String(128), primary_key=True, comment="中台拼接主键（工厂+订单号+预留单号+预留单行项目）")
    factory_no = Column(String(32), comment="工厂编码")
    order_no = Column(String(64), comment="SAP生产订单号")
    create_date = Column(String(32), comment="创建日期（YYYYMMDD）")
    create_time = Column(String(32), comment="创建时间（HHMMSS）")
    creator = Column(String(64), comment="创建者")
    change_date = Column(String(32), comment="修改日期（YYYYMMDD）")
    change_time = Column(String(32), comment="修改时间（HHMMSS）")
    last_changed_by = Column(String(64), comment="最后修改者")
    component_line = Column(String(32), comment="BOM组件行号（POSNR）")
    material_no = Column(String(100), comment="子件物料编码")
    required_qty = Column(Float, comment="订单需求总数量")
    unit = Column(String(32), comment="组件计量单位")
    reservation_no = Column(String(64), comment="预留单号（RSNUM）")
    reservation_item = Column(String(32), comment="预留单行项目（RSPOS）")
    movement_type = Column(String(32), comment="移动类型（如261生产发料）")
    storage_location = Column(String(64), comment="发料库存地点")
    operation = Column(String(32), comment="投料所属工序行号（VORNR）")
    phantom_item_indicator = Column(String(16), comment="虚拟件标识（X表示虚拟件）")
    backflushing_indicator = Column(String(16), comment="反冲标识（X表示反冲料）")
    deletion_indicator = Column(String(16), comment="已删除标识（X表示已删或订单结案关闭）")
    final_delivery_indicator = Column(String(16), comment="最后发货标识（X表示已完成发料）")
    etl_time = Column(DATETIME, comment="中台ETL更新时间")
    local_sync_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地同步入库时间",
    )


class SapOdsOrderConfirmation(Base):
    """SAP工单报工确认ODS原始镜像表（来源：sap_inventory.accupath_ods_order_confirmation）"""
    __tablename__ = "sap_ods_order_confirmation"
    __table_args__ = (
        Index("idx_ods_conf_plant_ord", "plant", "order_number"),
        Index("idx_ods_conf_ord_op", "order_number", "operation_activity"),
        Index("idx_ods_conf_entry_dt", "entry_date"),
        Index("idx_ods_conf_post_dt", "posting_date"),
        Index("idx_ods_conf_exec_dt", "actual_execution_date"),
        Index("idx_ods_conf_chg_dt", "last_changed_date"),
        Index("idx_ods_conf_task_cnt", "operation_task_list_number", "general_order_counter"),
        {"comment": "SAP工单报工确认ODS原始镜像表（2026年起，来源中台accupath_ods_order_confirmation）"},
    )

    id = Column(String(128), primary_key=True, comment="本地拼接主键（确认单号-计数器：Confirmation_Number-Counter）")
    order_number = Column(String(64), comment="订单号（AUFNR）")
    material_number = Column(String(100), comment="物料编号（MATNR）")
    operation_activity = Column(String(32), comment="操作/活动工序行号（VORNR）")
    work_center_code = Column(String(64), comment="工作中心编码（ARBPL）")
    output_quantity = Column(Float, comment="产量/良品数量（LMNGA）")
    scrap = Column(Float, comment="报废数量（XMNGA）")
    confirmation_number = Column(String(64), comment="确认单号（RUECK）")
    counter = Column(String(32), comment="确认计数器（RMZHL）")
    plant = Column(String(32), comment="工厂编码（WERKS）")
    unit = Column(String(32), comment="基本单位（MEINH）")
    confirmation_unit_measure = Column(String(32), comment="确认计量单位（GMEIN）")
    actual_execution_date = Column(String(32), comment="实际执行日期（YYYYMMDD）")
    actual_start_time = Column(String(32), comment="实际开始时间（HHMMSS）")
    finish_execution = Column(String(32), comment="结束执行日期（YYYYMMDD）")
    actual_finish_time = Column(String(32), comment="实际完成时间（HHMMSS）")
    canceled_confirmation = Column(String(32), comment="取消的确认计数器（STZHL，非00000000表示冲销抵消记录）")
    reversed = Column(String(16), comment="已冲销标识（STOKZ，X表示该条确认已被冲销）")
    posting_date = Column(String(32), comment="记账日期（BUDAT，YYYYMMDD）")
    object_identifier = Column(String(64), comment="对象标识（ARBID）")
    work_hours = Column(Float, comment="工时数值（ISM01/实际工时）")
    work_hours_unit = Column(String(32), comment="工时单位（如MIN分钟/MS）")
    deviation_reason = Column(String(64), comment="差异原因编码（GRUND）")
    deviation_reason_description = Column(String(255), comment="差异原因描述")
    operation_task_list_number = Column(String(64), comment="工序的任务清单号（AUFPL）")
    general_order_counter = Column(String(32), comment="订单的通用计数器（APLZL）")
    final_confirmation = Column(String(16), comment="最终确认标识（AUERU，X表示最终确认）")
    confirmation_text = Column(String(255), comment="确认文本（LTXA1）")
    entry_date = Column(String(32), comment="输入日期（ERSDA，YYYYMMDD）")
    entry_time = Column(String(64), comment="输入时间（ERZET/完整时间戳）")
    entered_by = Column(String(64), comment="输入者账号（ERNAM）")
    last_changed_date = Column(String(32), comment="上次更改日期（LAEDA，YYYYMMDD）")
    last_changed_by = Column(String(64), comment="上次更改者账号（AENAM）")
    local_sync_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地同步入库时间",
    )


class SapOdsOrderStatus(Base):
    """SAP生产订单状态ODS当前快照表（来源：sap_inventory.accupath_ods_production_order_status，按JCDS最新更改号聚合当前有效状态）"""
    __tablename__ = "sap_ods_order_status"
    __table_args__ = (
        Index("idx_ods_ord_st_plant_ord", "plant", "order_number"),
        Index("idx_ods_ord_st_primary", "primary_status"),
        Index("idx_ods_ord_st_chg_dt", "last_changed_date"),
        {"comment": "SAP生产订单状态ODS快照表（聚合每张订单当前有效状态集合及各状态最新变更轨迹）"},
    )

    order_number = Column(String(64), primary_key=True, comment="SAP生产订单号（AUFNR，主键）")
    plant = Column(String(32), comment="工厂编码（WERKS）")
    object_number = Column(String(64), comment="SAP状态对象号（OBJNR，如OR+订单号）")
    active_status_numbers = Column(String(255), comment="当前生效SAP状态编号集合（逗号分隔，如I0002,I0010）")
    active_status_codes = Column(String(255), comment="当前生效SAP状态短码集合（逗号分隔，如REL,GMPS,PCNF）")
    active_status_descs = Column(String(500), comment="当前生效SAP状态中文描述集合（逗号分隔）")
    primary_status = Column(String(32), comment="按状态优先级对照映射后的本系统主状态编码")
    primary_status_label = Column(String(64), comment="本系统主状态中文名称")
    status_detail_json = Column(JSON, comment="该订单全部状态编号最新变更快照JSON（含is_active、变更时间、操作人、更改号）")
    last_changed_date = Column(String(32), comment="最近状态修改日期（YYYYMMDD）")
    last_changed_time = Column(String(32), comment="最近状态修改时间（YYYYMMDDHHMMSS）")
    last_changed_user = Column(String(64), comment="最近状态更新人账号")
    local_sync_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地同步入库时间",
    )


class SapOdsOperationStatus(Base):
    """SAP生产订单工序状态ODS当前快照表（来源：sap_inventory.accupath_ods_operation_status，按JCDS最新更改号聚合）"""
    __tablename__ = "sap_ods_operation_status"
    __table_args__ = (
        Index("idx_ods_op_st_ord_op", "order_number", "operation_number"),
        Index("idx_ods_op_st_plant_ord", "plant", "order_number"),
        Index("idx_ods_op_st_primary", "primary_status"),
        Index("idx_ods_op_st_chg_dt", "last_changed_date"),
        {"comment": "SAP生产订单工序状态ODS快照表（聚合每张订单每道工序当前有效状态及最新变更轨迹）"},
    )

    id = Column(String(128), primary_key=True, comment="本地拼接主键（订单号-工序号：Order_Number-Operation_Number）")
    plant = Column(String(32), comment="工厂编码（WERKS）")
    order_number = Column(String(64), comment="SAP生产订单号（AUFNR）")
    operation_number = Column(String(32), comment="工序号（VORNR，如0010/0020）")
    object_number = Column(String(64), comment="SAP工序对象号（OBJNR，如OV+工艺路线号+计数器）")
    active_status_numbers = Column(String(255), comment="当前生效SAP工序状态编号集合（逗号分隔）")
    active_status_codes = Column(String(255), comment="当前生效SAP工序状态短码集合（逗号分隔，如REL,CNF）")
    active_status_descs = Column(String(500), comment="当前生效SAP工序状态中文描述集合（逗号分隔）")
    primary_status = Column(String(32), comment="按状态优先级对照映射后的本系统工序主状态编码")
    primary_status_label = Column(String(64), comment="本系统工序主状态中文名称")
    status_detail_json = Column(JSON, comment="该工序全部状态编号最新变更快照JSON（含is_active、变更时间、操作人、更改号）")
    last_changed_date = Column(String(32), comment="最近状态修改日期（YYYYMMDD）")
    last_changed_time = Column(String(32), comment="最近状态修改时间（YYYYMMDDHHMMSS）")
    last_changed_user = Column(String(64), comment="最近状态更新人账号")
    local_sync_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地同步入库时间",
    )


class SapStatusMapping(Base):
    """SAP订单/工序状态码对照配置表（支持后续随时维护官方状态映射与优先级）"""
    __tablename__ = "sap_status_mapping"
    __table_args__ = (
        {"comment": "SAP系统状态编号与本系统业务状态对照表（支持按订单/工序范围独立配置优先级与标签色）"},
    )

    id = Column(Integer, primary_key=True, autoincrement=True, comment="自增主键")
    scope = Column(String(20), nullable=False, default="BOTH", comment="适用范围（ORDER订单/OPERATION工序/BOTH通用）")
    sap_status_number = Column(String(32), nullable=False, index=True, comment="SAP系统状态编号（如I0001/I0002/I0045）")
    sap_status_code = Column(String(32), comment="SAP状态短码（如CRTD/REL/PCNF/CNF/TECO/DLV）")
    sap_status_desc = Column(String(100), comment="SAP原始状态描述")
    local_status_code = Column(String(32), nullable=False, comment="映射本系统统一状态编码（如CREATED/RELEASED/IN_PROGRESS/CONFIRMED/TECO/DELETED）")
    local_status_label = Column(String(64), nullable=False, comment="映射本系统展示中文名称")
    tag_type = Column(String(20), default="info", comment="前端标签色（info/primary/warning/success/danger）")
    priority = Column(Integer, nullable=False, default=50, comment="多状态并存时的主状态判定优先级（数值越大越优先）")
    is_terminal = Column(Integer, nullable=False, default=0, comment="是否终态/关闭态（1是/0否）")
    remark = Column(String(255), comment="业务含义及对照说明")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="最后更新时间",
    )


class SapSyncLog(Base):
    """SAP中台数据同步任务执行审计日志表"""
    __tablename__ = "sap_sync_log"
    __table_args__ = (
        Index("idx_sap_log_started", "started_at"),
        {"comment": "SAP中台同步任务执行日志表"},
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="日志自增主键")
    trigger_type = Column(String(20), nullable=False, default="MANUAL", comment="触发方式（SCHEDULED定时/MANUAL手动）")
    sync_mode = Column(String(20), nullable=False, default="INCREMENTAL", comment="同步模式（INCREMENTAL增量/FULL全量）")
    status = Column(String(20), nullable=False, default="RUNNING", comment="执行状态（RUNNING/SUCCESS/FAILED）")
    mat_fetched = Column(Integer, default=0, comment="物料ODS拉取条数")
    mat_upserted = Column(Integer, default=0, comment="物料档案更新条数")
    op_fetched = Column(Integer, default=0, comment="订单工序ODS拉取条数")
    comp_fetched = Column(Integer, default=0, comment="订单组件ODS拉取条数")
    conf_fetched = Column(Integer, default=0, comment="工单报工确认ODS拉取条数")
    conf_upserted = Column(Integer, default=0, comment="报工确认档案更新条数")
    order_status_fetched = Column(Integer, default=0, comment="生产订单状态ODS拉取条数")
    op_status_fetched = Column(Integer, default=0, comment="订单工序状态ODS拉取条数")
    order_generated = Column(Integer, default=0, comment="拆出生产订单档案更新条数")
    process_generated = Column(Integer, default=0, comment="二次加工标准工序条数")
    routing_generated = Column(Integer, default=0, comment="二次加工工艺路线主表条数")
    bom_generated = Column(Integer, default=0, comment="二次加工BOM明细条数")
    duration_sec = Column(Float, default=0.0, comment="总执行耗时（秒）")
    error_message = Column(Text, comment="异常错误信息")
    started_at = Column(DATETIME, nullable=False, comment="任务开始时间")
    finished_at = Column(DATETIME, comment="任务结束时间")


class SapOdsMaterialInventory(Base):
    """SAP物料库存快照表（来源：10.70.242.118 sap_inventory.ods_sap_sernum_inventory_gm，每日同步）"""
    __tablename__ = "sap_ods_material_inventory"
    __table_args__ = (
        Index("idx_sap_inv_factory_mat", "factory_no", "material_code"),
        Index("idx_sap_inv_ws", "workshop_code"),
        Index("idx_sap_inv_loc", "inventory_location"),
        Index("idx_sap_inv_batch", "batch_no"),
        Index("idx_sap_inv_expiry", "expiry_date"),
        Index("idx_sap_inv_snapshot", "snapshot_date"),
        {"comment": "SAP物料库存明细快照表（按工厂+库位+物料+批号+库存类型汇总）"},
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="自增主键")
    snapshot_date = Column(String(20), nullable=False, comment="库存快照日期（YYYY-MM-DD）")
    factory_no = Column(String(20), nullable=False, comment="工厂编码")
    material_code = Column(String(64), nullable=False, comment="物料编码")
    material_desc = Column(String(255), comment="物料描述")
    workshop_code = Column(String(64), comment="归属车间（关联base_material）")
    inventory_location = Column(String(32), comment="库存地点编码")
    inventory_location_name = Column(String(128), comment="库位名称")
    batch_no = Column(String(64), comment="批次号")
    inventory_type = Column(String(64), comment="库存类型")
    quantity = Column(Numeric(14, 3), default=0, comment="库存数量")
    unit = Column(String(20), default="PC", comment="计量单位")
    expiry_date = Column(String(20), comment="失效日期")
    first_receipt_date = Column(String(20), comment="首次入库日期")
    manufacture_date = Column(String(20), comment="生产日期")
    synced_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="同步时间",
    )
