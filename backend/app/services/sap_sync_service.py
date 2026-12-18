import os
import re
import time
import json
import hashlib
import logging
import threading
from datetime import datetime, timedelta
from decimal import Decimal
from collections import defaultdict

import pymysql
from pymysql.cursors import DictCursor, SSDictCursor
from sqlalchemy import inspect, text
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.database import SessionLocal, engine
from app.models.system import SysConfig
from app.models.sap_sync import (
    SapOdsMaterialMain,
    SapOdsOrderOperation,
    SapOdsOrderComponent,
    SapOdsOrderConfirmation,
    SapOdsOrderStatus,
    SapOdsOperationStatus,
    SapStatusMapping,
    SapSyncLog,
)

logger = logging.getLogger(__name__)

sap_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
_sync_lock = threading.Lock()
_schema_initialized = False

# 每日 06-12 点每小时一次，12 点后每 3 小时一次（含凌晨 00:00、03:00）
SAP_CRON_HOURS = "0,3,6,7,8,9,10,11,12,15,18,21"
SAP_CRON_DESC = "每日 06:00-12:00 每1小时一次，12:00后每3小时一次 (00/03/06/07/08/09/10/11/12/15/18/21点整)"

DEFAULT_SAP_CONFIGS = {
    "SAP_DB_HOST": os.getenv("SAP_DB_HOST", "10.70.242.118"),
    "SAP_DB_PORT": str(os.getenv("SAP_DB_PORT", "3306")),
    "SAP_DB_NAME": os.getenv("SAP_DB_NAME", "sap_inventory"),
    "SAP_DB_USER": os.getenv("SAP_DB_USER", "accupath_redol"),
    "SAP_DB_PASSWORD": os.getenv("SAP_DB_PASSWORD", "redol@2022"),
    "SAP_SYNC_ENABLED": "true",
    "SAP_SYNC_DOC_START_DATE": os.getenv("SAP_SYNC_DOC_START_DATE", "20260101"),
    "SAP_MAT_LAST_ETL_TIME": "",
    "SAP_OP_LAST_ETL_TIME": "",
    "SAP_COMP_LAST_ETL_TIME": "",
    "SAP_CONF_LAST_WATERMARK_DATE": "",
    "SAP_ORD_ST_LAST_WATERMARK_DATE": "",
    "SAP_OP_ST_LAST_WATERMARK_DATE": "",
    "SAP_LAST_SYNC_TIME": "",
    "SAP_LAST_SYNC_STATUS": "PENDING",
    "SAP_LAST_SYNC_REPORT": "{}",
}

CONFIG_DESC_MAP = {
    "SAP_DB_HOST": "SAP数据中台数据库地址",
    "SAP_DB_PORT": "SAP数据中台数据库端口",
    "SAP_DB_NAME": "SAP数据中台库名",
    "SAP_DB_USER": "SAP数据中台只读账号",
    "SAP_DB_PASSWORD": "SAP数据中台只读密码",
    "SAP_SYNC_ENABLED": "SAP中台定时同步总开关（true/false）",
    "SAP_SYNC_DOC_START_DATE": "SAP生产单据同步起始日期（YYYYMMDD）",
    "SAP_MAT_LAST_ETL_TIME": "SAP物料表上次同步最大ETL水位时间",
    "SAP_OP_LAST_ETL_TIME": "SAP订单工序表上次同步最大ETL水位时间",
    "SAP_COMP_LAST_ETL_TIME": "SAP订单组件表上次同步最大ETL水位时间",
    "SAP_CONF_LAST_WATERMARK_DATE": "SAP工单报工确认表上次同步最大日期水位（YYYYMMDD）",
    "SAP_ORD_ST_LAST_WATERMARK_DATE": "SAP生产订单状态表上次同步最大修改日期水位（YYYYMMDD）",
    "SAP_OP_ST_LAST_WATERMARK_DATE": "SAP订单工序状态表上次同步最大修改日期水位（YYYYMMDD）",
    "SAP_LAST_SYNC_TIME": "SAP最近一次同步执行时间",
    "SAP_LAST_SYNC_STATUS": "SAP最近一次同步状态",
    "SAP_LAST_SYNC_REPORT": "SAP最近一次同步统计报告JSON",
}

# 默认 SAP 系统状态码对照种子（待业务提供正式对照表后可直接更新 sap_status_mapping 并一键重算主状态）
DEFAULT_SAP_STATUS_MAPPINGS = [
    ("ORDER", "I0076", "DLFL", "删除标记", "DELETED", "已删除", "danger", 100, 1, "订单已标记删除"),
    ("OPERATION", "I0013", "删除", "删除标识符", "DELETED", "已删除", "danger", 100, 1, "工序已标记删除"),
    ("BOTH", "I0046", "结算", "已结算", "SETTLED", "已结算", "info", 90, 1, "财务/成本已结算关闭"),
    ("BOTH", "I0045", "TECO", "技术性完成", "TECO", "技术性完成", "success", 85, 1, "生产技术性完工关闭"),
    ("ORDER", "I0012", "DLV", "交货", "DELIVERED", "已交货", "success", 80, 0, "生产订单全部完工入库交货"),
    ("BOTH", "I0009", "CNF", "已确认", "CONFIRMED", "已确认", "success", 75, 0, "全部报工确认完成"),
    ("ORDER", "I0074", "PDLV", "部分交货", "PARTIAL_DLV", "部分交货", "primary", 65, 0, "已有部分成品入库交货"),
    ("BOTH", "I0010", "PCNF", "部分确认", "IN_PROGRESS", "生产中(部分确认)", "warning", 60, 0, "已有部分报工确认，正在生产中"),
    ("ORDER", "I0321", "GMPS", "已过帐的货物移动", "MATERIAL_ISSUED", "已发料", "primary", 50, 0, "已完成领料/货物移动过账"),
    ("BOTH", "I0002", "REL", "已释放", "RELEASED", "已释放", "primary", 40, 0, "订单/工序已下达释放可执行"),
    ("ORDER", "I0001", "CRTD", "建立", "CREATED", "已建立", "info", 20, 0, "订单刚创建尚未下达释放"),
    ("ORDER", "I0056", "VCAL", "差异计算", "VARIANCE_CALC", "差异计算", "info", 10, 0, "已完成成本差异计算"),
]


_SAPSCRIPT_TAG_RE = re.compile(r"</>|<(?:[A-Z]{1,3}[0-9]?)>")


def _clean_str(val, max_len=None):
    """清洗半角/全角空格及控制字符"""
    if val is None:
        return None
    s = str(val).replace("\u3000", " ").strip()
    if not s:
        return None
    if max_len and len(s) > max_len:
        return s[:max_len]
    return s


def _clean_sap_text(val, max_len=None):
    """清洗 SAP 文本描述：去除 SAPscript 富文本排版标记（如 <H>...</>、<B>...</>）及首尾空格"""
    s = _clean_str(val)
    if not s:
        return None
    s = _SAPSCRIPT_TAG_RE.sub("", s).strip()
    if not s:
        return None
    if max_len and len(s) > max_len:
        return s[:max_len]
    return s


def _parse_sap_date(val):
    """将 SAP YYYYMMDD 字符串安全转换为 YYYY-MM-DD（无效日期返回 None）"""
    s = _clean_str(val)
    if not s or s in ("00000000", "0", "NULL", "null"):
        return None
    s = re.sub(r"[^0-9]", "", s)
    if len(s) != 8:
        return None
    try:
        dt = datetime.strptime(s, "%Y%m%d")
        if dt.year < 1970 or dt.year > 2100:
            return None
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return None


def _parse_step_seq(op_line):
    s = _clean_str(op_line) or "0"
    digits = re.sub(r"[^0-9]", "", s)
    return int(digits) if digits else 0


def _parse_float_safe(val, default=0.0):
    if val is None:
        return default
    if isinstance(val, (int, float, Decimal)):
        return float(val)
    s = str(val).strip()
    if not s:
        return default
    try:
        return float(s)
    except Exception:
        return default


def _parse_sap_datetime(date_val, time_val=None):
    """将 SAP YYYYMMDD + HHMMSS 组合安全转换为 YYYY-MM-DD HH:MM:SS"""
    d = _parse_sap_date(date_val)
    if not d:
        return None
    t_str = "00:00:00"
    if time_val is not None:
        ts = _clean_str(time_val)
        if ts:
            if len(ts) >= 19 and ts[4] == "-" and ts[10] == " ":
                try:
                    return datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    pass
            digits = re.sub(r"[^0-9]", "", ts)
            if len(digits) >= 6:
                hh, mm, ss = int(digits[0:2]), int(digits[2:4]), int(digits[4:6])
                if hh == 24 and mm == 0 and ss == 0:
                    hh, mm, ss = 23, 59, 59
                if 0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59:
                    t_str = f"{hh:02d}:{mm:02d}:{ss:02d}"
    return f"{d} {t_str}"


def _parse_entry_datetime(entry_date, entry_time):
    """解析 SAP 报工输入时间（支持 Entry_Time 直接为 YYYY-MM-DD HH:MM:SS.0000000 或 HHMMSS）"""
    ts = _clean_str(entry_time)
    if ts and len(ts) >= 19 and ts[4] == "-":
        try:
            return datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    return _parse_sap_datetime(entry_date, entry_time)


def _fmt_dt(val):
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d %H:%M:%S")
    s = str(val).strip()
    return s if s else None


def _get_local_raw_conn():
    """从 SQLAlchemy engine 获取底层 PyMySQL 连接，支持高速批量 executemany"""
    return engine.raw_connection()


def _get_sap_readonly_conn(cfg):
    """建立到 SAP 中台库的严格只读连接"""
    conn = pymysql.connect(
        host=cfg.get("SAP_DB_HOST", "10.70.242.118"),
        port=int(cfg.get("SAP_DB_PORT", 3306)),
        user=cfg.get("SAP_DB_USER", "accupath_redol"),
        password=cfg.get("SAP_DB_PASSWORD", "redol@2022"),
        database=cfg.get("SAP_DB_NAME", "sap_inventory"),
        charset="utf8mb4",
        connect_timeout=15,
        read_timeout=120,
        cursorclass=DictCursor,
    )
    with conn.cursor() as cur:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
    return conn


def get_sap_config_dict(db):
    """从 sys_config 读取 SAP 同步相关配置"""
    configs = db.query(SysConfig).filter(SysConfig.config_key.like("SAP_%")).all()
    res = DEFAULT_SAP_CONFIGS.copy()
    for c in configs:
        if c.config_value is not None:
            res[c.config_key] = c.config_value
    return res


def set_sap_config_dict(db, new_configs):
    """保存 SAP 同步相关配置到 sys_config"""
    for k, v in new_configs.items():
        if not k.startswith("SAP_"):
            continue
        val_str = "" if v is None else str(v)
        c = db.query(SysConfig).filter(SysConfig.config_key == k).first()
        if c:
            c.config_value = val_str
            if not c.description and k in CONFIG_DESC_MAP:
                c.description = CONFIG_DESC_MAP[k]
        else:
            db.add(
                SysConfig(
                    config_key=k,
                    config_value=val_str,
                    description=CONFIG_DESC_MAP.get(k, f"SAP同步配置 - {k}"),
                )
            )
    db.commit()


# ==============================================================================
# 一、幂等建表、结构升级与全量中文注释补齐
# ==============================================================================

def _safe_exec(conn, sql):
    try:
        conn.execute(text(sql))
    except Exception as e:
        logger.warning(f"DDL跳过或已存在 ({sql[:90]}...): {e}")


