# 30 秒演示视频/动图录制脚本

> 录制时务必使用测试目录（例如 `D:\DemoVault` 放几个假 `.md` 文件），不要露出真实 OB/个人资料；为避免真锁屏，可先把 `dry_run_lock` 设为 `true` 仅看日志，或准备好解锁密码/指纹。

1. **0–5 秒**：展示 `D:\DemoVault` 文件夹（里面有几个测试 `.md`），说明：这里配置为 `protected_roots`，VaultCopyGuard 正在后台运行。
2. **5–15 秒**：打开资源管理器，选中整个 `DemoVault` 或 50+ 个 `.md`，按 `Ctrl+C` / 拖到桌面/其他盘。
3. **15–20 秒**：画面立刻锁屏（或切到 `guard.log` 显示 `FS_TRIGGER ... READ_KILL ... LOCK called result=1`，再展示 `guard.log` 里的 `CLEANUP_DELETED`）。
4. **20–30 秒**：展示 `notification` 手机/邮箱提醒截图 + 结尾字幕：`VaultCopyGuard — Windows 文件夹防拷贝守护 / GPLv3 开源 / github.com/syf-best/folder-copy-guard`。

配文建议（中文）：
> 别人一拖走文件夹就锁屏：Windows 本地目录防批量复制工具 VaultCopyGuard 开源了。ETW 实时监测批量读取，命中即杀进程+锁屏+可选清理副本+推送提醒，支持白名单应用和账号绑定。

配文建议（English）：
> Drag my folder away and the screen locks instantly. VaultCopyGuard is a lightweight Windows folder anti-copy guard using ETW read monitoring — kill process + lock screen + optional cleanup + notifications. GPLv3, open source.