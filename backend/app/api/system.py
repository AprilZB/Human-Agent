from flask import Blueprint, jsonify, request
from app.core.database import SessionLocal
from app.models.system import SysConfig, SysAttendanceRule
from sqlalchemy.orm import Session
from sqlalchemy import or_

system_bp = Blueprint('system', __name__)

from app.services.llm_config_service import (
    ensure_llm_config_defaults,
    get_active_llm_config,
    save_llm_config,
    test_llm_connection,
)
from app.services.llm_prompt_service import (
    list_prompts_with_stats,
    update_prompt_template,
    list_prompt_versions,
    restore_prompt_version,
    list_prompt_run_logs,
    evaluate_prompt_run_log,
    sandbox_run_prompt,
    ai_optimize_prompt,
)
from app.services.kb_infra_service import (
    get_kb_infra_config,
    save_kb_infra_config,
    test_kb_infra,
)

ADMIN_LLM_ROLES = {"SYS_ADMIN", "PLANT_DIRECTOR"}
LLM_PROTECTED_KEYS = {"LLM_ACTIVE_PROFILE", "VLLM_API_BASE", "VLLM_MODEL_NAME"}


def _is_llm_admin() -> bool:
    role = (request.headers.get("X-User-Role") or "").strip()
    return role in ADMIN_LLM_ROLES


@system_bp.route("/configs", methods=["GET"])
def get_configs():
    db = SessionLocal()
    try:
        ensure_llm_config_defaults(db)
        configs = db.query(SysConfig).all()
        return jsonify([{"id": c.id, "config_key": c.config_key, "config_value": c.config_value, "description": c.description} for c in configs])
    finally:
        db.close()

@system_bp.route("/configs/<config_key>", methods=["PUT"])
def update_config(config_key):
    db = SessionLocal()
    try:
        if config_key in LLM_PROTECTED_KEYS and not _is_llm_admin():
            return jsonify({"error": "仅系统管理员或厂长可在后台修改大模型配置，普通用户无权修改"}), 403
        data = request.json
        config = db.query(SysConfig).filter(SysConfig.config_key == config_key).first()
        if not config:
            return jsonify({"detail": "Config not found"}), 404
        if "config_value" in data:
            config.config_value = str(data["config_value"])
        db.commit()
        return jsonify({"message": "Success", "config_key": config.config_key, "config_value": config.config_value})
    finally:
        db.close()


@system_bp.route("/llm/config", methods=["GET"])
def get_llm_config():
    db = SessionLocal()
    try:
        return jsonify(get_active_llm_config(db))
    finally:
        db.close()


@system_bp.route("/llm/config", methods=["POST"])
def update_llm_config():
    if not _is_llm_admin():
        return jsonify({"error": "仅系统管理员或厂长可在后台切换大模型，普通用户无权修改"}), 403
    db = SessionLocal()
    try:
        data = request.json or {}
        cfg = save_llm_config(
            db,
            active_profile=data.get("active_profile"),
            api_base=data.get("api_base"),
            model_name=data.get("model_name"),
        )
        return jsonify({"message": "大模型配置保存成功并已全局生效", "config": cfg})
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        db.close()


@system_bp.route("/llm/test", methods=["POST"])
def test_llm_conn():
    if not _is_llm_admin():
        return jsonify({"error": "仅系统管理员或厂长可执行大模型连通测试"}), 403
    db = SessionLocal()
    try:
        data = request.json or {}
        cfg = get_active_llm_config(db)
        api_base = data.get("api_base") or cfg["api_base"]
        model_name = data.get("model_name") or cfg["model_name"]
        return jsonify(test_llm_connection(api_base, model_name))
    finally:
        db.close()


# ================= 大模型提示词清单、多次运行复盘与在线调优接口 =================
def _req_operator_name() -> str:
    return (
        (request.json.get("operator") if request.is_json and isinstance(request.json, dict) else None)
        or request.headers.get("X-User-Name")
        or request.headers.get("X-User-Id")
        or "后台管理员"
    ).strip()


@system_bp.route("/llm/prompts", methods=["GET"])
def get_llm_prompts():
    db = SessionLocal()
    try:
        return jsonify({"prompts": list_prompts_with_stats(db)})
    finally:
        db.close()


@system_bp.route("/llm/prompts/<prompt_code>", methods=["PUT"])
def save_llm_prompt(prompt_code):
    if not _is_llm_admin():
        return jsonify({"error": "仅系统管理员或厂长可修改并发布大模型提示词"}), 403
    db = SessionLocal()
    try:
        data = request.json or {}
        updated = update_prompt_template(db, prompt_code, data, operator=_req_operator_name())
        return jsonify({"message": f"提示词已保存为 v{updated.get('current_version')} 并全局实时生效", "prompt": updated})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


@system_bp.route("/llm/prompts/<prompt_code>/versions", methods=["GET"])
def get_llm_prompt_versions(prompt_code):
    db = SessionLocal()
    try:
        return jsonify({"versions": list_prompt_versions(db, prompt_code)})
    finally:
        db.close()


@system_bp.route("/llm/prompts/<prompt_code>/restore", methods=["POST"])
def restore_llm_prompt(prompt_code):
    if not _is_llm_admin():
        return jsonify({"error": "仅系统管理员或厂长可回滚或恢复默认提示词"}), 403
    db = SessionLocal()
    try:
        data = request.json or {}
        target = str(data.get("target") or "DEFAULT").upper()
        ver_no = data.get("version_no")
        restored = restore_prompt_version(
            db,
            prompt_code,
            target=target,
            version_no=int(ver_no) if ver_no is not None else None,
            operator=_req_operator_name(),
        )
        return jsonify({"message": f"提示词已恢复并发布为 v{restored.get('current_version')}", "prompt": restored})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


@system_bp.route("/llm/prompts/runs", methods=["GET"])
def get_llm_prompt_runs():
    db = SessionLocal()
    try:
        prompt_code = (request.args.get("prompt_code") or "").strip()
        run_source = (request.args.get("run_source") or "").strip()
        status = (request.args.get("status") or "").strip()
        eval_tag = (request.args.get("eval_tag") or "").strip()
        page = max(1, int(request.args.get("page", 1)))
        size = max(1, min(50, int(request.args.get("size", 10))))
        return jsonify(
            list_prompt_run_logs(
                db,
                prompt_code=prompt_code,
                run_source=run_source,
                status=status,
                eval_tag=eval_tag,
                page=page,
                size=size,
            )
        )
    finally:
        db.close()


@system_bp.route("/llm/prompts/runs/<int:log_id>/evaluate", methods=["PUT"])
def evaluate_llm_prompt_run(log_id):
    if not _is_llm_admin():
        return jsonify({"error": "仅系统管理员或厂长可对运行样本做复盘标记"}), 403
    db = SessionLocal()
    try:
        data = request.json or {}
        res = evaluate_prompt_run_log(
            db,
            log_id=log_id,
            eval_tag=str(data.get("eval_tag") or "UNRATED"),
            eval_note=str(data.get("eval_note") or ""),
        )
        return jsonify({"message": "运行样本复盘标记已更新", "record": res})
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