def ensure_sap_sync_tables_and_columns(force=False):
    """
    幂等确保：
    1. 创建 4 张 SAP ODS 镜像及日志表（全字段自带中文 COMMENT）
    2. 升级现有 base_material / base_material_group / base_process / base_routing / base_routing_detail / base_bom
       表结构，补齐工厂字段、精度、索引，并为所有表和所有字段写入完整中文 COMMENT
    """
    global _schema_initialized
    if _schema_initialized and not force:
        return

    # 1. 创建新表（若不存在）
    SapOdsMaterialMain.__table__.create(bind=engine, checkfirst=True)
    SapOdsOrderOperation.__table__.create(bind=engine, checkfirst=True)
    SapOdsOrderComponent.__table__.create(bind=engine, checkfirst=True)
    SapOdsOrderConfirmation.__table__.create(bind=engine, checkfirst=True)
    SapOdsOrderStatus.__table__.create(bind=engine, checkfirst=True)
    SapOdsOperationStatus.__table__.create(bind=engine, checkfirst=True)
    SapStatusMapping.__table__.create(bind=engine, checkfirst=True)
    SapSyncLog.__table__.create(bind=engine, checkfirst=True)

    insp = inspect(engine)
    tables = set(insp.get_table_names())

    with engine.begin() as conn:
        # ---------------- 2. 升级 base_material ----------------
        if "base_material" in tables:
            cols = {c["name"] for c in insp.get_columns("base_material")}
            pk_cols = insp.get_pk_constraint("base_material").get("constrained_columns", [])
            idxs = {idx["name"] for idx in insp.get_indexes("base_material")}

            mat_add = [
                ("factory_no", "VARCHAR(20) NOT NULL DEFAULT '4110' COMMENT '工厂编码（联合主键）' FIRST"),
                ("dimension", "VARCHAR(150) NULL COMMENT '大小/量纲（规格尺寸）'"),
                ("material_group_desc", "VARCHAR(150) NULL COMMENT '物料组描述'"),
                ("material_type", "VARCHAR(50) NULL COMMENT 'SAP物料类型（如MP01/MP02/MP03）'"),
                ("purchase_type", "VARCHAR(20) NULL COMMENT '采购类型（如E自制/F外购/X通用）'"),
                ("special_purchase_type", "VARCHAR(20) NULL COMMENT '特殊采购类型'"),
                ("serial_number_profile", "VARCHAR(50) NULL COMMENT '序列号参数文件（是否启用序列号）'"),
                ("sap_change_date", "DATE NULL COMMENT 'SAP最后修改日期'"),
                ("is_deleted_in_sap", "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '工厂级标记删除状态（1已标记删除/0正常）'"),
                ("sap_id", "VARCHAR(128) NULL COMMENT 'SAP中台拼接主键ID'"),
                ("sap_etl_time", "DATETIME NULL COMMENT 'SAP中台ETL更新时间'"),
                ("data_source", "VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）'"),
                ("updated_at", "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'"),
            ]
            for col_name, ddl in mat_add:
                if col_name not in cols:
                    conn.execute(text(f"ALTER TABLE base_material ADD COLUMN {col_name} {ddl}"))

            conn.execute(text("UPDATE base_material SET factory_no = '4110' WHERE factory_no IS NULL OR factory_no = ''"))
            conn.execute(text("UPDATE base_material SET data_source = 'MANUAL' WHERE data_source IS NULL OR data_source = ''"))

            if pk_cols != ["factory_no", "material_code"]:
                conn.execute(text("ALTER TABLE base_material DROP PRIMARY KEY, ADD PRIMARY KEY (factory_no, material_code)"))

            if "idx_base_mat_code" not in idxs:
                _safe_exec(conn, "CREATE INDEX idx_base_mat_code ON base_material (material_code)")
            if "idx_base_mat_type" not in idxs:
                _safe_exec(conn, "CREATE INDEX idx_base_mat_type ON base_material (material_type)")

            # 为全部既有与新增字段补齐中文注释
            conn.execute(text("""
                ALTER TABLE base_material
                COMMENT = '物料主数据档案表（支持多工厂联合主键，SAP中台同步+手工兼容）',
                MODIFY COLUMN factory_no VARCHAR(20) NOT NULL DEFAULT '4110' COMMENT '工厂编码（联合主键）',
                MODIFY COLUMN material_code VARCHAR(50) NOT NULL COMMENT '物料编码（联合主键）',
                MODIFY COLUMN material_desc VARCHAR(255) NOT NULL COMMENT '物料描述',
                MODIFY COLUMN dimension VARCHAR(150) NULL COMMENT '大小/量纲（规格尺寸）',
                MODIFY COLUMN material_group_code VARCHAR(50) NULL COMMENT '物料组编码',
                MODIFY COLUMN material_group_desc VARCHAR(150) NULL COMMENT '物料组描述',
                MODIFY COLUMN material_type VARCHAR(50) NULL COMMENT 'SAP物料类型（如MP01/MP02/MP03）',
                MODIFY COLUMN plant_status VARCHAR(50) NULL COMMENT '特定工厂物料状态',
                MODIFY COLUMN base_uom VARCHAR(20) NULL DEFAULT 'PCS' COMMENT '基本计量单位',
                MODIFY COLUMN purchase_type VARCHAR(20) NULL COMMENT '采购类型（如E自制/F外购/X通用）',
                MODIFY COLUMN special_purchase_type VARCHAR(20) NULL COMMENT '特殊采购类型',
                MODIFY COLUMN serial_number_profile VARCHAR(50) NULL COMMENT '序列号参数文件（是否启用序列号）',
                MODIFY COLUMN valid_from DATE NULL COMMENT 'SAP创建/有效起始日期',
                MODIFY COLUMN sap_change_date DATE NULL COMMENT 'SAP最后修改日期',
                MODIFY COLUMN max_storage_period INT NULL COMMENT '最大存储期间',
                MODIFY COLUMN time_unit VARCHAR(20) NULL COMMENT '货架寿命时间单位',
                MODIFY COLUMN min_shelf_life INT NULL COMMENT '最小剩余货架寿命',
                MODIFY COLUMN total_shelf_life INT NULL COMMENT '总货架寿命',
                MODIFY COLUMN inspection_required TINYINT(1) NULL DEFAULT 0 COMMENT '是否需要检验（1是/0否）',
                MODIFY COLUMN is_deleted_in_sap TINYINT(1) NOT NULL DEFAULT 0 COMMENT '工厂级标记删除状态（1已标记删除/0正常）',
                MODIFY COLUMN safety_stock DECIMAL(12,2) NULL COMMENT '安全库存数量',
                MODIFY COLUMN default_storage_loc VARCHAR(50) NULL COMMENT '默认库存地点',
                MODIFY COLUMN sap_id VARCHAR(128) NULL COMMENT 'SAP中台拼接主键ID',
                MODIFY COLUMN sap_etl_time DATETIME NULL COMMENT 'SAP中台ETL更新时间',
                MODIFY COLUMN data_source VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）',
                MODIFY COLUMN created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间',
                MODIFY COLUMN updated_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'
            """))

        # ---------------- 3. 升级 base_material_group ----------------
        if "base_material_group" in tables:
            cols = {c["name"] for c in insp.get_columns("base_material_group")}
            if "data_source" not in cols:
                conn.execute(text("ALTER TABLE base_material_group ADD COLUMN data_source VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）'"))
            conn.execute(text("""
                ALTER TABLE base_material_group
                COMMENT = '物料组主数据表',
                MODIFY COLUMN group_code VARCHAR(50) NOT NULL COMMENT '本地/SAP物料组编码',
                MODIFY COLUMN sap_group_code VARCHAR(50) NOT NULL COMMENT 'SAP对照编码',
                MODIFY COLUMN group_name VARCHAR(150) NOT NULL COMMENT '物料组名称/描述',
                MODIFY COLUMN data_source VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）',
                MODIFY COLUMN created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间'
            """))

        # ---------------- 4. 升级 base_process ----------------
        if "base_process" in tables:
            cols = {c["name"] for c in insp.get_columns("base_process")}
            idxs = {idx["name"] for idx in insp.get_indexes("base_process")}

            proc_add = [
                ("factory_no", "VARCHAR(20) NOT NULL DEFAULT '4110' COMMENT '工厂编码' AFTER process_code"),
                ("work_center_code", "VARCHAR(64) NULL COMMENT 'SAP工作中心编码' AFTER factory_no"),
                ("work_center_name", "VARCHAR(150) NULL COMMENT 'SAP工作中心描述' AFTER work_center_code"),
                ("standard_text_key", "VARCHAR(64) NULL COMMENT 'SAP标准文本码（Standard_Text_Key）' AFTER work_center_name"),
                ("control_key", "VARCHAR(32) NULL COMMENT 'SAP默认控制码'"),
                ("unit", "VARCHAR(32) NULL COMMENT '默认计量单位'"),
                ("standard_time_min", "DECIMAL(12,4) NULL COMMENT '参考标准工时（分钟/件，同工序多物料均值）'"),
                ("data_source", "VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）'"),
                ("updated_at", "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'"),
            ]
            for col_name, ddl in proc_add:
                if col_name not in cols:
                    conn.execute(text(f"ALTER TABLE base_process ADD COLUMN {col_name} {ddl}"))

            conn.execute(text("UPDATE base_process SET factory_no = '4110' WHERE factory_no IS NULL OR factory_no = ''"))
            conn.execute(text("UPDATE base_process SET data_source = 'MANUAL' WHERE data_source IS NULL OR data_source = ''"))

            if "idx_proc_factory" not in idxs:
                _safe_exec(conn, "CREATE INDEX idx_proc_factory ON base_process (factory_no)")
            if "idx_proc_wc_stk" not in idxs:
                _safe_exec(conn, "CREATE INDEX idx_proc_wc_stk ON base_process (factory_no, work_center_code, standard_text_key)")

            conn.execute(text("""
                ALTER TABLE base_process
                COMMENT = '标准工序档案表（按工厂+工作中心+标准文本码+工序描述去重聚合，保留人工维护的技能矩阵）',
                MODIFY COLUMN process_code VARCHAR(50) NOT NULL COMMENT '标准工序唯一编码（如工厂-工作中心-标准文本码）',
                MODIFY COLUMN factory_no VARCHAR(20) NOT NULL DEFAULT '4110' COMMENT '工厂编码',
                MODIFY COLUMN work_center_code VARCHAR(64) NULL COMMENT 'SAP工作中心编码',
                MODIFY COLUMN work_center_name VARCHAR(150) NULL COMMENT 'SAP工作中心描述',
                MODIFY COLUMN standard_text_key VARCHAR(64) NULL COMMENT 'SAP标准文本码（Standard_Text_Key）',
                MODIFY COLUMN process_name VARCHAR(150) NOT NULL COMMENT '标准工序名称/描述',
                MODIFY COLUMN control_key VARCHAR(32) NULL COMMENT 'SAP默认控制码',
                MODIFY COLUMN unit VARCHAR(32) NULL COMMENT '默认计量单位',
                MODIFY COLUMN required_skills JSON NOT NULL COMMENT '该工序要求的人员技能标签列表（同步不覆盖人工配置）',
                MODIFY COLUMN standard_time_min DECIMAL(12,4) NULL COMMENT '参考标准工时（分钟/件，同工序多物料均值）',
                MODIFY COLUMN standard_time_sec INT NULL COMMENT '参考标准工时（秒/件）',
                MODIFY COLUMN bound_bom_code VARCHAR(50) NULL COMMENT '绑定的BOM编码',
                MODIFY COLUMN data_source VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）',
                MODIFY COLUMN created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间',
                MODIFY COLUMN updated_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'
            """))

        # ---------------- 5. 升级 base_routing & base_routing_detail ----------------
        if "base_routing" in tables:
            cols = {c["name"] for c in insp.get_columns("base_routing")}
            idxs = {idx["name"] for idx in insp.get_indexes("base_routing")}

            rt_add = [
                ("factory_no", "VARCHAR(20) NOT NULL DEFAULT '4110' COMMENT '工厂编码'"),
                ("group_counter", "VARCHAR(32) NULL COMMENT 'SAP工艺路线计数器（PLNAL）'"),
                ("source_order_no", "VARCHAR(64) NULL COMMENT '提炼来源SAP生产订单号'"),
                ("data_source", "VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）'"),
                ("updated_at", "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'"),
            ]
            for col_name, ddl in rt_add:
                if col_name not in cols:
                    conn.execute(text(f"ALTER TABLE base_routing ADD COLUMN {col_name} {ddl}"))

            conn.execute(text("UPDATE base_routing SET factory_no = '4110' WHERE factory_no IS NULL OR factory_no = ''"))
            conn.execute(text("UPDATE base_routing SET data_source = 'MANUAL' WHERE data_source IS NULL OR data_source = ''"))

            if "idx_routing_fac_mat" not in idxs:
                _safe_exec(conn, "CREATE INDEX idx_routing_fac_mat ON base_routing (factory_no, material_code)")

            conn.execute(text("""
                ALTER TABLE base_routing
                COMMENT = '工艺路线主数据档案表（按工厂+物料最新标准生产订单提炼）',
                MODIFY COLUMN routing_code VARCHAR(80) NOT NULL COMMENT '工艺路线编码（如工厂-物料编码）',
                MODIFY COLUMN sap_routing_code VARCHAR(64) NOT NULL DEFAULT '' COMMENT 'SAP工艺路线组编码（PLNNR）',
                MODIFY COLUMN material_code VARCHAR(50) NOT NULL COMMENT '关联父件物料编码',
                MODIFY COLUMN factory_no VARCHAR(20) NOT NULL DEFAULT '4110' COMMENT '工厂编码',
                MODIFY COLUMN routing_name VARCHAR(150) NULL COMMENT '工艺路线名称',
                MODIFY COLUMN group_counter VARCHAR(32) NULL COMMENT 'SAP工艺路线计数器（PLNAL）',
                MODIFY COLUMN version VARCHAR(32) NULL DEFAULT 'V1.0' COMMENT '工艺路线版本号',
                MODIFY COLUMN source_order_no VARCHAR(64) NULL COMMENT '提炼来源SAP生产订单号',
                MODIFY COLUMN is_active TINYINT(1) NULL DEFAULT 1 COMMENT '是否启用（1启用/0停用）',
                MODIFY COLUMN data_source VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）',
                MODIFY COLUMN created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间',
                MODIFY COLUMN updated_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'
            """))

        if "base_routing_detail" in tables:
            cols = {c["name"] for c in insp.get_columns("base_routing_detail")}
            idxs = {idx["name"] for idx in insp.get_indexes("base_routing_detail")}

            rtd_add = [
                ("factory_no", "VARCHAR(20) NOT NULL DEFAULT '4110' COMMENT '工厂编码'"),
                ("material_code", "VARCHAR(50) NULL COMMENT '父件物料编码'"),
                ("operation_line", "VARCHAR(32) NULL COMMENT 'SAP工序行号（如0010/0020）'"),
                ("operation_desc", "VARCHAR(255) NULL COMMENT 'SAP工序描述'"),
                ("work_center_code", "VARCHAR(64) NULL COMMENT 'SAP工作中心编码'"),
                ("work_center_name", "VARCHAR(150) NULL COMMENT 'SAP工作中心描述'"),
                ("standard_time_min", "DECIMAL(12,4) NULL COMMENT '该物料本工序标准工时（分钟/件）'"),
                ("standard_time_sec", "INT NULL COMMENT '该物料本工序标准工时（秒/件）'"),
                ("unit", "VARCHAR(32) NULL COMMENT '工序计量单位'"),
                ("control_key", "VARCHAR(32) NULL COMMENT 'SAP控制码'"),
            ]
            for col_name, ddl in rtd_add:
                if col_name not in cols:
                    conn.execute(text(f"ALTER TABLE base_routing_detail ADD COLUMN {col_name} {ddl}"))

            if "idx_rdetail_routing_seq" not in idxs:
                _safe_exec(conn, "CREATE INDEX idx_rdetail_routing_seq ON base_routing_detail (routing_code, step_seq)")
            if "idx_rdetail_mat" not in idxs:
                _safe_exec(conn, "CREATE INDEX idx_rdetail_mat ON base_routing_detail (material_code)")

            conn.execute(text("""
                ALTER TABLE base_routing_detail
                COMMENT = '工艺路线工序明细表（记录各物料精确工序顺序及专属标准工时）',
                MODIFY COLUMN id INT NOT NULL AUTO_INCREMENT COMMENT '自增主键',
                MODIFY COLUMN routing_code VARCHAR(80) NULL COMMENT '工艺路线编码',
                MODIFY COLUMN factory_no VARCHAR(20) NOT NULL DEFAULT '4110' COMMENT '工厂编码',
                MODIFY COLUMN material_code VARCHAR(50) NULL COMMENT '父件物料编码',
                MODIFY COLUMN step_seq INT NOT NULL COMMENT '工序序号（如10/20/30）',
                MODIFY COLUMN operation_line VARCHAR(32) NULL COMMENT 'SAP工序行号（如0010/0020）',
                MODIFY COLUMN process_code VARCHAR(50) NULL COMMENT '关联标准工序编码',
                MODIFY COLUMN sap_operation_code VARCHAR(64) NULL COMMENT 'SAP标准文本码（Standard_Text_Key）',
                MODIFY COLUMN operation_desc VARCHAR(255) NULL COMMENT 'SAP工序描述',
                MODIFY COLUMN work_center_code VARCHAR(64) NULL COMMENT 'SAP工作中心编码',
                MODIFY COLUMN work_center_name VARCHAR(150) NULL COMMENT 'SAP工作中心描述',
                MODIFY COLUMN standard_time_min DECIMAL(12,4) NULL COMMENT '该物料本工序标准工时（分钟/件）',
                MODIFY COLUMN standard_time_sec INT NULL COMMENT '该物料本工序标准工时（秒/件）',
                MODIFY COLUMN unit VARCHAR(32) NULL COMMENT '工序计量单位',
                MODIFY COLUMN control_key VARCHAR(32) NULL COMMENT 'SAP控制码'
            """))

        # ---------------- 6. 升级 base_bom ----------------
        if "base_bom" in tables:
            cols = {c["name"] for c in insp.get_columns("base_bom")}
            idxs = {idx["name"] for idx in insp.get_indexes("base_bom")}
            uqs = {uq["name"] for uq in insp.get_unique_constraints("base_bom")}

            if "id" not in cols:
                conn.execute(text("""
                    ALTER TABLE base_bom
                    DROP PRIMARY KEY,
                    ADD COLUMN id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY COMMENT 'BOM明细自增主键' FIRST
                """))

            bom_add = [
                ("factory_no", "VARCHAR(20) NOT NULL DEFAULT '4110' COMMENT '工厂编码' AFTER id"),
                ("operation_line", "VARCHAR(32) NOT NULL DEFAULT '' COMMENT '投料所属工序行号（如0010/0030）'"),
                ("component_line", "VARCHAR(32) NOT NULL DEFAULT '' COMMENT 'SAP组件行号（POSNR）'"),
                ("unit", "VARCHAR(32) NULL COMMENT '子件计量单位'"),
                ("is_alternative", "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否为备选替代料（1备选未投料/0主料）'"),
                ("is_phantom", "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '虚拟件标识（1虚拟件/0实体料）'"),
                ("is_backflush", "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '反冲标识（1反冲料/0普通发料）'"),
                ("storage_location", "VARCHAR(64) NULL COMMENT '默认发料库存地点'"),
                ("source_order_no", "VARCHAR(64) NULL COMMENT '提炼来源SAP生产订单号'"),
                ("data_source", "VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）'"),
                ("updated_at", "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'"),
            ]
            for col_name, ddl in bom_add:
                if col_name not in cols:
                    conn.execute(text(f"ALTER TABLE base_bom ADD COLUMN {col_name} {ddl}"))

            conn.execute(text("UPDATE base_bom SET factory_no = '4110' WHERE factory_no IS NULL OR factory_no = ''"))
            conn.execute(text("UPDATE base_bom SET operation_line = COALESCE(bom_code, '') WHERE (operation_line IS NULL OR operation_line = '') AND data_source = 'MANUAL'"))
            conn.execute(text("UPDATE base_bom SET data_source = 'MANUAL' WHERE data_source IS NULL OR data_source = ''"))

            if "uk_base_bom_line" not in uqs and "uk_base_bom_line" not in idxs:
                _safe_exec(
                    conn,
                    "ALTER TABLE base_bom ADD UNIQUE KEY uk_base_bom_line (factory_no, product_code, operation_line, component_line, component_code)",
                )
            if "idx_bom_fac_prod" not in idxs:
                _safe_exec(conn, "CREATE INDEX idx_bom_fac_prod ON base_bom (factory_no, product_code)")
            if "idx_bom_comp" not in idxs:
                _safe_exec(conn, "CREATE INDEX idx_bom_comp ON base_bom (component_code)")

            conn.execute(text("""
                ALTER TABLE base_bom
                COMMENT = 'BOM物料清单档案表（基于2026+标准生产订单折算单件用量，含替代组与虚拟件标识）',
                MODIFY COLUMN id BIGINT NOT NULL AUTO_INCREMENT COMMENT 'BOM明细自增主键',
                MODIFY COLUMN factory_no VARCHAR(20) NOT NULL DEFAULT '4110' COMMENT '工厂编码',
                MODIFY COLUMN bom_code VARCHAR(50) NOT NULL DEFAULT '' COMMENT 'BOM编码/投料工序行号',
                MODIFY COLUMN product_code VARCHAR(50) NOT NULL COMMENT '父件物料编码',
                MODIFY COLUMN operation_line VARCHAR(32) NOT NULL DEFAULT '' COMMENT '投料所属工序行号（如0010/0030）',
                MODIFY COLUMN component_line VARCHAR(32) NOT NULL DEFAULT '' COMMENT 'SAP组件行号（POSNR）',
                MODIFY COLUMN component_code VARCHAR(50) NOT NULL COMMENT '子件物料编码',
                MODIFY COLUMN quantity DECIMAL(16,6) NOT NULL COMMENT '单件标准用量（6位精度，Required_Qty/Total_Qty）',
                MODIFY COLUMN unit VARCHAR(32) NULL COMMENT '子件计量单位',
                MODIFY COLUMN alt_group VARCHAR(50) NULL COMMENT '替代物料同行组号（如工序行-组件行）',
                MODIFY COLUMN is_alternative TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否为备选替代料（1备选未投料/0主料）',
                MODIFY COLUMN is_phantom TINYINT(1) NOT NULL DEFAULT 0 COMMENT '虚拟件标识（1虚拟件/0实体料）',
                MODIFY COLUMN is_backflush TINYINT(1) NOT NULL DEFAULT 0 COMMENT '反冲标识（1反冲料/0普通发料）',
                MODIFY COLUMN storage_location VARCHAR(64) NULL COMMENT '默认发料库存地点',
                MODIFY COLUMN source_order_no VARCHAR(64) NULL COMMENT '提炼来源SAP生产订单号',
                MODIFY COLUMN data_source VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）',
                MODIFY COLUMN created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间',
                MODIFY COLUMN updated_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'
            """))

        # ---------------- 7. 升级 sap_sync_log（补充报工确认与状态/订单统计列） & sys_config.config_value 扩容 ----------------
        if "sys_config" in tables:
            _safe_exec(conn, "ALTER TABLE sys_config MODIFY COLUMN config_value TEXT NULL COMMENT '配置值'")
        if "sap_sync_log" in tables:
            log_cols = {c["name"] for c in insp.get_columns("sap_sync_log")}
            if "conf_fetched" not in log_cols:
                conn.execute(text("ALTER TABLE sap_sync_log ADD COLUMN conf_fetched INT DEFAULT 0 COMMENT '工单报工确认ODS拉取条数' AFTER comp_fetched"))
            if "conf_upserted" not in log_cols:
                conn.execute(text("ALTER TABLE sap_sync_log ADD COLUMN conf_upserted INT DEFAULT 0 COMMENT '报工确认档案更新条数' AFTER conf_fetched"))
            if "order_status_fetched" not in log_cols:
                conn.execute(text("ALTER TABLE sap_sync_log ADD COLUMN order_status_fetched INT DEFAULT 0 COMMENT '生产订单状态ODS拉取条数' AFTER conf_upserted"))
            if "op_status_fetched" not in log_cols:
                conn.execute(text("ALTER TABLE sap_sync_log ADD COLUMN op_status_fetched INT DEFAULT 0 COMMENT '订单工序状态ODS拉取条数' AFTER order_status_fetched"))
            if "order_generated" not in log_cols:
                conn.execute(text("ALTER TABLE sap_sync_log ADD COLUMN order_generated INT DEFAULT 0 COMMENT '拆出生产订单档案更新条数' AFTER op_status_fetched"))

        # ---------------- 7.5 初始化 sap_status_mapping 默认对照种子 ----------------
        st_cnt = conn.execute(text("SELECT COUNT(*) FROM sap_status_mapping")).scalar() or 0
        if st_cnt == 0:
            for row in DEFAULT_SAP_STATUS_MAPPINGS:
                conn.execute(
                    text("""
                        INSERT INTO sap_status_mapping
                        (scope, sap_status_number, sap_status_code, sap_status_desc, local_status_code, local_status_label, tag_type, priority, is_terminal, remark)
                        VALUES (:scope, :num, :code, :desc, :lcode, :llabel, :tag, :prio, :term, :rmk)
                    """),
                    {
                        "scope": row[0], "num": row[1], "code": row[2], "desc": row[3],
                        "lcode": row[4], "llabel": row[5], "tag": row[6], "prio": row[7],
                        "term": row[8], "rmk": row[9],
                    },
                )

        # ---------------- 7.6 升级 biz_production_order（由SAP工序表头拆出+订单状态联合+全字段中文注释） ----------------
        if "biz_production_order" in tables:
            cols = {c["name"] for c in insp.get_columns("biz_production_order")}
            idxs = {idx["name"] for idx in insp.get_indexes("biz_production_order")}

            ord_add = [
                ("factory_no", "VARCHAR(20) NULL COMMENT '工厂编码（WERKS）' AFTER order_code"),
                ("order_type", "VARCHAR(32) NULL COMMENT 'SAP订单类型（如MP01标准单/MP06返工单）' AFTER material_code"),
                ("batch_no", "VARCHAR(64) NULL COMMENT '生产批次号（CHARG）' AFTER order_type"),
                ("routing_version", "VARCHAR(64) NULL COMMENT '工艺路线版本' AFTER routing_code"),
                ("storage_location", "VARCHAR(64) NULL COMMENT '入库库存地点' AFTER routing_version"),
                ("base_unit", "VARCHAR(32) NULL COMMENT '基本计量单位' AFTER target_quantity"),
                ("release_date", "DATE NULL COMMENT '订单下达日期' AFTER base_unit"),
                ("sap_create_date", "DATE NULL COMMENT 'SAP创建日期' AFTER plan_end_time"),
                ("sap_creator", "VARCHAR(64) NULL COMMENT 'SAP创建者' AFTER sap_create_date"),
                ("sap_change_date", "DATE NULL COMMENT 'SAP最后修改日期' AFTER sap_creator"),
                ("sap_last_changed_by", "VARCHAR(64) NULL COMMENT 'SAP最后修改者' AFTER sap_change_date"),
                ("operation_count", "INT NULL DEFAULT 0 COMMENT '订单包含工序行数' AFTER sap_last_changed_by"),
                ("work_centers", "VARCHAR(255) NULL COMMENT '涉及工作中心编码汇总（逗号分隔）' AFTER operation_count"),
                ("sap_status_codes", "VARCHAR(255) NULL COMMENT 'SAP当前生效状态短码集合（如REL,GMPS,PCNF）' AFTER status"),
                ("sap_status_desc", "VARCHAR(500) NULL COMMENT 'SAP当前生效状态中文描述集合' AFTER sap_status_codes"),
                ("status_updated_at", "DATETIME NULL COMMENT '订单状态最近变更时间' AFTER sap_status_desc"),
                ("data_source", "VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）' AFTER status_updated_at"),
                ("updated_at", "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间' AFTER created_at"),
            ]
            for col_name, ddl in ord_add:
                if col_name not in cols:
                    conn.execute(text(f"ALTER TABLE biz_production_order ADD COLUMN {col_name} {ddl}"))

            conn.execute(text("UPDATE biz_production_order SET data_source = 'MANUAL' WHERE data_source IS NULL OR data_source = ''"))

            for idx_name, idx_cols in [
                ("idx_po_factory", "(factory_no)"),
                ("idx_po_mat", "(material_code)"),
                ("idx_po_type", "(order_type)"),
                ("idx_po_batch", "(batch_no)"),
                ("idx_po_plan_start", "(plan_start_time)"),
                ("idx_po_status", "(status)"),
                ("idx_po_source", "(data_source)"),
            ]:
                if idx_name not in idxs:
                    _safe_exec(conn, f"CREATE INDEX {idx_name} ON biz_production_order {idx_cols}")

            conn.execute(text("""
                ALTER TABLE biz_production_order
                COMMENT = '生产订单主档案表（由SAP mt_production_order_operation表头拆出+订单状态联合，兼容手工订单）',
                MODIFY COLUMN order_code VARCHAR(50) NOT NULL COMMENT '生产订单号（SAP AUFNR，主键）',
                MODIFY COLUMN factory_no VARCHAR(20) NULL COMMENT '工厂编码（WERKS）',
                MODIFY COLUMN material_code VARCHAR(100) NOT NULL COMMENT '父件物料编码（MATNR）',
                MODIFY COLUMN order_type VARCHAR(32) NULL COMMENT 'SAP订单类型（如MP01标准单/MP06返工单）',
                MODIFY COLUMN batch_no VARCHAR(64) NULL COMMENT '生产批次号（CHARG）',
                MODIFY COLUMN routing_code VARCHAR(100) NULL COMMENT '工艺路线编码（组/计数器或本地路线编码）',
                MODIFY COLUMN routing_version VARCHAR(64) NULL COMMENT '工艺路线版本',
                MODIFY COLUMN storage_location VARCHAR(64) NULL COMMENT '入库库存地点',
                MODIFY COLUMN target_quantity DECIMAL(14,3) NOT NULL DEFAULT 0.000 COMMENT '计划总产量（GAMNG）',
                MODIFY COLUMN base_unit VARCHAR(32) NULL COMMENT '基本计量单位',
                MODIFY COLUMN release_date DATE NULL COMMENT '订单下达日期',
                MODIFY COLUMN plan_start_time DATETIME NULL COMMENT '计划开始时间',
                MODIFY COLUMN plan_end_time DATETIME NULL COMMENT '计划结束时间',
                MODIFY COLUMN sap_create_date DATE NULL COMMENT 'SAP创建日期',
                MODIFY COLUMN sap_creator VARCHAR(64) NULL COMMENT 'SAP创建者',
                MODIFY COLUMN sap_change_date DATE NULL COMMENT 'SAP最后修改日期',
                MODIFY COLUMN sap_last_changed_by VARCHAR(64) NULL COMMENT 'SAP最后修改者',
                MODIFY COLUMN operation_count INT NULL DEFAULT 0 COMMENT '订单包含工序行数',
                MODIFY COLUMN work_centers VARCHAR(255) NULL COMMENT '涉及工作中心编码汇总（逗号分隔）',
                MODIFY COLUMN status VARCHAR(32) NULL DEFAULT 'RELEASED' COMMENT '本系统映射主状态（CREATED/RELEASED/IN_PROGRESS/CONFIRMED/DELIVERED/TECO/SETTLED/DELETED）',
                MODIFY COLUMN sap_status_codes VARCHAR(255) NULL COMMENT 'SAP当前生效状态短码集合（如REL,GMPS,PCNF）',
                MODIFY COLUMN sap_status_desc VARCHAR(500) NULL COMMENT 'SAP当前生效状态中文描述集合',
                MODIFY COLUMN status_updated_at DATETIME NULL COMMENT '订单状态最近变更时间',
                MODIFY COLUMN data_source VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）',
                MODIFY COLUMN created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间',
                MODIFY COLUMN updated_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'
            """))

        # ---------------- 8. 升级 biz_production_confirmation（SAP报工确认同步+全字段中文注释） ----------------
        if "biz_production_confirmation" in tables:
            cols = {c["name"] for c in insp.get_columns("biz_production_confirmation")}
            idxs = {idx["name"] for idx in insp.get_indexes("biz_production_confirmation")}
            uqs = {uq["name"] for uq in insp.get_unique_constraints("biz_production_confirmation")}

            conf_add = [
                ("sap_id", "VARCHAR(128) NULL COMMENT 'SAP报工唯一主键（确认单号-计数器）' AFTER id"),
                ("operation_activity", "VARCHAR(32) NULL COMMENT '操作/活动工序行号（VORNR）' AFTER material_code"),
                ("unit", "VARCHAR(32) NULL COMMENT '基本计量单位（MEINH）' AFTER scrap_quantity"),
                ("confirmation_unit", "VARCHAR(32) NULL COMMENT '确认计量单位（GMEIN）' AFTER unit"),
                ("counter", "VARCHAR(32) NULL COMMENT 'SAP确认计数器（RMZHL）' AFTER confirmation_no"),
                ("finish_datetime", "DATETIME NULL COMMENT '实际完成时间' AFTER exec_datetime"),
                ("posting_date", "DATE NULL COMMENT 'SAP记账日期（BUDAT）' AFTER finish_datetime"),
                ("canceled_confirmation", "VARCHAR(32) NULL COMMENT '取消的确认计数器（STZHL）' AFTER reversed_flag"),
                ("final_confirmation", "VARCHAR(16) NULL COMMENT '最终确认标识（X表示最终确认）' AFTER canceled_confirmation"),
                ("work_hours_unit", "VARCHAR(20) NULL COMMENT '工时单位（如MIN分钟/MS）' AFTER work_hours"),
                ("deviation_reason", "VARCHAR(64) NULL COMMENT '差异原因编码（GRUND）' AFTER work_hours_unit"),
                ("deviation_reason_desc", "VARCHAR(255) NULL COMMENT '差异原因描述' AFTER deviation_reason"),
                ("confirmation_text", "VARCHAR(255) NULL COMMENT '确认文本备注' AFTER deviation_reason_desc"),
                ("object_identifier", "VARCHAR(64) NULL COMMENT 'SAP对象标识（ARBID）' AFTER confirmation_text"),
                ("operation_task_list_no", "VARCHAR(64) NULL COMMENT '工序的任务清单号（AUFPL，预留关联生产订单）' AFTER object_identifier"),
                ("general_order_counter", "VARCHAR(32) NULL COMMENT '订单的通用计数器（APLZL，预留关联生产订单）' AFTER operation_task_list_no"),
                ("entry_datetime", "DATETIME NULL COMMENT 'SAP输入时间' AFTER general_order_counter"),
                ("last_changed_date", "DATE NULL COMMENT 'SAP上次更改日期' AFTER entry_datetime"),
                ("last_changed_by", "VARCHAR(64) NULL COMMENT 'SAP上次更改者账号' AFTER last_changed_date"),
                ("data_source", "VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）' AFTER last_changed_by"),
                ("updated_at", "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间' AFTER created_at"),
            ]
            for col_name, ddl in conf_add:
                if col_name not in cols:
                    conn.execute(text(f"ALTER TABLE biz_production_confirmation ADD COLUMN {col_name} {ddl}"))

            conn.execute(text("UPDATE biz_production_confirmation SET data_source = 'MANUAL' WHERE data_source IS NULL OR data_source = ''"))

            if "uk_conf_sap_id" not in uqs and "uk_conf_sap_id" not in idxs:
                _safe_exec(conn, "ALTER TABLE biz_production_confirmation ADD UNIQUE KEY uk_conf_sap_id (sap_id)")
            for idx_name, idx_cols in [
                ("idx_conf_order_code", "(order_code)"),
                ("idx_conf_mat_code", "(material_code)"),
                ("idx_conf_wc", "(work_center_code)"),
                ("idx_conf_no", "(confirmation_no)"),
                ("idx_conf_plant_exec", "(plant, exec_datetime)"),
                ("idx_conf_exec_dt", "(exec_datetime)"),
                ("idx_conf_posting_date", "(posting_date)"),
                ("idx_conf_data_source", "(data_source)"),
            ]:
                if idx_name not in idxs:
                    _safe_exec(conn, f"CREATE INDEX {idx_name} ON biz_production_confirmation {idx_cols}")

            conn.execute(text("""
                ALTER TABLE biz_production_confirmation
                COMMENT = '生产工单报工确认档案表（SAP中台同步+手工导入兼容，待生产订单同步后支持联合关联）',
                MODIFY COLUMN id INT NOT NULL AUTO_INCREMENT COMMENT '本地自增主键',
                MODIFY COLUMN sap_id VARCHAR(128) NULL COMMENT 'SAP报工唯一主键（确认单号-计数器）',
                MODIFY COLUMN order_code VARCHAR(64) NOT NULL COMMENT 'SAP生产订单号（AUFNR）',
                MODIFY COLUMN material_code VARCHAR(100) NOT NULL COMMENT '物料编码（MATNR）',
                MODIFY COLUMN operation_activity VARCHAR(32) NULL COMMENT '操作/活动工序行号（VORNR）',
                MODIFY COLUMN work_center_code VARCHAR(64) NULL COMMENT '工作中心编码（ARBPL）',
                MODIFY COLUMN batch_no VARCHAR(64) NULL COMMENT '生产批次号（优先匹配订单工序ODS）',
                MODIFY COLUMN yield_quantity DECIMAL(14,3) NULL DEFAULT 0.000 COMMENT '产量/合格品数量（LMNGA）',
                MODIFY COLUMN scrap_quantity DECIMAL(14,3) NULL DEFAULT 0.000 COMMENT '报废数量（XMNGA）',
                MODIFY COLUMN unit VARCHAR(32) NULL COMMENT '基本计量单位（MEINH）',
                MODIFY COLUMN confirmation_unit VARCHAR(32) NULL COMMENT '确认计量单位（GMEIN）',
                MODIFY COLUMN confirmation_no VARCHAR(64) NULL COMMENT 'SAP确认单号（RUECK）',
                MODIFY COLUMN counter VARCHAR(32) NULL COMMENT 'SAP确认计数器（RMZHL）',
                MODIFY COLUMN plant VARCHAR(32) NULL COMMENT '工厂编码（WERKS）',
                MODIFY COLUMN exec_datetime DATETIME NULL COMMENT '实际执行开始时间',
                MODIFY COLUMN finish_datetime DATETIME NULL COMMENT '实际完成时间',
                MODIFY COLUMN posting_date DATE NULL COMMENT 'SAP记账日期（BUDAT）',
                MODIFY COLUMN cancel_flag ENUM('Y','N') NULL DEFAULT 'N' COMMENT '取消确认标识（Y表示冲销抵消记录/N正常）',
                MODIFY COLUMN reversed_flag ENUM('Y','N') NULL DEFAULT 'N' COMMENT '已冲销标识（Y表示该确认已被冲销/N正常）',
                MODIFY COLUMN canceled_confirmation VARCHAR(32) NULL COMMENT '取消的确认计数器（STZHL）',
                MODIFY COLUMN final_confirmation VARCHAR(16) NULL COMMENT '最终确认标识（X表示最终确认）',
                MODIFY COLUMN process_code VARCHAR(64) NULL COMMENT '工序编码/操作活动号',
                MODIFY COLUMN process_name VARCHAR(150) NULL COMMENT '工序名称（优先关联标准工序/订单工序描述）',
                MODIFY COLUMN employee_id VARCHAR(64) NULL COMMENT '报工人/SAP输入者账号（ERNAM）',
                MODIFY COLUMN employee_name VARCHAR(100) NULL COMMENT '报工人姓名',
                MODIFY COLUMN work_hours DECIMAL(14,3) NULL COMMENT '实际工时数值',
                MODIFY COLUMN work_hours_unit VARCHAR(20) NULL COMMENT '工时单位（如MIN分钟/MS）',
                MODIFY COLUMN deviation_reason VARCHAR(64) NULL COMMENT '差异原因编码（GRUND）',
                MODIFY COLUMN deviation_reason_desc VARCHAR(255) NULL COMMENT '差异原因描述',
                MODIFY COLUMN confirmation_text VARCHAR(255) NULL COMMENT '确认文本备注',
                MODIFY COLUMN object_identifier VARCHAR(64) NULL COMMENT 'SAP对象标识（ARBID）',
                MODIFY COLUMN operation_task_list_no VARCHAR(64) NULL COMMENT '工序的任务清单号（AUFPL，预留关联生产订单）',
                MODIFY COLUMN general_order_counter VARCHAR(32) NULL COMMENT '订单的通用计数器（APLZL，预留关联生产订单）',
                MODIFY COLUMN entry_datetime DATETIME NULL COMMENT 'SAP输入时间',
                MODIFY COLUMN last_changed_date DATE NULL COMMENT 'SAP上次更改日期',
                MODIFY COLUMN last_changed_by VARCHAR(64) NULL COMMENT 'SAP上次更改者账号',
                MODIFY COLUMN data_source VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）',
                MODIFY COLUMN created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间',
                MODIFY COLUMN updated_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'
            """))

        # ---------------- 7.7 升级 biz_work_order（SAP未完工工序自动拆单+全字段中文注释） ----------------
        if "biz_work_order" in tables:
            cols = {c["name"] for c in insp.get_columns("biz_work_order")}
            idxs = {idx["name"] for idx in insp.get_indexes("biz_work_order")}

            wo_add = [
                ("factory_no", "VARCHAR(20) NULL COMMENT '工厂编码（WERKS）' AFTER order_code"),
                ("operation_line", "VARCHAR(32) NULL COMMENT 'SAP工序行号（VORNR，如0010/0020）' AFTER factory_no"),
                ("work_center_code", "VARCHAR(64) NULL COMMENT 'SAP工作中心编码（ARBPL）' AFTER operation_line"),
                ("work_center_name", "VARCHAR(150) NULL COMMENT 'SAP工作中心描述' AFTER work_center_code"),
                ("operation_desc", "VARCHAR(255) NULL COMMENT '工序名称/描述（SAP工序描述或标准工序名）' AFTER process_code"),
                ("operation_qty", "DECIMAL(14,3) NULL COMMENT '工序计划数量' AFTER operation_desc"),
                ("unit", "VARCHAR(32) NULL COMMENT '工序计量单位' AFTER operation_qty"),
                ("sap_op_status", "VARCHAR(32) NULL COMMENT '对应SAP工序映射主状态' AFTER status"),
                ("sap_op_status_codes", "VARCHAR(255) NULL COMMENT '对应SAP工序当前生效状态短码集合' AFTER sap_op_status"),
                ("data_source", "VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）' AFTER sap_op_status_codes"),
                ("updated_at", "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间' AFTER created_at"),
            ]
            for col_name, ddl in wo_add:
                if col_name not in cols:
                    conn.execute(text(f"ALTER TABLE biz_work_order ADD COLUMN {col_name} {ddl}"))

            conn.execute(text("UPDATE biz_work_order SET data_source = 'MANUAL' WHERE data_source IS NULL OR data_source = ''"))

            for idx_name, idx_cols in [
                ("idx_wo_factory", "(factory_no)"),
                ("idx_wo_wc", "(work_center_code)"),
                ("idx_wo_status", "(status)"),
                ("idx_wo_source", "(data_source)"),
                ("idx_wo_ord_op", "(order_code, operation_line)"),
            ]:
                if idx_name not in idxs:
                    _safe_exec(conn, f"CREATE INDEX {idx_name} ON biz_work_order {idx_cols}")

            conn.execute(text("""
                ALTER TABLE biz_work_order
                COMMENT = '生产派工任务工单表（关联生产订单与标准工序，供派工工作台AI人员匹配与派发）',
                MODIFY COLUMN work_order_code VARCHAR(50) NOT NULL COMMENT '派工单号（SAP自动拆单格式：WO-订单号-工序行）',
                MODIFY COLUMN order_code VARCHAR(50) NULL COMMENT '关联生产订单号',
                MODIFY COLUMN factory_no VARCHAR(20) NULL COMMENT '工厂编码（WERKS）',
                MODIFY COLUMN operation_line VARCHAR(32) NULL COMMENT 'SAP工序行号（VORNR，如0010/0020）',
                MODIFY COLUMN work_center_code VARCHAR(64) NULL COMMENT 'SAP工作中心编码（ARBPL）',
                MODIFY COLUMN work_center_name VARCHAR(150) NULL COMMENT 'SAP工作中心描述',
                MODIFY COLUMN process_code VARCHAR(50) NULL COMMENT '关联标准工序编码（可空）',
                MODIFY COLUMN operation_desc VARCHAR(255) NULL COMMENT '工序名称/描述（SAP工序描述或标准工序名）',
                MODIFY COLUMN operation_qty DECIMAL(14,3) NULL COMMENT '工序计划数量',
                MODIFY COLUMN unit VARCHAR(32) NULL COMMENT '工序计量单位',
                MODIFY COLUMN team_code VARCHAR(50) NULL COMMENT '分配班组编码',
                MODIFY COLUMN required_count INT NULL DEFAULT 1 COMMENT '建议/需求作业人数',
                MODIFY COLUMN status VARCHAR(20) NULL DEFAULT 'PENDING' COMMENT '派工状态（PENDING待派工/UNASSIGNED未指派/ASSIGNED已派工/COMPLETED已完成）',
                MODIFY COLUMN sap_op_status VARCHAR(32) NULL COMMENT '对应SAP工序映射主状态',
                MODIFY COLUMN sap_op_status_codes VARCHAR(255) NULL COMMENT '对应SAP工序当前生效状态短码集合',
                MODIFY COLUMN data_source VARCHAR(20) NOT NULL DEFAULT 'MANUAL' COMMENT '数据来源（SAP/MANUAL）',
                MODIFY COLUMN created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本地创建时间',
                MODIFY COLUMN updated_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '本地最后同步更新时间'
            """))

    _schema_initialized = True
    logger.info("SAP 同步 ODS 表与主数据档案表结构及中文注释初始化校验完成")


