"""
盖雅 (Gaia Workforce) 排班/请假/出差/加班明细同步与批量加班提报服务
对接接口：
  1. GET  /api/common/accesstoken
  2. POST /api/Microport/GetAttendanceDetail
  3. POST /api/Microport/overtime/submit
设计要点：
  - 固化保存微创/脉通标准公司与组织代码字典（1000 / BTYL / FW / PTCI / CMSH / MTJX）；
  - 代码中零硬编码密钥（从 sys_config / 环境变量读取，首次初始化支持从本地 gitignore 密钥文件导入入库）；
  - AccessToken 按 (base_url, app_id, company_code) 内存缓存 25 分钟，遇 0001 自动刷新重试；
  - GetAttendanceDetail 自动按 <=31 天切片分页拉取，与 APHR 同步的打卡时间 (actual_punch_in/out) 无损幂等融合，
    严格遵守四层防死锁防线（进程锁 + MySQL GET_LOCK + 主键升序 500 行分批 + 1213/1205 退避重试）；
  - 批量上传加班记录落库留痕（保存盖雅 FormNo 审批单号），成功后自动回查盖雅刷新对应员工当期加班明细。
"""
import json
import logging
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date as dt_date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pymysql
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import inspect, text

from app.core.database import SessionLocal, engine
from app.models.master_data import BaseEmployee
from app.models.production import BizEmployeeAttendance, BizGaiaOvertimeSubmission
from app.models.system import SysConfig
from app.services.aphr_service import _parse_shift_window

logger = logging.getLogger(__name__)

# 微创/脉通标准公司与组织代码字典（以盖雅组织架构维护为准，持久化存入 sys_config）
DEFAULT_GAIA_COMPANY_DICT = [
    {"code": "1000", "name": "微创医疗", "level": "GROUP", "is_root": True, "remark": "微创集团根节点"},
    {"code": "MTJX", "name": "浙江脉通智造科技（集团）有限公司", "level": "COMPANY", "is_root": False, "remark": "脉通智造主体"},
    {"code": "BTYL", "name": "百通医疗科技（嘉兴）有限公司", "level": "COMPANY", "is_root": False, "remark": "百通医疗主体"},
    {"code": "FW", "name": "上海发微医用材料有限公司", "level": "COMPANY", "is_root": False, "remark": "发微医用主体"},
    {"code": "PTCI", "name": "Precision Tube & Catheter Inc.", "level": "COMPANY", "is_root": False, "remark": "PTCI 主体"},
    {"code": "CMSH", "name": "创脉医疗科技（上海）有限公司", "level": "COMPANY", "is_root": False, "remark": "创脉医疗主体"},
]

DEFAULT_GAIA_CONFIGS = {
    "GAIA_BASE_URL": os.getenv("GAIA_BASE_URL", "https://microportoatest.gaiaworkforce.com"),
    "GAIA_APP_ID": os.getenv("GAIA_APP_ID", ""),
    "GAIA_APP_SECRET": os.getenv("GAIA_APP_SECRET", ""),
    "GAIA_COMPANY_CODE": os.getenv("GAIA_COMPANY_CODE", "1000"),
    "GAIA_SYNC_UNIT_CODES": os.getenv("GAIA_SYNC_UNIT_CODES", "MTJX,BTYL"),
    "GAIA_SYNC_ENABLED": "false",
    "GAIA_SYNC_LOOKBACK_DAYS": "7",
    "GAIA_SYNC_FUTURE_DAYS": "3",
    "GAIA_OT_ELIGIBLE_LEVELS": "G-1,G-2,G-3,G-4,G-5,G-6,G1",
    "GAIA_OT_ALLOW_EMP_IDS": "",
    "GAIA_OT_DENY_EMP_IDS": "",
    "GAIA_OT_MIN_HOURS": "0.25",
    "GAIA_OT_IMPORT_MIN_DATE": "",
    "GAIA_COMPANY_DICT": json.dumps(DEFAULT_GAIA_COMPANY_DICT, ensure_ascii=False),
    "GAIA_LAST_SYNC_TIME": "",
    "GAIA_LAST_SYNC_STATUS": "PENDING",
    "GAIA_LAST_SYNC_REPORT": "{}",
}

GAIA_SCHEDULE_DESC = (
    "早班前 07:35 | 白班中 12:15、17:45 | 晚间加班收敛 21:15 | 凌晨回刷 01:20 (近7天+未来3天排班)"
)

GAIA_CRON_SPECS = [
    ("gaia_detail_morning", {"hour": "7", "minute": "35"}, 3, 2),
    ("gaia_detail_noon", {"hour": "12", "minute": "15"}, 2, 2),
    ("gaia_detail_afternoon", {"hour": "17", "minute": "45"}, 2, 2),
    ("gaia_detail_evening", {"hour": "21", "minute": "15"}, 2, 2),
    ("gaia_detail_midnight", {"hour": "1", "minute": "20"}, 7, 3),
]

_token_cache_lock = threading.Lock()
_token_cache: Dict[Tuple[str, str, str], Tuple[str, float]] = {}
TOKEN_TTL_SECONDS = 25 * 60  # 官方建议 25 分钟刷新一次（有效期 30 分钟）

_gaia_sync_lock = threading.Lock()
gaia_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
_ssl_ctx = ssl.create_default_context()


def ensure_gaia_tables_and_columns():
    """幂等建表与扩列：补充 biz_employee_attendance 盖雅假勤/加班字段并创建 biz_gaia_overtime_submission"""
    try:
        BizGaiaOvertimeSubmission.__table__.create(bind=engine, checkfirst=True)
        insp = inspect(engine)
        if "biz_employee_attendance" in insp.get_table_names():
            cols = {c["name"]: c for c in insp.get_columns("biz_employee_attendance")}
            alter_stmts = []
            # 扩宽 shift_code 以容纳如 JX05-21:00-05:00-晚班 等长班次名
            sc_col = cols.get("shift_code")
            if sc_col and getattr(sc_col.get("type"), "length", 100) and sc_col["type"].length < 100:
                alter_stmts.append("MODIFY COLUMN shift_code VARCHAR(100) NULL")
            new_col_defs = [
                ("gaia_org_name", "VARCHAR(150) NULL COMMENT '盖雅组织名称'"),
                ("gaia_shift_name", "VARCHAR(100) NULL COMMENT '盖雅排班班次名称'"),
                ("gaia_leave_hours", "DECIMAL(10,2) DEFAULT 0 COMMENT '盖雅请假折算小时数'"),
                ("gaia_overtime_hours", "DECIMAL(10,2) DEFAULT 0 COMMENT '盖雅加班单合计小时数'"),
                ("gaia_overtime_status", "VARCHAR(32) NULL COMMENT '盖雅加班单状态'"),
                ("leaves_json", "JSON NULL COMMENT '盖雅请假单列表'"),
                ("trips_json", "JSON NULL COMMENT '盖雅出差外出单列表'"),
                ("overtimes_json", "JSON NULL COMMENT '盖雅加班单列表'"),
                ("gaia_sync_time", "DATETIME NULL COMMENT '盖雅明细最后同步时间'"),
            ]
            for cname, cdef in new_col_defs:
                if cname not in cols:
                    alter_stmts.append(f"ADD COLUMN {cname} {cdef}")
            if alter_stmts:
                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE biz_employee_attendance {', '.join(alter_stmts)}"))
                logger.info(f"已升级 biz_employee_attendance 盖雅扩展字段: {len(alter_stmts)} 项")
        if "base_employee" in insp.get_table_names():
            emp_cols = {c["name"] for c in insp.get_columns("base_employee")}
            if "job_level" not in emp_cols:
                with engine.begin() as conn:
                    conn.execute(text("ALTER TABLE base_employee ADD COLUMN job_level VARCHAR(32) NULL COMMENT 'APHR职级'"))
                    conn.execute(text("CREATE INDEX idx_base_emp_job_level ON base_employee (job_level)"))
                logger.info("已为 base_employee 补建 job_level 职级字段")
    except Exception as e:
        logger.error(f"初始化盖雅表结构异常: {e}")

    # 幂等初始化配置与公司代码字典至 sys_config
    _bootstrap_gaia_configs_if_needed()


def _parse_local_secret_file() -> dict:
    """若本地存在未纳入版本控制的 盖雅接口/测试库密钥.txt，仅在数据库尚未配置密钥时自动导入一次"""
    res = {}
    try:
        project_root = Path(__file__).resolve().parents[3]
        secret_file = project_root / "盖雅接口" / "测试库密钥.txt"
        if not secret_file.exists():
            return res
        content = secret_file.read_text(encoding="utf-8", errors="ignore")
        m_id = re.search(r'key="appId"\s+value="([^"]+)"', content, re.I)
        m_sec = re.search(r'key="secret"\s+value="([^"]+)"', content, re.I)
        m_url = re.search(r"(https?://[^\s\"'<>]+)", content, re.I)
        if m_id:
            res["GAIA_APP_ID"] = m_id.group(1).strip()
        if m_sec:
            res["GAIA_APP_SECRET"] = m_sec.group(1).strip()
        if m_url:
            res["GAIA_BASE_URL"] = m_url.group(1).strip().rstrip("/")
    except Exception:
        pass
    return res


