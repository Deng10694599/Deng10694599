"""单账号机器人逻辑（移植原版业务 + 双账号协调组队角色行为）。

视觉坐标＝截图空间（browser.screenshot 输出），点击经 session.click 换算。
模板需在浏览器分辨率下重截（M2）；好友邀请相关模板名为占位，待联机校准。

角色：
- captain（队长，账号A）：进环球→创建环20队伍→邀请好友B→准备→开始挑战→战斗→结算
- member （队员，账号B）：进环球/等待邀请→接受邀请→准备→战斗→结算
两账号通过 TeamCoordinator（accounts.py）在「入队/准备/结算」三个同步点对齐。
"""

import asyncio
import time

from skills import SKILL_LIST, get_skill_templates
from vision import TemplateMatcher

# ---- 模板名常量（环球/组队/战斗）。带 FRIEND_ 前缀为好友邀请流程占位，待重截校准。 ----
TPL_HUANQIU = ["huanqiu.png"]                 # 环球入口按钮
TPL_BASE = ["base.png"]                       # 基地
TPL_EXPERIENCE = ["experience.png"]           # 历练
TPL_HUANQIU_CHALLENGE = ["huanqiu-challenge.png"]   # 环球挑战
TPL_IN_TEAM = ["in-huanqiu-team.png"]         # 已在环球队伍
TPL_INVITE = ["huanqiu-invite.png"]           # 邀请按钮
TPL_POST_RECRUIT = ["huanqiu-post-recruitmen.png"]  # 发布招募
FRIEND_INVITE = ["invite-friend.png"]         # 邀请好友（占位）
FRIEND_SELECT = ["friend-select.png"]         # 选择好友B（占位）
FRIEND_CONFIRM = ["friend-confirm.png"]       # 确认邀请（占位）
FRIEND_INVITE_POPUP = ["invite-popup.png"]    # B收到的邀请弹窗（占位）
FRIEND_ACCEPT = ["invite-accept.png"]         # B接受邀请（占位）
TPL_READY = ["ready.png"]                     # 准备（占位）
TPL_START_GAME = ["start-game-button.png"]    # 开始游戏
TPL_START_CHALLENGE = ["start-challenge.png"]  # 开始挑战
TPL_SURE = ["sure.png"]                       # 确定
TPL_CONTINUE = ["click-continue.png"]         # 继续
TPL_RETURN = ["return.png"]                   # 返回主界面
TPL_RETURN1 = ["return-1.png"]                # 返回（不打）
TPL_CLOSE = ["close.png", "auto-close.png", "home-close.png"]
TPL_RECONNECT = ["reconnection.png"]          # 重新连接

BATTLING_TPL = ["battling.png", "battling-3.png", "battling-4.png",
                "battling-5.png", "auto-close.png", "choose-skill.png",
                "choose-skill-1.png", "open-skills.png"]
CHOOSE_SKILL_TPL = ["choose-skill.png", "choose-skill-1.png"]