# ==============================================================================
# 二、连通性测试
# ==============================================================================

def test_sap_connection(custom_cfg=None):
    """测试 SAP 中台只读库连通性，并探测源表与本地档案统计"""
    db = SessionLocal()
    try:
        cfg = get_sap_config_dict(db)
        if custom_cfg:
            cfg.update({k: v for k, v in custom_cfg.items() if v is not None})
    finally:
        db.close()

    doc_start = cfg.get("SAP_SYNC_DOC_START_DATE", "20260101")
    t0 = time.time()
    conn = _get_sap_readonly_conn(cfg)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt, COUNT(DISTINCT Factory_No) AS fac_cnt FROM mt_material_main")
            mat_stat = cur.fetchone()
            cur.execute(
                """
                SELECT COUNT(*) AS cnt, COUNT(DISTINCT Order_No) AS ord_cnt
                FROM mt_production_order_operation
                WHERE Create_Date >= %s OR Start_Date >= %s OR Release_Date >= %s
                """,
                (doc_start, doc_start, doc_start),
            )
            op_stat = cur.fetchone()
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM mt_production_order_component WHERE Create_Date >= %s",
                (doc_start,),
            )
            comp_stat = cur.fetchone()
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM accupath_ods_order_confirmation WHERE Entry_Date >= %s OR Posting_Date >= %s",
                (doc_start, doc_start),
            )
            conf_stat = cur.fetchone()
            cur.execute("SELECT COUNT(DISTINCT Order_Number) AS cnt FROM accupath_ods_production_order_status")
            ord_st_stat = cur.fetchone()
            cur.execute("SELECT COUNT(DISTINCT Order_Number) AS cnt FROM accupath_ods_operation_status")
            op_st_stat = cur.fetchone()
        latency_ms = int((time.time() - t0) * 1000)
        return {
            "success": True,
            "latency_ms": latency_ms,
            "host": f"{cfg['SAP_DB_HOST']}:{cfg['SAP_DB_PORT']}/{cfg['SAP_DB_NAME']}",
            "material_count": int(mat_stat["cnt"] or 0),
            "factory_count": int(mat_stat["fac_cnt"] or 0),
            "operation_count_since": int(op_stat["cnt"] or 0),
            "order_count_since": int(op_stat["ord_cnt"] or 0),
            "component_count_since": int(comp_stat["cnt"] or 0),
            "confirmation_count_since": int(conf_stat["cnt"] or 0),
            "order_status_orders": int(ord_st_stat["cnt"] or 0),
            "op_status_orders": int(op_st_stat["cnt"] or 0),
            "doc_start_date": doc_start,
        }
    finally:
        conn.close()


# ==============================================================================
# 三、ODS 原始镜像层高速流式同步（全量 / 增量水位线）
# ==============================================================================

def _sync_ods_materials(sap_conn, local_conn, watermark_dt=None, batch_size=5000):
    """同步 mt_material_main -> sap_ods_material_main，返回 (拉取行数, 最大ETL时间, 受影响(factory,mat)集合)"""
    sql_select = """
        SELECT ID, Factory_No, Material_No, Material_Des, Dimension, Base_Unit,
               Material_Group, Material_Group_Des, Material_Status, Time_Unit,
               Min_Shelf_Life, Total_Shelf_Life, If_Inspection, Mark_Del_Material,
               Material_Type, Purchase_Type, Special_Purchase_Type, Serial_Number,
               Safety_Stock, Create_Date, Change_Date, ETL_Time
        FROM mt_material_main
    """
    params = []
    if watermark_dt:
        sql_select += " WHERE ETL_Time >= %s"
        params.append(watermark_dt)

    sql_upsert = """
        INSERT INTO sap_ods_material_main (
            id, factory_no, material_no, material_des, dimension, base_unit,
            material_group, material_group_des, material_status, time_unit,
            min_shelf_life, total_shelf_life, if_inspection, mark_del_material,
            material_type, purchase_type, special_purchase_type, serial_number,
            safety_stock, create_date, change_date, etl_time
        ) VALUES (
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s
        ) ON DUPLICATE KEY UPDATE
            factory_no = VALUES(factory_no),
            material_no = VALUES(material_no),
            material_des = VALUES(material_des),
            dimension = VALUES(dimension),
            base_unit = VALUES(base_unit),
            material_group = VALUES(material_group),
            material_group_des = VALUES(material_group_des),
            material_status = VALUES(material_status),
            time_unit = VALUES(time_unit),
            min_shelf_life = VALUES(min_shelf_life),
            total_shelf_life = VALUES(total_shelf_life),
            if_inspection = VALUES(if_inspection),
            mark_del_material = VALUES(mark_del_material),
            material_type = VALUES(material_type),
            purchase_type = VALUES(purchase_type),
            special_purchase_type = VALUES(special_purchase_type),
            serial_number = VALUES(serial_number),
            safety_stock = VALUES(safety_stock),
            create_date = VALUES(create_date),
            change_date = VALUES(change_date),
            etl_time = VALUES(etl_time)
    """

    fetched = 0
    max_etl = None
    affected_ids = []

    with sap_conn.cursor(SSDictCursor) as src_cur, local_conn.cursor() as dst_cur:
        src_cur.execute(sql_select, params)
        while True:
            rows = src_cur.fetchmany(batch_size)
            if not rows:
                break
            batch = []
            for r in rows:
                rid = _clean_str(r.get("ID"), 128)
                if not rid:
                    continue
                etl = r.get("ETL_Time")
                if isinstance(etl, datetime):
                    if max_etl is None or etl > max_etl:
                        max_etl = etl
                batch.append((
                    rid,
                    _clean_str(r.get("Factory_No"), 32),
                    _clean_str(r.get("Material_No"), 100),
                    _clean_str(r.get("Material_Des"), 255),
                    _clean_str(r.get("Dimension"), 255),
                    _clean_str(r.get("Base_Unit"), 32),
                    _clean_str(r.get("Material_Group"), 64),
                    _clean_str(r.get("Material_Group_Des"), 255),
                    _clean_str(r.get("Material_Status"), 64),
                    _clean_str(r.get("Time_Unit"), 32),
                    r.get("Min_Shelf_Life"),
                    r.get("Total_Shelf_Life"),
                    _clean_str(r.get("If_Inspection"), 32),
                    _clean_str(r.get("Mark_Del_Material"), 32),
                    _clean_str(r.get("Material_Type"), 64),
                    _clean_str(r.get("Purchase_Type"), 32),
                    _clean_str(r.get("Special_Purchase_Type"), 32),
                    _clean_str(r.get("Serial_Number"), 64),
                    r.get("Safety_Stock"),
                    _clean_str(r.get("Create_Date"), 32),
                    _clean_str(r.get("Change_Date"), 32),
                    _fmt_dt(etl),
                ))
                affected_ids.append(rid)
            if batch:
                dst_cur.executemany(sql_upsert, batch)
                local_conn.commit()
                fetched += len(batch)

    return fetched, max_etl, affected_ids