@system_bp.route("/llm/prompts/<prompt_code>/sandbox-run", methods=["POST"])
def run_llm_prompt_sandbox(prompt_code):
    if not _is_llm_admin():
        return jsonify({"error": "仅系统管理员或厂长可执行提示词沙箱试运行"}), 403
    db = SessionLocal()
    try:
        data = request.json or {}
        res = sandbox_run_prompt(db, prompt_code, data)
        return jsonify(res)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


@system_bp.route("/llm/prompts/<prompt_code>/ai-optimize", methods=["POST"])
def optimize_llm_prompt_by_ai(prompt_code):
    if not _is_llm_admin():
        return jsonify({"error": "仅系统管理员或厂长可执行 AI 提示词优化诊断"}), 403
    db = SessionLocal()
    try:
        data = request.json or {}
        goal = str(data.get("optimization_goal") or "").strip()
        res = ai_optimize_prompt(db, prompt_code, optimization_goal=goal)
        return jsonify(res)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


@system_bp.route("/kb-infra/config", methods=["GET"])
def get_kb_infra_cfg():
    db = SessionLocal()
    try:
        return jsonify({"config": get_kb_infra_config(db)})
    finally:
        db.close()


@system_bp.route("/kb-infra/config", methods=["POST"])
def save_kb_infra_cfg():
    if not _is_llm_admin():
        return jsonify({"error": "仅系统管理员或厂长可修改知识库底座配置"}), 403
    db = SessionLocal()
    try:
        cfg = save_kb_infra_config(db, request.json or {})
        return jsonify({"message": "知识库底座配置保存成功", "config": cfg})
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        db.close()


@system_bp.route("/kb-infra/test", methods=["POST"])
def test_kb_infra_conn():
    if not _is_llm_admin():
        return jsonify({"error": "仅系统管理员或厂长可执行连通性测试"}), 403
    data = request.json or {}
    service = data.get("service", "")
    return jsonify(test_kb_infra(service, data.get("config") or data))


@system_bp.route("/attendance-rules", methods=["GET"])
def get_attendance_rules():
    db = SessionLocal()
    try:
        rules = db.query(SysAttendanceRule).all()
        data = []
        for r in rules:
            d = r.__dict__.copy()
            d.pop('_sa_instance_state', None)
            if d.get('start_time'):
                d['start_time'] = str(d['start_time'])
            if d.get('end_time'):
                d['end_time'] = str(d['end_time'])
            if d.get('created_at'):
                d['created_at'] = str(d['created_at'])
            data.append(d)
        return jsonify(data)
    finally:
        db.close()

@system_bp.route("/attendance-rules", methods=["POST"])
def create_attendance_rule():
    db = SessionLocal()
    try:
        data = request.json
        rule = SysAttendanceRule(**data)
        db.merge(rule)
        db.commit()
        return jsonify({"message": "success"})
    finally:
        db.close()

@system_bp.route("/attendance-rules/<shift_code>", methods=["DELETE"])
def delete_attendance_rule(shift_code):
    db = SessionLocal()
    try:
        rule = db.query(SysAttendanceRule).filter_by(shift_code=shift_code).first()
        if rule:
            db.delete(rule)
            db.commit()
        return jsonify({"message": "success"})
    finally:
        db.close()


# ================= APHR 人事系统对接与同步接口 =================
from app.services.aphr_service import (
    get_config_dict,
    set_config_dict,
    test_aphr_connection,
    sync_employees_from_aphr,
    update_scheduler_settings,
    aphr_scheduler,
    init_aphr_scheduler
)
from app.models.master_data import BaseEmployee, BaseEmployeeSkill

try:
    init_aphr_scheduler()
except:
    pass

@system_bp.route("/aphr/config", methods=["GET"])
def get_aphr_config():
    db = SessionLocal()
    try:
        cfg = get_config_dict(db)
        job = aphr_scheduler.get_job("aphr_sync_job") if aphr_scheduler.running else None
        next_run = None
        if job and job.next_run_time:
            next_run = job.next_run_time.strftime("%Y-%m-%d %H:%M:%S")
        is_running = aphr_scheduler.running and job is not None and job.next_run_time is not None
        
        return jsonify({
            "config": cfg,
            "scheduler_running": is_running,
            "next_run_time": next_run
        })
    finally:
        db.close()

@system_bp.route("/aphr/config", methods=["POST"])
def save_aphr_config():
    db = SessionLocal()
    try:
        data = request.json or {}
        set_config_dict(db, data)
        
        enabled = str(data.get("APHR_SYNC_ENABLED", "true")).lower() == "true"
        interval = int(data.get("APHR_SYNC_INTERVAL_MIN", "1440"))
        daily_time = str(data.get("APHR_DAILY_SYNC_TIME", "06:30")).strip() or "06:30"
        try:
            update_scheduler_settings(enabled, interval, daily_time)
        except Exception:
            pass
            
        return jsonify({"message": "配置保存成功", "config": get_config_dict(db)})
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        db.close()

@system_bp.route("/aphr/test", methods=["POST"])
def test_aphr_conn():
    db = SessionLocal()
    try:
        data = request.json or {}
        cfg = get_config_dict(db)
        base_url = data.get("base_url") or cfg.get("APHR_BASE_URL")
        username = data.get("username") or cfg.get("APHR_USERNAME")
        password = data.get("password") or cfg.get("APHR_PASSWORD")
        
        result = test_aphr_connection(base_url, username, password)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400
    finally:
        db.close()

@system_bp.route("/aphr/sync", methods=["POST"])
def trigger_aphr_sync():
    try:
        custom_cfg = request.json or None
        report = sync_employees_from_aphr(custom_cfg)
        return jsonify(report)
    except Exception as e:
        return jsonify({"error": str(e), "status": "FAILED"}), 500

@system_bp.route("/aphr/employees", methods=["GET"])
def get_aphr_synced_employees():
    db = SessionLocal()
    try:
        page = int(request.args.get("page", 1))
        size = int(request.args.get("size", 10))
        keyword = request.args.get("keyword", "").strip()
        status_filter = request.args.get("status", "").strip()
        
        q = db.query(BaseEmployee)
        if keyword:
            q = q.filter(or_(
                BaseEmployee.employee_id.like(f"%{keyword}%"),
                BaseEmployee.name.like(f"%{keyword}%"),
                BaseEmployee.ad_account.like(f"%{keyword}%"),
                BaseEmployee.workshop_code.like(f"%{keyword}%"),
                BaseEmployee.department_name.like(f"%{keyword}%"),
                BaseEmployee.position.like(f"%{keyword}%"),
                BaseEmployee.direct_manager_name.like(f"%{keyword}%"),
                BaseEmployee.department_head_name.like(f"%{keyword}%")
            ))
        if status_filter:
            q = q.filter(BaseEmployee.status == status_filter)
            
        total = q.count()
        items = q.order_by(BaseEmployee.employee_id.asc()).offset((page - 1) * size).limit(size).all()
        eids = [emp.employee_id for emp in items]
        skill_details_map = {}
        if eids:
            sk_rows = (
                db.query(BaseEmployeeSkill)
                .filter(BaseEmployeeSkill.employee_id.in_(eids))
                .order_by(BaseEmployeeSkill.workshop_name.asc(), BaseEmployeeSkill.position_name.asc())
                .all()
            )
            for sk in sk_rows:
                skill_details_map.setdefault(sk.employee_id, []).append({
                    "position_name": sk.position_name,
                    "position_nature": sk.position_nature or "一般工序",
                    "workshop_name": sk.workshop_name or "",
                    "end_date": sk.end_date.isoformat() if sk.end_date else None,
                    "status": sk.status or "有效",
                })
        
        records = []
        for emp in items:
            records.append({
                "employee_id": emp.employee_id,
                "name": emp.name,
                "ad_account": emp.ad_account or "",
                "phone": emp.phone or "",
                "department_name": emp.department_name or "未分配部门",
                "status": emp.status or "在职",
                "direct_manager_name": emp.direct_manager_name or "无",
                "direct_manager_id": emp.direct_manager_id,
                "department_head_name": emp.department_head_name or "无",
                "department_head_id": emp.department_head_id,
                "bu_head_name": emp.bu_head_name or "无",
                "bu_head_id": emp.bu_head_id,
                "position": emp.position or "未设置岗位",
                "workshop_code": emp.workshop_code,
                "health_cert_status": emp.health_cert_status or "无健康证",
                "work_cert_status": emp.work_cert_status or "无上岗证",
                "skills": emp.skills or [],
                "skill_details": skill_details_map.get(emp.employee_id, []),
                "created_at": emp.created_at.strftime("%Y-%m-%d %H:%M:%S") if emp.created_at else None
            })
            
        return jsonify({
            "total": total,
            "page": page,
            "size": size,
            "records": records
        })
    finally:
        db.close()


