"""
SAP 物料库存同步与收货(101)查询服务
数据源：10.70.242.118 / sap_inventory.ods_sap_sernum_inventory_gm + master_inventory_location
"""
import logging
from datetime import datetime
from typing import Dict, Any, List
from sqlalchemy import text

from app.core.database import SessionLocal, engine
from app.models.sap_sync import SapOdsMaterialInventory
from app.models.master_data import BaseMaterial
from app.services.sap_sync_service import get_sap_config_dict, _get_sap_readonly_conn

logger = logging.getLogger(__name__)


def ensure_inventory_table():
    try:
        SapOdsMaterialInventory.__table__.create(bind=engine, checkfirst=True)
    except Exception as e:
        logger.warning(f"[Inventory] ensure_inventory_table failed: {e}")


def sync_sap_material_inventory(db=None) -> Dict[str, Any]:
    """从 10.70.242.118 sap_inventory.ods_sap_sernum_inventory_gm 同步最新一日库存快照"""
    ensure_inventory_table()
    own_db = db is None
    if own_db:
        db = SessionLocal()
    try:
        cfg = get_sap_config_dict(db)
        conn = _get_sap_readonly_conn(cfg)
        try:
            cur = conn.cursor()
            # 1. 取库位名称字典
            loc_map: Dict[tuple, str] = {}
            try:
                cur.execute(
                    "SELECT Factory_No, inventory_location, inventory_location_name "
                    "FROM master_inventory_location "
                    "WHERE language IN ('1', 'ZH', 'zh', '') OR language IS NULL"
                )
                for r in cur.fetchall():
                    fno = str(r.get("Factory_No") or "").strip()
                    loc = str(r.get("inventory_location") or "").strip()
                    name = str(r.get("inventory_location_name") or "").strip()
                    if fno and loc and name:
                        loc_map[(fno, loc)] = name
            except Exception as e:
                logger.warning(f"[Inventory] load master_inventory_location skipped: {e}")

            # 2. 取最新快照日期
            cur.execute("SELECT MAX(Create_Date) AS mx FROM ods_sap_sernum_inventory_gm")
            mx_row = cur.fetchone()
            mx_date = mx_row.get("mx") if mx_row else None
            if not mx_date:
                return {"status": "empty", "snapshot_date": None, "synced": 0}
            snap_str = str(mx_date)[:10]

            # 3. 按 (工厂, 物料, 库位, 批号, 库存类型) 聚合数量，避免序列号级行膨胀
            cur.execute(
                """
                SELECT
                    Factory_No,
                    Material_No,
                    Inventory_Location,
                    Batch_No,
                    Inventory_Type,
                    SUM(COALESCE(Inventory_Quantity, 0)) AS qty,
                    MIN(Expiry_Date) AS expiry_date,
                    MIN(First_Receipt_Date) AS first_receipt_date,
                    MIN(Manufacture_Date) AS manufacture_date
                FROM ods_sap_sernum_inventory_gm
                WHERE Create_Date = %s
                GROUP BY Factory_No, Material_No, Inventory_Location, Batch_No, Inventory_Type
                """,
                (mx_date,),
            )
            sap_rows = cur.fetchall()
        finally:
            conn.close()

        # 4. 关联本地物料主数据（描述、所属车间、计量单位）
        mat_info: Dict[tuple, Dict[str, str]] = {}
        mat_fallback: Dict[str, Dict[str, str]] = {}
        for m in db.query(
            BaseMaterial.factory_no,
            BaseMaterial.material_code,
            BaseMaterial.material_desc,
            BaseMaterial.workshop_code,
            BaseMaterial.base_uom,
        ).all():
            info = {
                "desc": m.material_desc or "",
                "ws": m.workshop_code or "",
                "uom": m.base_uom or "PC",
            }
            mat_info[(str(m.factory_no or "").strip(), str(m.material_code or "").strip())] = info
            if m.material_code and (m.material_code not in mat_fallback or info["ws"]):
                mat_fallback[str(m.material_code).strip()] = info

        # 5. 全量替换当前本地快照表（单事务原子替换）
        db.execute(text("DELETE FROM sap_ods_material_inventory"))
        batch: List[Dict[str, Any]] = []
        now_ts = datetime.now()
        for r in sap_rows:
            fno = str(r.get("Factory_No") or "").strip()
            mcode = str(r.get("Material_No") or "").strip()
            loc = str(r.get("Inventory_Location") or "").strip()
            bno = str(r.get("Batch_No") or "").strip()
            itype = str(r.get("Inventory_Type") or "").strip()
            qty = float(r.get("qty") or 0)
            if not mcode:
                continue
            mi = mat_info.get((fno, mcode)) or mat_fallback.get(mcode) or {}
            exp = str(r.get("expiry_date") or "")[:10] if r.get("expiry_date") else ""
            rcp = str(r.get("first_receipt_date") or "")[:10] if r.get("first_receipt_date") else ""
            mfg = str(r.get("manufacture_date") or "")[:10] if r.get("manufacture_date") else ""
            batch.append({
                "snapshot_date": snap_str,
                "factory_no": fno,
                "material_code": mcode,
                "material_desc": mi.get("desc", ""),
                "workshop_code": mi.get("ws", ""),
                "inventory_location": loc,
                "inventory_location_name": loc_map.get((fno, loc), ""),
                "batch_no": bno,
                "inventory_type": itype,
                "quantity": qty,
                "unit": mi.get("uom", "PC"),
                "expiry_date": exp,
                "first_receipt_date": rcp,
                "manufacture_date": mfg,
                "synced_at": now_ts,
            })

        if batch:
            chunk = 1000
            for i in range(0, len(batch), chunk):
                db.bulk_insert_mappings(SapOdsMaterialInventory, batch[i:i + chunk])
        db.commit()
        logger.info(f"[Inventory] Synced {len(batch)} rows for snapshot {snap_str}")
        return {"status": "success", "snapshot_date": snap_str, "synced": len(batch)}
    except Exception as e:
        db.rollback()
        logger.exception(f"[Inventory] sync_sap_material_inventory failed: {e}")
        return {"status": "error", "error": str(e)}
    finally:
        if own_db:
            db.close()