def _sync_ods_operations(sap_conn, local_conn, doc_start_date, watermark_dt=None, batch_size=10000):
    """同步 mt_production_order_operation (2026+) -> sap_ods_order_operation"""
    sql_select = """
        SELECT ID, Factory_No, Order_No, Material_No, Order_Type,
               Release_Date, Start_Date, End_Date, Total_Qty, Base_Unit, Batch_No,
               Routing_Group, Group_Counter, Storage_Location, Routing_Version,
               Create_Date, Create_Time, Creator, Change_Date, Change_Time, Last_Changed_By,
               Operation_Line, Work_Center, Work_Center_Des, Control_Key,
               Operation_Qty, Unit, Standard_Text_Key, Operation_Des, Standard_Time,
               Operation_Factory, Order_Routing_No, General_Counter,
               Completion_Confirmation_No, Confirmation_Counter, ETL_Time
        FROM mt_production_order_operation
        WHERE (Create_Date >= %s OR Start_Date >= %s OR Release_Date >= %s)
    """
    params = [doc_start_date, doc_start_date, doc_start_date]
    if watermark_dt:
        sql_select += " AND ETL_Time >= %s"
        params.append(watermark_dt)

    sql_upsert = """
        INSERT INTO sap_ods_order_operation (
            id, factory_no, order_no, material_no, order_type,
            release_date, start_date, end_date, total_qty, base_unit, batch_no,
            routing_group, group_counter, storage_location, routing_version,
            create_date, create_time, creator, change_date, change_time, last_changed_by,
            operation_line, work_center, work_center_des, control_key,
            operation_qty, unit, standard_text_key, operation_des, standard_time,
            operation_factory, order_routing_no, general_counter,
            completion_confirmation_no, confirmation_counter, etl_time
        ) VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s
        ) ON DUPLICATE KEY UPDATE
            factory_no = VALUES(factory_no),
            order_no = VALUES(order_no),
            material_no = VALUES(material_no),
            order_type = VALUES(order_type),
            release_date = VALUES(release_date),
            start_date = VALUES(start_date),
            end_date = VALUES(end_date),
            total_qty = VALUES(total_qty),
            base_unit = VALUES(base_unit),
            batch_no = VALUES(batch_no),
            routing_group = VALUES(routing_group),
            group_counter = VALUES(group_counter),
            storage_location = VALUES(storage_location),
            routing_version = VALUES(routing_version),
            create_date = VALUES(create_date),
            create_time = VALUES(create_time),
            creator = VALUES(creator),
            change_date = VALUES(change_date),
            change_time = VALUES(change_time),
            last_changed_by = VALUES(last_changed_by),
            operation_line = VALUES(operation_line),
            work_center = VALUES(work_center),
            work_center_des = VALUES(work_center_des),
            control_key = VALUES(control_key),
            operation_qty = VALUES(operation_qty),
            unit = VALUES(unit),
            standard_text_key = VALUES(standard_text_key),
            operation_des = VALUES(operation_des),
            standard_time = VALUES(standard_time),
            operation_factory = VALUES(operation_factory),
            order_routing_no = VALUES(order_routing_no),
            general_counter = VALUES(general_counter),
            completion_confirmation_no = VALUES(completion_confirmation_no),
            confirmation_counter = VALUES(confirmation_counter),
            etl_time = VALUES(etl_time)
    """

    fetched = 0
    max_etl = None
    affected_mat_pairs = set()
    cross_year_orders = set()

    with sap_conn.cursor(SSDictCursor) as src_cur, local_conn.cursor() as dst_cur:
        src_cur.execute(sql_select, params)
        while True:
            rows = src_cur.fetchmany(batch_size)
            if not rows:
                break
            batch = []
            for r in rows:
                rid = _clean_str(r.get("ID"), 128)
                if not rid:
                    continue
                fac = _clean_str(r.get("Factory_No"), 32)
                ord_no = _clean_str(r.get("Order_No"), 64)
                mat = _clean_str(r.get("Material_No"), 100)
                cdate = _clean_str(r.get("Create_Date"), 32)
                etl = r.get("ETL_Time")
                if isinstance(etl, datetime):
                    if max_etl is None or etl > max_etl:
                        max_etl = etl
                if fac and mat:
                    affected_mat_pairs.add((fac, mat))
                if ord_no and (not cdate or cdate < doc_start_date):
                    cross_year_orders.add(ord_no)

                batch.append((
                    rid, fac, ord_no, mat, _clean_str(r.get("Order_Type"), 32),
                    _clean_str(r.get("Release_Date"), 32),
                    _clean_str(r.get("Start_Date"), 32),
                    _clean_str(r.get("End_Date"), 32),
                    r.get("Total_Qty"),
                    _clean_str(r.get("Base_Unit"), 32),
                    _clean_str(r.get("Batch_No"), 64),
                    _clean_str(r.get("Routing_Group"), 64),
                    _clean_str(r.get("Group_Counter"), 32),
                    _clean_str(r.get("Storage_Location"), 64),
                    _clean_str(r.get("Routing_Version"), 64),
                    cdate,
                    _clean_str(r.get("Create_Time"), 32),
                    _clean_str(r.get("Creator"), 64),
                    _clean_str(r.get("Change_Date"), 32),
                    _clean_str(r.get("Change_Time"), 32),
                    _clean_str(r.get("Last_Changed_By"), 64),
                    _clean_str(r.get("Operation_Line"), 32),
                    _clean_str(r.get("Work_Center"), 64),
                    _clean_str(r.get("Work_Center_Des"), 150),
                    _clean_str(r.get("Control_Key"), 32),
                    r.get("Operation_Qty"),
                    _clean_str(r.get("Unit"), 32),
                    _clean_str(r.get("Standard_Text_Key"), 64),
                    _clean_str(r.get("Operation_Des"), 255),
                    r.get("Standard_Time"),
                    _clean_str(r.get("Operation_Factory"), 32),
                    _clean_str(r.get("Order_Routing_No"), 64),
                    _clean_str(r.get("General_Counter"), 32),
                    _clean_str(r.get("Completion_Confirmation_No"), 64),
                    _clean_str(r.get("Confirmation_Counter"), 32),
                    _fmt_dt(etl),
                ))
            if batch:
                dst_cur.executemany(sql_upsert, batch)
                local_conn.commit()
                fetched += len(batch)

    return fetched, max_etl, affected_mat_pairs, cross_year_orders


def _sync_ods_components(sap_conn, local_conn, doc_start_date, watermark_dt=None, cross_year_orders=None, batch_size=10000):
    """同步 mt_production_order_component (2026+ 及跨年开工单) -> sap_ods_order_component"""
    sql_upsert = """
        INSERT INTO sap_ods_order_component (
            id, factory_no, order_no, create_date, create_time, creator,
            change_date, change_time, last_changed_by, component_line,
            material_no, required_qty, unit, reservation_no, reservation_item,
            movement_type, storage_location, operation,
            phantom_item_indicator, backflushing_indicator,
            deletion_indicator, final_delivery_indicator, etl_time
        ) VALUES (
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s,
            %s, %s, %s
        ) ON DUPLICATE KEY UPDATE
            factory_no = VALUES(factory_no),
            order_no = VALUES(order_no),
            create_date = VALUES(create_date),
            create_time = VALUES(create_time),
            creator = VALUES(creator),
            change_date = VALUES(change_date),
            change_time = VALUES(change_time),
            last_changed_by = VALUES(last_changed_by),
            component_line = VALUES(component_line),
            material_no = VALUES(material_no),
            required_qty = VALUES(required_qty),
            unit = VALUES(unit),
            reservation_no = VALUES(reservation_no),
            reservation_item = VALUES(reservation_item),
            movement_type = VALUES(movement_type),
            storage_location = VALUES(storage_location),
            operation = VALUES(operation),
            phantom_item_indicator = VALUES(phantom_item_indicator),
            backflushing_indicator = VALUES(backflushing_indicator),
            deletion_indicator = VALUES(deletion_indicator),
            final_delivery_indicator = VALUES(final_delivery_indicator),
            etl_time = VALUES(etl_time)
    """

    base_cols = """
        SELECT ID, Factory_No, Order_No, Create_Date, Create_Time, Creator,
               Change_Date, Change_Time, Last_Changed_By, Component_Line,
               Material_No, Required_Qty, Unit, Reservation_No, Reservation_Item,
               Movement_Type, Storage_Location, Operation,
               Phantom_Item_Indicator, Backflushing_Indicator,
               Deletion_Indicator, Final_Delivery_Indicator, ETL_Time
        FROM mt_production_order_component
    """

    fetched = 0
    max_etl = None
    affected_orders = set()

    def _run_query(sql_q, q_params):
        nonlocal fetched, max_etl
        with sap_conn.cursor(SSDictCursor) as src_cur, local_conn.cursor() as dst_cur:
            src_cur.execute(sql_q, q_params)
            while True:
                rows = src_cur.fetchmany(batch_size)
                if not rows:
                    break
                batch = []
                for r in rows:
                    rid = _clean_str(r.get("ID"), 128)
                    if not rid:
                        continue
                    fac = _clean_str(r.get("Factory_No"), 32)
                    ord_no = _clean_str(r.get("Order_No"), 64)
                    etl = r.get("ETL_Time")
                    if isinstance(etl, datetime):
                        if max_etl is None or etl > max_etl:
                            max_etl = etl
                    if fac and ord_no:
                        affected_orders.add((fac, ord_no))
                    batch.append((
                        rid, fac, ord_no,
                        _clean_str(r.get("Create_Date"), 32),
                        _clean_str(r.get("Create_Time"), 32),
                        _clean_str(r.get("Creator"), 64),
                        _clean_str(r.get("Change_Date"), 32),
                        _clean_str(r.get("Change_Time"), 32),
                        _clean_str(r.get("Last_Changed_By"), 64),
                        _clean_str(r.get("Component_Line"), 32),
                        _clean_str(r.get("Material_No"), 100),
                        r.get("Required_Qty"),
                        _clean_str(r.get("Unit"), 32),
                        _clean_str(r.get("Reservation_No"), 64),
                        _clean_str(r.get("Reservation_Item"), 32),
                        _clean_str(r.get("Movement_Type"), 32),
                        _clean_str(r.get("Storage_Location"), 64),
                        _clean_str(r.get("Operation"), 32),
                        _clean_str(r.get("Phantom_Item_Indicator"), 16),
                        _clean_str(r.get("Backflushing_Indicator"), 16),
                        _clean_str(r.get("Deletion_Indicator"), 16),
                        _clean_str(r.get("Final_Delivery_Indicator"), 16),
                        _fmt_dt(etl),
                    ))
                if batch:
                    dst_cur.executemany(sql_upsert, batch)
                    local_conn.commit()
                    fetched += len(batch)

    # 1. 主区间：20260101 起（或按 ETL 水位线增量）
    if watermark_dt:
        _run_query(
            f"{base_cols} WHERE (Create_Date >= %s OR Change_Date >= %s) AND ETL_Time >= %s",
            [doc_start_date, doc_start_date, watermark_dt],
        )
    else:
        _run_query(f"{base_cols} WHERE Create_Date >= %s", [doc_start_date])

    # 2. 补齐跨年开工单（Create_Date < 20260101 但 Start/Release >= 20260101）的组件
    if cross_year_orders:
        order_list = list(cross_year_orders)
        for i in range(0, len(order_list), 500):
            chunk = order_list[i : i + 500]
            placeholders = ",".join(["%s"] * len(chunk))
            _run_query(f"{base_cols} WHERE Order_No IN ({placeholders})", chunk)

    return fetched, max_etl, affected_orders


def _sync_ods_confirmations(sap_conn, local_conn, doc_start_date, watermark_date=None, batch_size=10000):
    """
    同步 accupath_ods_order_confirmation -> sap_ods_order_confirmation。
    - 全量模式：拉取 Entry_Date >= doc_start_date OR Posting_Date >= doc_start_date
    - 增量模式：按 watermark_date（已回退2天窗口）拉取 Entry_Date >= wm OR Last_Changed_Date >= wm
    返回：(拉取条数, 最大有效日期水位YYYYMMDD, 受影响id列表[仅增量模式填充])
    """
    base_sql = """
        SELECT Order_Number, Material_Number, Operation_Activity, Work_Center_Code,
               Output_Quantity, Scrap, Confirmation_Number, Counter, Plant, Unit,
               Confirmation_Unit_Measure, Actual_Execution_Date, Actual_Start_Time,
               Finish_Execution, Actual_Finish_Time, Canceled_Confirmation, Reversed,
               Posting_Date, Object_Identifier, Work_Hours, Work_Hours_Unit,
               Deviation_Reason, Deviation_Reason_Description,
               Operation_Task_List_Number, General_Order_Counter,
               Final_Confirmation, Confirmation_Text, Entry_Date, Entry_Time,
               Entered_By, Last_Changed_Date, Last_Changed_By
        FROM accupath_ods_order_confirmation
    """
    if watermark_date:
        sql_select = f"{base_sql} WHERE Entry_Date >= %s OR Last_Changed_Date >= %s"
        params = [watermark_date, watermark_date]
        track_ids = True
    else:
        sql_select = f"{base_sql} WHERE Entry_Date >= %s OR Posting_Date >= %s"
        params = [doc_start_date, doc_start_date]
        track_ids = False

    sql_upsert = """
        INSERT INTO sap_ods_order_confirmation (
            id, order_number, material_number, operation_activity, work_center_code,
            output_quantity, scrap, confirmation_number, counter, plant, unit,
            confirmation_unit_measure, actual_execution_date, actual_start_time,
            finish_execution, actual_finish_time, canceled_confirmation, reversed,
            posting_date, object_identifier, work_hours, work_hours_unit,
            deviation_reason, deviation_reason_description,
            operation_task_list_number, general_order_counter,
            final_confirmation, confirmation_text, entry_date, entry_time,
            entered_by, last_changed_date, last_changed_by
        ) VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s,
            %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s
        ) ON DUPLICATE KEY UPDATE
            order_number = VALUES(order_number),
            material_number = VALUES(material_number),
            operation_activity = VALUES(operation_activity),
            work_center_code = VALUES(work_center_code),
            output_quantity = VALUES(output_quantity),
            scrap = VALUES(scrap),
            confirmation_number = VALUES(confirmation_number),
            counter = VALUES(counter),
            plant = VALUES(plant),
            unit = VALUES(unit),
            confirmation_unit_measure = VALUES(confirmation_unit_measure),
            actual_execution_date = VALUES(actual_execution_date),
            actual_start_time = VALUES(actual_start_time),
            finish_execution = VALUES(finish_execution),
            actual_finish_time = VALUES(actual_finish_time),
            canceled_confirmation = VALUES(canceled_confirmation),
            reversed = VALUES(reversed),
            posting_date = VALUES(posting_date),
            object_identifier = VALUES(object_identifier),
            work_hours = VALUES(work_hours),
            work_hours_unit = VALUES(work_hours_unit),
            deviation_reason = VALUES(deviation_reason),
            deviation_reason_description = VALUES(deviation_reason_description),
            operation_task_list_number = VALUES(operation_task_list_number),
            general_order_counter = VALUES(general_order_counter),
            final_confirmation = VALUES(final_confirmation),
            confirmation_text = VALUES(confirmation_text),
            entry_date = VALUES(entry_date),
            entry_time = VALUES(entry_time),
            entered_by = VALUES(entered_by),
            last_changed_date = VALUES(last_changed_date),
            last_changed_by = VALUES(last_changed_by)
    """

    fetched = 0
    max_wm_date = ""
    affected_ids = []

    with sap_conn.cursor(SSDictCursor) as src_cur, local_conn.cursor() as dst_cur:
        src_cur.execute(sql_select, params)
        while True:
            rows = src_cur.fetchmany(batch_size)
            if not rows:
                break
            batch = []
            for r in rows:
                conf_no = _clean_str(r.get("Confirmation_Number"), 64)
                counter = _clean_str(r.get("Counter"), 32) or "00000000"
                if not conf_no:
                    continue
                rid = f"{conf_no}-{counter}"
                edate = _clean_str(r.get("Entry_Date"), 32)
                cdate = _clean_str(r.get("Last_Changed_Date"), 32)
                for candidate_d in (edate, cdate):
                    if candidate_d and len(candidate_d) == 8 and candidate_d.isdigit() and candidate_d != "00000000":
                        if candidate_d > max_wm_date:
                            max_wm_date = candidate_d

                batch.append((
                    rid,
                    _clean_str(r.get("Order_Number"), 64),
                    _clean_str(r.get("Material_Number"), 100),
                    _clean_str(r.get("Operation_Activity"), 32),
                    _clean_str(r.get("Work_Center_Code"), 64),
                    _parse_float_safe(r.get("Output_Quantity"), 0.0),
                    _parse_float_safe(r.get("Scrap"), 0.0),
                    conf_no,
                    counter,
                    _clean_str(r.get("Plant"), 32),
                    _clean_str(r.get("Unit"), 32),
                    _clean_str(r.get("Confirmation_Unit_Measure"), 32),
                    _clean_str(r.get("Actual_Execution_Date"), 32),
                    _clean_str(r.get("Actual_Start_Time"), 32),
                    _clean_str(r.get("Finish_Execution"), 32),
                    _clean_str(r.get("Actual_Finish_Time"), 32),
                    _clean_str(r.get("Canceled_Confirmation"), 32),
                    _clean_str(r.get("Reversed"), 16),
                    _clean_str(r.get("Posting_Date"), 32),
                    _clean_str(r.get("Object_Identifier"), 64),
                    _parse_float_safe(r.get("Work_Hours"), 0.0),
                    _clean_str(r.get("Work_Hours_Unit"), 32),
                    _clean_str(r.get("Deviation_Reason"), 64),
                    _clean_sap_text(r.get("Deviation_Reason_Description"), 255),
                    _clean_str(r.get("Operation_Task_List_Number"), 64),
                    _clean_str(r.get("General_Order_Counter"), 32),
                    _clean_str(r.get("Final_Confirmation"), 16),
                    _clean_sap_text(r.get("Confirmation_Text"), 255),
                    edate,
                    _clean_str(r.get("Entry_Time"), 64),
                    _clean_str(r.get("Entered_By"), 64),
                    cdate,
                    _clean_str(r.get("Last_Changed_By"), 64),
                ))
                if track_ids:
                    affected_ids.append(rid)

            if batch:
                dst_cur.executemany(sql_upsert, batch)
                local_conn.commit()
                fetched += len(batch)

    return fetched, (max_wm_date or None), affected_ids


