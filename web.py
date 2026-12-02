"""Web 控制面板（M4）：标准库 HTTP 服务 + 单页 HTML，无需额外依赖。

运行：.venv/bin/python -u web.py  → 浏览器打开 http://127.0.0.1:8765
功能：启动/停止双账号刷环、实时显示两账号角色/状态/计数/回合。
线程模型：HTTP 服务跑后台线程；AccountManager 跑主线程 asyncio 循环，
跨线程用 run_coroutine_threadsafe 调度启停。
"""

import asyncio
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from accounts import AccountManager

BASE = os.path.dirname(os.path.abspath(__file__))
HOST, PORT = "127.0.0.1", 8765


def load_config():
    with open(os.path.join(BASE, "config.json"), encoding="utf-8") as f:
        return json.load(f)


class Controller:
    def __init__(self):
        self.loop = None
        self.mgr = None
        self.bot_task = None
        self.running = False
        self.message = "未启动"
        self.lock = threading.Lock()

    def attach_loop(self, loop):
        self.loop = loop

    async def _start(self):
        if self.running:
            return
        cfg = load_config()
        self.mgr = AccountManager(cfg, log=lambda m: print(m, flush=True))
        self.running = True
        self.message = "启动中……"
        try:
            await self.mgr.setup()
            self.message = "运行中"
            self.bot_task = asyncio.create_task(self.mgr.run())
            await self.bot_task
            self.message = "已完成"
        except Exception as e:
            self.message = f"异常: {e}"
        finally:
            self.running = False

    async def _stop(self):
        if self.mgr:
            await self.mgr.stop()
        self.running = False
        self.message = "已停止"

    def start(self):
        if self.loop and not self.running:
            asyncio.run_coroutine_threadsafe(self._start(), self.loop)

    def stop(self):
        if self.loop and self.mgr:
            asyncio.run_coroutine_threadsafe(self._stop(), self.loop)

    def status(self):
        snap = self.mgr.snapshot() if self.mgr else {
            "round": 0, "aborted": False, "abort_reason": "",
            "elapsed": 0, "accounts": {}}
        return {"running": self.running, "message": self.message, "snapshot": snap}


CTRL = Controller()


HTML = """<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>向僵尸开炮 · 双账号刷环控制台</title>
<style>
 body{font-family:-apple-system,'PingFang SC',sans-serif;background:#0f1226;color:#e8eaf6;margin:0;padding:24px;}
 h1{font-size:20px;margin:0 0 4px;} .sub{color:#8a90c0;font-size:13px;margin-bottom:20px;}
 .bar{display:flex;gap:12px;align-items:center;margin-bottom:20px;flex-wrap:wrap;}
 button{border:0;border-radius:8px;padding:10px 22px;font-size:15px;cursor:pointer;color:#fff;}
 #start{background:#3b82f6;} #stop{background:#ef4444;}
 button:disabled{opacity:.4;cursor:not-allowed;}
 .msg{color:#a5b4fc;font-size:14px;}
 .cards{display:flex;gap:16px;flex-wrap:wrap;}
 .card{background:#1a1f3d;border:1px solid #2a3160;border-radius:12px;padding:18px 22px;min-width:220px;}
 .role{font-size:12px;color:#8a90c0;} .acc{font-size:18px;font-weight:600;margin:4px 0;}
 .count{font-size:34px;font-weight:700;color:#60a5fa;} .state{font-size:13px;color:#9ca3cf;margin-top:6px;}
 .meta{margin-top:18px;color:#8a90c0;font-size:13px;}
 .abort{color:#f87171;}
</style></head><body>
<h1>向僵尸开炮 · 双账号协调刷环20</h1>
<div class="sub">队长邀请好友组队 → 双方准备 → 开始挑战 → 共同战斗 → 结算循环</div>
<div class="bar">
 <button id="start" onclick="cmd('start')">启动</button>
 <button id="stop" onclick="cmd('stop')">停止</button>
 <span class="msg" id="msg">未启动</span>
</div>
<div class="cards" id="cards"></div>
<div class="meta" id="meta"></div>
<script>
async function cmd(a){await fetch('/api/'+a,{method:'POST'});poll();}
function esc(s){return String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));}
async function poll(){
 try{
  const r=await fetch('/api/status');const d=await r.json();
  document.getElementById('msg').textContent=d.message;
  document.getElementById('start').disabled=d.running;
  document.getElementById('stop').disabled=!d.running;
  const s=d.snapshot;const cards=document.getElementById('cards');
  const accs=s.accounts||{};const keys=Object.keys(accs);
  cards.innerHTML=keys.length?keys.map(k=>{const a=accs[k];
    return `<div class="card"><div class="role">${esc(a.role||'')}</div>
    <div class="acc">${esc(k)}</div><div class="count">${a.count||0}</div>
    <div class="state">${esc(a.state||'')}</div></div>`;}).join('')
    :'<div class="card"><div class="state">点击「启动」开始</div></div>';
  document.getElementById('meta').innerHTML=
    `回合 ${s.round||0} · 已运行 ${s.elapsed||0}s`+
    (s.aborted?` · <span class="abort">中止: ${esc(s.abort_reason)}</span>`:'');
 }catch(e){}
}
setInterval(poll,2000);poll();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index"):
            self._send(200, HTML, "text/html")
        elif self.path == "/api/status":
            self._send(200, json.dumps(CTRL.status(), ensure_ascii=False))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path == "/api/start":
            CTRL.start()
            self._send(200, json.dumps({"ok": True}))
        elif self.path == "/api/stop":
            CTRL.stop()
            self._send(200, json.dumps({"ok": True}))
        else:
            self._send(404, json.dumps({"error": "not found"}))


async def amain():
    CTRL.attach_loop(asyncio.get_event_loop())
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    print(f"[web] 控制面板已启动: http://{HOST}:{PORT}", flush=True)
    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        pass
    finally:
        server.shutdown()


if __name__ == "__main__":
    try:
        asyncio.run(amain())
    except KeyboardInterrupt:
        print("\n[web] 已退出。")