# ================= 钉钉中台消息推送接口 =================
from app.services.dingtalk_service import (
    get_dingtalk_user_by_employee_id,
    send_dingtalk_work_notification,
    batch_send_by_employee_ids,
    get_dingtalk_service_url,
    test_dingtalk_connection
)

@system_bp.route("/dingtalk/service-info", methods=["GET"])
def get_dingtalk_info():
    url = get_dingtalk_service_url()
    return jsonify({
        "service_url": url,
        "test_users": [
            {"name": "张勃", "employee_id": "404256402", "department": "企划部 / 智能制造部", "mobile": "15957270693"},
            {"name": "李丽丽", "employee_id": "404191243", "department": "百通-生产部", "mobile": "15905838558"}
        ]
    })

@system_bp.route("/dingtalk/test-connection", methods=["GET", "POST"])
def check_dingtalk_conn():
    res = test_dingtalk_connection()
    return jsonify(res)

@system_bp.route("/dingtalk/user/<employee_id>", methods=["GET"])
def get_dingtalk_user(employee_id):
    user = get_dingtalk_user_by_employee_id(employee_id)
    if not user:
        return jsonify({"found": False, "message": f"未找到工号 {employee_id} 对应的钉钉用户"}), 404
    return jsonify({"found": True, "user": user})

@system_bp.route("/dingtalk/test", methods=["POST"])
def test_dingtalk_push():
    data = request.json or {}
    employee_id = data.get("employee_id")
    message = data.get("message", "【甲丁智能体】这是一条来自系统管理员界面的钉钉工作消息推送测试。")
    title = data.get("title", "【测试】钉钉工作消息")
    
    if not employee_id or employee_id == "ALL":
        target_ids = ["404256402", "404191243"]
        report = batch_send_by_employee_ids(target_ids, message, title)
        return jsonify(report)
    else:
        result = send_dingtalk_work_notification(str(employee_id).strip(), message, title)
        return jsonify(result)

@system_bp.route("/dingtalk/send", methods=["POST"])
def send_dingtalk_message():
    data = request.json or {}
    employee_ids = data.get("employee_ids") or []
    if isinstance(employee_ids, str):
        employee_ids = [e.strip() for e in employee_ids.split(",") if e.strip()]
    message = data.get("message", "【甲丁智能体】工作提醒通知")
    title = data.get("title", "【工作提醒】")
    
    if not employee_ids:
        return jsonify({"error": "缺少员工工号列表 employee_ids"}), 400
        
    report = batch_send_by_employee_ids(employee_ids, message, title)
    return jsonify(report)


# ================= 钉钉《生产异常汇报》同步与知识库归档接口 =================
from app.services.dingtalk_anomaly_service import (
    sync_dingtalk_anomalies,
    get_anomaly_sync_status,
)


@system_bp.route("/dingtalk/anomalies/status", methods=["GET"])
def get_dingtalk_anomaly_status():
    db = SessionLocal()
    try:
        return jsonify(get_anomaly_sync_status(db))
    finally:
        db.close()


@system_bp.route("/dingtalk/anomalies/sync", methods=["POST"])
def trigger_dingtalk_anomaly_sync():
    try:
        data = request.json or {}
        mode = str(data.get("mode", "incremental")).strip().lower()
        if mode not in ("incremental", "full"):
            mode = "incremental"
        report = sync_dingtalk_anomalies(mode=mode)
        return jsonify(report)
    except RuntimeError as e:
        return jsonify({"error": str(e), "status": "BUSY"}), 409
    except Exception as e:
        return jsonify({"error": str(e), "status": "FAILED"}), 500


# ================= SAP 数据中台同步接口 =================
from app.services.sap_sync_service import (
    ensure_sap_sync_tables_and_columns,
    get_sap_config_dict,
    set_sap_config_dict,
    test_sap_connection,
    sync_from_sap,
    update_sap_scheduler_enabled,
    get_sap_scheduler_status,
)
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
from app.models.master_data import BaseMaterial, BaseRouting, BaseBom
from app.models.production import BaseProcess, BizProductionOrder, BizProductionConfirmation


@system_bp.route("/sap/config", methods=["GET"])
def get_sap_config():
    db = SessionLocal()
    try:
        ensure_sap_sync_tables_and_columns()
        cfg = get_sap_config_dict(db)
        sched = get_sap_scheduler_status()
        local_stats = {
            "ods_materials": db.query(SapOdsMaterialMain).count(),
            "ods_operations": db.query(SapOdsOrderOperation).count(),
            "ods_components": db.query(SapOdsOrderComponent).count(),
            "ods_confirmations": db.query(SapOdsOrderConfirmation).count(),
            "ods_order_statuses": db.query(SapOdsOrderStatus).count(),
            "ods_operation_statuses": db.query(SapOdsOperationStatus).count(),
            "materials": db.query(BaseMaterial).count(),
            "processes": db.query(BaseProcess).count(),
            "routings": db.query(BaseRouting).count(),
            "boms": db.query(BaseBom).count(),
            "orders": db.query(BizProductionOrder).count(),
            "confirmations": db.query(BizProductionConfirmation).count(),
        }
        return jsonify({
            "config": cfg,
            "scheduler": sched,
            "local_stats": local_stats,
        })
    finally:
        db.close()


