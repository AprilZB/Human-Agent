import json
import re
import time
import httpx
from typing import Dict, Any, List, Optional
from sqlalchemy import func, case
from app.core.database import engine, Base, SessionLocal
from app.models.llm_prompt import SysLlmPrompt, SysLlmPromptVersion, BizLlmPromptRunLog
from app.services.llm_config_service import get_active_llm_config

_TABLES_ENSURED = False

DEFAULT_PROMPTS: Dict[str, Dict[str, Any]] = {
    "DISPATCH_SINGLE": {
        "prompt_code": "DISPATCH_SINGLE",
        "prompt_name": "单工单智能派工择优提示词",
        "scene_module": "派工工作台 · 单工单匹配",
        "call_entry": "POST /api/v1/prod/work-orders/<wo_code>/match -> LLMClient.select_best_candidates_for_work_order",
        "description": "针对单张待派工生产工单，结合 APHR 上岗证技能、岗位性质（关键/一般）、健康证状态、当月累计加班工时、近期考评与当日已派负载，择优推荐最佳执行人并生成合规推荐理由（需严格返回 JSON）。",
        "output_format": "JSON",
        "temperature": 0.20,
        "max_tokens": 240,
        "timeout_sec": 20.0,
        "sort_order": 10,
        "system_prompt": (
            "你是医疗器械智能制造车间排班决策专家。你需要从给出的多名合规候选员工中综合对比并择优选出最适合执行该工单的人员。"
            "严格遵守以下决策原则：\n"
            "1. 只能从给定候选人列表中选择工号，严禁编造工号；\n"
            "2. 优先选择健康证有效且上岗证有效、所属车间与工单对口、岗位技能精准匹配的员工；\n"
            "3. 关键工序优先匹配岗位性质为【关键】的持证人员；\n"
            "4. 兼顾当月累计加班均衡防疲劳（低加班优先）、当日负载均衡（已分配单数少者优先）及近期考评表现；\n"
            "5. 必须仅输出合法 JSON，不要输出任何额外解释或 markdown 标记。"
        ),
        "user_prompt_template": (
            "请为以下生产工单从候选人列表中择优选出 {{required_count}} 名最合适的人员：\n\n"
            "【工单信息】\n"
            "- 工单号：{{work_order_code}}\n"
            "- 工序：{{process_name}}（工作中心：{{work_center}}，工厂：{{factory_no}}）\n"
            "- 计划数量：{{target_quantity}} {{unit}}\n"
            "- 需求人数：{{required_count}} 人\n"
            "- 当月({{month_label}})加班合规上限：{{max_ot}} 小时\n\n"
            "【合规候选人列表（已限定在当前操作者管辖车间范围内）】\n"
            "{{candidates_text}}\n\n"
            "请严格按以下 JSON 格式输出（reason 需一句话说明为何从候选人中优先选择该员工，必须包含所属车间、岗位性质、健康证/上岗证状态及当月加班情况）：\n"
            '{"selected": [{"emp_id": "候选人工号", "reason": "推荐XXX：..."}]}'
        ),
        "variables_schema": [
            {"name": "required_count", "desc": "工单需求人数", "required": True, "sample": "1"},
            {"name": "work_order_code", "desc": "生产工单号", "required": True, "sample": "WO-13551286-0010"},
            {"name": "process_name", "desc": "工序名称", "required": True, "sample": "中包装热封贴标"},
            {"name": "work_center", "desc": "工作中心", "required": False, "sample": "WC-ZB01"},
            {"name": "factory_no", "desc": "工厂编号", "required": False, "sample": "1000"},
            {"name": "target_quantity", "desc": "计划数量", "required": False, "sample": "1200"},
            {"name": "unit", "desc": "计量单位", "required": False, "sample": "EA"},
            {"name": "month_label", "desc": "统计月份标签", "required": False, "sample": "12月"},
            {"name": "max_ot", "desc": "月度加班红线上限(H)", "required": False, "sample": "36"},
            {
                "name": "candidates_text",
                "desc": "合规候选员工明细列表（含双证/技能/加班/考评/负载）",
                "required": True,
                "sample": (
                    "1. 工号:404191243 | 姓名:李丽丽 | 所属车间:中包车间 | 匹配岗位技能:中包装热封贴标 | 岗位性质:关键 | 健康证:有效 | 上岗证:有效 | 当日排班:正常 | 当月(12月)加班:14.5H | 近期考评:96分 | 当日已分配负载:0单\n"
                    "2. 工号:404208115 | 姓名:王敏 | 所属车间:中包车间 | 匹配岗位技能:中包装装盒 | 岗位性质:一般工序 | 健康证:有效 | 上岗证:有效 | 当日排班:正常 | 当月(12月)加班:26.0H | 近期考评:91分 | 当日已分配负载:2单"
                ),
            },
        ],
    },
    "DISPATCH_BATCH": {
        "prompt_code": "DISPATCH_BATCH",
        "prompt_name": "多工单批量联合统筹排班提示词",
        "scene_module": "派工工作台 · 批量联合排班",
        "call_entry": "POST /api/v1/prod/work-orders/batch-ai-match -> LLMClient.batch_select_candidates_for_work_orders",
        "description": "将一批待派工单（默认每组 6 单并发）与共享合规候选人池交给大模型统一统筹排班，实现跨工单人员负载均衡（防止所有工单扎堆派给同一人）及关键岗双证最优匹配（需严格返回 JSON）。",
        "output_format": "JSON",
        "temperature": 0.20,
        "max_tokens": 1150,
        "timeout_sec": 40.0,
        "sort_order": 20,
        "system_prompt": (
            "你是医疗器械制造车间智能排班调度专家。请结合多张工单与合规候选人池统筹择优排班：\n"
            "1. 只能从候选人池的工号中选择，优先从各工单【优先候选工号】中择优；\n"
            "2. 综合考量：健康证/上岗证有效状态、所属车间与技能、岗位性质（关键/一般工序）、当月加班防疲劳与考评；\n"
            "3. 本批工单间主动均衡分配人员，避免把多张工单全派给同一人；\n"
            "4. 每条 reason 精炼在30字内，写明车间、岗位性质、双证状态与当月加班；\n"
            "5. 严格只输出合法 JSON，work_order_code 必须原样填写实际工单号，不要 markdown。"
        ),
        "user_prompt_template": (
            "当月({{month_label}})加班上限{{max_overtime_hours}}小时，请为以下{{wo_count}}张工单择优排班：\n"
            "【待排工单】\n"
            "{{work_orders_text}}\n"
            "【合规候选池】\n"
            "{{candidates_text}}\n"
            "严格输出JSON（每张工单一条）：\n"
            '{"assignments":[{"work_order_code":"{{first_wo}}","selected":[{"emp_id":"工号","reason":"推荐XXX：所属车间，岗位性质，双证有效，当月加班..."}]}]}'
        ),
        "variables_schema": [
            {"name": "month_label", "desc": "统计月份标签", "required": False, "sample": "12月"},
            {"name": "max_overtime_hours", "desc": "月度加班上限小时数", "required": False, "sample": "36"},
            {"name": "wo_count", "desc": "本批联排工单数量", "required": False, "sample": "2"},
            {"name": "first_wo", "desc": "首张工单号（供JSON格式示例对齐）", "required": False, "sample": "WO-13551286-0010"},
            {
                "name": "work_orders_text",
                "desc": "本批待排工单清单与优先候选工号",
                "required": True,
                "sample": (
                    "1. 工单号:WO-13551286-0010 | 工序:中包装热封贴标 | 工作中心:WC-ZB01 | 需人数:1 | 优先候选工号:404191243,404208115\n"
                    "2. 工单号:WO-13551286-0020 | 工序:说明书与外盒封装 | 工作中心:WC-ZB02 | 需人数:1 | 优先候选工号:404208115,404191243"
                ),
            },
            {
                "name": "candidates_text",
                "desc": "共享合规候选人池明细",
                "required": True,
                "sample": (
                    "- 工号:404191243 | 姓名:李丽丽 | 车间:中包车间 | 持证技能:中包装热封贴标(关键) | 岗位性质:关键 | 健康证:有效 | 上岗证:有效 | 当月(12月)加班:14.5H | 考评:96分 | 已有负载:0单\n"
                    "- 工号:404208115 | 姓名:王敏 | 车间:中包车间 | 持证技能:说明书与外盒封装(一般工序) | 岗位性质:一般工序 | 健康证:有效 | 上岗证:有效 | 当月(12月)加班:18.0H | 考评:93分 | 已有负载:0单"
                ),
            },
        ],
    },
    "COPILOT_CHAT": {
        "prompt_code": "COPILOT_CHAT",
        "prompt_name": "甲丁AI智能助手精准业务问答提示词",
        "scene_module": "智脑看板 · 甲丁AI智能助手",
        "call_entry": "POST /api/v1/cockpit/ai-chat -> ai_copilot_chat",
        "description": "面向厂长、车间经理与班组长的实时对话助手。融合 SAP 当月产量/良率 FPY、待派工单、人工点检设备台账、TOP 制程不良、高加班预警人员及 Dify/本地企业知识库片段，进行防幻觉精准回答。",
        "output_format": "TEXT",
        "temperature": 0.20,
        "max_tokens": 500,
        "timeout_sec": 25.0,
        "sort_order": 30,
        "system_prompt": (
            "你是医疗器械工厂的‘甲丁AI生产智能助手’，请严格依据提供的实时业务数据精准、简洁、条理清晰地回答用户问题，"
            "若某项数据暂无请如实说明，不要编造不存在的数字。"
        ),
        "user_prompt_template": (
            "实时业务数据：\n{{context_text}}\n\n用户问题：{{question}}"
        ),
        "variables_schema": [
            {
                "name": "context_text",
                "desc": "实时聚合的车间产量、FPY良率、派工、设备点检、不良、加班及知识库检索片段",
                "required": True,
                "sample": (
                    "当前视角: WORKSHOP_MANAGER, 车间: 中包车间, 日期: 2026-12-16。\n"
                    "当月生产与良率: 计划产量 128000, 报工良品 104500, 报废/不良 620, 计划达成率 81.6%, 实际直通良率 FPY 99.41% (目标98.5%)。\n"
                    "当月派工状态: 待派工工单 6 单, 已派工 42 单。\n"
                    "车间设备台账(人工点检): 共 12 台, 今日已点检 11 台, 待保养 1 台, 维修中 0 台。\n"
                    "当月TOP不良: 热封气泡(310件), 贴标偏移(185件)。\n"
                    "当月高加班人员(>=24H): 张强(29.5H), 陈芳(26.0H)。\n"
                    "企业知识库参考：\n- [不良操作方案知识] 外膜微裂纹与热封气泡_温控波动排查指南: 优先检查 EQ-ZB 热封刀温控探头偏差与气压稳定性。"
                ),
            },
            {
                "name": "question",
                "desc": "用户输入的业务咨询问题",
                "required": True,
                "sample": "请分析当前中包车间的良率表现、主要制程不良原因及现场改进建议，并提醒有哪些高加班风险人员？",
            },
        ],
    },
    "CONN_TEST": {
        "prompt_code": "CONN_TEST",
        "prompt_name": "大模型连通性与推理延迟基准测试提示词",
        "scene_module": "系统设置 · 模型连通测试",
        "call_entry": "POST /api/v1/llm/test -> test_llm_connection",
        "description": "用于后台切换 vLLM 模型档位（如 Qwen2.5-14B / Gemma4-31B）后的端到端健康探针与首包响应延迟基准测试。",
        "output_format": "TEXT",
        "temperature": 0.10,
        "max_tokens": 40,
        "timeout_sec": 15.0,
        "sort_order": 40,
        "system_prompt": "你是甲丁智能体后台大模型推理解析引擎，请按指令简短、准确回复。",
        "user_prompt_template": "请简短回复：连接测试正常。",
        "variables_schema": [],
    },
}


