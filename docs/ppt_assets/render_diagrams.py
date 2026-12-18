import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parent
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"


def fnt(size: int, bold: bool = False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


def draw_round_box(draw, xy, radius, fill, outline, width=3):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def draw_routed_arrow(draw, p1, p2, color, width=3, label=None, t_pos=0.5, dy=0, label_collect=None):
    x1, y1 = p1
    x2, y2 = p2
    elbow_x = x1 + (x2 - x1) * t_pos
    pts = [(x1, y1), (elbow_x, y1), (elbow_x, y2), (x2, y2)]
    draw.line(pts, fill=color, width=width)
    head_len = 14
    draw.polygon(
        [(x2, y2), (x2 - head_len, y2 - 7), (x2 - head_len, y2 + 7)],
        fill=color,
    )
    if label:
        lx = elbow_x
        ly = (y1 + y2) / 2 + dy
        if label_collect is not None:
            label_collect.append((lx, ly, label, color))


def draw_label_pills(draw, labels):
    font = fnt(17, True)
    for lx, ly, label, color in labels:
        tb = draw.textbbox((0, 0), label, font=font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        px, py = 8, 4
        draw.rounded_rectangle(
            [lx - tw / 2 - px, ly - th / 2 - py, lx + tw / 2 + px, ly + th / 2 + py],
            radius=7,
            fill=(7, 22, 54, 248),
            outline=color,
            width=2,
        )
        draw.text((lx - tw / 2, ly - th / 2 - 2), label, font=font, fill=(240, 249, 255))


def draw_node(draw, x, y, w, h, title, subtitle, badge_text, badge_color, border_color=(0, 212, 255), fill=(11, 34, 80)):
    draw_round_box(draw, [x, y, x + w, y + h], 14, fill=fill, outline=border_color, width=3)
    draw.rounded_rectangle([x + 2, y + 2, x + w - 2, y + 10], radius=4, fill=border_color)
    bf = fnt(17, True)
    bb = draw.textbbox((0, 0), badge_text, font=bf)
    bw = bb[2] - bb[0] + 16
    bx = x + w - bw - 12
    by = y + 16
    draw.rounded_rectangle([bx, by, bx + bw, by + 28], radius=7, fill=badge_color)
    draw.text((bx + 8, by + 3), badge_text, font=bf, fill=(6, 21, 57))
    draw.text((x + 16, y + 18), title, font=fnt(23, True), fill=(255, 255, 255))
    sy = y + 54
    for line in subtitle.split("\n"):
        draw.text((x + 16, sy), line, font=fnt(18, False), fill=(186, 230, 253))
        sy += 25


def render_system_relations():
    W, H = 2400, 1260
    img = Image.new("RGBA", (W, H), (7, 20, 46, 255))
    draw = ImageDraw.Draw(img)

    for gx in range(0, W, 80):
        draw.line([(gx, 0), (gx, H)], fill=(16, 46, 98, 85), width=1)
    for gy in range(0, H, 80):
        draw.line([(0, gy), (W, gy)], fill=(16, 46, 98, 85), width=1)

    CYAN = (0, 240, 255)
    GREEN = (74, 222, 128)
    GOLD = (250, 204, 21)
    BLUE = (96, 165, 250)
    ORANGE = (251, 146, 60)

    # Wider corridors: Left [40..570], Gap1 [570..770] (200px), Mid [770..1410], Gap2 [1410..1710] (300px), Right [1710..2360]
    zones = [
        (40, 28, 530, 1200, "基础底座层 (开源整合 + 私有部署)", (56, 189, 248), (8, 25, 60, 180)),
        (770, 28, 640, 1200, "架构中台与数据枢纽层 (完全自研)", GOLD, (10, 30, 68, 190)),
        (1710, 28, 650, 1200, "业务应用与智能终端层 (完全自研)", GREEN, (8, 28, 62, 180)),
    ]
    for zx, zy, zw, zh, ztitle, zcol, zfill in zones:
        draw.rounded_rectangle([zx, zy, zx + zw, zy + zh], radius=18, fill=zfill, outline=zcol, width=2)
        draw.text((zx + 22, zy + 16), ztitle, font=fnt(23, True), fill=zcol)

    # Left Column (x=65, w=480)
    draw_node(draw, 65, 90, 480, 145, "CASDoor SSO 统一认证", "AD 域账号 + 手机号双向同步\n全系应用免密单点登录中心", "开源整合", GREEN, border_color=CYAN)
    draw_node(draw, 65, 275, 480, 150, "vLLM 私有大模型集群", "10.11.68.243:8001 (Qwen2.5-14B)\n10.11.68.243:8002 (Gemma4-31B)", "开源整合", GREEN, border_color=CYAN)
    draw_node(draw, 65, 465, 480, 150, "PaddleOCR 离线识图引擎", "10.11.100.238:8081/ocr\n发票 / 健康证 / 身份证 / SOP PDF", "开源整合", GREEN, border_color=CYAN)
    draw_node(draw, 65, 655, 480, 150, "Dify RAG + MinIO 底座", "10.11.100.155:8082 + 对象存储\n切片向量化 / 10万级图文检索", "开源+自建", GREEN, border_color=CYAN)
    draw_node(draw, 65, 845, 480, 150, "MySQL + Redis 数据集群", "10.11.100.202:3306 主从业务库\nSAP / 盖雅工时 / 钉钉 ods 汇聚", "开源底座", BLUE, border_color=BLUE)
    draw_node(draw, 65, 1035, 480, 140, "Obsidian + AI Space 同步", "研发规范 / 踩坑记忆 / IT架构文档\n企业知识资产自动化沉淀", "开源+自研", GREEN, border_color=BLUE)

    # Middle Column (x=795, w=590)
    draw_node(draw, 795, 105, 590, 215, "APHR 人力与主数据中心 (8092)", "全集团人员数字档案 · 组织架构 · 技能矩阵\n360°与一线月考评 · 补贴审批 · 盖雅考勤同步", "完全自研", GOLD, border_color=GOLD, fill=(18, 42, 88))
    draw_node(draw, 795, 385, 590, 205, "钉钉统一消息与审批中台 (8089)", "工号→UserID 解析 · 工作通知毫秒触达\nOA 审批实例同步 · 节点超期多级催办预警", "完全自研", GOLD, border_color=GOLD, fill=(18, 42, 88))
    draw_node(draw, 795, 655, 590, 215, "企业知识与智能体中台 (RAG)", "按工号隔离个人 AI 对话 + 共享知识沉淀\nDify/OCR/MinIO 统一接入与四级权限路由", "完全自研", GOLD, border_color=GOLD, fill=(18, 42, 88))
    draw_node(draw, 795, 935, 590, 215, "认证网关与数据调度枢纽", "CASDoor OAuth2 统一鉴权 · APHR 数据下发\nAPScheduler 定时增量同步 + 审计日志", "完全自研", GOLD, border_color=GOLD, fill=(18, 42, 88))

    # Right Column (x=1735, w=600)
    draw_node(draw, 1735, 90, 600, 195, "数字员工 + 甲丁智能体 (Human-Agent)", "班组长/经理/厂长三层驾驶舱 · 4象限AI指南\n非IoT设备点检 · 智能派工 · 生产/加班报表", "完全自研", CYAN, border_color=GREEN)
    draw_node(draw, 1735, 320, 600, 185, "AP SRM 采购与供应商协同平台", "淘宝代采 · 订单验收 · 对账开票 · 付款闭环\n供应商独立门户 · 16菜单RBAC + 数据隔离", "完全自研", CYAN, border_color=GREEN)
    draw_node(draw, 1735, 540, 600, 175, "健康证智能合规管理系统", "健康证到期预警 · OCR 自动识别审核\n钉钉 + 邮件双通道自动催办", "完全自研", CYAN, border_color=GREEN)
    draw_node(draw, 1735, 750, 600, 175, "园区多方协同访客系统", "扫码免密预约 · 电子NDA签署 · 员工审批\n门岗 OCR 核验放行 · 超时滞留递进上报", "完全自研", CYAN, border_color=GREEN)
    draw_node(draw, 1735, 960, 600, 200, "市场情报 + 智析Agent + 资产协同", "医药/器械情报自动抓取 · 10分类AI研报推送\n统一AI入口(智析Agent) · ITAM资产协同纲领", "完全自研", CYAN, border_color=GREEN)

    labels = []
    # Gap 1 Arrows (545 -> 795): clean orthogonal staggered elbows
    draw_routed_arrow(draw, (545, 160), (795, 170), CYAN, 4, "SSO单点鉴权", t_pos=0.45, dy=-28, label_collect=labels)
    draw_routed_arrow(draw, (545, 205), (795, 995), CYAN, 3, "OAuth2令牌", t_pos=0.28, dy=20, label_collect=labels)
    draw_routed_arrow(draw, (545, 350), (795, 725), CYAN, 4, "14B/31B推理", t_pos=0.52, dy=-120, label_collect=labels)
    draw_routed_arrow(draw, (545, 540), (795, 765), CYAN, 4, "OCR图文提取", t_pos=0.72, dy=-30, label_collect=labels)
    draw_routed_arrow(draw, (545, 730), (795, 795), GREEN, 4, "向量+对象存储", t_pos=0.46, dy=30, label_collect=labels)
    draw_routed_arrow(draw, (545, 910), (795, 250), BLUE, 3, "ods主数据同步", t_pos=0.78, dy=-40, label_collect=labels)
    draw_routed_arrow(draw, (545, 945), (795, 1055), BLUE, 4, "业务库落盘", t_pos=0.35, dy=45, label_collect=labels)
    draw_routed_arrow(draw, (545, 1105), (795, 845), GREEN, 3, "规范记忆入库", t_pos=0.62, dy=20, label_collect=labels)

    # Gap 2 Arrows (1385 -> 1735, 350px wide corridor — zero overlap!)
    draw_routed_arrow(draw, (1385, 150), (1735, 145), GOLD, 5, "人员/技能/考勤主数据", t_pos=0.45, dy=-28, label_collect=labels)
    draw_routed_arrow(draw, (1385, 210), (1735, 370), GOLD, 4, "组织/部门/审批链", t_pos=0.22, dy=-10, label_collect=labels)
    draw_routed_arrow(draw, (1385, 255), (1735, 595), GOLD, 3, "全员花名册联动", t_pos=0.32, dy=55, label_collect=labels)
    draw_routed_arrow(draw, (1385, 290), (1735, 800), GOLD, 3, "受访员工校验", t_pos=0.20, dy=110, label_collect=labels)

    draw_routed_arrow(draw, (1385, 430), (1735, 200), ORANGE, 4, "派工/异常钉钉直达", t_pos=0.66, dy=-55, label_collect=labels)
    draw_routed_arrow(draw, (1385, 470), (1735, 430), ORANGE, 4, "采购审批催办", t_pos=0.58, dy=-25, label_collect=labels)
    draw_routed_arrow(draw, (1385, 510), (1735, 645), ORANGE, 4, "证照到期催办", t_pos=0.60, dy=20, label_collect=labels)
    draw_routed_arrow(draw, (1385, 550), (1735, 850), ORANGE, 4, "访客超时递增告警", t_pos=0.48, dy=65, label_collect=labels)

    draw_routed_arrow(draw, (1385, 720), (1735, 250), CYAN, 4, "AI问答/RAG知识", t_pos=0.76, dy=-125, label_collect=labels)
    draw_routed_arrow(draw, (1385, 760), (1735, 475), CYAN, 4, "发票OCR解析", t_pos=0.82, dy=-80, label_collect=labels)
    draw_routed_arrow(draw, (1385, 805), (1735, 1020), CYAN, 4, "AI研报/智析对话", t_pos=0.45, dy=20, label_collect=labels)

    draw_routed_arrow(draw, (1385, 1040), (1735, 1110), BLUE, 3, "统一SSO+定时调度", t_pos=0.62, dy=28, label_collect=labels)

    draw_label_pills(draw, labels)

    out_path = OUT_DIR / "system_relations.png"
    img.convert("RGB").save(out_path, quality=95)
    print("Saved:", out_path, img.size)


if __name__ == "__main__":
    render_system_relations()
