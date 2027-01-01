"""
物料主数据 / SAP 工作中心 <-> 本系统正式车间（BaseWorkshop）映射解析服务。
双优先级归属策略：
  - 优先级 1：物料主数据 base_material.workshop_code（物料不跨车间，100% 唯一归属）；
  - 优先级 2（过渡期兜底）：base_workshop.sap_work_center_code + base_workshop_alias(source_system='SAP')。
统一供生产报表、三大驾驶舱与主数据维护使用。
"""
import re
from typing import Dict, List, Tuple
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.master_data import BaseMaterial, BaseWorkshop, BaseWorkshopAlias
from app.models.sap_sync import SapOdsOrderOperation


def parse_work_center_codes(raw: str) -> List[str]:
    """将逗号/分号/斜杠/空白分隔的 SAP 工作中心编码拆分为去重列表"""
    if not raw:
        return []
    parts = re.split(r"[,，;；/\s]+", str(raw).strip())
    seen = set()
    result = []
    for p in parts:
        code = p.strip().upper()
        if code and code not in ("/", "-", "无") and code not in seen:
            seen.add(code)
            result.append(code)
    return result


def get_workshop_material_codes(db: Session, workshop_code: str) -> List[str]:
    """获取物料主数据中归属指定正式车间的全部物料编码（去重）"""
    ws_code = (workshop_code or "").strip()
    if not ws_code:
        return []
    rows = (
        db.query(BaseMaterial.material_code)
        .filter(BaseMaterial.workshop_code == ws_code)
        .distinct()
        .all()
    )
    return [str(r[0]).strip() for r in rows if r[0] and str(r[0]).strip()]


def get_workshop_material_counts(db: Session) -> Dict[str, int]:
    """统计每个正式车间在物料主数据中已维护的物料数"""
    rows = (
        db.query(BaseMaterial.workshop_code, func.count(func.distinct(BaseMaterial.material_code)))
        .filter(BaseMaterial.workshop_code.isnot(None), BaseMaterial.workshop_code != "")
        .group_by(BaseMaterial.workshop_code)
        .all()
    )
    return {str(r[0]).strip(): int(r[1] or 0) for r in rows if r[0]}


def get_workshop_sap_work_centers(db: Session, workshop_code: str) -> List[str]:
    """解析单个正式车间对应的全部 SAP 工作中心编码（合并 BaseWorkshop.sap_work_center_code 与 BaseWorkshopAlias[SAP]）"""
    ws_code = (workshop_code or "").strip()
    if not ws_code:
        return []
    codes: List[str] = []
    seen = set()

    ws = db.query(BaseWorkshop).filter(BaseWorkshop.workshop_code == ws_code).first()
    if ws and ws.sap_work_center_code:
        for c in parse_work_center_codes(ws.sap_work_center_code):
            if c not in seen:
                seen.add(c)
                codes.append(c)

    aliases = (
        db.query(BaseWorkshopAlias)
        .filter(
            BaseWorkshopAlias.source_system == "SAP",
            BaseWorkshopAlias.workshop_code == ws_code,
        )
        .all()
    )
    for a in aliases:
        for c in parse_work_center_codes(a.external_workshop_name or ""):
            if c not in seen:
                seen.add(c)
                codes.append(c)

    return codes


def resolve_workshop_order_filter(db: Session, workshop_code: str) -> Tuple[str, List[str], List[str]]:
    """
    解析指定正式车间的订单筛选模式：
      - 若物料主数据已为该车间维护了物料归属 -> ("material", mat_codes, [])
      - 否则若该车间配置了 SAP 工作中心 -> ("work_center", [], wc_codes)
      - 否则 -> ("unmapped", [], [])
    """
    mat_codes = get_workshop_material_codes(db, workshop_code)
    if mat_codes:
        return "material", mat_codes, []
    wc_codes = get_workshop_sap_work_centers(db, workshop_code)
    if wc_codes:
        return "work_center", [], wc_codes
    return "unmapped", [], []


def get_material_efficiency_map(db: Session, material_codes: List[str] = None) -> Dict[str, float]:
    """返回物料级效率系数映射：{material_code: float(efficiency_coefficient)}"""
    q = db.query(BaseMaterial.material_code, BaseMaterial.efficiency_coefficient).filter(
        BaseMaterial.efficiency_coefficient.isnot(None)
    )
    if material_codes:
        q = q.filter(BaseMaterial.material_code.in_(material_codes))
    res: Dict[str, float] = {}
    for mc, coef in q.all():
        if mc and coef is not None:
            res[str(mc).strip()] = float(coef)
    return res