def fetch_order_receipt_qty_map(db, order_codes: List[str]) -> Dict[str, float]:
    """
    从 10.70.242.118 sap_inventory.accupath_ods_material_document_in 获取生产订单 101 入库总量（供 WIP 报表使用）。
    失败时静默返回空字典，不影响主报表渲染。
    """
    if not order_codes:
        return {}
    clean_codes = sorted({str(c).strip() for c in order_codes if c})
    if not clean_codes:
        return {}
    # 同时兼容带前导0和不带前导0的订单号
    query_codes = list({c for c in clean_codes} | {c.lstrip("0") for c in clean_codes if c.lstrip("0")})
    try:
        cfg = get_sap_config_dict(db)
        conn = _get_sap_readonly_conn(cfg)
        try:
            cur = conn.cursor()
            cur.execute("SHOW COLUMNS FROM accupath_ods_material_document_in")
            cols = {x["Field"].lower(): x["Field"] for x in cur.fetchall()}
            ord_col = cols.get("aufnr") or cols.get("order_no") or cols.get("order_number") or cols.get("production_order")
            qty_col = cols.get("menge") or cols.get("quantity") or cols.get("qty") or cols.get("erfmg")
            mvt_col = cols.get("bwart") or cols.get("movement_type") or cols.get("bwrtype")
            if not ord_col or not qty_col:
                return {}
            placeholders = ",".join(["%s"] * len(query_codes))
            where_mvt = f" AND `{mvt_col}` IN ('101','102')" if mvt_col else ""
            if mvt_col:
                sql = (
                    f"SELECT `{ord_col}` AS ord_no, "
                    f"SUM(CASE WHEN `{mvt_col}`='102' THEN -COALESCE(`{qty_col}`,0) ELSE COALESCE(`{qty_col}`,0) END) AS gr_qty "
                    f"FROM accupath_ods_material_document_in "
                    f"WHERE `{ord_col}` IN ({placeholders}){where_mvt} "
                    f"GROUP BY `{ord_col}`"
                )
            else:
                sql = (
                    f"SELECT `{ord_col}` AS ord_no, SUM(COALESCE(`{qty_col}`,0)) AS gr_qty "
                    f"FROM accupath_ods_material_document_in "
                    f"WHERE `{ord_col}` IN ({placeholders}) "
                    f"GROUP BY `{ord_col}`"
                )
            cur.execute(sql, query_codes)
            res: Dict[str, float] = {}
            for r in cur.fetchall():
                ono = str(r.get("ord_no") or "").strip()
                q = float(r.get("gr_qty") or 0)
                if ono:
                    res[ono] = q
                    res[ono.lstrip("0")] = q
            return res
        finally:
            conn.close()
    except Exception as e:
        logger.warning(f"[Inventory] fetch_order_receipt_qty_map skipped: {e}")
        return {}
