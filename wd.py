# -*- coding: utf-8 -*-
# VaultCopyGuard Watchdog — 计划任务每分钟调用，发现守护进程不在即拉起。
# Copyright (C) 2026 syf-best — SPDX-License-Identifier: GPL-3.0-or-later
"""看门狗：由 pythonw 运行（无控制台），子进程一律 CREATE_NO_WINDOW，避免任务栏闪黑框。"""
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(BASE, "vault_copy_guard.exe")
SRC = os.path.join(BASE, "src", "vault_copy_guard.py")
CONFIG = os.path.join(BASE, "config.json")
LOG = os.path.join(BASE, "guard.log")
PROC_NAME = "vault_copy_guard.exe"
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
DETACHED_NO_WINDOW = 0x00000008 | 0x08000000


def log(s):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time_stamp() + s + "\n")
    except Exception:
        pass


def time_stamp():
    import time
    return time.strftime("%Y-%m-%d %H:%M:%S ")


def is_running():
    try:
        import psutil
        me = os.getpid()
        for p in psutil.process_iter(["name"]):
            try:
                if p.pid != me and (p.info.get("name") or "").lower() == PROC_NAME:
                    return True
            except Exception:
                pass
        # 源码方式运行时检查 python/pythonw 命令行
        for p in psutil.process_iter(["name", "cmdline"]):
            try:
                if p.pid == me:
                    continue
                if "python" in (p.info.get("name") or "").lower():
                    cmd = " ".join(p.info.get("cmdline") or []).lower()
                    if "vault_copy_guard.py" in cmd:
                        return True
            except Exception:
                pass
        return False
    except Exception:
        pass
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq " + PROC_NAME, "/NH"],
                             capture_output=True, creationflags=NO_WINDOW).stdout.decode("gbk", "ignore")
        return PROC_NAME in out.lower()
    except Exception:
        return True


def start():
    if os.path.isfile(EXE):
        subprocess.Popen([EXE, "--config", CONFIG], cwd=BASE,
                         creationflags=DETACHED_NO_WINDOW, close_fds=True)
    elif os.path.isfile(SRC):
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        runner = pyw if os.path.isfile(pyw) else sys.executable
        subprocess.Popen([runner, SRC, "--config", CONFIG], cwd=BASE,
                         creationflags=DETACHED_NO_WINDOW, close_fds=True)
    else:
        log("WATCHDOG missing exe/src")
        return
    log("WATCHDOG restarted VaultCopyGuard")


try:
    if not is_running():
        start()
except Exception as e:
    log("WATCHDOG err %s" % e)