def get_all_workshop_sap_mappings(db: Session) -> Dict[str, List[str]]:
    """返回所有正式车间的 SAP 工作中心编码列表：{workshop_code: [wc1, wc2, ...]}"""
    mapping: Dict[str, List[str]] = {}
    workshops = db.query(BaseWorkshop).order_by(BaseWorkshop.workshop_code.asc()).all()
    for w in workshops:
        mapping[w.workshop_code] = parse_work_center_codes(w.sap_work_center_code or "")

    aliases = db.query(BaseWorkshopAlias).filter(BaseWorkshopAlias.source_system == "SAP").all()
    for a in aliases:
        arr = mapping.setdefault(a.workshop_code, [])
        existing = set(arr)
        for c in parse_work_center_codes(a.external_workshop_name or ""):
            if c not in existing:
                existing.add(c)
                arr.append(c)
    return mapping


def get_sap_wc_to_workshop_map(db: Session) -> Dict[str, List[str]]:
    """反向映射：{sap_work_center_code: [workshop_name, ...]}"""
    ws_map = get_all_workshop_sap_mappings(db)
    name_map = {
        w.workshop_code: (w.workshop_name or w.workshop_code)
        for w in db.query(BaseWorkshop).all()
    }
    rev: Dict[str, List[str]] = {}
    for ws_code, wcs in ws_map.items():
        ws_name = name_map.get(ws_code, ws_code)
        for wc in wcs:
            arr = rev.setdefault(wc, [])
            if ws_name not in arr:
                arr.append(ws_name)
    return rev


def get_distinct_sap_work_centers(db: Session, limit: int = 200) -> List[dict]:
    """从 SAP 工序表中获取真实存在的工作中心编码清单（按出现频次降序）"""
    rows = (
        db.query(
            SapOdsOrderOperation.work_center,
            func.count(SapOdsOrderOperation.id).label("cnt"),
        )
        .filter(
            SapOdsOrderOperation.work_center.isnot(None),
            SapOdsOrderOperation.work_center != "",
        )
        .group_by(SapOdsOrderOperation.work_center)
        .order_by(func.count(SapOdsOrderOperation.id).desc())
        .limit(limit)
        .all()
    )
    return [{"work_center": str(r[0]).strip(), "op_count": int(r[1] or 0)} for r in rows if str(r[0] or "").strip()]


def load_workshop_mapping_context(db: Session) -> dict:
    """一次性预加载物料归属车间与工作中心反向映射上下文，供列表/报表批量解析"""
    mat_fac_ws: Dict[Tuple[str, str], str] = {}
    mat_any_ws: Dict[str, str] = {}
    rows = (
        db.query(BaseMaterial.factory_no, BaseMaterial.material_code, BaseMaterial.workshop_code)
        .filter(BaseMaterial.workshop_code.isnot(None), BaseMaterial.workshop_code != "")
        .all()
    )
    for fno, mc, wcode in rows:
        f = str(fno or "").strip()
        m = str(mc or "").strip()
        w = str(wcode or "").strip()
        if m and w:
            mat_fac_ws[(f, m)] = w
            if m not in mat_any_ws:
                mat_any_ws[m] = w

    wc_to_ws = get_sap_wc_to_workshop_map(db)
    return {"mat_fac_ws": mat_fac_ws, "mat_any_ws": mat_any_ws, "wc_to_ws": wc_to_ws}


def resolve_material_workshop(
    material_code: str = "",
    factory_no: str = "",
    work_center_code: str = "",
    ctx: dict = None,
) -> str:
    """优先级1：按物料主数据归属车间解析；优先级2：按工作中心编码反向解析"""
    if not ctx:
        return ""
    f = str(factory_no or "").strip()
    m = str(material_code or "").strip()
    if m:
        ws = ctx["mat_fac_ws"].get((f, m)) or ctx["mat_any_ws"].get(m)
        if ws:
            return ws
    for wc in parse_work_center_codes(work_center_code or ""):
        ws_list = ctx["wc_to_ws"].get(wc)
        if ws_list:
            return ws_list[0]
    return ""
