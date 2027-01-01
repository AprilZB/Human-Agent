import gzip
import os
from flask import Flask, jsonify, request
from flask_cors import CORS
from dotenv import load_dotenv

from app.api.system import system_bp
from app.api.auth import auth_bp
from app.api.production import production_bp
from app.api.data import data_bp
from app.api.report import report_bp
from app.api.report_extensions import report_ext_bp
from app.api.cockpit import cockpit_bp
from app.api.knowledge import knowledge_bp
from app.services.aphr_service import (
    init_aphr_scheduler,
    init_aphr_attendance_scheduler,
    ensure_auth_tables_and_columns,
    ensure_attendance_sync_schema,
)
from app.services.workshop_ledger_service import ensure_workshop_matrix_tables_and_columns
from app.services.attendance_report_service import ensure_email_report_tables, init_attendance_email_scheduler
from app.services.sap_sync_service import init_sap_scheduler, ensure_sap_sync_tables_and_columns
from app.services.inventory_sync_service import ensure_inventory_table
from app.services.dingtalk_anomaly_service import init_dingtalk_anomaly_scheduler, ensure_anomaly_table
from app.services.alert_engine_service import init_alert_engine_scheduler, ensure_alert_tables_and_rules
from app.services.gaia_service import init_gaia_scheduler, ensure_gaia_tables_and_columns
from app.core.database import SessionLocal
from app.services.knowledge_service import ensure_knowledge_tables_and_seed
from app.services.llm_prompt_service import ensure_llm_prompt_tables_and_seed

load_dotenv(override=True)

app = Flask(__name__)
CORS(app)

app.register_blueprint(system_bp, url_prefix='/api/v1')
app.register_blueprint(auth_bp, url_prefix='/api/v1/auth')
app.register_blueprint(production_bp, url_prefix='/api/v1/prod')
app.register_blueprint(data_bp, url_prefix='/api/v1/data')
app.register_blueprint(report_bp, url_prefix='/api/v1/report')
app.register_blueprint(report_ext_bp, url_prefix='/api/v1/report')
app.register_blueprint(cockpit_bp, url_prefix='/api/v1/cockpit')
app.register_blueprint(knowledge_bp, url_prefix='/api/v1/knowledge')

try:
    ensure_auth_tables_and_columns()
    ensure_attendance_sync_schema()
except Exception:
    pass

try:
    ensure_workshop_matrix_tables_and_columns()
except Exception:
    pass

try:
    ensure_email_report_tables()
except Exception:
    pass

try:
    ensure_sap_sync_tables_and_columns()
    ensure_inventory_table()
except Exception:
    pass

try:
    ensure_anomaly_table()
except Exception:
    pass

try:
    ensure_alert_tables_and_rules()
except Exception:
    pass

try:
    ensure_gaia_tables_and_columns()
except Exception:
    pass

def _start_background_schedulers():
    """统一启动后台定时调度器（仅在真正的工作进程调用，严禁在 Flask debug reloader 父进程启动）"""
    try:
        init_aphr_scheduler()
        init_aphr_attendance_scheduler()
        init_gaia_scheduler()
        init_sap_scheduler()
        init_dingtalk_anomaly_scheduler()
        init_alert_engine_scheduler()
        init_attendance_email_scheduler()
    except Exception:
        pass


# 仅当以 WSGI 方式部署且显式开启时才在导入期启动；python -m app.main 统一在 __main__ 中受控启动
if __name__ != "__main__" and os.environ.get("ENABLE_SCHEDULERS", "false").lower() == "true":
    _start_background_schedulers()

try:
    _kb_db = SessionLocal()
    ensure_knowledge_tables_and_seed(_kb_db)
    ensure_llm_prompt_tables_and_seed(_kb_db)
    _kb_db.close()
except Exception:
    pass

@app.after_request
def compress_large_json_response(response):
    """对大于 2KB 的 JSON 响应自动启用 gzip 压缩，降低大看板/考评矩阵传输耗时"""
    try:
        if (
            response.status_code < 200
            or response.status_code >= 300
            or response.direct_passthrough
            or "Content-Encoding" in response.headers
            or "gzip" not in (request.headers.get("Accept-Encoding") or "").lower()
        ):
            return response
        ctype = (response.content_type or "").lower()
        if "application/json" not in ctype and "text/" not in ctype:
            return response
        data = response.get_data()
        if len(data) < 2048:
            return response
        compressed = gzip.compress(data, compresslevel=5)
        response.set_data(compressed)
        response.headers["Content-Encoding"] = "gzip"
        response.headers["Vary"] = "Accept-Encoding"
        response.headers["Content-Length"] = str(len(compressed))
    except Exception:
        pass
    return response


@app.route("/")
def read_root():
    return jsonify({"message": "Welcome to Human Agent API"})

@app.errorhandler(500)
def handle_500(e):
    return jsonify({"error": f"服务器内部错误: {str(e)}"}), 500

@app.errorhandler(Exception)
def handle_exception(e):
    return jsonify({"error": f"服务器异常: {str(e)}"}), 500


if __name__ == "__main__":
    port = int(os.getenv("API_PORT", 8100))
    use_debug = os.getenv("FLASK_DEBUG", "1").lower() in ("1", "true", "yes")
    # Flask debug=True 会启动父(reloader)+子(worker)双进程，仅在子进程 WERKZEUG_RUN_MAIN=='true' 或非 debug 时启动定时任务
    if (not use_debug) or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        _start_background_schedulers()
    app.run(host="0.0.0.0", port=port, debug=use_debug, threaded=True)
