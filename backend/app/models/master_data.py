from sqlalchemy import (
    Column,
    Integer,
    BigInteger,
    String,
    TIMESTAMP,
    DATETIME,
    text,
    JSON,
    Boolean,
    ForeignKey,
    Date,
    Numeric,
    Index,
    UniqueConstraint,
)
from app.core.database import Base


# ================= APHR 主数据 =================
class BaseEmployee(Base):
    __tablename__ = 'base_employee'
    __table_args__ = {"comment": "员工基础档案表（APHR同步）"}
    employee_id = Column(String(50), primary_key=True, comment="员工工号")
    name = Column(String(100), nullable=False, comment="员工姓名")
    ad_account = Column(String(100), index=True, comment="域账号（APHR同步）")
    phone = Column(String(50), index=True, comment="手机号（钉钉/CASDoor匹配）")
    email = Column(String(150), comment="企业邮箱")
    dingtalk_userid = Column(String(100), index=True, comment="钉钉UserID")
    job_title = Column(String(100), comment="职务")
    job_level = Column(String(32), index=True, comment="职级（如 G-1~G-6 / P-1~P-9 / M-7~M-15，APHR同步）")
    workshop_code = Column(String(255), comment="正式所属车间（以车间人员台账为准）")
    department_name = Column(String(100), comment="所属部门名称（APHR同步）")
    prod_dept_name = Column(String(150), index=True, comment="生产台账所属部门/事业部")
    prod_position = Column(String(100), index=True, comment="本系统职位（作业员/组长/负责人/物料组长，独立于APHR职位职级）")
    cost_center = Column(String(50), index=True, comment="成本中心编码")
    work_center_code = Column(String(100), comment="所属工作中心编码（为空表示不报工）")
    has_leader_auth = Column(Boolean, default=False, comment="是否开通班组长权限（对应台账是否开通权限）")
    workshop_source = Column(String(20), default='APHR', comment="所属车间数据来源（LEDGER/MANUAL/APHR）")
    status = Column(String(50), default='在职', comment="在职状态（在职/离职）")
    direct_manager_name = Column(String(100), comment="直属上级姓名")
    direct_manager_id = Column(String(50), index=True, comment="直属上级工号")
    department_head_name = Column(String(100), comment="部门负责人姓名（APHR同步，用于流程审批与权限控制）")
    department_head_id = Column(String(50), index=True, comment="部门负责人工号（APHR同步）")
    bu_head_name = Column(String(100), comment="事业部负责人姓名（APHR同步）")
    bu_head_id = Column(String(50), index=True, comment="事业部负责人工号（APHR同步）")
    position = Column(String(100), comment="岗位职位")
    health_cert_status = Column(String(100), comment="健康证状态")
    health_cert_expiry = Column(Date, comment="健康证有效期至（APHR同步）")
    work_cert_status = Column(String(100), comment="上岗证状态")
    skills = Column(JSON, comment="个人有效上岗证技能名称列表（无有效上岗证则为空）")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间")


class BaseEmployeeSkill(Base):
    """员工上岗证技能明细表（按员工+所属车间+本系统岗位名称存储，支持一人多车间多技能，每日从APHR定时同步）"""
    __tablename__ = 'base_employee_skill'
    __table_args__ = (
        UniqueConstraint("employee_id", "workshop_name", "position_name", name="uk_emp_ws_pos"),
        Index("idx_emp_skill_emp", "employee_id"),
        Index("idx_emp_skill_ws", "workshop_name"),
        Index("idx_emp_skill_pos", "position_name"),
        {"comment": "员工上岗证技能明细表（来源APHR上岗证正式台账，支持一人跨多车间多技能）"},
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="自增主键")
    employee_id = Column(String(50), nullable=False, comment="员工工号")
    position_name = Column(String(150), nullable=False, comment="本系统岗位名称（技能名称）")
    position_nature = Column(String(50), comment="岗位性质（关键/一般工序）")
    workshop_name = Column(String(100), nullable=False, default='', comment="本系统所属车间")
    end_date = Column(Date, comment="上岗证有效期至")
    status = Column(String(32), default='有效', comment="上岗证状态")
    aphr_permit_id = Column(Integer, comment="APHR上岗证正式台账ID")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="最后同步更新时间",
    )


