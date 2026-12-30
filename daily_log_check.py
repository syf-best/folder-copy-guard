# -*- coding: utf-8 -*-
# VaultCopyGuard 每日日志巡检（默认每天 15:00）：
# 对比 guard.log 的 sha256：无变化不提醒；有变化调用通知通道并汇总关键事件。
# Copyright (C) 2026 syf-best — SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import importlib.util
import json
import os
import time

BASE = os.path.dirname(os.path.abspath(__file__))
GUARD_LOG = os.path.join(BASE, "guard.log")
STATE = os.path.join(BASE, "log_check_state.json")
CHECK_LOG = os.path.join(BASE, "log_check.log")
KEY_WORDS = ("FS_TRIGGER", "READ_KILL", "LOCK", "CLEANUP_DELETED", "ACCOUNT_MISMATCH",
             "LOOP_ERR", "WATCHDOG", "TRIGGER", "ACCOUNT_OK")


def _log(s):
    try:
        with open(CHECK_LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + s + "\n")
    except Exception:
        pass


def _save_state(h, size):
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        json.dump({"hash": h, "size": size, "last_check": now}, open(STATE, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    except Exception as e:
        _log("state save err %s" % e)


def main():
    if not os.path.exists(GUARD_LOG):
        _log("guard.log missing, skip")
        return
    with open(GUARD_LOG, "rb") as f:
        data = f.read()
    cur_size = len(data)
    cur_hash = hashlib.sha256(data).hexdigest()
    st = {}
    try:
        if os.path.exists(STATE):
            st = json.load(open(STATE, encoding="utf-8"))
    except Exception:
        st = {}
    last_hash = st.get("hash")
    last_size = int(st.get("size", 0) or 0)
    if not last_hash:
        _save_state(cur_hash, cur_size)
        _log("baseline initialized size=%d (no notify)" % cur_size)
        return
    if cur_hash == last_hash:
        st["last_check"] = time.strftime("%Y-%m-%d %H:%M:%S")
        json.dump(st, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        _log("no change size=%d (no notify)" % cur_size)
        return
    new_raw = data[last_size:] if cur_size >= last_size else data
    new_text = new_raw.decode("utf-8", "ignore").strip()
    lines = [l for l in new_text.splitlines() if l.strip()]
    key_lines = [l for l in lines if any(k in l for k in KEY_WORDS)]
    detail = "guard.log 发生变化：新增 %d 行（上次巡检 %s）" % (len(lines), st.get("last_check", "?"))
    if key_lines:
        detail += "\n关键事件（最近 %d 条）：\n%s" % (min(10, len(key_lines)), "\n".join(key_lines[-10:]))
    elif lines:
        detail += "\n新增内容（最近 %d 条）：\n%s" % (min(10, len(lines)), "\n".join(lines[-10:]))
    try:
        spec = importlib.util.spec_from_file_location("vcg", os.path.join(BASE, "src", "vault_copy_guard.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m._send_notification("VaultCopyGuard 日志有变更", detail)
    except Exception as e:
        _log("notify error %s" % e)
    try:
        with open(GUARD_LOG, "rb") as f:
            data = f.read()
        cur_size = len(data)
        cur_hash = hashlib.sha256(data).hexdigest()
    except Exception:
        pass
    _save_state(cur_hash, cur_size)
    _log("changed new_lines=%d key_lines=%d -> notify attempted; state size=%d" % (
        len(lines), len(key_lines), cur_size))


if __name__ == "__main__":
    main()