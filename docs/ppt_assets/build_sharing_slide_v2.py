from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.enum.shapes import MSO_SHAPE

DOCS_DIR = Path(__file__).resolve().parent.parent
OUT_PPTX = DOCS_DIR / "甲丁智能体_项目分享单页_v2.pptx"

FONT_NAME = "微软雅黑"


def px(val: float):
    return Inches(val / 96.0)


# Light Executive Palette (exact match to HTML V2 default)
SLIDE_BG      = RGBColor(0xF8, 0xFA, 0xFC)
HEADER_BG     = RGBColor(0x13, 0x26, 0x52)
HEADER_CYAN   = RGBColor(0x00, 0xE5, 0xFF)
HEADER_TAG_BG = RGBColor(0x13, 0x3B, 0x6E)
HEADER_TAG_BD = RGBColor(0x38, 0xBD, 0xF8)
HEADER_SUB    = RGBColor(0xBF, 0xDB, 0xFE)
META_BG       = RGBColor(0x21, 0x37, 0x66)
META_BD       = RGBColor(0x47, 0x63, 0x99)

WHITE         = RGBColor(0xFF, 0xFF, 0xFF)
CARD_BORDER   = RGBColor(0xDB, 0xEA, 0xFE)
TEXT_MAIN     = RGBColor(0x0F, 0x17, 0x2A)
TEXT_BODY     = RGBColor(0x33, 0x41, 0x55)
TEXT_MUTED    = RGBColor(0x64, 0x74, 0x8B)

ACCENT_BLUE   = RGBColor(0x1D, 0x4E, 0xD8)
ACCENT_CYAN   = RGBColor(0x02, 0x84, 0xC7)
ACCENT_TEAL   = RGBColor(0x0F, 0x76, 0x6E)
ACCENT_AMBER  = RGBColor(0xD9, 0x77, 0x06)
ACCENT_RED    = RGBColor(0xDC, 0x26, 0x26)
GOLD          = RGBColor(0xFA, 0xCC, 0x15)
SKY           = RGBColor(0x38, 0xBD, 0xF8)

PILL_BG       = RGBColor(0xEF, 0xF6, 0xFF)
KPI_BG        = RGBColor(0xF7, 0xFB, 0xFF)

PAIN_BG       = RGBColor(0xFE, 0xF2, 0xF2)
PAIN_BD       = RGBColor(0xFE, 0xCA, 0xCA)
PAIN_TEXT     = RGBColor(0x99, 0x1B, 0x1B)

SOLVE_BG      = RGBColor(0xF0, 0xFD, 0xF4)
SOLVE_BD      = RGBColor(0xBB, 0xF7, 0xD0)
SOLVE_TITLE   = RGBColor(0x16, 0x65, 0x34)

EXP_BG        = RGBColor(0x12, 0x1E, 0x42)
EXP_CARD_BG   = RGBColor(0x1E, 0x2E, 0x5A)
EXP_CARD_BD   = RGBColor(0x3B, 0x5B, 0x99)
EXP_TEXT      = RGBColor(0xE2, 0xE8, 0xF0)
EXP_NOTE      = RGBColor(0x93, 0xC5, 0xFD)


def add_rect(slide, x, y, w, h, fill, line=None, line_pt=0.9, rounded=False, radius=0.08):
    shp_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shp_type, px(x), px(y), px(w), px(h))
    if rounded and len(shp.adjustments) > 0:
        shp.adjustments[0] = radius
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    if line is not None:
        shp.line.color.rgb = line
        shp.line.width = Pt(line_pt)
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def add_text(
    slide, text, x, y, w, h,
    size=10, bold=False, color=TEXT_MAIN,
    align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP,
    line_spacing=1.22, margin_lr=0.04, margin_tb=0.02
):
    tb = slide.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.vertical_anchor = valign
    tf.margin_left = Inches(margin_lr)
    tf.margin_right = Inches(margin_lr)
    tf.margin_top = Inches(margin_tb)
    tf.margin_bottom = Inches(margin_tb)

    for idx, line in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        r = p.add_run()
        r.text = line
        r.font.name = FONT_NAME
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = color
    return tb


