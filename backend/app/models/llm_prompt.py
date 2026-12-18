from sqlalchemy import (
    Column,
    Integer,
    BigInteger,
    String,
    Text,
    Boolean,
    TIMESTAMP,
    JSON,
    Numeric,
    Index,
    text,
)
from app.core.database import Base


class SysLlmPrompt(Base):
    """大模型提示词模板注册与配置主表（支持在线编辑、参数调优与多版本演进）"""
    __tablename__ = "sys_llm_prompt"
    __table_args__ = (
        Index("idx_llm_prompt_sort", "sort_order"),
        {"comment": "大模型提示词模板配置主表"},
    )

    prompt_code = Column(String(64), primary_key=True, comment="提示词唯一编码")
    prompt_name = Column(String(120), nullable=False, comment="提示词场景名称")
    scene_module = Column(String(100), nullable=False, comment="所属业务模块")
    call_entry = Column(String(200), comment="后端接口/函数调用入口标识")
    description = Column(String(500), comment="业务用途与输出约束说明")
    output_format = Column(String(32), nullable=False, default="TEXT", comment="期望输出格式（JSON / TEXT）")

    system_prompt = Column(Text, nullable=False, comment="系统角色与决策规则提示词 (System Prompt)")
    user_prompt_template = Column(Text, nullable=False, comment="用户输入动态模板 (User Prompt Template)")
    variables_schema = Column(JSON, comment="支持的动态变量定义及示例值 JSON")

    temperature = Column(Numeric(4, 2), nullable=False, default=0.20, comment="采样温度 Temperature")
    max_tokens = Column(Integer, nullable=False, default=600, comment="最大生成 Token 数（或基础系数）")
    timeout_sec = Column(Numeric(6, 1), nullable=False, default=25.0, comment="请求超时秒数")

    current_version = Column(Integer, nullable=False, default=1, comment="当前生效版本号")
    is_customized = Column(Boolean, nullable=False, default=False, comment="是否已在系统默认提示词基础上做过人工调优")
    sort_order = Column(Integer, nullable=False, default=10, comment="前端列表排序权重")
    updated_by = Column(String(100), default="系统内置", comment="最后修改人")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间")
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        comment="最后更新时间",
    )


class SysLlmPromptVersion(Base):
    """大模型提示词历史版本快照表（每次保存优化自动归档，支持对比与一键回滚）"""
    __tablename__ = "sys_llm_prompt_version"
    __table_args__ = (
        Index("idx_llm_prompt_ver_code", "prompt_code", "version_no"),
        {"comment": "大模型提示词版本演进历史快照表"},
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="主键ID")
    prompt_code = Column(String(64), nullable=False, comment="关联提示词编码")
    version_no = Column(Integer, nullable=False, comment="版本号 (1, 2, 3...)")
    system_prompt = Column(Text, nullable=False, comment="该版本 System Prompt")
    user_prompt_template = Column(Text, nullable=False, comment="该版本 User Prompt 模板")
    temperature = Column(Numeric(4, 2), nullable=False, default=0.20, comment="该版本采样温度")
    max_tokens = Column(Integer, nullable=False, default=600, comment="该版本最大生成 Token")
    timeout_sec = Column(Numeric(6, 1), nullable=False, default=25.0, comment="该版本超时时间")
    change_note = Column(String(400), comment="版本调优变更说明")
    created_by = Column(String(100), default="系统内置", comment="发布人")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="发布时间")


class BizLlmPromptRunLog(Base):
    """大模型提示词运行实绩与复盘调优日志表（支撑多次运行后的效果统计、坏例标记与回放重测）"""
    __tablename__ = "biz_llm_prompt_run_log"
    __table_args__ = (
        Index("idx_llm_run_code_time", "prompt_code", "created_at"),
        Index("idx_llm_run_status", "status"),
        Index("idx_llm_run_eval", "eval_tag"),
        {"comment": "大模型提示词运行实绩与复盘评估日志表"},
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="运行记录主键ID")
    prompt_code = Column(String(64), nullable=False, comment="提示词编码")
    version_no = Column(Integer, nullable=False, default=1, comment="执行时的提示词版本号")
    model_name = Column(String(100), comment="实际调用的模型ID")
    api_base = Column(String(200), comment="实际调用的 vLLM API 地址")
    run_source = Column(String(32), nullable=False, default="PRODUCTION", comment="调用来源：PRODUCTION生产实绩 / SANDBOX沙箱试运行")
    biz_ref = Column(String(200), comment="关联业务对象摘要（如工单号、批量单数、用户提问摘要）")

    status = Column(String(32), nullable=False, default="SUCCESS", comment="执行状态：SUCCESS成功 / PARSE_FAIL解析或校验未过 / ERROR超时或接口异常")
    latency_ms = Column(Integer, nullable=False, default=0, comment="推理耗时(ms)")
    temperature = Column(Numeric(4, 2), comment="本次调用温度")
    max_tokens = Column(Integer, comment="本次调用 max_tokens")

    rendered_system_prompt = Column(Text, comment="本次实际发送的 System Prompt")
    rendered_user_prompt = Column(Text, comment="本次实际发送的完整 User Prompt")
    raw_output = Column(Text, comment="大模型原始输出文本")
    parsed_summary = Column(String(500), comment="结构化解析摘要或错误诊断信息")

    eval_tag = Column(String(32), nullable=False, default="UNRATED", comment="人工复盘标记：UNRATED未标记 / GOOD效果理想 / NEEDS_OPT待优化样本")
    eval_note = Column(String(500), comment="复盘优化备注（记录多次运行暴露的具体问题）")
    created_at = Column(TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"), comment="运行时间")
