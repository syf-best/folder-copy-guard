# 使用方案与部署指南（deployment）

VaultCopyGuard 有三种使用方式，按你的角色选一种即可：

| 方案 | 适合谁 | 运行方式 | 是否需要 Python | 推荐度 |
|---|---|---|---|---|
| A. exe + 安装脚本 | 普通个人用户 | 后台常驻 `vault_copy_guard.exe` + 计划任务看门狗 | 否 | ⭐ 推荐 |
| B. 源码运行 | 开发者 / 想审计代码 | `pythonw src\vault_copy_guard.py --config config.json` | 是 | 备选 |
| C. 智能体辅助安装/配置/排障 | 已装 Kimi Code / WorkBuddy / Codex 等智能体 | 仍由 exe 或 Python 常驻；智能体只负责配置、演练、看日志 | 视 A/B | 搭配使用 |

> 关键原则：**实时防护必须由独立常驻的守护进程完成**，不能依赖智能体在线时才运行。智能体只是“安装工/运维助手”，用来帮你生成配置、演练、看日志、调白名单。

---

## 方案 A：普通用户（推荐）——下载 exe 直接用

### 1. 获取 exe

优先从 GitHub Release 下载自动构建的 `vault_copy_guard.exe`（见 Releases 页面；工作流 `.github/workflows/build-windows.yml` 在打 tag 时自动构建并挂附件）。

也可以自己构建（更放心）：

```powershell
pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

> 说明：exe 是 PyInstaller 未签名单文件，Windows SmartScreen/杀毒软件可能提示“未知发布者”；这是此类安全工具常见误报。可自行用源码构建比对，或添加信任。不要从非官方渠道下载别人改过的 exe。

### 2. 首次配置

```powershell
copy config.example.json config.json
copy notify.example.json notify.json
notepad config.json
```

至少改 `protected_roots`（支持多个绝对路径）：

```json
"protected_roots": [
  "D:\\我的知识库",
  "E:\\投标资料"
]
```

首次务必保持安全值：`delete=false`、`cleanup_after_trigger=false`、`dry_run_lock=true`。

### 3. 建测试目录演练

1. 新建 `D:\DemoVault`，放几个假的 `.md` 文件；
2. 把 `protected_roots` 临时指向 `D:\DemoVault`；
3. 前台运行日志观察：

```powershell
.\vault_copy_guard.exe status
```

或用源码运行 `python src\vault_copy_guard.py --config config.json`，复制测试目录，看 `guard.log` 是否出现 `FS_TRIGGER` / `LOCK skipped (dry_run_lock...)`。

> 也可以临时把 `md_threshold` 调成 1，便于一次复制就触发验证；验证后改回 50。

### 4. 正式安装

先确认 `config.json` 已改成真实目录且 `dry_run_lock=false`，然后**管理员 PowerShell**：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
```

会创建：
- `VaultCopyGuard_Watchdog`：每分钟检查守护进程，不在就拉起
- `VaultCopyGuard_LogCheck_Daily`：每天 15:00 比较 `guard.log` 哈希，有变化才通知

### 5. 日常控制

```powershell
vault_copy_guard.exe pause    # 暂停（迁移/备份受保护目录前先暂停）
vault_copy_guard.exe resume   # 恢复
vault_copy_guard.exe status   # 查看状态 + 日志尾部
vault_copy_guard.exe stop     # 停止守护（计划任务一分钟内可能拉起，彻底停请用 uninstall）
```

---

## 方案 B：开发者——源码运行

```powershell
pip install -r requirements.txt
copy config.example.json config.json
# 编辑 config.json
python src\vault_copy_guard.py --config config.json
```

后台无窗口运行（不打包 exe）：

```powershell
pythonw src\vault_copy_guard.py --config config.json
```

或者按方案 A 的 `scripts\install.ps1` 使用 Python 方式注册计划任务（看门狗会自动识别 `src\vault_copy_guard.py`）。

适合：想自己改阈值/白名单规则、审计代码、给新智能体加账号探测适配器的人。

---

## 方案 C：智能体辅助（Kimi Code / WorkBuddy / Codex / 通义等）

### 智能体做什么 / 不做什么

智能体可以：
- 读取 `config.example.json` 和你的需求，生成 `config.json`（受保护目录、阈值、白名单、通知配置）；
- 建测试目录并在 `dry_run_lock=true` 下做演练；
- 读取 `guard.log`，定位误报进程（`name=` 字段），把它加入 `read_whitelist` 或 `trusted_apps`；
- 帮你执行 `install.ps1`、`pause/resume/status/stop`、构建 exe；
- 读取 `docs/guide-zh.md` 回答配置问题。

