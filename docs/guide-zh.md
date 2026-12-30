# VaultCopyGuard 中文使用教程

> 国内镜像：https://gitee.com/syf-best/folder-copy-guard
> 主仓库：https://github.com/syf-best/folder-copy-guard

VaultCopyGuard 是一个 Windows 本地工具：保护你指定的一个或多个文件夹，别人（或某些程序）批量读取、拖拽复制、跨盘拷走、打包压缩时，按配置**终止进程、锁屏、清理泄露副本、发通知**。

适合：个人电脑/小团队的重要资料目录，比如知识库、标书、图纸、客户文件、合同台账等。

---

## 一、5 分钟快速开始

### 1. 准备

- Windows 10 / 11（需要管理员权限，ETW 与计划任务需要）
- Python 3.10+
- 先把仓库下载到本地（二选一）：

```powershell
# GitHub
git clone https://github.com/syf-best/folder-copy-guard.git

# 国内 Gitee 镜像（更快）
git clone https://gitee.com/syf-best/folder-copy-guard.git
```

也可以直接在网页点 `Code → Download ZIP` / Gitee 的“克隆/下载 → 下载ZIP”。

### 2. 安装依赖

```powershell
cd folder-copy-guard
pip install -r requirements.txt
```

### 3. 建配置文件

```powershell
copy config.example.json config.json
copy notify.example.json notify.json
```

打开 `config.json`，至少改 `protected_roots`：

```json
"protected_roots": [
  "D:\\我的知识库",
  "E:\\投标资料"
]
```

> 路径要用双反斜杠 `\\` 或正斜杠 `/`；不要直接把真实配置提交到 GitHub/Gitee。

### 4. 先用演练模式验证（重要）

先新建一个测试目录（比如 `D:\DemoVault` 放几个假 `.md`），把 `protected_roots` 指向它，并设置：

```json
"dry_run_lock": true,
"delete": false,
"cleanup_after_trigger": false
```

然后前台运行：

```powershell
python src\vault_copy_guard.py --config config.json
```

另开资源管理器：复制整个测试目录 → 观察 `guard.log` 是否出现 `FS_TRIGGER` / `LOCK skipped (dry_run_lock or lock=false)`。验证无误后再改回 `dry_run_lock: false` 并指向真实目录。

### 5. 正式安装（开机自启 + 看门狗 + 每日日志巡检）

先打包单文件 exe（可选但推荐）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

