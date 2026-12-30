# AGENTS.md — 给 AI 智能体的接入说明

本仓库 `VaultCopyGuard` 是 Windows 本地目录防批量复制守护。  
你（AI 智能体）可以帮用户完成**配置生成、安全演练、安装部署、日志排查、白名单调整**；**不要**把实时防护交给一个临时 Python 进程或智能体会话本身——守护必须独立常驻（`vault_copy_guard.exe` 或 `pythonw src\vault_copy_guard.py` + 计划任务看门狗）。

## 硬性安全规则

1. 未得到用户明确确认前，**不要**把 `delete` 设为 `true`、**不要**把 `cleanup_after_trigger` 设为 `true`；
2. 首次配置必须用 `dry_run_lock: true` 在**测试目录**演练，不要拿用户真实受保护目录做首次触发测试；
3. 不要修改/删除用户受保护目录里的文件；不要提交 `config.json`、`notify.json`、`guard.log`、`*.exe`、`build/`；
4. 不要把用户的真实账号标识（夸克 ucid、WorkBuddy UUID、Kimi JWT sub、邮箱、SMTP 授权码）写入任何仓库文件；
5. 不要长时间 `pause` 保护；复制/迁移完成后立刻 `resume`；
6. 执行安装/卸载/计划任务操作前确认当前有管理员权限；修改注册表/系统设置必须先征得用户同意。

## 快速流程

### 1. 读取现状
- `config.example.json`：全部字段及示例
- `docs/deployment.md`：三种使用方案（exe / 源码 / 智能体辅助）
- `docs/guide-zh.md`：中文使用教程与 FAQ
- `SECURITY.md`：能力边界与风险声明

### 2. 生成配置
向用户确认：要保护哪些目录、是否有 Obsidian/Word/智能体等需要放行的程序、是否需要通知。  
从 `config.example.json` 复制为 `config.json`，只改必要字段：
- `protected_roots`：用户目录绝对路径，多目录用数组；
- `dry_run_lock: true`、`delete: false`、`cleanup_after_trigger: false`；
- `read_whitelist` / `trusted_apps`：把用户常用软件按需放行（`trusted_apps` 的 `allowed` 让用户自己填或从本机配置读取，不要写入仓库）。

### 3. 安全演练
- 建一个测试目录（例如 `%TEMP%\vcg-demo`）放几个假 `.md`，临时指向它；
- 前台运行 `python src\vault_copy_guard.py --config config.json`，另开窗口复制测试目录，观察 `guard.log`；也可用 `python src\vault_copy_guard.py status --config config.json` 看状态/日志尾部；
- 触发后确认日志出现 `FS_TRIGGER` 且 `LOCK skipped (dry_run_lock or lock=false)`；
- 演练完毕恢复真实 `config.json` 并设 `dry_run_lock: false`。

### 4. 安装 / 控制
```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1     # 管理员
powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1
vault_copy_guard.exe pause | resume | status | stop
```
源码方式：`python src\vault_copy_guard.py pause --config config.json` 等。

### 5. 排障
看 `guard.log` 关键词：
- `FS_TRIGGER reason=etw-bulk-read pid=... name=...`：非白名单进程批量读；把 `name` 对应进程加白名单（如果是可信软件）；
- `ACCOUNT_MISMATCH app=...`：账号不匹配，确认用户常用账号或补 probe；
- `ETW init err`：缺少管理员权限或 `pyetwkit` 未安装；
- `LOOP_ERR`：主循环异常，保留日志给维护者；
- `CLEANUP_DELETED`：触发后清理删除了同名文件（仅当用户开启 `cleanup_after_trigger` 时出现）。

### 6. 智能体自身接入
如需智能体读取受保护目录进行检索，把用户常用智能体加白名单：
- `read_whitelist`：放 exe 名（如 `kimi-cu.exe`、`kimi code.exe`、`workbuddy-app.exe`）；
- 或 `trusted_apps` 绑定账号：`probe` 可选 `quark_ucid` / `workbuddy_users` / `kimi_userid` / `qwen_account`；
- `rg.exe` 的路径规则在 `src/vault_copy_guard.py` 的 `_proc_trusted` 中扩展。

详细使用方案见 `docs/deployment.md`。