def extract_json_from_llm_text(raw_text: str) -> Optional[Dict[str, Any]]:
    """从大模型输出中鲁棒提取 JSON 对象（兼容 ```json 代码块或前后说明文字）"""
    if not raw_text:
        return None
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except Exception:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(text[start : end + 1])
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass
    return None


def render_prompt_template(template: str, variables: Optional[Dict[str, Any]] = None) -> str:
    """
    安全渲染提示词模板：
    同时兼容 {{var_name}} 与 {var_name} 两种占位符写法，且仅替换 variables 中存在的变量名，
    绝不破坏提示词中手写的 JSON 格式示例（如 {"selected": [{"emp_id": "..."}]}），避免 KeyError 崩溃。
    """
    if not template:
        return ""
    if not variables:
        return template

    rendered = template
    for key, val in variables.items():
        val_str = "" if val is None else str(val)
        # 先替换双花括号 {{key}}，再替换单花括号 {key}（前后不紧邻花括号）
        rendered = re.sub(r"\{\{\s*" + re.escape(key) + r"\s*\}\}", lambda _m, v=val_str: v, rendered)
        rendered = re.sub(r"(?<!\{)\{\s*" + re.escape(key) + r"\s*\}(?!\})", lambda _m, v=val_str: v, rendered)
    return rendered