class BaseProdPosition(Base):
    """本系统生产职位主数据表（独立管理，不与APHR职位职级混淆）"""
    __tablename__ = 'base_prod_position'
    __table_args__ = {"comment": "本系统生产职位主数据表"}

    position_code = Column(String(50), primary_key=True, comment="职位编码")
    position_name = Column(String(100), unique=True, nullable=False, comment="职位名称")
    default_role_code = Column(String(50), comment="参考默认系统角色（实际权限以人员台账是否开通权限为准）")
    sort_order = Column(Integer, default=0, nullable=False, comment="排序号")
    is_active = Column(Boolean, default=True, nullable=False, comment="是否启用")
    remark = Column(String(255), comment="备注说明")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="更新时间",
    )


class BaseWorkshop(Base):
    __tablename__ = 'base_workshop'
    __table_args__ = {"comment": "车间主数据表（含车间级三级汇报线与事业部/成本中心归属）"}
    workshop_code = Column(String(50), primary_key=True, comment="车间编码（正式车间名称）")
    workshop_name = Column(String(100), nullable=False, comment="车间名称")
    business_units = Column(String(255), comment="所属事业部/生产部（支持逗号分隔多个）")
    cost_centers = Column(String(255), comment="关联成本中心（支持逗号分隔多个）")
    sap_work_center_code = Column(String(500), comment="SAP工作中心编码对照（支持逗号分隔多个）")
    efficiency_coefficient = Column(Numeric(10, 4), nullable=True, comment="车间效率系数（用于生产报表效率系数计算）")
    supervisor_id = Column(String(50), index=True, comment="L1直属主管工号（为空则流程跳过）")
    supervisor_name = Column(String(100), comment="L1直属主管姓名")
    manager_id = Column(String(50), index=True, comment="L2直属经理工号（为空则流程跳过）")
    manager_name = Column(String(100), comment="L2直属经理姓名")
    dept_head_id = Column(String(50), index=True, comment="L3部门负责人工号（为空则流程跳过）")
    dept_head_name = Column(String(100), comment="L3部门负责人姓名")
    is_active = Column(Boolean, default=True, nullable=False, comment="是否启用")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="更新时间",
    )


class BaseWorkshopManager(Base):
    """车间管理矩阵关联表（多对多：支持单车间多组长、一人跨多车间多事业部管理）"""
    __tablename__ = 'base_workshop_manager'
    __table_args__ = (
        UniqueConstraint("workshop_code", "employee_id", "manage_level", name="uk_ws_mgr_level"),
        Index("idx_ws_mgr_ws", "workshop_code"),
        Index("idx_ws_mgr_emp", "employee_id"),
        Index("idx_ws_mgr_level", "manage_level"),
        {"comment": "车间管理矩阵关联表（车间 × 人员 × 管理层级）"},
    )

    id = Column(Integer, primary_key=True, autoincrement=True, comment="自增主键")
    workshop_code = Column(String(50), ForeignKey('base_workshop.workshop_code', ondelete='CASCADE'), nullable=False, comment="车间编码")
    employee_id = Column(String(50), nullable=False, comment="管理人员工号")
    employee_name = Column(String(100), nullable=False, comment="管理人员姓名")
    manage_level = Column(String(30), nullable=False, comment="管理层级：DIRECT_LEADER/SUPERVISOR/MANAGER/DEPT_HEAD")
    system_role = Column(String(50), nullable=False, comment="对应系统角色：TEAM_LEADER/WORKSHOP_MANAGER/PLANT_DIRECTOR")
    source = Column(String(20), default='LEDGER', comment="来源（LEDGER/MANUAL）")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="更新时间",
    )


class BaseWorkshopAlias(Base):
    """外部车间名称对照表（将APHR上岗证/钉钉/SAP等外部车间名映射到本系统正式车间）"""
    __tablename__ = 'base_workshop_alias'
    __table_args__ = (
        UniqueConstraint("source_system", "external_workshop_name", "workshop_code", name="uk_ws_alias"),
        Index("idx_ws_alias_ext", "external_workshop_name"),
        Index("idx_ws_alias_ws", "workshop_code"),
        {"comment": "外部车间名称对照表（APHR上岗证/钉钉/SAP等外部名称 -> 正式车间）"},
    )

    id = Column(Integer, primary_key=True, autoincrement=True, comment="自增主键")
    source_system = Column(String(30), nullable=False, default='APHR_PERMIT', comment="来源系统（APHR_PERMIT/DINGTALK/SAP）")
    external_workshop_name = Column(String(100), nullable=False, comment="外部系统车间名称")
    workshop_code = Column(String(50), ForeignKey('base_workshop.workshop_code', ondelete='CASCADE'), nullable=False, comment="本系统正式车间编码")
    remark = Column(String(255), comment="备注说明")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间")


