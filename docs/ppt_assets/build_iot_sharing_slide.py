from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.enum.shapes import MSO_SHAPE

DOCS_DIR = Path(__file__).resolve().parent.parent
OUT_PPTX = DOCS_DIR / "设备IoT追溯_项目分享单页.pptx"

FONT_NAME = "微软雅黑"


def px(val: float):
    return Inches(val / 96.0)


# Light Executive Palette (exact match to HTML default & 甲丁智能体 slide)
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
    size=9.5, color=TEXT_BODY, line_spacing=1.34,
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


def add_section_head(slide, x, y, w, num, title, note, dark_bar=False):
    num_bg = GOLD if dark_bar else ACCENT_BLUE
    num_fg = TEXT_MAIN if dark_bar else WHITE
    title_fg = WHITE if dark_bar else TEXT_MAIN
    note_fg = EXP_NOTE if dark_bar else TEXT_MUTED

    add_pill(slide, num, x, y, 28, 20, num_bg, num_fg, size=8.5, radius=0.18)
    add_text(slide, title, x + 34, y - 2, w - 240, 24, size=11.5, bold=True, color=title_fg, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0)
    add_text(slide, note, x + w - 230, y - 1, 230, 22, size=8.8, bold=False, color=note_fg, align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0)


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
        "设备 IoT 工艺参数采集与质量追溯落地实战",
        164, 10, 820, 30,
        size=17.5, bold=True, color=WHITE, valign=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0
    )
    add_text(
        slide,
        "面向医疗器械严苛合规 · 打通设备自动数采到批次精准追溯闭环 · 告别人工抄录与黑盒生产",
        28, 43, 880, 22,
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
    r1a = p1.add_run(); r1a.text = "落地策略："; r1a.font.name = FONT_NAME; r1a.font.size = Pt(8.8); r1a.font.color.rgb = EXP_TEXT
    r1b = p1.add_run(); r1b.text = "分级改造 · 试点先行"; r1b.font.name = FONT_NAME; r1b.font.size = Pt(9.2); r1b.font.bold = True; r1b.font.color.rgb = GOLD
    p2 = tf_m.add_paragraph()
    p2.alignment = PP_ALIGN.RIGHT
    p2.line_spacing = 1.25
    r2 = p2.add_run(); r2.text = "当前状态：已上线运行 · 持续扩面推广"; r2.font.name = FONT_NAME; r2.font.size = Pt(8.6); r2.font.color.rgb = EXP_TEXT

    # ==================== ROW 1: GOAL + OUTCOMES (y=90, h=154) ====================
    row1_y = 90
    row1_h = 154

    # Left Panel: 01 项目目标
    add_rect(slide, 24, row1_y, 430, row1_h, WHITE, line=CARD_BORDER, line_pt=1.0, rounded=True, radius=0.06)
    add_section_head(slide, 38, row1_y + 11, 402, "01", "项目目标", "合规驱动 + 质量闭环")

    add_rich_text(
        slide,
        [
            ("围绕医疗器械 GMP 追溯要求，解决设备参数“靠手抄、易错漏”痛点，建设", False, TEXT_BODY),
            ("设备 IoT 关键工艺参数自动采集与批次绑定体系", True, ACCENT_BLUE),
            ("，将温压、时间、转速等核心数据", False, TEXT_BODY),
            ("实时入库防篡改", True, ACCENT_BLUE),
            ("，实现全链路质量追溯。", False, TEXT_BODY),
        ],
        38, row1_y + 39, 402, 72,
        size=9.4, line_spacing=1.28
    )

    pills = [
        ("工艺参数自动直采", 38, 126),
        ("批次/条码精准绑定", 171, 134),
        ("防篡改合规审计", 312, 128),
    ]
    for ptxt, px_pos, pw in pills:
        add_pill(slide, ptxt, px_pos, row1_y + 116, pw, 25, PILL_BG, ACCENT_BLUE, line=CARD_BORDER, size=8.5, radius=0.18)

    # Right Panel: 02 项目成果
    add_rect(slide, 468, row1_y, 788, row1_h, WHITE, line=CARD_BORDER, line_pt=1.0, rounded=True, radius=0.06)
    add_section_head(slide, 482, row1_y + 11, 760, "02", "项目成果", "已上线运行 · 关键指标可按实际微调")

    kpis = [
        ("天级→分钟级", "质量追溯响应提速", "输入批次/条码一键调取完整工艺曲线与设备日志", ACCENT_BLUE),
        ("100% 留痕", "关键工艺参数自动入库", "取代人工纸质抄录，杜绝漏填、错填与事后补填", ACCENT_TEAL),
        ("省 80%+ 成本", "老旧设备低成本联网", "边缘网关+外挂传感器软硬解耦，免高昂整机置换", ACCENT_CYAN),
        ("0 纸质涂改", "满足 GMP / 审计要求", "原始数采不可篡改+审计追踪，从容应对飞行检查", ACCENT_AMBER),
    ]
    kpi_gap = 10
    kpi_w = (760 - kpi_gap * 3) / 4.0
    kpi_y = row1_y + 40
    kpi_h = 101
    for i, (val, lbl, sub, col) in enumerate(kpis):
        kx = 482 + i * (kpi_w + kpi_gap)
        add_rect(slide, kx, kpi_y, kpi_w, kpi_h, KPI_BG, line=CARD_BORDER, line_pt=0.9, rounded=True, radius=0.08)
        add_rect(slide, kx + 4, kpi_y, kpi_w - 8, 3.5, col)
        add_text(slide, val, kx + 8, kpi_y + 10, kpi_w - 16, 28, size=15.5, bold=True, color=col, margin_lr=0.02, margin_tb=0)
        add_text(slide, lbl, kx + 8, kpi_y + 40, kpi_w - 16, 20, size=9.5, bold=True, color=TEXT_MAIN, margin_lr=0.02, margin_tb=0)
        add_text(slide, sub, kx + 8, kpi_y + 61, kpi_w - 16, 36, size=8.2, bold=False, color=TEXT_MUTED, line_spacing=1.22, margin_lr=0.02, margin_tb=0)

    # ==================== ROW 2: 5 CHALLENGES & BREAKTHROUGHS (y=257, h=322) ====================
    row2_y = 257
    row2_h = 322
    add_rect(slide, 24, row2_y, 1232, row2_h, WHITE, line=CARD_BORDER, line_pt=1.0, rounded=True, radius=0.04)
    add_section_head(slide, 38, row2_y + 11, 1204, "03", "实战打法：五大核心难题与攻克路径", "软硬解耦 · 兼顾合规与一线减负")

    battles = [
        (
            "难题 01", "老旧/异构接入难",
            "新旧多品牌设备混杂，协议私有封闭，部分老设备甚至无网口。",
            "ABC 分级改造 + 边缘网关",
            "新设备直连 OPC UA，私有协议靠网关转译，无口“哑设备”外挂电流/温压传感器低成本上云。"
        ),
        (
            "难题 02", "参数批次绑定难",
            "设备产出连续时序流数据，难与离散产品批次在时间轴精准对齐。",
            "扫码触发 + 事件上下文绑定",
            "扫码关联工单与条码，捕获设备 Start/Step/End 事件，自动截取对应时段工艺曲线入档。"
        ),
        (
            "难题 03", "合规防篡改压力",
            "医疗器械 GMP / Part 11 严禁涂改与补填，手工记录审计风险高。",
            "自动直采 + 审计追踪留痕",
            "原始参数由边缘端直写不可变日志，彻底去人工干预；工艺限值变更须经权限审批留痕。"
        ),
        (
            "难题 04", "跨系统数据孤岛",
            "IoT 数采与 SAP、MES、甲丁智能体割裂，数据难自动流转复用。",
            "统一 API + 标准化中台集成",
            "边缘层屏蔽底层协议差异，通过标准 REST / OPC UA 接口对接 SAP/MES/甲丁，一源多用。"
        ),
        (
            "难题 05", "拦截与效率平衡",
            "报警过严频繁停线拉低 OEE，过松则易漏过批量质量不良品。",
            "分级预警 + 红线边缘联锁",
            "轻微偏离推送看板/钉钉预警，核心工艺超限由边缘端毫秒级拦截防呆，兼顾质量与效率。"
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
        pain_h = 84
        add_rect(slide, bx + 8, pain_y, b_w - 16, pain_h, PAIN_BG, line=PAIN_BD, line_pt=0.8, rounded=True, radius=0.07)
        add_text(slide, "现场卡点", bx + 14, pain_y + 6, b_w - 28, 16, size=8.0, bold=True, color=PAIN_TEXT, margin_lr=0.02, margin_tb=0)
        add_text(slide, pain, bx + 14, pain_y + 23, b_w - 28, 56, size=8.6, bold=False, color=PAIN_TEXT, line_spacing=1.28, margin_lr=0.02, margin_tb=0)

        add_text(slide, "▼ 破局打法", bx + 8, pain_y + pain_h + 4, b_w - 16, 18, size=8.3, bold=True, color=ACCENT_TEAL, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin_lr=0, margin_tb=0)

        solve_y = pain_y + pain_h + 24
        solve_h = b_h - (solve_y - b_y) - 9
        add_rect(slide, bx + 8, solve_y, b_w - 16, solve_h, SOLVE_BG, line=SOLVE_BD, line_pt=0.8, rounded=True, radius=0.07)
        add_text(slide, solve_t, bx + 14, solve_y + 8, b_w - 28, 20, size=8.9, bold=True, color=SOLVE_TITLE, margin_lr=0.02, margin_tb=0)
        add_text(slide, solve_d, bx + 14, solve_y + 30, b_w - 28, solve_h - 36, size=8.6, bold=False, color=TEXT_BODY, line_spacing=1.30, margin_lr=0.02, margin_tb=0)

    # ==================== ROW 3: REPLICABLE EXPERIENCE (y=592, h=114) ====================
    row3_y = 592
    row3_h = 114
    add_rect(slide, 24, row3_y, 1232, row3_h, EXP_BG, rounded=True, radius=0.06)
    add_section_head(slide, 38, row3_y + 9, 1204, "04", "可复制经验（全公司设备数字化 & IoT 追溯推广方法论）", "可直接复用到其他车间与关键产线", dark_bar=True)

    exps = [
        ("① 分级改造，低本高效", "不搞一刀切换新设备：按设备新旧实施“直连 / 网关 / 外挂传感”分级方案，用最低成本打通数采。"),
        ("② 协议统一，防腐解耦", "边缘层统一收口为 OPC UA 与标准 API，屏蔽多品牌协议差异，让 SAP / MES / 甲丁无缝复用数据。"),
        ("③ 扫码绑定，无感留痕", "把数据关联融入一线扫码开工动作，不额外增加填报负担，自动沉淀防篡改电子批记录。"),
        ("④ 试点打穿，闭环驱动", "从关键瓶颈工艺单线试点跑通，不止步于“看数据”，更做到“分级预警 + 红线防呆”真提质。"),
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