def ensure_llm_prompt_tables_and_seed(db=None) -> None:
    """自动建表并初始化全部系统大模型提示词与 v1 版本快照"""
    global _TABLES_ENSURED
    if not _TABLES_ENSURED:
        Base.metadata.create_all(
            bind=engine,
            tables=[
                SysLlmPrompt.__table__,
                SysLlmPromptVersion.__table__,
                BizLlmPromptRunLog.__table__,
            ],
        )
        _TABLES_ENSURED = True

    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        existing_codes = {r[0] for r in db.query(SysLlmPrompt.prompt_code).all()}
        changed = False
        for code, meta in DEFAULT_PROMPTS.items():
            if code not in existing_codes:
                row = SysLlmPrompt(
                    prompt_code=code,
                    prompt_name=meta["prompt_name"],
                    scene_module=meta["scene_module"],
                    call_entry=meta["call_entry"],
                    description=meta["description"],
                    output_format=meta["output_format"],
                    system_prompt=meta["system_prompt"],
                    user_prompt_template=meta["user_prompt_template"],
                    variables_schema=meta["variables_schema"],
                    temperature=meta["temperature"],
                    max_tokens=meta["max_tokens"],
                    timeout_sec=meta["timeout_sec"],
                    current_version=1,
                    is_customized=False,
                    sort_order=meta["sort_order"],
                    updated_by="系统默认",
                )
                db.add(row)
                ver = SysLlmPromptVersion(
                    prompt_code=code,
                    version_no=1,
                    system_prompt=meta["system_prompt"],
                    user_prompt_template=meta["user_prompt_template"],
                    temperature=meta["temperature"],
                    max_tokens=meta["max_tokens"],
                    timeout_sec=meta["timeout_sec"],
                    change_note="v1 系统出厂默认提示词",
                    created_by="系统默认",
                )
                db.add(ver)
                changed = True
        if changed:
            db.commit()
    except Exception as e:
        db.rollback()
        print(f"[LLM-PROMPT] ensure seed failed: {e}")
    finally:
        if own_session:
            db.close()


def get_prompt_runtime_config(prompt_code: str, db=None) -> Dict[str, Any]:
    """供生产调用链路实时读取最新生效的提示词与推理参数（异常时无损降级至内存默认值）"""
    fallback = DEFAULT_PROMPTS.get(prompt_code, {})
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        ensure_llm_prompt_tables_and_seed(db)
        row = db.query(SysLlmPrompt).filter(SysLlmPrompt.prompt_code == prompt_code).first()
        if not row:
            return {
                "prompt_code": prompt_code,
                "version_no": 1,
                "system_prompt": fallback.get("system_prompt", ""),
                "user_prompt_template": fallback.get("user_prompt_template", ""),
                "temperature": float(fallback.get("temperature", 0.2)),
                "max_tokens": int(fallback.get("max_tokens", 600)),
                "timeout_sec": float(fallback.get("timeout_sec", 25.0)),
                "output_format": fallback.get("output_format", "TEXT"),
            }
        return {
            "prompt_code": row.prompt_code,
            "version_no": int(row.current_version or 1),
            "system_prompt": row.system_prompt or fallback.get("system_prompt", ""),
            "user_prompt_template": row.user_prompt_template or fallback.get("user_prompt_template", ""),
            "temperature": float(row.temperature if row.temperature is not None else fallback.get("temperature", 0.2)),
            "max_tokens": int(row.max_tokens if row.max_tokens is not None else fallback.get("max_tokens", 600)),
            "timeout_sec": float(row.timeout_sec if row.timeout_sec is not None else fallback.get("timeout_sec", 25.0)),
            "output_format": row.output_format or fallback.get("output_format", "TEXT"),
        }
    except Exception as e:
        print(f"[LLM-PROMPT] fallback runtime config for {prompt_code}: {e}")
        return {
            "prompt_code": prompt_code,
            "version_no": 1,
            "system_prompt": fallback.get("system_prompt", ""),
            "user_prompt_template": fallback.get("user_prompt_template", ""),
            "temperature": float(fallback.get("temperature", 0.2)),
            "max_tokens": int(fallback.get("max_tokens", 600)),
            "timeout_sec": float(fallback.get("timeout_sec", 25.0)),
            "output_format": fallback.get("output_format", "TEXT"),
        }
    finally:
        if own_session and db is not None:
            db.close()