def _bootstrap_gaia_configs_if_needed():
    db = SessionLocal()
    try:
        existing = {
            r.config_key: r.config_value
            for r in db.query(SysConfig).filter(SysConfig.config_key.like("GAIA_%")).all()
        }
        file_vals = _parse_local_secret_file()
        to_seed = {}
        if "GAIA_COMPANY_DICT" not in existing or not existing.get("GAIA_COMPANY_DICT"):
            to_seed["GAIA_COMPANY_DICT"] = json.dumps(DEFAULT_GAIA_COMPANY_DICT, ensure_ascii=False)
        if "GAIA_COMPANY_CODE" not in existing:
            to_seed["GAIA_COMPANY_CODE"] = DEFAULT_GAIA_CONFIGS["GAIA_COMPANY_CODE"]
        if "GAIA_SYNC_UNIT_CODES" not in existing:
            to_seed["GAIA_SYNC_UNIT_CODES"] = DEFAULT_GAIA_CONFIGS["GAIA_SYNC_UNIT_CODES"]
        if not existing.get("GAIA_BASE_URL"):
            to_seed["GAIA_BASE_URL"] = file_vals.get("GAIA_BASE_URL") or DEFAULT_GAIA_CONFIGS["GAIA_BASE_URL"]
        if not existing.get("GAIA_APP_ID") and file_vals.get("GAIA_APP_ID"):
            to_seed["GAIA_APP_ID"] = file_vals["GAIA_APP_ID"]
        if not existing.get("GAIA_APP_SECRET") and file_vals.get("GAIA_APP_SECRET"):
            to_seed["GAIA_APP_SECRET"] = file_vals["GAIA_APP_SECRET"]
        if to_seed:
            set_gaia_config_dict(db, to_seed)
    except Exception as e:
        logger.warning(f"初始化盖雅默认配置提示: {e}")
    finally:
        db.close()


def get_gaia_config_dict(db, mask_secret: bool = False) -> dict:
    res = DEFAULT_GAIA_CONFIGS.copy()
    rows = db.query(SysConfig).filter(SysConfig.config_key.like("GAIA_%")).all()
    for r in rows:
        if r.config_value is not None:
            res[r.config_key] = r.config_value

    try:
        company_dict = json.loads(res.get("GAIA_COMPANY_DICT") or "[]")
        if not isinstance(company_dict, list) or not company_dict:
            company_dict = DEFAULT_GAIA_COMPANY_DICT
    except Exception:
        company_dict = DEFAULT_GAIA_COMPANY_DICT
    res["company_dict"] = company_dict

    has_secret = bool((res.get("GAIA_APP_SECRET") or "").strip())
    res["GAIA_APP_SECRET_SET"] = has_secret
    if mask_secret and has_secret:
        res["GAIA_APP_SECRET"] = "********"
    return res


def set_gaia_config_dict(db, payload: dict):
    changed_auth = False
    for k, v in payload.items():
        if k == "company_dict" and isinstance(v, list):
            k = "GAIA_COMPANY_DICT"
            v = json.dumps(v, ensure_ascii=False)
        if not str(k).startswith("GAIA_"):
            continue
        if k == "GAIA_APP_SECRET" and (v is None or str(v).strip() in ("", "********")):
            continue
        if k in ("GAIA_BASE_URL", "GAIA_APP_ID", "GAIA_APP_SECRET", "GAIA_COMPANY_CODE"):
            changed_auth = True
        val_str = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v).strip()
        if isinstance(v, bool):
            val_str = "true" if v else "false"
        if k == "GAIA_BASE_URL":
            val_str = val_str.rstrip("/")
        row = db.query(SysConfig).filter(SysConfig.config_key == k).first()
        if row:
            row.config_value = val_str
        else:
            db.add(SysConfig(config_key=k, config_value=val_str, description=f"盖雅(Gaia)对接配置 - {k}"))
    db.commit()
    if changed_auth:
        clear_gaia_token_cache()


def clear_gaia_token_cache():
    with _token_cache_lock:
        _token_cache.clear()


def get_gaia_access_token(
    base_url: str,
    app_id: str,
    secret: str,
    company_code: str = "1000",
    force_refresh: bool = False,
) -> str:
    """获取盖雅 AccessToken（25 分钟内存缓存，避免每次请求重复鉴权）"""
    clean_url = (base_url or "").strip().rstrip("/")
    aid = (app_id or "").strip()
    sec = (secret or "").strip()
    cc = (company_code or "1000").strip()
    if not clean_url or not aid or not sec or not cc:
        raise ValueError("盖雅接口地址、AppId、密钥 (Secret) 与公司代码 (companyCode) 均不能为空")

    cache_key = (clean_url, aid, cc)
    now_ts = time.time()
    if not force_refresh:
        with _token_cache_lock:
            cached = _token_cache.get(cache_key)
            if cached and cached[1] > now_ts:
                return cached[0]

    qs = urllib.parse.urlencode({"appId": aid, "secret": sec, "companyCode": cc})
    url = f"{clean_url}/api/common/accesstoken?{qs}"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=15, context=_ssl_ctx) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as he:
        err_txt = he.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"盖雅 Token 接口 HTTP {he.code}: {err_txt[:200]}")
    except Exception as e:
        raise RuntimeError(f"无法连接盖雅服务 ({clean_url}): {str(e)}")

    if not isinstance(body, dict) or not body.get("result"):
        err_code = body.get("errorCode", "") if isinstance(body, dict) else ""
        err_msg = body.get("errorMsg", "鉴权失败") if isinstance(body, dict) else str(body)
        raise RuntimeError(f"盖雅鉴权失败 [{err_code}]: {err_msg}")

    token = (body.get("data") or {}).get("accessToken") or body.get("accessToken")
    if not token:
        raise RuntimeError("盖雅 Token 接口未返回有效 accessToken")

    with _token_cache_lock:
        _token_cache[cache_key] = (str(token), now_ts + TOKEN_TTL_SECONDS)
    return str(token)


def test_gaia_connection(
    base_url: str = None,
    app_id: str = None,
    secret: str = None,
    company_code: str = None,
    test_all_companies: bool = False,
) -> dict:
    """测试盖雅接口连通性与公司代码鉴权有效性"""
    db = SessionLocal()
    try:
        cfg = get_gaia_config_dict(db, mask_secret=False)
        b_url = (base_url or cfg.get("GAIA_BASE_URL") or "").strip().rstrip("/")
        a_id = (app_id or cfg.get("GAIA_APP_ID") or "").strip()
        sec = secret if (secret and secret != "********") else (cfg.get("GAIA_APP_SECRET") or "").strip()
        c_code = (company_code or cfg.get("GAIA_COMPANY_CODE") or "1000").strip()
        comp_dict = cfg.get("company_dict") or DEFAULT_GAIA_COMPANY_DICT

        t0 = time.time()
        token = get_gaia_access_token(b_url, a_id, sec, c_code, force_refresh=True)
        latency_ms = int((time.time() - t0) * 1000)

        company_results = []
        if test_all_companies:
            for item in comp_dict:
                code = item.get("code")
                if not code:
                    continue
                try:
                    t_c = time.time()
                    tk = get_gaia_access_token(b_url, a_id, sec, code, force_refresh=True)
                    company_results.append({
                        "code": code,
                        "name": item.get("name", ""),
                        "success": True,
                        "latency_ms": int((time.time() - t_c) * 1000),
                        "token_prefix": tk[:8] + "...",
                    })
                except Exception as ce:
                    company_results.append({
                        "code": code,
                        "name": item.get("name", ""),
                        "success": False,
                        "error": str(ce),
                    })

        return {
            "success": True,
            "base_url": b_url,
            "company_code": c_code,
            "latency_ms": latency_ms,
            "token_preview": f"{token[:8]}...{token[-4:]}" if len(token) > 12 else "***",
            "company_results": company_results,
        }
    finally:
        db.close()


def _split_date_ranges(start_date_str: str, end_date_str: str, max_days: int = 31) -> List[Tuple[str, str]]:
    """盖雅单次查询跨度最多 31 天（含首尾两天），超长区间自动切片"""
    s_d = datetime.strptime(start_date_str[:10], "%Y-%m-%d").date()
    e_d = datetime.strptime(end_date_str[:10], "%Y-%m-%d").date()
    if e_d < s_d:
        raise ValueError("结束日期不能早于开始日期")
    chunks = []
    cur = s_d
    step = max(1, int(max_days) - 1)
    while cur <= e_d:
        nxt = min(e_d, cur + timedelta(days=step))
        chunks.append((cur.isoformat(), nxt.isoformat()))
        cur = nxt + timedelta(days=1)
    return chunks