def _transform_confirmations(local_conn, affected_ids=None, is_full=False, batch_size=5000):
    """
    由 sap_ods_order_confirmation 清洗写入 biz_production_confirmation。
    保留手工导入数据（data_source='MANUAL'），SAP 数据按 sap_id 幂等覆盖。
    暂不强关联生产订单（订单未接入前独立归档），但若本地 sap_ods_order_operation 已有该订单工序则顺带补全工序名称与批次号。
    """
    upsert_sql = """
        INSERT INTO biz_production_confirmation (
            sap_id, order_code, material_code, operation_activity, work_center_code,
            batch_no, yield_quantity, scrap_quantity, unit, confirmation_unit,
            confirmation_no, counter, plant, exec_datetime, finish_datetime,
            posting_date, cancel_flag, reversed_flag, canceled_confirmation,
            final_confirmation, process_code, process_name, employee_id, employee_name,
            work_hours, work_hours_unit, deviation_reason, deviation_reason_desc,
            confirmation_text, object_identifier, operation_task_list_no,
            general_order_counter, entry_datetime, last_changed_date, last_changed_by,
            data_source
        ) VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s, %s,
            'SAP'
        ) ON DUPLICATE KEY UPDATE
            order_code = VALUES(order_code),
            material_code = VALUES(material_code),
            operation_activity = VALUES(operation_activity),
            work_center_code = VALUES(work_center_code),
            batch_no = COALESCE(VALUES(batch_no), batch_no),
            yield_quantity = VALUES(yield_quantity),
            scrap_quantity = VALUES(scrap_quantity),
            unit = VALUES(unit),
            confirmation_unit = VALUES(confirmation_unit),
            confirmation_no = VALUES(confirmation_no),
            counter = VALUES(counter),
            plant = VALUES(plant),
            exec_datetime = VALUES(exec_datetime),
            finish_datetime = VALUES(finish_datetime),
            posting_date = VALUES(posting_date),
            cancel_flag = VALUES(cancel_flag),
            reversed_flag = VALUES(reversed_flag),
            canceled_confirmation = VALUES(canceled_confirmation),
            final_confirmation = VALUES(final_confirmation),
            process_code = VALUES(process_code),
            process_name = COALESCE(VALUES(process_name), process_name),
            employee_id = VALUES(employee_id),
            employee_name = VALUES(employee_name),
            work_hours = VALUES(work_hours),
            work_hours_unit = VALUES(work_hours_unit),
            deviation_reason = VALUES(deviation_reason),
            deviation_reason_desc = VALUES(deviation_reason_desc),
            confirmation_text = VALUES(confirmation_text),
            object_identifier = VALUES(object_identifier),
            operation_task_list_no = VALUES(operation_task_list_no),
            general_order_counter = VALUES(general_order_counter),
            entry_datetime = VALUES(entry_datetime),
            last_changed_date = VALUES(last_changed_date),
            last_changed_by = VALUES(last_changed_by),
            data_source = 'SAP'
    """

    def _enrich_and_flush(rows, dst_cur, lookup_cur):
        if not rows:
            return 0
        # 可选顺带从本地 sap_ods_order_operation 匹配工序描述和批次号（匹配不到留空，保持报工独立）
        op_lookup = {}
        ord_pairs = list({(r["plant"], r["order_number"]) for r in rows if r.get("plant") and r.get("order_number")})
        for i in range(0, len(ord_pairs), 500):
            chunk = ord_pairs[i : i + 500]
            ph = ",".join(["(%s, %s)"] * len(chunk))
            flat = [x for p in chunk for x in p]
            lookup_cur.execute(
                f"""
                SELECT factory_no, order_no, operation_line, operation_des, batch_no, standard_text_key
                FROM sap_ods_order_operation
                WHERE (factory_no, order_no) IN ({ph})
                """,
                flat,
            )
            for op in lookup_cur.fetchall():
                op_lookup[(op["factory_no"], op["order_no"], op["operation_line"])] = (
                    _clean_sap_text(op.get("operation_des"), 150),
                    _clean_str(op.get("batch_no"), 64),
                    _clean_str(op.get("standard_text_key"), 64),
                )

        batch = []
        for r in rows:
            ord_no = _clean_str(r.get("order_number"), 64) or ""
            mat_no = _clean_str(r.get("material_number"), 100) or ""
            op_act = _clean_str(r.get("operation_activity"), 32)
            plant = _clean_str(r.get("plant"), 32)
            wc = _clean_str(r.get("work_center_code"), 64)
            rev_raw = (_clean_str(r.get("reversed"), 16) or "").upper()
            canc_raw = _clean_str(r.get("canceled_confirmation"), 32) or ""
            reversed_flag = "Y" if rev_raw == "X" else "N"
            cancel_flag = "Y" if (canc_raw and canc_raw != "00000000") else "N"

            exec_dt = (
                _parse_sap_datetime(r.get("actual_execution_date"), r.get("actual_start_time"))
                or _parse_sap_datetime(r.get("posting_date"), r.get("actual_start_time"))
                or _parse_entry_datetime(r.get("entry_date"), r.get("entry_time"))
            )
            finish_dt = _parse_sap_datetime(r.get("finish_execution"), r.get("actual_finish_time"))
            post_dt = _parse_sap_date(r.get("posting_date"))
            entry_dt = _parse_entry_datetime(r.get("entry_date"), r.get("entry_time"))
            last_chg_dt = _parse_sap_date(r.get("last_changed_date"))

            proc_name, batch_no, std_key = op_lookup.get((plant, ord_no, op_act), (None, None, None))
            proc_code = f"{plant}-{wc}-{std_key}"[:64] if (plant and wc and std_key) else op_act
            entered_by = _clean_str(r.get("entered_by"), 64)

            batch.append((
                r["id"],
                ord_no,
                mat_no,
                op_act,
                wc,
                batch_no,
                round(_parse_float_safe(r.get("output_quantity"), 0.0), 3),
                round(_parse_float_safe(r.get("scrap"), 0.0), 3),
                _clean_str(r.get("unit"), 32),
                _clean_str(r.get("confirmation_unit_measure"), 32),
                _clean_str(r.get("confirmation_number"), 64),
                _clean_str(r.get("counter"), 32),
                plant,
                exec_dt,
                finish_dt,
                post_dt,
                cancel_flag,
                reversed_flag,
                canc_raw or None,
                _clean_str(r.get("final_confirmation"), 16),
                proc_code,
                proc_name,
                entered_by,
                entered_by,
                round(_parse_float_safe(r.get("work_hours"), 0.0), 3),
                _clean_str(r.get("work_hours_unit"), 20),
                _clean_str(r.get("deviation_reason"), 64),
                _clean_sap_text(r.get("deviation_reason_description"), 255),
                _clean_sap_text(r.get("confirmation_text"), 255),
                _clean_str(r.get("object_identifier"), 64),
                _clean_str(r.get("operation_task_list_number"), 64),
                _clean_str(r.get("general_order_counter"), 32),
                entry_dt,
                last_chg_dt,
                _clean_str(r.get("last_changed_by"), 64),
            ))

        if batch:
            dst_cur.executemany(upsert_sql, batch)
            local_conn.commit()
        return len(batch)

    total_upserted = 0
    read_conn = _get_local_raw_conn()
    try:
        with local_conn.cursor() as dst_cur, local_conn.cursor(DictCursor) as lookup_cur:
            if is_full or not affected_ids:
                with read_conn.cursor(SSDictCursor) as src_cur:
                    src_cur.execute("SELECT * FROM sap_ods_order_confirmation")
                    while True:
                        rows = src_cur.fetchmany(batch_size)
                        if not rows:
                            break
                        total_upserted += _enrich_and_flush(rows, dst_cur, lookup_cur)
            else:
                with read_conn.cursor(DictCursor) as src_cur:
                    for i in range(0, len(affected_ids), 1000):
                        chunk = affected_ids[i : i + 1000]
                        ph = ",".join(["%s"] * len(chunk))
                        src_cur.execute(f"SELECT * FROM sap_ods_order_confirmation WHERE id IN ({ph})", chunk)
                        rows = src_cur.fetchall()
                        total_upserted += _enrich_and_flush(rows, dst_cur, lookup_cur)
    finally:
        read_conn.close()

    return total_upserted


def _load_status_mapping_map(local_conn, scope="ORDER"):
    """加载 sap_status_mapping 对照表，返回 {sap_status_number: dict}"""
    cur = local_conn.cursor(DictCursor)
    cur.execute(
        """
        SELECT scope, sap_status_number, sap_status_code, sap_status_desc,
               local_status_code, local_status_label, tag_type, priority, is_terminal
        FROM sap_status_mapping
        WHERE scope IN (%s, 'BOTH')
        ORDER BY CASE WHEN scope = %s THEN 0 ELSE 1 END
        """,
        (scope, scope),
    )
    mapping = {}
    for row in cur.fetchall():
        num = row["sap_status_number"]
        if num not in mapping:
            mapping[num] = row
    cur.close()
    return mapping


def _chg_rank(chg_no, chg_date, chg_time):
    """生成 SAP JCDS 状态变更记录的可比较排序元组（越大越新）"""
    digits = re.sub(r"[^0-9]", "", str(chg_no or ""))
    no_int = int(digits) if digits else 0
    return (no_int, str(chg_date or ""), str(chg_time or ""))


def _resolve_jcds_summary(status_dict, mapping_lookup):
    """
    从 JCDS 聚合字典 {status_number: {code, desc, is_active, chg_no, chg_date, chg_time, chg_user}}
    计算当前生效状态集合、按优先级映射后的主状态以及最近变更时间戳。
    注意：SAP JCDS 中 Status_Effective='X' 代表 INACT（已失效/取消），NULL/空 代表当前生效！
    """
    active_items = []
    last_date, last_time, last_user = "", "", ""
    detail_list = []

    for snum, info in sorted(status_dict.items()):
        c_date = info.get("chg_date") or ""
        c_time = info.get("chg_time") or ""
        c_user = info.get("chg_user") or ""
        if (c_date, c_time) > (last_date, last_time):
            last_date, last_time, last_user = c_date, c_time, c_user

        m = mapping_lookup.get(snum)
        prio = int(m["priority"]) if m else 0
        detail_list.append({
            "status_number": snum,
            "status": info.get("code") or (m["sap_status_code"] if m else snum),
            "desc": info.get("desc") or (m["sap_status_desc"] if m else ""),
            "is_active": bool(info.get("is_active")),
            "changed_number": info.get("chg_no") or "",
            "changed_date": c_date,
            "changed_time": c_time,
            "changed_user": c_user,
        })
        if info.get("is_active"):
            active_items.append((prio, snum, info, m))

    active_items.sort(key=lambda x: (-x[0], x[1]))
    active_nums = ",".join(x[1] for x in active_items)[:255]
    active_codes = ",".join((x[2].get("code") or x[1]) for x in active_items)[:255]
    active_descs = ",".join((x[2].get("desc") or x[2].get("code") or x[1]) for x in active_items)[:500]

    primary_code = "RELEASED"
    primary_label = "已释放"
    if active_items:
        top_prio, top_num, top_info, top_m = active_items[0]
        if top_m:
            primary_code = top_m["local_status_code"]
            primary_label = top_m["local_status_label"]
        else:
            primary_code = (top_info.get("code") or top_num)[:32]
            primary_label = (top_info.get("desc") or primary_code)[:64]
    elif detail_list:
        primary_code = "INACTIVE"
        primary_label = "无有效状态"

    return (
        active_nums,
        active_codes,
        active_descs,
        primary_code,
        primary_label,
        detail_list,
        last_date or None,
        last_time or None,
        last_user or None,
    )


def _sync_ods_order_statuses(sap_conn, local_conn, watermark_date=None, batch_size=20000):
    """
    同步 accupath_ods_production_order_status -> sap_ods_order_status（按订单聚合 JCDS 当前有效状态）。
    - 全量模式：流式拉取全部状态变更记录并在内存折叠为每张订单1行快照（91万行 -> ~8.2万行）。
    - 增量模式：按 Status_Changed_Date >= watermark_date 拉取变更，与本地已有 status_detail_json 合并后更新。
    """
    sql_select = """
        SELECT Plant, Order_Number, Object_Number, Status_Number, Status, Status_Description,
               Status_Effective, Status_Changed_Date, Status_Changed_Time,
               Status_Changed_User, Changed_Number
        FROM accupath_ods_production_order_status
    """
    params = []
    if watermark_date:
        sql_select += " WHERE Status_Changed_Date >= %s"
        params.append(watermark_date)

    order_meta = {}      # order_no -> (plant, obj_no)
    order_statuses = {}  # order_no -> {status_number: latest_info}
    raw_fetched = 0
    max_wm_date = ""

    with sap_conn.cursor(SSDictCursor) as src_cur:
        src_cur.execute(sql_select, params)
        while True:
            rows = src_cur.fetchmany(batch_size)
            if not rows:
                break
            for r in rows:
                ord_no = _clean_str(r.get("Order_Number"), 64)
                snum = _clean_str(r.get("Status_Number"), 32)
                if not ord_no or not snum:
                    continue
                raw_fetched += 1
                plant = _clean_str(r.get("Plant"), 32)
                obj_no = _clean_str(r.get("Object_Number"), 64)
                if ord_no not in order_meta:
                    order_meta[ord_no] = (plant, obj_no)
                elif plant and not order_meta[ord_no][0]:
                    order_meta[ord_no] = (plant, obj_no or order_meta[ord_no][1])

                cdate = _clean_str(r.get("Status_Changed_Date"), 32) or ""
                ctime = _clean_str(r.get("Status_Changed_Time"), 32) or ""
                cuser = _clean_str(r.get("Status_Changed_User"), 64) or ""
                cno = _clean_str(r.get("Changed_Number"), 32) or ""
                eff = (_clean_str(r.get("Status_Effective"), 16) or "").upper()
                is_active = (eff != "X")

                if len(cdate) == 8 and cdate.isdigit() and cdate != "00000000" and cdate > max_wm_date:
                    max_wm_date = cdate

                smap = order_statuses.setdefault(ord_no, {})
                prev = smap.get(snum)
                cur_rank = _chg_rank(cno, cdate, ctime)
                if prev is None or cur_rank >= prev["_rank"]:
                    smap[snum] = {
                        "_rank": cur_rank,
                        "code": _clean_str(r.get("Status"), 32) or snum,
                        "desc": _clean_str(r.get("Status_Description"), 100) or "",
                        "is_active": is_active,
                        "chg_no": cno,
                        "chg_date": cdate,
                        "chg_time": ctime,
                        "chg_user": cuser,
                    }

    if not order_statuses:
        return 0, (max_wm_date or None), set()

    # 增量模式：读取本地已有 status_detail_json 与新变更合并，防止丢失未变更的既有生效状态
    if watermark_date:
        cur = local_conn.cursor(DictCursor)
        ord_list = list(order_statuses.keys())
        for i in range(0, len(ord_list), 1000):
            chunk = ord_list[i : i + 1000]
            ph = ",".join(["%s"] * len(chunk))
            cur.execute(
                f"SELECT order_number, plant, object_number, status_detail_json FROM sap_ods_order_status WHERE order_number IN ({ph})",
                chunk,
            )
            for row in cur.fetchall():
                ono = row["order_number"]
                raw_json = row.get("status_detail_json")
                if not raw_json:
                    continue
                try:
                    prev_list = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
                except Exception:
                    continue
                smap = order_statuses.get(ono, {})
                for item in (prev_list or []):
                    sn = item.get("status_number")
                    if not sn:
                        continue
                    prev_rank = _chg_rank(item.get("changed_number"), item.get("changed_date"), item.get("changed_time"))
                    if sn not in smap or prev_rank > smap[sn]["_rank"]:
                        smap[sn] = {
                            "_rank": prev_rank,
                            "code": item.get("status") or sn,
                            "desc": item.get("desc") or "",
                            "is_active": bool(item.get("is_active")),
                            "chg_no": item.get("changed_number") or "",
                            "chg_date": item.get("changed_date") or "",
                            "chg_time": item.get("changed_time") or "",
                            "chg_user": item.get("changed_user") or "",
                        }
        cur.close()

    mapping_lookup = _load_status_mapping_map(local_conn, scope="ORDER")
    upsert_sql = """
        INSERT INTO sap_ods_order_status (
            order_number, plant, object_number, active_status_numbers,
            active_status_codes, active_status_descs, primary_status,
            primary_status_label, status_detail_json, last_changed_date,
            last_changed_time, last_changed_user
        ) VALUES (
            %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s
        ) ON DUPLICATE KEY UPDATE
            plant = VALUES(plant),
            object_number = VALUES(object_number),
            active_status_numbers = VALUES(active_status_numbers),
            active_status_codes = VALUES(active_status_codes),
            active_status_descs = VALUES(active_status_descs),
            primary_status = VALUES(primary_status),
            primary_status_label = VALUES(primary_status_label),
            status_detail_json = VALUES(status_detail_json),
            last_changed_date = VALUES(last_changed_date),
            last_changed_time = VALUES(last_changed_time),
            last_changed_user = VALUES(last_changed_user)
    """

    batch = []
    with local_conn.cursor() as dst_cur:
        for ord_no, smap in order_statuses.items():
            plant, obj_no = order_meta.get(ord_no, (None, None))
            a_nums, a_codes, a_descs, p_code, p_lbl, d_list, l_d, l_t, l_u = _resolve_jcds_summary(smap, mapping_lookup)
            batch.append((
                ord_no, plant, obj_no, a_nums, a_codes, a_descs,
                p_code, p_lbl, json.dumps(d_list, ensure_ascii=False),
                l_d, l_t, l_u,
            ))
            if len(batch) >= 3000:
                dst_cur.executemany(upsert_sql, batch)
                local_conn.commit()
                batch = []
        if batch:
            dst_cur.executemany(upsert_sql, batch)
            local_conn.commit()

    return raw_fetched, (max_wm_date or None), set(order_statuses.keys())


def _sync_ods_operation_statuses(sap_conn, local_conn, watermark_date=None, batch_size=25000):
    """
    同步 accupath_ods_operation_status -> sap_ods_operation_status（按 订单号-工序号 聚合 JCDS 当前有效状态）。
    自动跳过 Status_Number 为空的 981 条异常空记录。
    """
    sql_select = """
        SELECT Plant, Order_Number, Operation_Number, Object_Number,
               Status_Number, Status, Status_Description, Status_Effective,
               Status_Changed_Date, Status_Changed_Time, Status_Changed_User, Changed_Number
        FROM accupath_ods_operation_status
        WHERE Status_Number IS NOT NULL
    """
    params = []
    if watermark_date:
        sql_select += " AND Status_Changed_Date >= %s"
        params.append(watermark_date)

    op_meta = {}      # key(ord-op) -> (plant, ord_no, op_no, obj_no)
    op_statuses = {}  # key(ord-op) -> {status_number: latest_info}
    raw_fetched = 0
    max_wm_date = ""

    with sap_conn.cursor(SSDictCursor) as src_cur:
        src_cur.execute(sql_select, params)
        while True:
            rows = src_cur.fetchmany(batch_size)
            if not rows:
                break
            for r in rows:
                ord_no = _clean_str(r.get("Order_Number"), 64)
                op_no = _clean_str(r.get("Operation_Number"), 32)
                snum = _clean_str(r.get("Status_Number"), 32)
                if not ord_no or not op_no or not snum:
                    continue
                raw_fetched += 1
                key = f"{ord_no}-{op_no}"
                if key not in op_meta:
                    op_meta[key] = (
                        _clean_str(r.get("Plant"), 32),
                        ord_no,
                        op_no,
                        _clean_str(r.get("Object_Number"), 64),
                    )
                cdate = _clean_str(r.get("Status_Changed_Date"), 32) or ""
                ctime = _clean_str(r.get("Status_Changed_Time"), 32) or ""
                cuser = _clean_str(r.get("Status_Changed_User"), 64) or ""
                cno = _clean_str(r.get("Changed_Number"), 32) or ""
                eff = (_clean_str(r.get("Status_Effective"), 16) or "").upper()
                is_active = (eff != "X")

                if len(cdate) == 8 and cdate.isdigit() and cdate != "00000000" and cdate > max_wm_date:
                    max_wm_date = cdate

                smap = op_statuses.setdefault(key, {})
                prev = smap.get(snum)
                cur_rank = _chg_rank(cno, cdate, ctime)
                if prev is None or cur_rank >= prev["_rank"]:
                    smap[snum] = {
                        "_rank": cur_rank,
                        "code": _clean_str(r.get("Status"), 32) or snum,
                        "desc": _clean_str(r.get("Status_Description"), 100) or "",
                        "is_active": is_active,
                        "chg_no": cno,
                        "chg_date": cdate,
                        "chg_time": ctime,
                        "chg_user": cuser,
                    }

    if not op_statuses:
        return 0, (max_wm_date or None)

    if watermark_date:
        cur = local_conn.cursor(DictCursor)
        key_list = list(op_statuses.keys())
        for i in range(0, len(key_list), 1000):
            chunk = key_list[i : i + 1000]
            ph = ",".join(["%s"] * len(chunk))
            cur.execute(
                f"SELECT id, status_detail_json FROM sap_ods_operation_status WHERE id IN ({ph})",
                chunk,
            )
            for row in cur.fetchall():
                k = row["id"]
                raw_json = row.get("status_detail_json")
                if not raw_json:
                    continue
                try:
                    prev_list = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
                except Exception:
                    continue
                smap = op_statuses.get(k, {})
                for item in (prev_list or []):
                    sn = item.get("status_number")
                    if not sn:
                        continue
                    prev_rank = _chg_rank(item.get("changed_number"), item.get("changed_date"), item.get("changed_time"))
                    if sn not in smap or prev_rank > smap[sn]["_rank"]:
                        smap[sn] = {
                            "_rank": prev_rank,
                            "code": item.get("status") or sn,
                            "desc": item.get("desc") or "",
                            "is_active": bool(item.get("is_active")),
                            "chg_no": item.get("changed_number") or "",
                            "chg_date": item.get("changed_date") or "",
                            "chg_time": item.get("changed_time") or "",
                            "chg_user": item.get("changed_user") or "",
                        }
        cur.close()

    mapping_lookup = _load_status_mapping_map(local_conn, scope="OPERATION")
    upsert_sql = """
        INSERT INTO sap_ods_operation_status (
            id, plant, order_number, operation_number, object_number,
            active_status_numbers, active_status_codes, active_status_descs,
            primary_status, primary_status_label, status_detail_json,
            last_changed_date, last_changed_time, last_changed_user
        ) VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s
        ) ON DUPLICATE KEY UPDATE
            plant = VALUES(plant),
            order_number = VALUES(order_number),
            operation_number = VALUES(operation_number),
            object_number = VALUES(object_number),
            active_status_numbers = VALUES(active_status_numbers),
            active_status_codes = VALUES(active_status_codes),
            active_status_descs = VALUES(active_status_descs),
            primary_status = VALUES(primary_status),
            primary_status_label = VALUES(primary_status_label),
            status_detail_json = VALUES(status_detail_json),
            last_changed_date = VALUES(last_changed_date),
            last_changed_time = VALUES(last_changed_time),
            last_changed_user = VALUES(last_changed_user)
    """

    batch = []
    with local_conn.cursor() as dst_cur:
        for key, smap in op_statuses.items():
            plant, ord_no, op_no, obj_no = op_meta[key]
            a_nums, a_codes, a_descs, p_code, p_lbl, d_list, l_d, l_t, l_u = _resolve_jcds_summary(smap, mapping_lookup)
            batch.append((
                key, plant, ord_no, op_no, obj_no,
                a_nums, a_codes, a_descs,
                p_code, p_lbl, json.dumps(d_list, ensure_ascii=False),
                l_d, l_t, l_u,
            ))
            if len(batch) >= 3000:
                dst_cur.executemany(upsert_sql, batch)
                local_conn.commit()
                batch = []
        if batch:
            dst_cur.executemany(upsert_sql, batch)
            local_conn.commit()

    return raw_fetched, (max_wm_date or None)