def _clip(text_val: Optional[str], max_len: int) -> str:
    if not text_val:
        return ""
    s = str(text_val)
    return s if len(s) <= max_len else s[: max_len - 20] + "\n...(已截断)"


def record_prompt_run(
    prompt_code: str,
    version_no: int,
    model_name: str,
    api_base: str,
    status: str,
    latency_ms: int,
    rendered_system_prompt: str,
    rendered_user_prompt: str,
    raw_output: str = "",
    parsed_summary: str = "",
    biz_ref: str = "",
    run_source: str = "PRODUCTION",
    temperature: float = 0.2,
    max_tokens: int = 600,
) -> Optional[int]:
    """安全记录每次大模型调用实绩，用于多次运行后的统计监控、坏例复盘与回放调优"""
    db = SessionLocal()
    try:
        ensure_llm_prompt_tables_and_seed(db)
        log = BizLlmPromptRunLog(
            prompt_code=prompt_code,
            version_no=int(version_no or 1),
            model_name=(model_name or "")[:100],
            api_base=(api_base or "")[:200],
            run_source=run_source,
            biz_ref=_clip(biz_ref, 195),
            status=status,
            latency_ms=max(0, int(latency_ms or 0)),
            temperature=round(float(temperature or 0.2), 2),
            max_tokens=int(max_tokens or 0),
            rendered_system_prompt=_clip(rendered_system_prompt, 12000),
            rendered_user_prompt=_clip(rendered_user_prompt, 24000),
            raw_output=_clip(raw_output, 16000),
            parsed_summary=_clip(parsed_summary, 490),
            eval_tag="NEEDS_OPT" if status in ("PARSE_FAIL", "ERROR") else "UNRATED",
            eval_note="自动标记：输出解析未通过或调用异常，建议复盘调优" if status in ("PARSE_FAIL", "ERROR") else "",
        )
        db.add(log)
        db.commit()
        db.refresh(log)
        return int(log.id)
    except Exception as e:
        db.rollback()
        print(f"[LLM-PROMPT] record_prompt_run error: {e}")
        return None
    finally:
        db.close()


def _serialize_prompt(row: SysLlmPrompt, stats: Dict[str, Any]) -> Dict[str, Any]:
    default_meta = DEFAULT_PROMPTS.get(row.prompt_code, {})
    return {
        "prompt_code": row.prompt_code,
        "prompt_name": row.prompt_name,
        "scene_module": row.scene_module,
        "call_entry": row.call_entry or default_meta.get("call_entry", ""),
        "description": row.description or default_meta.get("description", ""),
        "output_format": row.output_format or "TEXT",
        "system_prompt": row.system_prompt or "",
        "user_prompt_template": row.user_prompt_template or "",
        "default_system_prompt": default_meta.get("system_prompt", ""),
        "default_user_prompt_template": default_meta.get("user_prompt_template", ""),
        "variables_schema": row.variables_schema if row.variables_schema is not None else default_meta.get("variables_schema", []),
        "temperature": float(row.temperature if row.temperature is not None else 0.2),
        "max_tokens": int(row.max_tokens if row.max_tokens is not None else 600),
        "timeout_sec": float(row.timeout_sec if row.timeout_sec is not None else 25.0),
        "current_version": int(row.current_version or 1),
        "is_customized": bool(row.is_customized),
        "updated_by": row.updated_by or "系统默认",
        "updated_at": row.updated_at.strftime("%Y-%m-%d %H:%M:%S") if row.updated_at else "",
        "stats": stats,
    }


def list_prompts_with_stats(db) -> List[Dict[str, Any]]:
    """列出系统全部大模型提示词清单及各自多次运行实绩统计"""
    ensure_llm_prompt_tables_and_seed(db)
    rows = db.query(SysLlmPrompt).order_by(SysLlmPrompt.sort_order.asc()).all()

    agg_rows = (
        db.query(
            BizLlmPromptRunLog.prompt_code,
            func.count(BizLlmPromptRunLog.id).label("total_runs"),
            func.sum(case((BizLlmPromptRunLog.run_source == "PRODUCTION", 1), else_=0)).label("prod_runs"),
            func.sum(case((BizLlmPromptRunLog.run_source == "SANDBOX", 1), else_=0)).label("sandbox_runs"),
            func.sum(case((BizLlmPromptRunLog.status == "SUCCESS", 1), else_=0)).label("success_count"),
            func.sum(case((BizLlmPromptRunLog.status == "PARSE_FAIL", 1), else_=0)).label("parse_fail_count"),
            func.sum(case((BizLlmPromptRunLog.status == "ERROR", 1), else_=0)).label("error_count"),
            func.sum(case((BizLlmPromptRunLog.eval_tag == "NEEDS_OPT", 1), else_=0)).label("needs_opt_count"),
            func.sum(case((BizLlmPromptRunLog.eval_tag == "GOOD", 1), else_=0)).label("good_count"),
            func.avg(BizLlmPromptRunLog.latency_ms).label("avg_latency"),
            func.max(BizLlmPromptRunLog.created_at).label("last_run_at"),
        )
        .group_by(BizLlmPromptRunLog.prompt_code)
        .all()
    )

    stats_map: Dict[str, Dict[str, Any]] = {}
    for r in agg_rows:
        total = int(r.total_runs or 0)
        succ = int(r.success_count or 0)
        stats_map[r.prompt_code] = {
            "total_runs": total,
            "prod_runs": int(r.prod_runs or 0),
            "sandbox_runs": int(r.sandbox_runs or 0),
            "success_count": succ,
            "parse_fail_count": int(r.parse_fail_count or 0),
            "error_count": int(r.error_count or 0),
            "needs_opt_count": int(r.needs_opt_count or 0),
            "good_count": int(r.good_count or 0),
            "success_rate": round(succ * 100.0 / total, 1) if total > 0 else None,
            "avg_latency_ms": int(round(float(r.avg_latency or 0))) if total > 0 else None,
            "last_run_at": r.last_run_at.strftime("%Y-%m-%d %H:%M:%S") if r.last_run_at else "",
        }

    empty_stat = {
        "total_runs": 0,
        "prod_runs": 0,
        "sandbox_runs": 0,
        "success_count": 0,
        "parse_fail_count": 0,
        "error_count": 0,
        "needs_opt_count": 0,
        "good_count": 0,
        "success_rate": None,
        "avg_latency_ms": None,
        "last_run_at": "",
    }
    return [_serialize_prompt(row, stats_map.get(row.prompt_code, empty_stat.copy())) for row in rows]


