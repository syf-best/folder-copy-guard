# VaultCopyGuard（目录防批量复制守护）

[English](README.en.md) | 简体中文 ｜ **国内镜像（Gitee）**：https://gitee.com/syf-best/folder-copy-guard ｜ **中文使用教程**：[docs/guide-zh.md](docs/guide-zh.md)

## 使用方案（先选一种）

- **普通用户（推荐）**：下载 Release 里的 `vault_copy_guard.exe`（GitHub Actions 自动构建）→ 复制 `config.example.json` 为 `config.json` → 管理员运行 `scripts\install.ps1`。详见 [docs/deployment.md 方案 A](docs/deployment.md)。
- **智能体辅助**：把仓库交给 Kimi Code / WorkBuddy / Codex 等，让它读 [AGENTS.md](AGENTS.md) 帮你生成配置、演练、看日志、调白名单；实时防护仍由独立常驻守护进程完成，不依赖智能体在线。
- **开发者 / 想审计源码**：`pip install -r requirements.txt` → `python src\vault_copy_guard.py --config config.json`，详见 [docs/deployment.md 方案 B](docs/deployment.md)。

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

![VaultCopyGuard banner](docs/social-preview.jpg)

一个轻量的 Windows 本地工具：监测受保护目录的**批量复制/批量读取/跨盘复制/打包压缩**，命中后可按配置**终止进程、锁屏、清理泄露副本、发送通知**，同时尽量不影响日常使用（Obsidian、Office、已授权智能体等）。

> 想找 **防止别人复制电脑文件/文件夹、防 U 盘拷贝、防小人顺手拷走资料** 的 Windows 工具？VaultCopyGuard 通过 ETW 实时监测非白名单进程批量读取受保护目录，命中即杀进程 / 锁屏 / 清理副本 / 通知，纯用户态、源码可读、GPLv3 开源。

**搜索关键词**：防止复制电脑文件、防止别人复制文件夹、防拷贝软件、目录防拷贝、文件夹防复制、防小人拷贝、防顺手复制、防同事拷走资料、防 U 盘拷走、Windows 防泄密工具、ETW 文件读取监测、DLP、批量复制拦截、知识库保护、Obsidian 防拷贝、剪贴板监听、跨盘复制检测、压缩包检测、GPLv3 开源安全工具。

> 保护对象不是只有 Obsidian：任何文件夹（知识库、项目资料、资料盘）都可以配置进 `protected_roots`。

## 功能

| 模块 | 说明 |
|---|---|
| 剪贴板守护 | 监听 `CF_HDROP`：复制整个受保护根目录，或复制其内超过 `md_threshold` 个 `.md` 时触发（可配 `delete` 删源文件、锁屏） |
| ETW 文件读取监测 | 基于 `pyetwkit` 订阅 Windows Kernel-File 事件：非白名单进程在 `etw_window_sec` 内打开 ≥ `etw_threshold` 个受保护文件即触发；常见拷贝工具（explorer/xcopy/7z/winrar 等）打开第 1 个文件即触发，杀进程 + 锁屏 +（可选）清理 |
| 文件系统守护 | 每秒统计受保护目录 `.md` 数量：目录消失或骤降 ≥ `fs_drop_threshold` → 锁屏，防同盘拖拽移走/批量删除 |
| 跨盘 watcher | 监听 C/D/E… 与可移动磁盘：出现受保护目录特征文件名（`cross_signal_names`，默认取根目录非通用名 `.md`）立即删除，30 秒内 ≥ `cross_lock_threshold` 次 → 锁屏 |
| 压缩包检测 | 新建 `.zip/.7z/.rar` 等：命中 ≥ `fs_drop_threshold` 个同名 `.md`，或文件名命中 `archive_name_keywords` → 删除压缩包 + 锁屏 |
| 触发后清理（可选） | `cleanup_after_trigger=true` 时，触发后扫描本机磁盘/桌面/下载/文档，删除 `cleanup_window_sec` 秒内新建的同名文件（默认关闭） |
| 通知 | 支持 SMTP、Server酱、PushPlus、WxPusher、企业微信机器人；`notify.json` 的 `enabled` 总开关即时生效 |
| 每日日志巡检 | 计划任务每天 15:00 对比 `guard.log` 哈希：有变化才发通知，无变化不打扰 |
| 白名单/账号绑定 |  `read_whitelist` 放行系统/自己；`trusted_apps` 可按账号探测（夸克 ucid、WorkBuddy 用户目录、Kimi JWT、Qwen 状态文件）把常用账号应用加入白名单，非常用账号登录触碰目录则撤销白名单并按未授权处理 |
| 看门狗 | 计划任务每分钟检查守护进程，不在则拉起 |

