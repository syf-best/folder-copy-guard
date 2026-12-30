# -*- coding: utf-8 -*-
# 发送一条测试通知并打印 guard.log 末尾几行；SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
import os

BASE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("vcg", os.path.join(BASE, "src", "vault_copy_guard.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m._send_notification("测试提醒", "这是一条来自 VaultCopyGuard 的测试消息")
log_path = os.path.join(BASE, "guard.log")
if os.path.exists(log_path):
    lines = open(log_path, encoding="utf-8", errors="ignore").read().splitlines()
    print("\n".join(lines[-4:]))