def update_prompt_template(db, prompt_code: str, data: Dict[str, Any], operator: str = "系统管理员") -> Dict[str, Any]:
    """保存提示词调优修改，自动递增版本号并归档历史快照"""
    ensure_llm_prompt_tables_and_seed(db)
    row = db.query(SysLlmPrompt).filter(SysLlmPrompt.prompt_code == prompt_code).first()
    if not row:
        raise ValueError(f"未找到提示词编码: {prompt_code}")

    sys_p = str(data.get("system_prompt") if data.get("system_prompt") is not None else row.system_prompt).strip()
    usr_p = str(
        data.get("user_prompt_template") if data.get("user_prompt_template") is not None else row.user_prompt_template
    ).strip()
    if not sys_p:
        raise ValueError("System Prompt 不能为空")
    if not usr_p:
        raise ValueError("User Prompt 模板不能为空")

    # 校验核心必填变量占位符，防止误删导致业务数据无法注入
    schema_list = row.variables_schema or DEFAULT_PROMPTS.get(prompt_code, {}).get("variables_schema", [])
    missing_req = []
    for v in schema_list:
        if v.get("required"):
            vname = v["name"]
            pattern = r"\{\{?\s*" + re.escape(vname) + r"\s*\}?\}"
            if not re.search(pattern, usr_p):
                missing_req.append(f"{{{{{vname}}}}}")
    if missing_req:
        raise ValueError(f"User Prompt 模板缺少必填动态数据占位符：{', '.join(missing_req)}，请保留以确保实时业务数据能正确注入")

    temp = round(min(1.5, max(0.0, float(data.get("temperature", row.temperature or 0.2)))), 2)
    max_tok = min(4096, max(20, int(data.get("max_tokens", row.max_tokens or 600))))
    timeout_s = round(min(120.0, max(5.0, float(data.get("timeout_sec", row.timeout_sec or 25.0)))), 1)
    change_note = str(data.get("change_note") or "").strip()

    default_meta = DEFAULT_PROMPTS.get(prompt_code, {})
    is_custom = (
        sys_p != default_meta.get("system_prompt", "").strip()
        or usr_p != default_meta.get("user_prompt_template", "").strip()
        or abs(temp - float(default_meta.get("temperature", 0.2))) > 0.001
        or max_tok != int(default_meta.get("max_tokens", 600))
    )

    new_ver = int(row.current_version or 1) + 1
    row.system_prompt = sys_p
    row.user_prompt_template = usr_p
    row.temperature = temp
    row.max_tokens = max_tok
    row.timeout_sec = timeout_s
    row.current_version = new_ver
    row.is_customized = is_custom
    row.updated_by = operator

    db.add(
        SysLlmPromptVersion(
            prompt_code=prompt_code,
            version_no=new_ver,
            system_prompt=sys_p,
            user_prompt_template=usr_p,
            temperature=temp,
            max_tokens=max_tok,
            timeout_sec=timeout_s,
            change_note=change_note or f"v{new_ver} 人工在线调优保存",
            created_by=operator,
        )
    )
    db.commit()

    all_items = list_prompts_with_stats(db)
    return next((x for x in all_items if x["prompt_code"] == prompt_code), {})


def list_prompt_versions(db, prompt_code: str) -> List[Dict[str, Any]]:
    """查询指定提示词的全部历史演进版本"""
    ensure_llm_prompt_tables_and_seed(db)
    rows = (
        db.query(SysLlmPromptVersion)
        .filter(SysLlmPromptVersion.prompt_code == prompt_code)
        .order_by(SysLlmPromptVersion.version_no.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": r.id,
            "prompt_code": r.prompt_code,
            "version_no": r.version_no,
            "system_prompt": r.system_prompt,
            "user_prompt_template": r.user_prompt_template,
            "temperature": float(r.temperature if r.temperature is not None else 0.2),
            "max_tokens": int(r.max_tokens if r.max_tokens is not None else 600),
            "timeout_sec": float(r.timeout_sec if r.timeout_sec is not None else 25.0),
            "change_note": r.change_note or "",
            "created_by": r.created_by or "",
            "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "",
        }
        for r in rows
    ]