def _post_gaia_json(url: str, token: str, payload) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "accessToken": token,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=35, context=_ssl_ctx) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as he:
        err_txt = he.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"盖雅接口 HTTP {he.code}: {err_txt[:300]}")
    except Exception as e:
        raise RuntimeError(f"盖雅接口请求异常: {str(e)}")


def fetch_gaia_attendance_detail(
    base_url: str,
    app_id: str,
    secret: str,
    company_code: str,
    start_date: str,
    end_date: str,
    unit_codes: Optional[List[str]] = None,
    emp_id: str = "",
    page_size: int = 500,
) -> List[dict]:
    """
    调用 POST /api/Microport/GetAttendanceDetail 分页拉取排班、请假、出差/外出、加班明细。
    自动处理：>31 天区间切片、多组织编码遍历、分页拉取、Token 0001 过期自动刷新重试。
    """
    clean_url = base_url.strip().rstrip("/")
    api_url = f"{clean_url}/api/Microport/GetAttendanceDetail"
    date_chunks = _split_date_ranges(start_date, end_date, max_days=31)
    p_size = min(1000, max(1, int(page_size or 500)))

    clean_emp = (emp_id or "").strip()
    u_list = [u.strip() for u in (unit_codes or []) if u and u.strip()]
    if not u_list and not clean_emp:
        u_list = ["MTJX", "BTYL"]
    targets = u_list if u_list else [""]

    token = get_gaia_access_token(clean_url, app_id, secret, company_code)
    all_records: List[dict] = []

    for uc in targets:
        for sd, ed in date_chunks:
            page_idx = 1
            while True:
                payload = {
                    "unitCode": uc,
                    "empId": clean_emp,
                    "startDate": sd,
                    "endDate": ed,
                    "pageIndex": page_idx,
                    "pageSize": p_size,
                }
                res = _post_gaia_json(api_url, token, payload)
                if not res.get("result") and str(res.get("errorCode")) == "0001":
                    token = get_gaia_access_token(clean_url, app_id, secret, company_code, force_refresh=True)
                    res = _post_gaia_json(api_url, token, payload)

                if not res.get("result"):
                    err_code = res.get("errorCode", "")
                    err_msg = res.get("errorMsg", "查询失败")
                    raise RuntimeError(f"盖雅考勤明细查询失败 [{err_code}] (unitCode={uc or '-'}, empId={clean_emp or '-'}): {err_msg}")

                items = res.get("data") or []
                all_records.extend(items)
                page_count = int(res.get("pageCount") or 0)
                if page_idx >= page_count or not items:
                    break
                page_idx += 1

    return all_records


def _short_bilingual_label(raw_type: str, fallback: str) -> str:
    """将盖雅中英双语类型精简为紧凑单行中文标签，如 '婚假 Marriage Leave' -> '婚假'"""
    s = (raw_type or "").strip()
    if not s:
        return fallback
    # 截断尾随纯英文后缀，保留括号内中文如 出差(国内)
    cleaned = re.sub(r"\s*[A-Za-z][A-Za-z\s/\-&]*$", "", s).strip()
    return (cleaned or s)[:32]


def _calc_gaia_leave_hours(leaves: list) -> float:
    total_h = 0.0
    for lv in leaves or []:
        if not isinstance(lv, dict):
            continue
        try:
            dur = float(lv.get("duration") or 0)
        except Exception:
            dur = 0.0
        unit = str(lv.get("unit") or "").strip()
        if unit == "天":
            total_h += dur * 8.0
        else:
            total_h += dur
    return round(max(0.0, total_h), 2)


def _calc_gaia_overtime_hours_and_status(overtimes: list) -> Tuple[float, Optional[str]]:
    total_h = 0.0
    statuses = []
    for ot in overtimes or []:
        if not isinstance(ot, dict):
            continue
        st_str = str(ot.get("startTime") or "").strip()
        et_str = str(ot.get("endTime") or "").strip()
        st_status = str(ot.get("status") or "").strip()
        if st_status:
            statuses.append(st_status)
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
            try:
                sdt = datetime.strptime(st_str[:19], fmt)
                edt = datetime.strptime(et_str[:19], fmt)
                if edt > sdt:
                    total_h += (edt - sdt).total_seconds() / 3600.0
                break
            except Exception:
                continue
    if not statuses:
        agg_status = None
    elif all(s == "完成" for s in statuses):
        agg_status = "完成"
    elif "审批中" in statuses:
        agg_status = "审批中"
    else:
        agg_status = statuses[0][:32]
    return round(max(0.0, total_h), 2), agg_status


def _derive_fused_attendance_fields(
    item: dict,
    existing_punch: Optional[dict],
) -> dict:
    """
    将盖雅单人单日明细 (shiftName / leaves / trips / overtimes) 与本地已有的 APHR 打卡记录无损融合。
    - 绝不清空或覆盖 APHR 的 actual_punch_in / actual_punch_out / actual_work_hours；
    - 用盖雅权威班次重新校准已有打卡的迟到/早退状态；
    - 若存在请假/出差/休息排班，精确标记 attendance_type 与 attendance_status，供派工工作台与出勤日报消费。
    """
    wd = str(item.get("date") or "").strip()[:10]
    shift_name = str(item.get("shiftName") or "").strip() or "未排班"
    leaves = item.get("leaves") if isinstance(item.get("leaves"), list) else []
    trips = item.get("trips") if isinstance(item.get("trips"), list) else []
    overtimes = item.get("overtimes") if isinstance(item.get("overtimes"), list) else []

    leave_h = _calc_gaia_leave_hours(leaves)
    gaia_ot_h, gaia_ot_st = _calc_gaia_overtime_hours_and_status(overtimes)

    pin = existing_punch.get("actual_punch_in") if existing_punch else None
    pout = existing_punch.get("actual_punch_out") if existing_punch else None
    prev_calc_ot = float(existing_punch.get("calculated_overtime") or 0.0) if existing_punch else 0.0
    prev_is_hol = existing_punch.get("is_holiday") if existing_punch else None

    if prev_is_hol is not None:
        is_hol = 1 if (prev_is_hol or shift_name in ("休息", "休", "OFF")) else 0
    else:
        try:
            is_hol = 1 if (shift_name in ("休息", "休", "OFF") or datetime.strptime(wd, "%Y-%m-%d").weekday() >= 5) else 0
        except Exception:
            is_hol = 0

    _, shift_start_dt, shift_end_dt = _parse_shift_window(
        shift_name, wd, pin if isinstance(pin, datetime) else None
    )

    if leaves:
        first_lv = leaves[0]
        lv_label = _short_bilingual_label(first_lv.get("type"), "请假")
        all_done = all(str(x.get("status") or "") == "完成" for x in leaves)
        att_type = lv_label[:50]
        att_status = "请假" if all_done else "请假(审批中)"
    elif trips:
        first_tr = trips[0]
        tr_label = _short_bilingual_label(first_tr.get("type"), "出差")
        all_done = all(str(x.get("status") or "") == "完成" for x in trips)
        att_type = tr_label[:50]
        att_status = "出差" if all_done else "出差(审批中)"
    elif shift_name in ("休息", "休", "OFF"):
        if pin or pout:
            att_type = "休息日加班"
            att_status = "正常"
        else:
            att_type = "休息"
            att_status = "休息"
    elif pin or pout:
        is_late = bool(isinstance(pin, datetime) and shift_start_dt and pin > shift_start_dt)
        is_early = bool(isinstance(pout, datetime) and shift_end_dt and pout < shift_end_dt)
        if is_late and is_early:
            derived = "迟到/早退"
        elif is_late:
            derived = "迟到"
        elif is_early:
            derived = "早退"
        else:
            derived = "正常"
        att_type = derived
        att_status = derived
    else:
        att_type = "已排班"
        att_status = "已排班"

    # 加班工时融合：优先采用盖雅加班单时数（>0），否则保留本地打卡核算加班工时
    final_ot = gaia_ot_h if gaia_ot_h > 0 else prev_calc_ot

    return {
        "shift_code": shift_name[:100],
        "gaia_shift_name": shift_name[:100],
        "gaia_org_name": str(item.get("orgName") or "").strip()[:150] or None,
        "is_holiday": is_hol,
        "gaia_leave_hours": leave_h,
        "gaia_overtime_hours": gaia_ot_h,
        "gaia_overtime_status": gaia_ot_st,
        "calculated_overtime": round(final_ot, 2),
        "attendance_type": att_type[:50],
        "attendance_status": att_status[:50],
        "leaves_json": json.dumps(leaves, ensure_ascii=False),
        "trips_json": json.dumps(trips, ensure_ascii=False),
        "overtimes_json": json.dumps(overtimes, ensure_ascii=False),
    }


