#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
myServer-proxmox-info — Proxmox VE status panel for the Windows desktop
---------------------------------------
* 常驻屏幕右侧、置顶显示
* 实时检测服务器是否在线（TCP / API 双层判断）
* 已配置 Proxmox 凭证时，显示主机 CPU / 内存 / 运行时长，以及每台虚拟机 / LXC 容器的运行状态
* 服务器离线、或某个服务从"运行"变成"停止"时，弹出红色告警 + 提示音
* 登录 Windows 后自动启动

用法:
    pythonw server_pulse.py          # 正常启动（无控制台）
    python  server_pulse.py --selftest   # 只做一次检测并把结果打印出来
"""

import base64
import ctypes
import json
import logging
import logging.handlers
import os
import queue
import socket
import ssl
import sys
import threading
import time
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime

def _app_dir():
    """Running from source: the folder holding this script.
    Running as a PyInstaller EXE: the folder holding the EXE, so config.json
    and logs/ stay next to the program instead of inside the temp unpack dir."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


APP_DIR = _app_dir()


def resource_path(name):
    """Bundled asset (icon) inside the PyInstaller bundle, else next to the app."""
    base = getattr(sys, "_MEIPASS", APP_DIR)
    return os.path.join(base, name)


APP_NAME = "myServer-proxmox-info"
APP_VERSION = "1.0.1"
REPO_URL = "https://github.com/binnoma/myServer-proxmox-info"
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
LOG_DIR = os.path.join(APP_DIR, "logs")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_command():
    """Command line that Windows should run at logon for this installation."""
    if getattr(sys, "frozen", False):
        return f'"{os.path.abspath(sys.executable)}"'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pyw):
        pyw = sys.executable
    return f'"{pyw}" "{os.path.abspath(__file__)}"'


def autostart_enabled():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
        return True
    except Exception:
        return False