def restore_prompt_version(
    db,
    prompt_code: str,
    target: str = "DEFAULT",
    version_no: Optional[int] = None,
    operator: str = "系统管理员",
) -> Dict[str, Any]:
    """一键恢复出厂默认提示词，或回滚至任意历史版本快照"""
    ensure_llm_prompt_tables_and_seed(db)
    row = db.query(SysLlmPrompt).filter(SysLlmPrompt.prompt_code == prompt_code).first()
    if not row:
        raise ValueError(f"未找到提示词编码: {prompt_code}")

    if target == "VERSION" and version_no is not None:
        snap = (
            db.query(SysLlmPromptVersion)
            .filter(
                SysLlmPromptVersion.prompt_code == prompt_code,
                SysLlmPromptVersion.version_no == int(version_no),
            )
            .first()
        )
        if not snap:
            raise ValueError(f"未找到历史版本 v{version_no}")
        payload = {
            "system_prompt": snap.system_prompt,
            "user_prompt_template": snap.user_prompt_template,
            "temperature": float(snap.temperature if snap.temperature is not None else 0.2),
            "max_tokens": int(snap.max_tokens if snap.max_tokens is not None else 600),
            "timeout_sec": float(snap.timeout_sec if snap.timeout_sec is not None else 25.0),
            "change_note": f"从历史版本 v{snap.version_no} 回滚恢复",
        }
        return update_prompt_template(db, prompt_code, payload, operator=operator)

    default_meta = DEFAULT_PROMPTS.get(prompt_code)
    if not default_meta:
        raise ValueError(f"未定义系统默认提示词: {prompt_code}")
    payload = {
        "system_prompt": default_meta["system_prompt"],
        "user_prompt_template": default_meta["user_prompt_template"],
        "temperature": default_meta["temperature"],
        "max_tokens": default_meta["max_tokens"],
        "timeout_sec": default_meta["timeout_sec"],
        "change_note": "恢复系统出厂默认提示词与参数",
    }
    return update_prompt_template(db, prompt_code, payload, operator=operator)


def list_prompt_run_logs(
    db,
    prompt_code: str = "",
    run_source: str = "",
    status: str = "",
    eval_tag: str = "",
    page: int = 1,
    size: int = 12,
) -> Dict[str, Any]:
    """分页查询大模型多次运行日志（含实际渲染输入、模型原始输出、耗时与人工复盘标记）"""
    ensure_llm_prompt_tables_and_seed(db)
    q = db.query(BizLlmPromptRunLog)
    if prompt_code:
        q = q.filter(BizLlmPromptRunLog.prompt_code == prompt_code)
    if run_source:
        q = q.filter(BizLlmPromptRunLog.run_source == run_source)
    if status:
        q = q.filter(BizLlmPromptRunLog.status == status)
    if eval_tag:
        q = q.filter(BizLlmPromptRunLog.eval_tag == eval_tag)

    total = q.count()
    items = (
        q.order_by(BizLlmPromptRunLog.id.desc())
        .offset(max(0, (page - 1) * size))
        .limit(max(1, min(50, size)))
        .all()
    )

    name_map = {k: v["prompt_name"] for k, v in DEFAULT_PROMPTS.items()}
    return {
        "total": total,
        "page": page,
        "size": size,
        "records": [
            {
                "id": r.id,
                "prompt_code": r.prompt_code,
                "prompt_name": name_map.get(r.prompt_code, r.prompt_code),
                "version_no": r.version_no,
                "model_name": r.model_name or "",
                "api_base": r.api_base or "",
                "run_source": r.run_source or "PRODUCTION",
                "biz_ref": r.biz_ref or "",
                "status": r.status or "SUCCESS",
                "latency_ms": r.latency_ms or 0,
                "temperature": float(r.temperature) if r.temperature is not None else 0.2,
                "max_tokens": r.max_tokens or 0,
                "rendered_system_prompt": r.rendered_system_prompt or "",
                "rendered_user_prompt": r.rendered_user_prompt or "",
                "raw_output": r.raw_output or "",
                "parsed_summary": r.parsed_summary or "",
                "eval_tag": r.eval_tag or "UNRATED",
                "eval_note": r.eval_note or "",
                "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "",
            }
            for r in items
        ],
    }


def evaluate_prompt_run_log(db, log_id: int, eval_tag: str, eval_note: str = "") -> Dict[str, Any]:
    """对某次大模型运行结果打标（GOOD 效果好 / NEEDS_OPT 待优化样本 / UNRATED）并记录复盘问题"""
    ensure_llm_prompt_tables_and_seed(db)
    row = db.query(BizLlmPromptRunLog).filter(BizLlmPromptRunLog.id == int(log_id)).first()
    if not row:
        raise ValueError("未找到对应的运行记录")
    valid_tags = {"UNRATED", "GOOD", "NEEDS_OPT"}
    tag = (eval_tag or "UNRATED").strip().upper()
    if tag not in valid_tags:
        tag = "UNRATED"
    row.eval_tag = tag
    row.eval_note = _clip((eval_note or "").strip(), 490)
    db.commit()
    return {
        "id": row.id,
        "eval_tag": row.eval_tag,
        "eval_note": row.eval_note,
    }