def preview_gaia_attendance_detail(
    start_date: str,
    end_date: str,
    unit_code: str = "",
    emp_id: str = "",
    company_code: str = None,
) -> dict:
    """实时向盖雅查询排班/请假/出差/加班明细并关联本地 APHR 打卡记录进行对比预览"""
    ensure_gaia_tables_and_columns()
    db = SessionLocal()
    try:
        cfg = get_gaia_config_dict(db, mask_secret=False)
        c_code = (company_code or cfg.get("GAIA_COMPANY_CODE") or "1000").strip()
        u_codes = [u.strip() for u in (unit_code or "").split(",") if u.strip()]
        if not u_codes and not (emp_id or "").strip():
            u_codes = [u.strip() for u in (cfg.get("GAIA_SYNC_UNIT_CODES") or "MTJX,BTYL").split(",") if u.strip()]

        t0 = time.time()
        raw_items = fetch_gaia_attendance_detail(
            base_url=cfg["GAIA_BASE_URL"],
            app_id=cfg["GAIA_APP_ID"],
            secret=cfg["GAIA_APP_SECRET"],
            company_code=c_code,
            start_date=start_date,
            end_date=end_date,
            unit_codes=u_codes,
            emp_id=emp_id,
        )
        eids = sorted({str(x.get("employeeNo") or "").strip() for x in raw_items if x.get("employeeNo")})
        punch_map = {}
        local_emp_map = {}
        if eids:
            for e in db.query(BaseEmployee.employee_id, BaseEmployee.workshop_code).filter(BaseEmployee.employee_id.in_(eids)).all():
                local_emp_map[e.employee_id] = e.workshop_code or ""
            for a in (
                db.query(BizEmployeeAttendance)
                .filter(
                    BizEmployeeAttendance.employee_id.in_(eids),
                    BizEmployeeAttendance.attendance_date >= start_date[:10],
                    BizEmployeeAttendance.attendance_date <= end_date[:10],
                )
                .all()
            ):
                d_str = a.attendance_date.isoformat() if hasattr(a.attendance_date, "isoformat") else str(a.attendance_date)[:10]
                punch_map[(a.employee_id, d_str)] = a

        records = []
        leave_cnt = 0
        trip_cnt = 0
        ot_cnt = 0
        matched_punch_cnt = 0
        for item in raw_items:
            eno = str(item.get("employeeNo") or "").strip()
            dt_s = str(item.get("date") or "").strip()[:10]
            att = punch_map.get((eno, dt_s))
            if att and (att.actual_punch_in or att.actual_punch_out):
                matched_punch_cnt += 1
            lvs = item.get("leaves") or []
            trs = item.get("trips") or []
            ots = item.get("overtimes") or []
            if lvs:
                leave_cnt += 1
            if trs:
                trip_cnt += 1
            if ots:
                ot_cnt += 1
            ot_h, ot_st = _calc_gaia_overtime_hours_and_status(ots)
            records.append({
                "employee_id": eno,
                "employee_name": item.get("employeeName") or "",
                "org_name": item.get("orgName") or "",
                "workshop_code": local_emp_map.get(eno, ""),
                "in_local_hr": eno in local_emp_map,
                "date": dt_s,
                "shift_name": item.get("shiftName") or "",
                "punch_in": att.actual_punch_in.strftime("%Y-%m-%d %H:%M") if (att and isinstance(att.actual_punch_in, datetime)) else "",
                "punch_out": att.actual_punch_out.strftime("%Y-%m-%d %H:%M") if (att and isinstance(att.actual_punch_out, datetime)) else "",
                "leaves": lvs,
                "trips": trs,
                "overtimes": ots,
                "gaia_overtime_hours": ot_h,
                "gaia_overtime_status": ot_st or "",
            })

        return {
            "total": len(records),
            "unique_employees": len(eids),
            "leave_days": leave_cnt,
            "trip_days": trip_cnt,
            "overtime_days": ot_cnt,
            "matched_aphr_punches": matched_punch_cnt,
            "duration_sec": round(time.time() - t0, 2),
            "records": records,
        }
    finally:
        db.close()


