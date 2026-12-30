# -*- coding: utf-8 -*-
# VaultCopyGuard — Windows 受保护目录防批量复制守护
# Copyright (C) 2026 syf-best
# SPDX-License-Identifier: GPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""VaultCopyGuard — 受保护目录防批量复制守护（Windows）：
多重监测：剪贴板复制、ETW 文件读取、目录文件数突变、跨盘同名文件、压缩包打包。
命中规则后可按配置终止进程 / 锁屏 / 清理泄露副本 / 发送通知。
用法：
  vault_copy_guard.exe [--config <config.json>]     启动守护（隐藏）
  vault_copy_guard.exe pause | resume | status | stop
"""
import os
import sys
import time
import json
import struct
import zipfile
import ctypes
import shutil
import subprocess
import threading
import urllib.request
import urllib.parse
import smtplib
from email.mime.text import MIMEText
from email.header import Header
from collections import deque
from ctypes import wintypes

try:
    import pyetwkit
    import psutil
    ETW_AVAILABLE = True
except Exception:
    pyetwkit = None
    psutil = None
    ETW_AVAILABLE = False

if getattr(sys, "frozen", False):
    BASE = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LOG = os.path.join(BASE, "guard.log")
PAUSED = os.path.join(BASE, "paused.flag")
PIDFILE = os.path.join(BASE, "guard.pid")
DEFAULT_CONFIG = os.path.join(BASE, "config.json")

user32 = ctypes.windll.user32
shell32 = ctypes.windll.shell32
kernel32 = ctypes.windll.kernel32
CF_HDROP = 15

# 避免双击/暂停时弹黑框（--noconsole 的 exe 里 print 无害）
_STATUS_LINES = []


def out(s):
    _STATUS_LINES.append(str(s))
    try:
        print(s)
    except Exception:
        pass


def flush_status():
    try:
        with open(os.path.join(BASE, "status.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(_STATUS_LINES) + "\n")
    except Exception:
        pass


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except Exception:
        pass


# ============ 触发提醒（邮箱 / 微信 / QQ 推送；开关由 notify.json 的 enabled 控制，改完即时生效） ============
NOTIFY_FILE = os.path.join(BASE, "notify.json")
NOTIFY_STATE = {"last": 0.0, "lock": threading.Lock()}


def _notify_async(subject, detail):
    try:
        threading.Thread(target=_send_notification, args=(subject, detail), daemon=True).start()
    except Exception:
        pass


def _send_notification(subject, detail):
    try:
        if not os.path.exists(NOTIFY_FILE):
            return
        with open(NOTIFY_FILE, encoding="utf-8-sig") as f:
            cfg = json.load(f)
        if not cfg.get("enabled"):
            log("NOTIFY skipped (switch off)")
            return
        now = time.time()
        with NOTIFY_STATE["lock"]:
            if now - NOTIFY_STATE["last"] < 15.0:
                return
            NOTIFY_STATE["last"] = now
        text = "[VaultCopyGuard] %s\n时间: %s\n%s" % (subject, time.strftime("%Y-%m-%d %H:%M:%S"), detail)
        title = "[VaultCopyGuard] %s" % subject
        ch = cfg.get("channels") or {}
        tried = 0
        for name in ("smtp", "serverchan", "pushplus", "wxpusher", "wecom"):
            c = ch.get(name) or {}
            if not c.get("enabled"):
                continue
            tried += 1
            try:
                if name == "smtp":
                    host = c.get("host") or "smtp.qq.com"
                    port = int(c.get("port") or (465 if c.get("ssl", True) else 587))
                    user = c.get("user") or ""
                    pwd = c.get("password") or ""
                    to = c.get("to") or []
                    if isinstance(to, str):
                        to = [to]
                    msg = MIMEText(text, "plain", "utf-8")
                    msg["Subject"] = Header(title, "utf-8")
                    msg["From"] = user
                    msg["To"] = ",".join(to)
                    if c.get("ssl", True):
                        srv = smtplib.SMTP_SSL(host, port, timeout=10)
                    else:
                        srv = smtplib.SMTP(host, port, timeout=10)
                        srv.starttls()
                    srv.login(user, pwd)
                    srv.sendmail(user, to, msg.as_string())
                    srv.quit()
                    log("NOTIFY smtp ok -> %s" % (",".join(to)))
                elif name == "serverchan":
                    key = c.get("sendkey") or ""
                    url = "https://sctapi.ftqq.com/%s.send" % key
                    data = urllib.parse.urlencode({"title": title, "desp": text}).encode("utf-8")
                    req = urllib.request.Request(url, data=data)
                    with urllib.request.urlopen(req, timeout=10) as r:
                        r.read(200)
                    log("NOTIFY serverchan ok")
                elif name == "pushplus":
                    token = c.get("token") or ""
                    data = json.dumps({"token": token, "title": title, "content": text, "template": "txt"}).encode("utf-8")
                    req = urllib.request.Request("https://www.pushplus.plus/send", data=data,
                                                 headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=10) as r:
                        r.read(200)
                    log("NOTIFY pushplus ok")
                elif name == "wxpusher":
                    app_token = c.get("appToken") or c.get("app_token") or ""
                    uids = c.get("uids") or []
                    payload = {"appToken": app_token, "summary": title[:100], "content": text,
                               "contentType": 1, "uids": uids}
                    req = urllib.request.Request("https://wxpusher.zjiecode.com/api/send/message",
                                                 data=json.dumps(payload).encode("utf-8"),
                                                 headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=10) as r:
                        r.read(200)
                    log("NOTIFY wxpusher ok")
                elif name == "wecom":
                    url = c.get("webhook") or ""
                    payload = {"msgtype": "markdown", "markdown": {"content": "**%s**\n%s" % (title, detail)}}
                    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                                 headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=10) as r:
                        r.read(200)
                    log("NOTIFY wecom ok")
            except Exception as e:
                log("NOTIFY %s fail: %s" % (name, e))
        if tried == 0:
            log("NOTIFY no configured channel")
    except Exception as e:
        log("NOTIFY err %s" % e)


def norm(p):
    try:
        return os.path.normcase(os.path.abspath(p))
    except Exception:
        return os.path.normcase(p)


def inside(path, root):
    p, r = norm(path), norm(root)
    return p == r or p.startswith(r + os.sep)


def is_reparse(path):
    try:
        if os.path.islink(path):
            return True
        if hasattr(os.path, "isjunction") and os.path.isjunction(path):
            return True
        attrs = kernel32.GetFileAttributesW(path)
        return attrs != -1 and (attrs & 0x400) != 0  # FILE_ATTRIBUTE_REPARSE_POINT
    except Exception:
        return False


def get_clipboard_files():
    """返回 (ok, files)：ok=False 表示剪贴板被别的程序占用没打开成功（需要重试）；files=None 表示当前不是文件复制"""
    if not user32.OpenClipboard(None):
        return False, None
    try:
        if not user32.IsClipboardFormatAvailable(CF_HDROP):
            return True, None
        user32.GetClipboardData.restype = ctypes.c_void_p
        h = user32.GetClipboardData(CF_HDROP)
        if not h:
            return True, []
        shell32.DragQueryFileW.restype = wintypes.UINT
        shell32.DragQueryFileW.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_wchar_p, wintypes.UINT]
        count = shell32.DragQueryFileW(h, 0xFFFFFFFF, None, 0)
        files = []
        buf = ctypes.create_unicode_buffer(32768)
        for i in range(count):
            n = shell32.DragQueryFileW(h, i, buf, 32767)
            if n and n < 32767:
                files.append(buf.value[:n])
        return True, files
    except Exception:
        return False, None
    finally:
        try:
            user32.CloseClipboard()
        except Exception:
            pass


def clear_clipboard():
    try:
        if user32.OpenClipboard(None):
            try:
                user32.EmptyClipboard()
            finally:
                user32.CloseClipboard()
    except Exception:
        pass


def collect_md(path):
    """收集 path（文件或目录）下的 .md 文件（不跟随重解析点）"""
    res = []
    try:
        if os.path.isfile(path):
            if path.lower().endswith(".md"):
                res.append(path)
        elif os.path.isdir(path) and not is_reparse(path):
            for dp, dn, fn in os.walk(path):
                dn[:] = [d for d in dn if not is_reparse(os.path.join(dp, d))]
                for x in fn:
                    if x.lower().endswith(".md"):
                        res.append(os.path.join(dp, x))
    except Exception:
        pass
    return res


def md_count(root):
    """统计 root 下 .md 数量（不跟随重解析点）；root 不存在返回 -1"""
    if not os.path.isdir(root):
        return -1
    c = 0
    try:
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if not is_reparse(os.path.join(dp, d))]
            for f in fn:
                if f.lower().endswith(".md"):
                    c += 1
    except Exception:
        pass
    return c


def analyze(files, roots, md_threshold):
    inside_items = []
    mds = []
    for f in files:
        f = os.path.abspath(f)
        for r in roots:
            r = os.path.abspath(r)
            nf, nr = norm(f), norm(r)
            # 复制的就是受保护根目录本身，或它的祖先目录 → 视为“整个受保护目录”
            if nf == nr or nr.startswith(nf.rstrip("\\") + os.sep):
                return True, "whole-root:%s" % f, [f], []
            if inside(f, r):
                inside_items.append(f)
                mds.extend(collect_md(f))
                break
    if len(mds) > md_threshold:
        return True, "md>%d:%d" % (md_threshold, len(mds)), inside_items, mds
    return False, "", inside_items, mds


def delete_path(p):
    """删除 p 下所有文件/空目录（不跟随重解析点，保留 p 自身目录节点）"""
    cnt = 0
    if not os.path.exists(p):
        return 0
    if os.path.isfile(p) or is_reparse(p):
        try:
            os.remove(p)
            return 1
        except Exception:
            return 0
    for dp, dn, fn in os.walk(p, topdown=False):
        for f in fn:
            try:
                os.remove(os.path.join(dp, f))
                cnt += 1
            except Exception:
                pass
        for d in dn:
            q = os.path.join(dp, d)
            try:
                if is_reparse(q):
                    os.rmdir(q)
                else:
                    os.rmdir(q)  # 非空会失败，保留
            except Exception:
                pass
    return cnt


def load_config(path):
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    roots = [os.path.abspath(r) for r in cfg.get("protected_roots", [])]
    return {
        "protected_roots": roots,
        "md_threshold": int(cfg.get("md_threshold", 50)),
        "delete": bool(cfg.get("delete", True)),
        "lock": bool(cfg.get("lock", True)),
        "dry_run_lock": bool(cfg.get("dry_run_lock", False)),
        "fs_guard": bool(cfg.get("fs_guard", True)),
        "fs_drop_threshold": int(cfg.get("fs_drop_threshold", 50)),
        "cross_guard": bool(cfg.get("cross_guard", True)),
        "cross_lock_threshold": int(cfg.get("cross_lock_threshold", 3)),
        "idle_lock_minutes": float(cfg.get("idle_lock_minutes", 3)),
        "read_guard": bool(cfg.get("read_guard", True)),
        "read_threshold": int(cfg.get("read_threshold", 12)),
        "read_window_sec": float(cfg.get("read_window_sec", 10)),
        "read_scan_interval": float(cfg.get("read_scan_interval", 0.25)),
        "read_whitelist": [s.lower() for s in (cfg.get("read_whitelist") or READ_DEFAULT_WHITELIST)],
        "trusted_apps": list(cfg.get("trusted_apps") or []),
        "etw_guard": bool(cfg.get("etw_guard", True)),
        "etw_threshold": int(cfg.get("etw_threshold", 12)),
        "etw_window_sec": float(cfg.get("etw_window_sec", 10)),
        "etw_fast_names": set(s.lower() for s in (cfg.get("etw_fast_names") or ETW_FAST_DEFAULT)),
        "cleanup_after_trigger": bool(cfg.get("cleanup_after_trigger", False)),
        "cleanup_scan_roots": list(cfg.get("cleanup_scan_roots") or []),
        "cleanup_window_sec": float(cfg.get("cleanup_window_sec", 60)),
        "cleanup_max_seconds": float(cfg.get("cleanup_max_seconds", 25)),
        "cleanup_exclude_names": [s.lower() for s in (cfg.get("cleanup_exclude_names") or [])],
        "cross_signal_names": [s.lower() for s in (cfg.get("cross_signal_names") or [])],
        "archive_name_keywords": [s.lower() for s in (cfg.get("archive_name_keywords") or [])],
        "archive_exclude_dirs": list(cfg.get("archive_exclude_dirs") or [
            BASE,
            os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), ".cache"),
            os.environ.get("TEMP", r"C:\Windows\Temp"),
            os.environ.get("TMP", r"C:\Windows\Temp")]),
    }


def control(cmd):
    if cmd == "pause":
        open(PAUSED, "w", encoding="utf-8").write(time.strftime("%Y-%m-%d %H:%M:%S"))
        out("GUARD PAUSED（已写 %s；删除该文件或执行 resume 恢复）" % PAUSED)
    elif cmd == "resume":
        if os.path.exists(PAUSED):
            os.remove(PAUSED)
        out("GUARD RESUMED")
    elif cmd == "status":
        out("paused=%s pidfile=%s exists=%s" % (os.path.exists(PAUSED), PIDFILE, os.path.exists(PIDFILE)))
        if os.path.exists(PIDFILE):
            try:
                pid = int(open(PIDFILE).read().strip())
                h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
                alive = bool(h)
                if h:
                    kernel32.CloseHandle(h)
                out("guard pid=%d alive=%s" % (pid, alive))
            except Exception as e:
                out("pid read err %s" % e)
        if os.path.exists(LOG):
            lines = open(LOG, encoding="utf-8", errors="replace").read().splitlines()
            out("---- guard.log tail ----")
            for l in lines[-15:]:
                out(l)
    elif cmd == "stop":
        if os.path.exists(PIDFILE):
            try:
                pid = int(open(PIDFILE).read().strip())
                h = kernel32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
                if h:
                    kernel32.TerminateProcess(h, 0)
                    kernel32.CloseHandle(h)
                    out("stopped pid=%d" % pid)
                    log("STOP by user cmd")
            except Exception as e:
                out("stop err %s" % e)
        try:
            os.remove(PIDFILE)
        except Exception:
            pass
    else:
        out("unknown cmd: %s (pause/resume/status/stop)" % cmd)


CROSS = {"lock": threading.Lock(), "events": deque(), "active_until": 0.0, "attempts": deque()}


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds():
    try:
        li = LASTINPUTINFO()
        li.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not user32.GetLastInputInfo(ctypes.byref(li)):
            return 0.0
        kernel32.GetTickCount.restype = wintypes.DWORD
        now32 = kernel32.GetTickCount() & 0xFFFFFFFF
        elapsed = (now32 - (li.dwTime & 0xFFFFFFFF)) & 0xFFFFFFFF
        return elapsed / 1000.0
    except Exception:
        return 0.0


# ============ 读句柄守护（抓“任何进程批量读取 vault”，不管复制到哪里/改成什么名/什么扩展名） ============
READ = {"last": 0.0, "tidx": None, "seen": {}, "names": {}, "cooldown": 0.0, "logged": False}
READ_DEFAULT_WHITELIST = [
    "system", "registry", "vault_copy_guard.exe", "python.exe", "pythonw.exe",
    "powershell.exe", "pwsh.exe", "conhost.exe", "svchost.exe", "taskhostw.exe", "dllhost.exe",
    "searchindexer.exe", "searchprotocolhost.exe", "searchfilterhost.exe", "msmpeng.exe",
    "node.exe", "wmiprvse.exe", "fontdrvhost.exe", "wininit.exe", "lsass.exe",
    "services.exe", "spoolsv.exe", "backgroundtaskhost.exe", "runtimebroker.exe", "winlogon.exe",
    "dwm.exe", "sihost.exe", "ctfmon.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
]
ACCOUNT = {"ok": {}}


def _mask_val(v):
    if v is None:
        return "None"
    s = str(v)
    if len(s) <= 8:
        return s
    return s[:4] + "…" + s[-4:]


def _probe_account_value(kind):
    home = os.path.expanduser("~")
    appdata = os.environ.get("APPDATA", os.path.join(home, "AppData", "Roaming"))
    try:
        if kind == "quark_ucid":
            p = os.path.join(appdata, "quark-cloud-drive", "config.json")
            with open(p, encoding="utf-8") as f:
                return str(json.load(f).get("ucid") or "") or None
        if kind == "workbuddy_users":
            base = os.path.join(home, ".workbuddy")
            names = sorted(d for d in os.listdir(base)
                           if d.startswith("user-") and d.endswith("-personal")
                           and os.path.isdir(os.path.join(base, d)))
            return names or None
        if kind == "kimi_userid":
            import base64
            p = os.path.join(home, ".kimi-code", "credentials", "kimi-code.json")
            with open(p, encoding="utf-8") as f:
                tok = json.load(f).get("access_token") or ""
            parts = tok.split(".")
            if len(parts) < 2:
                return None
            payload = parts[1].replace("-", "+").replace("_", "/")
            payload += "=" * ((4 - len(payload) % 4) % 4)
            data = json.loads(base64.b64decode(payload).decode("utf-8", "ignore"))
            return str(data.get("sub") or data.get("user_id") or "") or None
        if kind == "qwen_account":
            p = os.path.join(home, ".qwenworkcn", ".status.json")
            with open(p, encoding="utf-8") as f:
                j = json.load(f)
            return str(j.get("email") or j.get("username") or "") or None
    except Exception:
        return None
    return None


def _account_check(app):
    kind = app.get("probe")
    if not kind:
        return True, "(no-account-binding)"
    val = _probe_account_value(kind)
    allowed = app.get("allowed") or []
    if kind == "workbuddy_users":
        ok = bool(val) and all(v in allowed for v in val)
        return ok, "|".join(val) if val else None
    ok = bool(val) and val in allowed
    return ok, val


def _proc_trusted(pid, cache, whitelist):
    info = cache.get(pid)
    if info is None:
        nm = ""
        exe = ""
        try:
            p = psutil.Process(pid)
            nm = (p.name() or "").lower()
            exe = (p.exe() or "").lower()
        except Exception:
            pass
        info = (nm, exe)
        if len(cache) > 5000:
            cache.clear()
        cache[pid] = info
    nm, exe = info
    if not nm:
        return False, nm
    if nm == "rg.exe":
        # 智能体内置的 ripgrep 检索：按所属智能体账号校验；可在此按需扩展路径规则
        if ".kimi-code" in exe or "kimi" in exe:
            return ACCOUNT["ok"].get("kimi", False), nm
        if "workbuddy" in exe or ".workbuddy" in exe:
            return ACCOUNT["ok"].get("workbuddy", False), nm
        if "qwenwork" in exe:
            return ACCOUNT["ok"].get("qwenwork", False), nm
        if "codex" in exe or "zcode" in exe:
            return True, nm
        return False, nm
    if nm == "node.exe":
        if "workbuddy" in exe or ".workbuddy" in exe:
            return ACCOUNT["ok"].get("workbuddy", False), nm
        if "kimi" in exe:
            return ACCOUNT["ok"].get("kimi", False), nm
        if "qwen" in exe:
            return ACCOUNT["ok"].get("qwenwork", False), nm
        return nm in whitelist, nm
    if nm in whitelist:
        return True, nm
    if nm in ("workbuddy-app.exe", "workbuddy-cu.exe") or "workbuddy" in exe:
        return ACCOUNT["ok"].get("workbuddy", False), nm
    if nm in ("kimi-cu.exe", "kimi code.exe") or "kimi" in exe:
        return ACCOUNT["ok"].get("kimi", False), nm
    if nm in ("qwenworkcn.exe", "qwenworkhelper.exe") or "qwenwork" in exe:
        return ACCOUNT["ok"].get("qwenwork", False), nm
    if nm.startswith("quark_cloud_drive") or "quarkclouddrive" in exe:
        return ACCOUNT["ok"].get("quark", False), nm
    return False, nm


ntdll = ctypes.windll.ntdll
PROCESS_DUP_HANDLE = 0x0040
PROCESS_TERMINATE = 0x0001
kernel32.GetCurrentProcess.restype = ctypes.c_void_p
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.DuplicateHandle.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.POINTER(ctypes.c_void_p), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.DuplicateHandle.restype = wintypes.BOOL
kernel32.GetFinalPathNameByHandleW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
kernel32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
ntdll.NtQuerySystemInformation.argtypes = [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]
ntdll.NtQuerySystemInformation.restype = ctypes.c_long


def _query_handle_buffer():
    size = 1 << 22
    for _ in range(6):
        buf = ctypes.create_string_buffer(size)
        ret = ctypes.c_ulong(0)
        st = ntdll.NtQuerySystemInformation(64, buf, size, ctypes.byref(ret))
        if st == 0:
            return buf
        if (st & 0xFFFFFFFF) not in (0xC0000004, 0x80000005):
            return None
        size = max(size * 2, ret.value + (1 << 20))
    return None


def _get_proc_name(pid, cache):
    if pid in cache:
        return cache[pid]
    nm = ""
    try:
        h = kernel32.OpenProcess(0x1000, False, pid)
        if h:
            buf = ctypes.create_unicode_buffer(520)
            sz = wintypes.DWORD(520)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz)):
                nm = os.path.basename(buf.value).lower()
            kernel32.CloseHandle(h)
    except Exception:
        pass
    cache[pid] = nm
    return nm


def _probe_file_type_index():
    """用自己打开的一个临时文件句柄反查 File 对象的 ObjectTypeIndex。"""
    try:
        probe = os.path.join(BASE, ".probe_handle.tmp")
        h = kernel32.CreateFileW(probe, 0x80000000, 7, None, 2, 0x80, None)
        if not h or h == ctypes.c_void_p(-1).value:
            return None
        found = None
        try:
            buf = _query_handle_buffer()
            if buf:
                me = os.getpid()
                n = struct.unpack_from("<Q", buf, 0)[0]
                off = 16
                for _ in range(n):
                    obj, pid, hval, acc, cbt, typ, hattr, resv = struct.unpack_from("<QQQIHHII", buf, off)
                    off += 40
                    if pid == me and hval == h:
                        found = typ
                        break
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(h))
            try:
                os.remove(probe)
            except Exception:
                pass
        return found
    except Exception:
        return None


def _scan_file_handles(tidx, roots_l, whitelist, name_cache):
    """返回 {pid: set(vault 内文件全路径小写)} —— 当前时刻非白名单进程打开着的 vault 文件。"""
    res = {}
    buf = _query_handle_buffer()
    if not buf:
        return res
    me = os.getpid()
    cur = kernel32.GetCurrentProcess()
    procs = {}
    n = struct.unpack_from("<Q", buf, 0)[0]
    off = 16
    try:
        for _ in range(n):
            obj, pid, hval, acc, cbt, typ, hattr, resv = struct.unpack_from("<QQQIHHII", buf, off)
            off += 40
            if typ != tidx or pid == 0 or pid == me:
                continue
            trusted, nm = _proc_trusted(pid, name_cache, whitelist)
            if trusted:
                continue
            if pid in procs:
                ph = procs[pid]
            else:
                ph = kernel32.OpenProcess(PROCESS_DUP_HANDLE, False, pid) or 0
                procs[pid] = ph
            if not ph:
                continue
            dup = ctypes.c_void_p()
            if not kernel32.DuplicateHandle(ph, ctypes.c_void_p(hval), cur, ctypes.byref(dup), 0, False, 2):
                continue
            try:
                pb = ctypes.create_unicode_buffer(600)
                L = kernel32.GetFinalPathNameByHandleW(dup, pb, 600, 0)
                if L and L < 600:
                    p = pb.value
                    if p.startswith("\\\\?\\"):
                        p = p[4:]
                    pl = p.lower()
                    for r in roots_l:
                        if pl.startswith(r):
                            if _is_file_cached(pl):
                                res.setdefault(pid, set()).add(pl)
                            break
            except Exception:
                pass
            finally:
                kernel32.CloseHandle(dup)
    except Exception:
        pass
    finally:
        for ph in procs.values():
            if ph:
                kernel32.CloseHandle(ph)
    return res


# ============ ETW 文件打开事件守护（每一次 Create/Open 都能抓到，不靠采样） ============
ETW = {"pending": None, "cooldown": 0.0, "names": {}, "seen": {}, "last_prune": 0.0, "listener": None}
ISFILE_CACHE = {}


def _is_file_cached(p):
    v = ISFILE_CACHE.get(p)
    if v is None:
        try:
            v = os.path.isfile(p)
        except Exception:
            v = False
        if len(ISFILE_CACHE) < 30000:
            ISFILE_CACHE[p] = v
    return v
kernel32.QueryDosDeviceW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
kernel32.QueryDosDeviceW.restype = wintypes.DWORD


def _build_dev_map():
    m = {}
    try:
        buf = ctypes.create_unicode_buffer(1024)
        for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            letter = ch + ":"
            if kernel32.QueryDosDeviceW(letter, buf, 1024):
                for tgt in buf.value.split("\x00"):
                    if tgt:
                        m[tgt.lower().rstrip("\\") + "\\"] = ch.lower() + ":\\"
    except Exception:
        pass
    return m


def _etw_name_to_path(fn, dev_map):
    low = fn.lower()
    for dev, drv in dev_map.items():
        if low.startswith(dev):
            return drv + low[len(dev):]
    return low


def _etw_worker(listener, roots_l, whitelist, threshold, window, dev_map, fast_names=None, rt=None):
    fast_names = fast_names or set()
    try:
        for ev in listener:
            try:
                if ev.event_id != 12:  # Kernel-File Create
                    continue
                fn = ev.properties.get("FileName")
                if not fn:
                    continue
                p = _etw_name_to_path(fn, dev_map)
                if p.endswith("\\"):
                    continue
                hit = False
                for r in roots_l:
                    if p.startswith(r):
                        hit = True
                        break
                if not hit:
                    continue
                if not _is_file_cached(p):
                    continue
                pid = ev.process_id
                if pid == os.getpid() or pid in (0, 4):
                    continue
                trusted, nm = _proc_trusted(pid, ETW["names"], whitelist)
                if trusted:
                    continue
                if not nm:
                    continue
                now = time.time()
                if not ETW.get("first_hit"):
                    ETW["first_hit"] = True
                    log("ETW first_hit pid=%d name=%s path=%s" % (pid, nm, p))
                d = ETW["seen"].setdefault(pid, {})
                d[p] = now
                if now - ETW["last_prune"] > 2.0:
                    ETW["last_prune"] = now
                    for k in [k for k, v in d.items() if now - v > window]:
                        del d[k]
                if len(d) >= (1 if nm in fast_names else threshold) and now >= ETW["cooldown"]:
                    sample = list(d.keys())[:3]
                    cnt = len(d)
                    killed = False
                    try:
                        h = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
                        if h:
                            killed = bool(kernel32.TerminateProcess(h, 0))
                            kernel32.CloseHandle(h)
                    except Exception:
                        pass
                    log("FS_TRIGGER reason=etw-bulk-read pid=%d name=%s distinct_files=%d sample=%s killed=%s" % (
                        pid, nm, cnt, sample, killed))
                    _notify_async("受保护目录被批量读取-已拦截", "进程=%s pid=%s 打开文件=%d 示例=%s 杀进程=%s" % (
                        nm, pid, cnt, sample, killed))
                    log("READ_KILL pid=%d name=%s result=%s" % (pid, nm, killed))
                    if rt:
                        try:
                            if rt.get("lock_enabled") and not rt.get("dry"):
                                log("LOCK called result=%s" % user32.LockWorkStation())
                            else:
                                log("LOCK skipped (dry_run_lock or lock=false)")
                            if rt.get("cleanup"):
                                threading.Thread(target=_cleanup_leaked,
                                                 args=(rt.get("fs_roots", []), rt.get("skip", []),
                                                       rt.get("cleanup_scan"), rt.get("cleanup_window", 60),
                                                       rt.get("cleanup_max", 25), rt.get("cleanup_excl", [])),
                                                 daemon=True).start()
                        except Exception as e:
                            log("ETW trigger action err %s" % e)
                    ETW["pending"] = None
                    ETW["seen"].clear()
                    ETW["cooldown"] = now + 10.0
            except Exception:
                continue
    except Exception as e:
        log("ETW worker stopped err=%s" % e)


def get_local_drives():
    """返回本机固定盘+可移动盘盘符列表（如 'C:\\\\'）"""
    out = []
    try:
        kernel32.GetLogicalDriveStringsW.argtypes = [wintypes.DWORD, ctypes.c_void_p]
        kernel32.GetLogicalDriveStringsW.restype = wintypes.DWORD
        kernel32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetDriveTypeW.restype = wintypes.UINT
        buf = ctypes.create_unicode_buffer(1024)
        n = kernel32.GetLogicalDriveStringsW(1024, buf)
        raw = ctypes.wstring_at(buf, n)
        for d in raw.split("\0"):
            if d and kernel32.GetDriveTypeW(d) in (2, 3):  # DRIVE_REMOVABLE / DRIVE_FIXED
                out.append(d)
    except Exception:
        pass
    return out


ARCHIVE_EXTS = (".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".zst", ".cab")
GENERIC_MD_NAMES = {"skill.md", "readme.md", "agents.md", "agent.md", "claude.md", "index.md",
                    "license.md", "changelog.md", "todo.md", "notes.md", "summary.md", "main.md",
                    "config.md", "instructions.md", "copilot-instructions.md", "contributing.md",
                    "security.md", "style.md", "guide.md", "rules.md"}
ETW_FAST_DEFAULT = [
    "explorer.exe", "xcopy.exe", "robocopy.exe", "7z.exe", "7zfm.exe", "7zg.exe",
    "winrar.exe", "winrar", "rar.exe", "winzip64.exe", "winzip32.exe", "zip.exe",
    "bandizip.exe", "nanazip.exe", "peazip.exe", "cmd.exe", "wscript.exe", "cscript.exe",
    "totalcmd.exe", "totalcmd64.exe", "doublecmd.exe", "freecommander.exe", "qdir.exe",
    "fastcopy.exe", "teracopy.exe", "winmerge.exe",
]
CLEANUP_STATE = {"running": False, "lock": threading.Lock()}


def _cleanup_leaked(src_roots, skip_roots, scan_roots=None, window=60.0, max_seconds=25.0, extra_exclude_names=None):
    """触发防拷后清理（需显式开启）：删掉刚复制到受保护目录以外、本机同名文件（按创建时间 window 秒内 + 文件名命中）。"""
    with CLEANUP_STATE["lock"]:
        if CLEANUP_STATE["running"]:
            return
        CLEANUP_STATE["running"] = True
    try:
        time.sleep(0.3)
        names = set()
        for r in src_roots:
            for dp, dn, fn in os.walk(r):
                dn[:] = [d for d in dn if not is_reparse(os.path.join(dp, d))]
                for f in fn:
                    fl = f.lower()
                    if fl not in GENERIC_MD_NAMES:
                        names.add(fl)
        if not names:
            return
        now = time.time()
        skip = [os.path.normpath(s).lower().rstrip("\\") for s in skip_roots]
        if scan_roots:
            scans = [os.path.abspath(s) for s in scan_roots]
        else:
            home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
            scans = list(get_local_drives())
            for sub in ("Desktop", "Downloads", "Documents", "Public"):
                cand = os.path.join(home, sub) if sub != "Public" else os.path.join(os.path.dirname(home), "Public")
                if os.path.isdir(cand) and os.path.abspath(cand) not in scans:
                    scans.append(os.path.abspath(cand))
        pruned = {"windows", "program files", "program files (x86)", "appdata", "node_modules", ".git",
                  "$recycle.bin", "system volume information", "recovery", "msocache", "perflogs",
                  "programdata", "vault_copy_guard", "vault-copy-guard"}
        pruned.update(s.lower() for s in (extra_exclude_names or []))
        deleted = []
        deadline = time.time() + float(max_seconds)

        def do_scan(max_depth):
            for root in scans:
                if not os.path.isdir(root) or time.time() > deadline:
                    continue
                for dp, dn, fn in os.walk(root):
                    if time.time() > deadline:
                        break
                    dpl = os.path.normpath(dp).lower()
                    if any(dpl == s or dpl.startswith(s + "\\") for s in skip):
                        dn[:] = []
                        continue
                    dn[:] = [d for d in dn if d.lower() not in pruned and not is_reparse(os.path.join(dp, d))]
                    rel = os.path.relpath(dp, root)
                    depth = 0 if rel == "." else rel.count(os.sep) + 1
                    for f in fn:
                        if f.lower() in names:
                            p = os.path.join(dp, f)
                            try:
                                st = os.stat(p)
                                if now - st.st_ctime <= float(window):
                                    os.remove(p)
                                    deleted.append(p)
                            except Exception:
                                pass
                    if max_depth is not None and depth >= max_depth:
                        dn[:] = []

        do_scan(4)      # 第一遍只扫 4 层以内，常见复制落点 1 秒内清掉
        do_scan(None)   # 第二遍深扫兜底（同一文件已删不会重复）
        if deleted:
            log("CLEANUP_DELETED count=%d sample=%s" % (len(deleted), deleted[:5]))
    except Exception as e:
        log("CLEANUP err %s" % e)
    finally:
        with CLEANUP_STATE["lock"]:
            CLEANUP_STATE["running"] = False
AARCH = {"lock": threading.Lock(), "cand": {}}
UNRAR = r"C:\Program Files\WinRAR\UnRAR.exe"


def _archive_names_nonzip(path):
    """用 UnRAR 列出 rar 内条目；失败返回 None"""
    low = path.lower()
    if low.endswith(".rar") and os.path.exists(UNRAR):
        try:
            r = subprocess.run([UNRAR, "lb", "-p-", path], capture_output=True, timeout=30,
                               creationflags=0x08000000)  # CREATE_NO_WINDOW
            if r.returncode == 0:
                return r.stdout.decode("gbk", "ignore").splitlines()
        except Exception:
            pass
    return None


def archive_md_hits(path, names):
    """返回 (recognized, hits)：recognized=False 表示没能力解析该格式"""
    low = path.lower()
    try:
        if low.endswith(".zip"):
            hits = 0
            with zipfile.ZipFile(path) as z:
                for n in z.namelist():
                    b = os.path.basename(n.replace("\\", "/")).lower()
                    if b in names:
                        hits += 1
            return True, hits
    except Exception:
        return False, 0
    if low.endswith(".7z"):
        try:
            import py7zr
            with py7zr.SevenZipFile(path, "r") as z:
                hits = 0
                for n in z.getnames():
                    b = os.path.basename(n.replace("\\", "/")).lower()
                    if b in names:
                        hits += 1
            return True, hits
        except Exception:
            return False, 0
    lines = _archive_names_nonzip(path)
    if lines is not None:
        hits = 0
        for n in lines:
            b = os.path.basename(n.replace("\\", "/")).lower()
            if b in names:
                hits += 1
        return True, hits
    return False, 0


def _cross_watch(drive, names, roots, stop_evt, aexcl):
    """递归监听本机盘：①与受保护目录特征文件同名的新 .md（跨盘复制检测）②新建/改名出来的压缩包（.zip/.7z/.rar…）"""
    root = drive.rstrip("\\") + "\\"
    try:
        kernel32.CreateFileW.restype = ctypes.c_void_p
        kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                         wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        h = kernel32.CreateFileW("\\\\?\\" + root, 1, 7, None, 3, 0x02000000, None)
        if not h or h == ctypes.c_void_p(-1).value:
            log("CROSS watch open fail %s" % root)
            return
        kernel32.ReadDirectoryChangesW.restype = wintypes.BOOL
        kernel32.ReadDirectoryChangesW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL,
                                                   wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                                   ctypes.c_void_p, ctypes.c_void_p]
        buf = ctypes.create_string_buffer(262144)
        while not stop_evt.is_set():
            n = wintypes.DWORD(0)
            ok = kernel32.ReadDirectoryChangesW(ctypes.c_void_p(h), buf, len(buf), True, 1 | 2,
                                                ctypes.byref(n), None, None)
            if not ok:
                time.sleep(0.5)
                continue
            data = buf.raw[:n.value]
            off = 0
            while off + 12 <= len(data):
                nxt, action, flen = struct.unpack_from("<III", data, off)
                name = data[off + 12: off + 12 + flen].decode("utf-16-le", "ignore")
                ln = name.lower()
                if action in (1, 5):
                    if ln.endswith(".md"):
                        base = os.path.basename(ln)
                        if base in names:
                            full = root + name
                            lowfull = full.lower()
                            if any(inside(full, r) for r in roots):
                                pass
                            elif any(inside(full, ex) for ex in aexcl):
                                pass
                            elif "\\appdata\\local\\temp\\" in lowfull or "\\.tmp\\" in lowfull or "\\temp\\" in lowfull or "\\node_modules\\" in lowfull:
                                pass
                            else:
                                with CROSS["lock"]:
                                    CROSS["events"].append((time.time(), full))
                    elif ln.endswith(ARCHIVE_EXTS):
                        full = root + name
                        if not any(inside(full, ex) for ex in aexcl):
                            with AARCH["lock"]:
                                if full not in AARCH["cand"]:
                                    AARCH["cand"][full] = [time.time(), -1, 0, 0]
                if nxt == 0:
                    break
                off += nxt
        kernel32.CloseHandle(ctypes.c_void_p(h))
    except Exception as e:
        log("CROSS watch err %s %s" % (root, e))


def run(cfg_path):
    # 单实例
    mutex = kernel32.CreateMutexW(None, False, "Local\\VaultCopyGuard_Mutex")
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        out("already running")
        return
    cfg = load_config(cfg_path)
    roots = cfg["protected_roots"]
    try:
        open(PIDFILE, "w").write(str(os.getpid()))
    except Exception:
        pass
    log("START pid=%d cfg=%s roots=%s threshold=%d delete=%s lock=%s dry_run_lock=%s" % (
        os.getpid(), cfg_path, roots, cfg["md_threshold"], cfg["delete"], cfg["lock"], cfg["dry_run_lock"]))
    fs_guard = bool(cfg.get("fs_guard", True))
    fs_drop = int(cfg.get("fs_drop_threshold", cfg["md_threshold"]))
    fs_roots = list(roots)
    fs_base = {}
    if fs_guard:
        for r in fs_roots:
            fs_base[r] = md_count(r)
        log("FS init: " + str(fs_base))
    cross_guard = bool(cfg.get("cross_guard", True))
    stop_evt = threading.Event()
    if cross_guard:
        # 跨盘目标侧只认受保护根目录下的非通用名 .md 作为特征文件（或由 cross_signal_names 显式指定），
        # 避免 SKILL.md / README.md / agent.md 这类通用文件名被其他软件（Codex 插件、模板等）误伤。
        names = set(cfg.get("cross_signal_names") or [])
        if not names:
            # 未显式配置时，自动取每个保护根目录下的非通用名 .md 作为特征文件名
            for r in fs_roots:
                try:
                    for f in os.listdir(r):
                        fp = os.path.join(r, f)
                        if os.path.isfile(fp) and f.lower().endswith(".md"):
                            fl = f.lower()
                            if fl not in GENERIC_MD_NAMES:
                                names.add(fl)
                except Exception:
                    pass
        root_drives = set(os.path.splitdrive(os.path.abspath(r))[0].upper() for r in fs_roots)
        aexcl = [os.path.abspath(x) for x in cfg.get("archive_exclude_dirs", []) if x]
        watched_drives = set()

        def scan_drives():
            try:
                cur = get_local_drives()
            except Exception:
                cur = []
            for d in cur:
                if d not in watched_drives:
                    watched_drives.add(d)
                    threading.Thread(target=_cross_watch, args=(d, names, roots, stop_evt, aexcl), daemon=True).start()
            return sorted(watched_drives)

        log("CROSS init: signal_md_names=%d watch_drives=%s aexcl=%s" % (len(names), scan_drives(), aexcl))
    last_drive_scan = time.time()
    last_fs = 0.0
    last_seq = user32.GetClipboardSequenceNumber()
    read_guard = bool(cfg.get("read_guard", True))
    read_threshold = max(2, int(cfg.get("read_threshold", 12)))
    read_window = float(cfg.get("read_window_sec", 10))
    read_interval = float(cfg.get("read_scan_interval", 0.25))
    read_whitelist = set(cfg.get("read_whitelist") or READ_DEFAULT_WHITELIST)
    roots_l = [os.path.normpath(r).lower().rstrip("\\") + "\\" for r in roots]
    trusted_apps = cfg.get("trusted_apps") or []
    acct_applied = {}
    acct_bad = {}
    acct_last = 0.0
    ACCOUNT["ok"] = {}
    for app in trusted_apps:
        an = app.get("name", "?")
        ok, val = _account_check(app)
        ACCOUNT["ok"][an] = bool(ok)
        acct_bad[an] = 0 if ok else 1
        acct_applied[an] = bool(ok)
        exes = [x.lower() for x in app.get("exes", [])]
        if ok:
            read_whitelist.update(exes)
            log("ACCOUNT init OK app=%s value=%s exes=%s" % (an, _mask_val(val), exes))
        else:
            log("ACCOUNT init MISMATCH app=%s current=%s allowed=%s -> NOT whitelisted" % (
                an, _mask_val(val), app.get("allowed")))
    etw_guard = bool(cfg.get("etw_guard", True)) and ETW_AVAILABLE
    etw_threshold = max(2, int(cfg.get("etw_threshold", 12)))
    etw_window = float(cfg.get("etw_window_sec", 10))
    if etw_guard:
        try:
            dev_map = _build_dev_map()
            etw_name = "VaultCopyGuard_ETW_%d" % os.getpid()
            try:
                r = subprocess.run(["logman", "query", "-ets"], capture_output=True, timeout=10,
                                   creationflags=0x08000000)
                for line in r.stdout.decode("gbk", "ignore").splitlines():
                    parts = line.split()
                    if parts and parts[0].startswith("VaultCopyGuard_ETW_") and parts[0] != etw_name:
                        subprocess.run(["logman", "stop", parts[0], "-ets"], capture_output=True, timeout=10,
                                       creationflags=0x08000000)
            except Exception:
                pass
            listener = pyetwkit.EtwListener([pyetwkit.FileProvider.kernel()],
                                            name=etw_name,
                                            buffer_size_kb=256, channel_capacity=50000)
            listener.start()
            ETW["listener"] = listener
            rt = {"lock_enabled": cfg["lock"], "dry": cfg["dry_run_lock"],
                  "fs_roots": fs_roots, "skip": list(roots) + [BASE],
                  "cleanup": bool(cfg.get("cleanup_after_trigger", False)),
                  "cleanup_scan": cfg.get("cleanup_scan_roots"),
                  "cleanup_window": cfg.get("cleanup_window_sec", 60),
                  "cleanup_max": cfg.get("cleanup_max_seconds", 25),
                  "cleanup_excl": cfg.get("cleanup_exclude_names", [])}
            threading.Thread(target=_etw_worker,
                             args=(listener, roots_l, read_whitelist, etw_threshold, etw_window, dev_map,
                                   cfg.get("etw_fast_names"), rt),
                             daemon=True).start()
            log("ETW init file-read monitoring threshold=%d fast(1-file for %d copy tools) window=%.0fs roots=%s" % (
                etw_threshold, len(cfg.get("etw_fast_names") or []), etw_window, roots_l))
        except Exception as e:
            etw_guard = False
            log("ETW init err %s" % e)
    else:
        log("ETW disabled (available=%s)" % ETW_AVAILABLE)
    idle_lock_min = float(cfg.get("idle_lock_minutes", 3))
    idle_armed = True
    while True:
        try:
            time.sleep(0.25)
            if idle_lock_min > 0:
                idl = idle_seconds()
                thr = idle_lock_min * 60.0
                if cfg.get("debug_idle"):
                    log("DBG idle=%.3f thr=%.5f armed=%s" % (idl, thr, idle_armed))
                if idle_armed and idl >= thr:
                    idle_armed = False
                    log("AUTO_LOCK idle=%.0fs (no input >= %.1f min)" % (idl, idle_lock_min))
                    if cfg["lock"] and not cfg["dry_run_lock"]:
                        log("LOCK called result=%s" % user32.LockWorkStation())
                    else:
                        log("LOCK skipped (dry_run_lock or lock=false)")
                elif idl < thr:
                    idle_armed = True
            if trusted_apps and time.time() - acct_last >= 2.0:
                acct_last = time.time()
                for app in trusted_apps:
                    an = app.get("name", "?")
                    exes = [x.lower() for x in app.get("exes", [])]
                    ok, val = _account_check(app)
                    if ok:
                        acct_bad[an] = 0
                        if not acct_applied.get(an, False):
                            read_whitelist.update(exes)
                            acct_applied[an] = True
                            ACCOUNT["ok"][an] = True
                            log("ACCOUNT_OK app=%s value=%s -> whitelisted" % (an, _mask_val(val)))
                    else:
                        acct_bad[an] = acct_bad.get(an, 0) + 1
                        if acct_bad[an] >= 2 and acct_applied.get(an, True):
                            read_whitelist.difference_update(exes)
                            acct_applied[an] = False
                            ACCOUNT["ok"][an] = False
                            log("ACCOUNT_MISMATCH app=%s current=%s allowed=%s -> revoked whitelist (touch protected root = block)" % (
                                an, _mask_val(val), app.get("allowed")))
            if read_guard:
                now_r = time.time()
                if now_r - READ["last"] >= read_interval and now_r >= READ["cooldown"]:
                    READ["last"] = now_r
                    if READ["tidx"] is None:
                        READ["tidx"] = _probe_file_type_index()
                    if READ["tidx"] is not None:
                        if not READ["logged"]:
                            READ["logged"] = True
                            log("READ init file_type_index=%s threshold=%d window=%.0fs whitelist=%d" % (
                                READ["tidx"], read_threshold, read_window, len(read_whitelist)))
                        try:
                            curh = _scan_file_handles(READ["tidx"], roots_l, read_whitelist, READ["names"])
                        except Exception:
                            curh = {}
                        if curh:
                            for pid, paths in curh.items():
                                d = READ["seen"].setdefault(pid, {})
                                for p in paths:
                                    d[p] = now_r
                        trig_pid = 0
                        trig_sample = None
                        for pid in list(READ["seen"].keys()):
                            d = READ["seen"][pid]
                            for p in [p for p, ts in d.items() if now_r - ts > read_window]:
                                del d[p]
                            if len(d) >= read_threshold:
                                trig_pid = pid
                                trig_sample = list(d.keys())[:3]
                                break
                            if not d:
                                READ["seen"].pop(pid, None)
                        if trig_pid:
                            nm = READ["names"].get(trig_pid, "") or "?"
                            log("FS_TRIGGER reason=bulk-read pid=%d name=%s distinct_files=%d sample=%s" % (
                                trig_pid, nm, len(READ["seen"].get(trig_pid, {})), trig_sample))
                            _notify_async("受保护目录被批量读取-已拦截", "进程=%s pid=%s 打开文件=%d 示例=%s" % (
                                nm, trig_pid, len(READ["seen"].get(trig_pid, {})), trig_sample))
                            killed = False
                            try:
                                h = kernel32.OpenProcess(PROCESS_TERMINATE, False, trig_pid)
                                if h:
                                    killed = bool(kernel32.TerminateProcess(h, 0))
                                    kernel32.CloseHandle(h)
                            except Exception:
                                pass
                            log("READ_KILL pid=%d name=%s result=%s" % (trig_pid, nm, killed))
                            READ["seen"].clear()
                            READ["cooldown"] = now_r + 10.0
                            if cfg["lock"] and not cfg["dry_run_lock"]:
                                log("LOCK called result=%s" % user32.LockWorkStation())
                            else:
                                log("LOCK skipped (dry_run_lock or lock=false)")
                        if len(READ["names"]) > 3000:
                            READ["names"].clear()
            if etw_guard:
                pend = ETW.get("pending")
                if pend:
                    ETW["pending"] = None
                    pid, nm, cnt, killed = pend
                    log("READ_KILL pid=%d name=%s result=%s" % (pid, nm, killed))
                    if cfg["lock"] and not cfg["dry_run_lock"]:
                        log("LOCK called result=%s" % user32.LockWorkStation())
                    else:
                        log("LOCK skipped (dry_run_lock or lock=false)")
                    if cfg.get("cleanup_after_trigger", False):
                        try:
                            threading.Thread(target=_cleanup_leaked,
                                             args=(fs_roots, list(roots) + [BASE],
                                                   cfg.get("cleanup_scan_roots"),
                                                   cfg.get("cleanup_window_sec", 60),
                                                   cfg.get("cleanup_max_seconds", 25),
                                                   cfg.get("cleanup_exclude_names", [])),
                                             daemon=True).start()
                        except Exception:
                            pass
            if fs_guard:
                t = time.time()
                if t - last_fs >= 1.0:
                    last_fs = t
                    for r in fs_roots:
                        b = fs_base.get(r, -1)
                        cur = md_count(r)
                        if b < 0:
                            if cur >= 0:
                                fs_base[r] = cur
                            continue
                        if cur < 0:
                            log("FS_TRIGGER reason=root-gone:%s baseline_md=%d" % (r, b))
                            _notify_async("受保护目录异常", "受保护目录消失: %s（原md=%d）" % (r, b))
                            fs_base[r] = -1
                            if cfg["lock"] and not cfg["dry_run_lock"]:
                                log("LOCK called result=%s" % user32.LockWorkStation())
                            else:
                                log("LOCK skipped (dry_run_lock or lock=false)")
                        elif b - cur >= fs_drop:
                            log("FS_TRIGGER reason=md-dropped:%d->%d root=%s" % (b, cur, r))
                            _notify_async("受保护文件批量减少", "%s md %d->%d" % (r, b, cur))
                            fs_base[r] = cur
                            if cfg["lock"] and not cfg["dry_run_lock"]:
                                log("LOCK called result=%s" % user32.LockWorkStation())
                            else:
                                log("LOCK skipped (dry_run_lock or lock=false)")
            if cross_guard:
                if time.time() - last_drive_scan >= 5.0:
                    last_drive_scan = time.time()
                    try:
                        scan_drives()
                    except Exception:
                        pass
                now_c = time.time()
                with CROSS["lock"]:
                    pend = list(CROSS["events"])
                    CROSS["events"].clear()
                deleted = 0
                blocked_samples = []
                for ts, p in pend:
                    if now_c - ts > 30.0:
                        continue
                    try:
                        if os.path.isfile(p) and not any(inside(p, r) for r in roots):
                            os.remove(p)
                            deleted += 1
                            CROSS["attempts"].append(now_c)
                            if len(blocked_samples) < 3:
                                blocked_samples.append(p)
                    except Exception:
                        pass
                if deleted:
                    log("CROSS_BLOCKED deleted_new_copies=%d sample=%s" % (deleted, blocked_samples))
                while CROSS["attempts"] and now_c - CROSS["attempts"][0] > 30.0:
                    CROSS["attempts"].popleft()
                lock_thr = int(cfg.get("cross_lock_threshold", 3))
                if len(CROSS["attempts"]) >= lock_thr and CROSS["active_until"] <= now_c:
                    log("FS_TRIGGER reason=cross-copy-blocked attempts=%d (copies deleted on arrival)" % len(CROSS["attempts"]))
                    _notify_async("跨盘复制受保护目录被拦截", "非受保护盘出现受保护目录同名文件并已删除，attempts=%d" % len(CROSS["attempts"]))
                    CROSS["attempts"].clear()
                    CROSS["active_until"] = now_c + 30.0
                    if cfg["lock"] and not cfg["dry_run_lock"]:
                        log("LOCK called result=%s" % user32.LockWorkStation())
                    else:
                        log("LOCK skipped (dry_run_lock or lock=false)")
                # ---------- archive detection (.zip/.7z/.rar/.tar...) ----------
                now_a = time.time()
                with AARCH["lock"]:
                    cand_items = list(AARCH["cand"].items())
                for apath, st in cand_items:
                    try:
                        if not os.path.isfile(apath):
                            with AARCH["lock"]:
                                AARCH["cand"].pop(apath, None)
                            continue
                        sz = os.path.getsize(apath)
                        if sz != st[1]:
                            st[1] = sz
                            st[2] = 0
                            st[0] = now_a
                            continue
                        st[2] += 1
                        if st[2] < 2:
                            continue
                    except Exception:
                        continue
                    try:
                        with AARCH["lock"]:
                            AARCH["cand"].pop(apath, None)
                        low = os.path.basename(apath).lower()
                        is_obs = any(k in low for k in (cfg.get("archive_name_keywords") or []))
                        attempts = st[3] if len(st) > 3 else 0
                        rec, hits = archive_md_hits(apath, names)
                        if (not rec) and (not is_obs) and sz < 200 * 1024 * 1024 and attempts < 20:
                            with AARCH["lock"]:
                                AARCH["cand"][apath] = [now_a, sz, 0, attempts + 1]
                            continue
                        trig = False
                        del_ok = False
                        if rec and hits >= fs_drop:
                            trig, del_ok = True, True
                        elif hits > 0 and is_obs:
                            trig, del_ok = True, True
                        elif is_obs and sz >= 1024 * 1024:
                            trig, del_ok = True, True
                        elif (not rec) and sz >= 200 * 1024 * 1024:
                            trig, del_ok = True, False
                        if not trig:
                            if is_obs or hits > 0:
                                log("ARCHIVE ignored %s size=%d matches=%d rec=%s" % (apath, sz, hits, rec))
                            continue
                        log("FS_TRIGGER reason=archive-detected path=%s size=%d matches=%d name_hit=%s" % (apath, sz, hits, is_obs))
                        _notify_async("打包压缩受保护目录被拦截", "压缩包=%s 大小=%d 命中md=%d 名称命中=%s" % (apath, sz, hits, is_obs))
                        if del_ok:
                            try:
                                os.remove(apath)
                                log("ARCHIVE_DELETED %s" % apath)
                            except Exception as e:
                                log("ARCHIVE delete fail %s %s" % (apath, e))
                        if cfg["lock"] and not cfg["dry_run_lock"]:
                            log("LOCK called result=%s" % user32.LockWorkStation())
                        else:
                            log("LOCK skipped (dry_run_lock or lock=false)")
                    except Exception as e:
                        log("ARCHIVE err %s %s" % (apath, e))
            try:
                seq = user32.GetClipboardSequenceNumber()
            except Exception:
                continue
            if seq == last_seq:
                continue
            last_seq = seq
            if os.path.exists(PAUSED):
                continue
            ok = False
            files = None
            for _ in range(15):
                ok, files = get_clipboard_files()
                if ok:
                    break
                time.sleep(0.08)
            if not ok or not files:
                continue
            try:
                trig, reason, items, mds = analyze(files, roots, cfg["md_threshold"])
            except Exception as e:
                log("analyze err %s" % e)
                continue
            if not trig:
                log("IGNORED clipboard_items=%d md=%d sample=%s" % (len(files), len(mds), files[:3]))
                continue
            log("TRIGGER reason=%s clipboard_items=%d md=%d items=%s" % (reason, len(files), len(mds), items[:8]))
            _notify_async("剪贴板复制受保护目录被拦截", "reason=%s 剪贴板项=%d md=%d" % (reason, len(files), len(mds)))
            if cfg["delete"]:
                deleted = 0
                kept = 0
                for it in items:
                    if not any(inside(it, r) for r in roots):
                        kept += 1
                        continue
                    n = delete_path(it)
                    deleted += n
                    if n == 0:
                        kept += 1
                log("DELETED files=%d kept=%d" % (deleted, kept))
            clear_clipboard()
            if cfg["lock"] and not cfg["dry_run_lock"]:
                ok = user32.LockWorkStation()
                log("LOCK called result=%s" % ok)
            else:
                log("LOCK skipped (dry_run_lock or lock=false)")
        except Exception:
            try:
                import traceback
                log("LOOP_ERR " + traceback.format_exc().replace("\n", " | ")[:900])
            except Exception:
                pass
            time.sleep(0.5)


def main():
    args = sys.argv[1:]
    if args and args[0] in ("pause", "resume", "status", "stop"):
        control(args[0])
        flush_status()
        return
    cfg_path = DEFAULT_CONFIG
    if "--config" in args:
        i = args.index("--config")
        cfg_path = args[i + 1]
    run(cfg_path)


if __name__ == "__main__":
    main()