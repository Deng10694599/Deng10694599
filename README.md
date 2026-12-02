# xjskp-mac-bot · macOS 双账号协调刷环机器人

「向僵尸开炮」H5 版的 macOS 自动化脚本。原版 `Shoot-at-the-Zombies-master` 依赖 Win32 API 只能在 Windows 运行；本项目用 **Playwright(Chromium) + OpenCV** 重写底层，实现 Mac 下真后台、**双账号互为好友组队协调刷「环球20层」**，并提供 Web 控制面板。

> 自动化可能违反游戏服务条款，存在封号风险。建议小号、控制频率、自行评估。

---

## 功能概览

- **双账号协调组队**：账号A（队长）创建环20队伍并邀请好友B → 账号B（队员）接受邀请 → 双方准备 → 队长开始挑战 → 各自战斗刷技能 → 双方结算 → 计数+1 → 循环到目标次数。
- **浏览器内后台操作**：CDP 注入鼠标事件，不占用真实鼠标键盘，无需 macOS 屏幕录制/辅助功能权限。
- **多账号隔离**：每账号一个独立持久化 context（等价无痕窗口），扫码一次后登录态复用。
- **模板匹配视觉**：OpenCV `matchTemplate` 识别界面/技能/按钮；截图归一化到固定分辨率，窗口大小不影响识别与坐标。
- **Web 控制面板**：启动/停止、实时显示两账号角色/状态/计数/回合。

## 目录结构

```
xjskp-mac-bot/
├── browser.py            # 平台层：context/截图/坐标换算/点击/登录持久化
├── vision.py             # 模板匹配（find/find_all/find_multi）
├── bot.py                # 单账号逻辑 + 队长/队员角色行为
├── accounts.py           # 跨账号协调器（入队/准备/结算三同步点）+ 多账号管理
├── skills.py             # 14 技能表与优先级
├── web.py                # Web 控制面板（标准库 HTTP，无额外依赖）
├── main.py               # 命令行入口
├── capture_templates.py  # 模板重截工具
├── config.json           # 本地配置（不入库）
├── requirements.txt
├── templates/            # 模板图（需重截，见下）
└── storage/              # 各账号登录态（敏感，不入库）
```

## 环境要求

- macOS（Apple Silicon / Intel 均可）
- Python 3.12+（本机实测 3.14）
- 依赖：`playwright`、`opencv-python`、`numpy`、`pillow`

## 安装

```bash
cd xjskp-mac-bot
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium
```

网络受限时可用镜像：

```bash
.venv/bin/pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.npmmirror.com/binaries/playwright .venv/bin/playwright install chromium
```

## 登录（每账号扫一次码）

登录态保存在 `storage/<account>_profile/`（持久化 context）。首次运行某账号时会打开浏览器停在登录页，用**支付宝**扫码登录并进入游戏；之后复用无需再扫。

- 账号A（队长）默认 `m0`，账号B（队员）默认 `m1`，可在 `config.json` 改名。
- 二维码会过期，脚本/人工需及时刷新重扫。
- `storage/` 含登录凭据，**不要上传/分享**（已 gitignore）。

## 配置 config.json

```json
{
  "captain_account": "m0",
  "member_account": "m1",
  "mode": "环球",
  "max_battle_count": 20,
  "battle_time": 0,
  "quick_exit": false,
  "priority_skills": ["温压弹", "干冰弹", "冰雹发生器"],
  "threshold": 0.8,
  "template_dir": "templates",
  "phase_timeout": 120,
  "headless": false
}
```

| 字段 | 说明 |
|---|---|
| captain_account / member_account | 队长/队员账号 id（对应 storage profile） |
| max_battle_count | 目标战斗次数，0=不限 |
| battle_time | 单局超时秒数，超时秒退；0=不限 |
| priority_skills | 优先点击的技能名列表（见 skills.py） |
| threshold | 模板匹配阈值（0~1） |
| phase_timeout | 协调同步点超时秒数，超时中止全体 |
| headless | 是否无头（扫码登录需 false） |

## 运行

### Web 控制面板（推荐）

```bash
.venv/bin/python web.py
# 浏览器打开 http://127.0.0.1:8765
```

界面：启动/停止按钮 + 两账号卡片（角色/状态/计数）+ 回合/运行时长，每 2 秒自动刷新。

### 命令行

```bash
.venv/bin/python main.py
```

按 `config.json` 启动双账号协调循环，终端打印状态；Ctrl+C 停止。

## 模板重截（必需）

`templates/` 初始为空，bot 靠模板识别界面，**必须先重截**才能自动战斗。原版模板为微信端分辨率，浏览器下不适用。

```bash
# 1) 打开游戏（复用登录），人工导航到目标界面后输入名字截 canvas
.venv/bin/python capture_templates.py shot m0
# 2) 从截图裁剪模板（坐标为截图像素）
.venv/bin/python capture_templates.py crop screenshots/xxx.png skill-wyd.png 100 200 60 60
```

需覆盖：大厅/环球入口、环球挑战、在队标识、邀请/接受好友、准备、开始挑战、战斗中标识、技能图标、返回/继续/确定等。好友邀请相关模板名见 `bot.py` 中 `FRIEND_*` 常量（占位，需按真实 UI 校准）。

## 窗口大小

可自由调整浏览器窗口。截图会**归一化到 788×1400** 再匹配，点击坐标按 iframe 盒实时换算，故窗口大小不破坏识别与点击。窗口过小会降低原始清晰度、略降小图标识别率，建议中等以上尺寸。

## 常见问题

- **`Failed to create a ProcessSingleton ... Permission denied`**：进程被沙箱限制写桌面/profile。请在正常终端运行，或确保对 `storage/` 有写权限；并清理残留 `SingletonLock`。
- **停止时卡住 / `coroutine Barrier.abort never awaited`**：旧版 bug，已修复（abort 为协程需 await）。请拉取最新代码。
- **启动后中止「未定位到游戏」**：该账号未登录或游戏未加载完。先扫码登录、等待进大厅。
- **协调超时中止**：某账号未按预期入队/准备/结算（模板缺失或 UI 变化）。检查模板与 `phase_timeout`。

## 安全与隐私

- `storage/`（登录态）、`config.json`、`.venv/`、调试截图均已 gitignore，**不入库**。
- 克隆本仓库后需自建 `config.json` 并扫码登录才能运行。