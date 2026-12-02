"""模板重截工具（M2），基于新平台层 browser.py。

原 89 张模板来自微信端 542×1010 窗口；浏览器渲染为 788×1398（视口 1280×1500），
布局/分辨率不同，需重截。本工具截 canvas 元素（截图空间），坐标即截图像素。

用法：
  # 1) 打开游戏（复用登录态），人工导航到目标界面后输入名字截 canvas
  .venv/bin/python capture_templates.py shot [account_id]
  #    默认 account_id=m0。在浏览器窗口里手动导航，回车截图，空回车退出。
  # 2) 从某张截图裁剪模板（坐标为截图像素）
  .venv/bin/python capture_templates.py crop screenshots/xxx.png skill-wyd.png 100 200 60 60
"""

import asyncio
import os
import sys

import cv2

from browser import Browser

BASE = os.path.dirname(os.path.abspath(__file__))
SHOT_DIR = os.path.join(BASE, "screenshots")
TPL_DIR = os.path.join(BASE, "templates")


async def shot(account="m0"):
    os.makedirs(SHOT_DIR, exist_ok=True)
    b = Browser(headless=False)
    await b.start()
    s = await b.new_session(account)
    if not s.frame:
        print("未定位到游戏 frame，退出。")
        await b.close()
        return
    print("已打开游戏。若未登录请在浏览器窗口扫码登录。")
    print("等待加载……")
    await s.wait_loaded(timeout=180)
    loop = asyncio.get_event_loop()
    while True:
        name = await loop.run_in_executor(
            None, input, "导航到目标界面后输入截图名（空回车退出）: ")
        name = name.strip()
        if not name:
            break
        img = await s.screenshot()
        path = os.path.join(SHOT_DIR, f"{name}.png")
        cv2.imwrite(path, img)
        print(f"已保存 canvas 截图: {path}（{img.shape[1]}×{img.shape[0]}）")
    await s.close()
    await b.close()


def crop(src, name, x, y, w, h):
    os.makedirs(TPL_DIR, exist_ok=True)
    img = cv2.imread(src)
    if img is None:
        print(f"无法读取截图: {src}")
        return
    x, y, w, h = int(x), int(y), int(w), int(h)
    region = img[y:y + h, x:x + w]
    if region.size == 0:
        print("裁剪区域为空，检查坐标/尺寸。")
        return
    out = os.path.join(TPL_DIR, name)
    cv2.imwrite(out, region)
    print(f"已生成模板: {out}（{w}×{h}）")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "shot":
        account = sys.argv[2] if len(sys.argv) > 2 else "m0"
        asyncio.run(shot(account))
    elif len(sys.argv) >= 7 and sys.argv[1] == "crop":
        crop(*sys.argv[2:7])
    else:
        print(__doc__)