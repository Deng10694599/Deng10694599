"""M0 技术验证脚本（go/no-go 关卡）。

验证项：
1. Playwright Chromium 能否通过该网址的 Chrome UA 门槛；
2. 支付宝扫码登录后游戏在哪个 frame、用什么引擎、canvas 尺寸/位置；
3. CDP 截图是否清晰、坐标对齐；
4. CDP 注入鼠标/触摸事件能否触发游戏内响应。

登录态用持久化 context 存盘（storage/m0_profile），扫码一次后复用。
运行：.venv/bin/python -u m0_verify.py
"""

import asyncio
import hashlib
import json
import os

from playwright.async_api import async_playwright

GAME_URL = "https://www.wanyiwan.top/game/xjskp2060170000353846"
VIEWPORT = {"width": 1280, "height": 960}
BASE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(BASE, "storage", "m0_profile")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
LAUNCH_ARGS = [
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
]

INSPECT_JS = """
() => {
  const canvases = [...document.querySelectorAll('canvas')].map(c => {
    const r = c.getBoundingClientRect();
    return {id: c.id, className: c.className, width: c.width, height: c.height,
            cssWidth: c.clientWidth, cssHeight: c.clientHeight,
            rect: {x: r.x, y: r.y, w: r.width, h: r.height}};
  });
  const engines = {
    cocos_cc: typeof window.cc !== 'undefined',
    cocosCreator: typeof window.cc !== 'undefined' && !!window.cc.director,
    laya: typeof window.Laya !== 'undefined',
    egret: typeof window.egret !== 'undefined',
    pixi: typeof window.PIXI !== 'undefined',
    phaser: typeof window.Phaser !== 'undefined',
    createjs: typeof window.createjs !== 'undefined',
    unity: typeof window.unityGame !== 'undefined' || typeof window.UnityLoader !== 'undefined',
    wechat_minigame: typeof window.GameGlobal !== 'undefined',
  };
  // 最大 canvas（游戏渲染面），用于无标准引擎时的兜底判据
  let bigCanvas = null;
  for (const c of canvases) {
    if (!bigCanvas || c.width * c.height > bigCanvas.width * bigCanvas.height) bigCanvas = c;
  }
  const engineKeys = Object.keys(window).filter(k =>
    /cc|laya|egret|pixi|phaser|unity|engine|game|cocos/i.test(k)).slice(0, 30);
  return {
    url: location.href, title: document.title,
    webdriver: navigator.webdriver, devicePixelRatio: window.devicePixelRatio,
    innerWidth: window.innerWidth, innerHeight: window.innerHeight,
    canvasCount: canvases.length, canvases, engines, engineKeys, bigCanvas,
    bodyTextSample: document.body ? document.body.innerText.slice(0, 200) : ''
  };
}
"""


def _hash(path):
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


async def _frame_offset(page, frame):
    if frame == page.main_frame:
        return 0.0, 0.0
    try:
        el = await frame.frame_element()
        box = await el.bounding_box()
        if box:
            return box["x"], box["y"]
    except Exception:
        pass
    return 0.0, 0.0


async def wait_for_game(context, timeout=240):
    """扫描所有标签页的所有 frame，找游戏引擎+canvas。返回 (page, frame, info)。"""
    loop = asyncio.get_event_loop()
    start = loop.time()
    last_log = 0
    last_refresh = 0
    while loop.time() - start < timeout:
        for pg in context.pages:
            for fr in pg.frames:
                try:
                    info = await fr.evaluate(INSPECT_JS)
                except Exception:
                    continue
                big = info.get("bigCanvas")
                has_big_canvas = bool(big and min(big["width"], big["height"]) >= 300)
                if info["canvasCount"] > 0 and (any(info["engines"].values()) or has_big_canvas):
                    print(f"[M0] 命中游戏 frame url={info['url']} engines="
                          f"{ {k: v for k, v in info['engines'].items() if v} } "
                          f"bigCanvas={big['width'] if big else None}x{big['height'] if big else None}")
                    return pg, fr, info
        # 登录页二维码会过期，定期点击二维码中心刷新
        if loop.time() - last_refresh >= 40:
            last_refresh = loop.time()
            for pg in context.pages:
                if "/login/" in pg.url:
                    try:
                        qr = await pg.evaluate(
                            "()=>{const c=[...document.querySelectorAll('canvas')]"
                            ".find(c=>c.width>=150&&c.width<=320);if(!c)return null;"
                            "const r=c.getBoundingClientRect();"
                            "return {x:r.x+r.width/2,y:r.y+r.height/2};}")
                        if qr:
                            await pg.mouse.click(qr["x"], qr["y"])
                            print("[M0] 已点击刷新登录二维码")
                    except Exception:
                        pass
        if loop.time() - last_log >= 10:
            last_log = loop.time()
            print(f"[M0] 等待进入游戏…… 已等 {int(loop.time() - start)}s "
                  f"标签页={[p.url for p in context.pages]}")
            try:
                await dump_diag(context, os.path.join(BASE, "m0_live_diag.json"))
            except Exception:
                pass
        await asyncio.sleep(3)
    return None, None, None