def _transform_production_orders(local_conn, affected_orders=None, is_full=False):
    """
    从 sap_ods_order_operation 按订单表头字段拆出生产订单主档案，
    联合 sap_ods_order_status 写入 biz_production_order（保留原有 MANUAL 手工订单）。
    """
    cur = local_conn.cursor(DictCursor)
    base_agg_sql = """
        SELECT
            o.order_no,
            MAX(o.factory_no) AS factory_no,
            MAX(o.material_no) AS material_no,
            MAX(o.order_type) AS order_type,
            MAX(o.batch_no) AS batch_no,
            MAX(o.routing_group) AS routing_group,
            MAX(o.group_counter) AS group_counter,
            MAX(o.routing_version) AS routing_version,
            MAX(o.storage_location) AS storage_location,
            MAX(o.total_qty) AS total_qty,
            MAX(o.base_unit) AS base_unit,
            MAX(o.release_date) AS release_date,
            MIN(NULLIF(o.start_date, '00000000')) AS start_date,
            MAX(NULLIF(o.end_date, '00000000')) AS end_date,
            MAX(o.create_date) AS create_date,
            MAX(o.creator) AS creator,
            MAX(o.change_date) AS change_date,
            MAX(o.last_changed_by) AS last_changed_by,
            COUNT(*) AS op_cnt,
            GROUP_CONCAT(DISTINCT NULLIF(o.work_center, '') ORDER BY o.operation_line SEPARATOR ',') AS work_centers,
            MAX(s.primary_status) AS primary_status,
            MAX(s.active_status_codes) AS active_status_codes,
            MAX(s.active_status_descs) AS active_status_descs,
            MAX(s.last_changed_date) AS st_chg_date,
            MAX(s.last_changed_time) AS st_chg_time
        FROM sap_ods_order_operation o
        LEFT JOIN sap_ods_order_status s ON s.order_number = o.order_no
    """

    rows = []
    if is_full or not affected_orders:
        cur.execute(f"{base_agg_sql} GROUP BY o.order_no")
        rows = cur.fetchall()
    else:
        ord_list = [x for x in affected_orders if x]
        for i in range(0, len(ord_list), 800):
            chunk = ord_list[i : i + 800]
            ph = ",".join(["%s"] * len(chunk))
            cur.execute(f"{base_agg_sql} WHERE o.order_no IN ({ph}) GROUP BY o.order_no", chunk)
            rows.extend(cur.fetchall())

    upsert_sql = """
        INSERT INTO biz_production_order (
            order_code, factory_no, material_code, order_type, batch_no,
            routing_code, routing_version, storage_location, target_quantity, base_unit,
            release_date, plan_start_time, plan_end_time, sap_create_date, sap_creator,
            sap_change_date, sap_last_changed_by, operation_count, work_centers,
            status, sap_status_codes, sap_status_desc, status_updated_at, data_source
        ) VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s, 'SAP'
        ) ON DUPLICATE KEY UPDATE
            factory_no = VALUES(factory_no),
            material_code = VALUES(material_code),
            order_type = VALUES(order_type),
            batch_no = VALUES(batch_no),
            routing_code = VALUES(routing_code),
            routing_version = VALUES(routing_version),
            storage_location = VALUES(storage_location),
            target_quantity = VALUES(target_quantity),
            base_unit = VALUES(base_unit),
            release_date = VALUES(release_date),
            plan_start_time = VALUES(plan_start_time),
            plan_end_time = VALUES(plan_end_time),
            sap_create_date = VALUES(sap_create_date),
            sap_creator = VALUES(sap_creator),
            sap_change_date = VALUES(sap_change_date),
            sap_last_changed_by = VALUES(sap_last_changed_by),
            operation_count = VALUES(operation_count),
            work_centers = VALUES(work_centers),
            status = VALUES(status),
            sap_status_codes = VALUES(sap_status_codes),
            sap_status_desc = VALUES(sap_status_desc),
            status_updated_at = VALUES(status_updated_at),
            data_source = 'SAP'
    """

    def _parse_st_dt(d_str, t_str):
        t_clean = _clean_str(t_str) or ""
        if len(t_clean) == 14 and t_clean.isdigit():
            try:
                return datetime.strptime(t_clean, "%Y%m%d%H%M%S").strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                pass
        return _parse_sap_datetime(d_str, t_clean[-6:] if len(t_clean) >= 6 else None)

    def _executemany_with_deadlock_retry(conn_obj, cursor_obj, sql: str, batch_rows: list, max_retries: int = 3):
        """
        批量执行 SQL 并针对 MySQL 1213 (Deadlock) / 1205 (Lock wait timeout) 自动回滚与指数退避重试。
        """
        backoff = [0.3, 0.8, 1.5]
        for attempt in range(max_retries + 1):
            try:
                cursor_obj.executemany(sql, batch_rows)
                conn_obj.commit()
                return
            except pymysql.err.OperationalError as oe:
                err_code = oe.args[0] if oe.args else None
                if err_code in (1213, 1205) and attempt < max_retries:
                    try:
                        conn_obj.rollback()
                    except Exception:
                        pass
                    wait_s = backoff[min(attempt, len(backoff) - 1)]
                    logger.warning(f"检测到 MySQL 锁冲突(code={err_code})，第 {attempt + 1}/{max_retries} 次等待 {wait_s}s 后重试...")
                    time.sleep(wait_s)
                    continue
                raise


    # 统一按 order_no 升序排列，保证各事务加锁顺序一致，消除交叉死锁
    rows.sort(key=lambda x: str(x.get("order_no") or ""))

    batch = []
    upserted = 0
    for r in rows:
        ord_no = _clean_str(r.get("order_no"), 50)
        mat_no = _clean_str(r.get("material_no"), 100)
        if not ord_no or not mat_no:
            continue
        rg = _clean_str(r.get("routing_group"), 64)
        gc = _clean_str(r.get("group_counter"), 32)
        routing_code = f"{rg}/{gc}" if (rg and gc) else (rg or None)
        plan_start = _parse_sap_datetime(r.get("start_date")) or _parse_sap_datetime(r.get("release_date")) or _parse_sap_datetime(r.get("create_date"))
        plan_end = _parse_sap_datetime(r.get("end_date"))
        wcs = _clean_str(r.get("work_centers"), 255)
        st_code = _clean_str(r.get("primary_status"), 32) or "RELEASED"

        batch.append((
            ord_no,
            _clean_str(r.get("factory_no"), 20),
            mat_no,
            _clean_str(r.get("order_type"), 32),
            _clean_str(r.get("batch_no"), 64),
            routing_code[:100] if routing_code else None,
            _clean_str(r.get("routing_version"), 64),
            _clean_str(r.get("storage_location"), 64),
            round(_parse_float_safe(r.get("total_qty"), 0.0), 3),
            _clean_str(r.get("base_unit"), 32),
            _parse_sap_date(r.get("release_date")),
            plan_start,
            plan_end,
            _parse_sap_date(r.get("create_date")),
            _clean_str(r.get("creator"), 64),
            _parse_sap_date(r.get("change_date")),
            _clean_str(r.get("last_changed_by"), 64),
            int(r.get("op_cnt") or 0),
            wcs,
            st_code,
            _clean_str(r.get("active_status_codes"), 255),
            _clean_str(r.get("active_status_descs"), 500),
            _parse_st_dt(r.get("st_chg_date"), r.get("st_chg_time")),
        ))
        if len(batch) >= 500:
            _executemany_with_deadlock_retry(local_conn, cur, upsert_sql, batch)
            upserted += len(batch)
            batch = []

    if batch:
        _executemany_with_deadlock_retry(local_conn, cur, upsert_sql, batch)
        upserted += len(batch)

    cur.close()
    return upserted



# ==============================================================================
# 四、本地二次加工引擎（物料档案 / 工序档案 / 工艺路线 / BOM档案）
# ==============================================================================

def _transform_materials(local_conn, affected_ids=None, is_full=False):
    """由 sap_ods_material_main 清洗入库 base_material 与 base_material_group"""
    cur = local_conn.cursor(DictCursor)
    if is_full or not affected_ids:
        cur.execute("SELECT * FROM sap_ods_material_main")
        rows = cur.fetchall()
    else:
        rows = []
        for i in range(0, len(affected_ids), 1000):
            chunk = affected_ids[i : i + 1000]
            ph = ",".join(["%s"] * len(chunk))
            cur.execute(f"SELECT * FROM sap_ods_material_main WHERE id IN ({ph})", chunk)
            rows.extend(cur.fetchall())

    # 按 (factory_no, material_code) 去重（清洗全角空格后防同键冲突，取最新 etl_time）
    dedup = {}
    groups = {}
    for r in rows:
        fac = _clean_str(r.get("factory_no"), 20)
        mat = _clean_str(r.get("material_no"), 50)
        if not fac or not mat:
            continue
        key = (fac, mat)
        prev = dedup.get(key)
        if prev is None or str(r.get("etl_time") or "") >= str(prev.get("etl_time") or ""):
            dedup[key] = r

        grp = _clean_str(r.get("material_group"), 50)
        grp_des = _clean_str(r.get("material_group_des"), 150)
        if grp:
            groups[grp] = grp_des or grp

    mat_sql = """
        INSERT INTO base_material (
            factory_no, material_code, material_desc, dimension,
            material_group_code, material_group_desc, material_type,
            plant_status, base_uom, purchase_type, special_purchase_type,
            serial_number_profile, valid_from, sap_change_date,
            time_unit, min_shelf_life, total_shelf_life,
            inspection_required, is_deleted_in_sap, safety_stock,
            sap_id, sap_etl_time, data_source
        ) VALUES (
            %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s, 'SAP'
        ) ON DUPLICATE KEY UPDATE
            material_desc = VALUES(material_desc),
            dimension = VALUES(dimension),
            material_group_code = VALUES(material_group_code),
            material_group_desc = VALUES(material_group_desc),
            material_type = VALUES(material_type),
            plant_status = VALUES(plant_status),
            base_uom = VALUES(base_uom),
            purchase_type = VALUES(purchase_type),
            special_purchase_type = VALUES(special_purchase_type),
            serial_number_profile = VALUES(serial_number_profile),
            valid_from = VALUES(valid_from),
            sap_change_date = VALUES(sap_change_date),
            time_unit = VALUES(time_unit),
            min_shelf_life = VALUES(min_shelf_life),
            total_shelf_life = VALUES(total_shelf_life),
            inspection_required = VALUES(inspection_required),
            is_deleted_in_sap = VALUES(is_deleted_in_sap),
            safety_stock = VALUES(safety_stock),
            sap_id = VALUES(sap_id),
            sap_etl_time = VALUES(sap_etl_time),
            data_source = 'SAP'
    """

    mat_batch = []
    for (fac, mat), r in dedup.items():
        desc = _clean_str(r.get("material_des"), 255) or mat
        uom = _clean_str(r.get("base_unit"), 20) or "PCS"
        insp_req = 1 if (_clean_str(r.get("if_inspection")) or "").upper() == "X" else 0
        del_flag = 1 if (_clean_str(r.get("mark_del_material")) or "").upper() == "X" else 0
        safety = round(float(r["safety_stock"]), 2) if r.get("safety_stock") is not None else None
        mat_batch.append((
            fac, mat, desc, _clean_str(r.get("dimension"), 150),
            _clean_str(r.get("material_group"), 50),
            _clean_str(r.get("material_group_des"), 150),
            _clean_str(r.get("material_type"), 50),
            _clean_str(r.get("material_status"), 50),
            uom,
            _clean_str(r.get("purchase_type"), 20),
            _clean_str(r.get("special_purchase_type"), 20),
            _clean_str(r.get("serial_number"), 50),
            _parse_sap_date(r.get("create_date")),
            _parse_sap_date(r.get("change_date")),
            _clean_str(r.get("time_unit"), 20),
            r.get("min_shelf_life"),
            r.get("total_shelf_life"),
            insp_req,
            del_flag,
            safety,
            _clean_str(r.get("id"), 128),
            _fmt_dt(r.get("etl_time")),
        ))

    upserted = 0
    for i in range(0, len(mat_batch), 3000):
        cur.executemany(mat_sql, mat_batch[i : i + 3000])
        local_conn.commit()
        upserted += len(mat_batch[i : i + 3000])

    if groups:
        grp_sql = """
            INSERT INTO base_material_group (group_code, sap_group_code, group_name, data_source)
            VALUES (%s, %s, %s, 'SAP')
            ON DUPLICATE KEY UPDATE
                group_name = VALUES(group_name),
                data_source = 'SAP'
        """
        grp_batch = [(k, k, v) for k, v in groups.items()]
        cur.executemany(grp_sql, grp_batch)
        local_conn.commit()

    cur.close()
    return upserted


def _sync_sap_work_orders(local_conn):
    """
    自动将处于可执行/在制状态的 SAP 生产订单（RELEASED / MATERIAL_ISSUED / IN_PROGRESS / PARTIAL_DLV）
    下尚未完工确认的工序（工序状态非 CONFIRMED / TECO / SETTLED / DELETED）拆解同步为 biz_work_order 待派工任务。
    规则：
    1. 保留手工导入派工单（data_source='MANUAL'）与人工已派发状态（ASSIGNED/DISPATCHED 不被覆写为 PENDING）。
    2. 已完工确认的工序或已关闭的 SAP 订单，自动将既有 SAP 派工单标记为 COMPLETED，移出待派工列表。
    返回：(新增/更新待派工条数, 自动完工关闭条数)
    """
    cur = local_conn.cursor(DictCursor)

    # 1. 构建标准工序快速查找映射，用于绑定 base_process.process_code（从而联动岗位技能矩阵）
    cur.execute("""
        SELECT process_code, factory_no, work_center_code, standard_text_key, process_name
        FROM base_process
    """)
    proc_exact = {}
    proc_fallback = {}
    for p in cur.fetchall():
        f = _clean_str(p.get("factory_no")) or ""
        wc = _clean_str(p.get("work_center_code")) or ""
        stk = _clean_str(p.get("standard_text_key")) or ""
        pn = _clean_sap_text(p.get("process_name")) or ""
        pc = p["process_code"]
        if f and pn:
            proc_exact[(f, wc, stk, pn)] = pc
            proc_fallback.setdefault((f, wc, pn), pc)

    # 2. 查询所有处于开放执行状态的 SAP 订单及其全部工序 + 工序状态
    cur.execute("""
        SELECT
            po.order_code,
            po.factory_no,
            po.status AS order_status,
            op.operation_line,
            op.work_center,
            op.work_center_des,
            op.standard_text_key,
            op.operation_des,
            op.operation_qty,
            op.unit,
            st.primary_status AS op_primary_status,
            st.active_status_codes AS op_active_codes
        FROM biz_production_order po
        INNER JOIN sap_ods_order_operation op
            ON op.order_no = po.order_code
        LEFT JOIN sap_ods_operation_status st
            ON st.order_number = op.order_no AND st.operation_number = op.operation_line
        WHERE po.data_source = 'SAP'
          AND po.status IN ('RELEASED', 'MATERIAL_ISSUED', 'IN_PROGRESS', 'PARTIAL_DLV')
    """)
    rows = cur.fetchall()

    closed_op_statuses = {"CONFIRMED", "TECO", "SETTLED", "DELETED"}
    pending_batch = []
    completed_wo_codes = []

    for r in rows:
        ord_no = _clean_str(r.get("order_code"), 50)
        op_line = _clean_str(r.get("operation_line"), 32)
        if not ord_no or not op_line:
            continue
        wo_code = f"WO-{ord_no}-{op_line}"[:50]
        op_st = _clean_str(r.get("op_primary_status"), 32) or "RELEASED"
        op_codes = _clean_str(r.get("op_active_codes"), 255) or ""

        if op_st in closed_op_statuses:
            completed_wo_codes.append((op_st, op_codes, wo_code))
            continue

        fac = _clean_str(r.get("factory_no"), 20) or ""
        wc = _clean_str(r.get("work_center"), 64) or ""
        wc_des = _clean_sap_text(r.get("work_center_des"), 150)
        stk = _clean_str(r.get("standard_text_key"), 64) or ""
        op_des = _clean_sap_text(r.get("operation_des"), 255) or f"工序{op_line}"

        matched_pc = proc_exact.get((fac, wc, stk, op_des)) or proc_fallback.get((fac, wc, op_des))

        pending_batch.append((
            wo_code,
            ord_no,
            fac or None,
            op_line,
            wc or None,
            wc_des,
            matched_pc,
            op_des,
            round(_parse_float_safe(r.get("operation_qty"), 0.0), 3),
            _clean_str(r.get("unit"), 32),
            1,
            "PENDING",
            op_st,
            op_codes,
        ))

    upsert_sql = """
        INSERT INTO biz_work_order (
            work_order_code, order_code, factory_no, operation_line,
            work_center_code, work_center_name, process_code, operation_desc,
            operation_qty, unit, required_count, status,
            sap_op_status, sap_op_status_codes, data_source
        ) VALUES (
            %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, 'SAP'
        ) ON DUPLICATE KEY UPDATE
            factory_no = VALUES(factory_no),
            operation_line = VALUES(operation_line),
            work_center_code = VALUES(work_center_code),
            work_center_name = VALUES(work_center_name),
            process_code = COALESCE(VALUES(process_code), process_code),
            operation_desc = VALUES(operation_desc),
            operation_qty = VALUES(operation_qty),
            unit = VALUES(unit),
            status = IF(status IN ('ASSIGNED', 'DISPATCHED'), status, 'PENDING'),
            sap_op_status = VALUES(sap_op_status),
            sap_op_status_codes = VALUES(sap_op_status_codes),
            data_source = 'SAP'
    """

    upserted = 0
    for i in range(0, len(pending_batch), 2000):
        chunk = pending_batch[i : i + 2000]
        cur.executemany(upsert_sql, chunk)
        local_conn.commit()
        upserted += len(chunk)

    # 3. 同一开放订单下已完工确认的工序 -> 若本地已有 SAP 派工单则标记 COMPLETED
    closed_cnt = 0
    if completed_wo_codes:
        upd_op_sql = """
            UPDATE biz_work_order
            SET status = 'COMPLETED', sap_op_status = %s, sap_op_status_codes = %s
            WHERE work_order_code = %s AND data_source = 'SAP' AND status != 'COMPLETED'
        """
        for i in range(0, len(completed_wo_codes), 1000):
            chunk = completed_wo_codes[i : i + 1000]
            cur.executemany(upd_op_sql, chunk)
            closed_cnt += cur.rowcount
            local_conn.commit()

    # 4. 父订单已关闭/完工/删除的既有 SAP 待派工单 -> 自动标记 COMPLETED
    cur.execute("""
        UPDATE biz_work_order wo
        INNER JOIN biz_production_order po ON po.order_code = wo.order_code
        SET wo.status = 'COMPLETED'
        WHERE wo.data_source = 'SAP'
          AND wo.status IN ('PENDING', 'UNASSIGNED')
          AND po.status NOT IN ('RELEASED', 'MATERIAL_ISSUED', 'IN_PROGRESS', 'PARTIAL_DLV')
    """)
    closed_cnt += cur.rowcount
    local_conn.commit()

    cur.close()
    return upserted, closed_cnt


def _make_process_code(fac, wc, stk, op_des, multi_des_keys, used_codes):
    """生成长度 <= 50 且确定性唯一的标准工序编码"""
    wc_clean = wc or "NA"
    stk_clean = stk or "NA"
    need_hash = (fac, wc, stk) in multi_des_keys or not stk
    if not need_hash:
        candidate = f"{fac}-{wc_clean}-{stk_clean}"
    else:
        h4 = hashlib.md5(f"{fac}|{wc_clean}|{stk_clean}|{op_des}".encode("utf-8")).hexdigest()[:4].upper()
        candidate = f"{fac}-{wc_clean}-{stk_clean}-{h4}"

    if len(candidate) > 50:
        h6 = hashlib.md5(f"{fac}|{wc_clean}|{stk_clean}|{op_des}".encode("utf-8")).hexdigest()[:6].upper()
        candidate = f"{fac}-{wc_clean[:16]}-{stk_clean[:16]}-{h6}"[:50]

    # 防极端碰撞
    if candidate in used_codes:
        h6 = hashlib.md5(f"{fac}|{wc_clean}|{stk_clean}|{op_des}".encode("utf-8")).hexdigest()[:6].upper()
        candidate = f"{candidate[:43]}-{h6}"
    used_codes.add(candidate)
    return candidate