再以**管理员 PowerShell** 运行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
```

会创建两个计划任务：
- `VaultCopyGuard_Watchdog`：每分钟检查守护进程，不在就拉起
- `VaultCopyGuard_LogCheck_Daily`：每天 15:00 检查 `guard.log`，有变化才通知

---

## 二、常用控制命令

```powershell
vault_copy_guard.exe pause    # 暂停保护（写 paused.flag）
vault_copy_guard.exe resume   # 恢复保护
vault_copy_guard.exe status   # 查看进程/暂停状态与日志尾部
vault_copy_guard.exe stop     # 停止守护进程
```

源码运行时等价命令：

```powershell
python src\vault_copy_guard.py pause --config config.json
python src\vault_copy_guard.py resume --config config.json
python src\vault_copy_guard.py status --config config.json
python src\vault_copy_guard.py stop --config config.json
```

> 暂停保护期间不受保护，确需复制/迁移受保护目录时先暂停，完成后立即恢复。

---

## 三、配置怎么填（重点字段）

| 字段 | 建议值 | 说明 |
|---|---|---|
| `protected_roots` | 你的真实目录 | 支持多个目录，绝对路径 |
| `md_threshold` | 50 | 剪贴板一次复制超过多少个 `.md` 触发；按你的目录 md 数量调整 |
| `delete` | `false` | 是否删除被复制**源文件**，默认关闭；开启有风险 |
| `lock` | `true` | 触发后是否锁屏 |
| `dry_run_lock` | 演练时 `true`，正式 `false` | 只记日志不真锁屏 |
| `fs_guard` / `fs_drop_threshold` | `true` / 50 | 目录 `.md` 数量骤降或目录消失时锁屏 |
| `cross_guard` / `cross_lock_threshold` | `true` / 3 | 其他盘出现受保护目录特征文件名时删除，30 秒 ≥3 次锁屏 |
| `etw_guard` / `etw_threshold` / `etw_window_sec` | `true` / 3 / 10 | 非白名单进程 10 秒内打开 3 个受保护文件即触发 |
| `etw_fast_names` | 默认拷贝工具列表 | explorer/xcopy/7z/winrar 等打开第 1 个即触发 |
| `read_whitelist` | 系统进程 + 你自己信任的软件 | 放行的进程名（小写），如 `obsidian.exe`、`winword.exe` |
| `trusted_apps` | 按需 | 支持常用账号绑定（夸克/WorkBuddy/Kimi/QwenWork），非常用账号登录触碰目录会撤销白名单 |
| `cleanup_after_trigger` | `false` | 触发后自动删掉刚复制到别处的同名文件；可能误删自己刚建的同名文件，慎用 |
| `archive_name_keywords` | `[]` 或 `["obsidian"]` | 压缩包文件名命中关键词就当作可疑压缩包 |
| `cross_signal_names` | `[]` | 跨盘匹配的特征 `.md` 文件名，空则自动取受保护目录根目录非通用名 `.md` |

### 只保护普通文件夹（不是知识库/没有 md）怎么办？

- 把 `md_threshold` 调小（例如 1）；
- 把 `md_threshold` / `fs_drop_threshold` 理解成文件数阈值目前只统计 `.md`，非 md 文件主要靠 **ETW 读取监测**（`etw_threshold`）；把 `etw_threshold` 调低，比如 2；
- 跨盘 watcher 依赖根目录存在特征 `.md`，没有的话建议配置 `cross_signal_names` 或依靠 ETW + 剪贴板守护。

### 怎么加白名单，避免自己常用软件被误锁？

- 把软件进程名（任务管理器→详细信息里的 exe 名，小写）加到 `read_whitelist`，例如 `winword.exe`、`excel.exe`、`obsidian.exe`；
- 或配置 `trusted_apps` 绑定账号，只有常用账号登录时才放行；
- 改完重启守护或等 2 秒账号复查生效。

---

## 四、通知配置

编辑 `notify.json`，启用任一通道并把 `enabled` 设为 `true`：

- `smtp`：QQ 邮箱等 SMTP（主机、端口、账号、授权码、收件手机邮箱）
- `serverchan`：Server 酱 SendKey
- `pushplus`：PushPlus token
- `wxpusher`：WxPusher appToken + UID
- `wecom`：企业微信群机器人 webhook

测试：

```powershell
python notify_test.py
```

临时开关：

```powershell
powershell -ExecutionPolicy Bypass -File notify_toggle.ps1
```

---

## 五、常见问题 FAQ

**Q1：为什么我复制文件没有触发？**
- 是否 `pause` 了（看 `paused.flag` 是否存在）；
- 复制的是否在 `protected_roots` 里；
- `.md` 数量是否超过 `md_threshold`；或是否有 `read_whitelist`/`trusted_apps` 放行了该程序；
- 跨盘复制只认 `cross_signal_names`/根目录特征 `.md`；
- ETW 是否启动失败（看 `guard.log` 有没有 `ETW init err`，通常是没有管理员权限或 pyetwkit 未安装）。

**Q2：会不会误锁屏/误杀我自己用的软件？**
会——这套机制按“非白名单进程批量读取”判断。把常用软件加入 `read_whitelist` / `trusted_apps`；先用 `dry_run_lock=true` 试跑观察日志；发现误报看 `guard.log` 的 `name=` 字段把进程加白名单。

**Q3：触发后真的会删我文件吗？**
- `delete=false`（默认）时剪贴板触发**不删源文件**；
- `cleanup_after_trigger=false`（默认）时不清理副本；
- 只有显式开启对应开关才删除，且 `cleanup_window_sec` 默认只删 60 秒内新建的同名文件。

**Q4：能防 U 盘拷走吗？**
- 能拦一部分：ETW 读取监测会在进程读取受保护文件时杀进程+锁屏，跨盘 watcher 会删除出现在 U 盘的同名特征文件；
- 不能 100%：如果先暂停保护、用白名单程序、离线拆盘、网盘上传、截屏录屏，这套拦不住；
- 建议叠加：Windows 组策略“可移动磁盘拒绝写入” + BitLocker/VeraCrypt 加密。

**Q5：会不会被杀毒软件报毒？**
这是带“杀进程/锁屏/监听剪贴板/看门狗”的安全工具，可能被启发式误报。请从源码自行构建 exe 或加入杀软信任；不要直接从陌生来源下载 exe。

**Q6：怎么卸载？**
管理员 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1
```

然后删除目录即可；如需恢复 U 盘/策略，按你之前做的改动改回。

**Q7：能保护多个盘/多个文件夹吗？**
可以，`protected_roots` 填多个绝对路径；跨盘 watcher 会自动监听本机固定盘与可移动盘。

**Q8：它和加密盘/企业 DLP 有什么区别？**
VaultCopyGuard 是轻量本机防顺手拷贝：零驱动、源码可读、GPLv3；不替代 BitLocker/VeraCrypt（防文件被带走后打开）、也不替代企业 DLP 的全链路审计。

---

## 六、安全边界与合规

- 仅用于保护你自己的数据/设备，遵守当地法律与公司制度；
- 不能防：管理员权限滥用、离线拷盘、白名单程序被滥用、网络共享/网盘/聊天上传、截屏录屏、停守护改配置；
- 使用前先备份重要数据，并在测试目录验证；详见 [SECURITY.md](../SECURITY.md)。