def sync_attendance_detail_from_gaia(
    start_date: str = None,
    end_date: str = None,
    unit_codes: Optional[List[str]] = None,
    emp_id: str = "",
    company_code: str = None,
    lookback_days: int = None,
    future_days: int = None,
    trigger_type: str = "MANUAL",
) -> dict:
    """
    从盖雅同步排班、请假、出差、加班明细并与本地 APHR 打卡数据幂等无损融合：
    遵循 4 层防死锁：进程互斥锁 + MySQL GET_LOCK + (employee_id, attendance_date) 升序 500 行分批 + 1213/1205 退避重试。
    """
    if not _gaia_sync_lock.acquire(blocking=(trigger_type != "SCHEDULED"), timeout=10 if trigger_type != "SCHEDULED" else -1):
        if trigger_type == "SCHEDULED":
            return {"status": "SKIPPED", "reason": "当前进程已有盖雅同步任务执行中"}
        raise RuntimeError("当前已有盖雅考勤明细同步任务正在执行中，请稍后再试")

    ensure_gaia_tables_and_columns()
    t0 = time.time()
    db = SessionLocal()
    dist_lock_conn = None
    dist_lock_acquired = False
    raw_conn = None

    try:
        from app.services.sap_sync_service import _get_local_raw_conn

        cfg = get_gaia_config_dict(db, mask_secret=False)
        lb = int(lookback_days if lookback_days is not None else (cfg.get("GAIA_SYNC_LOOKBACK_DAYS") or 7))
        ft = int(future_days if future_days is not None else (cfg.get("GAIA_SYNC_FUTURE_DAYS") or 3))
        today = dt_date.today()
        s_date = (start_date or (today - timedelta(days=max(0, lb - 1))).isoformat()).strip()[:10]
        e_date = (end_date or (today + timedelta(days=max(0, ft))).isoformat()).strip()[:10]

        c_code = (company_code or cfg.get("GAIA_COMPANY_CODE") or "1000").strip()
        clean_emp = (emp_id or "").strip()
        if unit_codes is not None:
            u_list = [u.strip() for u in unit_codes if u and u.strip()]
        elif clean_emp:
            u_list = []
        else:
            u_list = [u.strip() for u in (cfg.get("GAIA_SYNC_UNIT_CODES") or "MTJX,BTYL").split(",") if u.strip()]

        # MySQL 分布式互斥锁
        try:
            dist_lock_conn = _get_local_raw_conn()
            with dist_lock_conn.cursor() as lcur:
                lcur.execute("SELECT GET_LOCK('human_agent_gaia_att_sync_lock', 5)")
                got = lcur.fetchone()
                dist_lock_acquired = bool(got and got[0] == 1)
        except Exception as le:
            logger.warning(f"获取盖雅同步 MySQL 分布式锁提示（降级进程锁继续）: {le}")
            dist_lock_acquired = True

        if not dist_lock_acquired:
            if trigger_type == "SCHEDULED":
                return {"status": "SKIPPED", "reason": "另一进程正在执行盖雅考勤同步"}
            raise RuntimeError("另一进程正在执行盖雅考勤同步，请稍后再试")

        raw_items = fetch_gaia_attendance_detail(
            base_url=cfg["GAIA_BASE_URL"],
            app_id=cfg["GAIA_APP_ID"],
            secret=cfg["GAIA_APP_SECRET"],
            company_code=c_code,
            start_date=s_date,
            end_date=e_date,
            unit_codes=u_list,
            emp_id=clean_emp,
        )

        # 按 (employee_id, date) 去重并严格升序排列（杜绝 InnoDB 交叉加锁死锁）
        dedup_map: Dict[Tuple[str, str], dict] = {}
        for item in raw_items:
            eid = str(item.get("employeeNo") or "").strip()
            wd = str(item.get("date") or "").strip()[:10]
            if not eid or not wd:
                continue
            dedup_map[(eid, wd)] = item

        ordered_keys = sorted(dedup_map.keys())
        raw_conn = _get_local_raw_conn()

        # 读取区间内已有的 APHR 打卡时间与加班核算值，以便无损融合
        existing_punch_map: Dict[Tuple[str, str], dict] = {}
        if ordered_keys:
            eids_unique = sorted({k[0] for k in ordered_keys})
            with raw_conn.cursor() as qcur:
                for idx in range(0, len(eids_unique), 500):
                    chunk_eids = eids_unique[idx : idx + 500]
                    placeholders = ",".join(["%s"] * len(chunk_eids))
                    qcur.execute(
                        f"SELECT employee_id, attendance_date, actual_punch_in, actual_punch_out, "
                        f"actual_work_hours, calculated_overtime, is_holiday "
                        f"FROM biz_employee_attendance "
                        f"WHERE attendance_date >= %s AND attendance_date <= %s "
                        f"AND employee_id IN ({placeholders})",
                        [s_date, e_date] + chunk_eids,
                    )
                    for r in qcur.fetchall():
                        d_s = r[1].strftime("%Y-%m-%d") if hasattr(r[1], "strftime") else str(r[1])[:10]
                        existing_punch_map[(str(r[0]), d_s)] = {
                            "actual_punch_in": r[2],
                            "actual_punch_out": r[3],
                            "actual_work_hours": float(r[4] or 0),
                            "calculated_overtime": float(r[5] or 0),
                            "is_holiday": r[6],
                        }

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        rows_to_upsert = []
        leave_days = 0
        trip_days = 0
        ot_days = 0
        fused_with_punch = 0

        for eid, wd in ordered_keys:
            item = dedup_map[(eid, wd)]
            ex_punch = existing_punch_map.get((eid, wd))
            if ex_punch and (ex_punch.get("actual_punch_in") or ex_punch.get("actual_punch_out")):
                fused_with_punch += 1
            if item.get("leaves"):
                leave_days += 1
            if item.get("trips"):
                trip_days += 1
            if item.get("overtimes"):
                ot_days += 1

            fused = _derive_fused_attendance_fields(item, ex_punch)
            src_label = "APHR+GAIA_API" if (ex_punch and (ex_punch.get("actual_punch_in") or ex_punch.get("actual_punch_out"))) else "GAIA_DETAIL_API"
            rows_to_upsert.append((
                wd,
                eid,
                fused["shift_code"],
                fused["is_holiday"],
                fused["calculated_overtime"],
                fused["attendance_type"],
                fused["attendance_status"],
                fused["gaia_org_name"],
                fused["gaia_shift_name"],
                fused["gaia_leave_hours"],
                fused["gaia_overtime_hours"],
                fused["gaia_overtime_status"],
                fused["leaves_json"],
                fused["trips_json"],
                fused["overtimes_json"],
                now_str,
                now_str,
                src_label,
            ))

        # 注意：绝不更新 actual_punch_in / actual_punch_out / actual_work_hours，100% 保留 APHR 打卡数据
        upsert_sql = """
            INSERT INTO biz_employee_attendance (
                attendance_date, employee_id, shift_code, is_holiday,
                calculated_overtime, attendance_type, attendance_status,
                gaia_org_name, gaia_shift_name, gaia_leave_hours,
                gaia_overtime_hours, gaia_overtime_status,
                leaves_json, trips_json, overtimes_json,
                gaia_sync_time, sync_time, external_source
            ) VALUES (
                %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s,
                %s, %s,
                %s, %s, %s,
                %s, %s, %s
            ) ON DUPLICATE KEY UPDATE
                shift_code = VALUES(shift_code),
                is_holiday = VALUES(is_holiday),
                calculated_overtime = CASE
                    WHEN VALUES(gaia_overtime_hours) > 0 THEN VALUES(gaia_overtime_hours)
                    ELSE COALESCE(calculated_overtime, 0)
                END,
                attendance_type = VALUES(attendance_type),
                attendance_status = VALUES(attendance_status),
                gaia_org_name = VALUES(gaia_org_name),
                gaia_shift_name = VALUES(gaia_shift_name),
                gaia_leave_hours = VALUES(gaia_leave_hours),
                gaia_overtime_hours = VALUES(gaia_overtime_hours),
                gaia_overtime_status = VALUES(gaia_overtime_status),
                leaves_json = VALUES(leaves_json),
                trips_json = VALUES(trips_json),
                overtimes_json = VALUES(overtimes_json),
                gaia_sync_time = VALUES(gaia_sync_time),
                sync_time = VALUES(sync_time),
                external_source = CASE
                    WHEN actual_punch_in IS NOT NULL OR actual_punch_out IS NOT NULL THEN 'APHR+GAIA_API'
                    ELSE VALUES(external_source)
                END
        """

        upserted = 0
        backoff = [0.3, 0.8, 1.5]
        with raw_conn.cursor() as cur:
            for i in range(0, len(rows_to_upsert), 500):
                batch = rows_to_upsert[i : i + 500]
                for attempt in range(4):
                    try:
                        cur.executemany(upsert_sql, batch)
                        raw_conn.commit()
                        upserted += len(batch)
                        break
                    except pymysql.err.OperationalError as oe:
                        err_code = oe.args[0] if oe.args else None
                        if err_code in (1213, 1205) and attempt < 3:
                            try:
                                raw_conn.rollback()
                            except Exception:
                                pass
                            time.sleep(backoff[attempt])
                            continue
                        raise

        duration = round(time.time() - t0, 2)
        report = {
            "status": "SUCCESS",
            "trigger_type": trigger_type,
            "company_code": c_code,
            "unit_codes": u_list,
            "emp_id": clean_emp,
            "start_date": s_date,
            "end_date": e_date,
            "fetched": len(raw_items),
            "upserted": upserted,
            "unique_employees": len({k[0] for k in ordered_keys}),
            "leave_days": leave_days,
            "trip_days": trip_days,
            "overtime_days": ot_days,
            "fused_with_punch": fused_with_punch,
            "duration_sec": duration,
            "sync_time": now_str,
        }
        if trigger_type != "AUTO_REFRESH_AFTER_SUBMIT":
            set_gaia_config_dict(db, {
                "GAIA_LAST_SYNC_TIME": now_str,
                "GAIA_LAST_SYNC_STATUS": "SUCCESS",
                "GAIA_LAST_SYNC_REPORT": json.dumps(report, ensure_ascii=False),
            })
        logger.info(f"盖雅排班/假勤/加班融合同步完成: {report}")
        return report
    except Exception as e:
        err_msg = str(e)
        logger.error(f"盖雅考勤明细同步失败: {err_msg}")
        if trigger_type != "AUTO_REFRESH_AFTER_SUBMIT":
            try:
                fail_rep = {
                    "status": "FAILED",
                    "trigger_type": trigger_type,
                    "error": err_msg,
                    "duration_sec": round(time.time() - t0, 2),
                    "sync_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                set_gaia_config_dict(db, {
                    "GAIA_LAST_SYNC_TIME": fail_rep["sync_time"],
                    "GAIA_LAST_SYNC_STATUS": "FAILED",
                    "GAIA_LAST_SYNC_REPORT": json.dumps(fail_rep, ensure_ascii=False),
                })
            except Exception:
                pass
        raise
    finally:
        if raw_conn:
            try:
                raw_conn.close()
            except Exception:
                pass
        if dist_lock_conn:
            try:
                if dist_lock_acquired:
                    with dist_lock_conn.cursor() as lcur:
                        lcur.execute("SELECT RELEASE_LOCK('human_agent_gaia_att_sync_lock')")
                dist_lock_conn.close()
            except Exception:
                pass
        db.close()
        _gaia_sync_lock.release()


def _calc_hhmm_hours(start_hhmm: str, end_hhmm: str) -> float:
    m1 = re.match(r"^(\d{1,2}):(\d{2})$", (start_hhmm or "").strip())
    m2 = re.match(r"^(\d{1,2}):(\d{2})$", (end_hhmm or "").strip())
    if not m1 or not m2:
        raise ValueError(f"时间格式须为 HH:mm（收到: {start_hhmm} ~ {end_hhmm}）")
    h1, min1 = int(m1.group(1)), int(m1.group(2))
    h2, min2 = int(m2.group(1)), int(m2.group(2))
    if not (0 <= h1 <= 23 and 0 <= min1 <= 59 and 0 <= h2 <= 23 and 0 <= min2 <= 59):
        raise ValueError(f"时间数值越界: {start_hhmm} ~ {end_hhmm}")
    mins = (h2 * 60 + min2) - (h1 * 60 + min1)
    if mins <= 0:
        mins += 24 * 60  # 跨午夜加班
    return round(mins / 60.0, 2)


