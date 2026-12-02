"""平台层冒烟测试：验证坐标换算 + 截图 + 真实点击。
运行：.venv/bin/python -u test_browser.py [account_id]
默认 account_id=m0（复用 storage/m0_profile 登录态）。
"""

import asyncio
import sys

import cv2

from browser import Browser


async def main():
    account = sys.argv[1] if len(sys.argv) > 1 else "m0"
    b = Browser(headless=False)
    await b.start()
    s = await b.new_session(account)
    if not s.frame:
        print("[test] 未定位到游戏 frame")
        await b.close()
        return
    print("[test] 已定位游戏，等待加载……")
    await s.wait_loaded(timeout=180)

    img = await s.screenshot()
    cv2.imwrite("test_canvas.png", img)
    sw, sh = s._shot_w, s._shot_h
    fbox, g = await s.geometry()
    print(f"[test] iframe_box={fbox['width']:.0f}x{fbox['height']:.0f} "
          f"截图={sw}x{sh} 已存 test_canvas.png")

    # 验证换算公式：截图四角应对齐 iframe 盒
    tl = await s.to_page(0, 0)
    br = await s.to_page(sw, sh)
    ok = (abs(tl[0]-fbox['x']) < 2 and abs(tl[1]-fbox['y']) < 2
          and abs(br[0]-(fbox['x']+fbox['width'])) < 2
          and abs(br[1]-(fbox['y']+fbox['height'])) < 2)
    print(f"[test] to_page(0,0)={tl} to_page({sw},{sh})={br} 坐标换算对齐: {ok}")

    # 真实点击：截图中心，比较前后画面
    h1 = await s.screenshot()
    await s.click(sw / 2, sh / 2)
    await asyncio.sleep(1.5)
    h2 = await s.screenshot()
    diff = cv2.absdiff(h1, h2).mean()
    print(f"[test] 点击中心后画面平均差异={diff:.2f}（>0 表示有响应）")

    await s.save_login()
    print("[test] 保持 10 秒供核对。")
    await asyncio.sleep(10)
    await s.close()
    await b.close()


if __name__ == "__main__":
    asyncio.run(main())