class BaseTeam(Base):
    __tablename__ = 'base_team'
    __table_args__ = {"comment": "班组主数据表"}
    team_code = Column(String(50), primary_key=True, comment="班组编码")
    team_name = Column(String(100), nullable=False, comment="班组名称")
    workshop_code = Column(String(50), ForeignKey('base_workshop.workshop_code'), comment="所属车间编码")
    leader_id = Column(String(50), comment="班组长工号")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间")


# ================= SAP 主数据 =================

class BaseMaterialGroup(Base):
    __tablename__ = 'base_material_group'
    __table_args__ = {"comment": "物料组主数据表"}
    group_code = Column(String(50), primary_key=True, comment="本地/SAP物料组编码")
    sap_group_code = Column(String(50), primary_key=True, comment="SAP对照编码")
    group_name = Column(String(150), nullable=False, comment="物料组名称/描述")
    data_source = Column(String(20), default='MANUAL', comment="数据来源（SAP/MANUAL）")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间")


class BaseMaterial(Base):
    __tablename__ = 'base_material'
    __table_args__ = (
        Index("idx_base_mat_code", "material_code"),
        Index("idx_base_mat_group", "material_group_code"),
        Index("idx_base_mat_type", "material_type"),
        {"comment": "物料主数据档案表（支持多工厂联合主键，SAP中台同步+手工兼容）"},
    )

    factory_no = Column(String(20), primary_key=True, default='4110', comment="工厂编码（联合主键）")
    material_code = Column(String(50), primary_key=True, comment="物料编码（联合主键）")
    material_desc = Column(String(255), nullable=False, comment="物料描述")
    dimension = Column(String(150), comment="大小/量纲（规格尺寸）")
    material_group_code = Column(String(50), comment="物料组编码")
    material_group_desc = Column(String(150), comment="物料组描述")
    material_type = Column(String(50), comment="SAP物料类型（如MP01/MP02/MP03）")

    plant_status = Column(String(50), comment="特定工厂物料状态")
    base_uom = Column(String(20), default='PCS', comment="基本计量单位")
    purchase_type = Column(String(20), comment="采购类型（如E自制/F外购/X通用）")
    special_purchase_type = Column(String(20), comment="特殊采购类型")
    serial_number_profile = Column(String(50), comment="序列号参数文件（是否启用序列号）")

    valid_from = Column(Date, comment="SAP创建/有效起始日期")
    sap_change_date = Column(Date, comment="SAP最后修改日期")
    max_storage_period = Column(Integer, comment="最大存储期间")
    time_unit = Column(String(20), comment="货架寿命时间单位")
    min_shelf_life = Column(Integer, comment="最小剩余货架寿命")
    total_shelf_life = Column(Integer, comment="总货架寿命")
    inspection_required = Column(Boolean, default=False, comment="是否需要检验（1是/0否）")
    is_deleted_in_sap = Column(Boolean, default=False, comment="工厂级标记删除状态（1已标记删除/0正常）")
    safety_stock = Column(Numeric(12, 2), comment="安全库存数量")
    default_storage_loc = Column(String(50), comment="默认库存地点")
    workshop_code = Column(String(50), index=True, comment="归属正式车间编码（物料不跨车间）")
    efficiency_coefficient = Column(Numeric(10, 4), nullable=True, comment="物料级效率系数")
    cost_accounting_code = Column(String(64), comment="成本核算代码")
    cost_accounting_name = Column(String(128), comment="成本核算代码名称")
    category_l1 = Column(String(100), index=True, comment="效率表一级分类")
    category_l2 = Column(String(100), comment="效率表二级/中包分类")
    ct_seconds = Column(Numeric(12, 2), nullable=True, comment="标准CT")
    owner_manager = Column(String(100), comment="责任管理")
    efficiency_remark = Column(String(255), comment="效率表备注")

    sap_id = Column(String(128), comment="SAP中台拼接主键ID")
    sap_etl_time = Column(DATETIME, comment="SAP中台ETL更新时间")
    data_source = Column(String(20), default='MANUAL', comment="数据来源（SAP/MANUAL）")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="本地创建时间")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地最后同步更新时间",
    )


class BaseDefectReason(Base):
    __tablename__ = 'base_defect_reason'
    __table_args__ = {"comment": "不良原因代码档案表"}
    defect_code = Column(String(50), primary_key=True, comment="本地不良代码")
    sap_defect_code = Column(String(50), comment="SAP不良代码")
    defect_name = Column(String(100), nullable=False, comment="不良名称")
    description = Column(String(255), comment="不良详细描述")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间")


