"""聚焦诊断：等游戏真正加载完成后，测量 iframe/canvas 几何、测试全屏、验证真实点击。

运行：.venv/bin/python -u inspect_game.py
登录态复用 storage/m0_profile。
"""

import asyncio
import json
import os

import cv2
import numpy as np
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

GEOM_JS = """
() => {
  const cs = [...document.querySelectorAll('canvas')];
  let big = null;
  for (const c of cs) if (!big || c.width*c.height > big.width*big.height) big = c;
  const info = {
    url: location.href,
    innerWidth: window.innerWidth, innerHeight: window.innerHeight,
    scrollX: window.scrollX, scrollY: window.scrollY,
    scrollWidth: document.documentElement.scrollWidth,
    scrollHeight: document.documentElement.scrollHeight,
    canvasCount: cs.length,
  };
  if (big) {
    const r = big.getBoundingClientRect();
    const st = getComputedStyle(big);
    info.canvas = {width: big.width, height: big.height,
      rect: {x:r.x,y:r.y,w:r.width,h:r.height},
      transform: st.transform, position: st.position};
  }
  return info;
}
"""


async def find_game_frame(context):
    for pg in context.pages:
        for fr in pg.frames:
            try:
                g = await fr.evaluate(GEOM_JS)
            except Exception:
                continue
            c = g.get("canvas")
            if c and min(c["width"], c["height"]) >= 300:
                return pg, fr, g
    return None, None, None


async def canvas_handle(frame):
    return await frame.evaluate_handle(
        "()=>{const cs=[...document.querySelectorAll('canvas')];"
        "let b=null;for(const c of cs)if(!b||c.width*c.height>b.width*b.height)b=c;return b;}")


async def nonblack_ratio(handle):
    try:
        data = await handle.as_element().screenshot(type="png")
    except Exception:
        return -1, None
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return -1, None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return float((gray > 30).mean()), img


async def main():
    os.makedirs(PROFILE, exist_ok=True)
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            PROFILE, headless=False, viewport=VIEWPORT,
            device_scale_factor=1, user_agent=USER_AGENT, args=LAUNCH_ARGS)
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(GAME_URL, wait_until="domcontentloaded", timeout=60000)

        # 等游戏 frame 出现
        pg = fr = g = None
        for _ in range(40):
            pg, fr, g = await find_game_frame(context)
            if fr:
                break
            await asyncio.sleep(2)
        if not fr:
            print("[inspect] 未找到游戏 frame")
            await context.close()
            return
        page = pg
        handle = await canvas_handle(fr)

        # 等真正加载完成（canvas 非黑屏比例上升）
        print("[inspect] 等待游戏资源加载……")
        ratio = 0
        for i in range(75):
            ratio, img = await nonblack_ratio(handle)
            if i % 5 == 0:
                print(f"[inspect] {i*2}s 非黑屏比例={ratio:.3f}")
            if ratio > 0.2:
                break
            await asyncio.sleep(2)
        print(f"[inspect] 加载完成判定 非黑屏比例={ratio:.3f}")

        async def dump(tag):
            geom = await fr.evaluate(GEOM_JS)
            # iframe 元素在主页面的位置
            fbox = None
            if fr != page.main_frame:
                try:
                    el = await fr.frame_element()
                    fbox = await el.bounding_box()
                except Exception:
                    pass
            out = {"tag": tag, "frame_geom": geom, "iframe_box": fbox,
                   "viewport": VIEWPORT}
            with open(os.path.join(BASE, f"inspect_{tag}.json"), "w") as f:
                json.dump(out, f, ensure_ascii=False, indent=2)
            await page.screenshot(path=os.path.join(BASE, f"inspect_{tag}_page.png"))
            try:
                await handle.as_element().screenshot(
                    path=os.path.join(BASE, f"inspect_{tag}_canvas.png"))
            except Exception as e:
                print(f"[inspect] canvas 截图失败: {e}")
            print(f"[inspect] {tag}: iframe_box={fbox} canvas={geom.get('canvas')}")
            return out

        await dump("loaded")

        # 测试全屏按钮（主页面 DOM 中找含「全屏」的可点击元素）
        try:
            fs = await page.evaluate(
                "()=>{const els=[...document.querySelectorAll('*')];"
                "const t=els.find(e=>e.children.length===0&&/全屏/.test(e.textContent||''));"
                "if(!t)return null;const r=t.getBoundingClientRect();"
                "return {x:r.x+r.width/2,y:r.y+r.height/2,text:t.textContent.trim()};}")
            if fs:
                print(f"[inspect] 点击全屏按钮 {fs}")
                await page.mouse.click(fs["x"], fs["y"])
                await asyncio.sleep(3)
                await dump("fullscreen")
        except Exception as e:
            print(f"[inspect] 全屏测试失败: {e}")

        # 真实点击测试：点击 canvas 中心，比较前后画面
        geom = await fr.evaluate(GEOM_JS)
        fbox = None
        if fr != page.main_frame:
            el = await fr.frame_element()
            fbox = await el.bounding_box()
        c = geom["canvas"]
        ox = fbox["x"] if fbox else 0
        oy = fbox["y"] if fbox else 0
        cx = ox + c["rect"]["x"] + c["rect"]["w"] / 2
        cy = oy + c["rect"]["y"] + c["rect"]["h"] / 2
        before, _ = await nonblack_ratio(handle)
        await page.mouse.click(cx, cy)
        await asyncio.sleep(1.5)
        h1 = await handle.as_element().screenshot(type="png")
        await page.mouse.click(cx, cy)
        await asyncio.sleep(1.5)
        h2 = await handle.as_element().screenshot(type="png")
        print(f"[inspect] canvas中心页面坐标=({cx:.0f},{cy:.0f}) 两次点击画面变化={h1!=h2}")

        print("[inspect] 保持 15 秒供核对。")
        await asyncio.sleep(15)
        await context.close()


if __name__ == "__main__":
    asyncio.run(main())