def set_autostart(on):
    """Add/remove the HKCU Run entry. No admin rights needed."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except FileNotFoundError:
                pass

# ----------------------------------------------------------------------------- 视觉常量
BG = "#0e141b"
CARD = "#151d26"
CARD2 = "#1b2530"
LINE = "#243141"
TEXT = "#e6eef7"
MUTED = "#8ba0b4"
GREEN = "#34d399"
RED = "#f87171"
AMBER = "#fbbf24"
BLUE = "#60a5fa"

FONT_UI = "Microsoft YaHei UI"
FONT_NUM = "Consolas"
FONT_AR = "Segoe UI"          # 阿拉伯语界面用这个字体，字距与连写最稳

LANGUAGES = {"zh": "中文", "en": "English", "ar": "العربية"}

STRINGS = {
    "zh": {
        "state_checking": "检测中…",
        "state_online": "服务器在线",
        "state_degraded": "服务异常",
        "state_offline": "服务器离线",
        "cpu": "CPU", "cores": "核", "mem": "内存", "uptime": "运行时长",
        "services": "服务状态", "count_running": "{r}/{t} 运行",
        "waiting": "等待第一次检测…",
        "last_check": "上次检测 {time}  ·  每 {n}s 刷新",
        "no_data_none": "暂无服务数据\n在设置里填入 Proxmox 凭证即可显示虚拟机/容器列表",
        "no_data": "暂无服务数据",
        "msg_online_ok": "运行正常",
        "msg_online_noauth": "在线（未配置凭证，仅端口检测）",
        "msg_offline_unreachable": "主机无响应（ping 不通）",
        "msg_offline_port": "主机可达，但 {port} 端口无响应",
        "msg_api_unauthorized": "凭证无效或权限不足（401/403）",
        "msg_auth_locked": "连续 3 次认证失败，已暂停自动登录（避免账号被锁）——请在设置里更正凭证或改用 API Token",
        "msg_api_error": "API 异常：{detail}",
        "msg_check_error": "检测异常：{detail}",
        "kind_vm": "虚拟机", "kind_ct": "容器", "kind_tpl": "模板", "kind_port": "端口",
        "stopped_suffix": "已停止",
        "menu_refresh": "立即刷新", "menu_settings": "设置…",
        "menu_open_web": "打开服务器管理页面", "menu_collapse": "折叠 / 展开", "menu_quit": "退出",
        "menu_autostart": "开机自启",
        "alert_offline": "服务器离线", "alert_recovered": "服务器已恢复",
        "alert_degraded": "服务异常", "alert_stopped": "服务已停止",
        "alert_stopped_body": "{name}（{kind}）已停止运行",
        "alert_recovered_body": "{host}:{port} 重新在线",
        "alert_hint": "点击关闭 · 8 秒后自动消失",
        "settings_title": f"{APP_NAME} Settings",
        "name": "服务器名称", "host": "IP 地址 / 主机名", "port": "端口",
        "auth": "认证方式", "mode_none": "仅检测在线（不需要账号）",
        "mode_token": "API Token（推荐）", "mode_password": "用户名 + 密码",
        "user": "用户名（PAM 账号，如 root@pam）",
        "password": "密码（仅 password 模式使用）",
        "token_id": "Token ID（格式 user@realm!tokenname）",
        "token_secret": "Token Secret",
        "interval": "检查间隔（秒）", "language": "界面语言",
        "settings_hint": ("提示：在 Proxmox 网页 → 数据中心 → 权限 → API 令牌 → 添加，"
                          "取消勾选“特权分离”可简化权限；角色选 PVEAuditor 即可只读监控。"
                          "Token 只在创建时显示一次，请复制后粘贴到这里。"),
        "save": "保存并应用", "cancel": "取消",
        "tip_collapse": "折叠", "tip_settings": "设置", "tip_close": "退出", "tip_refresh": "立即刷新",
        "slogan": "来自阿联酋，倾注热爱打造",
    },
    "en": {
        "state_checking": "Checking…",
        "state_online": "Server online",
        "state_degraded": "Service degraded",
        "state_offline": "Server offline",
        "cpu": "CPU", "cores": "cores", "mem": "Memory", "uptime": "Uptime",
        "services": "Services", "count_running": "{r}/{t} running",
        "waiting": "Waiting for first check…",
        "last_check": "Last check {time}  ·  every {n}s",
        "no_data_none": "No service data yet\nAdd Proxmox credentials in Settings to list VMs and containers",
        "no_data": "No service data",
        "msg_online_ok": "Running normally",
        "msg_online_noauth": "Online (no credentials, port check only)",
        "msg_offline_unreachable": "No response from host (ping failed)",
        "msg_offline_port": "Host reachable, but port {port} is not responding",
        "msg_api_unauthorized": "Invalid credentials or insufficient permission (401/403)",
        "msg_auth_locked": "3 failed logins in a row — auto-login paused to avoid a lockout. Fix credentials in Settings or use an API token.",
        "msg_api_error": "API error: {detail}",
        "msg_check_error": "Check error: {detail}",
        "kind_vm": "VM", "kind_ct": "CT", "kind_tpl": "Template", "kind_port": "Port",
        "stopped_suffix": "stopped",
        "menu_refresh": "Refresh now", "menu_settings": "Settings…",
        "menu_open_web": "Open server console", "menu_collapse": "Collapse / expand", "menu_quit": "Quit",
        "menu_autostart": "Start with Windows",
        "alert_offline": "Server offline", "alert_recovered": "Server recovered",
        "alert_degraded": "Service degraded", "alert_stopped": "Service stopped",
        "alert_stopped_body": "{name} ({kind}) has stopped",
        "alert_recovered_body": "{host}:{port} is back online",
        "alert_hint": "Click to dismiss · auto-closes in 8s",
        "settings_title": f"{APP_NAME} Settings",
        "name": "Display name", "host": "IP address / hostname", "port": "Port",
        "auth": "Authentication", "mode_none": "Reachability only (no account)",
        "mode_token": "API token (recommended)", "mode_password": "Username + password",
        "user": "Username (PAM account, e.g. root@pam)",
        "password": "Password (password mode only)",
        "token_id": "Token ID (user@realm!tokenname)",
        "token_secret": "Token secret",
        "interval": "Check interval (seconds)", "language": "Interface language",
        "settings_hint": ("Tip: Proxmox web → Datacenter → Permissions → API Tokens → Add. "
                          "Uncheck “Privilege Separation”; role PVEAuditor is enough for read-only. "
                          "The secret is shown only once — copy it here."),
        "save": "Save & apply", "cancel": "Cancel",
        "tip_collapse": "Collapse", "tip_settings": "Settings", "tip_close": "Quit", "tip_refresh": "Refresh",
        "slogan": "Built with love from the UAE",
    },
    "ar": {
        "state_checking": "جارٍ الفحص…",
        "state_online": "الخادم متصل",
        "state_degraded": "خدمة غير طبيعية",
        "state_offline": "الخادم غير متصل",
        "cpu": "المعالج", "cores": "أنوية", "mem": "الذاكرة", "uptime": "مدة التشغيل",
        "services": "حالة الخدمات", "count_running": "{r}/{t} يعمل",
        "waiting": "بانتظار أول فحص…",
        "last_check": "آخر فحص {time}  ·  كل {n} ثانية",
        "no_data_none": "لا توجد بيانات خدمات\nأدخل بيانات اعتماد Proxmox في الإعدادات لعرض الأجهزة والحاويات",
        "no_data": "لا توجد بيانات",
        "msg_online_ok": "يعمل بشكل طبيعي",
        "msg_online_noauth": "متصل (بدون بيانات اعتماد، فحص المنفذ فقط)",
        "msg_offline_unreachable": "لا استجابة من المضيف (فشل ping)",
        "msg_offline_port": "المضيف متاح لكن المنفذ {port} لا يستجيب",
        "msg_api_unauthorized": "بيانات الاعتماد غير صالحة أو الصلاحيات غير كافية (401/403)",
        "msg_auth_locked": "فشل تسجيل الدخول 3 مرات متتالية، تم إيقاف تسجيل الدخول التلقائي مؤقتاً لتجنب إغلاق الحساب. صحّح بيانات الاعتماد أو استخدم رمز API.",
        "msg_api_error": "خطأ في API: {detail}",
        "msg_check_error": "خطأ في الفحص: {detail}",
        "kind_vm": "جهاز افتراضي", "kind_ct": "حاوية", "kind_tpl": "قالب", "kind_port": "منفذ",
        "stopped_suffix": "متوقف",
        "menu_refresh": "تحديث الآن", "menu_settings": "الإعدادات…",
        "menu_open_web": "فتح صفحة الإدارة", "menu_collapse": "طي / توسيع", "menu_quit": "خروج",
        "menu_autostart": "ابدأ مع ويندوز",
        "alert_offline": "الخادم غير متصل", "alert_recovered": "عاد الخادم للعمل",
        "alert_degraded": "خدمة غير طبيعية", "alert_stopped": "توقفت خدمة",
        "alert_stopped_body": "توقف {name} ({kind})",
        "alert_recovered_body": "{host}:{port} عاد متصلاً",
        "alert_hint": "انقر للإغلاق · يختفي بعد 8 ثوانٍ",
        "settings_title": f"إعدادات {APP_NAME}",
        "name": "اسم الخادم", "host": "عنوان IP / اسم المضيف", "port": "المنفذ",
        "auth": "طريقة المصادقة", "mode_none": "فحص الاتصال فقط",
        "mode_token": "رمز API الموصى به", "mode_password": "اسم المستخدم وكلمة المرور",
        "user": "اسم المستخدم",
        "password": "كلمة المرور",
        "token_id": "معرّف الرمز",
        "token_secret": "سر الرمز",
        "interval": "فاصل الفحص بالثواني", "language": "لغة الواجهة",
        "settings_hint": ("تلميح: أنشئ رمز API من صفحة Proxmox: مركز البيانات، ثم الأذونات، ثم رموز API. "
                          "أزل تحديد «فصل الامتيازات»، والدور PVEAuditor يكفي للقراءة فقط. "
                          "يظهر السر مرة واحدة فقط، فانسخه والصقه هنا."),
        "save": "حفظ وتطبيق", "cancel": "إلغاء",
        "tip_collapse": "طي", "tip_settings": "إعدادات", "tip_close": "خروج", "tip_refresh": "تحديث",
        "slogan": "صُنع بحب من الإمارات",
    },
}


def tr(lang, key, **kw):
    table = STRINGS.get(lang) or STRINGS["zh"]
    text = table.get(key) or STRINGS["zh"].get(key, key)
    if kw:
        try:
            return text.format(**kw)
        except Exception:
            return text
    return text

DEFAULT_CONFIG = {
    "lang": "en",
    "server": {
        "name": "内部服务器 (Proxmox VE)",
        "host": "192.168.0.25",
        "port": 8006,
        "scheme": "https",
    },
    "auth": {
        "mode": "none",          # none | token | password
        "user": "root@pam",
        "password": "",
        "token_id": "",
        "token_secret": "",
    },
    "check_interval": 10,
    "extra_endpoints": [],       # [{"name":"NAS","host":"192.168.0.30","port":5000}]
    "ui": {
        "width": 330,
        "collapsed_width": 54,
        "opacity": 0.97,
        "always_on_top": True,
        "start_collapsed": False,
        "side": "right",
    },
    "alerts": {
        "popup": True,
        "sound": True,
        "on_service_stop": True,
    },
}


# ----------------------------------------------------------------------------- 配置
def deep_merge(base, patch):
    out = json.loads(json.dumps(base))
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _make_blob(data: bytes):
    buf = ctypes.create_string_buffer(data, len(data))
    return _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def secret_encrypt(text: str) -> str:
    """用 Windows DPAPI（当前用户范围）加密，失败时退化为 base64。"""
    if not text:
        return ""
    if os.name == "nt":
        try:
            inblob, _buf = _make_blob(text.encode("utf-8"))
            out = _BLOB()
            ok = ctypes.windll.crypt32.CryptProtectData(
                ctypes.byref(inblob), None, None, None, None, 0x1, ctypes.byref(out)
            )
            if ok:
                data = ctypes.string_at(out.pbData, out.cbData)
                ctypes.windll.kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
                return "dpapi:" + base64.b64encode(data).decode()
        except Exception:
            pass
    return "b64:" + base64.b64encode(text.encode("utf-8")).decode()


def secret_decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        if token.startswith("dpapi:"):
            raw = base64.b64decode(token[6:])
            inblob, _buf = _make_blob(raw)
            out = _BLOB()
            ok = ctypes.windll.crypt32.CryptUnprotectData(
                ctypes.byref(inblob), None, None, None, None, 0x1, ctypes.byref(out)
            )
            if not ok:
                return ""
            data = ctypes.string_at(out.pbData, out.cbData)
            ctypes.windll.kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
            return data.decode("utf-8", "replace")
        if token.startswith("b64:"):
            return base64.b64decode(token[4:]).decode("utf-8", "replace")
    except Exception:
        return ""
    return token


def load_config() -> dict:
    if not os.path.exists(CONFIG_PATH):
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        save_config(cfg)
        return cfg
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        raw = {}
    cfg = deep_merge(DEFAULT_CONFIG, raw)
    auth = cfg["auth"]
    auth["password"] = secret_decrypt(auth.pop("password_enc", "")) or auth.get("password", "")
    auth["token_secret"] = secret_decrypt(auth.pop("token_secret_enc", "")) or auth.get("token_secret", "")
    return cfg


def save_config(cfg: dict) -> None:
    data = json.loads(json.dumps(cfg))
    auth = data["auth"]
    auth["password_enc"] = secret_encrypt(auth.pop("password", "") or "")
    auth["token_secret_enc"] = secret_encrypt(auth.pop("token_secret", "") or "")
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


# ----------------------------------------------------------------------------- 小工具
def setup_logging():
    os.makedirs(LOG_DIR, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        os.path.join(LOG_DIR, "myserver-proxmox-info.log"), maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def fmt_uptime(sec, lang="zh"):
    try:
        sec = int(sec or 0)
    except Exception:
        return "—"
    if sec <= 0:
        return "—"
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if lang == "zh":
        if d:
            return f"{d}天{h}小时"
        if h:
            return f"{h}小时{m}分"
        return f"{m}分钟"
    # 英文与阿拉伯语都用紧凑的 d/h/m，避免阿拉伯语长词撑破布局
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    return f"{m}m"


def fmt_bytes(n):
    try:
        n = float(n)
    except Exception:
        return "—"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.0f}{unit}" if unit in ("B", "KB") else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}PB"


def tcp_check(host, port, timeout=3.0):
    t0 = time.time()
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True, int((time.time() - t0) * 1000), ""
    except Exception as e:
        return False, None, f"{type(e).__name__}: {e}"


def icmp_check(host, timeout_ms=1500):
    """主机层面是否可达（只在 TCP 失败时用一次，用于区分"主机宕机"与"服务端口不通"）。"""
    try:
        import subprocess
        creation = 0x08000000 if os.name == "nt" else 0
        r = subprocess.run(
            ["ping", "-n", "1", "-w", str(timeout_ms), host],
            capture_output=True, creationflags=creation, timeout=timeout_ms / 1000 + 2,
        )
        return r.returncode == 0
    except Exception:
        return False


# ----------------------------------------------------------------------------- Proxmox API
class ApiError(Exception):
    def __init__(self, msg, code=0):
        super().__init__(msg)
        self.msg = msg
        self.code = code


class Proxmox:
    def __init__(self, cfg):
        s = cfg["server"]
        self.base = f'{s.get("scheme", "https")}://{s["host"]}:{s["port"]}/api2/json'
        self.cfg = cfg
        self.ctx = ssl._create_unverified_context()
        self._ticket = None
        self._csrf = None
        self._ticket_ts = 0.0

    # --- 底层请求
    def _open(self, path, method="GET", form=None, with_auth=True):
        url = self.base + path
        data = urllib.parse.urlencode(form).encode() if form else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/x-www-form-urlencoded")
        auth = self.cfg["auth"]
        if with_auth and auth.get("mode") == "token":
            req.add_header(
                "Authorization",
                f'PVEAPIToken={auth.get("token_id", "")}={auth.get("token_secret", "")}',
            )
        elif with_auth and auth.get("mode") == "password":
            self._ensure_ticket()
            # Proxmox VE 9 rejects a quoted cookie value with 401 — send it bare.
            req.add_header("Cookie", f"PVEAuthCookie={self._ticket}")
            if method != "GET":
                req.add_header("CSRFPreventionToken", self._csrf or "")
        try:
            with urllib.request.urlopen(req, context=self.ctx, timeout=8) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            msg = body
            try:
                j = json.loads(body)
                msg = j.get("errors") or j.get("message") or body
                if isinstance(msg, dict):
                    msg = "; ".join(f"{k}: {v}" for k, v in msg.items())
            except Exception:
                pass
            raise ApiError(str(msg)[:200], e.code)
        except Exception as e:
            raise ApiError(str(e)[:200])

    def _ensure_ticket(self):
        if self._ticket and time.time() - self._ticket_ts < 5400:
            return
        auth = self.cfg["auth"]
        res = self._open(
            "/access/ticket", "POST",
            {"username": auth.get("user", "root@pam"), "password": auth.get("password", "")},
            with_auth=False,
        )
        data = res.get("data") or {}
        self._ticket = data.get("ticket")
        self._csrf = data.get("CSRFPreventionToken")
        self._ticket_ts = time.time()
        if not self._ticket:
            raise ApiError("登录失败：未取得 ticket，请检查用户名与密码")

    def get(self, path):
        res = self._open(path)
        if res.get("data") is None:
            raise ApiError("返回数据为空")
        return res["data"]

    # --- 业务
    def fetch(self):
        nodes = self.get("/nodes") or []
        resources = self.get("/cluster/resources") or []

        node_info = None
        for n in nodes:
            if n.get("status") == "online":
                node_info = n
                break
        if node_info is None and nodes:
            node_info = nodes[0]

        services = []
        for it in resources:
            t = it.get("type")
            if t not in ("qemu", "lxc"):
                continue
            name = it.get("name") or f'{t}-{it.get("vmid")}'
            kid = "vm" if t == "qemu" else "ct"
            if it.get("template"):
                kid = "tpl"
            services.append({
                "key": f'{t}/{it.get("vmid")}',
                "name": name,
                "kind": kid,
                "status": it.get("status", "unknown"),
                "uptime": it.get("uptime"),
                "vmid": it.get("vmid"),
                "node": it.get("node"),
                "mem": it.get("mem"),
                "maxmem": it.get("maxmem"),
            })
        services.sort(key=lambda x: (x["status"] != "running", x["kind"], str(x["name"]).lower()))

        host = None
        if node_info:
            host = {
                "name": node_info.get("node"),
                "cpu_pct": round(float(node_info.get("cpu") or 0) * 100, 1),
                "cpu_count": node_info.get("maxcpu"),
                "mem": node_info.get("mem"),
                "maxmem": node_info.get("maxmem"),
                "uptime": node_info.get("uptime"),
                "version": None,
            }
        return host, services, len(nodes)


# ----------------------------------------------------------------------------- 检测线程
class Checker(threading.Thread):
    def __init__(self, cfg, out_q, stop_evt):
        super().__init__(daemon=True, name="Checker")
        self.cfg = cfg
        self.out_q = out_q
        self.stop_evt = stop_evt
        self.interval = max(3, int(cfg.get("check_interval", 10)))
        self.api = Proxmox(cfg)
        self.prev_ok = False
        self.auth_fail = 0          # 连续认证失败次数（防止把账号试到被锁）
        self.auth_paused = False

    def run(self):
        while not self.stop_evt.is_set():
            snap = self.check_once()
            self.out_q.put(snap)
            if self.stop_evt.wait(self.interval):
                break

    def check_once(self):
        s = self.cfg["server"]
        host, port = s.get("host"), int(s.get("port", 8006))
        if self.cfg.get("demo"):
            return make_demo_snapshot(self.cfg)
        snap = {
            "ts": time.time(),
            "state": "offline", "message": "", "msg_key": "", "msg_args": {}, "latency": None,
            "host": host, "port": port, "server_name": s.get("name", "服务器"),
            "hostinfo": None, "services": [], "node_count": None,
            "auth_mode": self.cfg["auth"].get("mode", "none"),
            "checked_at": datetime.now().strftime("%H:%M:%S"),
        }

        ok, latency, err = tcp_check(host, port, timeout=4)
        snap["latency"] = latency
        if not ok:
            reachable = icmp_check(host)
            snap["state"] = "offline"
            if not reachable:
                snap["msg_key"] = "msg_offline_unreachable"
            else:
                snap["msg_key"] = "msg_offline_port"
                snap["msg_args"] = {"port": port}
            snap["tcp_error"] = err
            return snap

        # --- 端口在线：附加端点检测
        extras = []
        for ep in self.cfg.get("extra_endpoints", []) or []:
            eok, elat, eerr = tcp_check(ep.get("host"), int(ep.get("port", 0)), timeout=2)
            extras.append({
                "key": f'port/{ep.get("host")}:{ep.get("port")}',
                "name": ep.get("name") or f'{ep.get("host")}:{ep.get("port")}',
                "kind": "port",
                "status": "running" if eok else "stopped",
                "uptime": None,
                "detail": (f'{elat}ms' if eok else "—"),
            })

        mode = self.cfg["auth"].get("mode", "none")
        if mode == "none":
            snap["state"] = "online"
            snap["msg_key"] = "msg_online_noauth"
            snap["services"] = extras
            snap["counts"] = count_services(extras)
            return snap

        if self.auth_paused:
            snap["state"] = "degraded"
            snap["msg_key"] = "msg_auth_locked"
            snap["services"] = extras
            snap["counts"] = count_services(extras)
            return snap

        try:
            hostinfo, services, node_count = self.api.fetch()
            self.auth_fail = 0
            snap["state"] = "online"
            snap["msg_key"] = "msg_online_ok"
            snap["hostinfo"] = hostinfo
            snap["node_count"] = node_count
            snap["services"] = services + extras
            snap["counts"] = count_services(snap["services"])
            logging.info("check ok: %s services=%d", hostinfo, len(services))
            return snap
        except ApiError as e:
            snap["state"] = "degraded"
            if e.code in (401, 403):
                self.auth_fail += 1
                if self.auth_fail >= 3:
                    self.auth_paused = True
                snap["msg_key"] = ("msg_auth_locked" if self.auth_paused
                                   else "msg_api_unauthorized")
            else:
                snap["msg_key"] = "msg_api_error"
                snap["msg_args"] = {"detail": e.msg}
            snap["services"] = extras
            snap["counts"] = count_services(extras)
            logging.warning("api error %s: %s", e.code, e.msg)
            return snap
        except Exception as e:
            snap["state"] = "degraded"
            snap["msg_key"] = "msg_check_error"
            snap["msg_args"] = {"detail": f"{type(e).__name__}: {e}"}
            snap["services"] = extras
            snap["counts"] = count_services(extras)
            return snap


def count_services(items):
    running = sum(1 for s in items if s.get("status") == "running")
    return {"running": running, "total": len(items)}


def make_demo_snapshot(cfg):
    """演示数据：不连接服务器，只用来预览界面效果（--demo 启动参数）。"""
    s = cfg["server"]
    services = [
        {"key": "lxc/100", "name": "docker-server", "kind": "ct", "status": "running",
         "uptime": 190300, "vmid": 100, "node": "pve"},
        {"key": "lxc/101", "name": "docker", "kind": "ct", "status": "running",
         "uptime": 190200, "vmid": 101, "node": "pve"},
        {"key": "qemu/102", "name": "real-estate-win", "kind": "vm", "status": "running",
         "uptime": 86000, "vmid": 102, "node": "pve"},
        {"key": "lxc/103", "name": "amily-tree", "kind": "ct", "status": "running",
         "uptime": 43000, "vmid": 103, "node": "pve"},
        {"key": "qemu/104", "name": "test-sandbox", "kind": "vm", "status": "stopped",
         "uptime": 0, "vmid": 104, "node": "pve"},
    ]
    return {
        "ts": time.time(), "state": "online", "msg_key": "msg_online_ok",
        "msg_args": {}, "latency": 3, "host": s.get("host"), "port": s.get("port"),
        "server_name": s.get("name", "服务器"), "auth_mode": "demo",
        "node_count": 1,
        "hostinfo": {"name": "pve", "cpu_pct": 7.4, "cpu_count": 8,
                     "mem": 6.2 * 1024**3, "maxmem": 16 * 1024**3,
                     "uptime": 190400, "version": None},
        "services": services, "counts": count_services(services),
        "checked_at": datetime.now().strftime("%H:%M:%S"),
    }


# ----------------------------------------------------------------------------- 桌面窗口
def work_area():
    """返回不含任务栏的可用桌面区域 (left, top, right, bottom)。"""
    try:
        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]
        r = RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
        if r.right > r.left and r.bottom > r.top:
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    return 0, 0, 1920, 1040


class MyServerApp:
    def __init__(self, root, cfg):
        import tkinter as tk
        self.tk = tk
        self.root = root
        try:
            root.iconbitmap(default=resource_path("app.ico"))
        except Exception:
            pass
        self.cfg = cfg
        self.q = queue.Queue()
        self.stop_evt = threading.Event()
        self.checker = None
        self.prev_snapshot = None
        self.collapsed = bool(cfg["ui"].get("start_collapsed"))
        self.last_snap = None
        self.svc_rows = {}
        self.set_lang(cfg.get("lang", "en"))
        self.UI_FONT = FONT_AR if self.rtl else FONT_UI

        self.expanded_w = int(cfg["ui"].get("width", 330))
        self.collapsed_w = int(cfg["ui"].get("collapsed_width", 54))
        self.wa = work_area()

        root.overrideredirect(True)
        root.title(APP_NAME)
        root.configure(bg=BG)
        try:
            root.attributes("-topmost", bool(cfg["ui"].get("always_on_top", True)))
            root.attributes("-alpha", float(cfg["ui"].get("opacity", 0.97)))
        except Exception:
            pass

        self.wrap = tk.Frame(self.root, bg=BG, highlightthickness=1, highlightbackground=LINE)
        self.wrap.pack(fill="both", expand=True)
        self._build_ui()
        self.place_window()
        self.start_checker()
        self.root.after(300, self.poll_queue)

    # ---------- 语言
    def set_lang(self, lang):
        self.lang = lang if lang in STRINGS else "en"
        self.rtl = self.lang == "ar"

    def t(self, key, **kw):
        return tr(self.lang, key, **kw)

    def rebuild_ui(self):
        """语言切换后重建整个界面（布局方向会随之镜像）。"""
        for w in self.wrap.winfo_children():
            w.destroy()
        self.UI_FONT = FONT_AR if self.rtl else FONT_UI
        self._build_ui()
        self.place_window()
        if self.last_snap:
            self.apply(self.last_snap, render_only=True)

    # ---------- 布局
    def _build_ui(self):
        tk = self.tk
        rtl = self.rtl
        F = self.UI_FONT
        near = "right" if rtl else "left"       # 靠"起点"的一侧
        far = "left" if rtl else "right"        # 靠"末尾"的一侧
        anchor = "e" if rtl else "w"
        justify = "right" if rtl else "left"

        # ===== 折叠条（未展开时显示）
        self.collapsed_bar = tk.Frame(self.wrap, bg=BG)
        self.c_dot = tk.Canvas(self.collapsed_bar, width=26, height=26, bg=BG, highlightthickness=0)
        self.c_dot.pack(pady=(14, 4))
        self.c_text = tk.Label(self.collapsed_bar, text="—", bg=BG, fg=MUTED,
                               font=(FONT_NUM, 9), justify="center")
        self.c_text.pack()
        self.c_dot.bind("<Button-1>", lambda e: self.toggle_collapse())

        # ===== 展开主体
        self.main = tk.Frame(self.wrap, bg=BG)

        # 顶部：状态点 / 标题 / 操作按钮
        top = tk.Frame(self.main, bg=BG)
        top.pack(fill="x", padx=14, pady=(12, 0))
        self.dot = tk.Canvas(top, width=12, height=12, bg=BG, highlightthickness=0)
        self.dot.pack(side=near)
        self.dot_id = self.dot.create_oval(2, 2, 10, 10, fill=MUTED, outline="")
        tk.Label(top, text=APP_NAME, bg=BG, fg=MUTED,
                 font=(FONT_UI, 8, "bold")).pack(side=near, padx=(7, 0) if not rtl else (0, 7))
        btn_close = tk.Label(top, text="✕", bg=BG, fg="#5b6b7c", font=(FONT_UI, 10), cursor="hand2")
        btn_close.pack(side=far)
        btn_close.bind("<Button-1>", lambda e: self.quit())
        btn_collapse = tk.Label(top, text="◂" if rtl else "▸", bg=BG, fg="#5b6b7c",
                                font=(FONT_UI, 11), cursor="hand2")
        btn_collapse.pack(side=far, padx=(10, 0) if not rtl else (0, 10))
        btn_collapse.bind("<Button-1>", lambda e: self.toggle_collapse())
        btn_set = tk.Label(top, text="⚙", bg=BG, fg="#5b6b7c", font=(FONT_UI, 10), cursor="hand2")
        btn_set.pack(side=far, padx=(8, 0) if not rtl else (0, 8))
        btn_set.bind("<Button-1>", lambda e: SettingsDialog(self))

        # 状态大标题
        self.state_label = tk.Label(self.main, text=self.t("state_checking"), bg=BG, fg=MUTED,
                                    font=(F, 17, "bold"), anchor=anchor, justify=justify)
        self.state_label.pack(fill="x", padx=14, pady=(8, 0))
        self.sub_label = tk.Label(self.main, text="", bg=BG, fg=MUTED, font=(FONT_NUM, 8),
                                  anchor=anchor, justify=justify, wraplength=self.expanded_w - 28)
        self.sub_label.pack(fill="x", padx=14, pady=(2, 0))

        # 主机指标卡片
        self.card = tk.Frame(self.main, bg=CARD, highlightthickness=1, highlightbackground=CARD)
        self.card.pack(fill="x", padx=12, pady=(12, 0))

        self.cpu_val, self.cpu_bar = self._metric_row("cpu", 0)
        self.mem_val, self.mem_bar = self._metric_row("mem", 1)
        self.up_val = self._metric_row("uptime", 2, bar=False)[0]

        # 服务列表标题
        head = tk.Frame(self.main, bg=BG)
        head.pack(fill="x", padx=14, pady=(14, 4))
        tk.Label(head, text=self.t("services"), bg=BG, fg=TEXT,
                 font=(F, 9, "bold")).pack(side=near)
        self.count_label = tk.Label(head, text="", bg=BG, fg=MUTED, font=(FONT_NUM, 8))
        self.count_label.pack(side=near, padx=(8, 0) if not rtl else (0, 8))
        self.btn_refresh = tk.Label(head, text="⟳", bg=BG, fg="#5b6b7c", font=(FONT_UI, 11),
                                    cursor="hand2")
        self.btn_refresh.pack(side=far)
        self.btn_refresh.bind("<Button-1>", lambda e: self.refresh_now())

        # 服务列表（可滚动）
        self.list_wrap = tk.Frame(self.main, bg=BG)
        self.list_wrap.pack(fill="both", expand=True, padx=10, pady=(0, 4))
        self.canvas = tk.Canvas(self.list_wrap, bg=BG, highlightthickness=0, bd=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.rows = tk.Frame(self.canvas, bg=BG)
        self.canvas_win = self.canvas.create_window((0, 0), window=self.rows, anchor="nw")
        self.rows.bind("<Configure>",
                       lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfigure(self.canvas_win, width=e.width))
        for w in (self.canvas, self.rows, self.list_wrap):
            w.bind("<MouseWheel>", self._on_wheel)

        # 底部：检测时间 + 品牌签名
        foot = tk.Frame(self.main, bg=BG)
        foot.pack(fill="x", side="bottom", padx=14, pady=(4, 8))
        self.footer = tk.Label(foot, text=self.t("waiting"), bg=BG, fg="#5b6b7c",
                               font=(FONT_NUM, 8), anchor=anchor, justify=justify)
        self.footer.pack(fill="x")
        brand = tk.Label(foot, text=f'{self.t("slogan")}  ·  @binnoma  ·  GitHub ↗',
                         bg=BG, fg="#46566a", font=(FONT_UI, 7), anchor=anchor,
                         justify=justify, cursor="hand2")
        brand.pack(fill="x", pady=(5, 0))
        brand.bind("<Button-1>", lambda e: self.open_repo())
        tk.Label(foot, text=f'v{APP_VERSION}', bg=BG, fg="#2f3a47",
                 font=(FONT_NUM, 7), anchor=anchor).pack(fill="x", pady=(1, 0))

        # 右键菜单
        self.build_menu()

        for w in (self.wrap, self.main, self.state_label, self.canvas, self.rows):
            w.bind("<Button-3>", self._popup_menu)

        if self.collapsed:
            self.main.pack_forget()
            self.collapsed_bar.pack(fill="both", expand=True)
        else:
            self.collapsed_bar.pack_forget()
            self.main.pack(fill="both", expand=True)

    def build_menu(self):
        tk = self.tk
        self.menu = tk.Menu(self.root, tearoff=0, bg=CARD2, fg=TEXT,
                            activebackground=BLUE, activeforeground="#0b1117",
                            borderwidth=0, font=(FONT_UI, 9))
        self.menu.add_command(label=self.t("menu_refresh"), command=self.refresh_now)
        self.menu.add_command(label=self.t("menu_settings"), command=lambda: SettingsDialog(self))
        self.menu.add_command(label=self.t("menu_open_web"), command=self.open_web)
        self.menu.add_separator()
        self.menu.add_command(label=self.t("menu_collapse"), command=self.toggle_collapse)
        self.autostart_var = tk.BooleanVar(value=autostart_enabled())
        self.menu.add_checkbutton(label=self.t("menu_autostart"),
                                  variable=self.autostart_var,
                                  command=self.toggle_autostart)
        self.menu.add_command(label=self.t("menu_quit"), command=self.quit)

    def toggle_autostart(self):
        want = bool(self.autostart_var.get())
        try:
            set_autostart(want)
        except Exception as e:
            logging.warning("autostart change failed: %s", e)
            self.autostart_var.set(autostart_enabled())
            return
        logging.info("autostart %s", "enabled" if want else "disabled")

    def _metric_row(self, title_key, index, bar=True):
        tk = self.tk
        row = tk.Frame(self.card, bg=CARD)
        row.pack(fill="x", padx=10, pady=(7 if index == 0 else 3, 3))
        near = "right" if self.rtl else "left"
        far = "left" if self.rtl else "right"
        tk.Label(row, text=self.t(title_key), bg=CARD, fg=MUTED,
                 font=(self.UI_FONT, 8)).pack(side=near)
        val = tk.Label(row, text="—", bg=CARD, fg=TEXT, font=(FONT_NUM, 9))
        val.pack(side=far)
        bar_cv = None
        if bar:
            bar_cv = tk.Canvas(self.card, height=5, bg=CARD2, highlightthickness=0, bd=0)
            bar_cv.pack(fill="x", padx=10, pady=(0, 5))
            bar_cv.create_rectangle(0, 0, 0, 5, fill=GREEN, outline="", tags="fill")
        if index == 2:
            row.pack_configure(pady=(3, 8))
        return val, bar_cv

    def _set_bar(self, cv, pct, color=None):
        if not cv:
            return
        w = max(cv.winfo_width(), 10)
        pct = max(0.0, min(100.0, float(pct or 0)))
        color = color or (GREEN if pct < 70 else (AMBER if pct < 90 else RED))
        cv.coords("fill", 0, 0, int(w * pct / 100.0), 5)
        cv.itemconfigure("fill", fill=color)

    def _on_wheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _popup_menu(self, event):
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    # ---------- 窗口位置
    def place_window(self):
        left, top, right, bottom = work_area()
        w = self.collapsed_w if self.collapsed else self.expanded_w
        h = bottom - top
        x = right - w if self.cfg["ui"].get("side", "right") == "right" else left
        self.root.geometry(f"{w}x{h}+{x}+{top}")

    def toggle_collapse(self):
        self.collapsed = not self.collapsed
        if self.collapsed:
            self.main.pack_forget()
            self.collapsed_bar.pack(fill="both", expand=True)
        else:
            self.collapsed_bar.pack_forget()
            self.main.pack(fill="both", expand=True)
        self.place_window()
        if self.last_snap:
            self.apply(self.last_snap, render_only=True)

    # ---------- 检测线程控制
    def start_checker(self):
        self.stop_checker()
        self.stop_evt = threading.Event()
        self.checker = Checker(self.cfg, self.q, self.stop_evt)
        self.checker.start()

    def stop_checker(self):
        if self.stop_evt:
            self.stop_evt.set()

    def refresh_now(self):
        self.btn_refresh.configure(fg=BLUE)
        self.start_checker()

    def restart_with_config(self, cfg):
        lang_changed = cfg.get("lang", "zh") != self.lang
        self.cfg = cfg
        self.expanded_w = int(cfg["ui"].get("width", 330))
        if lang_changed:
            self.set_lang(cfg.get("lang", "en"))
            self.rebuild_ui()
        else:
            self.build_menu()
            self.place_window()
            if self.last_snap:
                self.apply(self.last_snap, render_only=True)
        self.start_checker()

    def open_web(self):
        s = self.cfg["server"]
        url = f'{s.get("scheme", "https")}://{s["host"]}:{s["port"]}/'
        try:
            os.startfile(url)
        except Exception:
            pass

    def open_repo(self):
        try:
            os.startfile(REPO_URL)
        except Exception:
            pass

    # ---------- 快照处理
    def poll_queue(self):
        try:
            while True:
                snap = self.q.get_nowait()
                self.apply(snap)
        except queue.Empty:
            pass
        self.root.after(400, self.poll_queue)

    def apply(self, snap, render_only=False):
        tk = self.tk
        state = snap["state"]
        color = {"online": GREEN, "degraded": AMBER, "offline": RED}.get(state, MUTED)
        title = self.t({"online": "state_online", "degraded": "state_degraded",
                        "offline": "state_offline"}.get(state, "state_checking"))

        self.dot.itemconfigure(self.dot_id, fill=color)
        self.state_label.configure(text=title, fg=color)
        self.c_dot.delete("all")
        self.c_dot.create_oval(7, 7, 21, 21, fill=color, outline="")

        latency = snap.get("latency")
        sub = f'{snap["host"]}:{snap["port"]}'
        if latency is not None:
            sub += f"  ·  {latency}ms"
        sub += "\n" + self.snap_message(snap)
        self.sub_label.configure(text=sub)
        self.footer.configure(text=self.t("last_check", time=snap.get("checked_at", ""),
                                          n=int(self.cfg.get("check_interval", 10))))

        host = snap.get("hostinfo")
        if host:
            self.cpu_val.configure(text=f'{host["cpu_pct"]:.0f}%  ·  '
                                        f'{host.get("cpu_count") or "?"} {self.t("cores")}')
            self.mem_val.configure(text=f'{fmt_bytes(host.get("mem"))} / {fmt_bytes(host.get("maxmem"))}')
            self.up_val.configure(text=fmt_uptime(host.get("uptime"), self.lang))
            self.root.after(30, lambda: (
                self._set_bar(self.cpu_bar, host["cpu_pct"]),
                self._set_bar(self.mem_bar, 100.0 * (host.get("mem") or 0) / max(1, host.get("maxmem") or 1)),
            ))
        else:
            self.cpu_val.configure(text="—")
            self.mem_val.configure(text="—")
            self.up_val.configure(text="—")
            self._set_bar(self.cpu_bar, 0)
            self._set_bar(self.mem_bar, 0)

        services = snap.get("services", [])
        counts = snap.get("counts") or count_services(services)
        if counts["total"]:
            self.count_label.configure(text=self.t("count_running", r=counts["running"], t=counts["total"]),
                                       fg=(GREEN if counts["running"] == counts["total"] else AMBER))
        else:
            self.count_label.configure(text="—", fg=MUTED)
        self.c_text.configure(text=f'{counts["running"]}/{counts["total"]}',
                              fg=(GREEN if counts["total"] and counts["running"] == counts["total"]
                                  else (RED if state == "offline" else AMBER)))
        self.render_services(services)
        self.last_snap = snap

        if not render_only:
            self.handle_alerts(snap)

    def snap_message(self, snap):
        key = snap.get("msg_key")
        if not key:
            return snap.get("message", "")
        return self.t(key, **snap.get("msg_args", {}))

    def render_services(self, services):
        tk = self.tk
        rtl = self.rtl
        F = self.UI_FONT
        near = "right" if rtl else "left"
        far = "left" if rtl else "right"
        for w in self.rows.winfo_children():
            w.destroy()
        if not services:
            msg = self.t("no_data_none") if self.cfg["auth"].get("mode") == "none" else self.t("no_data")
            tk.Label(self.rows, text=msg, bg=BG, fg="#5b6b7c", font=(F, 8),
                     justify="right" if rtl else "left", anchor="e" if rtl else "w",
                     wraplength=self.expanded_w - 40).pack(
                anchor="e" if rtl else "w", padx=6, pady=10, fill="x")
            return
        for svc in services:
            st = svc.get("status")
            running = st == "running"
            col = GREEN if running else (RED if st in ("stopped", "stopping") else MUTED)
            row = tk.Frame(self.rows, bg=CARD if running else BG, highlightthickness=0)
            row.pack(fill="x", pady=1)
            dot = tk.Canvas(row, width=10, height=10, bg=row["bg"], highlightthickness=0)
            dot.pack(side=near, padx=(8, 0) if not rtl else (0, 8), pady=6)
            dot.create_oval(2, 2, 9, 9, fill=col, outline="")
            name = tk.Label(row, text=svc.get("name", "?"), bg=row["bg"],
                            fg=TEXT if running else "#7d8b99", font=(F, 9),
                            anchor="e" if rtl else "w", justify="right" if rtl else "left")
            name.pack(side=near, padx=(7, 4) if not rtl else (4, 7))
            tail = self.t("kind_" + str(svc.get("kind", "vm")))
            if running and svc.get("uptime"):
                tail += f' · {fmt_uptime(svc["uptime"], self.lang)}'
            elif not running:
                tail += f' · {self.t("stopped_suffix")}'
            if svc.get("detail"):
                tail += f' · {svc["detail"]}'
            tk.Label(row, text=tail, bg=row["bg"], fg="#6b7c8d", font=(FONT_NUM, 7)).pack(
                side=far, padx=(8, 0) if not rtl else (0, 8))
            for w in (row, dot, name):
                w.bind("<MouseWheel>", self._on_wheel)

    # ---------- 告警
    def handle_alerts(self, snap):
        alerts = self.cfg.get("alerts", {})
        prev = self.prev_snapshot
        if prev is not None:
            if prev["state"] != "offline" and snap["state"] == "offline":
                self.alert(self.t("alert_offline"),
                           f'{snap["host"]}:{snap["port"]}\n{self.snap_message(snap)}', "down")
            elif prev["state"] == "offline" and snap["state"] == "online":
                self.alert(self.t("alert_recovered"),
                           self.t("alert_recovered_body", host=snap["host"], port=snap["port"]), "up")
            elif prev["state"] != "degraded" and snap["state"] == "degraded":
                self.alert(self.t("alert_degraded"), self.snap_message(snap), "warn")
            if alerts.get("on_service_stop", True):
                old = {s["key"]: s for s in prev.get("services", [])}
                for s in snap.get("services", []):
                    o = old.get(s["key"])
                    if o and o.get("status") == "running" and s.get("status") != "running":
                        self.alert(self.t("alert_stopped"),
                                   self.t("alert_stopped_body", name=s.get("name"),
                                          kind=self.t("kind_" + str(s.get("kind", "vm")))), "down")
        self.prev_snapshot = snap

    def alert(self, title, body, level="down"):
        logging.warning("ALERT %s: %s", title, body)
        alerts = self.cfg.get("alerts", {})
        if alerts.get("sound", True):
            try:
                import winsound
                winsound.MessageBeep(0x00000010 if level == "down" else 0x00000040)
            except Exception:
                pass
        if not alerts.get("popup", True):
            return
        tk = self.tk
        rtl = self.rtl
        F = self.UI_FONT
        near = "right" if rtl else "left"
        anchor = "e" if rtl else "w"
        color = {"down": RED, "warn": AMBER, "up": GREEN}.get(level, BLUE)
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        try:
            top.attributes("-alpha", 0.98)
        except Exception:
            pass
        frame = tk.Frame(top, bg=CARD, highlightthickness=2, highlightbackground=color)
        frame.pack(fill="both", expand=True)
        head = tk.Frame(frame, bg=CARD)
        head.pack(fill="x", padx=14, pady=(12, 2))
        c = tk.Canvas(head, width=12, height=12, bg=CARD, highlightthickness=0)
        c.pack(side=near)
        c.create_oval(2, 2, 11, 11, fill=color, outline="")
        tk.Label(head, text=title, bg=CARD, fg=color, font=(F, 11, "bold")).pack(
            side=near, padx=(0, 8) if rtl else (8, 0))
        tk.Label(frame, text=body, bg=CARD, fg=TEXT, font=(F, 9),
                 justify="right" if rtl else "left",
                 wraplength=340, anchor=anchor).pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(frame, text=self.t("alert_hint"), bg=CARD, fg="#5b6b7c",
                 font=(F, 7), anchor=anchor).pack(anchor=anchor, padx=14, pady=(0, 10))
        w, h = 400, 132
        left, top_, right, _b = work_area()
        x = right - w - 20
        if self.cfg["ui"].get("side", "right") == "right":
            x = max(left + 20, right - w - int(self.cfg["ui"].get("width", 330)) - 32)
        y = top_ + 60
        top.geometry(f"{w}x{h}+{x}+{y}")
        for widget in (top, frame):
            widget.bind("<Button-1>", lambda e: top.destroy())
        for child in frame.winfo_children():
            child.bind("<Button-1>", lambda e: top.destroy())
        top.after(8000, lambda: top.winfo_exists() and top.destroy())

    # ---------- 生命周期
    def quit(self):
        self.stop_checker()
        try:
            self.root.destroy()
        except Exception:
            pass


# ----------------------------------------------------------------------------- 设置窗口
class SettingsDialog:
    def __init__(self, app):
        self.app = app
        tk = app.tk
        cfg = app.cfg
        lang = app.lang
        rtl = app.rtl
        F = app.UI_FONT
        T = lambda k, **kw: tr(lang, k, **kw)
        anchor = "e" if rtl else "w"
        side_start = "right" if rtl else "left"

        self.top = tk.Toplevel(app.root)
        self.top.title(T("settings_title"))
        self.top.configure(bg=BG)
        self.top.attributes("-topmost", True)
        wa = work_area()
        dlg_w, dlg_h = 470, 880
        dlg_x = max(wa[0] + 20, wa[2] - dlg_w - int(cfg["ui"].get("width", 330)) - 40)
        dlg_y = max(wa[1] + 20, wa[1] + (wa[3] - wa[1] - dlg_h) // 2)
        self.top.geometry(f"{dlg_w}x{dlg_h}+{dlg_x}+{dlg_y}")
        self.top.overrideredirect(False)

        pad = tk.Frame(self.top, bg=BG)
        pad.pack(fill="both", expand=True, padx=18, pady=14)

        # 底部按钮先占位，避免窗口高度不足时被裁掉
        btns = tk.Frame(pad, bg=BG)
        btns.pack(fill="x", side="bottom", pady=(10, 0))

        def label(text, pady=(10, 2), color=MUTED, size=8, bold=False):
            lb = tk.Label(pad, text=text, bg=BG, fg=color,
                          font=(F, size, "bold" if bold else "normal"),
                          anchor=anchor, justify="right" if rtl else "left")
            lb.pack(fill="x", pady=pady)
            return lb

        label(APP_NAME, (0, 8), TEXT, 12, True)

        # ---- 界面语言（放在最上面，改完保存即可整体切换）
        label(T("language"))
        self.lang_labels = {code: f"{name}" for code, name in LANGUAGES.items()}
        self.lang_codes = {v: k for k, v in self.lang_labels.items()}
        self.lang_var = tk.StringVar(value=self.lang_labels.get(lang, "中文"))
        lsel = tk.OptionMenu(pad, self.lang_var, *self.lang_labels.values())
        lsel.configure(bg=CARD2, fg=TEXT, activebackground=LINE, activeforeground=TEXT,
                       highlightthickness=0, bd=0, font=(F, 9), anchor=anchor)
        lsel["menu"].configure(bg=CARD2, fg=TEXT, font=(F, 9))
        lsel.pack(fill="x", pady=(2, 4))

        label(T("name"))
        self.e_name = self._entry(pad, cfg["server"].get("name", ""), font=F)

        row = tk.Frame(pad, bg=BG)
        row.pack(fill="x", pady=(2, 0))
        col1 = tk.Frame(row, bg=BG)
        col1.pack(side=side_start, fill="x", expand=True)
        col2 = tk.Frame(row, bg=BG, width=110)
        col2.pack(side=side_start, padx=(8, 0) if not rtl else (0, 8))
        tk.Label(col1, text=T("host"), bg=BG, fg=MUTED, font=(F, 8), anchor=anchor).pack(
            fill="x", pady=(10, 2))
        self.e_host = self._entry(col1, cfg["server"].get("host", ""), font=F)
        tk.Label(col2, text=T("port"), bg=BG, fg=MUTED, font=(F, 8), anchor=anchor).pack(
            fill="x", pady=(10, 2))
        self.e_port = self._entry(col2, str(cfg["server"].get("port", 8006)), font=F)

        label(T("auth"))
        self.mode_labels = {"none": T("mode_none"), "token": T("mode_token"),
                            "password": T("mode_password")}
        self.mode_codes = {v: k for k, v in self.mode_labels.items()}
        self.mode_var = tk.StringVar(value=self.mode_labels.get(cfg["auth"].get("mode", "none"),
                                                               self.mode_labels["none"]))
        sel = tk.OptionMenu(pad, self.mode_var, *self.mode_labels.values())
        sel.configure(bg=CARD2, fg=TEXT, activebackground=LINE, activeforeground=TEXT,
                      highlightthickness=0, bd=0, font=(F, 9), anchor=anchor)
        sel["menu"].configure(bg=CARD2, fg=TEXT, font=(F, 9))
        sel.pack(fill="x", pady=(2, 4))

        label(T("user"))
        self.e_user = self._entry(pad, cfg["auth"].get("user", "root@pam"), font=F)
        label(T("password"))
        self.e_pass = self._entry(pad, cfg["auth"].get("password", ""), show="•", font=F)
        label(T("token_id"))
        self.e_tid = self._entry(pad, cfg["auth"].get("token_id", ""), font=F)
        label(T("token_secret"))
        self.e_tsec = self._entry(pad, cfg["auth"].get("token_secret", ""), font=F)

        label(T("interval"), (12, 2))
        self.e_int = self._entry(pad, str(cfg.get("check_interval", 10)), font=F)

        tk.Label(pad, text=T("settings_hint"), bg=BG, fg="#5f7285", font=(F, 7),
                 justify="right" if rtl else "left", anchor=anchor,
                 wraplength=420).pack(fill="x", pady=(6, 8))

        save = tk.Label(btns, text=f'  {T("save")}  ', bg=GREEN, fg="#07120d",
                        font=(F, 10, "bold"), cursor="hand2", padx=10, pady=6)
        save.pack(side="left" if rtl else "right")
        save.bind("<Button-1>", lambda e: self.save())
        cancel = tk.Label(btns, text=f'  {T("cancel")}  ', bg=CARD2, fg=TEXT, font=(F, 10),
                          cursor="hand2", padx=10, pady=6)
        cancel.pack(side="left" if rtl else "right", padx=(8, 0) if rtl else (0, 8))
        cancel.bind("<Button-1>", lambda e: self.top.destroy())

    def _entry(self, parent, value, show=None, font=FONT_UI):
        tk = self.app.tk
        e = tk.Entry(parent, bg=CARD2, fg=TEXT, insertbackground=TEXT, relief="flat",
                     font=(font, 9), highlightthickness=1, highlightbackground=LINE,
                     highlightcolor=BLUE, justify="left")
        e.insert(0, value or "")
        if show:
            e.configure(show=show)
        e.pack(fill="x", ipady=4, pady=(0, 2))
        return e

    def save(self):
        cfg = json.loads(json.dumps(self.app.cfg))
        cfg["lang"] = self.lang_codes.get(self.lang_var.get(), self.app.lang)
        cfg["server"]["name"] = self.e_name.get().strip() or "服务器"
        cfg["server"]["host"] = self.e_host.get().strip()
        try:
            cfg["server"]["port"] = int(self.e_port.get().strip())
        except Exception:
            cfg["server"]["port"] = 8006
        cfg["auth"]["mode"] = self.mode_codes.get(self.mode_var.get(), "none")
        cfg["auth"]["user"] = self.e_user.get().strip() or "root@pam"
        cfg["auth"]["password"] = self.e_pass.get()
        cfg["auth"]["token_id"] = self.e_tid.get().strip()
        cfg["auth"]["token_secret"] = self.e_tsec.get().strip()
        try:
            cfg["check_interval"] = max(3, int(self.e_int.get().strip()))
        except Exception:
            cfg["check_interval"] = 10
        save_config(cfg)
        logging.info("config saved: mode=%s host=%s lang=%s",
                     cfg["auth"]["mode"], cfg["server"]["host"], cfg.get("lang"))
        self.top.destroy()
        self.app.restart_with_config(load_config())


# ----------------------------------------------------------------------------- 入口
def acquire_single_instance():
    try:
        k32 = ctypes.windll.kernel32
        handle = k32.CreateMutexW(None, False, "Local\\myServer-proxmox-info_SingleInstance")
        if k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return None
        return handle
    except Exception:
        return True


def main():
    setup_logging()
    if "--selftest" in sys.argv:
        cfg = load_config()
        q, ev = queue.Queue(), threading.Event()
        ch = Checker(cfg, q, ev)
        snap = ch.check_once()
        print(json.dumps(snap, ensure_ascii=False, indent=2))
        return

    mutex = acquire_single_instance()
    if mutex is None:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    import tkinter as tk
    cfg = load_config()
    if "--demo" in sys.argv:
        cfg["demo"] = True
    root = tk.Tk()
    root.withdraw()
    MyServerApp(root, cfg)
    root.deiconify()
    logging.info(f"{APP_NAME} {APP_VERSION} started")
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, "error.log"), "a", encoding="utf-8") as f:
            f.write(datetime.now().isoformat() + "\n")
            f.write(traceback.format_exc() + "\n")
        raise