class BaseRouting(Base):
    __tablename__ = 'base_routing'
    __table_args__ = (
        Index("idx_routing_fac_mat", "factory_no", "material_code"),
        {"comment": "工艺路线主数据档案表（按工厂+物料最新标准生产订单提炼）"},
    )
    routing_code = Column(String(80), primary_key=True, comment="工艺路线编码（如工厂-物料编码）")
    sap_routing_code = Column(String(64), primary_key=True, default='', comment="SAP工艺路线组编码（PLNNR）")
    material_code = Column(String(50), primary_key=True, comment="关联父件物料编码")
    factory_no = Column(String(20), default='4110', comment="工厂编码")
    routing_name = Column(String(150), comment="工艺路线名称")
    group_counter = Column(String(32), comment="SAP工艺路线计数器（PLNAL）")
    version = Column(String(32), default='V1.0', comment="工艺路线版本号")
    source_order_no = Column(String(64), comment="提炼来源SAP生产订单号")
    is_active = Column(Boolean, default=True, comment="是否启用（1启用/0停用）")
    data_source = Column(String(20), default='MANUAL', comment="数据来源（SAP/MANUAL）")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="本地创建时间")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地最后同步更新时间",
    )


class BaseRoutingDetail(Base):
    __tablename__ = 'base_routing_detail'
    __table_args__ = (
        Index("idx_rdetail_routing_seq", "routing_code", "step_seq"),
        {"comment": "工艺路线工序明细表（记录各物料精确工序顺序及专属标准工时）"},
    )
    id = Column(Integer, primary_key=True, autoincrement=True, comment="自增主键")
    routing_code = Column(String(80), index=True, comment="工艺路线编码")
    factory_no = Column(String(20), default='4110', comment="工厂编码")
    material_code = Column(String(50), index=True, comment="父件物料编码")
    step_seq = Column(Integer, nullable=False, comment="工序序号（如10/20/30）")
    operation_line = Column(String(32), comment="SAP工序行号（如0010/0020）")
    process_code = Column(String(50), ForeignKey('base_process.process_code'), comment="关联标准工序编码")
    sap_operation_code = Column(String(64), comment="SAP标准文本码（Standard_Text_Key）")
    operation_desc = Column(String(255), comment="SAP工序描述")
    work_center_code = Column(String(64), comment="SAP工作中心编码")
    work_center_name = Column(String(150), comment="SAP工作中心描述")
    standard_time_min = Column(Numeric(12, 4), comment="该物料本工序标准工时（分钟/件）")
    standard_time_sec = Column(Integer, comment="该物料本工序标准工时（秒/件）")
    unit = Column(String(32), comment="工序计量单位")
    control_key = Column(String(32), comment="SAP控制码")


class BaseBom(Base):
    __tablename__ = 'base_bom'
    __table_args__ = (
        UniqueConstraint(
            "factory_no",
            "product_code",
            "operation_line",
            "component_line",
            "component_code",
            name="uk_base_bom_line",
        ),
        Index("idx_bom_fac_prod", "factory_no", "product_code"),
        Index("idx_bom_comp", "component_code"),
        {"comment": "BOM物料清单档案表（基于2026+标准生产订单折算单件用量，含替代组与虚拟件标识）"},
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="BOM明细自增主键")
    factory_no = Column(String(20), nullable=False, default='4110', comment="工厂编码")
    bom_code = Column(String(50), nullable=False, default='', comment="BOM编码/投料工序行号")
    product_code = Column(String(50), nullable=False, comment="父件物料编码")
    operation_line = Column(String(32), nullable=False, default='', comment="投料所属工序行号（如0010/0030）")
    component_line = Column(String(32), nullable=False, default='', comment="SAP组件行号（POSNR）")
    component_code = Column(String(50), nullable=False, comment="子件物料编码")
    quantity = Column(Numeric(16, 6), nullable=False, comment="单件标准用量（6位精度，Required_Qty/Total_Qty）")
    unit = Column(String(32), comment="子件计量单位")
    alt_group = Column(String(50), comment="替代物料同行组号（如工序行-组件行）")
    is_alternative = Column(Boolean, default=False, comment="是否为备选替代料（1备选未投料/0主料）")
    is_phantom = Column(Boolean, default=False, comment="虚拟件标识（1虚拟件/0实体料）")
    is_backflush = Column(Boolean, default=False, comment="反冲标识（1反冲料/0普通发料）")
    storage_location = Column(String(64), comment="默认发料库存地点")
    source_order_no = Column(String(64), comment="提炼来源SAP生产订单号")
    data_source = Column(String(20), default='MANUAL', comment="数据来源（SAP/MANUAL）")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="本地创建时间")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="本地最后同步更新时间",
    )