def add_rich_text(
    slide, segments, x, y, w, h,
    size=9.4, color=TEXT_BODY, line_spacing=1.28,
    margin_lr=0.04, margin_tb=0.02
):
    tb = slide.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.vertical_anchor = MSO_ANCHOR.TOP
    tf.margin_left = Inches(margin_lr)
    tf.margin_right = Inches(margin_lr)
    tf.margin_top = Inches(margin_tb)
    tf.margin_bottom = Inches(margin_tb)

    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    p.line_spacing = line_spacing
    for txt, is_bold, col in segments:
        r = p.add_run()
        r.text = txt
        r.font.name = FONT_NAME
        r.font.size = Pt(size)
        r.font.bold = is_bold
        r.font.color.rgb = col if col is not None else color
    return tb


def add_pill(slide, text, x, y, w, h, fill, text_color, line=None, size=8.5, radius=0.22):
    shp = add_rect(slide, x, y, w, h, fill, line=line, line_pt=0.8, rounded=True, radius=radius)
    tf = shp.text_frame
    tf.word_wrap = False
    tf.auto_size = MSO_AUTO_SIZE.NONE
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


def add_section_head(slide, x, y, w, num, title, note, dark_bar=False, note_w=210):
    num_bg = GOLD if dark_bar else ACCENT_BLUE
    num_fg = TEXT_MAIN if dark_bar else WHITE
    title_fg = WHITE if dark_bar else TEXT_MAIN
    note_fg = EXP_NOTE if dark_bar else TEXT_MUTED

    add_pill(slide, num, x, y, 28, 20, num_bg, num_fg, size=8.5, radius=0.18)
    add_text(slide, title, x + 34, y - 2, w - note_w - 40, 24, size=11.5, bold=True, color=title_fg, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0)
    add_text(slide, note, x + w - note_w, y - 1, note_w, 22, size=8.8, bold=False, color=note_fg, align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0)