def submit_overtime_batch_to_gaia(
    items: List[dict],
    company_code: str = None,
    operator_name: str = "系统操作员",
    allow_duplicate: bool = False,
) -> dict:
    """
    调用 POST /api/Microport/overtime/submit 批量上传加班记录（流程代码 SPROCESSBATCHOVERTIMEFORM）。
    三重防重与安全闸门（allow_duplicate=False 时全量生效）：
      1. 导入起始生效日闸门 (GAIA_OT_IMPORT_MIN_DATE)：早于该日期的历史记录直接拦截；
      2. 本地提报台账防重：同 (工号, 排班日期) 已存在 SUCCESS 记录直接拦截；
      3. 盖雅真库实时现查防重：提交前实时调用 GetAttendanceDetail 核验目标员工当日在盖雅是否已有
         审批中/已完成加班单（含员工/班组长直接在盖雅手工提报的单据），有则跳过绝不重复提交；
      4. 对真正提交成功的员工自动回查刷新本地考勤表。
    """
    if not items or not isinstance(items, list):
        raise ValueError("加班记录列表不能为空")

    ensure_gaia_tables_and_columns()
    db = SessionLocal()
    try:
        cfg = get_gaia_config_dict(db, mask_secret=False)
        b_url = cfg["GAIA_BASE_URL"].strip().rstrip("/")
        c_code = (company_code or cfg.get("GAIA_COMPANY_CODE") or "1000").strip()
        min_import_date_str = str(cfg.get("GAIA_OT_IMPORT_MIN_DATE") or "").strip()[:10]
        min_import_date = None
        if min_import_date_str:
            try:
                min_import_date = datetime.strptime(min_import_date_str, "%Y-%m-%d").date()
            except Exception:
                min_import_date = None

        normalized = []
        emp_ids_set = set()
        for idx, raw in enumerate(items, start=1):
            eid = str(raw.get("EmpId") or raw.get("emp_id") or raw.get("employee_id") or "").strip()
            ot_d = str(raw.get("OTDate") or raw.get("ot_date") or "").strip()[:10]
            act_d = str(raw.get("OTActualDate") or raw.get("ot_actual_date") or ot_d).strip()[:10]
            st_t = str(raw.get("StartTime") or raw.get("start_time") or "").strip()[:5]
            et_t = str(raw.get("EndTime") or raw.get("end_time") or "").strip()[:5]
            rem = str(raw.get("Remark") or raw.get("remark") or "").strip()[:200]

            if not eid:
                raise ValueError(f"第 {idx} 行缺少员工工号 (EmpId)")
            try:
                ot_date_obj = datetime.strptime(ot_d, "%Y-%m-%d").date()
                act_date_obj = datetime.strptime(act_d, "%Y-%m-%d").date()
            except Exception:
                raise ValueError(f"第 {idx} 行（工号 {eid}）日期格式须为 YYYY-MM-DD")

            st_parts = st_t.split(":")
            et_parts = et_t.split(":")
            if len(st_parts) == 2 and st_parts[0].isdigit():
                st_t = f"{int(st_parts[0]):02d}:{st_parts[1]}"
            if len(et_parts) == 2 and et_parts[0].isdigit():
                et_t = f"{int(et_parts[0]):02d}:{et_parts[1]}"
            planned_h = _calc_hhmm_hours(st_t, et_t)

            emp_ids_set.add(eid)
            normalized.append({
                "eid": eid,
                "ot_date_str": ot_d,
                "ot_date_obj": ot_date_obj,
                "act_date_str": act_d,
                "act_date_obj": act_date_obj,
                "start_time": st_t,
                "end_time": et_t,
                "planned_hours": planned_h,
                "remark": rem,
                "gaia_item": {
                    "EmpId": eid,
                    "OTDate": ot_d,
                    "OTActualDate": act_d,
                    "StartTime": st_t,
                    "EndTime": et_t,
                    "Remark": rem,
                },
            })

        emp_info_map = {}
        if emp_ids_set:
            for e in db.query(BaseEmployee.employee_id, BaseEmployee.name, BaseEmployee.workshop_code).filter(
                BaseEmployee.employee_id.in_(list(emp_ids_set))
            ).all():
                emp_info_map[e.employee_id] = (e.name or "", e.workshop_code or "")

        # === 三重防重与起始日校验 ===
        local_dup_map: Dict[Tuple[str, str], str] = {}
        gaia_live_ot_map: Dict[Tuple[str, str], List[dict]] = {}
        min_d_all = min(x["ot_date_str"] for x in normalized)
        max_d_all = max(x["ot_date_str"] for x in normalized)

        if not allow_duplicate:
            # 1. 本地台账按 (employee_id, ot_date) 查重
            for row_s in (
                db.query(
                    BizGaiaOvertimeSubmission.employee_id,
                    BizGaiaOvertimeSubmission.ot_date,
                    BizGaiaOvertimeSubmission.gaia_form_no,
                )
                .filter(
                    BizGaiaOvertimeSubmission.employee_id.in_(list(emp_ids_set)),
                    BizGaiaOvertimeSubmission.ot_date >= min_d_all,
                    BizGaiaOvertimeSubmission.ot_date <= max_d_all,
                    BizGaiaOvertimeSubmission.submit_status == "SUCCESS",
                )
                .all()
            ):
                d_s = row_s[1].isoformat() if hasattr(row_s[1], "isoformat") else str(row_s[1])[:10]
                local_dup_map[(row_s[0], d_s)] = row_s[2] or "已提报"

            # 2. 实时向盖雅现查目标员工在 [min_d_all, max_d_all] 内是否已存在加班单（含手工提报）
            for check_eid in sorted(emp_ids_set):
                live_rows = fetch_gaia_attendance_detail(
                    base_url=b_url,
                    app_id=cfg["GAIA_APP_ID"],
                    secret=cfg["GAIA_APP_SECRET"],
                    company_code=c_code,
                    start_date=min_d_all,
                    end_date=max_d_all,
                    unit_codes=[],
                    emp_id=check_eid,
                )
                for lr in live_rows:
                    ots = lr.get("overtimes") or []
                    if ots:
                        l_eid = str(lr.get("employeeNo") or check_eid).strip()
                        l_dt = str(lr.get("date") or "").strip()[:10]
                        gaia_live_ot_map[(l_eid, l_dt)] = ots

        to_submit = []
        blocked_items = []
        seen_in_batch = set()

        for x in normalized:
            eid = x["eid"]
            ot_d = x["ot_date_str"]
            key = (eid, ot_d)
            if min_import_date and x["ot_date_obj"] < min_import_date:
                blocked_items.append((x, f"早于系统设置的导入起始生效日 {min_import_date_str}，已拦截"))
                continue
            if not allow_duplicate:
                if key in seen_in_batch:
                    blocked_items.append((x, f"同一批次中 {ot_d} 存在重复日期记录，已自动去重拦截"))
                    continue
                if key in local_dup_map:
                    blocked_items.append((x, f"本系统在 {ot_d} 已成功提报过盖雅加班单（单号 {local_dup_map[key]}），已拦截防重"))
                    continue
                if key in gaia_live_ot_map:
                    desc_list = [
                        f"{str(o.get('startTime') or '')[11:16]}~{str(o.get('endTime') or '')[11:16]}({o.get('status') or '已存在'})"
                        for o in gaia_live_ot_map[key]
                    ]
                    blocked_items.append((x, f"盖雅系统 {ot_d} 已存在加班单（{'；'.join(desc_list)}），实时核验拦截防重"))
                    continue
            seen_in_batch.add(key)
            to_submit.append(x)

        now_dt = datetime.now()
        today_d = now_dt.date()
        batch_no = f"GAIA-OT-{now_dt.strftime('%Y%m%d%H%M%S')}"

        enriched_details = []
        for bx, reason in blocked_items:
            eid = bx["eid"]
            ename, wscode = emp_info_map.get(eid, ("", ""))
            enriched_details.append({
                "EmpId": eid,
                "EmployeeName": ename,
                "WorkshopCode": wscode,
                "Status": "skipped",
                "FormNo": None,
                "FormTitle": None,
                "TotalHours": None,
                "DateRange": bx["ot_date_str"],
                "RecordCount": 1,
                "ErrorMessage": reason,
            })

        if not to_submit:
            return {
                "batch_no": batch_no,
                "company_code": c_code,
                "total_employees": len(emp_ids_set),
                "success_employees": 0,
                "fail_employees": 0,
                "skipped_rows": len(blocked_items),
                "submitted_rows": 0,
                "auto_refreshed_days": 0,
                "details": enriched_details,
            }

        token = get_gaia_access_token(b_url, cfg["GAIA_APP_ID"], cfg["GAIA_APP_SECRET"], c_code)
        api_url = f"{b_url}/api/Microport/overtime/submit"
        gaia_payload = [x["gaia_item"] for x in to_submit]

        res = _post_gaia_json(api_url, token, gaia_payload)
        if not res.get("result") and str(res.get("errorCode")) == "0001":
            token = get_gaia_access_token(b_url, cfg["GAIA_APP_ID"], cfg["GAIA_APP_SECRET"], c_code, force_refresh=True)
            res = _post_gaia_json(api_url, token, gaia_payload)

        if not res.get("result"):
            err_code = res.get("errorCode", "")
            err_msg = res.get("errorMsg", "批量提交失败")
            raise RuntimeError(f"盖雅批量加班提交失败 [{err_code}]: {err_msg}")

        res_data = res.get("data") or {}
        details = res_data.get("Details") or []
        detail_by_emp = {str(d.get("EmpId") or "").strip(): d for d in details if isinstance(d, dict)}

        emp_has_past_date = {}
        for x in to_submit:
            if x["ot_date_obj"] < today_d:
                emp_has_past_date[x["eid"]] = True

        succeeded_eids = set()
        succeeded_dates = []

        for x in to_submit:
            eid = x["eid"]
            d_info = detail_by_emp.get(eid, {})
            is_ok = str(d_info.get("Status") or "").lower() == "success"
            err_m = d_info.get("ErrorMessage")
            if not is_ok and err_m == "无法提交" and emp_has_past_date.get(eid):
                err_m = "无法提交（测试库限制补提历史日期加班，或该日无排班/时段重叠）"

            ename, wscode = emp_info_map.get(eid, ("", ""))
            sub_obj = BizGaiaOvertimeSubmission(
                batch_no=batch_no,
                company_code=c_code,
                employee_id=eid,
                employee_name=ename or None,
                workshop_code=wscode or None,
                ot_date=x["ot_date_obj"],
                ot_actual_date=x["act_date_obj"],
                start_time=x["start_time"],
                end_time=x["end_time"],
                planned_hours=x["planned_hours"],
                remark=x["remark"],
                submit_status="SUCCESS" if is_ok else "FAIL",
                gaia_form_no=d_info.get("FormNo"),
                gaia_form_title=d_info.get("FormTitle"),
                gaia_total_hours=str(d_info.get("TotalHours")) if d_info.get("TotalHours") is not None else None,
                gaia_date_range=d_info.get("DateRange"),
                error_message=str(err_m)[:500] if err_m else None,
                submitted_by=operator_name,
                submitted_at=now_dt,
            )
            db.add(sub_obj)
            if is_ok:
                succeeded_eids.add(eid)
                succeeded_dates.append(x["ot_date_str"])

        db.commit()

        auto_refreshed = 0
        if succeeded_eids and succeeded_dates:
            min_d = min(succeeded_dates)
            max_d = max(succeeded_dates)
            for s_eid in sorted(succeeded_eids):
                try:
                    rep = sync_attendance_detail_from_gaia(
                        start_date=min_d,
                        end_date=max_d,
                        unit_codes=[],
                        emp_id=s_eid,
                        company_code=c_code,
                        trigger_type="AUTO_REFRESH_AFTER_SUBMIT",
                    )
                    auto_refreshed += int(rep.get("upserted") or 0)
                except Exception as re_err:
                    logger.warning(f"加班提交后自动回查盖雅明细提示 ({s_eid}): {re_err}")

        for d in details:
            eid = str(d.get("EmpId") or "").strip()
            ename, wscode = emp_info_map.get(eid, ("", ""))
            err_m = d.get("ErrorMessage")
            if str(d.get("Status") or "").lower() != "success" and err_m == "无法提交" and emp_has_past_date.get(eid):
                err_m = "无法提交（测试库限制补提历史日期加班，或该日无排班/时段重叠）"
            enriched_details.append({
                **d,
                "EmployeeName": ename,
                "WorkshopCode": wscode,
                "ErrorMessage": err_m,
            })

        return {
            "batch_no": batch_no,
            "company_code": c_code,
            "total_employees": int(res_data.get("TotalCount") or len({x["eid"] for x in to_submit})) + len({x["eid"] for x, _ in blocked_items}),
            "success_employees": int(res_data.get("SuccessCount") or 0),
            "fail_employees": int(res_data.get("FailCount") or 0),
            "skipped_rows": len(blocked_items),
            "submitted_rows": len(to_submit),
            "auto_refreshed_days": auto_refreshed,
            "details": enriched_details,
        }
    finally:
        db.close()