class AccountBot:
    def __init__(self, session, role, config, coordinator, log=print):
        self.s = session
        self.role = role            # "captain" | "member"
        self.cfg = config
        self.coord = coordinator
        self.log = log
        self.matcher = TemplateMatcher(
            template_dir=config.get("template_dir", "templates"),
            threshold=config.get("threshold", 0.8))
        self.running = True
        self.battle_count = 0
        self.current_battle_time = 0
        self.last_count_time = 0
        self.priority_skills = config.get("priority_skills", [])
        self.battle_time = config.get("battle_time", 0)      # 单局超时秒，0=不限
        self.quick_exit = config.get("quick_exit", False)
        self.on_count = config.get("on_count")               # 回调(count)

    def _tag(self):
        return f"[{self.s.account_id}/{self.role}]"

    # ---------- 视觉 helpers ----------
    async def shot(self):
        return await self.s.screenshot()

    async def find(self, img, names, threshold=None):
        if isinstance(names, str):
            names = [names]
        return self.matcher.find_multi(img, names, threshold)

    async def click_tpl(self, names, offset=2, threshold=None):
        """找模板并点击（截图空间坐标）。返回是否点击。"""
        img = await self.shot()
        pos = await self.find(img, names, threshold)
        if pos:
            await self.s.click(pos[0], pos[1], offset=offset)
            return True
        return False

    async def in_team(self):
        img = await self.shot()
        return self.matcher.find_multi(img, TPL_IN_TEAM) is not None

    async def is_battling(self):
        img = await self.shot()
        pos = self.matcher.find_multi(img, BATTLING_TPL)
        if pos and not self.current_battle_time:
            self.current_battle_time = time.time()
        return pos is not None

    # ---------- 通用导航 ----------
    async def close_popups(self):
        for _ in range(3):
            if not await self.click_tpl(TPL_CLOSE):
                break
            await asyncio.sleep(0.3)

    async def reconnect_if_needed(self):
        await self.click_tpl(TPL_RECONNECT)

    async def goto_huanqiu(self):
        """从大厅导航到环球界面（占位流程，待校准）。"""
        await self.close_popups()
        await self.reconnect_if_needed()
        await self.click_tpl(TPL_BASE)
        await asyncio.sleep(0.3)
        await self.click_tpl(TPL_EXPERIENCE)
        await asyncio.sleep(0.3)
        await self.click_tpl(TPL_HUANQIU)
        await asyncio.sleep(0.5)

    # ---------- 角色：入队 ----------
    async def create_and_invite(self):
        """队长A：创建环20队伍并邀请好友B。"""
        await self.goto_huanqiu()
        if not await self.in_team():
            await self.click_tpl(TPL_HUANQIU_CHALLENGE)
            await asyncio.sleep(0.8)
        # 邀请好友
        if await self.click_tpl(TPL_INVITE):
            await asyncio.sleep(0.5)
            await self.click_tpl(FRIEND_INVITE)
            await asyncio.sleep(0.5)
            await self.click_tpl(FRIEND_SELECT)     # 选好友B
            await asyncio.sleep(0.3)
            await self.click_tpl(FRIEND_CONFIRM)    # 确认邀请
            await asyncio.sleep(0.5)
        self.log(f"{self._tag()} 已创建队伍并邀请好友")

    async def accept_invite(self):
        """队员B：接受好友A的邀请入队。"""
        await self.goto_huanqiu()
        # 等待邀请弹窗出现并接受
        for _ in range(30):
            if await self.in_team():
                break
            if await self.click_tpl(FRIEND_INVITE_POPUP):
                await asyncio.sleep(0.3)
                await self.click_tpl(FRIEND_ACCEPT)
                await asyncio.sleep(0.8)
            await asyncio.sleep(1)
        self.log(f"{self._tag()} 已接受邀请入队")

    # ---------- 角色：准备 / 开始 ----------
    async def ready(self):
        await self.click_tpl(TPL_READY)
        await asyncio.sleep(0.3)
        await self.click_tpl(TPL_SURE)

    async def start_challenge(self):
        """队长A开始挑战。"""
        await self.click_tpl(TPL_START_GAME)
        await asyncio.sleep(0.3)
        await self.click_tpl(TPL_START_CHALLENGE)
        await asyncio.sleep(0.5)
        self.log(f"{self._tag()} 开始挑战")

    # ---------- 战斗 ----------
    async def click_skills(self):
        img = await self.shot()
        if not self.matcher.find_multi(img, CHOOSE_SKILL_TPL):
            return
        # 优先技能
        for skill_templates in self.priority_skills:
            if isinstance(skill_templates, str):
                skill_templates = get_skill_templates(skill_templates) or [skill_templates]
            for tpl in skill_templates:
                if not tpl.endswith(".png"):
                    tpl += ".png"
                pos = self.matcher.find(img, tpl)
                if pos:
                    await self.s.click(pos[0], pos[1], offset=2)
        # 全部技能按序
        for skill in SKILL_LIST:
            for tpl in skill["template"]:
                pos = self.matcher.find(img, tpl)
                if pos:
                    await self.s.click(pos[0], pos[1], offset=2)

    async def battle_loop(self):
        """战斗直到结束（返回按钮出现）或超时。"""
        self.current_battle_time = 0
        while self.running and not self.coord.aborted.is_set():
            if await self.is_battling():
                await self.click_skills()
                # 超时秒退
                if self.battle_time and self.current_battle_time:
                    if time.time() - self.current_battle_time > self.battle_time:
                        self.log(f"{self._tag()} 战斗超时，秒退")
                        await self.s.click(50, 85, offset=2)  # 停止按钮固定偏移（待校准）
                        await asyncio.sleep(0.5)
            # 结算返回
            img = await self.shot()
            ret = self.matcher.find_multi(img, TPL_RETURN)
            if ret:
                self.current_battle_time = 0
                self._count_add()
                await self.s.click(ret[0], ret[1], offset=2)
                self.log(f"{self._tag()} 战斗结束，次数={self.battle_count}")
                await asyncio.sleep(0.5)
                return
            await self.click_tpl(TPL_CONTINUE)
            await asyncio.sleep(0.4)

    def _count_add(self):
        now = time.time()
        if now - self.last_count_time >= 5:
            self.battle_count += 1
            self.last_count_time = now
            if self.on_count:
                self.on_count(self.battle_count)

    async def settle(self):
        await self.click_tpl(TPL_CONTINUE)
        await self.close_popups()

    # ---------- 协调主循环 ----------
    async def run(self):
        max_count = self.cfg.get("max_battle_count", 0)
        try:
            while self.running and not self.coord.aborted.is_set():
                if max_count and self.battle_count >= max_count:
                    self.log(f"{self._tag()} 达到目标次数 {max_count}，停止")
                    break
                # 同步点1：入队
                if self.role == "captain":
                    await self.create_and_invite()
                else:
                    await self.accept_invite()
                await self.coord.wait_in_team()
                # 同步点2：准备
                await self.ready()
                await self.coord.wait_ready()
                # 队长开始
                if self.role == "captain":
                    await self.start_challenge()
                # 战斗
                await self.battle_loop()
                # 同步点3：结算
                await self.settle()
                await self.coord.wait_settle()
                self.coord.next_round()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self.log(f"{self._tag()} 异常: {e}")
            await self.coord.abort(str(e))
        finally:
            self.running = False