def build_slide():
    prs = Presentation()
    prs.slide_width = px(1280)
    prs.slide_height = px(720)

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_rect(slide, 0, 0, 1280, 720, SLIDE_BG)

    # ==================== TOP HEADER (0..76) ====================
    add_rect(slide, 0, 0, 1280, 73, HEADER_BG)
    add_rect(slide, 0, 73, 1280, 3, HEADER_CYAN)

    add_pill(slide, "全公司项目经验分享", 28, 14, 128, 22, HEADER_TAG_BG, SKY, line=HEADER_TAG_BD, size=8.5, radius=0.45)
    add_text(
        slide,
        "甲丁智能体（Human-Agent）：一线生产管理智能化落地实战",
        164, 10, 820, 30,
        size=17.5, bold=True, color=WHITE, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0
    )
    add_text(
        slide,
        "集团重底座下的子公司敏捷突围 · 紧盯劳动密集型车间人效 · 用极简工具与 AI 赋能一线管理升级",
        28, 43, 910, 22,
        size=9.8, bold=False, color=HEADER_SUB, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0
    )

    add_rect(slide, 1018, 13, 234, 48, META_BG, line=META_BD, line_pt=0.9, rounded=True, radius=0.14)
    tb_meta = slide.shapes.add_textbox(px(1024), px(15), px(222), px(44))
    tf_m = tb_meta.text_frame
    tf_m.word_wrap = True
    tf_m.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf_m.margin_left = tf_m.margin_right = Inches(0.04)
    tf_m.margin_top = tf_m.margin_bottom = Inches(0.01)
    p1 = tf_m.paragraphs[0]
    p1.alignment = PP_ALIGN.RIGHT
    p1.line_spacing = 1.25
    r1a = p1.add_run(); r1a.text = "落地周期："; r1a.font.name = FONT_NAME; r1a.font.size = Pt(8.8); r1a.font.color.rgb = EXP_TEXT
    r1b = p1.add_run(); r1b.text = "3 个月（2026.09–12）"; r1b.font.name = FONT_NAME; r1b.font.size = Pt(9.2); r1b.font.bold = True; r1b.font.color.rgb = GOLD
    p2 = tf_m.add_paragraph()
    p2.alignment = PP_ALIGN.RIGHT
    p2.line_spacing = 1.25
    r2 = p2.add_run(); r2.text = "当前状态：已上线试运行 · 持续推广"; r2.font.name = FONT_NAME; r2.font.size = Pt(8.6); r2.font.color.rgb = EXP_TEXT

    # ==================== ROW 1: GOAL + OUTCOMES (y=90, h=154) ====================
    row1_y = 90
    row1_h = 154

    # Left Panel: 01 项目目标
    add_rect(slide, 24, row1_y, 430, row1_h, WHITE, line=CARD_BORDER, line_pt=1.0, rounded=True, radius=0.06)
    add_section_head(slide, 38, row1_y + 11, 402, "01", "项目目标", "人效优先 + 管理升级")

    add_rich_text(
        slide,
        [
            ("立足", False, TEXT_BODY),
            ("劳动密集型医疗器械制造", True, ACCENT_BLUE),
            ("现状，在不推翻集团系统的前提下，以", False, TEXT_BODY),
            ("赋能班组长、释放一线人效", True, ACCENT_BLUE),
            ("为突破口，将填报、排工、考核、加班线上化与智能化，构建", False, TEXT_BODY),
            ("「班组长 → 经理 → 厂长」", True, ACCENT_BLUE),
            ("三层穿透指挥体系。", False, TEXT_BODY),
        ],
        38, row1_y + 39, 402, 72,
        size=9.3, line_spacing=1.28
    )

    pills = [
        ("释放一线人效", 38, 118),
        ("工具赋能基层管理", 164, 134),
        ("低成本自主架构", 306, 134),
    ]
    for ptxt, px_pos, pw in pills:
        add_pill(slide, ptxt, px_pos, row1_y + 116, pw, 25, PILL_BG, ACCENT_BLUE, line=CARD_BORDER, size=8.5, radius=0.18)

    # Right Panel: 02 项目成果
    add_rect(slide, 468, row1_y, 788, row1_h, WHITE, line=CARD_BORDER, line_pt=1.0, rounded=True, radius=0.06)
    add_section_head(slide, 482, row1_y + 11, 760, "02", "项目成果", "已上线试运行 · 业务真实见效")

    kpis = [
        ("1.5 h/天", "班组长日均提效", "覆盖日常填报、员工考核、加班审批等高频事务", ACCENT_BLUE),
        ("2 事业部", "覆盖 300+ 一线人员", "已上线试运行，验证跨事业部推广可行性", ACCENT_TEAL),
        ("SAP + 盖雅", "核心系统数据贯通", "同步打通 APHR 与钉钉消息，消除手工二次搬运", ACCENT_CYAN),
        ("省数十万元", "开源底座 + 核心自研", "替代商业看板与定制外包，数据 100% 留存内网", ACCENT_AMBER),
    ]
    kpi_gap = 10
    kpi_w = (760 - kpi_gap * 3) / 4.0
    kpi_y = row1_y + 40
    kpi_h = 101
    for i, (val, lbl, sub, col) in enumerate(kpis):
        kx = 482 + i * (kpi_w + kpi_gap)
        add_rect(slide, kx, kpi_y, kpi_w, kpi_h, KPI_BG, line=CARD_BORDER, line_pt=0.9, rounded=True, radius=0.08)
        add_rect(slide, kx + 4, kpi_y, kpi_w - 8, 3.5, col)
        add_text(slide, val, kx + 8, kpi_y + 10, kpi_w - 16, 28, size=16.5, bold=True, color=col, margin_lr=0.02, margin_tb=0)
        add_text(slide, lbl, kx + 8, kpi_y + 40, kpi_w - 16, 20, size=9.5, bold=True, color=TEXT_MAIN, margin_lr=0.02, margin_tb=0)
        add_text(slide, sub, kx + 8, kpi_y + 61, kpi_w - 16, 36, size=8.2, bold=False, color=TEXT_MUTED, line_spacing=1.22, margin_lr=0.02, margin_tb=0)

    # ==================== ROW 2: 5 CHALLENGES & BREAKTHROUGHS (y=257, h=322) ====================
    row2_y = 257
    row2_h = 322
    add_rect(slide, 24, row2_y, 1232, row2_h, WHITE, line=CARD_BORDER, line_pt=1.0, rounded=True, radius=0.04)
    add_section_head(slide, 38, row2_y + 11, 1204, "03", "实战打法：五大结构性难题与破局路径", "直面体制、业务、管理与预算约束 · 走出子公司特色数字化之路", note_w=380)

    battles = [
        (
            "难题 01", "集团重底座约束",
            "沿用微创集团 SAP/盖雅等核心系统，重合规但改不动、响应慢，难贴合子公司多变现场。",
            "双模 IT：守底线 + 轻外挂",
            "不推翻集团主数据与财务底线；前端自研轻量外挂 + 数据适配层解耦，先导入跑通、再通过 API 无缝贯通。"
        ),
        (
            "难题 02", "劳动密集高合规",
            "医疗器械合规严苛，但手工作业多、人力占比高、缺 EAP，既要控红线又要压人工成本。",
            "紧盯“人效”+ 务实分层采集",
            "不盲目追“黑灯工厂”，优先解放占成本大头的人效；现场现有 IoT 能集则集，非 IoT 极简录入，零硬件先闭环。"
        ),
        (
            "难题 03", "基层管理断层",
            "一线提拔的管理者实战强，但现代管理体系与数字化认知不足，难提需求、畏惧复杂系统。",
            "工具载道 · 原型共创赋能",
            "用 AI 极速出高保真原型“以用代调”；把考核标准与合规红线固化进极简大屏，让一线用傻瓜操作做出专业管理。"
        ),
        (
            "难题 04", "预算严控要建构",
            "行业集采与大环境下投入严格受限、团队精简，买不起重型商业 MES，又急需自主架构。",
            "开源底座 + 复用 + AI 杠杆",
            "私有化整合 vLLM/Dify/OCR 开源底座，复用公司 APHR/钉钉中台，叠加 AI 编程提效，小团队省下数十万投入。"
        ),
        (
            "难题 05", "AI 幻觉与零容错",
            "通用大模型不懂车间隐性规则、易产生幻觉，在医疗强合规场景下，业务难信任黑盒决策。",
            "强规则兜底 + 轻 AI 副驾",
            "双证、考勤、加班红线由代码规则 100% 硬锁死；AI 专注派工解释、知识问答与建议，结合现场反馈持续调优。"
        ),
    ]

    b_gap = 11
    b_w = (1204 - b_gap * 4) / 5.0
    b_y = row2_y + 40
    b_h = 269
    for i, (idx_lbl, topic, pain, solve_t, solve_d) in enumerate(battles):
        bx = 38 + i * (b_w + b_gap)
        add_rect(slide, bx, b_y, b_w, b_h, SLIDE_BG, line=CARD_BORDER, line_pt=0.9, rounded=True, radius=0.05)

        add_text(slide, idx_lbl, bx + 8, b_y + 8, 60, 20, size=8.5, bold=True, color=ACCENT_RED, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0)
        add_text(slide, topic, bx + 68, b_y + 8, b_w - 76, 20, size=9.6, bold=True, color=TEXT_MAIN, align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0)

        pain_y = b_y + 34
        pain_h = 88
        add_rect(slide, bx + 8, pain_y, b_w - 16, pain_h, PAIN_BG, line=PAIN_BD, line_pt=0.8, rounded=True, radius=0.07)
        add_text(slide, "结构卡点", bx + 14, pain_y + 5, b_w - 28, 16, size=8.0, bold=True, color=PAIN_TEXT, margin_lr=0.02, margin_tb=0)
        add_text(slide, pain, bx + 14, pain_y + 22, b_w - 28, 62, size=8.4, bold=False, color=PAIN_TEXT, line_spacing=1.24, margin_lr=0.02, margin_tb=0)

        add_text(slide, "▼ 破局打法", bx + 8, pain_y + pain_h + 3, b_w - 16, 17, size=8.3, bold=True, color=ACCENT_TEAL, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin_lr=0, margin_tb=0)

        solve_y = pain_y + pain_h + 22
        solve_h = b_h - (solve_y - b_y) - 8
        add_rect(slide, bx + 8, solve_y, b_w - 16, solve_h, SOLVE_BG, line=SOLVE_BD, line_pt=0.8, rounded=True, radius=0.07)
        add_text(slide, solve_t, bx + 14, solve_y + 7, b_w - 28, 19, size=8.8, bold=True, color=SOLVE_TITLE, margin_lr=0.02, margin_tb=0)
        add_text(slide, solve_d, bx + 14, solve_y + 28, b_w - 28, solve_h - 33, size=8.4, bold=False, color=TEXT_BODY, line_spacing=1.26, margin_lr=0.02, margin_tb=0)

    # ==================== ROW 3: REPLICABLE EXPERIENCE (y=592, h=114) ====================
    row3_y = 592
    row3_h = 114
    add_rect(slide, 24, row3_y, 1232, row3_h, EXP_BG, rounded=True, radius=0.06)
    add_section_head(slide, 38, row3_y + 9, 1204, "04", "可复制经验（集团子公司低成本数智化突围方法论）", "可向各事业部与兄弟子公司直接复制", dark_bar=True)

    exps = [
        ("① 双模解耦，借船出海", "尊重集团核心系统不硬碰硬，用“轻量外挂 + 标准适配层”既守住合规底线，又把敏捷留给一线。"),
        ("② 紧盯人效，务实不炫技", "劳动密集型制造先管好“人”再追全自动，不等 EAP 完美，聚焦高频痛点与减负快速跑出 ROI。"),
        ("③ 工具载道，赋能一线", "不苛求一线先懂管理理论再提需求，用原型共创 + 极简工具把先进管理方法直接落到班组桌面。"),
        ("④ 穷有穷打法，沉淀底座", "预算越紧越要善用开源 AI 与内部中台复用，单车间打穿沉淀自主架构，让小投入撬动大产出。"),
    ]
    e_gap = 10
    e_w = (1204 - e_gap * 3) / 4.0
    e_y = row3_y + 36
    e_h = 68
    for i, (et, ed) in enumerate(exps):
        ex = 38 + i * (e_w + e_gap)
        add_rect(slide, ex, e_y, e_w, e_h, EXP_CARD_BG, line=EXP_CARD_BD, line_pt=0.8, rounded=True, radius=0.08)
        add_text(slide, et, ex + 9, e_y + 6, e_w - 18, 19, size=9.2, bold=True, color=SKY, margin_lr=0.02, margin_tb=0)
        add_text(slide, ed, ex + 9, e_y + 26, e_w - 18, 38, size=8.2, bold=False, color=EXP_TEXT, line_spacing=1.24, margin_lr=0.02, margin_tb=0)

    prs.save(str(OUT_PPTX))
    print(f"Saved: {OUT_PPTX}")


if __name__ == "__main__":
    build_slide()
