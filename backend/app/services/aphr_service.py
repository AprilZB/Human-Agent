import os
import time
import json
import logging
import urllib.request
import urllib.parse
from collections import Counter, defaultdict
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.database import SessionLocal, engine, Base
from app.core.security import DEFAULT_USER_PASSWORD, hash_password
from app.models.master_data import BaseEmployee, BaseEmployeeSkill, BaseWorkshop, BaseWorkshopManager
from app.models.system import SysConfig, SysRole, SysUser
from sqlalchemy import inspect, text

logger = logging.getLogger(__name__)

aphr_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")

DEFAULT_APHR_URL = os.getenv("APHR_BASE_URL", "http://10.11.100.151:8092")
if "aphr.internal" in DEFAULT_APHR_URL:
    DEFAULT_APHR_URL = "http://10.11.100.151:8092"

DEFAULT_CONFIGS = {
    "APHR_BASE_URL": DEFAULT_APHR_URL,
    "APHR_USERNAME": "admin",
    "APHR_PASSWORD": "admin123",
    "APHR_SYNC_ENABLED": "true",
    "APHR_SYNC_INTERVAL_MIN": "1440",
    "APHR_DAILY_SYNC_TIME": "06:30",
    "APHR_LAST_SYNC_TIME": "",
    "APHR_LAST_SYNC_STATUS": "PENDING",
    "APHR_LAST_SYNC_REPORT": "{}",
    "APHR_ATT_SYNC_ENABLED": "true",
    "APHR_ATT_LAST_SYNC_TIME": "",
    "APHR_ATT_LAST_SYNC_STATUS": "PENDING",
    "APHR_ATT_LAST_SYNC_REPORT": "{}",
}

def get_config_dict(db):
    """从 SysConfig 读取 APHR 相关全部配置"""
    configs = db.query(SysConfig).filter(SysConfig.config_key.like("APHR_%")).all()
    res = DEFAULT_CONFIGS.copy()
    for c in configs:
        if c.config_value is not None:
            res[c.config_key] = c.config_value
    return res

def set_config_dict(db, new_configs):
    """保存 APHR 相关配置到 SysConfig"""
    for k, v in new_configs.items():
        if not k.startswith("APHR_"):
            continue
        c = db.query(SysConfig).filter(SysConfig.config_key == k).first()
        if c:
            c.config_value = str(v)
        else:
            c = SysConfig(config_key=k, config_value=str(v), description=f"APHR对接配置 - {k}")
            db.add(c)
    db.commit()