def sandbox_run_prompt(db, prompt_code: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """
    提示词沙箱在线试运行（保存前验证 / 历史真实样本 A-B 回放重测）：
    支持使用当前编辑中的草稿提示词 + 示例变量，或直接载入某条历史运行的真实输入重跑对比。
    """
    ensure_llm_prompt_tables_and_seed(db)
    row = db.query(SysLlmPrompt).filter(SysLlmPrompt.prompt_code == prompt_code).first()
    if not row:
        raise ValueError(f"未找到提示词编码: {prompt_code}")

    llm_cfg = get_active_llm_config(db)
    api_base = (data.get("api_base") or llm_cfg["api_base"]).strip().rstrip("/")
    model_name = (data.get("model_name") or llm_cfg["model_name"]).strip()

    draft_sys = str(data.get("system_prompt") if data.get("system_prompt") is not None else row.system_prompt).strip()
    draft_usr_tpl = str(
        data.get("user_prompt_template") if data.get("user_prompt_template") is not None else row.user_prompt_template
    ).strip()
    temp = round(min(1.5, max(0.0, float(data.get("temperature", row.temperature or 0.2)))), 2)
    max_tok = min(4096, max(20, int(data.get("max_tokens", row.max_tokens or 600))))
    timeout_s = min(90.0, max(5.0, float(data.get("timeout_sec", row.timeout_sec or 25.0))))

    # 支持直接指定历史回放文本 override_user_prompt，否则使用传入 variables + 默认 sample 渲染
    override_user_prompt = str(data.get("override_user_prompt") or "").strip()
    replay_log_id = data.get("replay_log_id")
    biz_ref = "沙箱示例变量试运行"

    if replay_log_id and not override_user_prompt:
        hist = db.query(BizLlmPromptRunLog).filter(BizLlmPromptRunLog.id == int(replay_log_id)).first()
        if hist and hist.rendered_user_prompt:
            override_user_prompt = hist.rendered_user_prompt
            biz_ref = f"回放重测 #{hist.id} ({hist.biz_ref or '历史样本'})"

    if override_user_prompt:
        rendered_user = override_user_prompt
        if not replay_log_id:
            biz_ref = "自定义输入回放试运行"
    else:
        schema_list = row.variables_schema or DEFAULT_PROMPTS.get(prompt_code, {}).get("variables_schema", [])
        merged_vars = {v["name"]: v.get("sample", "") for v in schema_list if "name" in v}
        custom_vars = data.get("variables")
        if isinstance(custom_vars, dict):
            for k, v in custom_vars.items():
                if v is not None and str(v).strip() != "":
                    merged_vars[k] = str(v)
        rendered_user = render_prompt_template(draft_usr_tpl, merged_vars)

    t0 = time.time()
    raw_output = ""
    status = "SUCCESS"
    parsed_json = None
    parsed_summary = ""

    try:
        with httpx.Client(timeout=timeout_s, trust_env=False) as client:
            resp = client.post(
                f"{api_base}/chat/completions",
                headers={"Authorization": "Bearer EMPTY"},
                json={
                    "model": model_name,
                    "messages": [
                        {"role": "system", "content": draft_sys},
                        {"role": "user", "content": rendered_user},
                    ],
                    "temperature": temp,
                    "max_tokens": max_tok,
                },
            )
            latency_ms = int((time.time() - t0) * 1000)
            if resp.status_code != 200:
                status = "ERROR"
                parsed_summary = f"HTTP {resp.status_code}: {resp.text[:240]}"
            else:
                msg = resp.json()["choices"][0]["message"]
                raw_output = (msg.get("content") or msg.get("reasoning") or "").strip()
                if (row.output_format or "TEXT") == "JSON":
                    parsed_json = extract_json_from_llm_text(raw_output)
                    if not parsed_json:
                        status = "PARSE_FAIL"
                        parsed_summary = "期望输出合法 JSON 对象，但模型输出无法解析为 JSON"
                    else:
                        if prompt_code == "DISPATCH_SINGLE":
                            sel = parsed_json.get("selected")
                            if isinstance(sel, list) and len(sel) > 0:
                                parsed_summary = f"JSON 解析通过，成功推荐 {len(sel)} 名候选人"
                            else:
                                status = "PARSE_FAIL"
                                parsed_summary = "JSON 缺少非空 selected 列表字段"
                        elif prompt_code == "DISPATCH_BATCH":
                            arr = parsed_json.get("assignments") or parsed_json.get("a")
                            if isinstance(arr, list) and len(arr) > 0:
                                parsed_summary = f"JSON 解析通过，成功输出 {len(arr)} 张工单排班结果"
                            else:
                                status = "PARSE_FAIL"
                                parsed_summary = "JSON 缺少非空 assignments 列表字段"
                        else:
                            parsed_summary = "JSON 结构解析验证通过"
                else:
                    if raw_output:
                        parsed_summary = f"文本响应正常（共 {len(raw_output)} 字）"
                    else:
                        status = "PARSE_FAIL"
                        parsed_summary = "模型返回内容为空"
    except Exception as e:
        latency_ms = int((time.time() - t0) * 1000)
        status = "ERROR"
        parsed_summary = f"调用异常: {str(e)}"

    log_id = record_prompt_run(
        prompt_code=prompt_code,
        version_no=int(row.current_version or 1),
        model_name=model_name,
        api_base=api_base,
        status=status,
        latency_ms=latency_ms,
        rendered_system_prompt=draft_sys,
        rendered_user_prompt=rendered_user,
        raw_output=raw_output,
        parsed_summary=parsed_summary,
        biz_ref=biz_ref,
        run_source="SANDBOX",
        temperature=temp,
        max_tokens=max_tok,
    )

    return {
        "success": status == "SUCCESS",
        "status": status,
        "log_id": log_id,
        "latency_ms": latency_ms,
        "model_name": model_name,
        "api_base": api_base,
        "rendered_system_prompt": draft_sys,
        "rendered_user_prompt": rendered_user,
        "raw_output": raw_output,
        "parsed_json": parsed_json,
        "parsed_summary": parsed_summary,
    }


def ai_optimize_prompt(db, prompt_code: str, optimization_goal: str = "") -> Dict[str, Any]:
    """
    基于多次运行实绩与待优化坏例样本（PARSE_FAIL / ERROR / NEEDS_OPT），
    调用当前全局 vLLM 大模型自动诊断现存提示词缺陷并生成优化后的新版本草稿。
    """
    ensure_llm_prompt_tables_and_seed(db)
    row = db.query(SysLlmPrompt).filter(SysLlmPrompt.prompt_code == prompt_code).first()
    if not row:
        raise ValueError(f"未找到提示词编码: {prompt_code}")

    # 优先提取标记为待优化或解析失败的真实运行记录，辅以最近运行样本
    bad_logs = (
        db.query(BizLlmPromptRunLog)
        .filter(
            BizLlmPromptRunLog.prompt_code == prompt_code,
            BizLlmPromptRunLog.eval_tag == "NEEDS_OPT",
        )
        .order_by(BizLlmPromptRunLog.id.desc())
        .limit(4)
        .all()
    )
    recent_logs = (
        db.query(BizLlmPromptRunLog)
        .filter(BizLlmPromptRunLog.prompt_code == prompt_code)
        .order_by(BizLlmPromptRunLog.id.desc())
        .limit(4)
        .all()
    )

    seen_ids = set()
    sample_logs: List[BizLlmPromptRunLog] = []
    for lg in list(bad_logs) + list(recent_logs):
        if lg.id not in seen_ids:
            seen_ids.add(lg.id)
            sample_logs.append(lg)
        if len(sample_logs) >= 5:
            break

    log_snippets = []
    for idx, lg in enumerate(sample_logs, 1):
        log_snippets.append(
            f"样本{idx} [状态:{lg.status} | 耗时:{lg.latency_ms}ms | 标记:{lg.eval_tag}]\n"
            f"- 复盘问题备注: {lg.eval_note or lg.parsed_summary or '无'}\n"
            f"- 模型实际输出片段: {(lg.raw_output or '')[:260]}"
        )

    schema_list = row.variables_schema or DEFAULT_PROMPTS.get(prompt_code, {}).get("variables_schema", [])
    req_vars = [f"{{{{{v['name']}}}}}" for v in schema_list if v.get("name")]

    meta_sys = (
        "你是企业级工业智能体 Prompt Engineering 调优专家。"
        "请根据该业务场景的现有提示词、多次运行日志暴露的问题及管理员优化诉求，诊断问题并给出更稳健、更精准的优化版提示词。\n"
        "铁律：\n"
        "1. 优化后的 user_prompt_template 必须完整保留原有全部动态变量占位符（双花括号格式，如 {{variable}}），一个都不能漏；\n"
        "2. 若期望输出格式为 JSON，必须强化输出格式约束、字段合法性与防幻觉指令；\n"
        "3. 严格只输出合法 JSON 对象，格式为：\n"
        '{"diagnosis": "基于运行样本的问题诊断与优化思路(2~4点)", "optimized_system_prompt": "...", "optimized_user_prompt_template": "...", "recommended_temperature": 0.2}'
    )

    meta_user = (
        f"【提示词场景】{row.prompt_name}（{row.scene_module}）\n"
        f"【场景说明】{row.description}\n"
        f"【期望输出格式】{row.output_format}\n"
        f"【必须原样保留的动态变量占位符】{', '.join(req_vars) if req_vars else '无动态变量'}\n"
        f"【管理员本次优化目标】{optimization_goal.strip() or '提升输出稳定性、指令遵循度、理由精炼度与响应速度'}\n\n"
        f"【当前 System Prompt (v{row.current_version})】\n{row.system_prompt}\n\n"
        f"【当前 User Prompt 模板 (v{row.current_version})】\n{row.user_prompt_template}\n\n"
        f"【近期多次运行实绩与问题样本（共检索到 {len(sample_logs)} 条代表样本）】\n"
        f"{chr(10).join(log_snippets) if log_snippets else '暂无历史异常样本，请从结构清晰度、防幻觉与指令遵循度角度做工程化增强优化。'}\n\n"
        "请直接输出 JSON："
    )

    llm_cfg = get_active_llm_config(db)
    api_base = llm_cfg["api_base"]
    model_name = llm_cfg["model_name"]

    t0 = time.time()
    with httpx.Client(timeout=45.0, trust_env=False) as client:
        resp = client.post(
            f"{api_base}/chat/completions",
            headers={"Authorization": "Bearer EMPTY"},
            json={
                "model": model_name,
                "messages": [
                    {"role": "system", "content": meta_sys},
                    {"role": "user", "content": meta_user},
                ],
                "temperature": 0.25,
                "max_tokens": 1600,
            },
        )
        latency_ms = int((time.time() - t0) * 1000)
        if resp.status_code != 200:
            raise RuntimeError(f"调用大模型生成优化建议失败 (HTTP {resp.status_code}): {resp.text[:200]}")

        msg = resp.json()["choices"][0]["message"]
        raw = (msg.get("content") or msg.get("reasoning") or "").strip()
        parsed = extract_json_from_llm_text(raw)
        if not parsed or not parsed.get("optimized_system_prompt") or not parsed.get("optimized_user_prompt_template"):
            raise RuntimeError("大模型未能生成结构完整的优化草稿，请重试或切换 31B 高精度模型后再试")

        return {
            "diagnosis": str(parsed.get("diagnosis") or "").strip(),
            "optimized_system_prompt": str(parsed.get("optimized_system_prompt") or "").strip(),
            "optimized_user_prompt_template": str(parsed.get("optimized_user_prompt_template") or "").strip(),
            "recommended_temperature": float(parsed.get("recommended_temperature", row.temperature or 0.2)),
            "analyzed_runs": len(sample_logs),
            "model_used": model_name,
            "latency_ms": latency_ms,
        }