def _make_gaia_cron_runner(lookback_days: int, future_days: int):
    def _runner():
        try:
            sync_attendance_detail_from_gaia(
                lookback_days=lookback_days,
                future_days=future_days,
                trigger_type="SCHEDULED",
            )
        except Exception as e:
            logger.error(f"盖雅定时同步异常: {e}")
    return _runner


def init_gaia_scheduler():
    """初始化盖雅排班/假勤/加班定时同步调度器"""
    if gaia_scheduler.running:
        return
    ensure_gaia_tables_and_columns()
    db = SessionLocal()
    try:
        cfg = get_gaia_config_dict(db, mask_secret=False)
        enabled = str(cfg.get("GAIA_SYNC_ENABLED", "false")).lower() == "true"
        for job_id, cron_kwargs, lb, ft in GAIA_CRON_SPECS:
            gaia_scheduler.add_job(
                _make_gaia_cron_runner(lb, ft),
                trigger=CronTrigger(second=0, timezone="Asia/Shanghai", **cron_kwargs),
                id=job_id,
                replace_existing=True,
                max_instances=1,
                coalesce=True,
            )
        gaia_scheduler.start()
        if not enabled:
            for job_id, _, _, _ in GAIA_CRON_SPECS:
                gaia_scheduler.pause_job(job_id)
            logger.info("盖雅排班/假勤同步调度器已就绪 (默认暂停，开启后按分时段自动同步)")
        else:
            logger.info(f"盖雅排班/假勤同步调度器已启动 ({GAIA_SCHEDULE_DESC})")
    except Exception as e:
        logger.error(f"初始化盖雅调度器异常: {e}")
    finally:
        db.close()


def update_gaia_scheduler_enabled(enabled: bool):
    if not gaia_scheduler.running:
        init_gaia_scheduler()
    for job_id, _, _, _ in GAIA_CRON_SPECS:
        if gaia_scheduler.get_job(job_id):
            if enabled:
                gaia_scheduler.resume_job(job_id)
            else:
                gaia_scheduler.pause_job(job_id)


def get_gaia_scheduler_status(db) -> dict:
    cfg = get_gaia_config_dict(db, mask_secret=True)
    enabled = str(cfg.get("GAIA_SYNC_ENABLED", "false")).lower() == "true"
    next_times = []
    if gaia_scheduler.running:
        for job_id, _, _, _ in GAIA_CRON_SPECS:
            j = gaia_scheduler.get_job(job_id)
            if j and j.next_run_time:
                next_times.append(j.next_run_time)
    next_run = min(next_times).strftime("%Y-%m-%d %H:%M:%S") if next_times else None
    try:
        last_report = json.loads(cfg.get("GAIA_LAST_SYNC_REPORT") or "{}")
    except Exception:
        last_report = {}

    gaia_synced_rows = db.query(BizEmployeeAttendance).filter(BizEmployeeAttendance.gaia_sync_time.isnot(None)).count()
    fused_rows = db.query(BizEmployeeAttendance).filter(
        BizEmployeeAttendance.gaia_sync_time.isnot(None),
        (BizEmployeeAttendance.actual_punch_in.isnot(None)) | (BizEmployeeAttendance.actual_punch_out.isnot(None)),
    ).count()
    ot_sub_total = db.query(BizGaiaOvertimeSubmission).count()
    ot_sub_ok = db.query(BizGaiaOvertimeSubmission).filter(BizGaiaOvertimeSubmission.submit_status == "SUCCESS").count()

    return {
        "enabled": enabled,
        "schedule_desc": GAIA_SCHEDULE_DESC,
        "next_run_time": next_run,
        "is_syncing_now": _gaia_sync_lock.locked(),
        "last_sync_time": cfg.get("GAIA_LAST_SYNC_TIME", ""),
        "last_sync_status": cfg.get("GAIA_LAST_SYNC_STATUS", "PENDING"),
        "last_sync_report": last_report,
        "stats": {
            "gaia_synced_rows": gaia_synced_rows,
            "fused_punch_rows": fused_rows,
            "overtime_submissions_total": ot_sub_total,
            "overtime_submissions_success": ot_sub_ok,
        },
    }


def _floor_quarter_hour(hours: float) -> float:
    import math
    if hours <= 0:
        return 0.0
    return round(math.floor(hours * 4.0 + 1e-9) / 4.0, 2)


def _evaluate_overtime_eligibility(emp: Optional[BaseEmployee], cfg: dict) -> Tuple[bool, str]:
    """
    判定员工是否具备提报加班资格（规则均可在系统设置动态调整）：
      1. 工号黑名单 GAIA_OT_DENY_EMP_IDS -> 禁止；
      2. 工号白名单 GAIA_OT_ALLOW_EMP_IDS -> 放行；
      3. 允许职级 GAIA_OT_ELIGIBLE_LEVELS（默认 G-1~G-6 一线操作序列，填 * 表示全员放行）；
      4. 职级尚未同步时，按岗位含「作业员/组长」兜底判定。
    """
    if not emp:
        return False, "本地无员工档案"

    eid = str(emp.employee_id or "").strip()
    deny_set = {x.strip() for x in str(cfg.get("GAIA_OT_DENY_EMP_IDS") or "").split(",") if x.strip()}
    if eid in deny_set:
        return False, "工号在黑名单内"

    allow_set = {x.strip() for x in str(cfg.get("GAIA_OT_ALLOW_EMP_IDS") or "").split(",") if x.strip()}
    if eid in allow_set:
        return True, "工号白名单放行"

    raw_levels = str(cfg.get("GAIA_OT_ELIGIBLE_LEVELS") or "G-1,G-2,G-3,G-4,G-5,G-6,G1").strip()
    if raw_levels == "*":
        return True, "全员放行"

    allowed_tokens = [x.strip().upper() for x in raw_levels.split(",") if x.strip()]
    jl = str(getattr(emp, "job_level", None) or "").strip().upper()
    pos = str(emp.prod_position or emp.position or "").strip()

    if jl:
        for tok in allowed_tokens:
            if tok.endswith("-") or tok.endswith("*"):
                pref = tok.rstrip("*")
                if jl.startswith(pref):
                    return True, f"职级 {jl} 符合规则"
            elif jl == tok:
                return True, f"职级 {jl} 符合规则"
        return False, f"职级 {jl} 不在可提加班范围"

    if any(k in pos for k in ("作业员", "组长")):
        return True, f"一线岗位({pos})"
    return False, f"职级未维护且岗位({pos or '-'})非一线"