def get_aphr_token(base_url, username, password):
    """登录 APHR 获取 JWT Access Token"""
    clean_url = base_url.rstrip('/')
    login_url = f"{clean_url}/api/v1/login/access-token"
    data = urllib.parse.urlencode({"username": username, "password": password}).encode("utf-8")
    req = urllib.request.Request(
        login_url,
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return body.get("access_token")
    except urllib.error.HTTPError as e:
        err_msg = e.read().decode("utf-8", errors="ignore")
        raise Exception(f"APHR登录鉴权失败 (HTTP {e.code}): {err_msg}")
    except Exception as e:
        raise Exception(f"无法连接到 APHR 服务 ({login_url}): {str(e)}")

def test_aphr_connection(base_url, username, password):
    """测试 APHR 连通性并获取基本统计"""
    t0 = time.time()
    token = get_aphr_token(base_url, username, password)
    latency_ms = int((time.time() - t0) * 1000)
    
    clean_url = base_url.rstrip('/')
    headers = {"Authorization": f"Bearer {token}"}
    
    # 获取 APHR 员工总数
    emp_url = f"{clean_url}/api/v1/employees?limit=1"
    req_emp = urllib.request.Request(emp_url, headers=headers)
    total_employees = 0
    with urllib.request.urlopen(req_emp, timeout=10) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        total_employees = body.get("total", 0)

    return {
        "success": True,
        "latency_ms": latency_ms,
        "total_employees": total_employees
    }

def fetch_all_aphr_employees(base_url, token):
    """从 APHR 分批次抓取全量员工列表"""
    clean_url = base_url.rstrip('/')
    headers = {"Authorization": f"Bearer {token}"}
    all_employees = []
    
    skip = 0
    limit = 1000
    while True:
        url = f"{clean_url}/api/v1/employees?skip={skip}&limit={limit}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("items", [])
            total = data.get("total", len(items))
            all_employees.extend(items)
            if len(all_employees) >= total or not items:
                break
            skip += limit
            
    return all_employees

def fetch_aphr_health_certs(base_url, token):
    """抓取 APHR 健康证状态与有效期映射: { employee_id: (status, expiry_date) }"""
    clean_url = base_url.rstrip('/')
    headers = {"Authorization": f"Bearer {token}"}
    health_map = {}
    try:
        skip = 0
        limit = 5000
        while True:
            url = f"{clean_url}/api/v1/settings/health-certs?skip={skip}&limit={limit}"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                items = data.get("items", []) if isinstance(data, dict) else data
                total = data.get("total", len(items)) if isinstance(data, dict) else len(items)
                for item in items:
                    eid = str(item.get("employee_id") or "").strip()
                    status = item.get("status") or "无健康证"
                    exp = _parse_date_safe(item.get("expiry_date") or item.get("end_date"))
                    if eid:
                        health_map[eid] = (status, exp)
                if skip + len(items) >= total or not items:
                    break
                skip += limit
    except Exception as e:
        logger.warning(f"获取 APHR 健康证列表异常: {e}")
    return health_map

def _parse_date_safe(val):
    if not val:
        return None
    s = str(val).strip()[:10]
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None


def fetch_aphr_work_permits(base_url, token):
    """
    从 APHR 上岗证【正式台账】(/api/v1/settings/work-permits) 分页全量拉取上岗证数据。
    返回 (permit_status_map, valid_skills_by_emp):
      - permit_status_map: { employee_id: "有效" | "过期" }
      - valid_skills_by_emp: {
            employee_id: [
                {
                    "position_name": 本系统岗位名称,
                    "position_nature": 岗位性质 ("关键"/"一般工序"),
                    "workshop_name": 本系统所属车间,
                    "end_date": date | None,
                    "status": "有效",
                    "aphr_permit_id": int | None,
                }, ...
            ]
        }
    规则：
      1. 严格以正式台账为准，无上岗证或无有效上岗证则没有任何技能；
      2. 支持一人拥有多个车间的多个不同技能；
      3. 同一人同一 (所属车间, 本系统岗位名称) 若有多条有效记录，保留有效期最新的一条（同有效期优先“关键”）。
    """
    clean_url = base_url.rstrip('/')
    headers = {"Authorization": f"Bearer {token}"}
    all_items = []
    skip = 0
    limit = 5000
    while True:
        url = f"{clean_url}/api/v1/settings/work-permits?skip={skip}&limit={limit}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("items", []) if isinstance(data, dict) else data
            total = data.get("total", len(items)) if isinstance(data, dict) else len(items)
            all_items.extend(items)
            if len(all_items) >= total or not items:
                break
            skip += limit

    permit_status_map = {}
    dedup_valid = {}  # (eid, workshop_name, position_name) -> record dict

    for item in all_items:
        eid = str(item.get("employee_id") or "").strip()
        if not eid:
            continue
        status = str(item.get("status") or "").strip() or "无效"
        # 状态优先级：只要存在至少一条“有效”，即为“有效”
        if status == "有效":
            permit_status_map[eid] = "有效"
        elif eid not in permit_status_map:
            permit_status_map[eid] = status

        if status != "有效":
            continue

        pos_name = str(item.get("position_name") or "").strip()
        if not pos_name:
            continue
        pos_nature = str(item.get("position_nature") or "").strip() or "一般工序"
        ws_name = str(item.get("workshop_name") or "").strip()
        end_date_obj = _parse_date_safe(item.get("end_date"))
        end_date_key = end_date_obj.strftime("%Y-%m-%d") if end_date_obj else ""
        nature_rank = 1 if pos_nature == "关键" else 0
        permit_id = item.get("id")

        rec = {
            "employee_id": eid,
            "position_name": pos_name,
            "position_nature": pos_nature,
            "workshop_name": ws_name,
            "end_date": end_date_obj,
            "status": "有效",
            "aphr_permit_id": permit_id,
            "_rank": (end_date_key, nature_rank, int(permit_id or 0)),
        }
        dkey = (eid, ws_name, pos_name)
        prev = dedup_valid.get(dkey)
        if prev is None or rec["_rank"] > prev["_rank"]:
            dedup_valid[dkey] = rec

    valid_skills_by_emp = {}
    for rec in dedup_valid.values():
        rec.pop("_rank", None)
        valid_skills_by_emp.setdefault(rec["employee_id"], []).append(rec)

    for eid, skill_list in valid_skills_by_emp.items():
        skill_list.sort(key=lambda x: (x["workshop_name"], 0 if x["position_nature"] == "关键" else 1, x["position_name"]))

    return permit_status_map, valid_skills_by_emp


def fetch_aphr_dept_managers(base_url, token):
    """从 APHR 部门树 (/api/v1/departments/tree) 抓取显式配置的部门负责人映射: { dept_id: manager_id }"""
    clean_url = base_url.rstrip('/')
    headers = {"Authorization": f"Bearer {token}"}
    dept_mgr_map = {}
    try:
        url = f"{clean_url}/api/v1/departments/tree"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            tree = json.loads(resp.read().decode("utf-8"))
        def _walk(nodes):
            for n in nodes or []:
                did = n.get("id")
                mid = n.get("manager_id")
                if did is not None and mid is not None and str(mid).strip():
                    dept_mgr_map[did] = str(mid).strip()
                _walk(n.get("children"))
        if isinstance(tree, list):
            _walk(tree)
    except Exception as e:
        logger.warning(f"获取 APHR 部门树异常: {e}")
    return dept_mgr_map


def fetch_aphr_frontline_matrix(base_url, token):
    """
    从 APHR 一线矩阵 (/api/v1/matrix/frontline) 分页拉取正式审批链配置：
    返回 { employee_id: { dept_approver_id, dept_approver_name, bu_head_id, bu_head_name, evaluator_id, evaluator_name } }
    """
    clean_url = base_url.rstrip('/')
    headers = {"Authorization": f"Bearer {token}"}
    fl_map = {}
    try:
        skip = 0
        limit = 1000
        while True:
            url = f"{clean_url}/api/v1/matrix/frontline?skip={skip}&limit={limit}"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                items = data.get("items", []) if isinstance(data, dict) else data
                total = data.get("total", len(items)) if isinstance(data, dict) else len(items)
                for item in items:
                    eid = str(item.get("employee_id") or "").strip()
                    if not eid:
                        continue
                    fl_map[eid] = {
                        "dept_approver_id": str(item.get("dept_approver_id") or "").strip() or None,
                        "dept_approver_name": str(item.get("dept_approver_name") or "").strip() or None,
                        "bu_head_id": str(item.get("bu_head_id") or "").strip() or None,
                        "bu_head_name": str(item.get("bu_head_name") or "").strip() or None,
                        "evaluator_id": str(item.get("evaluator_id") or "").strip() or None,
                        "evaluator_name": str(item.get("evaluator_name") or "").strip() or None,
                    }
                if skip + len(items) >= total or not items:
                    break
                skip += limit
    except Exception as e:
        logger.warning(f"获取 APHR 一线审批矩阵异常: {e}")
    return fl_map


def _resolve_org_leadership(raw_employees, dept_tree_mgr_map, frontline_map):
    """
    基于 APHR 全量员工 + 部门树 manager_id + 一线审批矩阵，统一解析每个员工的：
      - direct_manager_id（规范化为统一工号） / direct_manager_name
      - department_head_id / department_head_name（三级优先级：部门树显式配置 -> 一线矩阵正式审批人 -> 汇报链同部门最高负责人）
      - bu_head_id / bu_head_name（一线矩阵 -> 部门/事业部汇总 -> 部门负责人的直属上级）
    同时返回用于权限自动判定的在职负责人集合：
      - active_dept_head_ids, active_bu_head_ids, active_prod_mgr_ids
    """
    emp_meta = {}
    ad_to_eid = {}

    for item in raw_employees:
        eid = str(item.get("employee_id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not eid or not name:
            continue
        status = str(item.get("status") or "在职").strip()
        ad = str(item.get("ad_account") or "").strip()
        dept_name = ""
        if item.get("department_path"):
            dept_name = str(item.get("department_path")).strip()
        elif isinstance(item.get("department"), dict):
            dept_name = str(item["department"].get("name") or "").strip()
        dept_id = item.get("department_id")
        if dept_id is None and isinstance(item.get("department"), dict):
            dept_id = item["department"].get("id")
        emp_meta[eid] = {
            "eid": eid,
            "name": name,
            "status": status,
            "ad": ad,
            "dept_id": dept_id,
            "dept_name": dept_name,
            "raw_mgr_id": str(item.get("direct_manager_id") or "").strip() or None,
            "raw_mgr_name": str(item.get("direct_manager_name") or "").strip() or None,
        }
        if ad:
            ad_key = ad.lower()
            prev = ad_to_eid.get(ad_key)
            if not prev or (status == "在职" and emp_meta[prev]["status"] != "在职"):
                ad_to_eid[ad_key] = eid

    def _resolve_person(raw_id, fallback_name=None):
        rid = str(raw_id or "").strip()
        if not rid:
            return None, (str(fallback_name).strip() if fallback_name else None)
        if rid in emp_meta:
            m = emp_meta[rid]
            return m["eid"], (str(fallback_name).strip() if fallback_name else m["name"])
        mapped = ad_to_eid.get(rid.lower())
        if mapped:
            m = emp_meta[mapped]
            return m["eid"], (str(fallback_name).strip() if fallback_name else m["name"])
        return rid, (str(fallback_name).strip() if fallback_name else None)

    # 1. 规范化直属上级 ID -> 工号
    for eid, meta in emp_meta.items():
        mgr_id, mgr_name = _resolve_person(meta["raw_mgr_id"], meta["raw_mgr_name"])
        meta["mgr_id"] = mgr_id
        meta["mgr_name"] = mgr_name

    # 2. 汇总一线审批矩阵中各部门的部门负责人与事业部负责人分布（优先统计在职员工）
    dept_fl_approvers = defaultdict(Counter)
    dept_fl_bu_heads = defaultdict(Counter)
    bu_fl_heads = defaultdict(Counter)

    for eid, fl in frontline_map.items():
        meta = emp_meta.get(eid)
        if not meta or not meta["dept_name"]:
            continue
        weight = 10 if meta["status"] == "在职" else 1
        dname = meta["dept_name"]
        bu_prefix = dname.split(" - ")[0].strip()
        if fl.get("dept_approver_id") or fl.get("dept_approver_name"):
            aid, aname = _resolve_person(fl.get("dept_approver_id"), fl.get("dept_approver_name"))
            if aid or aname:
                dept_fl_approvers[dname][(aid, aname)] += weight
        if fl.get("bu_head_id") or fl.get("bu_head_name"):
            bid, bname = _resolve_person(fl.get("bu_head_id"), fl.get("bu_head_name"))
            if bid or bname:
                dept_fl_bu_heads[dname][(bid, bname)] += weight
                if bu_prefix:
                    bu_fl_heads[bu_prefix][(bid, bname)] += weight

    def _get_chain(start_eid, max_hops=12):
        chain = []
        seen = set()
        cur = start_eid
        for _ in range(max_hops):
            if not cur or cur in seen or cur not in emp_meta:
                break
            seen.add(cur)
            chain.append(cur)
            cur = emp_meta[cur].get("mgr_id")
        return chain

    # 3. 逐人解析部门负责人与事业部负责人
    resolved = {}
    dept_head_sub_counts = Counter()
    bu_head_sub_counts = Counter()
    prod_mgr_sub_counts = Counter()

    for eid, meta in emp_meta.items():
        dname = meta["dept_name"]
        did = meta["dept_id"]
        bu_prefix = dname.split(" - ")[0].strip() if dname else ""
        fl = frontline_map.get(eid) or {}
        chain = _get_chain(eid)

        # --- 部门负责人 ---
        dh_id, dh_name = None, None
        if did is not None and did in dept_tree_mgr_map:
            dh_id, dh_name = _resolve_person(dept_tree_mgr_map[did])
        elif fl.get("dept_approver_id") or fl.get("dept_approver_name"):
            dh_id, dh_name = _resolve_person(fl.get("dept_approver_id"), fl.get("dept_approver_name"))
        elif dname and dname in dept_fl_approvers:
            known_approver_ids = {k[0] for k in dept_fl_approvers[dname].keys() if k[0]}
            matched_in_chain = next((anc for anc in chain if anc in known_approver_ids), None)
            if matched_in_chain:
                dh_id, dh_name = matched_in_chain, emp_meta[matched_in_chain]["name"]
            else:
                dh_id, dh_name = dept_fl_approvers[dname].most_common(1)[0][0]
        elif dname:
            # 沿汇报链向上寻找同一部门的最高层级人员作为部门负责人
            same_dept_ancestors = [
                anc for anc in chain
                if emp_meta[anc]["dept_name"] == dname
                and (meta["status"] != "在职" or emp_meta[anc]["status"] == "在职")
            ]
            if same_dept_ancestors:
                top_anc = same_dept_ancestors[-1]
                dh_id, dh_name = top_anc, emp_meta[top_anc]["name"]

        # --- 事业部/分管负责人 ---
        bh_id, bh_name = None, None
        if fl.get("bu_head_id") or fl.get("bu_head_name"):
            bh_id, bh_name = _resolve_person(fl.get("bu_head_id"), fl.get("bu_head_name"))
        elif dname and dname in dept_fl_bu_heads:
            bh_id, bh_name = dept_fl_bu_heads[dname].most_common(1)[0][0]
        elif bu_prefix and bu_prefix in bu_fl_heads:
            bh_id, bh_name = bu_fl_heads[bu_prefix].most_common(1)[0][0]
        elif dh_id and dh_id in emp_meta:
            dm_id = emp_meta[dh_id].get("mgr_id")
            dm_name = emp_meta[dh_id].get("mgr_name")
            if dm_id and dm_id != dh_id:
                bh_id, bh_name = dm_id, dm_name

        resolved[eid] = {
            "direct_manager_id": meta["mgr_id"],
            "direct_manager_name": meta["mgr_name"],
            "department_head_id": dh_id,
            "department_head_name": dh_name,
            "bu_head_id": bh_id,
            "bu_head_name": bh_name,
        }

        if meta["status"] == "在职":
            if dh_id:
                dept_head_sub_counts[dh_id] += 1
            if bh_id:
                bu_head_sub_counts[bh_id] += 1
            is_prod_emp = any(k in dname for k in PRODUCTION_DEPT_KEYWORDS) and not any(
                ex in dname for ex in NON_PRODUCTION_EXCLUDE_KEYWORDS
            )
            if is_prod_emp and meta["mgr_id"] and meta["mgr_id"] != eid:
                prod_mgr_sub_counts[meta["mgr_id"]] += 1

    # 显式来自 APHR 矩阵/部门树 或 负责 >= 2 名在职员工者识别为部门/事业部负责人
    explicit_dh_ids = {k[0] for c in dept_fl_approvers.values() for k in c.keys() if k[0]}
    explicit_bh_ids = {k[0] for c in dept_fl_bu_heads.values() for k in c.keys() if k[0]}
    active_dept_head_ids = {
        eid for eid, cnt in dept_head_sub_counts.items()
        if cnt >= 2 or eid in explicit_dh_ids
    }
    active_bu_head_ids = {
        eid for eid, cnt in bu_head_sub_counts.items()
        if cnt >= 2 or eid in explicit_bh_ids
    }
    active_prod_mgr_ids = {eid for eid, cnt in prod_mgr_sub_counts.items() if cnt >= 1}

    return resolved, active_dept_head_ids, active_bu_head_ids, active_prod_mgr_ids

BUILTIN_ROLES = [
    {
        "role_code": "SYS_ADMIN",
        "role_name": "系统管理员",
        "description": "拥有系统配置、用户与角色授权、APHR/钉钉/大模型集成及全局管理权限",
        "data_scope": "ALL",
        "menu_permissions": [
            "dashboard", "dispatch", "report:production", "report:overtime",
            "grading", "data", "settings", "knowledge",
            "self:output", "self:attendance", "self:performance",
        ],
        "allow_login": True,
        "is_system": True,
        "sort_order": 1,
    },
    {
        "role_code": "PLANT_DIRECTOR",
        "role_name": "厂长 / 事业部总经理",
        "description": "全厂及跨车间全局指挥舱视角，可查看所有报表、主数据与系统配置",
        "data_scope": "ALL",
        "menu_permissions": [
            "dashboard", "dispatch", "report:production", "report:overtime",
            "grading", "data", "settings", "knowledge",
        ],
        "allow_login": True,
        "is_system": True,
        "sort_order": 2,
    },
    {
        "role_code": "EXECUTIVE_VIEWER",
        "role_name": "高层管理者 (指标观察员)",
        "description": "面向非生产部门高层管理者（总裁/副总裁/总监等），开放全厂看板与核心运营指标查看",
        "data_scope": "ALL",
        "menu_permissions": [
            "dashboard", "report:production", "report:overtime", "grading", "knowledge",
        ],
        "allow_login": True,
        "is_system": True,
        "sort_order": 3,
    },
    {
        "role_code": "WORKSHOP_MANAGER",
        "role_name": "车间经理",
        "description": "生产部门经理角色，统筹本车间排产、派工、异常协调与绩效考评",
        "data_scope": "WORKSHOP",
        "menu_permissions": [
            "dashboard", "dispatch", "report:production", "report:overtime", "grading", "knowledge",
        ],
        "allow_login": True,
        "is_system": True,
        "sort_order": 4,
    },
    {
        "role_code": "TEAM_LEADER",
        "role_name": "班组长 / 生产主管",
        "description": "生产一线班组长与主管角色，负责现场派工、报工、人员调度与每日考评",
        "data_scope": "TEAM",
        "menu_permissions": [
            "dashboard", "dispatch", "report:production", "report:overtime", "grading", "knowledge",
        ],
        "allow_login": True,
        "is_system": True,
        "sort_order": 5,
    },
    {
        "role_code": "DATA_ADMIN",
        "role_name": "数据管理员",
        "description": "负责 BOM、工艺路线、物料、设备、技能矩阵等主数据维护与知识库维护",
        "data_scope": "ALL",
        "menu_permissions": ["data", "knowledge"],
        "allow_login": True,
        "is_system": True,
        "sort_order": 6,
    },
    {
        "role_code": "EMPLOYEE",
        "role_name": "普通员工 (自助平台预留)",
        "description": "面向一线员工自助查询个人产量、出勤与绩效；默认关闭登录，待员工自助平台开放后可一键启用",
        "data_scope": "SELF",
        "menu_permissions": ["self:output", "self:attendance", "self:performance", "knowledge"],
        "allow_login": False,
        "is_system": True,
        "sort_order": 7,
    },
]

PRODUCTION_DEPT_KEYWORDS = ("生产部", "生产车间", "车间", "注塑中心", "产线", "包装组", "装配组")
NON_PRODUCTION_EXCLUDE_KEYWORDS = ("智能制造", "生产计划", "供应链", "品质", "质量", "研发", "人力", "财务", "行政", "业务拓展")
EXECUTIVE_TITLE_KEYWORDS = ("总经理", "副总经理", "总裁", "副总裁", "厂长", "总监", "CEO", "COO", "VP")
EXECUTIVE_DEPT_KEYWORDS = ("总经理办公室", "General Manager Office", "总裁办")


def classify_employee_access(
    dept_name: str,
    position: str,
    job_title: str,
    is_bu_head: bool = False,
    is_dept_head: bool = False,
    is_prod_manager: bool = False,
):
    """
    根据 APHR 部门、岗位与审批汇报关系（事业部负责人/部门负责人/直属上级）自动判定：
    1. 是否生产部门 (is_production_dept)
    2. 系统角色 (role)
    3. 默认是否允许登录 (can_login)
    规则：
    - 高层管理者或事业部负责人：开放登录，生产/厂长/事业部负责人给 PLANT_DIRECTOR，其他高管给 EXECUTIVE_VIEWER
    - 生产部门管理人员（经理或部门负责人 -> WORKSHOP_MANAGER；主管/班组长或名下有在职生产下属的直属上级 -> TEAM_LEADER）：允许登录
    - 非生产部门但直接管理在职生产下属的人员 -> TEAM_LEADER，允许登录
    - 普通一线员工 & 非生产部门普通人员：默认 EMPLOYEE，can_login=False（等待管理员授权或后续开放员工自助平台）
    """
    dept = (dept_name or "").strip()
    pos = f"{position or ''} {job_title or ''}".strip()

    is_prod = any(k in dept for k in PRODUCTION_DEPT_KEYWORDS) and not any(
        ex in dept for ex in NON_PRODUCTION_EXCLUDE_KEYWORDS
    )
    is_exec = any(k in pos for k in EXECUTIVE_TITLE_KEYWORDS) or any(
        k in dept for k in EXECUTIVE_DEPT_KEYWORDS
    )

    if is_exec or is_bu_head:
        if is_prod or "厂长" in pos or is_bu_head:
            return is_prod, "PLANT_DIRECTOR", True
        return is_prod, "EXECUTIVE_VIEWER", True

    if is_prod:
        if "经理" in pos or is_dept_head:
            return True, "WORKSHOP_MANAGER", True
        if any(k in pos for k in ("主管", "班长", "组长", "领班", "线长")) or is_prod_manager:
            return True, "TEAM_LEADER", True
        return True, "EMPLOYEE", False

    if is_prod_manager:
        return False, "TEAM_LEADER", True

    # 非生产部门普通人员：默认不可登录，保留管理员手动授权口子
    return False, "EMPLOYEE", False


def _infer_user_role(position: str, job_title: str, dept_name: str = "") -> str:
    _, role, _ = classify_employee_access(dept_name, position, job_title)
    return role


def ensure_auth_tables_and_columns():
    """幂等确保 base_employee、sys_role、sys_user 表与扩展字段已创建，并初始化内置角色与默认管理员"""
    try:
        insp = inspect(engine)
        tables = set(insp.get_table_names())

        if "base_employee" in tables:
            existing_cols = {c["name"] for c in insp.get_columns("base_employee")}
            alter_defs = [
                ("ad_account", "VARCHAR(100) NULL COMMENT '域账号'"),
                ("phone", "VARCHAR(50) NULL COMMENT '手机号'"),
                ("email", "VARCHAR(150) NULL COMMENT '邮箱'"),
                ("dingtalk_userid", "VARCHAR(100) NULL COMMENT '钉钉UserID'"),
                ("job_title", "VARCHAR(100) NULL COMMENT '职务'"),
                ("health_cert_expiry", "DATE NULL COMMENT '健康证有效期至（APHR同步）'"),
                ("department_head_name", "VARCHAR(100) NULL COMMENT '部门负责人姓名（APHR同步，用于流程审批与权限控制）'"),
                ("department_head_id", "VARCHAR(50) NULL COMMENT '部门负责人工号（APHR同步）'"),
                ("bu_head_name", "VARCHAR(100) NULL COMMENT '事业部负责人姓名（APHR同步）'"),
                ("bu_head_id", "VARCHAR(50) NULL COMMENT '事业部负责人工号（APHR同步）'"),
            ]
            with engine.begin() as conn:
                for col_name, col_ddl in alter_defs:
                    if col_name not in existing_cols:
                        conn.execute(text(f"ALTER TABLE base_employee ADD COLUMN {col_name} {col_ddl}"))
                        logger.info(f"已为 base_employee 自动补充字段: {col_name}")
                # 为审批链关联列补建索引（幂等）
                existing_idx = {ix["name"] for ix in insp.get_indexes("base_employee")}
                for idx_name, col_name in [
                    ("idx_base_emp_direct_mgr", "direct_manager_id"),
                    ("idx_base_emp_dept_head", "department_head_id"),
                    ("idx_base_emp_bu_head", "bu_head_id"),
                ]:
                    if idx_name not in existing_idx:
                        try:
                            conn.execute(text(f"CREATE INDEX {idx_name} ON base_employee ({col_name})"))
                        except Exception:
                            pass
                # 扩宽 workshop_code 以支持一人跨多车间（逗号分隔）并补全注释
                conn.execute(text(
                    "ALTER TABLE base_employee "
                    "MODIFY COLUMN workshop_code VARCHAR(255) NULL COMMENT '所属车间（由APHR有效上岗证汇总，支持多车间逗号分隔）', "
                    "MODIFY COLUMN skills JSON NULL COMMENT '个人有效上岗证技能名称列表（无有效上岗证则为空）'"
                ))

        # 创建 base_employee_skill、sys_role 与 sys_user 表（若不存在）
        BaseEmployeeSkill.__table__.create(bind=engine, checkfirst=True)
        SysRole.__table__.create(bind=engine, checkfirst=True)
        SysUser.__table__.create(bind=engine, checkfirst=True)

        # 为已存在的 sys_user 补充权限控制列并扩宽 workshop_code
        insp = inspect(engine)
        if "sys_user" in insp.get_table_names():
            user_cols = {c["name"] for c in insp.get_columns("sys_user")}
            user_alter_defs = [
                ("is_production_dept", "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否生产部门'"),
                ("can_login", "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否允许登录'"),
                ("role_locked", "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '角色/权限人工锁定'"),
            ]
            with engine.begin() as conn:
                for col_name, col_ddl in user_alter_defs:
                    if col_name not in user_cols:
                        conn.execute(text(f"ALTER TABLE sys_user ADD COLUMN {col_name} {col_ddl}"))
                        logger.info(f"已为 sys_user 自动补充字段: {col_name}")
                conn.execute(text(
                    "ALTER TABLE sys_user MODIFY COLUMN workshop_code VARCHAR(255) NULL COMMENT '所属车间'"
                ))

        db = SessionLocal()
        try:
            # 1. 初始化内置角色
            for r_def in BUILTIN_ROLES:
                existing_role = db.query(SysRole).filter(SysRole.role_code == r_def["role_code"]).first()
                if not existing_role:
                    db.add(SysRole(**r_def))
            db.commit()

            # 2. 确保默认管理员账号 admin 存在
            admin_user = db.query(SysUser).filter(SysUser.username == "admin").first()
            if not admin_user:
                admin_user = SysUser(
                    username="admin",
                    employee_id="SYS_ADMIN",
                    name="系统管理员",
                    hashed_password=hash_password(DEFAULT_USER_PASSWORD),
                    role="SYS_ADMIN",
                    department_name="智能制造部",
                    position="系统管理员",
                    is_production_dept=False,
                    can_login=True,
                    role_locked=True,
                    is_active=True,
                )
                db.add(admin_user)
            else:
                admin_user.role = "SYS_ADMIN"
                admin_user.can_login = True
                admin_user.role_locked = True
                admin_user.is_active = True

            # 3. 若 zhangb9 已存在且尚未人工锁定，默认授予系统管理员权限
            zb = db.query(SysUser).filter(SysUser.username == "zhangb9").first()
            if zb and not zb.role_locked:
                zb.role = "SYS_ADMIN"
                zb.can_login = True
                zb.role_locked = True
            db.commit()
        finally:
            db.close()
    except Exception as e:
        logger.error(f"初始化认证表结构异常: {e}")


def _compute_db_leadership_sets(emp_list):
    """基于本地 base_employee 表计算在职部门负责人、事业部负责人、生产直属上级集合"""
    dh_counts = Counter()
    bh_counts = Counter()
    prod_mgr_counts = Counter()
    for e in emp_list:
        if (e.status or "在职") != "在职":
            continue
        if e.department_head_id:
            dh_counts[e.department_head_id] += 1
        if e.bu_head_id:
            bh_counts[e.bu_head_id] += 1
        dname = e.department_name or ""
        is_prod_emp = any(k in dname for k in PRODUCTION_DEPT_KEYWORDS) and not any(
            ex in dname for ex in NON_PRODUCTION_EXCLUDE_KEYWORDS
        )
        if is_prod_emp and e.direct_manager_id and e.direct_manager_id != e.employee_id:
            prod_mgr_counts[e.direct_manager_id] += 1
    active_dh = {eid for eid, cnt in dh_counts.items() if cnt >= 2}
    active_bh = {eid for eid, cnt in bh_counts.items() if cnt >= 2}
    active_pm = {eid for eid, cnt in prod_mgr_counts.items() if cnt >= 1}
    return active_dh, active_bh, active_pm


def get_employee_approval_chain(db, employee_id: str):
    """
    获取员工标准三级汇报/审批链：
    - 优先读取所属车间的独立管理矩阵汇报线（直属主管 -> 直属经理 -> 部门负责人，为空自动跳过）；
    - 若员工未归属正式车间（如非生产部门），则回退到 APHR 原生汇报链。
    """
    emp = db.query(BaseEmployee).filter(BaseEmployee.employee_id == employee_id).first()
    if not emp:
        return None

    # 优先走正式车间三级汇报线（需求 4：直属主管 -> 直属经理 -> 部门负责人，为空跳过）
    emp_ws = (emp.workshop_code or "").split(",")[0].strip() if emp.workshop_code else ""
    if emp_ws:
        ws_obj = db.query(BaseWorkshop).filter(BaseWorkshop.workshop_code == emp_ws).first()
        if ws_obj:
            from app.services.workshop_ledger_service import get_workshop_reporting_chain
            ws_chain = get_workshop_reporting_chain(db, workshop_code=emp_ws, employee_id=emp.employee_id)
            return {
                "source": "WORKSHOP_MATRIX",
                "employee": {
                    "employee_id": emp.employee_id,
                    "name": emp.name,
                    "status": emp.status or "在职",
                    "department_name": emp.prod_dept_name or emp.department_name or "",
                    "workshop_code": emp.workshop_code or "",
                    "position": emp.prod_position or emp.position or "",
                    "cost_center": emp.cost_center or "",
                },
                "direct_leaders": ws_chain["direct_leaders"],
                "supervisor": ws_chain["supervisor"],
                "manager": ws_chain["manager"],
                "dept_head": ws_chain["dept_head"],
                # 兼容旧前端字段名
                "direct_manager": ws_chain["supervisor"] or ws_chain["manager"],
                "department_head": ws_chain["dept_head"],
                "bu_head": None,
                "steps": ws_chain["steps"],
            }

    lookup_ids = {
        x for x in (emp.direct_manager_id, emp.department_head_id, emp.bu_head_id) if x
    }
    person_map = {}
    if lookup_ids:
        rows = db.query(BaseEmployee).filter(
            (BaseEmployee.employee_id.in_(lookup_ids)) | (BaseEmployee.ad_account.in_(lookup_ids))
        ).all()
        for r in rows:
            person_map[r.employee_id] = r
            if r.ad_account:
                person_map[r.ad_account.lower()] = r

    def _pack(pid, pname):
        if not pid and not pname:
            return None
        obj = person_map.get(pid) or (person_map.get(pid.lower()) if pid else None)
        if obj:
            return {
                "employee_id": obj.employee_id,
                "name": obj.name,
                "ad_account": obj.ad_account or "",
                "dingtalk_userid": obj.dingtalk_userid or "",
                "department_name": obj.department_name or "",
                "position": obj.position or "",
            }
        return {
            "employee_id": pid or "",
            "name": pname or "",
            "ad_account": "",
            "dingtalk_userid": "",
            "department_name": "",
            "position": "",
        }

    direct_mgr = _pack(emp.direct_manager_id, emp.direct_manager_name)
    dept_head = _pack(emp.department_head_id, emp.department_head_name)
    bu_head = _pack(emp.bu_head_id, emp.bu_head_name)

    steps = []
    seen_eids = set()
    for role_code, role_label, person in [
        ("direct_manager", "直属上级", direct_mgr),
        ("department_head", "部门负责人", dept_head),
        ("bu_head", "事业部/分管负责人", bu_head),
    ]:
        if not person:
            continue
        key = person["employee_id"] or person["name"]
        if key == emp.employee_id or key in seen_eids:
            continue
        seen_eids.add(key)
        steps.append({
            "level": len(steps) + 1,
            "role": role_code,
            "role_label": role_label,
            **person,
        })

    return {
        "employee": {
            "employee_id": emp.employee_id,
            "name": emp.name,
            "status": emp.status or "在职",
            "department_name": emp.department_name or "",
            "workshop_code": emp.workshop_code or "",
            "position": emp.position or "",
        },
        "direct_manager": direct_mgr,
        "department_head": dept_head,
        "bu_head": bu_head,
        "steps": steps,
    }


def get_user_managed_scope(db, employee_id: str):
    """获取用户在车间管理矩阵及组织中的管辖权限范围（优先读取 base_workshop_manager 多车间矩阵）"""
    if not employee_id:
        return {
            "is_direct_manager": False,
            "is_department_head": False,
            "is_bu_head": False,
            "direct_subordinate_count": 0,
            "department_member_count": 0,
            "managed_departments": [],
            "managed_workshops": [],
            "manage_levels": [],
        }

    # 1. 优先从车间管理矩阵读取管辖范围（原生支持多车间、多事业部、多组长）
    matrix_rows = (
        db.query(BaseWorkshopManager)
        .filter(BaseWorkshopManager.employee_id == employee_id)
        .all()
    )
    if matrix_rows:
        managed_ws = sorted({r.workshop_code for r in matrix_rows if r.workshop_code})
        levels = sorted({r.manage_level for r in matrix_rows if r.manage_level})
        ws_objs = (
            db.query(BaseWorkshop)
            .filter(BaseWorkshop.workshop_code.in_(managed_ws))
            .all()
            if managed_ws
            else []
        )
        managed_depts = set()
        for w in ws_objs:
            for bu in (w.business_units or "").split(","):
                if bu.strip():
                    managed_depts.add(bu.strip())

        ws_emp_count = (
            db.query(BaseEmployee)
            .filter(
                BaseEmployee.status == "在职",
                BaseEmployee.workshop_code.in_(managed_ws),
            )
            .count()
            if managed_ws
            else 0
        )
        return {
            "is_direct_manager": "DIRECT_LEADER" in levels or "SUPERVISOR" in levels or "MANAGER" in levels,
            "is_department_head": "DEPT_HEAD" in levels,
            "is_bu_head": "DEPT_HEAD" in levels,
            "direct_subordinate_count": ws_emp_count,
            "department_member_count": ws_emp_count,
            "bu_member_count": ws_emp_count if "DEPT_HEAD" in levels else 0,
            "managed_departments": sorted(managed_depts),
            "managed_workshops": managed_ws,
            "manage_levels": levels,
        }

    # 2. 非矩阵人员回退 APHR 组织树统计
    emp = db.query(BaseEmployee).filter(BaseEmployee.employee_id == employee_id).first()
    match_keys = [employee_id]
    if emp and emp.ad_account:
        match_keys.append(emp.ad_account)

    active_emps = db.query(BaseEmployee).filter(BaseEmployee.status == "在职").all()
    direct_subs = []
    dept_members = []
    bu_members = []
    managed_depts = set()
    managed_ws = set()

    for e in active_emps:
        is_direct = e.direct_manager_id in match_keys and e.employee_id != employee_id
        is_dh = e.department_head_id == employee_id
        is_bh = e.bu_head_id == employee_id
        if is_direct:
            direct_subs.append(e)
        if is_dh:
            dept_members.append(e)
            if e.department_name:
                managed_depts.add(e.department_name)
        if is_bh:
            bu_members.append(e)
            if e.department_name:
                managed_depts.add(e.department_name)
        if is_direct or is_dh or is_bh:
            if e.workshop_code:
                for ws in str(e.workshop_code).split(","):
                    ws = ws.strip()
                    if ws:
                        managed_ws.add(ws)

    return {
        "is_direct_manager": len(direct_subs) > 0,
        "is_department_head": len(dept_members) > 0,
        "is_bu_head": len(bu_members) > 0,
        "direct_subordinate_count": len(direct_subs),
        "department_member_count": len(dept_members),
        "bu_member_count": len(bu_members),
        "managed_departments": sorted(managed_depts),
        "managed_workshops": sorted(managed_ws),
        "manage_levels": [],
    }


def resolve_operator_personnel_scope(db, user=None, requested_workshop: str = None):
    """
    解析当前操作者的人员可见/可派工权限范围（以正式车间管理矩阵 base_workshop_manager 为第一真相源）：
    - SYS_ADMIN / DATA_ADMIN / EXECUTIVE_VIEWER：全局覆盖（可看所有正式车间，支持按 requested_workshop 下钻）。
    - PLANT_DIRECTOR（部门负责人）：管辖其在车间管理矩阵内绑定的全部车间；若未配置矩阵限定则全厂覆盖。
    - WORKSHOP_MANAGER（直属主管/直属经理）：管辖其在车间管理矩阵内绑定的全部车间与人员（支持跨多车间、多事业部）。
    - TEAM_LEADER（直接组长/班组长）：可查看并派工其所属/管辖车间内的全部作业员与在职人员（不分班组；一人多车间可切换）。
    - EMPLOYEE：仅限本人所属车间（无车间则仅本人）。
    """
    req_ws = (requested_workshop or "").strip()
    if req_ws in ("全厂事业部", "全部车间", "ALL", "*"):
        req_ws = ""

    active_emps = db.query(BaseEmployee).filter(BaseEmployee.status == "在职").all()
    emp_by_id = {e.employee_id: e for e in active_emps}

    # 正式车间清单优先以 base_workshop(is_active=True) 为准
    formal_workshops = [
        w.workshop_code
        for w in db.query(BaseWorkshop)
        .filter(BaseWorkshop.is_active == True)
        .order_by(BaseWorkshop.workshop_code.asc())
        .all()
    ]
    all_workshops = set(formal_workshops)

    ws_by_emp = {}
    for e in active_emps:
        if e.workshop_code:
            for w in str(e.workshop_code).split(","):
                w = w.strip()
                if w and w not in ("全厂事业部",):
                    ws_by_emp.setdefault(e.employee_id, set()).add(w)
                    if not formal_workshops:
                        all_workshops.add(w)

    def _emps_in_workshops(ws_set):
        if not ws_set:
            return set()
        return {eid for eid, wset in ws_by_emp.items() if wset & ws_set}

    role = (getattr(user, "role", None) or "SYS_ADMIN").strip() if user else "SYS_ADMIN"
    emp_id = (getattr(user, "employee_id", None) or "").strip() if user else ""
    op_name = (getattr(user, "name", None) or getattr(user, "username", None) or "系统管理员").strip() if user else "系统管理员"
    all_ws_sorted = sorted(all_workshops)

    if not user or role in ("SYS_ADMIN", "DATA_ADMIN", "EXECUTIVE_VIEWER"):
        if req_ws:
            return {
                "is_all": False,
                "can_view_all": True,
                "role": role,
                "operator_name": op_name,
                "operator_employee_id": emp_id,
                "allowed_workshops": all_ws_sorted,
                "active_workshop": req_ws,
                "allowed_employee_ids": _emps_in_workshops({req_ws}),
                "scope_label": req_ws,
            }
        return {
            "is_all": True,
            "can_view_all": True,
            "role": role,
            "operator_name": op_name,
            "operator_employee_id": emp_id,
            "allowed_workshops": all_ws_sorted,
            "active_workshop": "",
            "allowed_employee_ids": None,
            "scope_label": "全厂事业部（全局覆盖）",
        }

    # 1. 从车间管理矩阵读取该操作者管辖的全部车间
    managed_ws = set()
    # 1a. 总监/副总若在 sys_user.managed_business_units 绑定了管辖事业部，优先展开该事业部下全部正式车间
    user_mbu_raw = (getattr(user, "managed_business_units", None) or "").strip()
    user_mbu_list = [x.strip() for x in user_mbu_raw.split(",") if x.strip()]
    if role == "PLANT_DIRECTOR" and user_mbu_list:
        for w_obj in db.query(BaseWorkshop).filter(BaseWorkshop.is_active == True).all():
            w_bus = [x.strip() for x in str(w_obj.business_units or "").split(",") if x.strip()]
            if any(b in w_bus for b in user_mbu_list):
                managed_ws.add(w_obj.workshop_code)

    if emp_id and not (role == "PLANT_DIRECTOR" and user_mbu_list):
        for mr in db.query(BaseWorkshopManager).filter(BaseWorkshopManager.employee_id == emp_id).all():
            if mr.workshop_code:
                managed_ws.add(mr.workshop_code)

    # 2. 若矩阵为空，补充本人所属车间（支持用户手动配置 workshop_code）
    if not managed_ws:
        if getattr(user, "workshop_code", None):
            for w in str(user.workshop_code).split(","):
                w = w.strip()
                if w and w not in ("全厂事业部",):
                    managed_ws.add(w)
        if emp_id:
            managed_ws.update(ws_by_emp.get(emp_id, set()))

    # 顶层总经理/未限定矩阵的厂长：全局向下覆盖
    if role == "PLANT_DIRECTOR" and not managed_ws:
        if req_ws:
            return {
                "is_all": False,
                "can_view_all": True,
                "role": role,
                "operator_name": op_name,
                "operator_employee_id": emp_id,
                "allowed_workshops": all_ws_sorted,
                "active_workshop": req_ws,
                "allowed_employee_ids": _emps_in_workshops({req_ws}),
                "scope_label": req_ws,
            }
        return {
            "is_all": True,
            "can_view_all": True,
            "role": role,
            "operator_name": op_name,
            "operator_employee_id": emp_id,
            "allowed_workshops": all_ws_sorted,
            "active_workshop": "",
            "allowed_employee_ids": None,
            "scope_label": "全厂事业部（全局覆盖）",
        }

    allowed_ws_sorted = sorted(managed_ws)
    if managed_ws:
        # 组长/主管/经理/厂长：均可查看并派工管辖车间内的全部在职人员（不分班组）
        allowed_eids = _emps_in_workshops(managed_ws)
        if emp_id and emp_id in emp_by_id:
            allowed_eids.add(emp_id)
    else:
        user_dept = (getattr(user, "department_name", None) or "").strip()
        if user_dept:
            allowed_eids = {e.employee_id for e in active_emps if (e.department_name or "").strip() == user_dept}
        elif emp_id and emp_id in emp_by_id:
            allowed_eids = {emp_id}
        else:
            allowed_eids = set()

    active_ws = ""
    if req_ws and req_ws in managed_ws:
        active_ws = req_ws
        allowed_eids = _emps_in_workshops({req_ws})
        scope_label = req_ws
    elif len(allowed_ws_sorted) == 1:
        active_ws = allowed_ws_sorted[0]
        scope_label = allowed_ws_sorted[0]
    elif len(allowed_ws_sorted) > 1:
        scope_label = f"{allowed_ws_sorted[0]} 等 {len(allowed_ws_sorted)} 个下辖车间"
    else:
        scope_label = (getattr(user, "department_name", None) or "本部门").strip()

    return {
        "is_all": False,
        "can_view_all": False,
        "role": role,
        "operator_name": op_name,
        "operator_employee_id": emp_id,
        "allowed_workshops": allowed_ws_sorted,
        "active_workshop": active_ws,
        "allowed_employee_ids": allowed_eids,
        "scope_label": scope_label,
    }


def reclassify_unlocked_users(db=None):
    """按最新 APHR 部门+岗位+审批负责人规则重算所有未人工锁定的用户角色与登录权限"""
    own_db = db is None
    if own_db:
        db = SessionLocal()
    try:
        emp_list = db.query(BaseEmployee).all()
        emp_map = {e.employee_id: e for e in emp_list}
        active_dh, active_bh, active_pm = _compute_db_leadership_sets(emp_list)
        users = db.query(SysUser).all()
        updated = 0
        skipped_locked = 0
        for u in users:
            emp = emp_map.get(u.employee_id) if u.employee_id else None
            dept = (emp.department_name if emp else u.department_name) or ""
            pos = (emp.position if emp else u.position) or ""
            jt = (emp.job_title if emp else "") or ""
            eid = u.employee_id or ""
            is_prod, new_role, new_can_login = classify_employee_access(
                dept,
                pos,
                jt,
                is_bu_head=eid in active_bh,
                is_dept_head=eid in active_dh,
                is_prod_manager=eid in active_pm,
            )
            u.is_production_dept = is_prod
            if u.role_locked or u.username.lower() == "admin":
                skipped_locked += 1
                continue
            u.role = new_role
            u.can_login = new_can_login
            updated += 1
        db.commit()
        return {"updated": updated, "skipped_locked": skipped_locked}
    finally:
        if own_db:
            db.close()


def sync_employees_from_aphr(custom_config=None):
    """
    核心同步逻辑：从 APHR 拉取员工基础数据（含域账号、手机号、邮箱、钉钉ID、部门、在职状态、主管、岗位、真实健康证与上岗证状态）
    并同步进本地 BaseEmployee 及 SysUser（使用域账号登录，默认密码 Accu@1126）
    """
    ensure_auth_tables_and_columns()
    db = SessionLocal()
    t0 = time.time()
    try:
        config = get_config_dict(db)
        if custom_config:
            config.update(custom_config)
            
        base_url = config.get("APHR_BASE_URL", DEFAULT_APHR_URL)
        username = config.get("APHR_USERNAME", "admin")
        password = config.get("APHR_PASSWORD", "admin123")
        
        token = get_aphr_token(base_url, username, password)
        
        # 1. 抓取员工列表 + 部门树负责人 + 一线审批矩阵
        raw_employees = fetch_all_aphr_employees(base_url, token)
        dept_tree_mgr_map = fetch_aphr_dept_managers(base_url, token)
        frontline_map = fetch_aphr_frontline_matrix(base_url, token)
        org_leadership_map, active_dept_head_ids, active_bu_head_ids, active_prod_mgr_ids = (
            _resolve_org_leadership(raw_employees, dept_tree_mgr_map, frontline_map)
        )
        # 2. 抓取真实健康证与上岗证（正式台账：含本系统岗位名称、岗位性质、本系统所属车间）
        health_map = fetch_aphr_health_certs(base_url, token)
        permit_status_map, valid_skills_by_emp = fetch_aphr_work_permits(base_url, token)

        # 3. 严格清空现有员工技能明细表与存量员工技能（无有效上岗证则绝无任何技能）
        db.query(BaseEmployeeSkill).delete(synchronize_session=False)
        
        total_fetched = len(raw_employees)
        inserted_count = 0
        updated_count = 0
        skipped_count = 0
        users_inserted = 0
        users_updated = 0
        synced_eids = set()
        
        # 预先全量加载本地现有员工与用户映射，极速完成内存比对
        existing_emp_map = {e.employee_id: e for e in db.query(BaseEmployee).all()}
        all_users = db.query(SysUser).all()
        user_by_emp_id = {u.employee_id: u for u in all_users if u.employee_id}
        user_by_username_lower = {u.username.lower(): u for u in all_users if u.username}
        # 预计算默认密码哈希（Accu@1126），避免循环内重复做4000+次PBKDF2导致耗时
        default_pwd_hash = hash_password(DEFAULT_USER_PASSWORD)
        
        for item in raw_employees:
            eid = str(item.get("employee_id") or "").strip()
            name = str(item.get("name") or "").strip()
            if not eid or not name:
                skipped_count += 1
                continue
            synced_eids.add(eid)
                
            # 基础必要人事字段
            status = str(item.get("status") or "在职").strip()
            position = str(item.get("position") or "").strip()
            job_title = str(item.get("job_title") or "").strip()
            ad_account = str(item.get("ad_account") or "").strip() or None
            phone = str(item.get("phone") or "").strip() or None
            email = str(item.get("email") or "").strip() or None
            dingtalk_userid = str(item.get("dingtalk_userid") or "").strip() or None
            aphr_workshop = str(item.get("workshop") or "").strip()
            org_info = org_leadership_map.get(eid) or {}
            direct_mgr_name = org_info.get("direct_manager_name") or (str(item.get("direct_manager_name") or "").strip() or None)
            direct_mgr_id = org_info.get("direct_manager_id") or (str(item.get("direct_manager_id") or "").strip() or None)
            dept_head_name = org_info.get("department_head_name")
            dept_head_id = org_info.get("department_head_id")
            bu_head_name = org_info.get("bu_head_name")
            bu_head_id = org_info.get("bu_head_id")
            
            # 部门名称与路径
            dept_name = ""
            if item.get("department_path"):
                dept_name = str(item.get("department_path")).strip()
            elif isinstance(item.get("department"), dict):
                dept_name = str(item["department"].get("name") or "").strip()
                
            # 真实健康证与上岗证状态及技能匹配（严格来自 APHR 上岗证正式台账）
            hc_info = health_map.get(eid)
            real_health_status = hc_info[0] if hc_info else "无健康证"
            real_health_expiry = hc_info[1] if hc_info else None
            real_work_status = permit_status_map.get(eid, "无上岗证")
            emp_permit_skills = valid_skills_by_emp.get(eid, [])

            # 按上岗证汇总技能名称列表（去重保序）与所属车间（支持多车间逗号分隔）
            skill_names = []
            permit_workshops = []
            for sk in emp_permit_skills:
                if sk["position_name"] and sk["position_name"] not in skill_names:
                    skill_names.append(sk["position_name"])
                if sk["workshop_name"] and sk["workshop_name"] not in permit_workshops:
                    permit_workshops.append(sk["workshop_name"])

            # 有有效上岗证车间时优先取上岗证车间；无上岗证则取 APHR 人事车间（空则置 None，清理旧脏数据）
            resolved_workshop = ",".join(permit_workshops)[:255] if permit_workshops else (aphr_workshop or None)
            
            existing = existing_emp_map.get(eid)
            if existing:
                existing.name = name
                existing.ad_account = ad_account or existing.ad_account
                existing.phone = phone or existing.phone
                existing.email = email or existing.email
                existing.dingtalk_userid = dingtalk_userid or existing.dingtalk_userid
                existing.job_title = job_title or existing.job_title
                existing.job_level = (str(item.get("job_level") or "").strip()[:32] or existing.job_level)
                existing.department_name = dept_name or existing.department_name
                existing.status = status
                existing.direct_manager_name = direct_mgr_name or existing.direct_manager_name
                existing.direct_manager_id = direct_mgr_id or existing.direct_manager_id
                existing.department_head_name = dept_head_name
                existing.department_head_id = dept_head_id
                existing.bu_head_name = bu_head_name
                existing.bu_head_id = bu_head_id
                existing.position = position or existing.position
                # 防覆盖保护：以正式车间人员台账/手工维护为准的车间不被 APHR 上岗证覆写
                if getattr(existing, "workshop_source", None) not in ("LEDGER", "MANUAL"):
                    existing.workshop_code = resolved_workshop
                existing.health_cert_status = real_health_status
                existing.health_cert_expiry = real_health_expiry
                existing.work_cert_status = real_work_status
                # 严格以 APHR 有效上岗证覆写技能；无上岗证则清空为 []
                existing.skills = skill_names
                updated_count += 1
                final_workshop = existing.workshop_code
            else:
                new_emp = BaseEmployee(
                    employee_id=eid,
                    name=name,
                    ad_account=ad_account,
                    phone=phone,
                    email=email,
                    dingtalk_userid=dingtalk_userid,
                    job_title=job_title or None,
                    job_level=str(item.get("job_level") or "").strip()[:32] or None,
                    workshop_code=resolved_workshop,
                    department_name=dept_name or None,
                    status=status,
                    direct_manager_name=direct_mgr_name,
                    direct_manager_id=direct_mgr_id,
                    department_head_name=dept_head_name,
                    department_head_id=dept_head_id,
                    bu_head_name=bu_head_name,
                    bu_head_id=bu_head_id,
                    position=position or None,
                    health_cert_status=real_health_status,
                    health_cert_expiry=real_health_expiry,
                    work_cert_status=real_work_status,
                    skills=skill_names
                )
                db.add(new_emp)
                existing_emp_map[eid] = new_emp
                inserted_count += 1
                final_workshop = new_emp.workshop_code

            # 同步登录账号 SysUser：优先使用域账号 ad_account，若无域账号则回退为工号 eid
            preferred_username = ad_account or eid
            is_active = status != "离职"
            is_prod_dept, auto_role, auto_can_login = classify_employee_access(
                dept_name,
                position,
                job_title,
                is_bu_head=eid in active_bu_head_ids,
                is_dept_head=eid in active_dept_head_ids,
                is_prod_manager=eid in active_prod_mgr_ids,
            )

            u = user_by_emp_id.get(eid) or user_by_username_lower.get(preferred_username.lower())
            if u:
                # 若新获取到域账号，且当前用户名还是工号、目标域账号未被他人占用，则自动升级为域账号
                if ad_account and u.username.lower() != ad_account.lower():
                    conflict = user_by_username_lower.get(ad_account.lower())
                    if not conflict or conflict is u:
                        user_by_username_lower.pop(u.username.lower(), None)
                        u.username = ad_account
                        user_by_username_lower[ad_account.lower()] = u
                u.employee_id = eid
                u.name = name
                u.department_name = dept_name or u.department_name
                u.position = (existing.prod_position if existing and getattr(existing, "prod_position", None) else None) or position or u.position
                # 若账号已被锁定（如车间管理矩阵授权），保留其管辖车间列表不被 APHR 覆盖
                if not u.role_locked:
                    u.workshop_code = final_workshop
                u.phone = phone or u.phone
                u.email = email or u.email
                u.dingtalk_userid = dingtalk_userid or u.dingtalk_userid
                u.is_production_dept = is_prod_dept
                if u.username.lower() != "admin":
                    u.is_active = is_active
                    # 未被管理员锁定的账号，随 APHR 岗位/部门变动自动更新角色与登录开关
                    if not u.role_locked:
                        u.role = auto_role
                        u.can_login = auto_can_login
                user_by_emp_id[eid] = u
                users_updated += 1
            else:
                # 防止不同工号存在重复域账号导致唯一索引冲突
                actual_username = preferred_username
                if actual_username.lower() in user_by_username_lower:
                    actual_username = eid
                if actual_username.lower() in user_by_username_lower:
                    continue
                new_user = SysUser(
                    username=actual_username,
                    employee_id=eid,
                    name=name,
                    hashed_password=default_pwd_hash,
                    role=auto_role,
                    workshop_code=final_workshop or None,
                    department_name=dept_name or None,
                    position=position or None,
                    phone=phone,
                    email=email,
                    dingtalk_userid=dingtalk_userid,
                    is_production_dept=is_prod_dept,
                    can_login=auto_can_login,
                    role_locked=False,
                    is_active=is_active,
                )
                db.add(new_user)
                user_by_emp_id[eid] = new_user
                user_by_username_lower[actual_username.lower()] = new_user
                users_inserted += 1

        # 4. 清理仅存在于本地历史导入且不在 APHR 员工列表中的旧员工技能（同步其有效上岗证或彻底清空）
        for local_eid, local_emp in existing_emp_map.items():
            if local_eid not in synced_eids:
                emp_permit_skills = valid_skills_by_emp.get(local_eid, [])
                local_emp.work_cert_status = permit_status_map.get(local_eid, "无上岗证")
                local_emp.skills = list(dict.fromkeys(sk["position_name"] for sk in emp_permit_skills if sk["position_name"]))
                if emp_permit_skills and getattr(local_emp, "workshop_source", None) not in ("LEDGER", "MANUAL"):
                    ws_list = list(dict.fromkeys(sk["workshop_name"] for sk in emp_permit_skills if sk["workshop_name"]))
                    if ws_list:
                        local_emp.workshop_code = ",".join(ws_list)[:255]

        # 5. 批量写入规范化的员工上岗证技能明细表 base_employee_skill（支持一人多车间多技能）
        skill_rows_objs = []
        multi_ws_emp_count = 0
        for eid, sk_list in valid_skills_by_emp.items():
            ws_set = {sk["workshop_name"] for sk in sk_list if sk["workshop_name"]}
            if len(ws_set) > 1:
                multi_ws_emp_count += 1
            for sk in sk_list:
                skill_rows_objs.append(
                    BaseEmployeeSkill(
                        employee_id=eid,
                        position_name=sk["position_name"][:150],
                        position_nature=sk["position_nature"][:50],
                        workshop_name=sk["workshop_name"][:100],
                        end_date=sk["end_date"],
                        status=sk["status"][:32],
                        aphr_permit_id=sk["aphr_permit_id"],
                    )
                )
        if skill_rows_objs:
            db.bulk_save_objects(skill_rows_objs)

        db.commit()
        
        duration = round(time.time() - t0, 2)
        report = {
            "total_fetched": total_fetched,
            "inserted": inserted_count,
            "updated": updated_count,
            "skipped": skipped_count,
            "users_inserted": users_inserted,
            "users_updated": users_updated,
            "skills_synced_rows": len(skill_rows_objs),
            "employees_with_skills": len(valid_skills_by_emp),
            "multi_workshop_employees": multi_ws_emp_count,
            "duration_sec": duration,
            "sync_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "SUCCESS"
        }
        
        set_config_dict(db, {
            "APHR_LAST_SYNC_TIME": report["sync_time"],
            "APHR_LAST_SYNC_STATUS": "SUCCESS",
            "APHR_LAST_SYNC_REPORT": json.dumps(report, ensure_ascii=False)
        })
        
        logger.info(f"APHR全量员工人事档案同步完成: {report}")
        return report
        
    except Exception as e:
        db.rollback()
        duration = round(time.time() - t0, 2)
        err_msg = str(e)
        logger.error(f"APHR员工人事档案同步失败: {err_msg}")
        report = {
            "error": err_msg,
            "duration_sec": duration,
            "sync_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "FAILED"
        }
        try:
            set_config_dict(db, {
                "APHR_LAST_SYNC_TIME": report["sync_time"],
                "APHR_LAST_SYNC_STATUS": "FAILED",
                "APHR_LAST_SYNC_REPORT": json.dumps(report, ensure_ascii=False)
            })
        except:
            pass
        raise e
    finally:
        db.close()

def scheduled_sync_job():
    """定时调度任务执行体"""
    logger.info("触发 APHR 定时自动同步任务...")
    try:
        sync_employees_from_aphr()
    except Exception as e:
        logger.error(f"定时同步任务发生异常: {e}")

def _parse_hhmm(time_str: str):
    try:
        parts = str(time_str or "06:30").strip().split(":")
        hh = max(0, min(23, int(parts[0])))
        mm = max(0, min(59, int(parts[1]))) if len(parts) > 1 else 0
        return hh, mm
    except Exception:
        return 6, 30


def init_aphr_scheduler():
    """初始化并启动后台定时调度器（支持每天定时同步员工与上岗证技能，默认每日 06:30）"""
    if aphr_scheduler.running:
        return
        
    db = SessionLocal()
    try:
        cfg = get_config_dict(db)
        enabled = cfg.get("APHR_SYNC_ENABLED", "true").lower() == "true"
        daily_time = cfg.get("APHR_DAILY_SYNC_TIME", "06:30")
        hh, mm = _parse_hhmm(daily_time)

        aphr_scheduler.add_job(
            scheduled_sync_job,
            trigger=CronTrigger(hour=hh, minute=mm, second=0, timezone="Asia/Shanghai"),
            id="aphr_sync_job",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        
        aphr_scheduler.start()
        if not enabled:
            aphr_scheduler.pause_job("aphr_sync_job")
            logger.info("APHR 每日定时同步调度器已就绪 (状态: 已暂停)")
        else:
            logger.info(f"APHR 每日定时同步调度器已启动 (每天 {hh:02d}:{mm:02d} 自动同步人事与上岗证技能)")
    except Exception as e:
        logger.error(f"初始化 APHR 调度器异常: {e}")
    finally:
        db.close()

def update_scheduler_settings(enabled: bool, interval_minutes: int = 1440, daily_sync_time: str = "06:30"):
    """动态更新每日定时同步参数"""
    if not aphr_scheduler.running:
        init_aphr_scheduler()

    hh, mm = _parse_hhmm(daily_sync_time)
    if aphr_scheduler.get_job("aphr_sync_job"):
        aphr_scheduler.reschedule_job(
            "aphr_sync_job",
            trigger=CronTrigger(hour=hh, minute=mm, second=0, timezone="Asia/Shanghai"),
        )
        if enabled:
            aphr_scheduler.resume_job("aphr_sync_job")
            logger.info(f"APHR 每日定时同步已启用: 每天 {hh:02d}:{mm:02d}")
        else:
            aphr_scheduler.pause_job("aphr_sync_job")
            logger.info("APHR 每日定时同步已暂停")


# ==============================================================================
# APHR 员工考勤高时效同步引擎（全公司全员一次性到位 + 5段错峰调度 + 4层防死锁）
# ==============================================================================

import threading
from datetime import date as dt_date, timedelta
import pymysql

_att_sync_lock = threading.Lock()
aphr_att_scheduler = BackgroundScheduler(timezone="Asia/Shanghai")

ATT_SCHEDULE_DESC = (
    "早高峰 07:50~08:50(每15分) | 白班 10:05~19:05(每小时) | "
    "晚换班 19:50~21:05(每15分) | 加班收敛 22:35 | 凌晨修正 01:00(回刷7天)"
)

ATT_CRON_SPECS = [
    ("aphr_att_morning_peak_1", {"hour": "7", "minute": "50"}, 2),
    ("aphr_att_morning_peak_2", {"hour": "8", "minute": "5,20,30,45"}, 2),
    ("aphr_att_morning_followup", {"hour": "9", "minute": "5,30"}, 2),
    ("aphr_att_daytime", {"hour": "10-19", "minute": "5"}, 2),
    ("aphr_att_evening_peak_1", {"hour": "19", "minute": "50"}, 2),
    ("aphr_att_evening_peak_2", {"hour": "20", "minute": "5,20,35,50"}, 2),
    ("aphr_att_evening_peak_3", {"hour": "21", "minute": "5"}, 2),
    ("aphr_att_overtime_close", {"hour": "22", "minute": "35"}, 2),
    ("aphr_att_midnight_fix", {"hour": "1", "minute": "0"}, 7),
]


def ensure_attendance_sync_schema():
    """幂等确保 biz_employee_attendance 拥有联合唯一键 (employee_id, attendance_date) 与日期索引"""
    try:
        insp = inspect(engine)
        if "biz_employee_attendance" not in insp.get_table_names():
            return
        existing_idx = {ix["name"] for ix in insp.get_indexes("biz_employee_attendance")}
        existing_uqs = {uq["name"] for uq in insp.get_unique_constraints("biz_employee_attendance")}

        with engine.begin() as conn:
            if "uk_emp_att_date" not in existing_idx and "uk_emp_att_date" not in existing_uqs:
                # 清理历史同人同天重复记录（保留最新 id）
                conn.execute(text(
                    "DELETE t1 FROM biz_employee_attendance t1 "
                    "INNER JOIN biz_employee_attendance t2 "
                    "ON t1.employee_id = t2.employee_id "
                    "AND t1.attendance_date = t2.attendance_date "
                    "AND t1.id < t2.id"
                ))
                conn.execute(text(
                    "ALTER TABLE biz_employee_attendance "
                    "ADD UNIQUE KEY uk_emp_att_date (employee_id, attendance_date)"
                ))
                logger.info("已为 biz_employee_attendance 补建联合唯一索引 uk_emp_att_date")
            if "idx_att_date" not in existing_idx:
                try:
                    conn.execute(text(
                        "CREATE INDEX idx_att_date ON biz_employee_attendance (attendance_date)"
                    ))
                except Exception:
                    pass
    except Exception as e:
        logger.error(f"初始化 biz_employee_attendance 索引异常: {e}")


def _parse_iso_dt_safe(val):
    if not val:
        return None
    s = str(val).strip().replace("T", " ")[:19]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            continue
    return None


def fetch_aphr_holidays(base_url: str, token: str, years: list) -> set:
    """从 APHR 获取指定年份的法定节假日/休息日日期集合 (YYYY-MM-DD)"""
    clean_url = base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {token}"}
    holidays = set()
    for y in sorted(set(years)):
        try:
            url = f"{clean_url}/api/v1/attendance/holidays?year={y}"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            items = data.get("items", data) if isinstance(data, dict) else data
            for item in items or []:
                if not isinstance(item, dict):
                    continue
                d_str = str(item.get("date") or item.get("holiday_date") or "").strip()[:10]
                is_hol = item.get("is_holiday")
                htype = str(item.get("type") or item.get("day_type") or "").strip()
                if d_str and (is_hol is True or htype in ("holiday", "法定节假日", "节假日", "休息日")):
                    holidays.add(d_str)
        except Exception as e:
            logger.warning(f"获取 APHR {y} 年节假日异常: {e}")
    return holidays


def fetch_aphr_attendance_records(base_url: str, token: str, start_date: str, end_date: str) -> list:
    """分页从 APHR 拉取指定日期范围的全公司考勤记录"""
    clean_url = base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {token}"}
    all_items = []
    skip = 0
    limit = 5000
    while True:
        url = (
            f"{clean_url}/api/v1/attendance"
            f"?start_date={urllib.parse.quote(start_date)}"
            f"&end_date={urllib.parse.quote(end_date)}"
            f"&skip={skip}&limit={limit}"
        )
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        items = data.get("items", []) if isinstance(data, dict) else data
        total = data.get("total", len(items)) if isinstance(data, dict) else len(items)
        all_items.extend(items)
        if len(all_items) >= total or not items:
            break
        skip += limit
    return all_items


def _parse_shift_window(shift_code: str, work_date_str: str, check_in_dt):
    """
    根据班次名称解析应上班时间与应下班时间：
    - 识别“休息”/“OFF”排班日（不判迟到早退）；
    - 支持盖雅/APHR 透出的 HH:MM-HH:MM 格式（如 JX05-21:00-05:00-晚班、白班8:00-20:00 等）；
    - 支持盖雅 4 位紧凑时间编码 HHMM-HHMM（如 A8003-0730-1630、A8001-0830-1730）；
    - 支持“常白班”/“高管常白班”（默认 08:30-17:30）；
    - 若暂未透出具体时间段，则默认白班 08:00-20:00、夜班 20:00-08:00（跨日）。
    返回 (normalized_shift_code, shift_start_dt, shift_end_dt)。
    """
    import re
    try:
        base_d = datetime.strptime(work_date_str[:10], "%Y-%m-%d").date()
    except Exception:
        return (shift_code or "白班"), None, None

    raw_sc = (shift_code or "").strip()
    if raw_sc in ("休息", "休", "OFF", "公休", "法定假"):
        return raw_sc, None, None

    m = re.search(r"(\d{1,2}):(\d{2})\s*[-~至]\s*(\d{1,2}):(\d{2})", raw_sc)
    if m:
        sh, sm, eh, em = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
        start_dt = datetime(base_d.year, base_d.month, base_d.day, sh % 24, sm % 60, 0)
        end_dt = datetime(base_d.year, base_d.month, base_d.day, eh % 24, em % 60, 0)
        if end_dt <= start_dt:
            end_dt += timedelta(days=1)
        return raw_sc, start_dt, end_dt

    m4 = re.search(r"(?<!\d)(\d{2})(\d{2})\s*[-~至]\s*(\d{2})(\d{2})(?!\d)", raw_sc)
    if m4:
        sh, sm, eh, em = int(m4.group(1)), int(m4.group(2)), int(m4.group(3)), int(m4.group(4))
        if 0 <= sh <= 23 and 0 <= sm <= 59 and 0 <= eh <= 23 and 0 <= em <= 59:
            start_dt = datetime(base_d.year, base_d.month, base_d.day, sh, sm, 0)
            end_dt = datetime(base_d.year, base_d.month, base_d.day, eh, em, 0)
            if end_dt <= start_dt:
                end_dt += timedelta(days=1)
            return raw_sc, start_dt, end_dt

    if "常白" in raw_sc:
        start_dt = datetime(base_d.year, base_d.month, base_d.day, 8, 30, 0)
        end_dt = datetime(base_d.year, base_d.month, base_d.day, 17, 30, 0)
        return raw_sc, start_dt, end_dt

    is_night = ("夜" in raw_sc or "晚班" in raw_sc) or (not raw_sc and check_in_dt is not None and check_in_dt.hour >= 17)
    if is_night:
        start_dt = datetime(base_d.year, base_d.month, base_d.day, 20, 0, 0)
        end_dt = datetime(base_d.year, base_d.month, base_d.day, 8, 0, 0) + timedelta(days=1)
        return (raw_sc or "夜班20:00-08:00"), start_dt, end_dt
    else:
        start_dt = datetime(base_d.year, base_d.month, base_d.day, 8, 0, 0)
        end_dt = datetime(base_d.year, base_d.month, base_d.day, 20, 0, 0)
        return (raw_sc or "白班8:00-20:00"), start_dt, end_dt


def _floor_to_quarter_hour(hours: float) -> float:
    """加班时长以 15 分钟（0.25H）为单位向下取整，不满 15 分钟不计"""
    import math
    if hours <= 0:
        return 0.0
    return round(math.floor(hours * 4.0 + 1e-9) / 4.0, 2)


def _infer_shift_and_overtime(rec: dict, holiday_set: set) -> tuple:
    """
    严格按业务确认的考勤与加班规则解析 (shift_code, is_holiday, calculated_overtime, att_type, att_status)：
      1. 班次：优先采用盖雅/APHR 透出的 shift_name/shift_code（支持 8:00-20:00、20:00-08:00、20:30-08:30 等动态解析），
         未透出时按打卡时段默认白班8:00-20:00 / 夜班20:00-08:00；
      2. 加班工时（以 15 分钟为单位，不满 15 分钟不计，即向下取整到 0.25H）：
         - 工作日：max(0, 上班时长 - 1.25H吃饭时间 - 正常出勤8H)
         - 周末 / 国家法定节假日：上班时长全额计入加班工时
         - 无完整上下班双边打卡时暂记 0.0H；
      3. 迟到/早退判定（不覆盖请假/休假/旷工状态）：
         - 签到时间晚于班次上班时间 -> 迟到；
         - 签退时间早于班次下班时间 -> 早退；
         - 两者同时满足 -> 迟到/早退。
    """
    work_date_str = str(rec.get("work_date") or "").strip()[:10]
    check_in = _parse_iso_dt_safe(rec.get("check_in"))
    check_out = _parse_iso_dt_safe(rec.get("check_out"))
    actual_h = round(float(rec.get("actual_hours") or 0.0), 2)

    check_in_dt = None
    check_out_dt = None
    if check_in:
        try:
            check_in_dt = datetime.strptime(check_in[:19], "%Y-%m-%d %H:%M:%S")
        except Exception:
            check_in_dt = None
    if check_out:
        try:
            check_out_dt = datetime.strptime(check_out[:19], "%Y-%m-%d %H:%M:%S")
        except Exception:
            check_out_dt = None

    # 1. 节假日/周末判定（APHR 节假日表优先，表为空时兜底按周六/周日）
    if holiday_set:
        is_hol = work_date_str in holiday_set
    else:
        try:
            is_hol = datetime.strptime(work_date_str, "%Y-%m-%d").weekday() >= 5
        except Exception:
            is_hol = False

    # 2. 班次解析（支持盖雅接口动态班次时间段）
    raw_shift = str(rec.get("shift_name") or rec.get("shift_code") or "").strip()
    shift_code, shift_start_dt, shift_end_dt = _parse_shift_window(raw_shift, work_date_str, check_in_dt)

    # 3. 加班工时计算（优先使用完整打卡区间计算上班时长，再按 15 分钟向下取整）
    raw_ot_from_aphr = rec.get("overtime_hours")
    if raw_ot_from_aphr is None:
        raw_ot_from_aphr = rec.get("calculated_overtime")

    if raw_ot_from_aphr is not None and str(raw_ot_from_aphr).strip() != "":
        calc_ot = _floor_to_quarter_hour(max(0.0, float(raw_ot_from_aphr)))
    else:
        work_hours = 0.0
        if check_in_dt and check_out_dt and check_out_dt > check_in_dt:
            work_hours = (check_out_dt - check_in_dt).total_seconds() / 3600.0
        elif actual_h > 0 and check_in_dt and check_out_dt:
            work_hours = actual_h

        if work_hours > 0:
            if is_hol:
                raw_ot = work_hours
            else:
                raw_ot = max(0.0, work_hours - 1.25 - 8.0)
            calc_ot = _floor_to_quarter_hour(raw_ot)
        else:
            calc_ot = 0.0

    # 4. 出勤类型与迟到/早退状态判定（保留盖雅/APHR 明确的请假/休假/旷工状态）
    leave_type = str(rec.get("leave_type") or "").strip()
    att_type = str(rec.get("attendance_type") or "").strip() or leave_type
    att_status = str(rec.get("status") or "").strip()

    leave_or_absent_kw = ("请假", "病假", "事假", "年假", "调休", "婚假", "产假", "陪产假", "丧假", "旷工", "缺勤", "休息")
    has_special_status = any(k in f"{leave_type} {att_type} {att_status}" for k in leave_or_absent_kw)

    if not has_special_status and (check_in_dt or check_out_dt):
        is_late = bool(check_in_dt and shift_start_dt and check_in_dt > shift_start_dt)
        is_early = bool(check_out_dt and shift_end_dt and check_out_dt < shift_end_dt)
        if is_late and is_early:
            derived_status = "迟到/早退"
        elif is_late:
            derived_status = "迟到"
        elif is_early:
            derived_status = "早退"
        else:
            derived_status = "正常"

        if not att_status or att_status == "正常":
            att_status = derived_status
        if not att_type:
            att_type = derived_status
    else:
        if leave_type and not att_status:
            att_status = leave_type
        if not att_type and att_status:
            att_type = att_status
        if not att_status and att_type:
            att_status = att_type

    return shift_code[:50], (1 if is_hol else 0), calc_ot, (att_type[:50] if att_type else None), (att_status[:50] if att_status else None)


def sync_attendance_from_aphr(
    start_date: str = None,
    end_date: str = None,
    days_back: int = 2,
    trigger_type: str = "SCHEDULED",
) -> dict:
    """
    从 APHR 高时效同步全公司考勤记录至 biz_employee_attendance：
      - 遵循 4 层防死锁：单进程调度 + MySQL GET_LOCK 分布式锁 + 主键排序 500 行分批 + 1213 退避重试。
    """
    if not _att_sync_lock.acquire(blocking=False):
        if trigger_type == "SCHEDULED":
            logger.info("进程内已有 APHR 考勤同步任务执行中，本次定时触发自动跳过")
            return {"status": "SKIPPED", "reason": "当前进程已有考勤同步任务执行中"}
        raise RuntimeError("当前已有 APHR 考勤同步任务正在执行中，请稍后再试")

    ensure_attendance_sync_schema()
    t0 = time.time()
    today = dt_date.today()
    s_date = (start_date or (today - timedelta(days=max(0, int(days_back) - 1))).isoformat()).strip()[:10]
    e_date = (end_date or today.isoformat()).strip()[:10]

    db = SessionLocal()
    dist_lock_conn = None
    dist_lock_acquired = False
    raw_conn = None

    try:
        from app.services.sap_sync_service import _get_local_raw_conn

        # MySQL 跨进程分布式锁
        try:
            dist_lock_conn = _get_local_raw_conn()
            with dist_lock_conn.cursor() as lcur:
                lcur.execute("SELECT GET_LOCK('human_agent_aphr_att_sync_lock', 0)")
                got = lcur.fetchone()
                dist_lock_acquired = bool(got and got[0] == 1)
        except Exception as le:
            logger.warning(f"获取考勤同步 MySQL 分布式锁异常（降级为进程锁继续）: {le}")
            dist_lock_acquired = True

        if not dist_lock_acquired:
            if trigger_type == "SCHEDULED":
                logger.info("另一进程正在执行 APHR 考勤同步，本次定时任务自动跳过")
                return {"status": "SKIPPED", "reason": "另一进程正在执行考勤同步"}
            raise RuntimeError("另一进程正在执行 APHR 考勤同步，请稍后再试")

        cfg = get_config_dict(db)
        base_url = cfg["APHR_BASE_URL"]
        token = get_aphr_token(base_url, cfg["APHR_USERNAME"], cfg["APHR_PASSWORD"])

        years = sorted({int(s_date[:4]), int(e_date[:4])})
        holiday_set = fetch_aphr_holidays(base_url, token, years)
        raw_items = fetch_aphr_attendance_records(base_url, token, s_date, e_date)

        # 按 (employee_id, work_date) 去重并升序排列（消除交叉加锁死锁）
        dedup_map = {}
        for item in raw_items:
            eid = str(item.get("employee_id") or "").strip()
            wd = str(item.get("work_date") or "").strip()[:10]
            if not eid or not wd:
                continue
            dedup_map[(eid, wd)] = item

        ordered_keys = sorted(dedup_map.keys())
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 预取本地已同步的盖雅权威排班/请假/出差/加班信息，确保打卡同步不会覆盖盖雅排班与假勤单据
        existing_gaia_map = {}
        try:
            raw_conn_pre = _get_local_raw_conn()
            try:
                with raw_conn_pre.cursor() as pcur:
                    pcur.execute(
                        "SELECT employee_id, attendance_date, gaia_shift_name, "
                        "gaia_leave_hours, gaia_overtime_hours, attendance_type, attendance_status "
                        "FROM biz_employee_attendance "
                        "WHERE attendance_date >= %s AND attendance_date <= %s AND gaia_sync_time IS NOT NULL",
                        (s_date, e_date),
                    )
                    for r in pcur.fetchall():
                        d_key = r[1].strftime("%Y-%m-%d") if hasattr(r[1], "strftime") else str(r[1])[:10]
                        existing_gaia_map[(str(r[0]), d_key)] = {
                            "gaia_shift_name": r[2],
                            "gaia_leave_hours": float(r[3] or 0),
                            "gaia_overtime_hours": float(r[4] or 0),
                            "attendance_type": r[5],
                            "attendance_status": r[6],
                        }
            finally:
                raw_conn_pre.close()
        except Exception:
            existing_gaia_map = {}

        rows_to_upsert = []
        for eid, wd in ordered_keys:
            rec = dict(dedup_map[(eid, wd)])
            g_prev = existing_gaia_map.get((eid, wd))
            if g_prev and g_prev.get("gaia_shift_name") and not rec.get("shift_name"):
                rec["shift_name"] = g_prev["gaia_shift_name"]

            check_in = _parse_iso_dt_safe(rec.get("check_in"))
            check_out = _parse_iso_dt_safe(rec.get("check_out"))
            actual_h = round(float(rec.get("actual_hours") or 0.0), 2)
            sync_t = _parse_iso_dt_safe(rec.get("sync_time")) or now_str
            shift_code, is_hol, calc_ot, att_type, att_status = _infer_shift_and_overtime(rec, holiday_set)

            src_tag = "APHR_GAIA"
            if g_prev:
                src_tag = "APHR+GAIA_API"
                if g_prev.get("gaia_shift_name"):
                    shift_code = str(g_prev["gaia_shift_name"])[:100]
                if g_prev.get("gaia_overtime_hours", 0) > 0:
                    calc_ot = g_prev["gaia_overtime_hours"]
                prev_st = f"{g_prev.get('attendance_type') or ''} {g_prev.get('attendance_status') or ''}"
                if any(k in prev_st for k in ("请假", "病假", "事假", "年假", "调休", "婚假", "产假", "陪产假", "丧假", "出差", "外出", "休息")):
                    att_type = g_prev.get("attendance_type") or att_type
                    att_status = g_prev.get("attendance_status") or att_status

            rows_to_upsert.append((
                wd,
                eid,
                shift_code[:100],
                is_hol,
                check_in,
                check_out,
                actual_h,
                calc_ot,
                att_type,
                att_status,
                sync_t,
                src_tag,
            ))

        upsert_sql = """
            INSERT INTO biz_employee_attendance (
                attendance_date, employee_id, shift_code, is_holiday,
                actual_punch_in, actual_punch_out, actual_work_hours,
                calculated_overtime, attendance_type, attendance_status,
                sync_time, external_source
            ) VALUES (
                %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s,
                %s, %s
            ) ON DUPLICATE KEY UPDATE
                shift_code = VALUES(shift_code),
                is_holiday = VALUES(is_holiday),
                actual_punch_in = VALUES(actual_punch_in),
                actual_punch_out = VALUES(actual_punch_out),
                actual_work_hours = VALUES(actual_work_hours),
                calculated_overtime = VALUES(calculated_overtime),
                attendance_type = COALESCE(VALUES(attendance_type), attendance_type),
                attendance_status = COALESCE(VALUES(attendance_status), attendance_status),
                sync_time = VALUES(sync_time),
                external_source = VALUES(external_source)
        """

        raw_conn = _get_local_raw_conn()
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
            "start_date": s_date,
            "end_date": e_date,
            "fetched": len(raw_items),
            "upserted": upserted,
            "duration_sec": duration,
            "sync_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        set_config_dict(db, {
            "APHR_ATT_LAST_SYNC_TIME": report["sync_time"],
            "APHR_ATT_LAST_SYNC_STATUS": "SUCCESS",
            "APHR_ATT_LAST_SYNC_REPORT": json.dumps(report, ensure_ascii=False),
        })
        logger.info(f"APHR 考勤同步完成: {report}")
        return report
    except Exception as e:
        err_msg = str(e)
        logger.error(f"APHR 考勤同步失败: {err_msg}")
        report = {
            "status": "FAILED",
            "trigger_type": trigger_type,
            "start_date": s_date,
            "end_date": e_date,
            "error": err_msg,
            "duration_sec": round(time.time() - t0, 2),
            "sync_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        try:
            set_config_dict(db, {
                "APHR_ATT_LAST_SYNC_TIME": report["sync_time"],
                "APHR_ATT_LAST_SYNC_STATUS": "FAILED",
                "APHR_ATT_LAST_SYNC_REPORT": json.dumps(report, ensure_ascii=False),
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
                        lcur.execute("SELECT RELEASE_LOCK('human_agent_aphr_att_sync_lock')")
                dist_lock_conn.close()
            except Exception:
                pass
        db.close()
        _att_sync_lock.release()


def _make_att_cron_runner(days_back: int):
    def _runner():
        try:
            sync_attendance_from_aphr(days_back=days_back, trigger_type="SCHEDULED")
        except Exception as e:
            logger.error(f"APHR 考勤定时同步异常(days_back={days_back}): {e}")
    return _runner


def init_aphr_attendance_scheduler():
    """初始化基于真实打卡高峰的 5 段错峰 APHR 考勤定时同步调度器"""
    if aphr_att_scheduler.running:
        return
    ensure_attendance_sync_schema()
    db = SessionLocal()
    try:
        cfg = get_config_dict(db)
        enabled = str(cfg.get("APHR_ATT_SYNC_ENABLED", "true")).lower() == "true"
        for job_id, cron_kwargs, days_back in ATT_CRON_SPECS:
            aphr_att_scheduler.add_job(
                _make_att_cron_runner(days_back),
                trigger=CronTrigger(second=0, timezone="Asia/Shanghai", **cron_kwargs),
                id=job_id,
                replace_existing=True,
                max_instances=1,
                coalesce=True,
            )
        aphr_att_scheduler.start()
        if not enabled:
            for job_id, _, _ in ATT_CRON_SPECS:
                aphr_att_scheduler.pause_job(job_id)
            logger.info("APHR 考勤高时效同步调度器已就绪 (状态: 已暂停)")
        else:
            logger.info(f"APHR 考勤高时效同步调度器已启动 ({ATT_SCHEDULE_DESC})")
    except Exception as e:
        logger.error(f"初始化 APHR 考勤调度器异常: {e}")
    finally:
        db.close()


def update_attendance_scheduler_enabled(enabled: bool):
    if not aphr_att_scheduler.running:
        init_aphr_attendance_scheduler()
    for job_id, _, _ in ATT_CRON_SPECS:
        if aphr_att_scheduler.get_job(job_id):
            if enabled:
                aphr_att_scheduler.resume_job(job_id)
            else:
                aphr_att_scheduler.pause_job(job_id)


def get_attendance_sync_status(db) -> dict:
    cfg = get_config_dict(db)
    enabled = str(cfg.get("APHR_ATT_SYNC_ENABLED", "true")).lower() == "true"
    next_times = []
    if aphr_att_scheduler.running:
        for job_id, _, _ in ATT_CRON_SPECS:
            j = aphr_att_scheduler.get_job(job_id)
            if j and j.next_run_time:
                next_times.append(j.next_run_time)
    next_run = min(next_times).strftime("%Y-%m-%d %H:%M:%S") if next_times else None
    try:
        last_report = json.loads(cfg.get("APHR_ATT_LAST_SYNC_REPORT") or "{}")
    except Exception:
        last_report = {}
    return {
        "enabled": enabled,
        "schedule_desc": ATT_SCHEDULE_DESC,
        "next_run_time": next_run,
        "is_syncing_now": _att_sync_lock.locked(),
        "last_sync_time": cfg.get("APHR_ATT_LAST_SYNC_TIME", ""),
        "last_sync_status": cfg.get("APHR_ATT_LAST_SYNC_STATUS", "PENDING"),
        "last_sync_report": last_report,
    }
