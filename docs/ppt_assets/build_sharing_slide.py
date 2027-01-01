from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.enum.shapes import MSO_SHAPE

DOCS_DIR = Path(__file__).resolve().parent.parent
OUT_PPTX = DOCS_DIR / "甲丁智能体_项目分享单页.pptx"

FONT_NAME = "微软雅黑"

# Helper: exact px (1280x720) -> Inches (13.3333 x 7.5)
def px(val: float):
    return Inches(val / 96.0)


# Light Executive Palette (exact match to HTML default)
SLIDE_BG     = RGBColor(0xF8, 0xFA, 0xFC)
HEADER_BG    = RGBColor(0x13, 0x26, 0x52)  # Deep Navy (midpoint of #0f172a -> #1e3a8a)
HEADER_CYAN  = RGBColor(0x00, 0xE5, 0xFF)
HEADER_TAG_BG = RGBColor(0x13, 0x3B, 0x6E)
HEADER_TAG_BD = RGBColor(0x38, 0xBD, 0xF8)
HEADER_SUB   = RGBColor(0xBF, 0xDB, 0xFE)
META_BG      = RGBColor(0x21, 0x37, 0x66)
META_BD      = RGBColor(0x47, 0x63, 0x99)

WHITE        = RGBColor(0xFF, 0xFF, 0xFF)
CARD_BORDER  = RGBColor(0xDB, 0xEA, 0xFE)
TEXT_MAIN    = RGBColor(0x0F, 0x17, 0x2A)
TEXT_BODY    = RGBColor(0x33, 0x41, 0x55)
TEXT_MUTED   = RGBColor(0x64, 0x74, 0x8B)

ACCENT_BLUE  = RGBColor(0x1D, 0x4E, 0xD8)
ACCENT_CYAN  = RGBColor(0x02, 0x84, 0xC7)
ACCENT_TEAL  = RGBColor(0x0F, 0x76, 0x6E)
ACCENT_AMBER = RGBColor(0xD9, 0x77, 0x06)
ACCENT_RED   = RGBColor(0xDC, 0x26, 0x26)
GOLD         = RGBColor(0xFA, 0xCC, 0x15)
SKY          = RGBColor(0x38, 0xBD, 0xF8)

PILL_BG      = RGBColor(0xEF, 0xF6, 0xFF)
KPI_BG       = RGBColor(0xF7, 0xFB, 0xFF)

PAIN_BG      = RGBColor(0xFE, 0xF2, 0xF2)
PAIN_BD      = RGBColor(0xFE, 0xCA, 0xCA)
PAIN_TEXT    = RGBColor(0x99, 0x1B, 0x1B)

SOLVE_BG     = RGBColor(0xF0, 0xFD, 0xF4)
SOLVE_BD     = RGBColor(0xBB, 0xF7, 0xD0)
SOLVE_TITLE  = RGBColor(0x16, 0x65, 0x34)

EXP_BG       = RGBColor(0x12, 0x1E, 0x42)
EXP_CARD_BG  = RGBColor(0x1E, 0x2E, 0x5A)
EXP_CARD_BD  = RGBColor(0x3B, 0x5B, 0x99)
EXP_TEXT     = RGBColor(0xE2, 0xE8, 0xF0)
EXP_NOTE     = RGBColor(0x93, 0xC5, 0xFD)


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
    size=9.8, color=TEXT_BODY, line_spacing=1.32,
    margin_lr=0.04, margin_tb=0.02
):
    """segments: list of (text, bold, color_or_None)"""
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


def add_section_head(slide, x, y, w, num, title, note, dark_bar=False):
    num_bg = GOLD if dark_bar else ACCENT_BLUE
    num_fg = TEXT_MAIN if dark_bar else WHITE
    title_fg = WHITE if dark_bar else TEXT_MAIN
    note_fg = EXP_NOTE if dark_bar else TEXT_MUTED

    add_pill(slide, num, x, y, 28, 20, num_bg, num_fg, size=8.5, radius=0.18)
    add_text(slide, title, x + 34, y - 2, w - 220, 24, size=11.5, bold=True, color=title_fg, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0)
    add_text(slide, note, x + w - 210, y - 1, 210, 22, size=8.8, bold=False, color=note_fg, align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0)


