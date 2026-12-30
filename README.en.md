# VaultCopyGuard — Windows Folder Anti-Bulk-Copy Guard

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

A lightweight local Windows tool that monitors a protected folder (or multiple folders) for **bulk copying / bulk file reading / cross-drive copying / archive packing**, and on detection can **terminate the process, lock the screen, clean up leaked copies and send notifications** according to configuration — while trying not to affect normal use (Obsidian, Office, authorized AI agents, etc.).

> This is a local anti-copy / DLP-style helper, not encryption and not an enterprise DLP replacement. See [SECURITY.md](SECURITY.md) for limitations.

## Features

| Module | Description |
|---|---|
| Clipboard guard | Watches `CF_HDROP`: copying a whole protected root or more than `md_threshold` `.md` files inside it triggers (optional `delete`, lock screen) |
| ETW file-read monitor | Uses `pyetwkit` Kernel-File events: non-whitelisted process opening ≥ `etw_threshold` protected files within `etw_window_sec` triggers; common copy/archive tools (explorer/xcopy/7z/winrar...) trigger on the first protected file; kills process + locks screen + optional cleanup |
| Filesystem guard | Counts `.md` files under protected roots every second: root gone or drop ≥ `fs_drop_threshold` → lock screen |
| Cross-drive watcher | Watches C/D/E… and removable drives for signal filenames (`cross_signal_names`, defaults to non-generic root `.md`); deletes new copies on arrival, ≥ `cross_lock_threshold` attempts in 30s → lock screen |
| Archive detection | New `.zip/.7z/.rar` containing ≥ `fs_drop_threshold` matching `.md` names, or filename matching `archive_name_keywords` → delete archive + lock screen |
| Post-trigger cleanup (optional) | When `cleanup_after_trigger=true`, scans local drives/Desktop/Downloads/Documents and deletes same-name files created within `cleanup_window_sec` seconds (disabled by default) |
| Notifications | SMTP, ServerChan, PushPlus, WxPusher, WeCom webhook; `notify.json` `enabled` is a live master switch |
| Daily log check | Scheduled task at 15:00 compares `guard.log` SHA-256: notifies only when changed |
| Whitelist / account binding | `read_whitelist` for system / own apps; `trusted_apps` binds allowed account identities (Quark ucid, WorkBuddy user dirs, Kimi JWT sub, Qwen status file) — switching to another account revokes the whitelist |
| Watchdog | Scheduled task checks every minute and restarts the guard if missing |

## Installation (Windows 10/11, Administrator required)

```powershell
pip install -r requirements.txt
copy config.example.json config.json
copy notify.example.json notify.json
# Edit protected_roots in config.json first!
python src\vault_copy_guard.py --config config.json   # try with a test folder + dry_run_lock=true first
powershell -ExecutionPolicy Bypass -File scripts\build.ps1       # optional single exe
powershell -ExecutionPolicy Bypass -File scripts\install.ps1     # admin: scheduled tasks + start
```

Control: `vault_copy_guard.exe pause | resume | status | stop`.

## Safety notes

- Safe defaults in `config.example.json`: `delete=false`, `cleanup_after_trigger=false`, `read_guard=false`. Test in a scratch folder with `dry_run_lock=true` before using on real data.
- Triggers kill processes and lock the screen; add trusted apps to `read_whitelist` or `trusted_apps` to avoid false positives.
- Post-trigger cleanup can delete newly created files with the same names; keep it off unless needed.
- Cannot defend against administrators/offline disk cloning, whitelisted processes being abused, network shares/cloud upload, screen capture, or modifying config/stopping the guard. Pair with encryption (BitLocker/7-Zip AES/encrypted containers), NTFS ACLs, backups and least-privilege accounts.
- Use only on your own devices/data and in compliance with local laws and company policies.

## Configuration

See `config.example.json` and comments in `README.md` (Chinese). Key fields: `protected_roots`, `md_threshold`, `delete`, `lock`, `dry_run_lock`, `fs_guard`, `cross_guard`, `etw_guard`, `etw_threshold`, `etw_window_sec`, `read_whitelist`, `trusted_apps`, `cleanup_after_trigger`, `cleanup_window_sec`, `cross_signal_names`, `archive_name_keywords`.

## Similar projects

- [BlockGuard](https://github.com/m2l33k/blockguard): Windows process-level file-access DLP (path/hash/Authenticode/integrity allowlist + NTFS ACL); VaultCopyGuard is pure user-mode ETW-based monitoring with lock-screen/notifications/decoy/cleanup.
- [CopySec](https://pypi.org/project/copysec/): clipboard protection only.
- EaseFilter / commercial DLP (Ping32, IP-guard, etc.): kernel minifilter / enterprise suites; VaultCopyGuard is driver-free, readable and lightweight for personal/small-team use.

## License

GNU General Public License v3.0 or later (GPL-3.0-or-later), see [LICENSE](LICENSE).

Copyright (C) 2026 syf-best. Derivative works must retain the original copyright notice, license text and repository link: `https://github.com/syf-best/vault-copy-guard`. If you distribute modifications, mark changes and dates.