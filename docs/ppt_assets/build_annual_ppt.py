from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

ASSETS_DIR = Path(__file__).resolve().parent
DOCS_DIR = ASSETS_DIR.parent
OUT_PPTX = DOCS_DIR / "2026年度数字化与AI建设总结报告_v1.pptx"
LOGO_PATH = Path(r"d:\DEV\LOGO\LOGO.png")

FONT_NAME = "微软雅黑"

# Cyber-Tech Enterprise Palette
BG_DARK     = RGBColor(0x06, 0x13, 0x2B)
BG_PANEL    = RGBColor(0x0B, 0x22, 0x4E)
BG_CARD     = RGBColor(0x0F, 0x2B, 0x60)
BG_HEADER   = RGBColor(0x04, 0x0E, 0x22)
CYAN        = RGBColor(0x00, 0xE5, 0xFF)
BLUE_BORDER = RGBColor(0x1E, 0x5B, 0xB8)
GOLD        = RGBColor(0xFA, 0xCC, 0x15)
GREEN       = RGBColor(0x22, 0xC5, 0x5E)
GREEN_SOFT  = RGBColor(0x4A, 0xDE, 0x80)
ORANGE      = RGBColor(0xFB, 0x92, 0x3C)
WHITE       = RGBColor(0xFF, 0xFF, 0xFF)
TEXT_LIGHT  = RGBColor(0xDB, 0xEA, 0xFE)
TEXT_MUTED  = RGBColor(0x93, 0xC5, 0xFD)
DARK_TEXT   = RGBColor(0x06, 0x15, 0x39)


def add_rect(slide, left, top, width, height, fill_color, line_color=None, line_pt=1.2, rounded=False):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, Inches(left), Inches(top), Inches(width), Inches(height))
    if rounded and len(shp.adjustments) > 0:
        shp.adjustments[0] = 0.06
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill_color
    if line_color:
        shp.line.color.rgb = line_color
        shp.line.width = Pt(line_pt)
    else:
        shp.line.fill.background()
    return shp


def add_text(
    slide, text, left, top, width, height,
    size=14, bold=False, color=WHITE, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.05)
    tf.margin_right = Inches(0.05)
    tf.margin_top = Inches(0.03)
    tf.margin_bottom = Inches(0.03)
    lines = text.split("\n")
    for idx, ln in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(3)
        run = p.add_run()
        run.text = ln
        run.font.name = FONT_NAME
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    return tb


def add_pill(slide, text, left, top, width, height, fill_color, text_color=DARK_TEXT, size=9.5):
    shp = add_rect(slide, left, top, width, height, fill_color, rounded=True)
    tf = shp.text_frame
    tf.word_wrap = False
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = Inches(0.03)
    tf.margin_right = Inches(0.03)
    tf.margin_top = Inches(0.01)
    tf.margin_bottom = Inches(0.01)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.name = FONT_NAME
    r.font.size = Pt(size)
    r.font.bold = True
    r.font.color.rgb = text_color
    return shp


def apply_chrome(slide, title, subtitle, page_no, total_pages=9):
    # Full dark cyber canvas
    add_rect(slide, 0, 0, 13.33, 7.5, BG_DARK)
    # Top header band
    add_rect(slide, 0, 0, 13.33, 0.82, BG_HEADER)
    add_rect(slide, 0, 0.82, 13.33, 0.03, CYAN)
    # Left indicator bar
    add_rect(slide, 0.30, 0.16, 0.08, 0.50, CYAN)
    add_text(slide, title, 0.46, 0.11, 9.2, 0.42, size=21, bold=True, color=WHITE)
    add_text(slide, subtitle, 0.46, 0.50, 9.5, 0.28, size=11, bold=False, color=TEXT_MUTED)
    if LOGO_PATH.exists():
        slide.shapes.add_picture(str(LOGO_PATH), Inches(11.35), Inches(0.14), height=Inches(0.50))
    # Footer
    add_rect(slide, 0.30, 7.16, 12.73, 0.015, BLUE_BORDER)
    add_text(slide, "浙江脉通智造科技（集团）有限公司 · 2026 年度数字化与 AI 建设总结汇报", 0.32, 7.20, 8.5, 0.24, size=9.5, color=TEXT_MUTED)
    add_text(slide, f"{page_no:02d} / {total_pages:02d}", 12.10, 7.20, 0.92, 0.24, size=10, bold=True, color=CYAN, align=PP_ALIGN.RIGHT)