def build_slide():
    prs = Presentation()
    prs.slide_width = px(1280)
    prs.slide_height = px(720)

    slide = prs.slides.add_slide(prs.slide_layouts[6])

    # Full background
    add_rect(slide, 0, 0, 1280, 720, SLIDE_BG)

    # ==================== TOP HEADER (0..76) ====================
    add_rect(slide, 0, 0, 1280, 73, HEADER_BG)
    add_rect(slide, 0, 73, 1280, 3, HEADER_CYAN)

    # Left: Tag + Title + Subtitle
    add_pill(slide, "全公司项目经验分享", 28, 14, 128, 22, HEADER_TAG_BG, SKY, line=HEADER_TAG_BD, size=8.5, radius=0.45)
    add_text(
        slide,
        "甲丁智能体（Human-Agent）：一线生产管理智能化落地实战",
        164, 10, 820, 30,
        size=17.5, bold=True, color=WHITE, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0
    )
    add_text(
        slide,
        "对标标杆工厂 · 扎根现场痛点 · 让班组长日常工作全面线上化与智能化",
        28, 43, 860, 22,
        size=9.8, bold=False, color=HEADER_SUB, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0
    )

    # Right: Meta badge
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

    # Left Panel: 01 项目目标 (x=24, w=430)
    add_rect(slide, 24, row1_y, 430, row1_h, WHITE, line=CARD_BORDER, line_pt=1.0, rounded=True, radius=0.06)
    add_section_head(slide, 38, row1_y + 11, 402, "01", "项目目标", "标杆牵引 + 现场提效")

    add_rich_text(
        slide,
        [
            ("对标联想武汉工厂等行业标杆，聚焦医疗器械车间实际痛点，将", False, TEXT_BODY),
            ("班组长日常填报、排产派工、日评考核、加班合规", True, ACCENT_BLUE),
            ("全面线上化、智能化，并向上打通", False, TEXT_BODY),
            ("「班组长 → 车间经理 → 厂长」", True, ACCENT_BLUE),
            ("三层穿透指挥舱。", False, TEXT_BODY),
        ],
        38, row1_y + 39, 402, 74,
        size=9.5, line_spacing=1.35
    )

    # 3 Pills at bottom of Goal panel
    pills = [
        ("班组长减负提效", 38, 124),
        ("AI 辅助精准派工", 170, 124),
        ("生产/考勤/设备闭环", 302, 138),
    ]
    for ptxt, px_pos, pw in pills:
        add_pill(slide, ptxt, px_pos, row1_y + 116, pw, 25, PILL_BG, ACCENT_BLUE, line=CARD_BORDER, size=8.5, radius=0.18)

    # Right Panel: 02 项目成果 (x=468, w=788)
    add_rect(slide, 468, row1_y, 788, row1_h, WHITE, line=CARD_BORDER, line_pt=1.0, rounded=True, radius=0.06)
    add_section_head(slide, 482, row1_y + 11, 760, "02", "项目成果", "已上线试运行 · 业务真实见效")

    kpis = [
        ("1.5 h/天", "班组长日均提效", "覆盖日常填报、员工考核、加班审批等高频事务", ACCENT_BLUE),
        ("2 事业部", "覆盖 300+ 一线人员", "已上线试运行，验证跨事业部推广可行性", ACCENT_TEAL),
        ("SAP + 盖雅", "核心系统数据贯通", "同步打通 APHR 与钉钉消息，消除手工二次搬运", ACCENT_CYAN),
        ("省数十万元", "开源底座 + 核心自研", "替代商业看板与定制外包，数据 100% 留存内网", ACCENT_AMBER),
    ]
    kpi_gap = 10
    kpi_w = (760 - kpi_gap * 3) / 4.0  # 182.5
    kpi_y = row1_y + 40
    kpi_h = 101
    for i, (val, lbl, sub, col) in enumerate(kpis):
        kx = 482 + i * (kpi_w + kpi_gap)
        add_rect(slide, kx, kpi_y, kpi_w, kpi_h, KPI_BG, line=CARD_BORDER, line_pt=0.9, rounded=True, radius=0.08)
        # Top accent stripe
        add_rect(slide, kx + 4, kpi_y, kpi_w - 8, 3.5, col)
        add_text(slide, val, kx + 8, kpi_y + 10, kpi_w - 16, 28, size=16.5, bold=True, color=col, margin_lr=0.02, margin_tb=0)
        add_text(slide, lbl, kx + 8, kpi_y + 40, kpi_w - 16, 20, size=9.5, bold=True, color=TEXT_MAIN, margin_lr=0.02, margin_tb=0)
        add_text(slide, sub, kx + 8, kpi_y + 61, kpi_w - 16, 36, size=8.2, bold=False, color=TEXT_MUTED, line_spacing=1.22, margin_lr=0.02, margin_tb=0)

    # ==================== ROW 2: 5 CHALLENGES & BREAKTHROUGHS (y=257, h=322) ====================
    row2_y = 257
    row2_h = 322
    add_rect(slide, 24, row2_y, 1232, row2_h, WHITE, line=CARD_BORDER, line_pt=1.0, rounded=True, radius=0.04)
    add_section_head(slide, 38, row2_y + 11, 1204, "03", "实战打法：五大核心难题与攻克路径", "以业务落地为导向 · 拒绝理想化空转")

    battles = [
        (
            "难题 01", "需求变化快",
            "业务方没看到具体界面原型前，很难清晰表达真实诉求。",
            "AI 极速原型 · 以用代调",
            "借助 AI 辅助编码快速出高保真可交互页面，拿真实界面跟一线对需求，边试运行边迭代。"
        ),
        (
            "难题 02", "多系统异构集成",
            "事业部多、标准不一，SAP / MES / 盖雅均无法直取数据，需二开 API。",
            "先导入跑通 · 再接口防腐",
            "先用万能 Excel 导入快速跑通闭环，再逐步二开 API 并建适配层屏蔽各事业部字段差异。"
        ),
        (
            "难题 03", "缺乏 EAP / IoT",
            "暂无 EAP，现场大量设备数据仍为非 IoT 手工记录，数字化门槛高。",
            "能集则集 · 极简减负",
            "现有 IoT 数据优先集成；未联网环节提供批量导入或极简手工快录，把一线负担压到最低。"
        ),
        (
            "难题 04", "AI 能力待调优",
            "大模型直接上生产易产生幻觉，业务规则理解不够贴合车间实操。",
            "强规则兜底 + 持续训练",
            "双证、考勤与加班红线由代码规则硬约束；AI 专注推荐解释与问答，结合现场反馈持续调优。"
        ),
        (
            "难题 05", "项目人手不足",
            "极精简人力同时承担全栈开发、跨系统联调与 AI 私有化部署。",
            "单点打穿 + 底座复用",
            "单车间先行打穿全流程；全面复用开源 AI 底座（vLLM/Dify/OCR）与公司 APHR/钉钉中台。"
        ),
    ]

    b_gap = 11
    b_w = (1204 - b_gap * 4) / 5.0  # 232.0
    b_y = row2_y + 40
    b_h = 269
    for i, (idx_lbl, topic, pain, solve_t, solve_d) in enumerate(battles):
        bx = 38 + i * (b_w + b_gap)
        add_rect(slide, bx, b_y, b_w, b_h, SLIDE_BG, line=CARD_BORDER, line_pt=0.9, rounded=True, radius=0.05)

        # Card header: 难题 0X | Topic
        add_text(slide, idx_lbl, bx + 8, b_y + 8, 62, 20, size=8.5, bold=True, color=ACCENT_RED, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0)
        add_text(slide, topic, bx + 70, b_y + 8, b_w - 78, 20, size=9.8, bold=True, color=TEXT_MAIN, align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0)

        # Pain box
        pain_y = b_y + 34
        pain_h = 84
        add_rect(slide, bx + 8, pain_y, b_w - 16, pain_h, PAIN_BG, line=PAIN_BD, line_pt=0.8, rounded=True, radius=0.07)
        add_text(slide, "现场卡点", bx + 14, pain_y + 6, b_w - 28, 16, size=8.0, bold=True, color=PAIN_TEXT, margin_lr=0.02, margin_tb=0)
        add_text(slide, pain, bx + 14, pain_y + 23, b_w - 28, 56, size=8.6, bold=False, color=PAIN_TEXT, line_spacing=1.28, margin_lr=0.02, margin_tb=0)

        # Arrow divider
        add_text(slide, "▼ 破局打法", bx + 8, pain_y + pain_h + 4, b_w - 16, 18, size=8.3, bold=True, color=ACCENT_TEAL, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin_lr=0, margin_tb=0)

        # Solve box
        solve_y = pain_y + pain_h + 24
        solve_h = b_h - (solve_y - b_y) - 9
        add_rect(slide, bx + 8, solve_y, b_w - 16, solve_h, SOLVE_BG, line=SOLVE_BD, line_pt=0.8, rounded=True, radius=0.07)
        add_text(slide, solve_t, bx + 14, solve_y + 8, b_w - 28, 20, size=9.0, bold=True, color=SOLVE_TITLE, margin_lr=0.02, margin_tb=0)
        add_text(slide, solve_d, bx + 14, solve_y + 30, b_w - 28, solve_h - 36, size=8.6, bold=False, color=TEXT_BODY, line_spacing=1.30, margin_lr=0.02, margin_tb=0)

    # ==================== ROW 3: REPLICABLE EXPERIENCE (y=592, h=114) ====================
    row3_y = 592
    row3_h = 114
    add_rect(slide, 24, row3_y, 1232, row3_h, EXP_BG, rounded=True, radius=0.06)
    add_section_head(slide, 38, row3_y + 9, 1204, "04", "可复制经验（全公司数字化 & AI 项目推广方法论）", "可直接复用到其他车间与业务部门", dark_bar=True)

    exps = [
        ("① 原型驱动，小步快跑", "别在纸面上反复争论需求，用 AI 极速出原型让业务“先看见、先用上”，用真实反馈收敛范围。"),
        ("② 单点打穿，拒绝贪大", "先选 1 个标杆车间跑通端到端闭环，再抽象出适配层向多事业部复制，避免被标准差异拖死。"),
        ("③ 务实推进，不等完美", "不因缺 EAP/接口就停工：先“能集则集、不能则简/导入”跑起来，以减轻一线强度为第一准则。"),
        ("④ 规则+AI，复用提速", "核心红线靠规则控风险、体验提效靠 AI 持续训；沉淀复用开源底座与公司中台，小团队出大成果。"),
    ]
    e_gap = 10
    e_w = (1204 - e_gap * 3) / 4.0  # 293.5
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
