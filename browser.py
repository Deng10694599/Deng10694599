"""平台层：用 Playwright/CDP 替换原版全部 Win32 操作。

实测结论（M0/inspect_game/test_browser）：
- 游戏在 iframe 内（标题 PaladinX Render），WebGL canvas，内部布局视口恒 788×1400，
  position:fixed 铺满，无滚动；iframe 元素盒在父页面中被缩放显示。
- WebGL 无 preserveDrawingBuffer，toDataURL 读原生像素全黑 → 只能用合成截图。
- 视觉：截 canvas 元素 → 显示分辨率 BGR 图（=截图空间，随视口固定而固定）。
- 点击：截图坐标按 (坐标/截图尺寸)×iframe盒尺寸 + 盒偏移 = 父页面坐标，page.mouse 注入。
  该映射分辨率无关、精确（已验证四角对齐）。
- 游戏用「鼠标操作」，鼠标事件即可触发响应。
- 视口越高 iframe 越大、截图分辨率越高；固定视口保证模板稳定。

多账号：每账号一个独立持久化 context（storage/<account>_profile），
等价两个无痕窗口，扫码一次后登录态复用。
"""

import os
import random

import cv2
import numpy as np
from playwright.async_api import async_playwright

GAME_URL = "https://www.wanyiwan.top/game/xjskp2060170000353846"
# 实测：1280×1500 视口下 iframe≈787×1398，截图≈788×1398（接近原生 788×1400，缩放比≈1）
VIEWPORT = {"width": 1280, "height": 1500}
CANVAS_W, CANVAS_H = 788, 1400  # 游戏内部 WebGL 渲染分辨率（恒定参考）
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
LAUNCH_ARGS = [
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
]
BASE = os.path.dirname(os.path.abspath(__file__))
STORAGE_DIR = os.path.join(BASE, "storage")

_FIND_CANVAS_JS = (
    "()=>{const cs=[...document.querySelectorAll('canvas')];"
    "let b=null;for(const c of cs)if(!b||c.width*c.height>b.width*b.height)b=c;"
    "return b;}"
)
_GEOM_JS = """
() => {
  const cs=[...document.querySelectorAll('canvas')];
  let b=null;for(const c of cs)if(!b||c.width*c.height>b.width*b.height)b=c;
  if(!b)return null;
  const r=b.getBoundingClientRect();
  return {width:b.width,height:b.height,rect:{x:r.x,y:r.y,w:r.width,h:r.height}};
}
"""