# ==================== Slide 1: Cover ====================
def build_slide_1(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_rect(slide, 0, 0, 13.33, 7.5, BG_DARK)
    add_rect(slide, 0, 0, 0.18, 7.5, CYAN)
    add_rect(slide, 0.18, 0, 13.15, 0.06, GOLD)

    if LOGO_PATH.exists():
        slide.shapes.add_picture(str(LOGO_PATH), Inches(0.75), Inches(0.60), height=Inches(0.72))

    add_pill(slide, "2026 ANNUAL DIGITAL & AI REPORT", 0.75, 1.65, 3.6, 0.36, BG_CARD, CYAN, size=10.5)
    add_text(slide, "2026 年度数字化与 AI 智能化建设总结报告", 0.75, 2.20, 11.8, 0.95, size=36, bold=True, color=WHITE)
    add_text(
        slide,
        "以“开源底座整合 + 核心业务全自研”双轮驱动：构建全公司统一智能底座、主数据枢纽与业务闭环",
        0.75, 3.20, 11.6, 0.55, size=17, bold=False, color=TEXT_LIGHT
    )

    add_rect(slide, 0.75, 4.05, 11.8, 0.03, BLUE_BORDER)

    kpis = [
        ("10+ 套", "自研业务与中台系统", "覆盖生产/HR/SRM/访客/合规/情报", CYAN),
        ("4 大底座", "开源私有化整合能力", "vLLM + Dify + PaddleOCR + CASDoor", GREEN_SOFT),
        ("≈ ¥250 万", "年度对标节省费用", "替代商业SaaS/外包与云API支出", GOLD),
        ("100% 自主", "数据主权与内网闭环", "核心数据不出厂，全流程可控可扩展", CYAN),
    ]
    cw = 2.78
    for i, (num, label, desc, col) in enumerate(kpis):
        cx = 0.75 + i * (cw + 0.22)
        add_rect(slide, cx, 4.45, cw, 1.85, BG_PANEL, col, line_pt=1.5, rounded=True)
        add_text(slide, num, cx + 0.16, 4.62, cw - 0.32, 0.55, size=26, bold=True, color=col)
        add_text(slide, label, cx + 0.16, 5.22, cw - 0.32, 0.35, size=14, bold=True, color=WHITE)
        add_text(slide, desc, cx + 0.16, 5.62, cw - 0.32, 0.55, size=11, color=TEXT_MUTED)

    add_text(slide, "汇报单位：浙江脉通智造科技（集团）有限公司 · 智能制造 / IT 数字化项目组     日期：2026 年 12 月", 0.75, 6.75, 11.8, 0.4, size=12, color=TEXT_MUTED)


# ==================== Slide 2: 3-Layer Architecture & Cost Savings ====================
def build_slide_2(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    apply_chrome(
        slide,
        "整体技术架构与开源/自研降本全景",
        "基础底座层（开源私有化）→ 架构中台层（自研枢纽）→ 应用层（自研业务）| 右侧为年度费用节省对标测算（可直接编辑）",
        2
    )

    # Legend pills on top right of architecture area
    add_pill(slide, "● 开源整合 / 私有部署", 5.55, 0.92, 1.75, 0.26, GREEN_SOFT, DARK_TEXT, size=9)
    add_pill(slide, "● 完全自研核心系统", 7.40, 0.92, 1.75, 0.26, GOLD, DARK_TEXT, size=9)

    def draw_layer_box(y, h, layer_title, tag_col, items):
        add_rect(slide, 0.30, y, 8.85, h, BG_PANEL, tag_col, line_pt=1.4, rounded=True)
        # Left vertical layer header strip
        add_rect(slide, 0.30, y, 0.42, h, tag_col)
        add_text(slide, layer_title, 0.32, y + 0.10, 0.38, h - 0.20, size=11.5, bold=True, color=DARK_TEXT, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        # Inner cards
        n = len(items)
        gap = 0.10
        avail_w = 8.85 - 0.42 - 0.24 - gap * (n - 1)
        cw = avail_w / n
        for idx, (title, desc, badge, is_open) in enumerate(items):
            cx = 0.84 + idx * (cw + gap)
            cy = y + 0.12
            ch = h - 0.24
            b_col = GREEN_SOFT if is_open else GOLD
            add_rect(slide, cx, cy, cw, ch, BG_CARD, BLUE_BORDER if is_open else GOLD, line_pt=1.1, rounded=True)
            add_pill(slide, badge, cx + cw - 0.78, cy + 0.07, 0.72, 0.22, b_col, DARK_TEXT, size=8.5)
            add_text(slide, title, cx + 0.08, cy + 0.34, cw - 0.16, 0.44, size=11, bold=True, color=WHITE)
            add_text(slide, desc, cx + 0.08, cy + 0.78, cw - 0.16, ch - 0.84, size=9.2, color=TEXT_LIGHT)

    # Layer 1: Application Layer
    draw_layer_box(1.24, 1.84, "应用层\n业务系统", GREEN_SOFT, [
        ("数字员工+\n甲丁智能体", "3级驾驶舱·AI指南\n非IoT点检·派工\n企业知识库", "完全自研", False),
        ("AP SRM\n采购协同平台", "淘宝代采·订单执行\n对账付款·供应商端\n16菜单RBAC", "完全自研", False),
        ("健康证合规\n管理系统", "到期预警·OCR核验\n钉钉+邮件双催办\n线上审核闭环", "完全自研", False),
        ("园区多方协同\n访客系统", "扫码免密·电子NDA\n门岗OCR放行\n超时递进上报", "完全自研", False),
        ("市场情报 &\n智析Agent", "爬虫抓取·AI研报\n统一AI门户\nITAM资产纲领", "完全自研", False),
    ])

    # Layer 2: Middleware Layer
    draw_layer_box(3.20, 1.84, "架构中台\n能力枢纽", GOLD, [
        ("APHR 人力与\n主数据中台", "全集团唯一人员底座\n360°考评·补贴·盖雅\n自定义字段+定时同步", "完全自研", False),
        ("钉钉统一消息\n与审批监控中台", "工号→UserID解析\n工作通知毫秒触达\nOA节点超期多级催办", "完全自研", False),
        ("企业知识与\nRAG智能中台", "按工号强隔离对话\nDify/OCR/MinIO调度\n10万级分页+图文召回", "完全自研", False),
        ("CASDoor 网关\n& 集成总线", "域账号+手机同步\nOAuth2单点鉴权\nAPScheduler调度枢纽", "自研+整合", False),
    ])

    # Layer 3: Infrastructure Foundation Layer
    draw_layer_box(5.16, 1.84, "基础底座\n算力存储", CYAN, [
        ("vLLM 私有\n大模型集群", "Qwen2.5-14B (默认)\nGemma4-31B (高精度)\n数据零出厂", "开源整合", True),
        ("Dify RAG\n向量知识引擎", "自动切片·Embedding\n混合检索与重排\n替代独立向量库", "开源整合", True),
        ("PaddleOCR\n离线识图服务", "发票/健康证/身份证\n扫描PDF文本提取\n<300ms内网响应", "开源整合", True),
        ("CASDoor SSO\n统一身份底座", "AD域融合单点登录\n全系应用免密通行\n支持内外网隔离", "开源整合", True),
        ("MySQL/Redis\nMinIO/Obsidian", "主从业务库+缓存\nMinIO对象存储方案\nObsidian研发知识库", "开源底座", True),
    ])

    # Right Panel: Annual Cost Savings Breakdown
    rx, ry, rw, rh = 9.30, 0.92, 3.73, 6.08
    add_rect(slide, rx, ry, rw, rh, BG_PANEL, GOLD, line_pt=1.5, rounded=True)
    add_rect(slide, rx, ry, rw, 0.44, RGBColor(0x18, 0x35, 0x70))
    add_text(slide, "💰 年度费用节省测算 (行业对标估算)", rx + 0.12, ry + 0.08, rw - 0.24, 0.30, size=13, bold=True, color=GOLD)

    savings_rows = [
        ("MES智能看板+派工\n(Human-Agent)", "对标定制开发/商业看板\n≈ 60 万/年", "~55 万", CYAN),
        ("集团eHR+考核补贴\n(APHR主数据中心)", "对标商业HR SaaS模块\n≈ 35 万/年", "~30 万", CYAN),
        ("SRM采购+供应商端\n(AP SRM全闭环)", "对标商业SRM许可\n≈ 45 万/年", "~40 万", CYAN),
        ("健康证+访客+情报\n(3套协同应用)", "对标独立SaaS/外包\n≈ 28 万/年", "~25 万", GREEN_SOFT),
        ("私有LLM+OCR+RAG\n(替代云API/SaaS)", "免百万Token/OCR/向量\n商业订阅费 ≈ 50万/年", "~45 万", GREEN_SOFT),
        ("SSO+钉钉中台+门户\n(中间件能力复用)", "免IDaaS/集成开发费\n≈ 28 万/年", "~25 万", GREEN_SOFT),
        ("AI辅助研发提效\n(Obsidian+记忆库)", "减少外包人天与试错\n运维交付周期缩短60%+", "~30 万+", GOLD),
    ]

    row_y = ry + 0.52
    row_h = 0.63
    for idx, (proj, ref, save_val, col) in enumerate(savings_rows):
        bg = BG_CARD if idx % 2 == 0 else RGBColor(0x09, 0x1E, 0x45)
        add_rect(slide, rx + 0.10, row_y, rw - 0.20, row_h - 0.04, bg, BLUE_BORDER, line_pt=0.6, rounded=True)
        add_text(slide, proj, rx + 0.15, row_y + 0.04, 1.50, row_h - 0.08, size=8.8, bold=True, color=WHITE)
        add_text(slide, ref, rx + 1.66, row_y + 0.04, 1.25, row_h - 0.08, size=8.2, color=TEXT_MUTED)
        add_text(slide, save_val, rx + 2.86, row_y + 0.12, 0.72, 0.36, size=11, bold=True, color=col, align=PP_ALIGN.RIGHT)
        row_y += row_h

    # Total bar
    add_rect(slide, rx + 0.10, ry + 5.00, rw - 0.20, 0.56, RGBColor(0x16, 0x3A, 0x7A), GOLD, line_pt=1.5, rounded=True)
    add_text(slide, "年度综合参考节省总计", rx + 0.18, ry + 5.12, 2.0, 0.32, size=12, bold=True, color=WHITE)
    add_text(slide, "≈ ¥250 万/年", rx + 2.10, ry + 5.08, 1.42, 0.40, size=16, bold=True, color=GOLD, align=PP_ALIGN.RIGHT)
    add_text(
        slide,
        "注：以上金额为对标商业SaaS授权、云API调用及外包定制市场均价的参考估算，可直接在PPT表格内微调核算。",
        rx + 0.12, ry + 5.62, rw - 0.24, 0.42, size=8, color=TEXT_MUTED
    )


# ==================== Slide 3: System Relations Diagram ====================
def build_slide_3(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    apply_chrome(
        slide,
        "业务系统全景互联关系图",
        "“一套主数据、一次身份认证、两大共用中台、统一 AI 底座”彻底打破系统孤岛，支撑全公司数字化协同",
        3
    )

    rel_img = ASSETS_DIR / "system_relations.png"
    add_rect(slide, 0.30, 0.94, 12.73, 5.20, BG_PANEL, BLUE_BORDER, line_pt=1.4, rounded=True)
    if rel_img.exists():
        # 2400x1260 aspect ratio = 1.9048; inside 12.55 x 5.02 -> w=9.56, h=5.02 centered or fill height 5.02 -> w=9.56 + side notes? Let's make width=10.30 or 12.50: wait 12.53/1.9048=6.58 > 5.02, so max h=5.02 => w=9.56!
        # Let's place image at left/center (9.56x5.02) and put 4 Highlight Callouts on the right (3.00 wide) so there's ZERO wasted horizontal gap!
        slide.shapes.add_picture(str(rel_img), Inches(0.40), Inches(1.03), width=Inches(9.56), height=Inches(5.02))

    # Right callout cards explaining cross-system integration value
    rx, rw = 10.12, 2.82
    highlights = [
        ("1. 人力主数据一源多用", "APHR 统一同步钉钉组织架构、双证与盖雅考勤，零重复录入即可驱动 SRM、甲丁智能体、健康证与访客权限。", GOLD),
        ("2. 全系应用统一 SSO", "CASDoor 打通 AD 域账号与手机号映射，一次登录无缝通行 APHR、健康证、生产看板与 AI 门户。", CYAN),
        ("3. 公共中台能力高复用", "钉钉消息/审批中台(8089) + PaddleOCR(8081) 统一封装一次，同时服务采购、合规、生产与访客 5 大系统。", ORANGE),
        ("4. 私有 AI + 知识库底座", "14B/31B 大模型 + Dify RAG + MinIO 沉淀为全公司公共智能底座，严守个人对话隔离与企业数据不出厂。", GREEN_SOFT),
    ]
    for i, (htitle, hbody, hcol) in enumerate(highlights):
        hy = 1.03 + i * 1.28
        add_rect(slide, rx, hy, rw, 1.18, BG_CARD, hcol, line_pt=1.2, rounded=True)
        add_text(slide, htitle, rx + 0.10, hy + 0.06, rw - 0.20, 0.28, size=11, bold=True, color=hcol)
        add_text(slide, hbody, rx + 0.10, hy + 0.34, rw - 0.20, 0.80, size=9.2, color=TEXT_LIGHT)

    # Bottom value strip
    add_rect(slide, 0.30, 6.24, 12.73, 0.82, BG_PANEL, CYAN, line_pt=1.2, rounded=True)
    bottom_items = [
        ("跨系统接口打通", "18+ 条核心数据链路", CYAN),
        ("基础数据维护成本", "降低 75%+（消除重复建档）", GREEN_SOFT),
        ("新系统开发周期", "缩短 50%+（直接复用中台/底座）", GOLD),
        ("动图演示提示", "第 4~8 页内嵌各系统实录动图（≤45s/无声）", ORANGE),
    ]
    bw = 3.05
    for i, (bt, bv, bcol) in enumerate(bottom_items):
        bx = 0.45 + i * (bw + 0.14)
        add_text(slide, bt, bx, 6.32, bw, 0.26, size=10, color=TEXT_MUTED)
        add_text(slide, bv, bx, 6.60, bw, 0.34, size=12.5, bold=True, color=bcol)


# ==================== Reusable Animated System Showcase Slide ====================
def build_system_gif_slide(prs, page_no, title, subtitle, gif_name, meta_tags, cards):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    apply_chrome(slide, title, subtitle, page_no)

    # Left: GIF showcase monitor frame (960x540 = 16:9 -> 8.20 x 4.6125 inches)
    add_rect(slide, 0.30, 0.96, 8.40, 5.18, BG_PANEL, CYAN, line_pt=1.5, rounded=True)
    # Top tag strip inside frame
    tx = 0.42
    for tag_text, tag_col in meta_tags:
        w = max(1.15, len(tag_text) * 0.115 + 0.28)
        add_pill(slide, tag_text, tx, 1.05, w, 0.26, tag_col, DARK_TEXT, size=8.8)
        tx += w + 0.10

    gif_path = ASSETS_DIR / gif_name
    if gif_path.exists():
        slide.shapes.add_picture(str(gif_path), Inches(0.40), Inches(1.40), width=Inches(8.20), height=Inches(4.61))

    # Bottom caption under GIF
    add_rect(slide, 0.30, 6.22, 8.40, 0.84, BG_PANEL, BLUE_BORDER, line_pt=1.1, rounded=True)
    add_text(slide, "▶ 系统演示说明：以上画面为真实运行系统 Playwright 实录动图（无声循环播放，时长控制在 28~36 秒内），清晰呈现核心业务流转与提效节点。", 0.42, 6.32, 8.15, 0.65, size=10.5, color=TEXT_LIGHT)

    # Right: 3 Structured Insight Cards (Highlights / Efficiency / Integration)
    rx, rw = 8.88, 4.15
    cy = 0.96
    card_heights = [2.04, 1.92, 1.94]
    for (ctitle, bullets, col), ch in zip(cards, card_heights):
        add_rect(slide, rx, cy, rw, ch, BG_PANEL, col, line_pt=1.4, rounded=True)
        add_rect(slide, rx, cy, rw, 0.36, RGBColor(0x12, 0x32, 0x6B))
        add_text(slide, ctitle, rx + 0.12, cy + 0.05, rw - 0.24, 0.28, size=12.5, bold=True, color=col)
        body_text = "\n".join(f"• {b}" for b in bullets)
        add_text(slide, body_text, rx + 0.12, cy + 0.42, rw - 0.24, ch - 0.48, size=10.5, color=TEXT_LIGHT)
        cy += ch + 0.10


# ==================== Slide 9: Summary & 2027 Roadmap ====================
def build_slide_9(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    apply_chrome(
        slide,
        "2026 年度建设成效总结与 2027 演进规划",
        "从“点状业务系统”迈向“全公司级 AI 知识底座 + 数字化智能运营平台”",
        9
    )

    # Left: 2026 Achievements Summary
    add_rect(slide, 0.30, 1.00, 6.20, 5.98, BG_PANEL, CYAN, line_pt=1.5, rounded=True)
    add_rect(slide, 0.30, 1.00, 6.20, 0.46, RGBColor(0x10, 0x35, 0x72))
    add_text(slide, "🏆 2026 年度核心建设成果", 0.45, 1.08, 5.9, 0.32, size=15, bold=True, color=CYAN)

    ach_cards = [
        ("全自研业务闭环落地", "建成 APHR、AP SRM、数字员工+甲丁智能体、健康证、访客、市场情报等全流程自研系统，彻底取代手工表格与纸质登记。", GREEN_SOFT),
        ("开源私有化底座跑通", "成功在内网跑通 vLLM (14B/31B)、Dify RAG、PaddleOCR、CASDoor SSO，所有业务数据与 AI 推理 100% 不出内网。", CYAN),
        ("显著降本增效成果", "按商业 SaaS/外包/云 API 市场价对标测算，年均可节省约 ¥250 万+；排班/核验/对账/催办效率提升 70%~90%。", GOLD),
        ("规范与研发资产沉淀", "打通 Obsidian + AI Space 研发知识库体系，沉淀开发 SOP、数据库文档与架构指南，新系统交付周期缩短一半以上。", TEXT_LIGHT),
    ]
    for i, (t, d, col) in enumerate(ach_cards):
        ay = 1.62 + i * 1.32
        add_rect(slide, 0.48, ay, 5.84, 1.18, BG_CARD, BLUE_BORDER, line_pt=1.0, rounded=True)
        add_text(slide, f"0{i+1}. {t}", 0.62, ay + 0.08, 5.56, 0.32, size=13, bold=True, color=col)
        add_text(slide, d, 0.62, ay + 0.42, 5.56, 0.70, size=10.5, color=TEXT_LIGHT)

    # Right: 2027 Evolution Plan
    add_rect(slide, 6.72, 1.00, 6.30, 5.98, BG_PANEL, GOLD, line_pt=1.5, rounded=True)
    add_rect(slide, 6.72, 1.00, 6.30, 0.46, RGBColor(0x28, 0x35, 0x18))
    add_text(slide, "🚀 2027 年规划与下阶段重点", 6.88, 1.08, 5.9, 0.32, size=15, bold=True, color=GOLD)

    road_cards = [
        ("Q1 · 部署全公司 MinIO + 上线企业知识管理平台", "完成 company-kb 对象存储服务器部署，正式开发独立面向全公司的「企业知识管理模块」（四级权限/审批发布/10万级图文RAG）。", GOLD),
        ("Q2 · 落地 IT 资产与运维服务系统 (ITAM + ITSM)", "基于《V2.2总体纲领》开发到货OCR验收入库、贴签盘点、故障报修与 CMDB 变更管控，打通内建审批与钉钉触达。", CYAN),
        ("Q3 · 深化数字员工矩阵与全车间智能体推广", "将中包车间验证成功的「甲丁智能体」驾驶舱复制到灭菌、外包等五大车间，扩展非IoT设备预防性维保预测。", GREEN_SOFT),
        ("Q4 · 多系统数据资产湖与经营决策 AI 驾驶舱", "打通 SRM 采购成本、APHR 人效工时与 SAP 产线良率数据，为管理层提供跨部门经营分析与智能问答决策。", ORANGE),
    ]
    for i, (t, d, col) in enumerate(road_cards):
        ry = 1.62 + i * 1.32
        add_rect(slide, 6.90, ry, 5.94, 1.18, BG_CARD, col, line_pt=1.1, rounded=True)
        add_text(slide, t, 7.04, ry + 0.08, 5.66, 0.32, size=12.5, bold=True, color=col)
        add_text(slide, d, 7.04, ry + 0.42, 5.66, 0.70, size=10.5, color=TEXT_LIGHT)


def main():
    prs = Presentation()
    prs.slide_width = Inches(13.33)
    prs.slide_height = Inches(7.5)

    build_slide_1(prs)
    build_slide_2(prs)
    build_slide_3(prs)

    # Slide 4: Human-Agent
    build_system_gif_slide(
        prs, 4,
        "核心业务系统 01：数字员工 + 甲丁智能体 (Human-Agent)",
        "面向制造现场的班组长/车间经理/厂长三层指挥舱 · 解决非IoT人工维护痛点与 AI 精准派工",
        "gif_01_human_agent.gif",
        [("完全自研", GOLD), ("三层穿透驾驶舱", CYAN), ("vLLM 14B/31B", GREEN_SOFT), ("知识库强隔离", CYAN)],
        [
            ("🌟 核心亮点与创新", [
                "班组长/经理/厂长三层视窗穿透，覆盖单班实操到全厂决策。",
                "全息脑图四象限 AI 生产指南 + 异常预警走马灯。",
                "创新内置「非IoT设备人工点检与不良维护」闭环，无需硬件全面改造即可上云。",
                "AI 对话按工号严格隔离，一键沉淀至五大企业知识目录。"
            ], CYAN),
            ("⚡ 量化提效成果", [
                "智能派工联动技能双证+加班红线+考评成绩，排班耗时从 30 分钟降至 1 分钟。",
                "计划达成率与直通良率(FPY)按 SAP 报工秒级核算，异常拦截前置。",
                "非IoT设备点检 100% 线上留痕，保养逾期自动高亮预警。"
            ], GOLD),
            ("🔗 数字化整合能力", [
                "实时同步 APHR 人员档案、健康/上岗双证与盖雅考勤工时。",
                "无缝接入内网 vLLM (14B/31B)、PaddleOCR 与 Dify 知识底座。",
                "直连钉钉消息中台，一键推送派工单与 AI 生产改善建议。"
            ], GREEN_SOFT),
        ]
    )

    # Slide 5: APHR
    build_system_gif_slide(
        prs, 5,
        "核心业务系统 02：APHR 脉通人力资源管理系统",
        "全集团唯一人员数字主数据中枢 · 覆盖组织架构、考评、补贴与盖雅工时同步",
        "gif_02_aphr.gif",
        [("完全自研", GOLD), ("集团主数据枢纽", CYAN), ("CASDoor SSO", GREEN_SOFT), ("FastAPI+Vue3", BLUE_BORDER)],
        [
            ("🌟 核心亮点与创新", [
                "整合员工全生命周期档案与组织架构，支持 HR 无代码动态扩展自定义字段(M02)。",
                "完整线上化 360° 绩效考评与一线员工月度考核，彻底替代繁琐线下 Excel。",
                "内嵌补贴审批与差异单价核算引擎，全员数据前后端严格分级隔离。"
            ], CYAN),
            ("⚡ 量化提效成果", [
                "月度考评汇总统计时间由 5 人天缩短至实时一键生成，错误率降至 0。",
                "盖雅考勤工时自动增量同步，工时核对与加班预警效率提升 85%+。",
                "新员工入转调离全链路留痕，自动联动多系统账号与权限变更。"
            ], GOLD),
            ("🔗 数字化整合能力", [
                "对接远程 ods 主库 (fr_dw) 与 Gaia Workforce 盖雅考勤系统。",
                "作为源头中台持续向 SRM、数字员工、健康证、访客系统输送权威人员/组织主数据。",
                "同时支持 AD 域账号单点登录与本地密码自适应平滑切换。"
            ], GREEN_SOFT),
        ]
    )

    # Slide 6: AP SRM
    build_system_gif_slide(
        prs, 6,
        "核心业务系统 03：AP SRM 脉通采购与供应商协同平台",
        "覆盖“请购→淘宝代采→订单执行→验收→OCR验票→对账付款”全流程闭环管理",
        "gif_03_srm.gif",
        [("完全自研", GOLD), ("16菜单RBAC", CYAN), ("PaddleOCR验票", GREEN_SOFT), ("内外双门户", ORANGE)],
        [
            ("🌟 核心亮点与创新", [
                "独创打通「常规物料采购 + 淘宝零星代采」双通道，覆盖企业长尾需求。",
                "独立供应商门户 (Supplier Portal)，外协厂商在线确认交期、提交送货与发票。",
                "精细化 16 菜单 RBAC + 部门层级数据权限，严控敏感采购价格信息。"
            ], CYAN),
            ("⚡ 量化提效成果", [
                "财务收票对接 PaddleOCR 自动提取发票代码、号码与金额，录票效率提升 5 倍+。",
                "订单执行→到货验收→对账付款线上流转，采购对账结算周期缩短 60%。",
                "异常交期与待办审批自动提醒，消除邮件/微信反复核对沟通成本。"
            ], GOLD),
            ("🔗 数字化整合能力", [
                "直接复用 APHR 人员与部门树作为内部采购组织与成本中心审批链。",
                "调用 10.11.100.238 PaddleOCR 离线服务实现发票零外网泄露识别。",
                "接入 10.11.100.154 钉钉中台推送待办审批与发货状态变更通知。"
            ], GREEN_SOFT),
        ]
    )

    # Slide 7: Health-Cert + Visitor-System
    build_system_gif_slide(
        prs, 7,
        "核心业务系统 04：健康证合规 & 园区多方协同访客系统",
        "聚焦工厂合规管理与门岗安全：用 OCR 自动化与扫码免密流程消除纸质隐患",
        "gif_04_compliance_visitor.gif",
        [("完全自研", GOLD), ("OCR智能核验", GREEN_SOFT), ("钉钉+邮件催办", ORANGE), ("电子NDA签署", CYAN)],
        [
            ("🌟 双系统核心亮点", [
                "【健康证系统】员工拍照上传自动 OCR 识别有效期与姓名，支持双通道临期预警。",
                "【访客系统】纯 Token 免密扫码预约，强约束在线签署具备法律效力的保密协议(NDA)。",
                "门岗正门固定二维码直扫 + 访客/员工/保安/管理员四端实时协同。"
            ], CYAN),
            ("⚡ 量化提效与合规保障", [
                "健康证从“人工Excel台账+电话追缴”变为全自动提前30/15天钉钉+邮件催办，合规率达 100%。",
                "保安门岗 OCR 秒级核验放行，消除手写字迹潦草与身份证信息明文暴露风险。",
                "访客超时未离厂自动触发多级递进上报提醒，彻底守住制造厂区保密红线。"
            ], GOLD),
            ("🔗 数字化整合能力", [
                "健康证状态实时同步至 APHR 与数字员工派工引擎，无有效双证禁止上关键工位。",
                "深度整合 CASDoor SSO 免密登录、APHR 员工主数据及钉钉/邮件推送引擎。",
                "全部门岗扫码与证件识别共用内网 10.11.100.238 OCR 服务，零边际成本。"
            ], GREEN_SOFT),
        ]
    )

    # Slide 8: AI Knowledge Base, MarketInformation & Middleware
    build_system_gif_slide(
        prs, 8,
        "核心底座与系统 05：AI 知识底座、市场情报与中台矩阵",
        "构建面向全公司的企业级知识中台，复用统一 AI 网关、市场情报分析与消息/OCR 公共能力",
        "gif_05_ai_middleware.gif",
        [("面向全公司底座", GOLD), ("vLLM+Dify+OCR", GREEN_SOFT), ("智析Agent", CYAN), ("市场情报", ORANGE)],
        [
            ("🌟 知识底座与平台亮点", [
                "私有部署 vLLM (14B日常/31B高精度)，仅后台管理员可控切换，兼顾性能与安全。",
                "统一规划 MinIO (company-kb) + PaddleOCR + Dify RAG 底座，支撑 10 万级图文知识。",
                "建成「智析Agent」统一 AI 门户与「市场情报系统」(自动抓取+10类AI研报推送)。"
            ], CYAN),
            ("⚡ 研发与信息获取提效", [
                "医药/医疗器械市场动态从人工搜集整理变为 7×24 自动抓取+AI摘要周报直推邮箱。",
                "钉钉中台 (8089) 与 OCR 中台 (8081) 一次封装多系统共用，新项目接入仅需 1 天。",
                "AI 对话按工号隔离 + 一键沉淀共享知识，让一线班组经验资产持续复用。"
            ], GOLD),
            ("🔗 全公司整合与可扩展性", [
                "2027 年可直接基于本底座平滑扩展独立的「全公司知识管理平台」(四级权限+审批)。",
                "已同步打通 Obsidian 研发规范与避坑记忆库，沉淀全周期数字资产。",
                "所有大模型与文档检索全内网运行，彻底规避商业大模型数据出厂风险。"
            ], GREEN_SOFT),
        ]
    )

    build_slide_9(prs)

    prs.save(str(OUT_PPTX))
    print("PPTX SAVED:", OUT_PPTX)


if __name__ == "__main__":
    main()
