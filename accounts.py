"""多账号并行调度 + 跨账号组队协调。

TeamCoordinator：用 asyncio.Barrier 在「入队/准备/结算」三个同步点对齐两账号，
任一方超时/异常即 abort 全体，避免死锁。
AccountManager：每账号一个持久化 context（GameSession）+ 一个 AccountBot task，
同一 asyncio 事件循环内并行。状态供 Web 控制面板读取。
"""

import asyncio
import time

from browser import Browser
from bot import AccountBot


class TeamCoordinator:
    def __init__(self, parties=2, phase_timeout=120, log=print):
        self.parties = parties
        self.phase_timeout = phase_timeout
        self.log = log
        self.aborted = asyncio.Event()
        self.abort_reason = ""
        self.round = 0
        self._b_in_team = asyncio.Barrier(parties)
        self._b_ready = asyncio.Barrier(parties)
        self._b_settle = asyncio.Barrier(parties)
        self.status = {}        # account_id -> {state, count, role}
        self.started_at = time.time()

    async def _abort_barriers(self):
        for b in (self._b_in_team, self._b_ready, self._b_settle):
            try:
                await b.abort()   # Barrier.abort 是协程，必须 await
            except Exception:
                pass

    async def abort(self, reason=""):
        if not self.aborted.is_set():
            self.abort_reason = reason
            self.aborted.set()
            await self._abort_barriers()
            self.log(f"[coord] 中止: {reason}")

    async def _wait(self, barrier, name):
        if self.aborted.is_set():
            raise RuntimeError(f"coord aborted: {self.abort_reason}")
        try:
            await asyncio.wait_for(barrier.wait(), timeout=self.phase_timeout)
        except asyncio.TimeoutError:
            await self.abort(f"同步点 {name} 超时({self.phase_timeout}s)")
            raise
        except asyncio.BrokenBarrierError:
            raise RuntimeError(f"coord aborted: {self.abort_reason}")

    async def wait_in_team(self):
        await self._wait(self._b_in_team, "入队")

    async def wait_ready(self):
        await self._wait(self._b_ready, "准备")

    async def wait_settle(self):
        await self._wait(self._b_settle, "结算")

    def next_round(self):
        self.round += 1

    def set_status(self, account_id, **kw):
        self.status.setdefault(account_id, {}).update(kw)


class AccountManager:
    def __init__(self, config, log=print):
        self.cfg = config
        self.log = log
        self.browser = Browser(headless=config.get("headless", False))
        self.coord = TeamCoordinator(
            parties=2, phase_timeout=config.get("phase_timeout", 120), log=log)
        self.sessions = {}
        self.bots = {}
        self._tasks = []

    async def setup(self):
        await self.browser.start()
        roles = {
            self.cfg.get("captain_account", "m0"): "captain",
            self.cfg.get("member_account", "m1"): "member",
        }
        for account_id, role in roles.items():
            self.log(f"[mgr] 启动账号 {account_id}（{role}）")
            session = await self.browser.new_session(account_id)
            if not session.frame:
                raise RuntimeError(f"账号 {account_id} 未定位到游戏（可能需扫码登录）")
            await session.wait_loaded(timeout=180)
            self.sessions[account_id] = session
            bot = AccountBot(session, role, self.cfg, self.coord, log=self.log)
            bot.on_count = lambda c, aid=account_id: self.coord.set_status(aid, count=c)
            self.bots[account_id] = bot
            self.coord.set_status(account_id, role=role, state="就绪", count=0)

    async def run(self):
        if not self.bots:
            await self.setup()
        self._tasks = [asyncio.create_task(bot.run()) for bot in self.bots.values()]
        try:
            await asyncio.gather(*self._tasks)
        except Exception as e:
            await self.coord.abort(str(e))
            raise

    async def stop(self):
        for bot in self.bots.values():
            bot.running = False
        await self.coord.abort("用户停止")
        for t in self._tasks:
            t.cancel()
        for s in self.sessions.values():
            await s.close()
        await self.browser.close()

    def snapshot(self):
        """供 Web 面板读取的状态快照。"""
        return {
            "round": self.coord.round,
            "aborted": self.coord.aborted.is_set(),
            "abort_reason": self.coord.abort_reason,
            "elapsed": round(time.time() - self.coord.started_at, 1),
            "accounts": self.coord.status,
        }