async def dump_diag(context, path):
    diag = []
    for pg in context.pages:
        for fr in pg.frames:
            try:
                info = await fr.evaluate(INSPECT_JS)
            except Exception as e:
                info = {"url": fr.url, "error": str(e)}
            diag.append(info)
    with open(path, "w") as f:
        json.dump(diag, f, ensure_ascii=False, indent=2)


async def main():
    os.makedirs(PROFILE, exist_ok=True)
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            PROFILE, headless=False, viewport=VIEWPORT,
            device_scale_factor=1, user_agent=USER_AGENT, args=LAUNCH_ARGS)
        page = context.pages[0] if context.pages else await context.new_page()
        print(f"[M0] 打开 {GAME_URL}")
        await page.goto(GAME_URL, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(4000)
        await page.screenshot(path=os.path.join(BASE, "m0_before_login.png"))

        print("=" * 60)
        print("若未登录：请在浏览器窗口用【支付宝】扫码登录并进入游戏。")
        print("登录态已持久化，之后运行无需再扫码。检测到游戏后自动验证。")
        print("=" * 60)
        game_page, frame, info = await wait_for_game(context, timeout=300)
        if info is None:
            print("[M0][失败] 超时未检测到游戏引擎，导出诊断……")
            await dump_diag(context, os.path.join(BASE, "m0_diag.json"))
            await page.screenshot(path=os.path.join(BASE, "m0_timeout.png"))
            await context.close()
            return
        page = game_page

        await dump_diag(context, os.path.join(BASE, "m0_diag.json"))
        print("[M0] 游戏 frame 信息：")
        print(json.dumps(info, ensure_ascii=False, indent=2))
        shot_after = os.path.join(BASE, "m0_after_login.png")
        await page.screenshot(path=shot_after)

        # 计算 canvas 在页面中的绝对坐标（frame 偏移 + canvas 相对坐标）
        ox, oy = await _frame_offset(page, frame)
        rect = info["canvases"][0]["rect"]
        cx = ox + rect["x"] + rect["w"] / 2
        cy = oy + rect["y"] + rect["h"] / 2
        print(f"[M0] frame偏移=({ox:.0f},{oy:.0f}) canvas中心页面坐标=({cx:.0f},{cy:.0f})")

        # 鼠标点击测试
        await page.mouse.move(cx, cy)
        await page.mouse.down()
        await page.wait_for_timeout(80)
        await page.mouse.up()
        await page.wait_for_timeout(1200)
        shot_click = os.path.join(BASE, "m0_after_mouse_click.png")
        await page.screenshot(path=shot_click)
        print(f"[M0] 鼠标点击后画面变化: {_hash(shot_after) != _hash(shot_click)}")

        # 触摸点击测试
        cdp = await context.new_cdp_session(page)
        await cdp.send("Input.dispatchTouchEvent", {
            "type": "touchStart", "touchPoints": [{"x": cx, "y": cy}]})
        await cdp.send("Input.dispatchTouchEvent", {
            "type": "touchEnd", "touchPoints": []})
        await page.wait_for_timeout(1200)
        shot_touch = os.path.join(BASE, "m0_after_touch.png")
        await page.screenshot(path=shot_touch)
        print(f"[M0] 触摸点击后画面变化: {_hash(shot_click) != _hash(shot_touch)}")

        result = {
            "game_url": info["url"],
            "in_iframe": frame != page.main_frame,
            "canvasCount": info["canvasCount"],
            "canvas_rect": rect,
            "frame_offset": [ox, oy],
            "engines": {k: v for k, v in info["engines"].items() if v},
            "engineKeys": info["engineKeys"],
            "webdriver": info["webdriver"],
        }
        with open(os.path.join(BASE, "m0_result.json"), "w") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"[M0] 结果: {json.dumps(result, ensure_ascii=False)}")
        print("[M0] 浏览器保持 20 秒供核对，随后关闭。")
        await page.wait_for_timeout(20000)
        await context.close()


if __name__ == "__main__":
    asyncio.run(main())