def _transform_processes(local_conn):
    """
    由 sap_ods_order_operation 聚合生成标准工序档案 base_process（约600条）。
    自动清洗 SAPscript 富文本标记（如 <H>...</>），保留人工维护的 required_skills 与 bound_bom_code 不被覆盖。
    返回映射表 {(factory_no, work_center, standard_text_key, cleaned_operation_des): process_code}
    """
    cur = local_conn.cursor(DictCursor)
    cur.execute("""
        SELECT
            TRIM(factory_no) AS factory_no,
            COALESCE(TRIM(work_center), '') AS work_center,
            MAX(TRIM(work_center_des)) AS work_center_des,
            COALESCE(TRIM(standard_text_key), '') AS standard_text_key,
            TRIM(operation_des) AS operation_des,
            MAX(TRIM(control_key)) AS control_key,
            MAX(TRIM(unit)) AS unit,
            SUM(CASE WHEN standard_time > 0 THEN standard_time ELSE 0 END) AS sum_nonzero_min,
            SUM(CASE WHEN standard_time > 0 THEN 1 ELSE 0 END) AS cnt_nonzero_min,
            SUM(COALESCE(standard_time, 0)) AS sum_all_min,
            COUNT(*) AS cnt_all
        FROM sap_ods_order_operation
        WHERE COALESCE(order_type, '') != 'MP06'
          AND factory_no IS NOT NULL AND TRIM(factory_no) != ''
          AND operation_des IS NOT NULL AND TRIM(operation_des) != ''
        GROUP BY TRIM(factory_no), COALESCE(TRIM(work_center), ''), COALESCE(TRIM(standard_text_key), ''), TRIM(operation_des)
    """)
    raw_rows = cur.fetchall()

    # 清洗 SAPscript 标记后二次归并（避免 <H>支撑丝点胶</> 与 支撑丝点胶 被拆成两条）
    merged_agg = {}
    for r in raw_rows:
        fac = (_clean_str(r["factory_no"], 20) or "")
        wc = (_clean_str(r["work_center"], 64) or "")
        stk = (_clean_str(r["standard_text_key"], 64) or "")
        op_des = _clean_sap_text(r["operation_des"], 150)
        if not fac or not op_des:
            continue
        mkey = (fac, wc, stk, op_des)
        if mkey not in merged_agg:
            merged_agg[mkey] = {
                "factory_no": fac,
                "work_center": wc,
                "work_center_des": _clean_sap_text(r.get("work_center_des"), 150),
                "standard_text_key": stk,
                "operation_des": op_des,
                "control_key": _clean_str(r.get("control_key"), 32),
                "unit": _clean_str(r.get("unit"), 32),
                "sum_nonzero": float(r["sum_nonzero_min"] or 0),
                "cnt_nonzero": int(r["cnt_nonzero_min"] or 0),
                "sum_all": float(r["sum_all_min"] or 0),
                "cnt_all": int(r["cnt_all"] or 0),
            }
        else:
            acc = merged_agg[mkey]
            acc["sum_nonzero"] += float(r["sum_nonzero_min"] or 0)
            acc["cnt_nonzero"] += int(r["cnt_nonzero_min"] or 0)
            acc["sum_all"] += float(r["sum_all_min"] or 0)
            acc["cnt_all"] += int(r["cnt_all"] or 0)
            if not acc["work_center_des"]:
                acc["work_center_des"] = _clean_sap_text(r.get("work_center_des"), 150)
            if not acc["control_key"]:
                acc["control_key"] = _clean_str(r.get("control_key"), 32)
            if not acc["unit"]:
                acc["unit"] = _clean_str(r.get("unit"), 32)

    agg_rows = [merged_agg[k] for k in sorted(merged_agg.keys())]

    # 判定哪些 (factory, work_center, standard_text_key) 存在多条不同描述（一号多义）
    des_count = defaultdict(set)
    for r in agg_rows:
        des_count[(r["factory_no"], r["work_center"], r["standard_text_key"])].add(r["operation_des"])
    multi_des_keys = {k for k, v in des_count.items() if len(v) > 1}

    # 读取已有手工记录的 process_code 避免极偶然冲突
    cur.execute("SELECT process_code FROM base_process WHERE data_source != 'SAP'")
    used_codes = {row["process_code"] for row in cur.fetchall()}

    proc_map = {}
    batch = []
    for r in agg_rows:
        fac = r["factory_no"]
        wc = r["work_center"]
        stk = r["standard_text_key"]
        op_des = r["operation_des"]
        pcode = _make_process_code(fac, wc, stk, op_des, multi_des_keys, used_codes)
        proc_map[(fac, wc, stk, op_des)] = pcode

        if r["cnt_nonzero"] > 0:
            std_min = r["sum_nonzero"] / r["cnt_nonzero"]
        elif r["cnt_all"] > 0:
            std_min = r["sum_all"] / r["cnt_all"]
        else:
            std_min = 0.0
        std_min_val = round(float(std_min), 4)
        std_sec_val = int(round(std_min_val * 60))
        skills_json = json.dumps([op_des], ensure_ascii=False)

        batch.append((
            pcode,
            fac,
            wc or None,
            r["work_center_des"],
            stk or None,
            op_des,
            r["control_key"],
            r["unit"],
            skills_json,
            std_min_val,
            std_sec_val,
        ))

    if batch:
        sql = """
            INSERT INTO base_process (
                process_code, factory_no, work_center_code, work_center_name,
                standard_text_key, process_name, control_key, unit,
                required_skills, standard_time_min, standard_time_sec, data_source
            ) VALUES (
                %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, 'SAP'
            ) ON DUPLICATE KEY UPDATE
                factory_no = VALUES(factory_no),
                work_center_code = VALUES(work_center_code),
                work_center_name = VALUES(work_center_name),
                standard_text_key = VALUES(standard_text_key),
                process_name = VALUES(process_name),
                control_key = VALUES(control_key),
                unit = VALUES(unit),
                standard_time_min = VALUES(standard_time_min),
                standard_time_sec = VALUES(standard_time_sec),
                data_source = 'SAP'
        """
        cur.executemany(sql, batch)
        local_conn.commit()

    cur.close()
    return len(batch), proc_map


