import http.server
import io
import os
import socketserver
import threading
from pathlib import Path
from typing import List, Tuple

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

OUT_DIR = Path(__file__).resolve().parent
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"

TARGET_W, TARGET_H = 960, 540


def fnt(size: int, bold: bool = False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


def contain_on_dark_bg(im: Image.Image, w: int = TARGET_W, h: int = TARGET_H) -> Image.Image:
    canvas = Image.new("RGB", (w, h), (7, 20, 46))
    im_rgb = im.convert("RGB")
    ratio = min(w / im_rgb.width, (h - 52) / im_rgb.height)
    nw = max(1, int(im_rgb.width * ratio))
    nh = max(1, int(im_rgb.height * ratio))
    resized = im_rgb.resize((nw, nh), Image.Resampling.LANCZOS)
    ox = (w - nw) // 2
    oy = (h - 52 - nh) // 2
    canvas.paste(resized, (ox, oy))
    return canvas


def side_by_side(im1: Image.Image, im2: Image.Image, w: int = TARGET_W, h: int = TARGET_H) -> Image.Image:
    canvas = Image.new("RGB", (w, h), (7, 20, 46))
    half_w = w // 2 - 12
    avail_h = h - 62
    for idx, im in enumerate((im1.convert("RGB"), im2.convert("RGB"))):
        r = min(half_w / im.width, avail_h / im.height)
        nw, nh = max(1, int(im.width * r)), max(1, int(im.height * r))
        rs = im.resize((nw, nh), Image.Resampling.LANCZOS)
        ox = (8 if idx == 0 else w // 2 + 4) + (half_w - nw) // 2
        oy = 6 + (avail_h - nh) // 2
        canvas.paste(rs, (ox, oy))
    return canvas


def annotate_frame(base_img: Image.Image, badge: str, caption: str, progress: float) -> Image.Image:
    frame = contain_on_dark_bg(base_img).convert("RGBA")
    draw = ImageDraw.Draw(frame)

    bar_h = 52
    bar_y = TARGET_H - bar_h
    draw.rectangle([0, bar_y, TARGET_W, TARGET_H], fill=(5, 16, 40, 240))
    draw.line([(0, bar_y), (TARGET_W, bar_y)], fill=(0, 240, 255, 255), width=2)

    bf = fnt(14, True)
    bb = draw.textbbox((0, 0), badge, font=bf)
    bw = bb[2] - bb[0] + 20
    bx, by = 14, bar_y + 11
    draw.rounded_rectangle([bx, by, bx + bw, by + 28], radius=6, fill=(0, 212, 255, 255))
    draw.text((bx + 10, by + 4), badge, font=bf, fill=(6, 21, 57, 255))

    cf = fnt(16, True)
    draw.text((bx + bw + 14, bar_y + 13), caption, font=cf, fill=(241, 245, 249, 255))

    pw = int(TARGET_W * max(0.05, min(1.0, progress)))
    draw.rectangle([0, TARGET_H - 4, TARGET_W, TARGET_H], fill=(15, 42, 88, 255))
    draw.rectangle([0, TARGET_H - 4, pw, TARGET_H], fill=(0, 240, 255, 255))

    return frame.convert("RGB")


def build_gif(scenes: List[Tuple[Image.Image, str, str, int]], out_path: Path) -> dict:
    n = len(scenes)
    frames: List[Image.Image] = []
    durations: List[int] = []
    for i, (im, badge, cap, hold_ms) in enumerate(scenes):
        frames.append(annotate_frame(im, badge, cap, (i + 1) / n))
        durations.append(hold_ms)

    total_ms = sum(durations)
    assert 15000 <= total_ms <= 44000, f"GIF duration out of range: {total_ms}ms"

    pal_frames = [f.quantize(colors=128, method=Image.Quantize.FASTOCTREE) for f in frames]
    pal_frames[0].save(
        out_path,
        save_all=True,
        append_images=pal_frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"GIF SAVED: {out_path.name} | scenes={n} | frames={len(pal_frames)} | duration={total_ms/1000:.2f}s | size={size_mb:.2f}MB")
    return {"path": str(out_path), "duration_s": round(total_ms / 1000, 2), "size_mb": round(size_mb, 2), "frames": len(pal_frames)}


def shot_pil(page, wait_ms=1100) -> Image.Image:
    page.wait_for_timeout(wait_ms)
    raw = page.screenshot(type="png")
    return Image.open(io.BytesIO(raw))


def login_human_agent(page, username: str, password: str):
    page.goto("http://127.0.0.1:8101/login", wait_until="networkidle", timeout=20000)
    page.wait_for_timeout(500)
    inputs = page.locator("input")
    if inputs.count() >= 2:
        inputs.nth(0).fill(username)
        inputs.nth(1).fill(password)
        page.locator("button:has-text('登录')").first.click()
        page.wait_for_timeout(1800)


def record_human_agent(browser):
    print("Recording GIF 01: Human-Agent...")
    ctx = browser.new_context(viewport={"width": 1280, "height": 720})
    page = ctx.new_page()
    scenes = []

    login_human_agent(page, "404201195", "Accu@1126")
    page.goto("http://127.0.0.1:8101/dashboard", wait_until="networkidle", timeout=20000)
    scenes.append((shot_pil(page, 1400), "01/08 班组长作战台", "班组长全景视窗：4象限AI指南 + 非IoT点检 + 制程不良TOP10", 4500))

    # Open AI Copilot and ask a real question
    ai_btn = page.locator("text=AI精准问答").first
    if ai_btn.count() > 0:
        ai_btn.click()
        page.wait_for_timeout(900)
        ta = page.locator(".cyber-copilot-dialog textarea").first
        if ta.count() > 0:
            ta.fill("ZB01关键岗有哪些双证要求？")
            page.locator(".cyber-copilot-dialog .send-btn").click()
            page.wait_for_timeout(4500)
        scenes.append((shot_pil(page, 600), "02/08 甲丁AI问答", "个人对话工号强隔离 + vLLM 14B 大模型结合知识库精准解答", 4500))
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

    # Switch to Workshop Manager & Plant Director via role switcher
    user_pill = page.locator(".user-pill").first
    if user_pill.count() > 0:
        user_pill.click()
        page.wait_for_timeout(400)
        mgr = page.locator("text=切换测试: 车间经理").first
        if mgr.count() > 0:
            mgr.click()
            scenes.append((shot_pil(page, 1600), "03/08 车间经理视窗", "跨班组赛马对比 + 产线负载预警 + 跨组调配统筹决策", 4200))

        page.locator(".user-pill").first.click()
        page.wait_for_timeout(400)
        pdir = page.locator("text=切换测试: 厂长").first
        if pdir.count() > 0:
            pdir.click()
            scenes.append((shot_pil(page, 1600), "04/08 厂长经营大脑", "五大车间产能良率大盘 + 全域系统互联中台状态监控", 4200))

        page.locator(".user-pill").first.click()
        page.wait_for_timeout(400)
        tl = page.locator("text=切换测试: 班组长").first
        if tl.count() > 0:
            tl.click()
            page.wait_for_timeout(900)

    page.goto("http://127.0.0.1:8101/dispatch", wait_until="networkidle", timeout=15000)
    scenes.append((shot_pil(page, 1200), "05/08 智能派工台", "联动APHR技能双证+考勤考评，AI秒级匹配最优人选一键派发", 4200))

    page.goto("http://127.0.0.1:8101/report/production", wait_until="networkidle", timeout=15000)
    scenes.append((shot_pil(page, 1200), "06/08 生产与良率报表", "实时聚合SAP报工，自动计算计划达成率与直通良率(FPY)", 3800))

    page.goto("http://127.0.0.1:8101/dashboard", wait_until="networkidle", timeout=15000)
    maint = page.locator("text=人工数据维护").first
    if maint.count() > 0:
        maint.click()
        scenes.append((shot_pil(page, 1000), "07/08 非IoT人工维护", "低成本打通未全量联网设备点检、不良登记与告警走马灯", 4000))
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)

    page.goto("http://127.0.0.1:8101/knowledge", wait_until="networkidle", timeout=15000)
    scenes.append((shot_pil(page, 1300), "08/08 企业知识库", "五大分类归档 + 图片OCR提取 + 个人AI对话隐私强隔离", 4500))

    ctx.close()
    return build_gif(scenes, OUT_DIR / "gif_01_human_agent.gif")


def record_aphr(browser):
    print("Recording GIF 02: APHR...")
    ctx = browser.new_context(viewport={"width": 1280, "height": 720})
    page = ctx.new_page()
    scenes = []

    page.goto("http://127.0.0.1:8092/login", wait_until="networkidle", timeout=20000)
    scenes.append((shot_pil(page, 1100), "01/06 APHR 门户登录", "支持本地自适应加密校验与公司域账号 CASDoor 单点登录", 3800))

    inputs = page.locator("input")
    if inputs.count() >= 2:
        inputs.nth(0).fill("admin")
        inputs.nth(1).fill("admin123")
        page.locator("button:has-text('登录')").first.click()
        page.wait_for_timeout(2200)

    routes = [
        ("dashboard", "02/06 人力运营驾驶舱", "实时汇聚集团各部门在岗人力、组织规模与考评补贴总体态势", 4500),
        ("hr/employees", "03/06 员工数字档案", "全集团唯一人员主数据底座 + 无代码自定义扩展字段(M02)", 4500),
        ("hr/attendance", "04/06 盖雅工时同步", "自动对接 Gaia Workforce，精准核算工时与异常打卡点位", 4500),
        ("perf/360", "05/06 360°与一线考评", "替代传统线下 Excel 考核表，全流程线上评分与基数维护", 4500),
        ("settings/tasks", "06/06 定时调度枢纽", "APScheduler 增量拉取全员档案，向 SRM / 甲丁 / 健康证赋能", 4500),
    ]
    for rt, badge, cap, hold in routes:
        page.goto(f"http://127.0.0.1:8092/{rt}", wait_until="networkidle", timeout=15000)
        scenes.append((shot_pil(page, 1300), badge, cap, hold))

    ctx.close()
    return build_gif(scenes, OUT_DIR / "gif_02_aphr.gif")


def record_srm(browser):
    print("Recording GIF 03: AP SRM...")
    ctx = browser.new_context(viewport={"width": 1280, "height": 720})
    page = ctx.new_page()
    scenes = []

    page.goto("http://127.0.0.1:8093/login", wait_until="networkidle", timeout=20000)
    scenes.append((shot_pil(page, 1100), "01/07 SRM 采购门户", "浙江脉通一体化采购与供应商协同管理平台", 3600))

    inputs = page.locator("input")
    if inputs.count() >= 2:
        inputs.nth(0).fill("admin")
        inputs.nth(1).fill("admin123")
        page.locator("button:has-text('登录')").first.click()
        page.wait_for_timeout(2200)

    routes = [
        ("dashboard", "02/07 采购经营看板", "全流程采购节点透明管控，审批与履约状态实时可视", 4000),
        ("purchase/taobao", "03/07 淘宝代采与申请", "整合常规采购与淘宝零星代采，减少跨平台手工录入", 3800),
        ("purchase/order", "04/07 订单执行跟踪", "连接 SAP / 供应商协同确认，交期变更与到货状态实时追踪", 3800),
        ("finance/invoice", "05/07 OCR智能验票", "对接 10.11.100.238 PaddleOCR，自动识别发票代码金额防错", 4200),
        ("finance/reconciliation", "06/07 业财对账付款", "收货验收→财务对账→开票付款闭环，大幅缩短结算周期", 3800),
    ]
    for rt, badge, cap, hold in routes:
        page.goto(f"http://127.0.0.1:8093/{rt}", wait_until="networkidle", timeout=15000)
        scenes.append((shot_pil(page, 1300), badge, cap, hold))

    page.goto("http://127.0.0.1:8093/supplier-login", wait_until="networkidle", timeout=15000)
    scenes.append((shot_pil(page, 1000), "07/07 供应商协同端", "外部供应商独立门户，在线确认订单与提交送货开票单据", 3800))

    ctx.close()
    return build_gif(scenes, OUT_DIR / "gif_03_srm.gif")


def start_static_server(directory: str, port: int):
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=directory, **kwargs)

        def translate_path(self, path):
            res = super().translate_path(path)
            if not os.path.exists(res) and "." not in os.path.basename(path):
                return os.path.join(directory, "index.html")
            return res

        def log_message(self, format, *args):
            pass

    httpd = socketserver.TCPServer(("127.0.0.1", port), QuietHandler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd


def record_compliance_visitor(browser):
    print("Recording GIF 04: Health-Cert + Visitor-System...")
    ctx = browser.new_context(viewport={"width": 1280, "height": 720})
    page = ctx.new_page()
    scenes = []

    for path, badge, cap, hold in [
        ("login.html", "01/07 健康证·双端登录", "健康证智能管理系统：支持员工自助上传与管理员审核", 3800),
        ("admin-dashboard.html", "02/07 健康证·管理看板", "全员健康证持证率监控 + 到期前 30/15 天钉钉邮件双催办", 4200),
        ("cert-audit.html", "03/07 健康证·OCR智审", "接入 10.11.100.238 PaddleOCR 自动提取姓名与有效期核验", 4200),
    ]:
        page.goto(f"http://10.11.100.154:8081/{path}", wait_until="domcontentloaded", timeout=15000)
        scenes.append((shot_pil(page, 1200), badge, cap, hold))

    httpd = start_static_server(r"d:\DEV\Visitor-System\visitor-frontend\dist", 18098)
    try:
        for rt, badge, cap, hold in [
            ("/", "04/07 园区访客·导航门户", "Visitor System：四方协同门户（访客/员工/保安/管理员）", 4000),
            ("/visitor", "05/07 访客免密预约+NDA", "纯Token免密链接预约、强制签署法律效力保密协议(NDA)", 4200),
            ("/host", "06/07 受访员工线上审批", "被访员工钉钉直达审批确认，消除保安电话逐一确认低效痛点", 4000),
            ("/security", "07/07 门岗OCR放行+监控", "门岗身份证OCR自动核验放行 + 访客超时滞留多级递进上报", 4200),
        ]:
            page.goto(f"http://127.0.0.1:18098{rt}", wait_until="domcontentloaded", timeout=15000)
            scenes.append((shot_pil(page, 1100), badge, cap, hold))
    finally:
        httpd.shutdown()
        httpd.server_close()

    ctx.close()
    return build_gif(scenes, OUT_DIR / "gif_04_compliance_visitor.gif")


def record_ai_middleware(browser):
    print("Recording GIF 05: AI + Middleware + MarketInformation...")
    ctx = browser.new_context(viewport={"width": 1280, "height": 720})
    page = ctx.new_page()
    scenes = []

    login_human_agent(page, "admin", "Accu@1126")
    page.goto("http://127.0.0.1:8101/settings", wait_until="networkidle", timeout=15000)
    llm_tab = page.locator("text=AI 大模型配置").first
    if llm_tab.count() > 0:
        llm_tab.click()
        scenes.append((shot_pil(page, 900), "01/07 私有大模型控制", "10.11.68.243 双模型调度：默认 14B 高速响应，后台可切 31B", 4200))
    kb_tab = page.locator("text=知识库底座").first
    if kb_tab.count() > 0:
        kb_tab.click()
        scenes.append((shot_pil(page, 900), "02/07 全公司知识底座", "统一整合 MinIO + PaddleOCR + Dify RAG，支撑10万级文档扩展", 4200))

    page.goto("http://127.0.0.1:5001", wait_until="networkidle", timeout=15000)
    scenes.append((shot_pil(page, 1200), "03/07 智析Agent 统一AI", "AI-Platform 企业AI统一门户，多场景智能体集中赋能全员提效", 4200))

    page.goto("http://10.11.100.155:8082", wait_until="domcontentloaded", timeout=15000)
    dify_im = shot_pil(page, 1400)
    page.goto("https://sso.0401.me", wait_until="domcontentloaded", timeout=15000)
    sso_im = shot_pil(page, 1400)
    scenes.append((side_by_side(dify_im, sso_im), "04/07 Dify+CASDoor底座", "开源组件企业级整合：Dify RAG 向量知识引擎 & CASDoor SSO 认证", 4200))

    page.goto("http://10.11.100.154:8089/api/docs", wait_until="domcontentloaded", timeout=15000)
    dt_im = shot_pil(page, 1200)
    page.goto("http://10.11.100.238:8081/docs", wait_until="domcontentloaded", timeout=15000)
    ocr_im = shot_pil(page, 1200)
    scenes.append((side_by_side(dt_im, ocr_im), "05/07 钉钉与OCR中台服务", "跨系统复用中台：钉钉消息审批触达(8089) & 离线OCR服务(8081)", 4200))

    mi_dash = Image.open(r"d:\DEV\MarketInformation\docs\screenshots\02_dashboard.png")
    scenes.append((mi_dash, "06/07 市场情报·自动采集", "MarketInformation：全自动医药情报抓取、10大专业分类与态势总览", 4200))

    mi_rev = Image.open(r"d:\DEV\MarketInformation\docs\screenshots\03_review_list.png")
    mi_ai = Image.open(r"d:\DEV\MarketInformation\docs\screenshots\09_ai_prompt.png")
    scenes.append((side_by_side(mi_rev, mi_ai), "07/07 市场情报·AI研报", "人工审核+AI智能打标分析+企业邮箱定时周报自动推送", 4200))

    ctx.close()
    return build_gif(scenes, OUT_DIR / "gif_05_ai_middleware.gif")


def main():
    meta = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            meta["gif_01"] = record_human_agent(browser)
            meta["gif_02"] = record_aphr(browser)
            meta["gif_03"] = record_srm(browser)
            meta["gif_04"] = record_compliance_visitor(browser)
            meta["gif_05"] = record_ai_middleware(browser)
        finally:
            browser.close()
    print("=== ALL GIFS COMPLETE ===")
    for k, v in meta.items():
        print(k, v)


if __name__ == "__main__":
    main()