@system_bp.route("/sap/config", methods=["POST"])
def save_sap_config():
    db = SessionLocal()
    try:
        data = request.json or {}
        set_sap_config_dict(db, data)
        if "SAP_SYNC_ENABLED" in data:
            enabled = str(data.get("SAP_SYNC_ENABLED", "true")).lower() == "true"
            try:
                update_sap_scheduler_enabled(enabled)
            except Exception:
                pass
        return jsonify({
            "message": "SAP 中台配置保存成功",
            "config": get_sap_config_dict(db),
            "scheduler": get_sap_scheduler_status(),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        db.close()


@system_bp.route("/sap/test", methods=["POST"])
def test_sap_conn():
    try:
        data = request.json or {}
        custom_cfg = {}
        for k in ["SAP_DB_HOST", "SAP_DB_PORT", "SAP_DB_NAME", "SAP_DB_USER", "SAP_DB_PASSWORD", "SAP_SYNC_DOC_START_DATE"]:
            if data.get(k) is not None:
                custom_cfg[k] = data.get(k)
        result = test_sap_connection(custom_cfg or None)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@system_bp.route("/sap/sync", methods=["POST"])
def trigger_sap_sync():
    try:
        data = request.json or {}
        mode = str(data.get("mode", "incremental")).strip().lower()
        if mode not in ("incremental", "full"):
            mode = "incremental"
        custom_cfg = {}
        for k in ["SAP_DB_HOST", "SAP_DB_PORT", "SAP_DB_NAME", "SAP_DB_USER", "SAP_DB_PASSWORD", "SAP_SYNC_DOC_START_DATE"]:
            if data.get(k) is not None:
                custom_cfg[k] = data.get(k)
        report = sync_from_sap(mode=mode, trigger_type="MANUAL", custom_config=custom_cfg or None)
        return jsonify(report)
    except RuntimeError as e:
        return jsonify({"error": str(e), "status": "BUSY"}), 409
    except Exception as e:
        return jsonify({"error": str(e), "status": "FAILED"}), 500


# ================= 统一异常预警中心（规则配置 / 自动巡检 / 事件闭环 / 钉钉催办） =================
from datetime import datetime as _dt
from app.models.alert_engine import SysAlertRule, BizAlertEvent
from app.services.alert_engine_service import (
    ensure_alert_tables_and_rules,
    run_alert_scan,
    alert_scheduler,
    SEVERITY_LABELS,
)


@system_bp.route("/alerts/rules", methods=["GET"])
def list_alert_rules():
    ensure_alert_tables_and_rules()
    db = SessionLocal()
    try:
        rules = db.query(SysAlertRule).order_by(SysAlertRule.sort_order.asc()).all()
        active_counts = {}
        from sqlalchemy import func
        for rcode, cnt in (
            db.query(BizAlertEvent.rule_code, func.count(BizAlertEvent.id))
            .filter(BizAlertEvent.status.in_(["OPEN", "ACKED"]))
            .group_by(BizAlertEvent.rule_code)
            .all()
        ):
            active_counts[rcode] = int(cnt)

        last_scan_cfg = db.query(SysConfig).filter(SysConfig.config_key == "ALERT_ENGINE_LAST_SCAN_TIME").first()
        job = alert_scheduler.get_job("alert_engine_scan_job") if alert_scheduler.running else None
        next_run = job.next_run_time.strftime("%Y-%m-%d %H:%M:%S") if (job and job.next_run_time) else None

        return jsonify({
            "rules": [
                {
                    "rule_code": r.rule_code,
                    "rule_name": r.rule_name,
                    "category": r.category,
                    "description": r.description,
                    "is_enabled": bool(r.is_enabled),
                    "default_severity": r.default_severity,
                    "threshold_warn": float(r.threshold_warn) if r.threshold_warn is not None else None,
                    "threshold_critical": float(r.threshold_critical) if r.threshold_critical is not None else None,
                    "threshold_unit": r.threshold_unit or "",
                    "scope_role": r.scope_role,
                    "show_in_marquee": bool(r.show_in_marquee),
                    "notify_dingtalk": bool(r.notify_dingtalk),
                    "notify_target_ids": r.notify_target_ids or "",
                    "cooldown_minutes": r.cooldown_minutes or 240,
                    "active_count": active_counts.get(r.rule_code, 0),
                }
                for r in rules
            ],
            "scheduler": {
                "running": bool(alert_scheduler.running and job is not None),
                "interval_minutes": 15,
                "last_scan_time": last_scan_cfg.config_value if last_scan_cfg else "",
                "next_run_time": next_run,
            },
        })
    finally:
        db.close()


@system_bp.route("/alerts/rules/<rule_code>", methods=["PUT"])
def update_alert_rule(rule_code):
    ensure_alert_tables_and_rules()
    db = SessionLocal()
    try:
        rule = db.query(SysAlertRule).filter(SysAlertRule.rule_code == rule_code).first()
        if not rule:
            return jsonify({"error": f"规则 {rule_code} 不存在"}), 404
        data = request.json or {}
        if "is_enabled" in data:
            rule.is_enabled = bool(data["is_enabled"])
        if "default_severity" in data:
            rule.default_severity = str(data["default_severity"])
        if "threshold_warn" in data and data["threshold_warn"] is not None:
            rule.threshold_warn = data["threshold_warn"]
        if "threshold_critical" in data and data["threshold_critical"] is not None:
            rule.threshold_critical = data["threshold_critical"]
        if "show_in_marquee" in data:
            rule.show_in_marquee = bool(data["show_in_marquee"])
        if "notify_dingtalk" in data:
            rule.notify_dingtalk = bool(data["notify_dingtalk"])
        if "notify_target_ids" in data:
            rule.notify_target_ids = str(data["notify_target_ids"] or "").strip()
        if "cooldown_minutes" in data and data["cooldown_minutes"] is not None:
            rule.cooldown_minutes = max(10, int(data["cooldown_minutes"]))
        db.commit()
        return jsonify({"message": f"规则 {rule.rule_name} 配置已更新"})
    except Exception as e:
        db.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        db.close()


@system_bp.route("/alerts/scan", methods=["POST"])
def trigger_alert_scan():
    try:
        report = run_alert_scan(trigger_type="MANUAL")
        return jsonify(report)
    except RuntimeError as e:
        return jsonify({"error": str(e), "status": "BUSY"}), 409
    except Exception as e:
        return jsonify({"error": str(e), "status": "FAILED"}), 500


@system_bp.route("/alerts/events", methods=["GET"])
def list_alert_events():
    ensure_alert_tables_and_rules()
    db = SessionLocal()
    try:
        from sqlalchemy import func
        page = int(request.args.get("page", 1))
        size = int(request.args.get("size", 15))
        category = request.args.get("category", "").strip()
        severity = request.args.get("severity", "").strip()
        status = request.args.get("status", "ACTIVE").strip()  # ACTIVE (OPEN+ACKED) | ALL | OPEN | ACKED | RESOLVED | AUTO_RESOLVED | IGNORED
        rule_code = request.args.get("rule_code", "").strip()
        workshop = request.args.get("workshop_code", "").strip()
        keyword = request.args.get("keyword", "").strip()

        q = db.query(BizAlertEvent)
        if status == "ACTIVE":
            q = q.filter(BizAlertEvent.status.in_(["OPEN", "ACKED"]))
        elif status and status != "ALL":
            q = q.filter(BizAlertEvent.status == status)
        if category:
            q = q.filter(BizAlertEvent.category == category)
        if severity:
            q = q.filter(BizAlertEvent.severity == severity)
        if rule_code:
            q = q.filter(BizAlertEvent.rule_code == rule_code)
        if workshop:
            q = q.filter(BizAlertEvent.workshop_code.like(f"%{workshop}%"))
        if keyword:
            q = q.filter(or_(
                BizAlertEvent.title.like(f"%{keyword}%"),
                BizAlertEvent.target_id.like(f"%{keyword}%"),
                BizAlertEvent.target_name.like(f"%{keyword}%"),
                BizAlertEvent.workshop_code.like(f"%{keyword}%"),
            ))

        total = q.count()
        items = (
            q.order_by(
                (BizAlertEvent.status != "OPEN").asc(),
                (BizAlertEvent.severity != "CRITICAL").asc(),
                BizAlertEvent.last_detected_at.desc(),
            )
            .offset((page - 1) * size)
            .limit(size)
            .all()
        )

        # 全局活跃统计摘要
        open_cnt = db.query(BizAlertEvent).filter(BizAlertEvent.status == "OPEN").count()
        acked_cnt = db.query(BizAlertEvent).filter(BizAlertEvent.status == "ACKED").count()
        crit_cnt = db.query(BizAlertEvent).filter(BizAlertEvent.status.in_(["OPEN", "ACKED"]), BizAlertEvent.severity == "CRITICAL").count()
        resolved_cnt = db.query(BizAlertEvent).filter(BizAlertEvent.status.in_(["RESOLVED", "AUTO_RESOLVED"])).count()
        by_cat = {
            cat: int(cnt)
            for cat, cnt in db.query(BizAlertEvent.category, func.count(BizAlertEvent.id))
            .filter(BizAlertEvent.status.in_(["OPEN", "ACKED"]))
            .group_by(BizAlertEvent.category)
            .all()
        }

        records = [
            {
                "id": ev.id,
                "rule_code": ev.rule_code,
                "category": ev.category,
                "severity": ev.severity,
                "severity_label": SEVERITY_LABELS.get(ev.severity, ev.severity),
                "status": ev.status,
                "workshop_code": ev.workshop_code or "",
                "team_code": ev.team_code or "",
                "target_type": ev.target_type or "",
                "target_id": ev.target_id or "",
                "target_name": ev.target_name or "",
                "metric_value": ev.metric_value or "",
                "threshold_value": ev.threshold_value or "",
                "title": ev.title,
                "detail": ev.detail or "",
                "hit_count": ev.hit_count or 1,
                "dingtalk_notified": bool(ev.dingtalk_notified),
                "last_notified_at": ev.last_notified_at.strftime("%Y-%m-%d %H:%M") if ev.last_notified_at else None,
                "handled_by": ev.handled_by or "",
                "handle_note": ev.handle_note or "",
                "first_detected_at": ev.first_detected_at.strftime("%Y-%m-%d %H:%M") if ev.first_detected_at else None,
                "last_detected_at": ev.last_detected_at.strftime("%Y-%m-%d %H:%M") if ev.last_detected_at else None,
                "resolved_at": ev.resolved_at.strftime("%Y-%m-%d %H:%M") if ev.resolved_at else None,
            }
            for ev in items
        ]

        return jsonify({
            "total": total,
            "page": page,
            "size": size,
            "summary": {
                "open": open_cnt,
                "acked": acked_cnt,
                "critical": crit_cnt,
                "resolved": resolved_cnt,
                "by_category": by_cat,
            },
            "records": records,
        })
    finally:
        db.close()


@system_bp.route("/alerts/events/<int:event_id>/action", methods=["POST"])
def handle_alert_event_action(event_id):
    db = SessionLocal()
    try:
        ev = db.query(BizAlertEvent).filter(BizAlertEvent.id == event_id).first()
        if not ev:
            return jsonify({"error": "预警事件不存在"}), 404
        data = request.json or {}
        action = str(data.get("action", "ACK")).upper()
        note = str(data.get("handle_note") or "").strip()
        operator = str(data.get("handled_by") or "管理员").strip()
        now_dt = _dt.now()

        if action == "ACK":
            ev.status = "ACKED"
        elif action == "RESOLVE":
            ev.status = "RESOLVED"
            ev.resolved_at = now_dt
        elif action == "IGNORE":
            ev.status = "IGNORED"
            ev.resolved_at = now_dt
        elif action == "REOPEN":
            ev.status = "OPEN"
            ev.resolved_at = None
        else:
            return jsonify({"error": f"不支持的操作: {action}"}), 400

        ev.handled_by = operator
        ev.handled_at = now_dt
        if note:
            ev.handle_note = note[:500]
        db.commit()
        return jsonify({"message": "操作成功", "status": ev.status})
    finally:
        db.close()


@system_bp.route("/alerts/events/<int:event_id>/notify", methods=["POST"])
def notify_alert_event_dingtalk(event_id):
    """手动一键通过钉钉工作通知推送预警催办给指定工号（或默认责任人/员工本人）"""
    db = SessionLocal()
    try:
        ev = db.query(BizAlertEvent).filter(BizAlertEvent.id == event_id).first()
        if not ev:
            return jsonify({"error": "预警事件不存在"}), 404
        data = request.json or {}
        targets = data.get("employee_ids") or []
        if isinstance(targets, str):
            targets = [x.strip() for x in targets.split(",") if x.strip()]
        if not targets:
            rule = db.query(SysAlertRule).filter(SysAlertRule.rule_code == ev.rule_code).first()
            if rule and rule.notify_target_ids:
                targets = [x.strip() for x in rule.notify_target_ids.split(",") if x.strip()]
            elif ev.target_type == "EMPLOYEE" and ev.target_id:
                targets = [ev.target_id]
        if not targets:
            return jsonify({"error": "请填写接收人员工号（employee_ids）"}), 400

        report = batch_send_by_employee_ids(
            targets,
            message=f"【异常预警催办-{ev.category}】{ev.title}\n当前指标：{ev.metric_value or '-'}（阈值：{ev.threshold_value or '-'}）\n详情：{ev.detail or ''}",
            title=f"【{SEVERITY_LABELS.get(ev.severity, '预警')}】{ev.category}异常催办",
        )
        ev.dingtalk_notified = True
        ev.last_notified_at = _dt.now()
        ev.notified_targets = ",".join(targets)
        db.commit()
        return jsonify({"message": "钉钉催办已发送", "report": report})
    finally:
        db.close()


@system_bp.route("/sap/logs", methods=["GET"])
def get_sap_sync_logs():
    db = SessionLocal()
    try:
        ensure_sap_sync_tables_and_columns()
        page = int(request.args.get("page", 1))
        size = int(request.args.get("size", 10))
        q = db.query(SapSyncLog).order_by(SapSyncLog.id.desc())
        total = q.count()
        items = q.offset((page - 1) * size).limit(size).all()
        records = []
        for item in items:
            records.append({
                "id": item.id,
                "trigger_type": item.trigger_type,
                "sync_mode": item.sync_mode,
                "status": item.status,
                "mat_fetched": item.mat_fetched or 0,
                "mat_upserted": item.mat_upserted or 0,
                "op_fetched": item.op_fetched or 0,
                "comp_fetched": item.comp_fetched or 0,
                "conf_fetched": getattr(item, "conf_fetched", 0) or 0,
                "conf_upserted": getattr(item, "conf_upserted", 0) or 0,
                "order_status_fetched": getattr(item, "order_status_fetched", 0) or 0,
                "op_status_fetched": getattr(item, "op_status_fetched", 0) or 0,
                "order_generated": getattr(item, "order_generated", 0) or 0,
                "process_generated": item.process_generated or 0,
                "routing_generated": item.routing_generated or 0,
                "bom_generated": item.bom_generated or 0,
                "duration_sec": item.duration_sec or 0,
                "error_message": item.error_message,
                "started_at": item.started_at.strftime("%Y-%m-%d %H:%M:%S") if item.started_at else None,
                "finished_at": item.finished_at.strftime("%Y-%m-%d %H:%M:%S") if item.finished_at else None,
            })
        return jsonify({"total": total, "page": page, "size": size, "records": records})
    finally:
        db.close()


@system_bp.route("/sap/status-mappings", methods=["GET"])
def get_sap_status_mappings():
    db = SessionLocal()
    try:
        ensure_sap_sync_tables_and_columns()
        rows = db.query(SapStatusMapping).order_by(SapStatusMapping.priority.desc(), SapStatusMapping.id.asc()).all()
        return jsonify([{
            "id": r.id,
            "scope": r.scope,
            "sap_status_number": r.sap_status_number,
            "sap_status_code": r.sap_status_code,
            "sap_status_desc": r.sap_status_desc,
            "local_status_code": r.local_status_code,
            "local_status_label": r.local_status_label,
            "tag_type": r.tag_type,
            "priority": r.priority,
            "is_terminal": bool(r.is_terminal),
            "remark": r.remark,
        } for r in rows])
    finally:
        db.close()


# ================= 每日出勤日报邮件推送配置与控制 =================

@system_bp.route("/email-report/config", methods=["GET", "POST"])
def email_report_config_api():
    """读取或保存 SMTP 与每日 09:00 出勤日报推送配置"""
    from app.services.attendance_report_service import (
        ensure_email_report_tables,
        get_email_config_dict,
        save_email_config_dict,
    )
    ensure_email_report_tables()
    db = SessionLocal()
    try:
        if request.method == "GET":
            return jsonify(get_email_config_dict(db, mask_password=True))
        data = request.get_json(silent=True) or {}
        saved = save_email_config_dict(db, data)
        return jsonify({"success": True, "config": saved})
    finally:
        db.close()


@system_bp.route("/email-report/preview", methods=["GET"])
def email_report_preview_api():
    """按日期预览全部独立车间与事业部出勤日报邮件内容与收件人清单"""
    from datetime import date as dt_date, timedelta
    from app.services.attendance_report_service import build_independent_daily_email_jobs

    date_str = (request.args.get("report_date") or "").strip()
    if date_str:
        try:
            target_d = dt_date.fromisoformat(date_str)
        except Exception:
            return jsonify({"error": "日期格式错误，请使用 YYYY-MM-DD"}), 400
    else:
        target_d = dt_date.today() - timedelta(days=1)

    db = SessionLocal()
    try:
        jobs = build_independent_daily_email_jobs(db, target_d)
        # 预览接口返回所有独立任务（含完整 HTML，供前端直接 iframe/v-html 预览）
        out = []
        for j in jobs:
            out.append({
                "report_date": j["report_date"],
                "scope_type": j["scope_type"],
                "scope_key": j["scope_key"],
                "subject": j["subject"],
                "recipients": j["recipients"],
                "summary": j["summary"],
                "html_body": j["html_body"],
            })
        return jsonify({"report_date": target_d.isoformat(), "jobs": out})
    finally:
        db.close()


@system_bp.route("/email-report/test-send", methods=["POST"])
def email_report_test_send_api():
    """向指定测试邮箱发送 1 封独立出勤日报预览邮件，验证 SMTP 连通性"""
    from datetime import date as dt_date, timedelta
    from app.models.system import SysEmailSendLog
    from app.services.attendance_report_service import (
        build_independent_daily_email_jobs,
        ensure_email_report_tables,
        get_email_config_dict,
        send_smtp_html_email,
    )

    ensure_email_report_tables()
    data = request.get_json(silent=True) or {}
    test_email = (data.get("test_email") or "").strip()
    if not test_email or "@" not in test_email:
        return jsonify({"error": "请填写有效的测试收件邮箱"}), 400

    date_str = (data.get("report_date") or "").strip()
    target_d = dt_date.fromisoformat(date_str) if date_str else (dt_date.today() - timedelta(days=1))
    scope_type = (data.get("scope_type") or "").strip()
    scope_key = (data.get("scope_key") or "").strip()

    db = SessionLocal()
    try:
        cfg = get_email_config_dict(db, mask_password=False)
        jobs = build_independent_daily_email_jobs(db, target_d)
        picked = None
        for j in jobs:
            if (not scope_type or j["scope_type"] == scope_type) and (not scope_key or j["scope_key"] == scope_key):
                picked = j
                break
        if not picked and jobs:
            picked = jobs[0]
        if not picked:
            return jsonify({"error": "当前无可用车间或事业部出勤数据"}), 400

        subject = f"[测试发送] {picked['subject']}"
        try:
            send_smtp_html_email(cfg, test_email, subject, picked["html_body"])
            db.add(SysEmailSendLog(
                report_date=picked["report_date"],
                scope_type="TEST",
                scope_key=picked["scope_key"],
                recipient_name="测试收件人",
                recipient_email=test_email,
                subject=subject,
                summary_json=picked["summary"],
                status="SENT",
                trigger_type="TEST",
            ))
            db.commit()
            return jsonify({"success": True, "message": f"测试邮件已发送至 {test_email}", "subject": subject})
        except Exception as e:
            db.add(SysEmailSendLog(
                report_date=picked["report_date"],
                scope_type="TEST",
                scope_key=picked["scope_key"],
                recipient_name="测试收件人",
                recipient_email=test_email,
                subject=subject,
                summary_json=picked["summary"],
                status="FAILED",
                error_msg=str(e)[:500],
                trigger_type="TEST",
            ))
            db.commit()
            return jsonify({"error": f"SMTP 发送失败: {str(e)}"}), 500
    finally:
        db.close()


@system_bp.route("/email-report/send-now", methods=["POST"])
def email_report_send_now_api():
    """手工触发指定日期（默认前一天 T-1）的正式独立邮件推送"""
    from datetime import date as dt_date, timedelta
    from app.services.attendance_report_service import dispatch_daily_attendance_emails

    data = request.get_json(silent=True) or {}
    date_str = (data.get("report_date") or "").strip()
    target_d = dt_date.fromisoformat(date_str) if date_str else (dt_date.today() - timedelta(days=1))
    scope_type = (data.get("scope_type") or "").strip() or None
    scope_key = (data.get("scope_key") or "").strip() or None
    force_resend = bool(data.get("force_resend", False))

    res = dispatch_daily_attendance_emails(
        report_date=target_d,
        trigger_type="MANUAL",
        scope_type_filter=scope_type,
        scope_key_filter=scope_key,
        force_resend=force_resend,
    )
    return jsonify(res)


@system_bp.route("/email-report/logs", methods=["GET"])
def email_report_logs_api():
    """查询出勤日报邮件发送历史日志"""
    from app.models.system import SysEmailSendLog
    from app.services.attendance_report_service import ensure_email_report_tables

    ensure_email_report_tables()
    page = max(1, int(request.args.get("page", 1)))
    size = min(100, max(1, int(request.args.get("size", 20))))
    db = SessionLocal()
    try:
        q = db.query(SysEmailSendLog).order_by(SysEmailSendLog.id.desc())
        total = q.count()
        rows = q.offset((page - 1) * size).limit(size).all()
        return jsonify({
            "total": total,
            "page": page,
            "size": size,
            "records": [{
                "id": r.id,
                "report_date": r.report_date,
                "scope_type": r.scope_type,
                "scope_key": r.scope_key,
                "recipient_id": r.recipient_id,
                "recipient_name": r.recipient_name,
                "recipient_email": r.recipient_email,
                "subject": r.subject,
                "summary": r.summary_json,
                "status": r.status,
                "error_msg": r.error_msg,
                "trigger_type": r.trigger_type,
                "sent_at": r.sent_at.strftime("%Y-%m-%d %H:%M:%S") if r.sent_at else None,
            } for r in rows],
        })
    finally:
        db.close()


# ================= APHR 考勤高时效同步配置与手工触发 =================

@system_bp.route("/aphr/attendance-sync/config", methods=["GET", "POST"])
def aphr_attendance_sync_config_api():
    """读取或更新 APHR 考勤分时段高时效同步开关与运行状态"""
    from app.services.aphr_service import (
        get_attendance_sync_status,
        set_config_dict,
        update_attendance_scheduler_enabled,
    )
    db = SessionLocal()
    try:
        if request.method == "GET":
            return jsonify(get_attendance_sync_status(db))
        data = request.get_json(silent=True) or {}
        enabled = bool(data.get("enabled", True))
        set_config_dict(db, {"APHR_ATT_SYNC_ENABLED": "true" if enabled else "false"})
        update_attendance_scheduler_enabled(enabled)
        return jsonify({"success": True, **get_attendance_sync_status(db)})
    finally:
        db.close()


@system_bp.route("/aphr/attendance-sync/run", methods=["POST"])
def aphr_attendance_sync_run_api():
    """手工触发 APHR 考勤同步（支持近 N 天增量、自定义日期区间、或一键回补本月）"""
    from datetime import date as dt_date
    from app.services.aphr_service import sync_attendance_from_aphr

    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or "recent").strip().lower()
    start_date = (data.get("start_date") or "").strip() or None
    end_date = (data.get("end_date") or "").strip() or None
    days_back = int(data.get("days_back") or 2)

    if mode == "current_month":
        today = dt_date.today()
        start_date = today.replace(day=1).isoformat()
        end_date = today.isoformat()

    try:
        report = sync_attendance_from_aphr(
            start_date=start_date,
            end_date=end_date,
            days_back=days_back,
            trigger_type="MANUAL",
        )
        return jsonify(report)
    except RuntimeError as re_err:
        return jsonify({"error": str(re_err)}), 409
    except Exception as e:
        return jsonify({"error": f"APHR 考勤同步失败: {str(e)}"}), 500


# ================= 盖雅 (Gaia) 排班/请假/出差/加班双接口对接 =================

@system_bp.route("/gaia/config", methods=["GET", "POST"])
def gaia_config_api():
    """读取或保存盖雅接口配置、微创/脉通标准公司代码字典与定时调度开关"""
    from app.services.gaia_service import (
        ensure_gaia_tables_and_columns,
        get_gaia_config_dict,
        get_gaia_scheduler_status,
        set_gaia_config_dict,
        update_gaia_scheduler_enabled,
    )

    ensure_gaia_tables_and_columns()
    db = SessionLocal()
    try:
        if request.method == "GET":
            return jsonify({
                "config": get_gaia_config_dict(db, mask_secret=True),
                "scheduler": get_gaia_scheduler_status(db),
            })

        data = request.get_json(silent=True) or {}
        set_gaia_config_dict(db, data)
        if "GAIA_SYNC_ENABLED" in data:
            enabled = str(data.get("GAIA_SYNC_ENABLED", "false")).lower() == "true"
            try:
                update_gaia_scheduler_enabled(enabled)
            except Exception:
                pass
        return jsonify({
            "message": "盖雅配置已保存",
            "config": get_gaia_config_dict(db, mask_secret=True),
            "scheduler": get_gaia_scheduler_status(db),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        db.close()


@system_bp.route("/gaia/test", methods=["POST"])
def gaia_test_api():
    """测试盖雅 AccessToken 鉴权连通性（支持单公司代码或一键验证全部 6 个公司代码）"""
    from app.services.gaia_service import test_gaia_connection

    data = request.get_json(silent=True) or {}
    try:
        res = test_gaia_connection(
            base_url=data.get("base_url") or data.get("GAIA_BASE_URL"),
            app_id=data.get("app_id") or data.get("GAIA_APP_ID"),
            secret=data.get("secret") or data.get("GAIA_APP_SECRET"),
            company_code=data.get("company_code") or data.get("GAIA_COMPANY_CODE"),
            test_all_companies=bool(data.get("test_all_companies", False)),
        )
        return jsonify(res)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@system_bp.route("/gaia/attendance/preview", methods=["POST"])
def gaia_attendance_preview_api():
    """实时查询盖雅 GetAttendanceDetail 并关联本地 APHR 打卡时间进行对比预览"""
    from datetime import date as dt_date, timedelta
    from app.services.gaia_service import preview_gaia_attendance_detail

    data = request.get_json(silent=True) or {}
    today = dt_date.today()
    s_date = (data.get("start_date") or (today - timedelta(days=6)).isoformat()).strip()[:10]
    e_date = (data.get("end_date") or today.isoformat()).strip()[:10]
    unit_code = (data.get("unit_code") or "").strip()
    emp_id = (data.get("emp_id") or "").strip()
    company_code = (data.get("company_code") or "").strip() or None

    try:
        res = preview_gaia_attendance_detail(
            start_date=s_date,
            end_date=e_date,
            unit_code=unit_code,
            emp_id=emp_id,
            company_code=company_code,
        )
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@system_bp.route("/gaia/attendance/sync", methods=["POST"])
def gaia_attendance_sync_api():
    """手动触发盖雅排班/请假/出差/加班明细同步并与本地 APHR 打卡记录无损融合"""
    from datetime import date as dt_date
    from app.services.gaia_service import sync_attendance_detail_from_gaia

    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or "range").strip().lower()
    start_date = (data.get("start_date") or "").strip() or None
    end_date = (data.get("end_date") or "").strip() or None
    emp_id = (data.get("emp_id") or "").strip()
    company_code = (data.get("company_code") or "").strip() or None

    raw_uc = data.get("unit_codes") if data.get("unit_codes") is not None else data.get("unit_code")
    unit_codes = None
    if isinstance(raw_uc, list):
        unit_codes = [str(x).strip() for x in raw_uc if str(x).strip()]
    elif isinstance(raw_uc, str) and raw_uc.strip():
        unit_codes = [x.strip() for x in raw_uc.split(",") if x.strip()]

    if mode == "current_month":
        today = dt_date.today()
        start_date = today.replace(day=1).isoformat()
        end_date = today.isoformat()

    try:
        report = sync_attendance_detail_from_gaia(
            start_date=start_date,
            end_date=end_date,
            unit_codes=unit_codes,
            emp_id=emp_id,
            company_code=company_code,
            lookback_days=int(data["lookback_days"]) if data.get("lookback_days") is not None else None,
            future_days=int(data["future_days"]) if data.get("future_days") is not None else None,
            trigger_type="MANUAL",
        )
        return jsonify(report)
    except RuntimeError as re_err:
        return jsonify({"error": str(re_err), "status": "BUSY"}), 409
    except Exception as e:
        return jsonify({"error": str(e), "status": "FAILED"}), 500


@system_bp.route("/gaia/overtime/calc-from-punches", methods=["POST"])
def gaia_overtime_calc_from_punches_api():
    """结合本地 APHR 打卡数据按公司加班规则自动核算待导入盖雅的加班时段与资格校验清单"""
    from datetime import date as dt_date, timedelta
    from app.api.auth import _get_current_user_from_request
    from app.services.aphr_service import resolve_operator_personnel_scope
    from app.services.gaia_service import calculate_overtime_candidates_from_punches

    data = request.get_json(silent=True) or {}
    today = dt_date.today()
    s_date = (data.get("start_date") or (today - timedelta(days=6)).isoformat()).strip()[:10]
    e_date = (data.get("end_date") or today.isoformat()).strip()[:10]
    req_ws = (data.get("workshop_code") or "").strip()
    keyword = (data.get("keyword") or "").strip()
    only_eligible = bool(data.get("only_eligible", False))

    db = SessionLocal()
    try:
        cur_user = _get_current_user_from_request(db)
        allowed_eids = None
        if cur_user and cur_user.role not in ("SYS_ADMIN", "PLANT_DIRECTOR"):
            scope = resolve_operator_personnel_scope(db, user=cur_user, requested_workshop=req_ws)
            allowed_eids = scope.get("allowed_employee_ids")
    finally:
        db.close()

    try:
        res = calculate_overtime_candidates_from_punches(
            start_date=s_date,
            end_date=e_date,
            workshop_code=req_ws,
            keyword=keyword,
            only_eligible=only_eligible,
            allowed_employee_ids=allowed_eids,
        )
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@system_bp.route("/gaia/overtime/submit", methods=["POST"])
def gaia_overtime_submit_api():
    """批量上传加班记录至盖雅 (/api/Microport/overtime/submit) 并回查刷新本地考勤表"""
    from app.api.auth import _get_current_user_from_request
    from app.services.aphr_service import resolve_operator_personnel_scope
    from app.services.gaia_service import submit_overtime_batch_to_gaia

    data = request.get_json(silent=True) or {}
    items = data.get("items") if isinstance(data, dict) else (data if isinstance(data, list) else None)
    if not items or not isinstance(items, list):
        return jsonify({"error": "请提供有效的加班记录列表 items"}), 400

    db = SessionLocal()
    try:
        cur_user = _get_current_user_from_request(db)
        operator_name = (
            (cur_user.name or cur_user.username)
            if cur_user
            else (request.headers.get("X-User-Name") or "系统管理员")
        )
        if cur_user and cur_user.role not in ("SYS_ADMIN", "PLANT_DIRECTOR"):
            scope = resolve_operator_personnel_scope(db, user=cur_user)
            allowed_eids = scope.get("allowed_employee_ids")
            if allowed_eids is not None:
                for row in items:
                    eid = str(row.get("EmpId") or row.get("emp_id") or row.get("employee_id") or "").strip()
                    if eid and eid not in allowed_eids:
                        return jsonify({"error": f"无权为非管辖车间员工（工号 {eid}）提报加班"}), 403
    finally:
        db.close()

    try:
        res = submit_overtime_batch_to_gaia(
            items=items,
            company_code=(data.get("company_code") if isinstance(data, dict) else None),
            operator_name=operator_name,
            allow_duplicate=bool(data.get("allow_duplicate", False)) if isinstance(data, dict) else False,
        )
        return jsonify(res)
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@system_bp.route("/gaia/overtime/submissions", methods=["GET"])
def gaia_overtime_submissions_list_api():
    """分页查询盖雅批量加班提报记录（严格按登录人管辖人员范围隔离）"""
    from app.api.auth import _get_current_user_from_request
    from app.models.production import BizGaiaOvertimeSubmission
    from app.services.aphr_service import resolve_operator_personnel_scope
    from app.services.gaia_service import ensure_gaia_tables_and_columns

    ensure_gaia_tables_and_columns()
    page = max(1, int(request.args.get("page", 1)))
    size = min(100, max(1, int(request.args.get("size", 20))))
    keyword = (request.args.get("keyword") or "").strip()
    status_filter = (request.args.get("status") or "").strip().upper()
    start_date = (request.args.get("start_date") or "").strip()
    end_date = (request.args.get("end_date") or "").strip()

    db = SessionLocal()
    try:
        cur_user = _get_current_user_from_request(db)
        q = db.query(BizGaiaOvertimeSubmission)
        if cur_user and cur_user.role not in ("SYS_ADMIN", "PLANT_DIRECTOR"):
            scope = resolve_operator_personnel_scope(db, user=cur_user)
            allowed_eids = scope.get("allowed_employee_ids")
            if allowed_eids is not None:
                if not allowed_eids:
                    return jsonify({"total": 0, "page": page, "size": size, "records": []})
                q = q.filter(BizGaiaOvertimeSubmission.employee_id.in_(list(allowed_eids)))

        if keyword:
            lk = f"%{keyword}%"
            q = q.filter(or_(
                BizGaiaOvertimeSubmission.employee_id.like(lk),
                BizGaiaOvertimeSubmission.employee_name.like(lk),
                BizGaiaOvertimeSubmission.gaia_form_no.like(lk),
                BizGaiaOvertimeSubmission.batch_no.like(lk),
                BizGaiaOvertimeSubmission.workshop_code.like(lk),
            ))
        if status_filter in ("SUCCESS", "FAIL"):
            q = q.filter(BizGaiaOvertimeSubmission.submit_status == status_filter)
        if start_date:
            q = q.filter(BizGaiaOvertimeSubmission.ot_date >= start_date[:10])
        if end_date:
            q = q.filter(BizGaiaOvertimeSubmission.ot_date <= end_date[:10])

        total = q.count()
        rows = (
            q.order_by(BizGaiaOvertimeSubmission.id.desc())
            .offset((page - 1) * size)
            .limit(size)
            .all()
        )
        return jsonify({
            "total": total,
            "page": page,
            "size": size,
            "records": [
                {
                    "id": r.id,
                    "batch_no": r.batch_no,
                    "company_code": r.company_code,
                    "employee_id": r.employee_id,
                    "employee_name": r.employee_name or "",
                    "workshop_code": r.workshop_code or "",
                    "ot_date": r.ot_date.isoformat() if r.ot_date else "",
                    "ot_actual_date": r.ot_actual_date.isoformat() if r.ot_actual_date else "",
                    "start_time": r.start_time,
                    "end_time": r.end_time,
                    "planned_hours": round(float(r.planned_hours or 0), 2),
                    "remark": r.remark or "",
                    "submit_status": r.submit_status,
                    "gaia_form_no": r.gaia_form_no or "",
                    "gaia_form_title": r.gaia_form_title or "",
                    "gaia_total_hours": r.gaia_total_hours or "",
                    "gaia_date_range": r.gaia_date_range or "",
                    "error_message": r.error_message or "",
                    "submitted_by": r.submitted_by or "",
                    "submitted_at": r.submitted_at.strftime("%Y-%m-%d %H:%M:%S") if r.submitted_at else "",
                }
                for r in rows
            ],
        })
    finally:
        db.close()