def _transform_routings(local_conn, proc_map, affected_pairs=None, is_full=False):
    """
    由 sap_ods_order_operation 按 (factory_no, material_no) 选取最新标准生产订单（优先 MP01、剔除 MP06），
    提炼写入 base_routing 主表与 base_routing_detail 工序顺序及精确工时明细表。
    """
    cur = local_conn.cursor(DictCursor)

    # 1. 找到每个 (factory_no, material_no) 的基准最新订单
    if is_full or not affected_pairs:
        cur.execute("""
            SELECT factory_no, material_no, order_no, routing_group, group_counter, routing_version
            FROM (
                SELECT
                    TRIM(factory_no) AS factory_no,
                    TRIM(material_no) AS material_no,
                    TRIM(order_no) AS order_no,
                    MAX(COALESCE(TRIM(routing_group), '')) AS routing_group,
                    MAX(TRIM(group_counter)) AS group_counter,
                    MAX(TRIM(routing_version)) AS routing_version,
                    ROW_NUMBER() OVER (
                        PARTITION BY TRIM(factory_no), TRIM(material_no)
                        ORDER BY
                            CASE WHEN MAX(order_type) = 'MP01' THEN 0 ELSE 1 END ASC,
                            MAX(COALESCE(create_date, '')) DESC,
                            TRIM(order_no) DESC
                    ) AS rn
                FROM sap_ods_order_operation
                WHERE COALESCE(order_type, '') != 'MP06'
                  AND factory_no IS NOT NULL AND TRIM(factory_no) != ''
                  AND material_no IS NOT NULL AND TRIM(material_no) != ''
                  AND operation_des IS NOT NULL AND TRIM(operation_des) != ''
                GROUP BY TRIM(factory_no), TRIM(material_no), TRIM(order_no)
            ) t
            WHERE rn = 1
        """)
        best_orders = cur.fetchall()
    else:
        best_orders = []
        pair_list = list(affected_pairs)
        for i in range(0, len(pair_list), 300):
            chunk = pair_list[i : i + 300]
            tuples_ph = ",".join(["(%s, %s)"] * len(chunk))
            flat_params = [x for p in chunk for x in p]
            cur.execute(
                f"""
                SELECT factory_no, material_no, order_no, routing_group, group_counter, routing_version
                FROM (
                    SELECT
                        factory_no,
                        material_no,
                        order_no,
                        MAX(COALESCE(routing_group, '')) AS routing_group,
                        MAX(group_counter) AS group_counter,
                        MAX(routing_version) AS routing_version,
                        ROW_NUMBER() OVER (
                            PARTITION BY factory_no, material_no
                            ORDER BY
                                CASE WHEN MAX(order_type) = 'MP01' THEN 0 ELSE 1 END ASC,
                                MAX(COALESCE(create_date, '')) DESC,
                                order_no DESC
                        ) AS rn
                    FROM sap_ods_order_operation
                    WHERE COALESCE(order_type, '') != 'MP06'
                      AND operation_des IS NOT NULL AND operation_des != ''
                      AND (factory_no, material_no) IN ({tuples_ph})
                    GROUP BY factory_no, material_no, order_no
                ) t
                WHERE rn = 1
                """,
                flat_params,
            )
            best_orders.extend(cur.fetchall())

    if not best_orders:
        cur.close()
        return 0

    # 2. 获取这些基准订单对应的全部工序行
    order_meta = {}
    routing_codes = []
    routing_headers = []
    for r in best_orders:
        fac = _clean_str(r["factory_no"], 20)
        mat = _clean_str(r["material_no"], 50)
        ord_no = _clean_str(r["order_no"], 64)
        if not fac or not mat or not ord_no:
            continue
        rcode = f"{fac}-{mat}"[:80]
        sap_rc = _clean_str(r.get("routing_group"), 64) or ""
        gc = _clean_str(r.get("group_counter"), 32)
        ver = _clean_str(r.get("routing_version"), 32) or (gc or "V1.0")
        order_meta[(fac, ord_no)] = (rcode, fac, mat)
        routing_codes.append(rcode)
        routing_headers.append((
            rcode, sap_rc, mat, fac, f"{mat} 工艺路线", gc, ver, ord_no
        ))

    # 清理受影响 routing_code 的旧 SAP 路线头与明细
    for i in range(0, len(routing_codes), 1000):
        chunk = routing_codes[i : i + 1000]
        ph = ",".join(["%s"] * len(chunk))
        cur.execute(f"DELETE FROM base_routing_detail WHERE routing_code IN ({ph})", chunk)
        cur.execute(f"DELETE FROM base_routing WHERE routing_code IN ({ph}) AND data_source = 'SAP'", chunk)
    local_conn.commit()

    # 写入 base_routing 主表
    rt_sql = """
        INSERT INTO base_routing (
            routing_code, sap_routing_code, material_code, factory_no,
            routing_name, group_counter, version, source_order_no, is_active, data_source
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1, 'SAP')
        ON DUPLICATE KEY UPDATE
            factory_no = VALUES(factory_no),
            routing_name = VALUES(routing_name),
            group_counter = VALUES(group_counter),
            version = VALUES(version),
            source_order_no = VALUES(source_order_no),
            is_active = 1,
            data_source = 'SAP'
    """
    for i in range(0, len(routing_headers), 3000):
        cur.executemany(rt_sql, routing_headers[i : i + 3000])
        local_conn.commit()

    # 拉取选中基准订单的全部工序明细并写入 base_routing_detail
    detail_batch = []
    selected_keys = list(order_meta.keys())
    for i in range(0, len(selected_keys), 500):
        chunk = selected_keys[i : i + 500]
        tuples_ph = ",".join(["(%s, %s)"] * len(chunk))
        flat_params = [x for p in chunk for x in p]
        cur.execute(
            f"""
            SELECT factory_no, order_no, operation_line, work_center, work_center_des,
                   standard_text_key, operation_des, standard_time, unit, control_key
            FROM sap_ods_order_operation
            WHERE (factory_no, order_no) IN ({tuples_ph})
              AND operation_des IS NOT NULL AND operation_des != ''
            ORDER BY factory_no, order_no, operation_line ASC
            """,
            flat_params,
        )
        for op in cur.fetchall():
            fac = _clean_str(op["factory_no"], 20)
            ord_no = _clean_str(op["order_no"], 64)
            meta = order_meta.get((fac, ord_no))
            if not meta:
                continue
            rcode, _, mat = meta
            wc = (_clean_str(op.get("work_center"), 64) or "")
            stk = (_clean_str(op.get("standard_text_key"), 64) or "")
            op_des = (_clean_sap_text(op.get("operation_des"), 150) or "")
            pcode = proc_map.get((fac, wc, stk, op_des))
            if not pcode:
                continue
            op_line = _clean_str(op.get("operation_line"), 32) or "0010"
            step_seq = _parse_step_seq(op_line)
            std_min = round(float(op.get("standard_time") or 0.0), 4)
            std_sec = int(round(std_min * 60))
            detail_batch.append((
                rcode, fac, mat, step_seq, op_line, pcode,
                stk or None, op_des, wc or None,
                _clean_str(op.get("work_center_des"), 150),
                std_min, std_sec,
                _clean_str(op.get("unit"), 32),
                _clean_str(op.get("control_key"), 32),
            ))

    if detail_batch:
        rtd_sql = """
            INSERT INTO base_routing_detail (
                routing_code, factory_no, material_code, step_seq, operation_line,
                process_code, sap_operation_code, operation_desc, work_center_code,
                work_center_name, standard_time_min, standard_time_sec, unit, control_key
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        for i in range(0, len(detail_batch), 4000):
            cur.executemany(rtd_sql, detail_batch[i : i + 4000])
            local_conn.commit()

    cur.close()
    return len(routing_headers)


def _transform_boms(local_conn, affected_pairs=None, is_full=False):
    """
    由 sap_ods_order_operation + sap_ods_order_component 联合提炼 BOM 档案（base_bom）：
    1. 按 (factory_no, parent_material_no) 取最新一张有效标准生产订单（优先 MP01，剔除 MP06 返工单与 Total_Qty<=0，且存在有效组件）
    2. 智能识别整单结案打标的 Deletion_Indicator='X'，仅剔除未结案订单内被单独手工删除的行
    3. 折算单件用量 Required_Qty / Total_Qty（保留 6 位小数）
    4. 识别同工序同组件行的替代料组 alt_group，保留备选替代料（is_alternative=1）与虚拟件标识（is_phantom=1）
    """
    cur = local_conn.cursor(DictCursor)

    # 1. 高速索引扫描：获取所有存在有效组件的 (factory_no, order_no) 集合
    cur.execute("""
        SELECT DISTINCT factory_no, order_no
        FROM sap_ods_order_component
        WHERE factory_no IS NOT NULL AND order_no IS NOT NULL
          AND material_no IS NOT NULL AND material_no != ''
    """)
    orders_with_comp = {(r["factory_no"], r["order_no"]) for r in cur.fetchall()}
    if not orders_with_comp:
        cur.close()
        return 0

    # 2. 扫描订单头聚合，在内存中 O(N) 精准挑选每个 (factory_no, material_no) 最新有组件的标准订单
    order_candidates = []
    if is_full or not affected_pairs:
        cur.execute("""
            SELECT factory_no, material_no, order_no,
                   MAX(COALESCE(order_type, '')) AS order_type,
                   MAX(COALESCE(create_date, '')) AS create_date,
                   MAX(total_qty) AS total_qty
            FROM sap_ods_order_operation
            WHERE COALESCE(order_type, '') != 'MP06'
              AND total_qty > 0
              AND factory_no IS NOT NULL AND factory_no != ''
              AND material_no IS NOT NULL AND material_no != ''
            GROUP BY factory_no, material_no, order_no
        """)
        order_candidates = cur.fetchall()
    else:
        pair_list = list(affected_pairs)
        for i in range(0, len(pair_list), 300):
            chunk = pair_list[i : i + 300]
            tuples_ph = ",".join(["(%s, %s)"] * len(chunk))
            flat_params = [x for p in chunk for x in p]
            cur.execute(
                f"""
                SELECT factory_no, material_no, order_no,
                       MAX(COALESCE(order_type, '')) AS order_type,
                       MAX(COALESCE(create_date, '')) AS create_date,
                       MAX(total_qty) AS total_qty
                FROM sap_ods_order_operation
                WHERE COALESCE(order_type, '') != 'MP06'
                  AND total_qty > 0
                  AND (factory_no, material_no) IN ({tuples_ph})
                GROUP BY factory_no, material_no, order_no
                """,
                flat_params,
            )
            order_candidates.extend(cur.fetchall())

    # 每个 (factory_no, material_no) 选出排序最优且存在于 orders_with_comp 的订单
    best_by_pair = {}
    for r in order_candidates:
        fac = _clean_str(r["factory_no"], 20)
        prod = _clean_str(r["material_no"], 50)
        ord_no = _clean_str(r["order_no"], 64)
        qty = float(r.get("total_qty") or 0)
        if not fac or not prod or not ord_no or qty <= 0:
            continue
        if (fac, ord_no) not in orders_with_comp:
            continue
        # 希望 MP01 优先，create_date 更大优先，order_no 更大优先
        score = (1 if r.get("order_type") == "MP01" else 0, r.get("create_date") or "", ord_no)
        pkey = (fac, prod)
        prev = best_by_pair.get(pkey)
        if prev is None or score > prev[0]:
            best_by_pair[pkey] = (score, ord_no, qty)

    if not best_by_pair:
        cur.close()
        return 0

    order_info = {}
    target_pairs = []
    for (fac, prod), (_, ord_no, qty) in best_by_pair.items():
        order_info[(fac, ord_no)] = (prod, qty)
        target_pairs.append((fac, prod))

    # 3. 利用联合索引 (factory_no, order_no) IN (...) 极速批量拉取选中订单组件
    comps_by_order = defaultdict(list)
    selected_keys = list(order_info.keys())
    for i in range(0, len(selected_keys), 500):
        chunk = selected_keys[i : i + 500]
        tuples_ph = ",".join(["(%s, %s)"] * len(chunk))
        flat_params = [x for p in chunk for x in p]
        cur.execute(
            f"""
            SELECT factory_no, order_no, operation, component_line, material_no,
                   required_qty, unit, storage_location,
                   phantom_item_indicator, backflushing_indicator,
                   deletion_indicator, final_delivery_indicator
            FROM sap_ods_order_component
            WHERE (factory_no, order_no) IN ({tuples_ph})
              AND material_no IS NOT NULL AND material_no != ''
            """,
            flat_params,
        )
        for row in cur.fetchall():
            k = (_clean_str(row["factory_no"], 20), _clean_str(row["order_no"], 64))
            comps_by_order[k].append(row)

    # 逐单执行清洗、关单判断、替代组识别与单件用量折算
    bom_batch = []
    for (fac, ord_no), (prod, total_qty) in order_info.items():
        rows = comps_by_order.get((fac, ord_no), [])
        if not rows:
            continue

        # 排除父子同料的自引用行（偶发返工混入防护）
        rows = [r for r in rows if _clean_str(r.get("material_no"), 50) != prod]
        if not rows:
            continue

        # 智能判断 Deletion_Indicator='X'：整单全为 X 表示订单结案关闭，全部保留；
        # 仅当同单内存在未删行时，才剔除单独打标 X 且未完成发货的手工删除行
        all_marked_del = all((_clean_str(r.get("deletion_indicator")) or "").upper() == "X" for r in rows)
        if not all_marked_del:
            filtered = [
                r for r in rows
                if not (
                    (_clean_str(r.get("deletion_indicator")) or "").upper() == "X"
                    and (_clean_str(r.get("final_delivery_indicator")) or "").upper() != "X"
                )
            ]
            if filtered:
                rows = filtered

        # 先按 (operation, component_line, component_code) 合并重复预留项
        merged = {}
        line_materials = defaultdict(set)
        for r in rows:
            op_line = (_clean_str(r.get("operation"), 32) or "")
            comp_line = (_clean_str(r.get("component_line"), 32) or "")
            comp_code = _clean_str(r.get("material_no"), 50)
            if not comp_code:
                continue
            line_materials[(op_line, comp_line)].add(comp_code)
            mkey = (op_line, comp_line, comp_code)
            req_qty = float(r.get("required_qty") or 0.0)
            is_ph = 1 if (_clean_str(r.get("phantom_item_indicator")) or "").upper() == "X" else 0
            is_bf = 1 if (_clean_str(r.get("backflushing_indicator")) or "").upper() == "X" else 0
            if mkey not in merged:
                merged[mkey] = {
                    "req_qty": req_qty,
                    "unit": _clean_str(r.get("unit"), 32),
                    "storage_location": _clean_str(r.get("storage_location"), 64),
                    "is_phantom": is_ph,
                    "is_backflush": is_bf,
                }
            else:
                merged[mkey]["req_qty"] += req_qty
                merged[mkey]["is_phantom"] = max(merged[mkey]["is_phantom"], is_ph)
                merged[mkey]["is_backflush"] = max(merged[mkey]["is_backflush"], is_bf)

        for (op_line, comp_line, comp_code), info in merged.items():
            same_line_cnt = len(line_materials[(op_line, comp_line)])
            alt_group = None
            is_alt = 0
            if comp_line and same_line_cnt >= 2:
                alt_group = f"{op_line or '0000'}-{comp_line}"[:50]
                if info["req_qty"] <= 0:
                    is_alt = 1
            unit_qty = Decimal(str(round(info["req_qty"] / total_qty, 6)))
            bom_code = (op_line or "0010")[:50]

            bom_batch.append((
                fac,
                bom_code,
                prod,
                op_line,
                comp_line,
                comp_code,
                unit_qty,
                info["unit"],
                alt_group,
                is_alt,
                info["is_phantom"],
                info["is_backflush"],
                info["storage_location"],
                ord_no,
            ))

    # 清理受影响 (factory_no, product_code) 的旧 SAP BOM 行，再批量写入新行
    if is_full:
        cur.execute("DELETE FROM base_bom WHERE data_source = 'SAP'")
        local_conn.commit()
    else:
        for i in range(0, len(target_pairs), 500):
            chunk = target_pairs[i : i + 500]
            tuples_ph = ",".join(["(%s, %s)"] * len(chunk))
            flat_params = [x for p in chunk for x in p]
            cur.execute(f"DELETE FROM base_bom WHERE data_source = 'SAP' AND (factory_no, product_code) IN ({tuples_ph})", flat_params)
        local_conn.commit()

    if bom_batch:
        bom_sql = """
            INSERT INTO base_bom (
                factory_no, bom_code, product_code, operation_line, component_line,
                component_code, quantity, unit, alt_group, is_alternative,
                is_phantom, is_backflush, storage_location, source_order_no, data_source
            ) VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, 'SAP'
            ) ON DUPLICATE KEY UPDATE
                bom_code = VALUES(bom_code),
                quantity = VALUES(quantity),
                unit = VALUES(unit),
                alt_group = VALUES(alt_group),
                is_alternative = VALUES(is_alternative),
                is_phantom = VALUES(is_phantom),
                is_backflush = VALUES(is_backflush),
                storage_location = VALUES(storage_location),
                source_order_no = VALUES(source_order_no),
                data_source = 'SAP'
        """
        for i in range(0, len(bom_batch), 4000):
            cur.executemany(bom_sql, bom_batch[i : i + 4000])
            local_conn.commit()

    cur.close()
    return len(bom_batch)


# ==============================================================================
# 五、总控同步编排与审计日志
# ==============================================================================

def sync_from_sap(mode="incremental", trigger_type="MANUAL", custom_config=None):
    """
    执行 SAP 中台同步 + 二次加工流水线。
    mode:
      - 'incremental': 增量同步（首次无水位线时自动转为全量初始化）
      - 'full': 强制全量拉取 + 全量二次加工重算
    """
    if not _sync_lock.acquire(blocking=False):
        if trigger_type == "SCHEDULED":
            logger.info("进程内已有 SAP 同步任务执行中，本次定时触发自动跳过")
            return {"status": "SKIPPED", "reason": "当前进程已有 SAP 同步任务正在执行中"}
        raise RuntimeError("当前已有 SAP 同步任务正在执行中，请稍后再试")

    ensure_sap_sync_tables_and_columns()
    t0 = time.time()
    started_at = datetime.now()
    db = SessionLocal()
    log_id = None
    sap_conn = None
    local_conn = None
    dist_lock_conn = None
    dist_lock_acquired = False

    try:
        # MySQL 跨进程分布式互斥锁（防止双进程/多实例/手工与定时撞车导致 1213 死锁）
        try:
            dist_lock_conn = _get_local_raw_conn()
            with dist_lock_conn.cursor() as lcur:
                lcur.execute("SELECT GET_LOCK('human_agent_sap_sync_lock', 0)")
                got = lcur.fetchone()
                dist_lock_acquired = bool(got and got[0] == 1)
        except Exception as le:
            logger.warning(f"获取 MySQL 分布式锁异常（降级为进程锁继续）: {le}")
            dist_lock_acquired = True

        if not dist_lock_acquired:
            if trigger_type == "SCHEDULED":
                logger.info("检测到另一进程正在执行 SAP 同步（MySQL GET_LOCK 占用），本次定时任务自动跳过")
                return {"status": "SKIPPED", "reason": "另一进程正在执行 SAP 同步"}
            raise RuntimeError("当前已有另一进程/实例正在执行 SAP 同步任务，请稍后再试")
        cfg = get_sap_config_dict(db)
        if custom_config:
            cfg.update({k: v for k, v in custom_config.items() if v is not None})

        doc_start = cfg.get("SAP_SYNC_DOC_START_DATE", "20260101") or "20260101"

        # 首次无水位线时自动执行全量初始化
        has_watermarks = bool(cfg.get("SAP_MAT_LAST_ETL_TIME") and cfg.get("SAP_OP_LAST_ETL_TIME"))
        is_full = (mode or "incremental").lower() == "full" or not has_watermarks
        actual_mode = "FULL" if is_full else "INCREMENTAL"

        log_row = SapSyncLog(
            trigger_type=trigger_type,
            sync_mode=actual_mode,
            status="RUNNING",
            started_at=started_at,
        )
        db.add(log_row)
        db.commit()
        log_id = log_row.id

        # 计算水位线（回退 10 分钟重叠窗口，防止中台 ETL 事务提交延迟漏数）
        def _watermark(key):
            if is_full:
                return None
            raw = cfg.get(key)
            if not raw:
                return None
            try:
                dt = datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S")
                return (dt - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                return None

        mat_wm = _watermark("SAP_MAT_LAST_ETL_TIME")
        op_wm = _watermark("SAP_OP_LAST_ETL_TIME")
        comp_wm = _watermark("SAP_COMP_LAST_ETL_TIME")

        # 报工确认水位（按 YYYYMMDD 回退 2 天重叠窗口，捕获新增及冲销更改记录；若首次无水位自动全量拉取报工表）
        conf_wm_date = None
        if not is_full and cfg.get("SAP_CONF_LAST_WATERMARK_DATE"):
            raw_cd = str(cfg.get("SAP_CONF_LAST_WATERMARK_DATE")).strip()
            if len(raw_cd) == 8 and raw_cd.isdigit():
                try:
                    dt_cd = datetime.strptime(raw_cd, "%Y%m%d") - timedelta(days=2)
                    conf_wm_date = max(dt_cd.strftime("%Y%m%d"), doc_start)
                except Exception:
                    conf_wm_date = None
        conf_is_full = is_full or (conf_wm_date is None)

        # 订单状态 / 工序状态水位（按 Status_Changed_Date 回退 2 天；首次无水位时自动全量拉取状态表）
        def _date_watermark(key):
            if is_full:
                return None
            raw = str(cfg.get(key) or "").strip()
            if len(raw) == 8 and raw.isdigit():
                try:
                    return (datetime.strptime(raw, "%Y%m%d") - timedelta(days=2)).strftime("%Y%m%d")
                except Exception:
                    return None
            return None

        ord_st_wm = _date_watermark("SAP_ORD_ST_LAST_WATERMARK_DATE")
        op_st_wm = _date_watermark("SAP_OP_ST_LAST_WATERMARK_DATE")
        ord_st_is_full = is_full or (ord_st_wm is None)
        op_st_is_full = is_full or (op_st_wm is None)

        sap_conn = _get_sap_readonly_conn(cfg)
        local_conn = _get_local_raw_conn()

        logger.info(f"开始 SAP 中台同步 [mode={actual_mode}, trigger={trigger_type}, doc_start={doc_start}]")

        # 1. 拉取 ODS 物料表
        mat_fetched, mat_max_etl, affected_mat_ids = _sync_ods_materials(
            sap_conn, local_conn, watermark_dt=mat_wm
        )
        logger.info(f"ODS 物料同步完成: 拉取 {mat_fetched} 条")

        # 2. 拉取 ODS 生产订单工序表（2026起）
        op_fetched, op_max_etl, affected_pairs, cross_year_orders = _sync_ods_operations(
            sap_conn, local_conn, doc_start_date=doc_start, watermark_dt=op_wm
        )
        logger.info(f"ODS 订单工序同步完成: 拉取 {op_fetched} 条 (跨年开工单 {len(cross_year_orders)} 张)")

        # 3. 拉取 ODS 生产订单组件表（2026起 + 跨年开工单）
        comp_fetched, comp_max_etl, affected_comp_orders = _sync_ods_components(
            sap_conn,
            local_conn,
            doc_start_date=doc_start,
            watermark_dt=comp_wm,
            cross_year_orders=cross_year_orders,
        )
        logger.info(f"ODS 订单组件同步完成: 拉取 {comp_fetched} 条")

        # 4. 拉取 ODS 工单报工确认表（2026起）
        conf_fetched, conf_max_date, affected_conf_ids = _sync_ods_confirmations(
            sap_conn,
            local_conn,
            doc_start_date=doc_start,
            watermark_date=conf_wm_date,
        )
        logger.info(f"ODS 工单报工确认同步完成: 拉取 {conf_fetched} 条 (水位 {conf_max_date})")

        # 5. 拉取 ODS 生产订单状态表（聚合为订单级当前有效状态快照）
        ord_st_fetched, ord_st_max_date, affected_status_orders = _sync_ods_order_statuses(
            sap_conn,
            local_conn,
            watermark_date=ord_st_wm,
        )
        logger.info(f"ODS 生产订单状态同步完成: 拉取变更 {ord_st_fetched} 条 (覆盖 {len(affected_status_orders)} 单, 水位 {ord_st_max_date})")

        # 6. 拉取 ODS 生产订单工序状态表（聚合为工序级当前有效状态快照）
        op_st_fetched, op_st_max_date = _sync_ods_operation_statuses(
            sap_conn,
            local_conn,
            watermark_date=op_st_wm,
        )
        logger.info(f"ODS 订单工序状态同步完成: 拉取变更 {op_st_fetched} 条 (水位 {op_st_max_date})")

        # 释放只读中台连接，后续全部在本地库完成二次加工
        sap_conn.close()
        sap_conn = None

        # 如果增量仅变更了组件表，反查对应的 (factory_no, parent_material_no) 并入受影响集合
        if not is_full and affected_comp_orders:
            cur = local_conn.cursor(DictCursor)
            ord_list = list(affected_comp_orders)
            for i in range(0, len(ord_list), 500):
                chunk = ord_list[i : i + 500]
                tuples_ph = ",".join(["(%s, %s)"] * len(chunk))
                flat = [x for p in chunk for x in p]
                cur.execute(
                    f"SELECT DISTINCT factory_no AS f, material_no AS m FROM sap_ods_order_operation WHERE (factory_no, order_no) IN ({tuples_ph})",
                    flat,
                )
                for row in cur.fetchall():
                    if row["f"] and row["m"]:
                        affected_pairs.add((row["f"], row["m"]))
            cur.close()

        # 4. 本地二次加工
        mat_upserted = 0
        if is_full or affected_mat_ids:
            mat_upserted = _transform_materials(local_conn, affected_ids=affected_mat_ids, is_full=is_full)
            logger.info(f"二次加工 物料档案完成: {mat_upserted} 条")

        process_generated = 0
        routing_generated = 0
        bom_generated = 0

        if is_full or op_fetched > 0 or comp_fetched > 0:
            process_generated, proc_map = _transform_processes(local_conn)
            logger.info(f"二次加工 标准工序完成: {process_generated} 条")
            routing_generated = _transform_routings(
                local_conn, proc_map, affected_pairs=affected_pairs, is_full=is_full
            )
            logger.info(f"二次加工 工艺路线完成: {routing_generated} 条")
            bom_generated = _transform_boms(
                local_conn, affected_pairs=affected_pairs, is_full=is_full
            )
            logger.info(f"二次加工 BOM档案完成: {bom_generated} 条")

        conf_upserted = 0
        if conf_is_full or affected_conf_ids:
            conf_upserted = _transform_confirmations(
                local_conn, affected_ids=affected_conf_ids, is_full=conf_is_full
            )
            logger.info(f"清洗入库 工单报工确认档案完成: {conf_upserted} 条")

        # 拆出生产订单主档案（联合订单状态表；首次无 SAP 订单或全量状态同步时自动全量拆出）
        cur_chk = local_conn.cursor(DictCursor)
        cur_chk.execute("SELECT COUNT(*) AS cnt FROM biz_production_order WHERE data_source = 'SAP'")
        sap_po_existing = int(cur_chk.fetchone()["cnt"] or 0)
        affected_po_orders = set(affected_status_orders)
        if not is_full and not ord_st_is_full and sap_po_existing > 0 and op_fetched > 0 and op_wm:
            cur_chk.execute("SELECT DISTINCT order_no FROM sap_ods_order_operation WHERE etl_time >= %s", (op_wm,))
            for r in cur_chk.fetchall():
                if r.get("order_no"):
                    affected_po_orders.add(r["order_no"])
        cur_chk.close()

        po_is_full = is_full or ord_st_is_full or (sap_po_existing == 0)
        order_generated = 0
        if po_is_full or affected_po_orders:
            order_generated = _transform_production_orders(
                local_conn, affected_orders=affected_po_orders, is_full=po_is_full
            )
            logger.info(f"拆出生产订单主档案完成: {order_generated} 张")

        # 自动同步开放 SAP 订单的未完工工序至派工任务表 biz_work_order
        wo_upserted, wo_closed = _sync_sap_work_orders(local_conn)
        logger.info(f"同步 SAP 待派工任务单完成: 活跃工序 {wo_upserted} 条, 自动完工关闭 {wo_closed} 条")

        duration = round(time.time() - t0, 2)
        finished_at = datetime.now()

        # 查询本地档案最新总量用于看板汇报
        cur = local_conn.cursor(DictCursor)
        cur.execute("SELECT COUNT(*) AS cnt FROM base_material")
        total_mat_local = int(cur.fetchone()["cnt"])
        cur.execute("SELECT COUNT(*) AS cnt FROM base_process")
        total_proc_local = int(cur.fetchone()["cnt"])
        cur.execute("SELECT COUNT(*) AS cnt FROM base_routing")
        total_routing_local = int(cur.fetchone()["cnt"])
        cur.execute("SELECT COUNT(*) AS cnt FROM base_bom")
        total_bom_local = int(cur.fetchone()["cnt"])
        cur.execute("SELECT COUNT(*) AS cnt FROM biz_production_order")
        total_po_local = int(cur.fetchone()["cnt"])
        cur.execute("SELECT COUNT(*) AS cnt FROM biz_production_confirmation")
        total_conf_local = int(cur.fetchone()["cnt"])
        cur.close()

        report = {
            "status": "SUCCESS",
            "mode": actual_mode,
            "trigger_type": trigger_type,
            "sync_time": finished_at.strftime("%Y-%m-%d %H:%M:%S"),
            "duration_sec": duration,
            "mat_fetched": mat_fetched,
            "mat_upserted": mat_upserted,
            "op_fetched": op_fetched,
            "comp_fetched": comp_fetched,
            "conf_fetched": conf_fetched,
            "conf_upserted": conf_upserted,
            "order_status_fetched": ord_st_fetched,
            "op_status_fetched": op_st_fetched,
            "order_generated": order_generated,
            "process_generated": process_generated,
            "routing_generated": routing_generated,
            "bom_generated": bom_generated,
            "local_totals": {
                "materials": total_mat_local,
                "processes": total_proc_local,
                "routings": total_routing_local,
                "boms": total_bom_local,
                "orders": total_po_local,
                "confirmations": total_conf_local,
            },
        }

        cfg_updates = {
            "SAP_LAST_SYNC_TIME": report["sync_time"],
            "SAP_LAST_SYNC_STATUS": "SUCCESS",
            "SAP_LAST_SYNC_REPORT": json.dumps(report, ensure_ascii=False),
        }
        if mat_max_etl:
            cfg_updates["SAP_MAT_LAST_ETL_TIME"] = mat_max_etl.strftime("%Y-%m-%d %H:%M:%S")
        if op_max_etl:
            cfg_updates["SAP_OP_LAST_ETL_TIME"] = op_max_etl.strftime("%Y-%m-%d %H:%M:%S")
        if comp_max_etl:
            cfg_updates["SAP_COMP_LAST_ETL_TIME"] = comp_max_etl.strftime("%Y-%m-%d %H:%M:%S")
        if conf_max_date:
            cfg_updates["SAP_CONF_LAST_WATERMARK_DATE"] = conf_max_date
        if ord_st_max_date:
            cfg_updates["SAP_ORD_ST_LAST_WATERMARK_DATE"] = ord_st_max_date
        if op_st_max_date:
            cfg_updates["SAP_OP_ST_LAST_WATERMARK_DATE"] = op_st_max_date
        set_sap_config_dict(db, cfg_updates)

        log_row = db.query(SapSyncLog).filter(SapSyncLog.id == log_id).first()
        if log_row:
            log_row.status = "SUCCESS"
            log_row.mat_fetched = mat_fetched
            log_row.mat_upserted = mat_upserted
            log_row.op_fetched = op_fetched
            log_row.comp_fetched = comp_fetched
            log_row.conf_fetched = conf_fetched
            log_row.conf_upserted = conf_upserted
            log_row.order_status_fetched = ord_st_fetched
            log_row.op_status_fetched = op_st_fetched
            log_row.order_generated = order_generated
            log_row.process_generated = process_generated
            log_row.routing_generated = routing_generated
            log_row.bom_generated = bom_generated
            log_row.duration_sec = duration
            log_row.finished_at = finished_at
            db.commit()

        logger.info(f"SAP 中台同步与二次加工完成: {report}")
        return report

    except Exception as e:
        duration = round(time.time() - t0, 2)
        err_msg = str(e)
        logger.error(f"SAP 中台同步异常: {err_msg}", exc_info=True)
        finished_at = datetime.now()
        report = {
            "status": "FAILED",
            "error": err_msg,
            "sync_time": finished_at.strftime("%Y-%m-%d %H:%M:%S"),
            "duration_sec": duration,
        }
        try:
            db.rollback()
            if log_id:
                log_row = db.query(SapSyncLog).filter(SapSyncLog.id == log_id).first()
                if log_row:
                    log_row.status = "FAILED"
                    log_row.error_message = err_msg[:4000]
                    log_row.duration_sec = duration
                    log_row.finished_at = finished_at
            set_sap_config_dict(
                db,
                {
                    "SAP_LAST_SYNC_TIME": report["sync_time"],
                    "SAP_LAST_SYNC_STATUS": "FAILED",
                    "SAP_LAST_SYNC_REPORT": json.dumps(report, ensure_ascii=False),
                },
            )
            db.commit()
        except Exception:
            pass
        raise e
    finally:
        if sap_conn:
            try:
                sap_conn.close()
            except Exception:
                pass
        if local_conn:
            try:
                local_conn.close()
            except Exception:
                pass
        if dist_lock_conn:
            try:
                if dist_lock_acquired:
                    with dist_lock_conn.cursor() as lcur:
                        lcur.execute("SELECT RELEASE_LOCK('human_agent_sap_sync_lock')")
                dist_lock_conn.close()
            except Exception:
                pass
        db.close()
        _sync_lock.release()


# ==============================================================================
# 六、分时段定时调度器（上午6-12点每1小时，12点后每3小时）
# ==============================================================================

def scheduled_sap_sync_job():
    logger.info("触发 SAP 中台定时增量同步任务...")
    try:
        sync_from_sap(mode="incremental", trigger_type="SCHEDULED")
    except Exception as e:
        logger.error(f"SAP 定时同步任务失败: {e}")


def init_sap_scheduler():
    """初始化并启动 SAP 中台分时段定时同步调度器"""
    if sap_scheduler.running:
        return

    ensure_sap_sync_tables_and_columns()
    db = SessionLocal()
    try:
        cfg = get_sap_config_dict(db)
        enabled = str(cfg.get("SAP_SYNC_ENABLED", "true")).lower() == "true"

        trigger = CronTrigger(
            hour=SAP_CRON_HOURS,
            minute="0",
            second="0",
            timezone="Asia/Shanghai",
        )
        sap_scheduler.add_job(
            scheduled_sap_sync_job,
            trigger=trigger,
            id="sap_sync_job",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        sap_scheduler.start()
        if not enabled:
            sap_scheduler.pause_job("sap_sync_job")
            logger.info("SAP 定时同步调度器已就绪 (状态: 已暂停)")
        else:
            logger.info(f"SAP 定时同步调度器已启动 ({SAP_CRON_DESC})")
    except Exception as e:
        logger.error(f"初始化 SAP 调度器异常: {e}")
    finally:
        db.close()


def update_sap_scheduler_enabled(enabled: bool):
    if not sap_scheduler.running:
        init_sap_scheduler()
    job = sap_scheduler.get_job("sap_sync_job")
    if job:
        if enabled:
            sap_scheduler.resume_job("sap_sync_job")
            logger.info("SAP 定时同步调度器已恢复运行")
        else:
            sap_scheduler.pause_job("sap_sync_job")
            logger.info("SAP 定时同步调度器已暂停")


def get_sap_scheduler_status():
    job = sap_scheduler.get_job("sap_sync_job") if sap_scheduler.running else None
    next_run = job.next_run_time.strftime("%Y-%m-%d %H:%M:%S") if (job and job.next_run_time) else None
    is_running = bool(sap_scheduler.running and job is not None and job.next_run_time is not None)
    return {
        "scheduler_running": is_running,
        "next_run_time": next_run,
        "cron_expression": f"0 {SAP_CRON_HOURS} * * *",
        "schedule_desc": SAP_CRON_DESC,
        "is_syncing_now": _sync_lock.locked(),
    }