def calculate_overtime_candidates_from_punches(
    start_date: str,
    end_date: str,
    workshop_code: str = "",
    keyword: str = "",
    only_eligible: bool = False,
    allowed_employee_ids=None,
) -> dict:
    """
    结合本地 APHR 打卡数据按公司正式加班规则自动核算加班工时并推算盖雅导入所需时段：
      - 工作日：上班时长 - 1.25H吃饭时间 - 正常出勤8H = 加班工时（15分钟向下取整）
      - 周末 / 国假：上班时长 = 加班工时（15分钟向下取整）
    同时自动判定可提加班资格与是否已提报过盖雅，返回可供一键批量上传盖雅的清单。
    """
    ensure_gaia_tables_and_columns()
    db = SessionLocal()
    try:
        cfg = get_gaia_config_dict(db, mask_secret=True)
        min_hours = max(0.25, float(cfg.get("GAIA_OT_MIN_HOURS") or 0.25))
        min_import_date_str = str(cfg.get("GAIA_OT_IMPORT_MIN_DATE") or "").strip()[:10]

        q = (
            db.query(BizEmployeeAttendance, BaseEmployee)
            .outerjoin(BaseEmployee, BizEmployeeAttendance.employee_id == BaseEmployee.employee_id)
            .filter(
                BizEmployeeAttendance.attendance_date >= start_date[:10],
                BizEmployeeAttendance.attendance_date <= end_date[:10],
                BizEmployeeAttendance.actual_punch_in.isnot(None),
                BizEmployeeAttendance.actual_punch_out.isnot(None),
            )
        )

        if allowed_employee_ids is not None:
            if not allowed_employee_ids:
                return {
                    "summary": {
                        "total_candidates": 0,
                        "eligible_count": 0,
                        "ineligible_count": 0,
                        "already_submitted_count": 0,
                        "ready_count": 0,
                        "total_ot_hours": 0.0,
                        "eligible_levels": cfg.get("GAIA_OT_ELIGIBLE_LEVELS"),
                    },
                    "records": [],
                }
            q = q.filter(BizEmployeeAttendance.employee_id.in_(list(allowed_employee_ids)))

        if workshop_code:
            q = q.filter(
                (BaseEmployee.workshop_code == workshop_code)
                | (BaseEmployee.workshop_code.like(f"%{workshop_code}%"))
                | (BizEmployeeAttendance.gaia_org_name.like(f"%{workshop_code}%"))
            )
        if keyword:
            lk = f"%{keyword}%"
            q = q.filter(
                (BizEmployeeAttendance.employee_id.like(lk))
                | (BaseEmployee.name.like(lk))
                | (BaseEmployee.workshop_code.like(lk))
                | (BaseEmployee.job_level.like(lk))
            )

        pairs = q.order_by(
            BizEmployeeAttendance.attendance_date.desc(),
            BizEmployeeAttendance.employee_id.asc(),
        ).limit(2000).all()

        # 查出该日期区间内所有已成功提报过盖雅的记录用于防重标记
        sub_map: Dict[Tuple[str, str], str] = {}
        for s in (
            db.query(
                BizGaiaOvertimeSubmission.employee_id,
                BizGaiaOvertimeSubmission.ot_date,
                BizGaiaOvertimeSubmission.gaia_form_no,
            )
            .filter(
                BizGaiaOvertimeSubmission.ot_date >= start_date[:10],
                BizGaiaOvertimeSubmission.ot_date <= end_date[:10],
                BizGaiaOvertimeSubmission.submit_status == "SUCCESS",
            )
            .all()
        ):
            d_s = s[1].isoformat() if hasattr(s[1], "isoformat") else str(s[1])[:10]
            sub_map[(s[0], d_s)] = s[2] or "已提交"

        records = []
        eligible_cnt = 0
        ineligible_cnt = 0
        submitted_cnt = 0
        ready_cnt = 0
        total_ot_h = 0.0

        for att, emp in pairs:
            pin = att.actual_punch_in
            pout = att.actual_punch_out
            if not isinstance(pin, datetime) or not isinstance(pout, datetime) or pout <= pin:
                continue

            raw_h = (pout - pin).total_seconds() / 3600.0
            is_hol = bool(att.is_holiday)
            if is_hol:
                ot_h = _floor_quarter_hour(raw_h)
            else:
                ot_h = _floor_quarter_hour(max(0.0, raw_h - 1.25 - 8.0))

            if ot_h < min_hours:
                continue

            is_elig, elig_reason = _evaluate_overtime_eligibility(emp, cfg)
            if only_eligible and not is_elig:
                continue

            ot_mins = int(round(ot_h * 60))
            if is_hol:
                ot_start_dt = pin.replace(second=0, microsecond=0)
                ot_end_dt = ot_start_dt + timedelta(minutes=ot_mins)
            else:
                ot_end_dt = pout.replace(second=0, microsecond=0)
                ot_start_dt = ot_end_dt - timedelta(minutes=ot_mins)

            ot_date_str = att.attendance_date.isoformat() if hasattr(att.attendance_date, "isoformat") else str(att.attendance_date)[:10]
            ot_actual_date_str = ot_start_dt.date().isoformat()
            start_hhmm = ot_start_dt.strftime("%H:%M")
            end_hhmm = ot_end_dt.strftime("%H:%M")

            day_tag = "周末/国假" if is_hol else "工作日"
            remark = f"打卡核算加班({day_tag}，打卡{pin.strftime('%H:%M')}~{pout.strftime('%H:%M')}，核算{ot_h}H)"

            existing_form_no = sub_map.get((att.employee_id, ot_date_str), "")
            gaia_ot_h = round(float(att.gaia_overtime_hours or 0), 2)
            already_submitted = bool(existing_form_no or gaia_ot_h > 0)
            before_min_date = bool(min_import_date_str and ot_date_str < min_import_date_str)
            if before_min_date:
                is_elig = False
                elig_reason = f"早于导入起始日({min_import_date_str})"

            if is_elig:
                eligible_cnt += 1
            else:
                ineligible_cnt += 1
            if already_submitted:
                submitted_cnt += 1
            can_submit = is_elig and not already_submitted
            if can_submit:
                ready_cnt += 1
                total_ot_h += ot_h

            records.append({
                "EmpId": att.employee_id,
                "empName": (emp.name if emp else "") or att.employee_id,
                "workshop_code": (emp.workshop_code if emp and emp.workshop_code else (att.gaia_org_name or "-")),
                "job_level": (getattr(emp, "job_level", None) if emp else "") or "-",
                "position": (emp.prod_position or emp.position if emp else "") or "-",
                "shift_code": att.shift_code or "-",
                "is_holiday": is_hol,
                "day_type": day_tag,
                "punch_in": pin.strftime("%Y-%m-%d %H:%M"),
                "punch_out": pout.strftime("%Y-%m-%d %H:%M"),
                "raw_work_hours": round(raw_h, 2),
                "ot_hours": ot_h,
                "OTDate": ot_date_str,
                "OTActualDate": ot_actual_date_str,
                "StartTime": start_hhmm,
                "EndTime": end_hhmm,
                "Remark": remark,
                "is_eligible": is_elig,
                "eligibility_reason": elig_reason,
                "already_submitted": already_submitted,
                "existing_form_no": existing_form_no,
                "gaia_existing_hours": gaia_ot_h,
                "can_auto_select": can_submit,
            })

        return {
            "summary": {
                "total_candidates": len(records),
                "eligible_count": eligible_cnt,
                "ineligible_count": ineligible_cnt,
                "already_submitted_count": submitted_cnt,
                "ready_count": ready_cnt,
                "total_ot_hours": round(total_ot_h, 2),
                "eligible_levels": cfg.get("GAIA_OT_ELIGIBLE_LEVELS", ""),
            },
            "records": records,
        }
    finally:
        db.close()