class GameSession:
    """单个账号的浏览器会话：context + page + 游戏 frame + canvas。"""

    def __init__(self, account_id, context, page):
        self.account_id = account_id
        self.context = context
        self.page = page
        self.frame = None
        self._canvas = None
        self._cdp = None
        self._shot_w = 0
        self._shot_h = 0

    # ---------- 定位游戏 ----------
    async def locate_game(self, timeout=120):
        """扫描所有 frame 找大 canvas（游戏渲染面）。返回是否成功。"""
        import asyncio
        loop = asyncio.get_event_loop()
        start = loop.time()
        while loop.time() - start < timeout:
            for pg in self.context.pages:
                for fr in pg.frames:
                    try:
                        g = await fr.evaluate(_GEOM_JS)
                    except Exception:
                        continue
                    if g and min(g["width"], g["height"]) >= 300:
                        self.page = pg
                        self.frame = fr
                        self._canvas = await fr.evaluate_handle(_FIND_CANVAS_JS)
                        return True
            await asyncio.sleep(2)
        return False

    async def _ensure_canvas(self):
        if self._canvas is None:
            await self.locate_game()
        return self._canvas

    # ---------- 几何 / 坐标换算 ----------
    async def geometry(self):
        """返回 (iframe_box, canvas_geom)。iframe_box 为父页面坐标。"""
        fbox = None
        if self.frame and self.frame != self.page.main_frame:
            try:
                el = await self.frame.frame_element()
                fbox = await el.bounding_box()
            except Exception:
                fbox = None
        g = await self.frame.evaluate(_GEOM_JS) if self.frame else None
        return fbox, g

    async def to_page(self, cx, cy):
        """截图空间坐标 → 父页面坐标。
        截图即 iframe 盒内容的显示分辨率图，故按 (坐标/截图尺寸)×盒尺寸 + 盒偏移。
        分辨率无关、精确。需先调用过 screenshot() 以获得截图尺寸。"""
        fbox, g = await self.geometry()
        if not fbox:
            return float(cx), float(cy)
        sw = self._shot_w or fbox["width"]
        sh = self._shot_h or fbox["height"]
        px = fbox["x"] + (cx / sw) * fbox["width"]
        py = fbox["y"] + (cy / sh) * fbox["height"]
        return float(px), float(py)

    # ---------- 截图（视觉输入，归一化标准坐标系） ----------
    async def screenshot(self):
        """截 canvas 元素并归一化到标准分辨率 CANVAS_W×CANVAS_H。
        窗口/视口大小只影响原始清晰度，归一化后模板匹配尺度恒定；
        匹配坐标为标准坐标，经 to_page 换算回页面坐标点击。"""
        h = await self._ensure_canvas()
        el = h.as_element()
        data = await el.screenshot(type="png")
        arr = np.frombuffer(data, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return None
        ih, iw = img.shape[:2]
        if (iw, ih) != (CANVAS_W, CANVAS_H):
            interp = cv2.INTER_AREA if iw * ih > CANVAS_W * CANVAS_H else cv2.INTER_CUBIC
            img = cv2.resize(img, (CANVAS_W, CANVAS_H), interpolation=interp)
        self._shot_w, self._shot_h = CANVAS_W, CANVAS_H
        return img

    async def screenshot_nonblack(self):
        """返回 (非黑屏比例, BGR图)，用于判断加载/黑屏。"""
        img = await self.screenshot()
        if img is None:
            return -1.0, None
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        return float((gray > 30).mean()), img

    async def wait_loaded(self, timeout=180, threshold=0.2):
        """等游戏资源加载（canvas 非黑屏比例上升）。闪屏也会触发，
        进大厅需再配合 lobby 模板判断。"""
        import asyncio
        loop = asyncio.get_event_loop()
        start = loop.time()
        while loop.time() - start < timeout:
            ratio, _ = await self.screenshot_nonblack()
            if ratio > threshold:
                return True
            await asyncio.sleep(2)
        return False

    # ---------- 输入（canvas 坐标系） ----------
    async def click(self, cx, cy, offset=0, press_delay=0.06):
        if offset:
            cx += random.randint(-offset, offset)
            cy += random.randint(-offset, offset)
        px, py = await self.to_page(cx, cy)
        await self.page.mouse.move(px, py)
        await self.page.mouse.down()
        await self.page.wait_for_timeout(int(press_delay * 1000))
        await self.page.mouse.up()

    async def click_page(self, px, py):
        """直接按父页面坐标点击（用于外壳按钮，如全屏）。"""
        await self.page.mouse.click(float(px), float(py))

    async def drag(self, cx1, cy1, cx2, cy2, steps=12, duration=0.3):
        import asyncio
        x1, y1 = await self.to_page(cx1, cy1)
        x2, y2 = await self.to_page(cx2, cy2)
        await self.page.mouse.move(x1, y1)
        await self.page.mouse.down()
        delay = max(0.01, duration / steps)
        for i in range(1, steps + 1):
            t = 1 - (1 - i / steps) ** 2  # ease-out
            await self.page.mouse.move(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
            await asyncio.sleep(delay)
        await self.page.mouse.up()

    async def press(self, key):
        await self.page.keyboard.press(key)

    async def save_login(self):
        """持久化 context 自动存盘；此方法显式备份 storage_state 供迁移。"""
        os.makedirs(STORAGE_DIR, exist_ok=True)
        path = os.path.join(STORAGE_DIR, f"{self.account_id}.json")
        await self.context.storage_state(path=path)
        return path

    async def close(self):
        try:
            await self.context.close()
        except Exception:
            pass


class Browser:
    """管理 Playwright 实例与多账号会话。"""

    def __init__(self, headless=False):
        self.headless = headless
        self._pw = None

    async def start(self):
        self._pw = await async_playwright().start()

    async def new_session(self, account_id, url=GAME_URL, wait=True):
        """为某账号创建独立持久化 context（复用登录态）并定位游戏。"""
        os.makedirs(STORAGE_DIR, exist_ok=True)
        profile = os.path.join(STORAGE_DIR, f"{account_id}_profile")
        os.makedirs(profile, exist_ok=True)
        context = await self._pw.chromium.launch_persistent_context(
            profile, headless=self.headless, viewport=VIEWPORT,
            device_scale_factor=1, user_agent=USER_AGENT, args=LAUNCH_ARGS)
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        session = GameSession(account_id, context, page)
        if wait:
            await session.locate_game()
        return session

    async def close(self):
        if self._pw:
            await self._pw.stop()