智能体**不参与实时拦截**：它关掉/离线/崩溃都不影响守护进程；也不要用智能体的临时脚本来代替常驻守护。

### 把仓库交给智能体时可直接用的指令

中文示例：

> 读一下这个仓库的 `AGENTS.md` 和 `docs/deployment.md`。我要保护 `D:\我的知识库`，先给我生成 `config.json`，用 `dry_run_lock=true` 建测试目录演练，确认能触发后再帮我安装看门狗；我的常用软件是 Obsidian、Word、Kimi Code，帮我把它们加白名单，不要开启 delete 和 cleanup。

English example:

> Read AGENTS.md and docs/deployment.md in this repo. Help me protect D:\Vault on Windows: generate config.json with dry_run_lock=true first, run a safe test, then install the watchdog. Add Obsidian/Word/Kimi Code to the whitelist; keep delete and cleanup disabled.

### 智能体自己的白名单

如果智能体需要读取受保护目录（例如检索 OB 知识库）：
- 普通程序名：把 `kimi-cu.exe` / `kimi code.exe` / `workbuddy-app.exe` 等加到 `read_whitelist` 或 `trusted_apps`；
- 账号绑定：在 `config.json` 的 `trusted_apps` 里填 `probe`（`quark_ucid` / `workbuddy_users` / `kimi_userid` / `qwen_account`）和你的 `allowed` 值，非常用账号登录触碰目录会被撤销白名单；
- 搜索工具：Kimi Code 自带 `.kimi-code\bin\rg.exe` 已按账号联动放行；其他智能体自带 `rg.exe` 可按 `src/vault_copy_guard.py` 的 `_proc_trusted` 扩展。

---

## 场景配置示例

### 场景 1：Obsidian / 知识库目录保护

```json
{
  "protected_roots": ["D:\\ObsidianVault"],
  "md_threshold": 50,
  "etw_guard": true,
  "etw_threshold": 3,
  "etw_window_sec": 10,
  "read_whitelist": ["obsidian.exe", "python.exe", "pythonw.exe", "pwsh.exe", "powershell.exe"],
  "trusted_apps": [],
  "archive_name_keywords": ["obsidian"],
  "delete": false,
  "cleanup_after_trigger": false,
  "dry_run_lock": false
}
```

### 场景 2：标书 / 图纸 / 客户资料（多目录 + 通知）

```json
{
  "protected_roots": ["D:\\投标资料", "E:\\客户文件"],
  "md_threshold": 20,
  "etw_guard": true,
  "etw_threshold": 3,
  "cross_guard": true,
  "fs_guard": true,
  "fs_drop_threshold": 20,
  "cleanup_after_trigger": false,
  "lock": true,
  "dry_run_lock": false
}
```

通知通道在 `notify.json` 配置（QQ 邮箱 SMTP / Server酱 / PushPlus / WxPusher / 企业微信），详见 `docs/guide-zh.md`。

### 场景 3：多智能体工作站（Obsidian + Kimi Code + WorkBuddy + 夸克）

- 保留 `read_whitelist` 基础系统项；
- 用 `trusted_apps` 绑定各智能体常用账号（`allowed` 填自己的值，不要提交到仓库）；
- 智能体升级换了进程名/账号文件时看 `guard.log` 的 `ACCOUNT_MISMATCH` 或 `FS_TRIGGER name=`，补对应 exe 或 probe。

---

## 常见部署问题

**Q：电脑重启后还需要手动启动吗？**
`install.ps1` 创建了 `VaultCopyGuard_Watchdog` 计划任务，每分钟检查并拉起；`config.json` 或任务未创建时不会生效。

**Q：为什么我不建议直接把本机编译的 exe 当唯一发布？**
未签名 exe 会被 SmartScreen/杀软报“未知发布者”，且不同机器/依赖编译结果不同；推荐由 GitHub Actions 自动构建 Release 附件，用户也可按 `scripts/build.ps1` 本地复现。

**Q：能不能让智能体一直“盯着”？**
不建议。实时监测由守护进程的 ETW/剪贴板/文件系统/跨盘线程完成；智能体在线才有防护是伪防护。智能体离线时看门狗（Windows 计划任务）仍会拉起守护进程。

**Q：临时要迁移/备份受保护目录怎么办？**
先 `pause`，完成复制/备份后立刻 `resume`；迁移前先备份，再确认保护已恢复。

更多配置字段和 FAQ 见 [guide-zh.md](guide-zh.md)，安全限制见 [SECURITY.md](../SECURITY.md)。