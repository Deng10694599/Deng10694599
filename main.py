"""命令行入口：双账号协调组队刷环20。

运行：.venv/bin/python -u main.py
配置：config.json（队长/队员账号、次数、技能优先级等）。
Web 控制面板（M4）会复用 AccountManager。
"""

import asyncio
import json
import os
import signal

from accounts import AccountManager

BASE = os.path.dirname(os.path.abspath(__file__))


def load_config():
    path = os.path.join(BASE, "config.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


async def status_printer(mgr):
    while not mgr.coord.aborted.is_set():
        snap = mgr.snapshot()
        accs = " | ".join(
            f"{aid}:{s.get('role')} {s.get('state', '')} 次数{s.get('count', 0)}"
            for aid, s in snap["accounts"].items())
        print(f"[status] 回合{snap['round']} {snap['elapsed']}s {accs}")
        await asyncio.sleep(5)


async def main():
    cfg = load_config()
    mgr = AccountManager(cfg)
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.create_task(mgr.stop()))
        except NotImplementedError:
            pass
    printer = None
    try:
        await mgr.setup()
        printer = asyncio.create_task(status_printer(mgr))
        await mgr.run()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"[main] 运行异常: {e}")
    finally:
        if printer:
            printer.cancel()
        await mgr.stop()
        print("[main] 已退出。")


if __name__ == "__main__":
    asyncio.run(main())