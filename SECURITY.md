# 安全说明与威胁模型

VaultCopyGuard 是**本机防顺手复制/批量读取的辅助工具**，不是加密系统，也不是企业级 DLP 的替代品。

## 主要局限

- 以当前用户/管理员权限运行的进程可以停掉守护、改 `config.json`、结束 `vault_copy_guard`、甚至临时禁用计划任务；
- 白名单中的进程（例如 `python.exe`、`powershell.exe`、`node.exe` 等被放行的程序）如果被用来读取/打包受保护目录，默认不会触发；
- 跨盘 watcher 仅匹配 `cross_signal_names`（或保护根目录下的非通用名 `.md`）与新建压缩包；改名复制、网络共享（SMB）、网盘/聊天软件上传、屏幕录制/截屏、管理员离线拷盘不在拦截范围内；
- 压缩包检测对未知格式（如未安装 UnRAR、无 py7zr）只能按大小/文件名兜底，存在漏判与误判；
- 触发后的 `CLEANUP`（默认关闭）会删除本机同名新文件，存在误删自己刚创建文件的风险，开启前请评估。

## 安全默认值

- `config.example.json` 中 `delete`（剪贴板触发删源）默认 `false`；
- `cleanup_after_trigger` 默认 `false`；
- `read_guard`（句柄采样）默认 `false`，因为开销大且可能拖慢主循环；
- 建议先在测试目录 + `dry_run_lock=true` 或 `lock=false` 下验证，再对真实目录开启。

## 报告问题

提交 Issue 时请勿附带真实的账号标识（夸克 `ucid`、WorkBuddy UUID、Kimi token/`sub`、邮箱、SMTP 授权码等）与真实 `guard.log` 路径信息。