## 与类似项目 / 方案区别

- [dlprevent-dev/dlprevent](https://github.com/dlprevent-dev/dlprevent)：偏“文件外发监控”（拷到 U 盘、浏览器上传、粘贴到 AI 等），带服务端面板，部分能力属企业版；本项目专注**本地受保护目录批量读取/复制**，命中后立即杀进程 + 锁屏 + 可选清理 + 推送，零面板、轻量直接。
- [sarthakdeore265/PlugWarden](https://github.com/sarthakdeore265/PlugWarden)：U 盘白名单/审计/默认拒绝陌生存储设备；本项目不替代 U 盘管控，而是监控“谁在批量读取/复制受保护目录”，两者定位互补。
- [USBGuard/usbguard](https://github.com/USBGuard/usbguard)：Linux 下的 USB 设备管控守护进程，Windows 不适用。
- [BlockGuard](https://github.com/m2l33k/blockguard)：Windows 进程级文件访问 DLP（exe 路径/哈希/Authenticode/完整性白名单 + NTFS ACL），静态拦截更强；本项目是纯用户态 ETW 实时事件 + 锁屏/通知/诱饵/清理的轻量方案。
- [CopySec](https://pypi.org/project/copysec/)：只保护剪贴板读取，本项目把剪贴板监听作为其中一层。
- EaseFilter / 商用 DLP（Ping32、IP-guard 等）：内核 minifilter/SDK 或企业级方案，能力和成本都更高；本项目零驱动、源码可读、适合个人/小团队防顺手拷贝。
- **Windows 原生补充**：可移动磁盘“拒绝写入权限”策略、BitLocker/VeraCrypt 加密盘可与本项目叠加使用；本项目负责“碰受保护目录就拦截”，加密负责“文件被带走也打不开”。

**适合谁**：个人电脑/小团队里存放重要资料（知识库、标书、图纸、客户文件）的目录，想低成本防止同事/外人顺手拖走或批量拷走，又不想装驱动/企业 DLP 的场景。

## 安装与运行（Windows 10/11，需要管理员权限）

```powershell
# 1. 安装依赖（建议 Python 3.10+）
pip install -r requirements.txt

# 2. 准备配置（先编辑 protected_roots 等字段！）
copy config.example.json config.json
copy notify.example.json notify.json

# 3. 源码方式试运行（建议先用测试目录 + dry_run_lock=true 验证）
python src\vault_copy_guard.py --config config.json

# 4. 打包单文件 exe（可选）
powershell -ExecutionPolicy Bypass -File scripts\build.ps1

# 5. 注册开机自启看门狗 + 每日日志巡检并启动（管理员 PowerShell）
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
```

控制命令：

```powershell
vault_copy_guard.exe pause    # 暂停（写 paused.flag）
vault_copy_guard.exe resume   # 恢复
vault_copy_guard.exe status   # 查看状态/日志尾部
vault_copy_guard.exe stop     # 停止守护进程
```

## 配置说明（`config.json`）

| 字段 | 默认示例 | 说明 |
|---|---|---|
| `protected_roots` | `["D:\\ProtectedVault"]` | 受保护根目录列表（绝对路径） |
| `md_threshold` | 50 | 剪贴板复制/触发判定阈值（md 数量） |
| `delete` | false | 剪贴板触发时是否删除被复制源文件（危险，谨慎开启） |
| `lock` | true | 是否允许锁屏（`LockWorkStation`） |
| `dry_run_lock` | false | true 时只记日志不真正锁屏 |
| `fs_guard` / `fs_drop_threshold` | true / 50 | 目录 `.md` 数量骤降监测阈值 |
| `cross_guard` / `cross_lock_threshold` | true / 3 | 跨盘同名新文件拦截/锁屏阈值 |
| `idle_lock_minutes` | 0 | 空闲自动锁屏分钟数，0 关闭 |
| `read_guard` | false | 句柄采样兜底（开销大，默认关） |
| `etw_guard` / `etw_threshold` / `etw_window_sec` | true / 3 / 10 | ETW 读监测阈值与窗口 |
| `etw_fast_names` | 见示例 | 拷贝/压缩工具名：打开 1 个受保护文件即触发 |
| `read_whitelist` | 见示例 | 进程名白名单（小写） |
| `trusted_apps` | `[]` | 账号绑定应用列表，见下 |
| `cleanup_after_trigger` | false | 触发后清理本机泄露副本（危险，默认关闭） |
| `cleanup_scan_roots` | `[]` | 清理扫描根目录，空则自动扫本地盘+桌面/下载/文档/公共 |
| `cleanup_window_sec` | 60 | 只删创建时间在该秒数内的同名文件 |
| `cleanup_exclude_names` | `[]` | 清理额外排除的目录名 |
| `cross_signal_names` | `[]` | 跨盘信号文件名（小写 .md 文件名），空则自动取保护根目录非通用名 `.md` |
| `archive_name_keywords` | `[]` | 压缩包文件名命中这些关键词则触发（如 Obsidian 库可设为 `["obsidian"]`） |
| `archive_exclude_dirs` | `[]` | 压缩包监测排除目录 |

`trusted_apps` 示例（账号值请写你自己的，不要把真实值提交到仓库）：

```json
[
  {
    "name": "kimi",
    "exes": ["kimi-cu.exe", "kimi code.exe"],
    "probe": "kimi_userid",
    "allowed": ["<your-kimi-sub>"]
  }
]
```

内置 `probe` 支持：`quark_ucid`、`workbuddy_users`、`kimi_userid`、`qwen_account`；其他应用可在 `src/vault_copy_guard.py` 的 `_probe_account_value` / `_proc_trusted` 里扩展。

## 通知配置

编辑 `notify.json`（由 `notify.example.json` 复制），按需启用 `smtp` / `serverchan` / `pushplus` / `wxpusher` / `wecom` 任一通道；`enabled` 为总开关。测试：`python notify_test.py`；切换开关：`powershell -File notify_toggle.ps1`。

## 重要安全提示（务必阅读）

- **默认安全值**：`delete=false`、`cleanup_after_trigger=false`、`read_guard=false`；先在测试目录和 `dry_run_lock` 下验证，再对真实目录启用破坏性动作；
- 触发后会**终止进程/锁屏**，如果误判会影响你正在使用的程序；将你信任的软件加入 `read_whitelist` 或 `trusted_apps`；
- `cleanup_after_trigger` 会扫描磁盘并删除同名的近期新文件，**存在误删自己刚保存文件的风险**，只在确认必要时开启并控制 `cleanup_scan_roots`/`cleanup_window_sec`；
- 它**不能防**：管理员/离线拷盘、白名单程序被滥用、网络共享/网盘/聊天上传、截屏录屏、改配置停守护；需要更强保护请配合加密（BitLocker/7-Zip AES/加密容器）、NTFS 权限、备份和最小权限账户；
- 运行前确认符合当地法律和公司制度，仅用于保护你自己的数据/设备。

## 许可证

GNU General Public License v3.0 or later（GPL-3.0-or-later），见 [LICENSE](LICENSE)。

Copyright (C) 2026 syf-best

衍生作品必须保留原作者版权声明、许可证文本及本项目仓库链接：`https://github.com/syf-best/folder-copy-guard`；如修改后分发，请同时注明修改内容与日期。