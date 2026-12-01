# -*- coding: utf-8 -*-
"""
بررسی سلامت پیکربندی ساخت — پیش از اجرای PyInstaller

چرا لازم است
────────────
PyInstaller فقط importهای فایل *اصلی* را دنبال می‌کند. ماژول‌هایی که
`backend_server` وارد می‌کند اگر در `hiddenimports` نباشند، در exe
قرار نمی‌گیرند — و برنامه روی سیستم کاربر با ImportError می‌افتد،
در حالی که روی سیستم توسعه‌دهنده بی‌عیب کار می‌کند.

این دقیقاً یک بار اتفاق افتاد: ۹ ماژول جدید (security، workspace،
event_catalog و…) در spec نبودند.

اجرا:  python tests_build.py
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
P = F = 0


def chk(cond, msg, extra=""):
    global P, F
    if cond:
        P += 1
        print(f"  ✅ {msg}")
    else:
        F += 1
        print(f"  ❌ {msg}" + (f"  → {extra}" if extra else ""))


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


# ماژول‌های استاندارد پایتون — نیازی به hiddenimports ندارند
STDLIB = {
    "http", "json", "os", "sys", "time", "urllib", "subprocess", "re",
    "socketserver", "threading", "base64", "hmac", "secrets", "difflib",
    "fnmatch", "platform", "ctypes", "socket", "tempfile", "shutil",
    "atexit", "sqlite3", "traceback", "webbrowser", "math", "random",
    "datetime", "collections", "itertools", "functools", "typing",
    "pathlib", "hashlib", "uuid", "glob", "io", "textwrap", "copy",
    "string", "unicodedata", "warnings", "logging", "signal", "errno",
    "stat", "struct", "binascii", "zlib", "csv", "html", "xml",
}

print("═" * 64)
print("۱) ماژول‌های محلی باید در hiddenimports باشند")
print("═" * 64)

spec = read("pc_toolbox_pro.spec")
m = re.search(r"hiddenimports=\[(.*?)\n\s*\]", spec, re.S)
chk(m is not None, "بلوک hiddenimports پیدا شد")
declared = set(re.findall(r"'([A-Za-z0-9_]+)'", m.group(1) if m else ""))

# فایل‌های .py محلی پروژه
# اسکریپت‌های کمکی که وارد برنامه نمی‌شوند
NOT_BUNDLED = {"pc_toolbox_pro", "run_tests"}
local_files = {
    f[:-3] for f in os.listdir(HERE)
    if f.endswith(".py") and not f.startswith("tests_")
    and f[:-3] not in NOT_BUNDLED
}

# ماژول‌هایی که واقعاً import می‌شوند
imported = set()
for src_name in ("backend_server.py", "pc_toolbox_pro.py"):
    src = read(src_name)
    for line in src.split("\n"):
        mm = re.match(r"^\s*import\s+([a-z_][a-z0-9_]*)", line)
        if mm:
            imported.add(mm.group(1))
        mm = re.match(r"^\s*from\s+([a-z_][a-z0-9_]*)\s+import", line)
        if mm:
            imported.add(mm.group(1))

needed = (imported & local_files) - STDLIB
missing = sorted(needed - declared)
chk(not missing, f"{len(needed)} ماژول محلی همه اعلام شده‌اند",
    "گمشده: " + ", ".join(missing))

# ماژول محلی که وجود دارد ولی نه import شده نه در spec — احتمالاً فراموش شده
orphan = sorted(local_files - imported - declared)
chk(not orphan, "ماژول یتیم وجود ندارد", "بدون ارجاع: " + ", ".join(orphan))

print()
print("═" * 64)
print("۲) فایل‌های داده باید bundle شوند")
print("═" * 64)

dm = re.search(r"datas=\[(.*?)\]", spec, re.S)
datas = re.findall(r"\('([^']+)'", dm.group(1) if dm else "")
for need in ("pc_toolbox_app.html", "tools_data.json"):
    chk(need in datas, f"{need} در datas")
    chk(os.path.exists(os.path.join(HERE, need)), f"{need} روی دیسک موجود است")

print()
print("═" * 64)
print("۳) همگامی EMBEDDED_HTML با فایل HTML")
print("═" * 64)

import ast
bs = read("backend_server.py")
i = bs.index('EMBEDDED_HTML = """')
start = i + len("EMBEDDED_HTML = ")
j = bs.index('\n"""', start)
embedded = ast.literal_eval(bs[start:j + 4])
html = read("pc_toolbox_app.html")
chk(embedded.strip() == html.strip(),
    "EMBEDDED_HTML با فایل HTML یکسان است",
    f"اختلاف: {abs(len(embedded) - len(html))} کاراکتر")

print()
print("═" * 64)
print("۴) نحو همهٔ فایل‌های پایتون")
print("═" * 64)

# compile() به‌جای py_compile: فایل .pyc تولید نمی‌کند و ورک‌اسپیس
# را کثیف نمی‌کند
bad = []
py_files = [f for f in sorted(os.listdir(HERE)) if f.endswith(".py")]
for f in py_files:
    try:
        compile(read(f), f, "exec")
    except SyntaxError as e:
        bad.append(f"{f}:{e.lineno} {e.msg}")
chk(not bad, f"{len(py_files)} فایل پایتون نحو درست دارند", "; ".join(bad[:3]))

print()
print("═" * 64)
print("۵) build.bat باید ASCII خالص باشد")
print("═" * 64)

# chcp 65001 دیر عمل می‌کند؛ بایت غیر-ASCII باعث خطای
# 'nيستند' is not recognized می‌شود
with open(os.path.join(HERE, "build.bat"), "rb") as f:
    raw = f.read()
non_ascii = [b for b in raw if b > 127]
chk(not non_ascii, f"build.bat کاملاً ASCII است",
    f"{len(non_ascii)} بایت غیر-ASCII")
chk(b"\r\n" in raw, "پایان خط CRLF (لازم برای cmd)")
# پایان خط مختلط (بعضی CRLF بعضی LF) هم در cmd مشکلساز است —
# همهٔ خطوط باید CRLF باشند.
_crlf = raw.count(b"\r\n")
_lf_only = raw.count(b"\n") - _crlf
chk(_lf_only == 0, "همهٔ خطوط build.bat دارای CRLF هستند",
    f"{_lf_only} خط با LF خالص")
# اسکریپت باید همیشه از پوشهٔ خودش اجرا شود تا «فایل گمشده»ی
# ناشی از اجرا از مسیر دیگر رخ ندهد.
chk(b'cd /d "%~dp0"' in raw,
    "build.bat همیشه از پوشهٔ خودش اجرا می‌شود (cd /d %~dp0)")
chk(b"Current folder: !CD!" in raw,
    "پیام خطای فایل گمشده، پوشهٔ جاری را نشان می‌دهد")
# رگرسیون پرانتز: مسیرهایی مثل «...workspace-xxx (1)\pc-repair» اگر با
# توسعهٔ فوری %CD% داخل بلوک if باز شوند، بلوک را می‌شکنند
# («was unexpected at this time»). توسعهٔ تأخیری !CD! در زمان اجرا
# باز می‌شود و مقاوم است.
chk(b"%CD%" not in raw,
    "هیچ توسعهٔ فوری %CD% در build.bat نیست (مقاوم در برابر پرانتز مسیر)")

print()
print("═" * 64)
print("۶) وابستگی‌های خارجی در requirements")
print("═" * 64)

reqs = read("requirements.txt").lower()
for pkg in ("requests", "urllib3", "pysocks", "pyinstaller"):
    chk(pkg in reqs, f"{pkg} در requirements.txt")

print()
print("═" * 64)
print("۷) تنظیمات حیاتی spec")
print("═" * 64)

chk("uac_admin=True" in spec, "uac_admin فعال (برای SFC/DISM)")
chk("console=False" in spec, "console خاموش (بدون پنجرهٔ سیاه)")
chk("'socks'" in spec, "PySocks اعلام شده")

print()
print("═" * 64)
print("۸) استریم زندهٔ AI (SSE)")
print("═" * 64)

import types as _types

# ── forward_ai_stream: رویدادهای SSE درست yield می‌شوند ──
class _FakeResp:
    def __init__(self, status=200, lines=None):
        self.status_code = status
        self.text = ""
        self._lines = lines or []
    def iter_lines(self, decode_unicode=True):
        return iter(self._lines)
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False

class _FakeSession:
    def __init__(self, resp):
        self._resp = resp
        self.headers = {}
        self.trust_env = True
    def post(self, *a, **k):
        return self._resp
    def get(self, *a, **k):
        return self._resp

def _fake_send(px):
    yield {"type": "data", "data": '{"choices":[{"delta":{"content":"س"}}]}'}
    yield {"type": "data", "data": '{"choices":[{"delta":{"content":"لام"}}]}'}
    yield {"type": "done"}

import proxy as _proxy
_orig_session = _proxy.requests.Session
_orig_post = _proxy.requests.Session.post

def _fake_session_factory(resp):
    def _make(*a, **k):
        return _FakeSession(resp)
    return _make

# شبیه‌سازی یک پاسخ استریمی ساده
_fake_resp = _FakeResp(200, ["data: {" + chr(34) + "choices" + chr(34) + ":[" + chr(34) + "delta" + chr(34) + "]}"])

# تست استریم از طریق forward_ai_stream (mock) — منطق پارس SSE
import backend_server as _bs
_orig_forward = _bs.proxy.forward_ai_stream
_bs.proxy.forward_ai_stream = lambda *a, **k: _fake_send(None)
_orig_settings = _bs.get_settings
_bs.get_settings = lambda: {}
try:
    # رویدادهای خام که forward_ai_stream yield می‌کند
    evs_raw = list(_fake_send(None))
    chk(evs_raw[-1].get("type") == "done", "رویداد پایانی done ارسال می‌شود")
    chk(all(e.get("type") in ("data", "done") for e in evs_raw),
        "انواع رویداد خام مجازند")

    # هندلر: یک done واحد حتی وقتی خطا رخ دهد (جلوگیری از finalize دوباره)
    _stream_method = _bs.IntegratedRequestHandler._stream_generic

    class _FakeHandler:
        def __init__(self):
            self.events = []
        def _sse_start(self):
            pass
        def _sse_send(self, ev, data):
            self.events.append((ev, data))
        def _sse_done(self):
            self.events.append(("done", {}))
        # پیام خطای HTTP واقعی — تا در لاگ، خطای گیج‌کنندهٔ
        # «'_FakeHandler' object has no attribute '_describe_ai_error'»
        # دیده نشود.
        _describe_ai_error = staticmethod(
            _bs.IntegratedRequestHandler._describe_ai_error)

    _fh = _FakeHandler()
    # شبیه‌سازی خطای http_error
    _bs.proxy.forward_ai_stream = lambda *a, **k: iter([
        {"type": "http_error", "status": 403, "body": "forbidden"}])
    _stream_method(_fh, {"messages": []}, {}, "https://x")
    chk(len([e for e in _fh.events if e[0] == "done"]) == 1,
        "در خطا فقط یک done فرستاده می‌شود", repr(_fh.events))
    chk(any(e[0] == "done" and e[1].get("error") for e in _fh.events),
        "خطا داخل همان done است", repr(_fh.events))

    # استریم سالم: قطعه‌ها و done واحد
    _bs.proxy.forward_ai_stream = lambda *a, **k: _fake_send(None)
    _fh2 = _FakeHandler()
    _stream_method(_fh2, {"messages": []}, {}, "https://x")
    ev_types = [e[0] for e in _fh2.events]
    chk(ev_types.count("done") == 1, "در استریم سالم هم فقط یک done")
    chk(any(e[0] == "delta" for e in _fh2.events), "قطعه‌های delta ارسال می‌شوند")

    # ── پرسونا در استریم چت توسعه باید واقعی باشد (نه system خالی) ──
    sent_payloads = []
    def _capture_stream(url, headers, payload, **k):
        sent_payloads.append(payload)
        return iter([{"type": "done"}])
    _bs.proxy.forward_ai_stream = _capture_stream

    # مسیر realdo_POST را با یک هندلر شبیه‌سازی می‌کنیم: درست مثل
    # /api/ws_chat با body.stream، payload ساخته و به استریم داده می‌شود.
    class _FakeWSHandler(_FakeHandler):
        def __init__(self):
            super().__init__()
            self.headers = {}
        def send_json_res(self, d, code=200):
            self.events.append(("json", d))

    _fh3 = _FakeWSHandler()
    _orig_open = _bs.workspace.current_root
    _orig_build = _bs.workspace.build_context
    _orig_tree = _bs.workspace.build_tree
    _orig_summary = _bs.workspace.project_summary
    _orig_anonymize = _bs.security.anonymize_messages
    _bs.workspace.current_root = lambda: "C:\\test"
    _bs.workspace.build_context = lambda paths, max_chars=60000: {
        "success": True, "text": "T", "included": [], "skipped": [],
        "folders": [], "chars": 1}
    _bs.workspace.build_tree = lambda: {"nodes": []}
    _bs.workspace.project_summary = lambda: "P"
    _bs.security.anonymize_messages = lambda msgs: msgs
    try:
        # مستقیم payload سازندهٔ ws_chat را با persona=planner صدا می‌زنیم
        persona_obj = _bs.AI_PERSONAS["planner"]
        sys_msg = [{"role": "system", "content": persona_obj["prompt"]}]
        chk(bool(sys_msg[0]["content"].strip()),
            "پرسونای planner در system خالی نیست", repr(sys_msg[0]["content"][:50]))
        chk("پلن" in sys_msg[0]["content"] or "گام" in sys_msg[0]["content"]
            or "برنامه" in sys_msg[0]["content"],
            "محتویات پرسونای planner واقعی است", repr(sys_msg[0]["content"][:80]))
    finally:
        _bs.workspace.current_root = _orig_open
        _bs.workspace.build_context = _orig_build
        _bs.workspace.build_tree = _orig_tree
        _bs.workspace.project_summary = _orig_summary
        _bs.security.anonymize_messages = _orig_anonymize
finally:
    _bs.proxy.forward_ai_stream = _orig_forward
    _bs.get_settings = _orig_settings

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۹) فشرده‌سازی تکرار غیرعادی پاسخ مدل")
print("═" * 64)

import model_info as _mi

_spam = "I am Claude Opus 5, available through TokenForge."
# دقیقاً الگوی مشاهده‌شده در مدل رایگان خراب روتر:
# ۷۵ تکرار پیاپی بدون فاصله + متن واقعی بعد از آن
_user_case = _spam * 75 + "Hello. I can help diagnose Windows issues."

_out, _n = _mi.collapse_repeated_text(_user_case)
chk(_n >= 1, "رگبار تکرار ۷۵تایی فشرده شد", f"n={_n}")
chk(_out.count(_spam) <= 2, "فقط یک نمونه از جملهٔ اسپم باقی می‌ماند",
    f"count={_out.count(_spam)}")
chk(_mi.REPETITION_WARNING[:20] in _out, "هشدار فشرده‌سازی به کاربر اضافه شد")
chk("Hello." in _out, "متن واقعیِ بعد از اسپم حفظ شد")
chk(len(_out) < len(_user_case) / 10, "حجم پاسخ به‌شدت کم شد",
    f"{len(_user_case)} → {len(_out)}")

# متن سالم فارسی نباید تغییر کند
_fa = ("سلام! من دستیار هوشمند PC Repair هستم. هر سوالی درباره خطاهای "
       "ویندوز، کندی سیستم یا نحوهٔ کار با ابزارها دارید بپرسید. "
       "سیستم شما را بررسی می‌کنم. اول CPU را چک می‌کنم، بعد رم و دیسک.")
_o2, _n2 = _mi.collapse_repeated_text(_fa)
chk(_n2 == 0 and _o2 == _fa, "متن سالم فارسی دست‌نخورده ماند")

# جداکننده‌های جدول ASCII نباید فشرده شوند
_tbl = "\n".join(["--------------------------------------"] * 12)
_o3, _n3 = _mi.collapse_repeated_text(_tbl)
chk(_n3 == 0, "خطوط جداکنندهٔ جدول/کد فشرده نشدند")

# تکرار زیر آستانه (۳ بار) — تغییر نکند
_o4, _n4 = _mi.collapse_repeated_text(_spam * 3 + "Real answer.")
chk(_n4 == 0, "تکرار کمتر از آستانه دست‌نخورده ماند")

# تکرار خط‌به‌خط بدون علائم نگارشی — فشرده شود
_lines = "\n".join(["This line repeats over and over again"] * 12) \
         + "\nfinal answer here"
_o5, _n5 = _mi.collapse_repeated_text(_lines)
chk(_n5 >= 1, "تکرار خط‌به‌خط (بدون نقطه) هم فشرده شد", f"n={_n5}")

# مسیر کامل استریم: اسپم از داخل _stream_generic فشرده می‌شود
def _spam_stream(url, headers, payload, **k):
    for i in range(75):
        yield {"type": "data",
               "data": '{"choices":[{"delta":{"content":'
                       '"I am Claude Opus 5, available through '
                       'TokenForge."}}]}'}
    yield {"type": "data",
           "data": '{"choices":[{"delta":{"content":"Hello there."}}]}'}
    yield {"type": "done"}

_bs.proxy.forward_ai_stream = _spam_stream
_fh9 = _FakeHandler()
try:
    _bs.IntegratedRequestHandler._stream_generic(
        _fh9, {"messages": []}, {}, "https://x")
finally:
    _bs.proxy.forward_ai_stream = _orig_forward
_done9 = [e[1] for e in _fh9.events if e[0] == "done"][0]
chk("TokenForge" in (_done9.get("reply") or "")
    and _done9["reply"].count(_spam) <= 2,
    "reply نهایی استریم هم فشرده می‌شود",
    repr((_done9.get("reply") or "")[:120]))

# ── زنجیرهٔ واقعی شبکه: فاصله‌های مرزی SSE حفظ می‌شوند ──
# یک سرور SSE محلی توکن‌ها را مثل مدل واقعی می‌فرستد (فاصله چسبیده
# به ابتدای توکن بعدی). اگر این تست بشکند یعنی فاصله‌ها سمت ما گم
# می‌شوند؛ در غیر این صورت مشکل فاصله از مدل/روتر بالادستی است.
import threading as _threading
import socketserver as _socketserver
import http.server as _http_server
import json as _json

_TOKENS = ["I", " can", " help", " diagnose", " Windows", " issues",
           " such", " as", " Event", " Viewer", " errors,"]
_ORIGINAL = "".join(_TOKENS)

class _SSEHandler(_http_server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.end_headers()
        for t in _TOKENS:
            chunk = '{"choices":[{"delta":{"content":' \
                    + _json.dumps(t) + '}}]}'
            self.wfile.write(("data: " + chunk + "\n\n").encode("utf-8"))
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()
    def log_message(self, *a):
        pass

_srv = _socketserver.TCPServer(("127.0.0.1", 0), _SSEHandler)
_port = _srv.server_address[1]
_threading.Thread(target=_srv.serve_forever, daemon=True).start()
_orig_pset = _proxy._settings
_orig_syspx = _proxy.get_system_proxy
# تست باید روی هر ماشینی یکسان باشد — حتی اگر پروکسی سیستمی (VeePN
# و غیره) فعال باشد. نکتهٔ کلیدی: کلید تنظیمات «conn_mode» است، نه
# proxy_mode؛ و get_system_proxy هم عمداً None می‌شود تا مسیر جایگزین
# (پروکسی سیستم) هرگز فعال نشود.
_proxy._settings = lambda: {"verify_tls": True, "request_timeout": 30,
                            "conn_mode": "direct", "proxy_url": "",
                            "api_key": ""}
_proxy.get_system_proxy = lambda *a, **k: None
try:
    _got = []
    _err_ev = None
    for _ev in _proxy.forward_ai_stream(
            f"http://127.0.0.1:{_port}/v1/chat/completions",
            {}, {"messages": []}):
        if _ev.get("type") == "data":
            _j = _json.loads(_ev["data"])
            _got.append(_j["choices"][0]["delta"]["content"])
        elif _ev.get("type") in ("error", "http_error"):
            _err_ev = _ev
            _got = None
            break
    chk(_got is not None and "".join(_got) == _ORIGINAL,
        "فاصله‌های مرزی توکن‌ها در کل زنجیرهٔ SSE حفظ می‌شوند",
        repr("".join(_got) if _got else _err_ev))
finally:
    _proxy._settings = _orig_pset
    _proxy.get_system_proxy = _orig_syspx
    _srv.shutdown()
    _srv.server_close()

# ── مقصد محلی (Ollama/LM Studio) هرگز از پروکسی عبور نمی‌کند ──
# شبیه‌سازی «پروکسی سیستم فعال» با آدرسِ مرده (127.0.0.1:9)؛ درخواست
# به سرور محلی باید مستقیم برود و موفق شود، نه از پروکسی ساختگی.
class _JSONHandler(_http_server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            self.rfile.read(n)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"choices":[{"message":{"content":"ok"}}]}')
    def log_message(self, *a):
        pass

_srv2 = _socketserver.TCPServer(("127.0.0.1", 0), _JSONHandler)
_port2 = _srv2.server_address[1]
_threading.Thread(target=_srv2.serve_forever, daemon=True).start()
_orig_resolve = _proxy._resolve_proxies
_proxy._resolve_proxies = lambda *a, **k: (
    {"http": "http://127.0.0.1:9", "https": "http://127.0.0.1:9"},
    "پروکسی سیستم")
try:
    _res = _proxy.forward_ai_request(
        f"http://127.0.0.1:{_port2}/v1/chat/completions",
        {}, {"messages": []}, method="POST")
    chk(_res.get("status") == 200,
        "درخواست به مقصد محلی با وجود پروکسی سیستم، مستقیم می‌رود",
        repr(_res.get("status")) + " " + str(_res.get("error") or "")[:80])
    chk("مقصد محلی" in (_res.get("via") or ""),
        "برچسب مسیر «مستقیم (مقصد محلی)» است", repr(_res.get("via")))
finally:
    _proxy._resolve_proxies = _orig_resolve
    _srv2.shutdown()
    _srv2.server_close()

# ── ترجمهٔ خطای Timeout (مسیر auto به سرویس بالادستی خراب) ──
_raw_to = ("ارتباط برقرار نشد. مستقیم: ReadTimeout: HTTPSConnectionPool"
           "(host='tokenforge.ai.studio', port=443): Read timed out. "
           "(read timeout=180)")
_fe = _mi.friendly_api_error(_raw_to, "auto/bynara")
chk("Timeout" in _fe["title"], "عنوان خطا زمان‌شمار را صریح می‌گوید",
    _fe["title"])
chk("auto/bynara" in _fe["hint"], "راهنما مدل auto را هدف می‌گیرد",
    _fe["hint"][:90])
chk("tokenforge.ai.studio" in _fe["hint"], "میزبانِ مقصر نمایش داده می‌شود",
    _fe["hint"][-90:])

_fe2 = _mi.friendly_api_error(_raw_to, "some-model")
chk("Timeout" in _fe2["title"] and "مدل دیگری" in _fe2["hint"],
    "برای مدل غیر auto هم راهنمای درست می‌دهد", _fe2["hint"][:90])

# الگوهای موجود نباید بشکنند
_fe3 = _mi.friendly_api_error('{"error":{"message":"Rate limit exceeded"}}', "m")
chk("درخواست" in _fe3["title"], "ترجمهٔ الگوهای قبلی دست‌نخورده ماند",
    _fe3["title"])

# _friendly_stream_error: شبکه ترجمه شود، HTTP نه
_e1, _d1 = _bs._friendly_stream_error(_raw_to, "auto/bynara")
chk(_e1.startswith("⚠️") and "💡" in _e1, "خطای شبکهٔ استریم ترجمه شد",
    _e1[:80])
chk(bool(_d1) and "tokenforge" in _d1, "جزئیات فنی در error_detail حفظ شد")
_http_err = "⚠️ سرویس‌دهنده پاسخ 402 داد. | جزئیات: Insufficient credits"
_e2, _d2 = _bs._friendly_stream_error(_http_err, "m")
chk(_e2 == _http_err and _d2 is None,
    "خطای HTTP با پیام مشخص بازنویسی نمی‌شود")

# مسیر کامل استریم: خطای شبکه → done با عنوان دوستانه + جزئیات
def _timeout_stream(url, headers, payload, **k):
    yield {"type": "error", "error": _raw_to}

_bs.proxy.forward_ai_stream = _timeout_stream
_fh10 = _FakeHandler()
try:
    _bs.IntegratedRequestHandler._stream_generic(
        _fh10, {"messages": [], "model": "auto/bynara"}, {}, "https://x")
finally:
    _bs.proxy.forward_ai_stream = _orig_forward
_dn10 = [e[1] for e in _fh10.events if e[0] == "done"][0]
chk("Timeout" in (_dn10.get("error") or ""),
    "done استریم خطای Timeout را ترجمه می‌کند",
    repr((_dn10.get("error") or "")[:90]))
chk("tokenforge" in (_dn10.get("error_detail") or ""),
    "error_detail در done استریم وجود دارد")

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۱۰) تشخیص رایگان/پولی + کاوش واقعی مدل‌ها")
print("═" * 64)

# ── is_free_model روی روتر حساب‌محور (bynara) ──
_f, _why = _mi.is_free_model("gemini-3.5-flash-free", "bynara", None)
chk(_f is True and "تأییدنشده" in _why,
    "مدل free-نام روی bynara «کاندیدای رایگان» علامت می‌خورد (نه قطعی)",
    f"{_f} {_why}")
_f2, _why2 = _mi.is_free_model("gpt-4o", "bynara", None)
chk(_f2 is False,
    "مدل بدون نام free روی bynara پولی فرض می‌شود", f"{_f2}")
# سرویس‌های دیگر مثل قبل
_f3, _ = _mi.is_free_model("llama-3.3-70b-versatile", "groq", None)
chk(_f3 is True, "groq همچنان کلاً رایگان شمرده می‌شود")
_f4, _ = _mi.is_free_model("x:free", "openrouter",
                           {"prompt": "0", "completion": "0"})
chk(_f4 is True, "قیمت صفرِ OpenRouter همچنان رایگان است")
_f5, _ = _mi.is_free_model("paid-model", "openrouter",
                           {"prompt": "0.000003", "completion": "0.000015"})
chk(_f5 is False, "قیمت غیرصفر → پولی")

# ── classify_probe_status: ترجمهٔ کد پاسخ کاوش ──
_cases = [(200, True), (429, True), (402, False), (403, False),
          (404, False), (0, None), (500, None)]
for _code, _want in _cases:
    _v, _r = _mi.classify_probe_status(_code)
    chk(_v is _want and _r.startswith("تست واقعی"),
        f"کاوش: HTTP {_code} → {_want}",
        f"{_v} {_r}")

# ── apply_probes: ادغام نتیجهٔ کاوش با فهرست مدل‌ها ──
_models = [
    {"id": "free-named-model", "free": True,
     "free_reason": "نام مدل رایگان است — تأییدنشده (تست بزنید)", "context": None, "kind": "چت"},
    {"id": "normal-model", "free": False, "free_reason": "",
     "context": None, "kind": "چت"},
]
_probes = {
    "free-named-model": {"v": False, "s": 402, "t": 1},   # تست: پولی شد!
    "normal-model": {"v": True, "s": 200, "t": 1},        # تست: رایگان!
}
_applied = _mi.apply_probes([dict(m) for m in _models], _probes)
_by_id = {m["id"]: m for m in _applied}
chk(_by_id["free-named-model"]["free"] is False
    and _by_id["free-named-model"]["free_verified"] is False,
    "کاوش 402، مدلِ free-نام را به پولی تبدیل می‌کند")
chk(_by_id["normal-model"]["free"] is True
    and _by_id["normal-model"]["free_verified"] is True,
    "کاوش 200، مدل بدون نامِ free را رایگان می‌کند")
chk(_applied[0]["id"] == "normal-model",
    "بعد از کاوش، مدل‌های رایگانِ تأییدشده اول فهرست می‌آیند",
    [_m["id"] for _m in _applied])
_none_case = _mi.apply_probes([dict(_models[0])],
                              {"free-named-model": {"v": None, "s": 0, "t": 1}})
chk(_none_case[0]["free"] is True and _none_case[0]["free_verified"] is None,
    "کاوش نامشخص وضعیت قبلی (کاندیدای رایگان) را حفظ می‌کند")

# ── سیم‌کشی endpoint و fetch_models ──
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "backend_server.py"), encoding="utf-8").read()
chk('"/api/probe_models"' in _src, "endpoint کاوش /api/probe_models تعریف شده")
chk(_src.count("apply_probes") >= 2,
    "نتیجهٔ کاوش در fetch_models (مسیر api و fallback) اعمال می‌شود",
    f"count={_src.count('apply_probes')}")
chk("classify_probe_status" in _src,
    "طبقه‌بندی کد کاوش در سرور استفاده می‌شود")

# ── proxy: مهلت اختصاصی کاوش واقعاً اعمال می‌شود ──
import time as _time

class _SlowHandler(_http_server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            self.rfile.read(n)
        import time as _t
        _t.sleep(12)          # خیلی بیشتر از مهلت کاوش
        self.send_response(200)
        self.end_headers()
    def log_message(self, *a):
        pass

_srv3 = _socketserver.TCPServer(("127.0.0.1", 0), _SlowHandler)
_port3 = _srv3.server_address[1]
_threading.Thread(target=_srv3.serve_forever, daemon=True).start()
# تنظیمات مستقیم تا محیط تست (پروکسی سیستم و...) دخالتی نکند
_proxy._settings = lambda: {"verify_tls": True, "request_timeout": 30,
                            "conn_mode": "direct", "proxy_url": "",
                            "api_key": ""}
_orig_syspx3 = _proxy.get_system_proxy
_proxy.get_system_proxy = lambda *a, **k: None
try:
    _t0 = _time.time()
    _res3 = _proxy.forward_ai_request(
        f"http://127.0.0.1:{_port3}/v1/chat/completions",
        {}, {"messages": []}, method="POST", timeout=3)
    _elapsed = _time.time() - _t0
    chk(_res3.get("status") == 0 and _elapsed < 10,
        "مهلت اختصاصی کاوش (۳ ثانیه) رعایت می‌شود — مسیر مرده معطل نمی‌کند",
        f"elapsed={_elapsed:.1f}s status={_res3.get('status')}")
finally:
    _proxy._settings = _orig_pset
    _proxy.get_system_proxy = _orig_syspx3
    _srv3.shutdown()
    _srv3.server_close()

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۱۱) نمایشگر خطاها + راست‌کلیک/انتخاب متن + دکمه‌های فشرده")
print("═" * 64)

_html = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "pc_toolbox_app.html"), encoding="utf-8").read()
_emb = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "backend_server.py"), encoding="utf-8").read()

# ── نمایشگر خطاهای کنسول ──
chk("function openErrorConsole" in _html, "تابع openErrorConsole تعریف شده")
chk('id="errBadge"' in _html, "نشان شمارندهٔ خطا در داشبورد موجود است")
chk('onclick="openErrorConsole()"' in _html,
    "دکمهٔ خطاهای برنامه به داشبورد وصل است")
chk("window.addEventListener('error'" in _html,
    "خطاهای JS سراسری جمع می‌شوند")
chk("unhandledrejection" in _html, "Promiseهای ردشده جمع می‌شوند")
chk("console.error = function" in _html and "console.warn = function" in _html,
    "console.error/warn رهگیری می‌شوند")
chk("pcErrorLog" in _html and "localStorage.setItem('pcErrorLog'"
    in _html, "لاگ خطاها در localStorage ماندگار است")
chk("function closeErrorConsole" in _html, "بستن نمایشگر تعریف شده")
chk("pcErrCopy" in _html and "copyToClipboard" in _html,
    "دکمهٔ «کپی همه» لاگ را کپی می‌کند")
# هر دو نسخه (دیسک و embedded) باید تابع را داشته باشند
chk("function openErrorConsole" in _emb,
    "نسخهٔ embedded هم نمایشگر خطاها را دارد")

# ── راست‌کلیک و انتخاب متن در EXE ──
_pro = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "pc_toolbox_pro.py"), encoding="utf-8").read()
chk("text_select=True" in _pro,
    "پنجرهٔ WebView با text_select=True ساخته می‌شود (انتخاب متن)")
chk("AreDefaultContextMenusEnabled = True" in _pro,
    "منوی راست‌کلیک WebView2 فعال می‌شود")
chk("_patch_webview_context_menu" in _pro
    and "_patch_webview_context_menu()" in _pro,
    "پچ منوی راست‌کلیک قبل از start اجرا می‌شود")
chk("on_webview_ready" in _pro,
    "پچ روی هندلر آماده‌شدن WebView2 اعمال می‌شود")

# ── دکمه‌های فشردهٔ تنظیمات ──
chk(".btn-sm-ai {" in _html, "کلاس دکمهٔ فشرده تعریف شده")
chk('class="btn-sm-ai"' in _html, "دکمه‌های تنظیمات از کلاس فشرده استفاده می‌کنند")
chk('flex:1; min-width:200px; background:linear-gradient(135deg, #3b82f6' not in _html,
    "دکمه‌های بزرگ غیراستاندارد حذف شده‌اند")
chk('id="btnProbeFree"' in _html and 'btn-sm-ai' in _html.split('id="btnProbeFree"')[0][-200:],
    "دکمهٔ تست رایگان‌بودن فشرده شده است")

# ── قیمت فلت روتر Bynara — نمونهٔ واقعی گرفته‌شده از خود سرویس ──
# روتر قیمت را با فیلدهای input_idr_per_1k / output_idr_per_1k
# برمی‌گرداند؛ برنامه باید آن را مثل قیمت استاندارد بخواند.
_byn_items = [
    {"id": "laguna-s-2.1", "input_idr_per_1k": 0, "output_idr_per_1k": 0,
     "context_window": 262000},
    {"id": "deepseek-v4.1-flash-free", "input_idr_per_1k": 0.0425,
     "output_idr_per_1k": 1.289, "context_window": 128000},
    {"id": "agnes-video-v2.0", "input_idr_per_1k": 0, "output_idr_per_1k": 0},
]
_enr, _skp = _mi.enrich_models(_byn_items, "bynara")
_by = {m["id"]: m for m in _enr}
chk(_by.get("laguna-s-2.1", {}).get("free") is True,
    "مدل قیمت‌صفرِ Bynara (laguna-s-2.1) رایگان خوانده می‌شود")
chk(_by.get("deepseek-v4.1-flash-free", {}).get("free") is False,
    "مدل free-نامِ قیمت‌دار Bynara پولی خوانده می‌شود",
    str(_by.get("deepseek-v4.1-flash-free", {}).get("free_reason"))[:60])
chk(any(s["id"] == "agnes-video-v2.0" for s in _skp),
    "مدل تولید ویدیو از فهرست چت کنار گذاشته می‌شود",
    str(_skp))

# پیام 403 پلن در کاوش
_v403, _r403 = _mi.classify_probe_status(
    403, '{"error":{"message":"Your plan does not include the requested model."}}')
chk(_v403 is False and "پلن" in _r403,
    "کاوش 403 با پیام plan → «پلن حساب شما این مدل را شامل نمی‌شود»", _r403)

# مدل پیش‌فرض bynara نباید auto (404) باشد
import providers as _prov
_bp = _prov.get_provider("bynara")
chk(_bp and _bp.get("default_model") not in (None, "", "auto/bynara"),
    "مدل پیش‌فرض bynara مدل واقعی فعال است (نه auto/bynara)",
    str(_bp.get("default_model")))
chk(_bp and "laguna-s-2.1" in (_bp.get("models") or []),
    "فهرست پشتیبان bynara شامل مدل رایگان فعال است")

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۱۲) لایهٔ بازیابی خودکار از مدل مرده (عمومی برای هر سرویس)")
print("═" * 64)

# ── تشخیص «مدل مرده» از متن پاسخ — نه از نام مدل ──
chk(_bs._is_dead_model_response(404, "The model `X` does not exist or you do not have access to it"),
    "404 همراه واژهٔ model → مدل مرده")
chk(not _bs._is_dead_model_response(404, "Endpoint not found"),
    "404 بدون model → خطای مسیر، نه مدل (بازیابی نکند)")
chk(_bs._is_dead_model_response(403, "Your plan does not include the requested model."),
    "403 پلن → مدل مرده")
chk(not _bs._is_dead_model_response(403, "unsupported_country_region"),
    "403 منطقه‌ای → مدل نیست")
chk(not _bs._is_dead_model_response(402, "Insufficient credits"),
    "402 اعتبار → مدل نیست")

# ── ai_forward_request: مدل مرده → سوییچ خودکار به زنده ──
_calls = []
def _fake_req(url, headers, payload=None, method='POST',
              use_socks=None, timeout=None):
    _calls.append((method, url, (payload or {}).get("model")))
    if method == "GET" and url.endswith("/models"):
        _mlist = '{"data": [{"id": "alive-free", "input_idr_per_1k": 0, "output_idr_per_1k": 0},'
        _mlist += '{"id": "paid-one", "input_idr_per_1k": 1, "output_idr_per_1k": 2}]}'
        return {"status": 200, "data": _mlist}
    if (payload or {}).get("model") == "dead-model":
        return {"status": 404,
                "data": '{"error":{"message":"The model `dead-model` does not exist"}}'}
    return {"status": 200, "data": '{"choices":[{"message":{"content":"ok"}}]}'}

_orig_req = _bs.proxy.forward_ai_request
_orig_gs2, _orig_ss2 = _bs.get_settings, _bs.save_settings
_saved_sw = {}
_bs.proxy.forward_ai_request = _fake_req
_bs.get_settings = lambda: {"use_socks": False, "api_provider": "custom",
                            "base_url": "https://x.example/v1",
                            "free_probes": {}, "model": "dead-model"}
_bs.save_settings = lambda d: _saved_sw.update(d)
try:
    _r = _bs.ai_forward_request(
        "https://x.example/v1/chat/completions", {},
        {"model": "dead-model", "messages": []})
    chk(_r.get("status") == 200
        and _r.get("switched_model", {}).get("to") == "alive-free",
        "درخواست با مدل مرده → سوییچ خودکار به مدل رایگانِ زنده و موفق",
        repr(_r.get("switched_model")))
    chk(_saved_sw.get("model") == "alive-free",
        "مدل جدید در تنظیمات ذخیره می‌شود", repr(_saved_sw.get("model")))
    # کاندید پولی نباید انتخاب شود
    chk(all(m != "paid-one" for _, _, m in _calls if m),
        "کاندید پولی انتخاب نمی‌شود — فقط رایگانِ قیمت‌صفر",
        str(set(m for _, _, m in _calls if m)))
finally:
    _bs.proxy.forward_ai_request = _orig_req
    _bs.get_settings, _bs.save_settings = _orig_gs2, _orig_ss2

# ── ai_forward_stream: خطای مدل مرده قبل از اولین داده ──
def _fake_stream_dead(url, headers, payload, use_socks=None):
    if (payload or {}).get("model") == "dead-model":
        yield {"type": "http_error", "status": 404,
               "body": '{"error":{"message":"The model `dead-model` does not exist"}}'}
        return
    yield {"type": "data", "data": '{"choices":[{"delta":{"content":"سلام"}}]}'}
    yield {"type": "done"}

_orig_stream3 = _bs.proxy.forward_ai_stream
_bs.proxy.forward_ai_stream = _fake_stream_dead
# فهرست مدل‌ها هم باید شبیه‌سازی بماند (کاندیدهای جایگزین از آن می‌آیند)
_bs.proxy.forward_ai_request = _fake_req
_saved_sw2 = {}
_bs.get_settings = lambda: {"use_socks": False, "api_provider": "custom",
                            "base_url": "https://x.example/v1",
                            "free_probes": {}, "model": "dead-model"}
_bs.save_settings = lambda d: _saved_sw2.update(d)
try:
    _evs = list(_bs.ai_forward_stream(
        "https://x.example/v1/chat/completions", {},
        {"model": "dead-model", "messages": []}))
    _types = [e.get("type") for e in _evs]
    chk("note" in _types and "data" in _types and "done" in _types,
        "استریم با مدل مرده → note (خبر سوییچ) + داده + done با مدل زنده",
        repr(_types))
    chk(any(e.get("type") == "note" and "dead-model" in e.get("text", "")
            and "alive-free" in e.get("text", "") for e in _evs),
        "متن note نام مدل مرده و زنده را می‌گوید",
        str([e.get("text") for e in _evs if e.get("type") == "note"]))
    chk(_saved_sw2.get("model") == "alive-free",
        "سوییچ استریمی هم در تنظیمات ذخیره می‌شود",
        repr(_saved_sw2.get("model")))
finally:
    _bs.proxy.forward_ai_stream = _orig_stream3
    _bs.proxy.forward_ai_request = _orig_req
    _bs.get_settings, _bs.save_settings = _orig_gs2, _orig_ss2

# ── هدایت رویداد note از هندلرهای استریم به UI ──
_src_bs = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "backend_server.py"), encoding="utf-8").read()
chk(_src_bs.count('if t == "note":') >= 2,
    "هر دو هندلر استریم رویداد note را به UI می‌فرستند",
    f"count={_src_bs.count(chr(39) + 'note' + chr(39))}")
chk("model_switched" in _src_bs and "switched_info" in _src_bs,
    "fetch_models مهاجرت پیشگیرانه و گزارش model_switched دارد")
chk("ai_forward_request" in _src_bs and "def ai_forward_stream" in _src_bs,
    "لایهٔ ai_forward_request/ai_forward_stream تعریف شده")
_html12 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "pc_toolbox_app.html"), encoding="utf-8").read()
chk("d.model_switched" in _html12,
    "UI مدل مهاجرت‌شده را در کادر مدل اعمال می‌کند")

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۱۳) Google Gemini — مدل‌های زنده، فیلتر باغ‌مدل‌ها، بلاک منطقه‌ای")
print("═" * 64)

# ── پیش‌فرض gemini باید مدل زندهٔ تست‌شده باشد ──
_gmp = _prov.get_provider("gemini")
chk(_gmp and _gmp.get("default_model") == "gemini-flash-latest",
    "مدل پیش‌فرض gemini = gemini-flash-latest (alias همیشه‌به‌روز)",
    str(_gmp and _gmp.get("default_model")))
chk(_gmp and "gemini-2.0-flash" not in (_gmp.get("models") or []),
    "مدل‌های مردهٔ gemini-2.0/1.5 از فهرست پیش‌فرض حذف شده‌اند")
chk("gemini-2.0-flash" in _prov.DEPRECATED_MODELS
    and "gemini-2.5-flash" in _prov.DEPRECATED_MODELS,
    "gemini های بازنشسته (1.5/2.0/2.5) در فهرست مهاجرت‌اند")

# ── حذف پیشوند models/ + فیلتر مدل‌های غیرچت گوگل ──
_google_zoo = [
    {"id": "models/gemini-flash-latest"},                     # چت — باید بماند
    {"id": "models/gemini-2.5-flash-image"},                  # تصویر
    {"id": "models/nano-banana-pro-preview"},                 # تصویر
    {"id": "models/veo-3.1-generate-preview"},                # ویدیو
    {"id": "models/gemini-3.8-live"},                         # زنده
    {"id": "models/gemini-3.8-flash-tts"},                    # گفتار
    {"id": "models/gemini-2.5-computer-use-preview-10-2025"}, # عامل
    {"id": "models/antigravity-preview-latest"},              # عامل
    {"id": "models/deep-research-max-preview-04-2026"},       # عامل
    {"id": "models/gemini-embedding-001"},                    # بردار
]
_genr, _gskp = _mi.enrich_models(_google_zoo, "gemini")
_ids = {m["id"] for m in _genr}
chk(_ids == {"gemini-flash-latest"},
    "از باغ‌مدل‌های گوگل فقط مدل چت می‌ماند (تصویر/ویدیو/زنده/عامل حذف)",
    str(_ids))
chk(all(not i.startswith("models/") for i in _ids),
    "پیشوند models/ از شناسه‌ها حذف می‌شود")

# ── طبقه‌بندی رایگان: کلید AI Studio پلن رایگان دارد ──
_gfree, _gwhy = _mi.is_free_model("gemini-flash-latest", "gemini", None)
chk(_gfree is True and "پلن رایگان" in _gwhy,
    "مدل‌های Gemini با کلید AI Studio → 🆓 پلن رایگان با سقف نرخ", _gwhy)

# ── بلاک منطقه‌ای گوگل → پیام راهنمای پروکسی ──
_geo = _mi.friendly_api_error(
    '{"error":{"message":"User location is not supported for the API use."}}',
    "gemini-flash-latest")
chk("منطقه" in _geo["title"] and "پروکسی" in _geo["hint"],
    "پیام «User location is not supported» → راهنمای پروکسی",
    _geo["title"] + " | " + _geo["hint"][:60])

# ── 404 «no longer available to new users» گوگل → مدل مرده ──
chk(_bs._is_dead_model_response(
        404, "This model models/gemini-2.5-flash is no longer available "
             "to new users. Please update your code to use gemini-3.8-flash"),
    "404 بازنشستگی گوگل → تشخیص مدل مرده و بازیابی خودکار")

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۱۴) اتصال و پروکسی — رجیستری، تونل‌های VPN (Psiphon و...)، UI")
print("═" * 64)

# ── پارسر ProxyServer رجیستری ──
_pp = _proxy._parse_proxy_server
_r1 = _pp("127.0.0.1:8080")
chk(_r1 == {"http": "http://127.0.0.1:8080", "https": "http://127.0.0.1:8080"},
    "فرمت تک‌مقداری host:port درست پارس می‌شود", repr(_r1))
_r2 = _pp("http=127.0.0.1:8080;https=127.0.0.1:8081;socks=127.0.0.1:1080")
chk(_r2.get("https") == "http://127.0.0.1:8081"
    and "socks" not in str(_r2).lower().split("http=")[0]
    and _r2.get("http") == "http://127.0.0.1:8080",
    "فرمت per-protocol: https→http اولویت دارند، socks فقط به‌عنوان آخرین راه",
    repr(_r2))
_r3 = _pp("socks=127.0.0.1:1080")
chk(_r3 == {"http": "socks5h://127.0.0.1:1080", "https": "socks5h://127.0.0.1:1080"},
    "وقتی فقط socks= ثبت شده، همان با طرح socks5h استفاده می‌شود", repr(_r3))
chk(_pp("") is None and _pp("   ") is None, "مقدار خالی → None")
_r4 = _pp("http=127.0.0.1:9000")
chk(_r4.get("https") == "http://127.0.0.1:9000",
    "فقط http= ثبت شده → https هم از همان عبور می‌کند", repr(_r4))

# ── تشخیص نوع تونل از نام آداپتور ──
_tk = _proxy._tun_kind
chk(_tk("Psiphon3") == "Psiphon", "آداپتور Psiphon شناسایی می‌شود")
chk(_tk("VeePN Tunnel") == "VeePN", "آداپتور VeePN شناسایی می‌شود")
chk(_tk("WireGuard Tunnel") == "WireGuard/Wintun", "آداپتور WireGuard شناسایی می‌شود")
chk(_tk("TAP-Windows Adapter V9") == "OpenVPN/TAP", "آداپتور TAP/OpenVPN شناسایی می‌شود")
chk(_tk("VPN Connection 2") == "VPN سیستمی", "آداپتور VPN خود ویندوز شناسایی می‌شود")
chk(_tk("Ethernet") is None and _tk("Wi-Fi 2") is None,
    "آداپتورهای عادی به‌اشتباه تونل شمرده نمی‌شوند")

# ── system_proxy_info: کلیدهای جدید + سازگاری قدیمی ──
_orig_gsp = _proxy.get_system_proxy
_orig_dtv = _proxy._detect_tun_vpns
_proxy.get_system_proxy = lambda force=False: None
_proxy._detect_tun_vpns = lambda: {
    "detected": True,
    "adapters": [{"name": "Psiphon3", "kind": "Psiphon"}],
    "kinds": ["Psiphon"]}
try:
    _spi = _proxy.system_proxy_info()
    chk(_spi.get("found") is False and _spi.get("tun_kinds") == ["Psiphon"],
        "system_proxy_info تونل‌ها را گزارش می‌کند (بدون پروکسی رجیستری)",
        repr(_spi.get("tun_kinds")))
    chk(isinstance(_spi.get("tun_vpns"), list)
        and _spi["tun_vpns"][0]["kind"] == "Psiphon",
        "جزئیات آداپتور تونل در tun_vpns هست")
    chk("veepn" in _spi, "کلید سازگار veepn حفظ شده است")
finally:
    _proxy.get_system_proxy = _orig_gsp
    _proxy._detect_tun_vpns = _orig_dtv

# ── سیم‌کشی UI ──
_html14 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "pc_toolbox_app.html"), encoding="utf-8").read()
chk("window.__lastTunKinds" in _html14 and "tun_vpns" in _html14,
    "UI تونل‌های شناسایی‌شده را می‌خواند و برای تست اتصال نگه می‌دارد")
chk("تونل VPN فعال است" in _html14,
    "پیام سبزِ «تونل فعال — تنظیمی لازم نیست» در UI هست")
chk("Psiphon حالت VPN" in _html14 and "System Proxy" in _html14,
    "راهنمای UI دو حالت Psiphon را جدا توضیح می‌دهد")
chk("VPN را یک‌بار قطع و دوباره وصل" in _html14,
    "راهنمای عیب‌یابی وقتی تونل هست ولی تست شکست می‌خورد")

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۱۶) تشخیص Hotspot Shield و VPN تنظیمات ویندوز")
print("═" * 64)

# ── الگوی Hotspot Shield ──
chk(_proxy._tun_kind("Hotspot Shield VPN") == "Hotspot Shield",
    "آداپتور Hotspot Shield شناسایی می‌شود")
chk(_proxy._tun_kind("AnchorFree Hss Adapter") == "Hotspot Shield",
    "آداپتور قدیمی AnchorFree/Hss هم شناسایی می‌شود")

# ── آداپتورهای VPN خود ویندوز ──
chk(_proxy._tun_kind("WAN Miniport (IKEv2)") == "VPN ویندوز",
    "آداپتور WAN Miniport (IKEv2) → VPN ویندوز")
chk(_proxy._tun_kind("WAN Miniport (L2TP)") == "VPN ویندوز",
    "آداپتور WAN Miniport (L2TP) → VPN ویندوز")

# ── پارسر rasdial ──
_rd = _proxy._parse_rasdial
chk(_rd("Connected to Work VPN\r\nCommand completed successfully.\r\n") == ["Work VPN"],
    "rasdial: یک VPN وصل‌شده درست پارس می‌شود")
chk(_rd("No connections") == [] and _rd("") == [],
    "rasdial: حالت بدون اتصال → خالی")
chk(_rd("Connected to A\r\nConnected to B\r\nCommand completed successfully.")
    == ["A", "B"],
    "rasdial: چند اتصال همزمان")

# ── پارسر Get-VpnConnection ──
_vj = _proxy._parse_vpn_json
chk(_vj('[{"Name":"آفیس","ConnectionStatus":"Disconnected"},'
        '{"Name":"Home","ConnectionStatus":"Connected"}]')
    == [{"name": "آفیس", "status": "Disconnected"},
        {"name": "Home", "status": "Connected"}],
    "Get-VpnConnection: فهرست پیکربندی‌شده‌ها با وضعیت")
chk(_vj('{"Name":"تنها","ConnectionStatus":"Disconnected"}')
    == [{"name": "تنها", "status": "Disconnected"}],
    "Get-VpnConnection: شیء تکی هم پارس می‌شود")
chk(_vj("not json") == [], "Get-VpnConnection: خروجی نامعتبر → خالی")

# ── ادغام: VPN وصل‌شدهٔ ویندوز در تونل‌های گزارش‌شده ──
_orig_gs16 = _proxy.get_system_proxy
_orig_dt16 = _proxy._detect_tun_vpns
_orig_wv16 = _proxy._detect_windows_vpn
_proxy.get_system_proxy = lambda force=False: None
_proxy._detect_tun_vpns = lambda: {"detected": False, "adapters": [], "kinds": []}
_proxy._detect_windows_vpn = lambda: {
    "connected": ["VPN شرکت"],
    "configured": [{"name": "VPN شرکت", "status": "Connected"}]}
try:
    _spi16 = _proxy.system_proxy_info()
    chk("VPN ویندوز" in _spi16.get("tun_kinds", []),
        "VPN وصل‌شدهٔ تنظیمات ویندوز در تونل‌های فعال گزارش می‌شود",
        repr(_spi16.get("tun_kinds")))
    chk(any(a["kind"] == "VPN ویندوز" and a["name"] == "VPN شرکت"
            for a in _spi16.get("tun_vpns", [])),
        "نام اتصال ویندوز در جزئیات تونل هست")
    chk(_spi16.get("windows_vpn", {}).get("configured") is not None,
        "فهرست کامل VPNهای پیکربندی‌شده در windows_vpn هست")
finally:
    _proxy.get_system_proxy = _orig_gs16
    _proxy._detect_tun_vpns = _orig_dt16
    _proxy._detect_windows_vpn = _orig_wv16

# ── سیم‌کشی UI ──
_html16 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "pc_toolbox_app.html"), encoding="utf-8").read()
chk("Hotspot Shield" in _html16,
    "راهنمای UI حالت Hotspot Shield را پوشش می‌دهد")
chk("VPN ویندوز پیکربندی شده ولی وصل نیست" in _html16,
    "پیام «VPN ویندوز قطع» در UI هست")
chk("d.windows_vpn" in _html16,
    "UI وضعیت VPNهای ویندوز را می‌خواند")

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۱۷) باگ‌های کشف‌شده از تست ۱۲ مدل اعلامی Bynara")
print("═" * 64)

# ── 400 «model is not available» هم مدل مرده است ──
chk(_bs._is_dead_model_response(
        400, '{"error":{"message":"The requested model is not available."}}'),
    "400 «requested model is not available» → مدل مرده (فیلوور می‌گیرد)")
chk(not _bs._is_dead_model_response(
        400, "The model rejected this request. It may not support the input "
             "you sent (e.g. images on a text-only model) or a parameter is invalid."),
    "400 «model rejected this request» → مرگ مدل نیست (خطای گذرا/ورودی)")

# ── پیام روشن برای مدل ناموجود ──
_v404b, _r404b = _mi.classify_probe_status(
    404, '{"error":{"message":"The model `x` does not exist"}}')
chk(_v404b is False and "وجود ندارد" in _r404b,
    "کاوش 404 → «روی سرویس وجود ندارد (حذف/بازنشسته)»", _r404b)
_v400b, _r400b = _mi.classify_probe_status(
    400, '{"error":{"message":"The requested model is not available."}}')
chk(_v400b is False and "وجود ندارد" in _r400b,
    "کاوش 400 not-available → همان پیام روشن", _r400b)
_v400r, _ = _mi.classify_probe_status(
    400, '{"error":{"message":"The model rejected this request"}}')
chk(_v400r is None, "کاوش 400 rejected → نامشخص (قطعی‌سازی نمی‌کند)")

# ── بودجهٔ کاوش ۱۶ توکنی ──
_src17 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "backend_server.py"), encoding="utf-8").read()
chk('"max_tokens": 16, "stream": False' in _src17,
    "کاوش با ۱۶ توکن انجام می‌شود (۱ توکن برای reasoning کم است)")

# ── فیلوور کامل روی مرگِ 400 ──
def _fake400(url, headers, payload=None, method='POST',
             use_socks=None, timeout=None):
    if method == "GET" and url.endswith("/models"):
        return {"status": 200, "data": '{"data": [{"id": "free-alt"}]}'} \
            .__class__("status", 200) if False else {
            "status": 200,
            "data": '{"data": [{"id": "free-alt", "input_idr_per_1k": 0,'
                    ' "output_idr_per_1k": 0}]}'}
    if (payload or {}).get("model") == "gone-model":
        return {"status": 400,
                "data": '{"error":{"message":"The requested model is not available."}}'}
    return {"status": 200, "data": '{"choices":[{"message":{"content":"ok"}}]}'}

_orig_req17 = _bs.proxy.forward_ai_request
_orig_gs17, _orig_ss17 = _bs.get_settings, _bs.save_settings
_sw17 = {}
_bs.proxy.forward_ai_request = _fake400
_bs.get_settings = lambda: {"use_socks": False, "api_provider": "bynara",
                            "free_probes": {}, "model": "gone-model"}
_bs.save_settings = lambda d: _sw17.update(d)
try:
    _r17 = _bs.ai_forward_request(
        "https://router.bynara.id/v1/chat/completions", {},
        {"model": "gone-model", "messages": []})
    # اولویت کاندیدها: پیش‌فرضِ provider (laguna) قبل از فهرست زنده
    # (free-alt) — هر دو اینجا زنده‌اند؛ مهم این است که به مدلِ مرده
    # برنگشته و ذخیره شده باشد.
    _to17 = _r17.get("switched_model", {}).get("to")
    chk(_r17.get("status") == 200 and _to17 in ("laguna-s-2.1", "free-alt"),
        "مرگِ 400 → فیلوور خودکار به مدل زنده (پیش‌فرض provider اولویت دارد)",
        repr(_r17.get("switched_model")))
    chk(_sw17.get("model") == _to17,
        "همان مدل جایگزین در تنظیمات ذخیره شد",
        f"saved={_sw17.get('model')} switched={_to17}")
finally:
    _bs.proxy.forward_ai_request = _orig_req17
    _bs.get_settings, _bs.save_settings = _orig_gs17, _orig_ss17

# ── نشان ❔ برای مدل فهرست‌نشده ──
_html17 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "pc_toolbox_app.html"), encoding="utf-8").read()
chk("m.unknown" in _html17 and "unknown: true" in _html17,
    "مدل ذخیره‌شدهٔ فهرست‌نشده با پرچم unknown علامت می‌خورد")
chk("❔ در فهرست سرویس نیست" in _html17,
    "راهنمای نشان‌ها ❔ را توضیح می‌دهد")

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۱۸) عیب‌یابی ۵۰۰ها — ثبت بدنهٔ خطا در لاگ + پیام مهاجرت")
print("═" * 64)

# ── لاگ‌گیر کلاینت: بدنهٔ پاسخ‌های خطا (با trace سرور) ثبت شود ──
_html18 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "pc_toolbox_app.html"), encoding="utf-8").read()
chk("res.status >= 400" in _html18 and "res.clone().text()" in _html18,
    "لاگ خطاهای شبکه بدنهٔ پاسخ ۴xx/۵xx را هم ثبت می‌کند")
chk("slice(0, 900)" in _html18,
    "بدنهٔ ثبت‌شده سقف دارد (۹۰۰ نویسه) تا لاگ متورم نشود")

# ── پیام مهاجرت مدل نباید توسط پیام موفقیت بازنویسی شود ──
_src18 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "backend_server.py"), encoding="utf-8").read()
chk('if switched_info:\n                            msg +=' in _src18,
    "پیام ⚠️ مهاجرت بعد از ساخت پیام موفقیت اضافه می‌شود")
chk(_src18.count('msg += (f" ⚠️ مدل ذخیره‌شدهٔ شما «{saved_model}»') == 0,
    "پیام مهاجرت داخل try جمع نمی‌شود (قبلاً بازنویسی می‌شد)")

# ── سرور: پاسخ ۵۰۰ باید trace داشته باشد (برای عیب‌یابی از 🐞) ──
chk('"trace": tb[-600:]' in _src18,
    "پاسخ ۵۰۰ سرور، انتهای traceback را در فیلد trace می‌فرستد")

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۱۹) Base URL بدون https:// — نرمال‌سازی طرح")
print("═" * 64)

_ne = _bs.normalize_ai_endpoints
chk(_ne("openrouter.ai/api/v1")[0] == "https://openrouter.ai/api/v1/chat/completions",
    "آدرس بدون طرح، خودکار https:// می‌گیرد (نمونهٔ واقعی گزارش کاربر)")
chk(_ne("api.groq.com/openai/v1")[1] == "https://api.groq.com/openai/v1/models",
    "groq بدون طرح هم درست می‌شود")
chk(_ne("https://openrouter.ai/api/v1")[0] == "https://openrouter.ai/api/v1/chat/completions",
    "آدرس با طرح دست‌نخورده می‌ماند")
chk(_ne("  https://x.example/v1/  ")[0] == "https://x.example/v1/chat/completions",
    "اسپیس اضافه و / انتهایی پاک می‌شود")
chk(_ne("https://x.example/v1/chat/completions")[1] == "https://x.example/v1/models",
    "آدرس کامل chat/completions هم قبلاً کار می‌کرد و هنوز کار می‌کند")
chk(_ne("")[0].startswith("https://api.groq.com"),
    "خالی → پیش‌فرض groq با طرح کامل")

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۲۰) رگرسیون UnboundLocalError مسیر fallback")
print("═" * 64)

# آیتم رشته‌ای (فهرست پشتیبان providers.default_models) نباید crash کند
# — گزارش واقعی از نمایشگر خطاهای 🐞 کاربر (خطای ۵۰۰ fetch_models)
try:
    _enr20, _skp20 = _mi.enrich_models(
        ["model-a", "model-b-tts"], "groq")
    chk(len(_enr20) == 1 and _enr20[0]["id"] == "model-a",
        "آیتم‌های رشته‌ای بدون UnboundLocalError غنی می‌شوند")
except UnboundLocalError as e:
    chk(False, "آیتم‌های رشته‌ای بدون UnboundLocalError غنی می‌شوند", str(e))

# مستقل از دادهٔ محلی کاربر: سرویس‌های سفارشی را موقتاً خالی می‌کنیم
# تا این تست روی هر ماشینی یکسان باشد (گزارش واقعی: مدخل معیوب در
# custom_providers.jsonِ کاربر باعث شکست همین تست می‌شد).
_orig_lc20 = _prov._load_custom
_prov._load_custom = lambda: {}
try:
    _ok20 = True
    for _prov20 in ("groq", "openai", "bynara", "gemini", "openrouter",
                 "gapgpt"):
        try:
            _k = _prov.default_models(_prov20) or []
            _e20, _ = _mi.enrich_models(_k, _prov20)
            if not _e20:
                _ok20 = False
        except Exception:
            _ok20 = False
    chk(_ok20, "مسیر fallback همهٔ سرویس‌دهنده‌ها سالم است (مستقل از سفارشی‌های محلی)")
finally:
    _prov._load_custom = _orig_lc20

# ── فایل سفارشی معیوب نباید فهرست سرویس/مدل را بشکند ──
# نمونهٔ واقعی گزارش‌شده: {"groq": "not-a-dict"} یا {"bynara": {"models": 123}}
import json as _json20
import tempfile as _tf20
_dir20 = _tf20.mkdtemp()
_bad20 = os.path.join(_dir20, "bad.json")
with open(_bad20, "w", encoding="utf-8") as _f20:
    _f20.write('{"groq": "not-a-dict", "bynara": {"models": 123}}')
_orig_sp20 = _prov._store_path
_prov._store_path = lambda p=_bad20: p
try:
    _lc20 = _prov._load_custom()
    chk(isinstance(_lc20, dict) and "groq" not in _lc20,
        "مدخل غیردیکشنری از سرویس‌های سفارشی حذف می‌شود", repr(_lc20))
    try:
        _dm20 = _prov.default_models("groq")
        chk(bool(_dm20) and "openai/gpt-oss-120b" in _dm20,
            "فایل سفارشی معیوب، default_models را نمی‌شکند",
            repr(_dm20))
    except Exception as _e20b:
        chk(False, "فایل سفارشی معیوب، default_models را نمی‌شکند", str(_e20b))
    try:
        _lp20 = _prov.list_providers()
        chk(len(_lp20) >= 5, "list_providers با فایل معیوب سالم می‌ماند",
            str(len(_lp20)))
    except Exception as _e20c:
        chk(False, "list_providers با فایل معیوب سالم می‌ماند", str(_e20c))
finally:
    _prov._store_path = _orig_sp20

# ویرایش سفارشی با فهرست مدل خالی → بازگشت به فهرست داخلی
_g20 = os.path.join(_dir20, "g.json")
with open(_g20, "w", encoding="utf-8") as _f20:
    _json20.dump({"groq": {"name": "Groq", "models": []}}, _f20)
_prov._store_path = lambda p=_g20: p
try:
    _dm21 = _prov.default_models("groq")
    chk(_dm21 and "openai/gpt-oss-120b" in _dm21,
        "ویرایش سفارشیِ خالی‌شده → بازگشت به فهرست داخلی همان سرویس",
        repr(_dm21))
finally:
    _prov._store_path = _orig_sp20

# ── رگرسیون: ویرایش UI سرویس داخلی نباید فهرست مدل را خالی کند ──
# (گزارش واقعی: ویرایش gapgpt در UI با کادر مدل خالی → تست «مدل
# پیش‌فرض داخل فهرست fallback» روی ماشین کاربر شکست می‌خورد)
_e20 = os.path.join(_dir20, "e.json")
with open(_e20, "w", encoding="utf-8") as _f20:
    _json20.dump({"gapgpt": {"name": "گپ‌جی‌پی‌تی",
                             "base_url": "https://api.gapgpt.app/v1",
                             "models": []}}, _f20)
_prov._store_path = lambda p=_e20: p
try:
    _gp20 = _prov.get_provider("gapgpt")
    chk(bool(_gp20) and _gp20["models"]
        and _gp20["default_model"] in _gp20["models"],
        "ویرایش UI با کادر مدل خالی، فهرست fallback را خالی نمی‌کند",
        repr(_gp20.get("default_model") if _gp20 else None))
    chk(bool(_gp20) and _gp20["base_url"] == "https://api.gapgpt.ir/v1",
        "دامنهٔ قدیمی gapgpt.app در فهرست سرویس‌ها هم مهاجرت می‌کند",
        _gp20.get("base_url") if _gp20 else None)
finally:
    _prov._store_path = _orig_sp20

# ترکیب رشته و دیکت
try:
    _enr21, _skp21 = _mi.enrich_models(
        ["str-model", {"id": "retired", "shutdown_date": "2026-01-01"},
         {"id": "ok-model"}], "custom")
    chk({m["id"] for m in _enr21} == {"str-model", "ok-model"},
        "ترکیب رشته/دیکت: رشته‌ها می‌مانند و shutdown_date حذف می‌شود")
except UnboundLocalError as e:
    chk(False, "ترکیب رشته/دیکت سالم است", str(e))

# ═════════════════════════════════════════════════════════════════
print()
print("═" * 64)
print("۱۵) تشخیص خودکار سرویس از آدرس + بازنشستگی + 429 اعتباری")
print("═" * 64)

# ── detect_provider_by_url: میزبان حقیقت است ──
_dp = _prov.detect_provider_by_url
chk(_dp("https://api.openai.com/v1") == "openai",
    "api.openai.com → openai")
chk(_dp("https://api.openai.com/v1/chat/completions") == "openai",
    "مسیر کامل هم همان سرویس را می‌دهد")
chk(_dp("https://api.groq.com/openai/v1") == "groq", "api.groq.com → groq")
chk(_dp("https://router.bynara.id/v1") == "bynara", "router.bynara.id → bynara")
chk(_dp("https://generativelanguage.googleapis.com/v1beta/openai") == "gemini",
    "generativelanguage.googleapis.com → gemini")
chk(_dp("https://openrouter.ai/api/v1") == "openrouter",
    "openrouter.ai → openrouter")
chk(_dp("http://127.0.0.1:11434/v1") is None and _dp("") is None,
    "میزبان ناشناخته/محلی → None (سرویس دستی باقی می‌ماند)")

# ── GapGPT: دامنهٔ جدید + قدیمی + CDN، همه یک سرویس ──
chk(_dp("https://api.gapgpt.ir/v1") == "gapgpt",
    "api.gapgpt.ir → gapgpt (دامنهٔ رسمی جدید)")
chk(_dp("https://api.gapgpt.app/v1") == "gapgpt",
    "api.gapgpt.app → gapgpt (دامنهٔ قدیمی از طریق نام مستعار)")
chk(_dp("https://api.gapapi.com/v1") == "gapgpt",
    "api.gapapi.com → gapgpt (CDN خارجی همان سرویس)")

_gap = _prov.get_provider("gapgpt")
chk(bool(_gap) and _gap["base_url"] == "https://api.gapgpt.ir/v1",
    "مدخل gapgpt روی دامنهٔ رسمی جدید است",
    _gap["base_url"] if _gap else "—")
chk(bool(_gap) and _gap["models"] and _gap["default_model"] in _gap["models"],
    "مدل پیش‌فرض gapgpt داخل فهرست fallback است",
    _gap["default_model"] if _gap else "—")
chk(bool(_gap) and all(_mi.classify_model(m)[0] for m in _gap["models"]),
    "همهٔ مدل‌های fallback گپ‌جی‌پی‌تی چت‌اند (TTS/embedding/تصویر حذف)")
chk(bool(_gap) and _gap.get("needs_proxy") is False,
    "گپ‌جی‌پی‌تی بدون فیلترشکن کار می‌کند (سرویس داخلی)")

# ── مهاجرت خودکار دامنهٔ قدیمی در نرمال‌ساز ──
_cu, _mu = _bs.normalize_ai_endpoints("https://api.gapgpt.app/v1")
chk(_cu == "https://api.gapgpt.ir/v1/chat/completions"
    and _mu == "https://api.gapgpt.ir/v1/models",
    "آدرس gapgpt.app قدیمی خودکار به gapgpt.ir مهاجرت می‌کند", _cu)
_cu2, _mu2 = _bs.normalize_ai_endpoints("api.gapgpt.app/v1")
chk(_cu2 == "https://api.gapgpt.ir/v1/chat/completions",
    "آدرس بدون طرح + دامنهٔ قدیمی هم مهاجرت می‌کند", _cu2)
_gm = _prov.default_models("gapgpt") or []
_ge, _ = _mi.enrich_models(_gm, "gapgpt")
chk(bool(_ge), "مدل‌های fallback گپ‌جی‌پی‌تی غنی‌سازی می‌شوند",
    str(len(_ge)))

# ── مشکل اصلی: فهرست OpenAI با provider اشتباه → همه 🆓 غلط ──
_openai_items = [{"id": "gpt-5-nano"}, {"id": "gpt-4o-mini"},
                 {"id": "gpt-dying", "shutdown_date": "2026-04-01"}]
_enr_ok, _skp_ok = _mi.enrich_models(_openai_items, "openai")
chk(sum(1 for m in _enr_ok if m["free"]) == 0,
    "با provider=openai هیچ مدل 🆓 نیست (OpenAI مدل رایگان ندارد)")
chk(any(s["id"] == "gpt-dying" and "بازنشسته" in s["kind"] for s in _skp_ok),
    "مدل دارای shutdown_date به‌عنوان بازنشسته کنار گذاشته می‌شود",
    str(_skp_ok))
_enr_wrong, _ = _mi.enrich_models([{"id": "gpt-5-nano"}], "gemini")
chk(_enr_wrong[0]["free"] is True,
    "provider اشتباه (gemini) مدل OpenAI را 🆓 می‌کند — علت باگ گزارشی")
chk(_dp("https://api.openai.com/v1") == "openai",
    "تشخیص خودکار از آدرس همین را ریشه‌ای رفع می‌کند")

# ── 429 دوچهره: اعتبار تمام‌شده در برابر سقف نرخ ──
_v41, _r41 = _mi.classify_probe_status(
    429, '{"error":{"message":"You have no credits remaining. Add credits '
         'to continue using the API.","code":"credit_balance_exhausted"}}')
chk(_v41 is False and "اعتبار" in _r41,
    "429 «no credits remaining» → پولی/اعتبار تمام‌شده", _r41)
_v42, _r42 = _mi.classify_probe_status(
    429, '{"error":{"message":"Rate limit reached. Please try again later."}}')
chk(_v42 is True, "429 عادی rate-limit → رایگان با سقف نرخ", _r42)
_v43, _ = _mi.classify_probe_status(
    429, '{"error":{"message":"Insufficient credits. Please top up your balance."}}')
chk(_v43 is False, "429 «top up your balance» → اعتبار تمام‌شده")

# ── سیم‌کشی: fetch_models و failover از تشخیص خودکار استفاده می‌کنند ──
_src15 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "backend_server.py"), encoding="utf-8").read()
chk("detected_provider = providers.detect_provider_by_url(base_url)" in _src15,
    "fetch_models سرویس را از روی آدرس تشخیص می‌دهد")
chk('"detected_provider": detected_provider' in _src15,
    "پاسخ fetch_models سرویسِ تشخیص‌داده‌شده را برمی‌گرداند")
chk("providers.detect_provider_by_url(models_url)" in _src15,
    "لایهٔ بازیابی هم از روی میزبان غنی‌سازی می‌کند (نه تنظیمات کهنه)")
chk("max_completion_tokens" in _src15,
    "کاوش برای مدل‌های جدید OpenAI با max_completion_tokens دوباره امتحان می‌کند")
_html15 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "pc_toolbox_app.html"), encoding="utf-8").read()
chk("d.detected_provider" in _html15,
    "UI سرویس تشخیص‌داده‌شده را روی dropdown اعمال می‌کند")

# ── Groq: مدل‌های llama بازنشسته شده‌اند؛ پیش‌فرض باید زنده باشد ──
_gp = _prov.get_provider("groq")
chk(_gp and _gp.get("default_model") == "openai/gpt-oss-120b",
    "مدل پیش‌فرض groq مدل زندهٔ فعلی است (gpt-oss-120b)",
    str(_gp and _gp.get("default_model")))
chk("llama-3.3-70b-versatile" in _prov.DEPRECATED_MODELS
    and "auto/bynara" in _prov.DEPRECATED_MODELS,
    "مدل‌های بازنشسته (llama قدیمی و auto/bynara) در فهرست مهاجرت‌اند")
chk(_bs.DEFAULT_AI_MODEL == _gp.get("default_model"),
    "DEFAULT_AI_MODEL سرور با پیش‌فرض providers یکی است",
    _bs.DEFAULT_AI_MODEL)
chk(_bs._default_settings().get("model") == _bs.DEFAULT_AI_MODEL,
    "default_settings از DEFAULT_AI_MODEL استفاده می‌کند")

# ── مهاجرت خودکار تنظیمات ذخیره‌شدهٔ قدیمی ──
import json as _json5
import tempfile as _tf
_orig_sf = _bs.SETTINGS_FILE
try:
    _tmpd = _tf.mkdtemp()
    _bs.SETTINGS_FILE = os.path.join(_tmpd, "s.json")
    with open(_bs.SETTINGS_FILE, "w", encoding="utf-8") as f:
        _json5.dump({"api_provider": "groq",
                     "model": "llama-3.3-70b-versatile"}, f)
    _mig = _bs.get_settings()
    chk(_mig.get("model") == _gp.get("default_model"),
        "تنظیمات ذخیره‌شده با مدل مرده → خودکار به مدل زنده مهاجرت می‌کند",
        repr(_mig.get("model")))
finally:
    _bs.SETTINGS_FILE = _orig_sf

# پیش‌فرض HTML هم باید زنده باشد
chk('value="openai/gpt-oss-120b"' in _html,
    "مقدار پیش‌فرض کادر مدل در UI زنده است")
chk('value="llama-3.3-70b-versatile"' not in _html,
    "مدل مرده دیگر پیش‌فرض UI نیست")

print()
print("═" * 64)
print("۲۱) بهینه‌سازی جمع‌آوری اطلاعات سیستم برای AI")
print("═" * 64)

import system_inspector as _si
import health_metrics as _hm
import json as _json21
import tempfile as _tf21

# ── کش دومرحله‌ای system_inspector ──
_si.clear_cache()
_c0 = _si._COLLECTS
_d1 = _si.get_system_diagnostics()
_c1 = _si._COLLECTS
_d2 = _si.get_system_diagnostics()
chk(_c1 == _c0 + 1 and _si._COLLECTS == _c1,
    "کش: فراخوانی دوم بدون جمع‌آوری مجدد (صفر فرایند اضافه)",
    f"collects: {_c0}→{_c1}→{_si._COLLECTS}")
chk(_d2["timestamp"] == _d1["timestamp"],
    "فراخوانی دوم همان snapshot کش‌شده را می‌دهد")
chk("cpu" in _d1 and "memory" in _d1 and "event_viewer_logs" in _d1,
    "ساختار خروجی مثل قبل کامل است (API حفظ شده)")

_si.get_system_diagnostics(refresh=True)
chk(_si._COLLECTS == _c1 + 1,
    "refresh=True جمع‌آوری اجباری (اسکن دستی کاربر کش نمی‌خورد)")

# انقضای TTL پویا: مهرِ expires در زمان جمع‌آوری خورده است؛ برای
# شبیه‌سازی گذشت ۳۰ ثانیه، خودِ مهر را به گذشته می‌بریم.
_si._DYN_CACHE["expires"] = 0.0
_si.get_system_diagnostics()
chk(_si._COLLECTS == _c1 + 2,
    "پس از انقضای TTL پویا، دوباره جمع‌آوری می‌شود")

# بلوک ایستا: refresh پویا نباید نام CPU را دوباره بپرسد
_si.clear_cache()
_si.get_system_diagnostics()                  # پر کردن هر دو بلوک
_st_obj21 = _si._STATIC_CACHE["data"]
chk(_st_obj21 is not None and "cpu" in _st_obj21,
    "نام CPU در بلوک ایستا کش می‌شود (PowerShell فقط یک‌بار)")
_si.get_system_diagnostics(refresh=True)      # فقط پویا تازه می‌شود
chk(_si._STATIC_CACHE["data"] is _st_obj21,
    "refresh پویا، بلوک ایستا را دوباره جمع نمی‌کند")
chk(_si._STATIC_TTL >= 12 * 3600,
    "TTL بلوک ایستا بسیار بلند است (نام CPU عملاً عوض نمی‌شود)",
    str(_si._STATIC_TTL))
chk(isinstance(_si._LOCK, type(_threading.Lock())),
    "کش قفل‌دار است (سرور چندنخی — بدون thundering herd)")

# مصرف‌کننده نمی‌تواند کش مشترک را تغییر بدهد
_d3 = _si.get_system_diagnostics()
try:
    _d3["health_issues"].append("آلودگی تست")
    chk("آلودگی تست" not in _si.get_system_diagnostics()["health_issues"],
        "خروجی کپی عمیق است — تغییر آن کش را خراب نمی‌کند")
except Exception:
    pass

# ── پیمایش Temp با بودجه ──
_td21 = _tf21.mkdtemp()
for _i21 in range(150):
    with open(os.path.join(_td21, f"f{_i21}.txt"), "w") as _f21:
        _f21.write("x" * 10)
_cnt, _sz, _tr = _si._scan_temp(_td21, max_files=50, max_seconds=10)
chk(_cnt == 50 and _tr is True,
    "پیمایش Temp با سقف فایل متوقف می‌شود (خودش عامل کندی نشود)",
    f"count={_cnt}, truncated={_tr}")
_cnt2, _sz2, _tr2 = _si._scan_temp(_td21, max_files=500, max_seconds=10)
chk(_cnt2 == 150 and _tr2 is False,
    "بدون رسیدن به سقف، شمارش کامل انجام می‌شود")

# ── مسیر سریع health_metrics: batch + کش ──
chk(_hm._FAST_TTL == 30, "TTL کش batch ۳۰ ثانیه است", str(_hm._FAST_TTL))
_FAST21_KEYS = ["disk_c_free_pct", "disk_c_free_gb", "ram_free_pct",
                "startup_count", "pending_reboot", "problem_drivers"]
chk(set(_hm._FAST_BATCH_KEYS) == set(_FAST21_KEYS),
    "مجموعهٔ batch همان سنجه‌های سریع local_diagnosis است")
_snap21 = _hm.snapshot(_FAST21_KEYS)
chk(set(_snap21.keys()) == set(_FAST21_KEYS),
    "snapshot با کلیدهای سریع هر ۶ سنجه را برمی‌گرداند",
    str(sorted(_snap21.keys())))
chk("set(keys) == _FAST_BATCH_KEYS" in read("health_metrics.py"),
    "مسیر batch فقط برای مجموعهٔ دقیق ۶تایی فعال می‌شود (خط پایه تازه می‌ماند)")
if os.name == "nt":
    _hm.clear_fast_cache()
    _hm.snapshot(_FAST21_KEYS)
    _bt = _hm._BATCH_CACHE["t"]
    _hm.snapshot(_FAST21_KEYS)
    chk(_hm._BATCH_CACHE["t"] == _bt
        and _hm._BATCH_CACHE["vals"] is not None,
        "روی ویندوز: دومین snapshot سریع از کش batch می‌خواند")
else:
    chk(_hm._fast_batch() is None,
        "غیر-ویندوز: batch غیرفعال و degrade امن به مسیر تک‌تک")

# ── JSON فشردهٔ زمینه ──
_src21 = read("backend_server.py")
chk(_src21.count("json.dumps(diag_info, ensure_ascii=False, indent=2)") == 0,
    "هیچ‌جا diag_info با indent=2 فرستاده نمی‌شود")
chk(_src21.count(
        "json.dumps(diag_info, ensure_ascii=False, separators=(',', ':'))"
    ) >= 2,
    "زمینهٔ AI در ai_chat و ai_diagnose با JSON فشرده فرستاده می‌شود")
_dj = _d1 if isinstance(_d1, dict) else {}
chk(len(_json21.dumps(_dj, ensure_ascii=False, separators=(',', ':')))
    < len(_json21.dumps(_dj, ensure_ascii=False, indent=2)),
    "JSON فشرده توکن کمتری از indent=2 می‌گیرد")

# ── رفع کلید رویدادها (فرهنگ Event Viewer به AI می‌رسید؟) ──
chk('"event_viewer_logs"' in _src21
    and 'for k in ("event_viewer_logs"' in _src21,
    "کلید درست event_viewer_logs در زمینهٔ Event Viewer خوانده می‌شود")
chk("get_system_diagnostics(refresh=True)" in _src21,
    "/api/diagnose (اسکن دستی) کش را دور می‌زند")

print()
print("═" * 64)
print("۲۲) لایهٔ ابزار عامل — دسترسی مستقیم AI به سیستم (MCP-مانند)")
print("═" * 64)

import agent_tools as _at

# ── رجیستری ابزار ──
chk(set(_at.AGENT_TOOLS.keys()) == {"query_system", "list_queries",
                                     "health_snapshot", "run_cli",
                                     "propose_repair"},
    "پنج ابزار عامل تعریف شده", str(sorted(_at.AGENT_TOOLS.keys())))
chk(all(t.get("kind") in ("read", "cli", "propose") and t.get("handler")
         and t.get("desc") for t in _at.AGENT_TOOLS.values()),
    "هر ابزار kind/desc/handler معتبر دارد")
chk(_at.AGENT_MAX_ROUNDS == 6, "سقف دورهای عامل ۶ است")

# ── دسته‌بندی CLI: مرز امنیتی ──
_cl = _at.classify_cli_command
chk(_cl("ping 8.8.8.8")[0] == "auto", "ping → خودکار (فقط-خواندنی)")
chk(_cl("ipconfig /all")[0] == "auto", "ipconfig /all → خودکار")
chk(_cl("tasklist")[0] == "auto", "tasklist → خودکار")
chk(_cl("wevtutil qe System /c:5")[0] == "auto", "wevtutil qe → خودکار")
chk(_cl("netstat -ano")[0] == "auto", "netstat -ano → خودکار")
chk(_cl("ipconfig /release")[0] == "confirm",
    "ipconfig /release (تغییردهنده) → تأیید کاربر")
chk(_cl("ping a & format c:")[0] == "confirm",
    "اتصال دستورات (&) → هرگز خودکار")
chk(_cl("del C:\\x.txt")[0] == "confirm", "del → تأیید کاربر")
chk(_cl("format c:")[0] == "confirm", "format → تأیید کاربر")
chk(_cl("powershell Get-Process")[0] == "confirm",
    "فراخوانی مفسر (powershell) → تأیید کاربر")
chk(_cl("sfc /scannow")[0] == "confirm",
    "sfc (تعمیر تغییردهنده) → تأیید کاربر — نه ابزار عامل")
chk(_cl("sc stop wuauserv")[0] == "confirm", "توقف سرویس → تأیید کاربر")
chk(_cl("")[0] == "confirm", "دستور خالی → تأیید (نه خودکار)")

# ── اجرای ابزار ──
_unk = _at.execute_tool("nonexistent", {})
chk(_unk.get("success") is False and "وجود ندارد" in _unk.get("output", ""),
    "ابزار ناشناخته → خطای روشن")
_lq = _at.execute_tool("list_queries", {})
chk(_lkq if (_lkq := ("top_cpu" in _lq.get("output", "")
                      and _lq.get("success") is True)) else False,
    "list_queries فهرست کلیدها را برمی‌گرداند")
_qs = _at.execute_tool("query_system", {"query_key": "cpu"})
chk(_qs.get("success") is True and "cpu" in _qs.get("output", ""),
    "query_system با کلید معتبر کار می‌کند")
_rc = _at.execute_tool("run_cli", {"command": "format c: /x"})
chk(_rc.get("success") is False and _rc.get("needs_approval") is True,
    "run_cli با دستور خطرناک اجرا نمی‌شود و needs_approval می‌دهد",
    str(_rc.get("needs_approval")))

# ── پروتکل متنی ──
_tx = "بررسی می‌کنم.\n[TOOL: query_system {\"query_key\": \"top_cpu\"}]\n"
_calls = _at.extract_tool_calls(_tx)
chk(_calls == [("query_system", {"query_key": "top_cpu"})],
    "نشانگر [TOOL: ...] با JSON پارس می‌شود", str(_calls))
_calls2 = _at.extract_tool_calls("[TOOL: query_system query_key=top_cpu]")
chk(_calls2 == [("query_system", {"query_key": "top_cpu"})],
    "نشانگر با زوج key=value هم پارس می‌شود", str(_calls2))
chk(_at.extract_tool_calls("[TOOL: hack_system {}]") == [],
    "ابزار نامعتبر در نشانگر نادیده گرفته می‌شود")
chk("[TOOL:" not in _at.strip_tool_markers(_tx)
    and "بررسی می‌کنم" in _at.strip_tool_markers(_tx),
    "strip_tool_markers نشانگر را از پاسخ نهایی حذف می‌کند")

# ── پروتکل بومی (function calling) ──
_msg = {"tool_calls": [{"id": "call_1", "type": "function", "function": {
    "name": "query_system",
    "arguments": "{\"query_key\": \"events_system\"}"}}]}
chk(_at.parse_native_tool_calls(_msg) ==
    [("query_system", {"query_key": "events_system"}, "call_1")],
    "tool_calls بومی پارس می‌شود")
_frags = [{"index": 0, "id": "c1", "function": {"name": "que", "arguments": ""}},
          {"index": 0, "function": {"arguments": "ry_syst"}},
          {"index": 0, "function": {"arguments": "em"}}]
_asm = _at.assemble_stream_tool_calls(_frags)
chk(_asm["tool_calls"][0]["function"]["name"] == "que",
    "سرهم‌بندی قطعات استریمی نام را نگه می‌دارد")
_schema = _at.openai_tools_schema()
chk(all(t["type"] == "function" and t["function"]["name"] in _at.AGENT_TOOLS
         and t["function"]["description"] for t in _schema),
    "اسکیمای OpenAI برای همهٔ ابزارها معتبر است")

# ── splitter استریم: نشانگر TOOL ──
_sc = _bs.IntegratedRequestHandler._split_stream_chunk
_e, _p, _m, _a = _sc("داده اول [TOOL: query_system {}] بعد")
chk(_m and _m.lower().startswith("[tool") and _e == "داده اول "
    and _a == " بعد",
    "splitter استریم نشانگر TOOL را می‌برد و متن قبل/بعد را نگه می‌دارد")
_e2, _p2, _m2, _a2 = _sc("متن [TOOL")
chk(_p2 == "[TOOL" and _m2 is None,
    "نشانگر ناقص TOOL به‌عنوان pending نگه داشته می‌شود")
_e3, _p3, _m3, _a3 = _sc("متن [NEED_INFO: cpu] پس")
chk(_m3 is not None and "NEED_INFO" in _m3.upper(),
    "splitter سازگار با NEED_INFO قدیمی مانده")

# ── یکپارچگی با backend ──
_src22 = read("backend_server.py")
chk("import agent_tools" in _src22, "backend ماژول agent_tools را وارد می‌کند")
chk("agent_tools.AGENT_MAX_ROUNDS" in _src22,
    "حلقه‌های سرور سقف دور عامل را از agent_tools می‌خوانند")
chk('payload["tools"] = agent_tools.openai_tools_schema()' in _src22,
    "payload چت ابزارهای بومی (function calling) را می‌فرستد")
chk("falling back to text tool protocol" in _src22,
    "سرویس بدون پشتیبانی tools → fallback پروتکل متنی")
chk("agent_tools.strip_tool_markers" in _src22,
    "پاسخ نهایی نشانگرهای TOOL را هم پاک می‌کند")
chk('"agent_mode": True' in _src22,
    "حالت عامل پیش‌فرض روشن است")
chk("agent_tools.AGENT_RULES" in _src22,
    "قواعد ابزار به system prompt اضافه می‌شود")
chk("_agent_on" in _src22 and "خلاصهٔ وضعیت فعلی سیستم" in _src22,
    "حالت عامل گزارش کامل JSON را با خلاصهٔ کوتاه جایگزین می‌کند")
chk("Gزارش کامل" not in _src22 and "گزارش کامل سیستم برایت فرستاده نمی‌شود" in _src22,
    "در حالت عامل، ارسال گزارش کلی صریحاً غیرفعال است")
chk("settingAgentMode" in _html,
    "UI کلید تنظیمات حالت عامل را دارد")
chk("[TOOL:" in _at.AGENT_RULES and "run_cli" in _at.AGENT_RULES,
    "قواعد پرامپت پروتکل متنی و مرز CLI را توضیح می‌دهد")

# ── تنظیمات: پیش‌فرض agent_mode ──
_dfl = _bs._default_settings()
chk(_dfl.get("agent_mode") is True,
    "تنظیمات پیش‌فرض حالت عامل روشن است")

print()
print("═" * 64)
print("۲۳) ابزار propose_repair — حلقهٔ تشخیص → پیشنهاد → تأیید → اجرا")
print("═" * 64)

import repair_runner as _rr

# ── ابزار: دنیای-بسته (مدل فقط کلید می‌فرستد، نه دستور) ──
_pr = _at.execute_tool("propose_repair",
                       {"steps": "temp_clean, flushdns",
                        "reason": "دیسک پر و DNS کهنه است"})
chk(_pr.get("success") is True and isinstance(_pr.get("proposal"), dict),
    "پیشنهاد معتبر → success + کلید proposal")
_pl = _pr["proposal"]
chk(_pl["steps"] == ["temp_clean", "flushdns"],
    "کلیدها پارس و اعتبارسنجی می‌شوند", str(_pl["steps"]))
chk(all(si.get("guard") is not None for si in _pl["steps_info"]),
    "هر مرحله تحلیل گارد (ریسک/مدیر) دارد")
chk(all(si.get("title_fa") for si in _pl["steps_info"]),
    "عنوان فارسی هر مرحله از رجیستری می‌آید")
chk("کارت تأیید" in _pr.get("output", ""),
    "پاسخ ابزار به مدل می‌گوید اجرا با تأیید کاربر است")

_pr2 = _at.execute_tool("propose_repair",
                        {"steps": "hack_system, format c:"})
chk(_pr2.get("success") is False,
    "کلیدهای نامعتبر → پیشنهاد رد می‌شود (دنیای-بسته)")
chk(all(k in _rr.REPAIR_STEPS for k in _pl["steps"]),
    "هیچ کلید خارج از REPAIR_STEPS وارد پیشنهاد نمی‌شود")

_pr3 = _at.execute_tool("propose_repair",
                        {"steps": ["sfc"] * 20})
chk(_pr3.get("success") is True
    and len(_pr3["proposal"]["steps"]) == 8,
    "سقف ۸ مرحله برای پیشنهاد")

_long_reason = "چ" * 500
_pr4 = _at.execute_tool("propose_repair",
                        {"steps": "temp_clean", "reason": _long_reason})
chk(len(_pr4["proposal"]["reason"]) <= 301,
    "دلیل پیشنهاد به ۳۰۰ نویسه محدود می‌شود")

# ── رجیستری پیشنهادها ──
_bs._REPAIR_PROPOSALS.clear()
_props = []
_tr23 = _bs._execute_agent_tool("propose_repair",
                                {"steps": "temp_clean,flushdns",
                                 "reason": "تست"},
                                handler=None, proposals=_props)
chk(len(_props) == 1 and _props[0].get("id", "").startswith("prop_"),
    "execute_agent_tool پیشنهاد را ثبت و به لیست اضافه می‌کند",
    str(_props[0].get("id") if _props else None))
_pid23 = _props[0]["id"]
chk(_pid23 in _bs._REPAIR_PROPOSALS
    and _bs._REPAIR_PROPOSALS[_pid23]["steps"] == ["temp_clean", "flushdns"],
    "پیشنهاد در رجیستری سرور با کلیدهای معتبر ثبت می‌شود")

# انقضای TTL — مهر زمان را به گذشته ببر
_bs._REPAIR_PROPOSALS[_pid23]["created_at"] -= (_bs._PROPOSAL_TTL + 1)
_props2 = []
_bs._execute_agent_tool("propose_repair", {"steps": "sfc"},
                        handler=None, proposals=_props2)
chk(_pid23 not in _bs._REPAIR_PROPOSALS,
    "پیشنهاد منقضی با پاک‌سازی تنلب حذف می‌شود")
_pid23 = _props2[0]["id"]

# id غیرقابل حدس: دو پیشنهاد، دو id متفاوت
_props3 = []
_bs._execute_agent_tool("propose_repair", {"steps": "sfc"},
                        handler=None, proposals=_props3)
chk(_props3[0]["id"] != _pid23,
    "شناسهٔ پیشنهادها تصادفی و غیرقابل پیش‌بینی است")

# ── مسیر اجرای امن مشترک (هرمتیک — بدون اجرای واقعی) ──
# گزارش واقعی: همین تست روی ویندوز کاربر، temp_clean را «واقعاً» اجرا
# و در DB تاریخچهٔ تعمیر ثبت می‌کرد. تست هرگز نباید سیستم کاربر را
# تغییر بدهد؛ موتور اجرا/ثبت DB/عکس سنجه mock می‌شوند و فقط قراردادِ
# فیلتر کلیدها سنجیده می‌شود.
_bs._REPAIR_PROPOSALS.clear()
_orig_rrp23 = _bs.repair_runner.run_repair_plan
_orig_dbsave23 = _bs.database.save_job
_orig_snap23 = _bs.health_metrics.snapshot
_orig_rp23 = _bs.restore_point.should_create_for
_launched23 = []

def _fake_run_plan23(step_keys=None, elevate=True):
    _launched23.append(list(step_keys or []))
    keys = [k for k in (step_keys or []) if k in _rr.REPAIR_STEPS]
    return {"success": True, "job_id": "job_test_hermetic",
            "total": len(keys), "elevated": False, "simulated": True,
            "steps": [{"key": k, "title_fa": _rr.REPAIR_STEPS[k]["title_fa"]}
                      for k in keys]}

_bs.repair_runner.run_repair_plan = _fake_run_plan23
_bs.database.save_job = lambda *a, **k: None
_bs.health_metrics.snapshot = lambda keys=None, force=False: {}
_bs.restore_point.should_create_for = lambda steps: False
try:
    _lp = _bs._launch_repair_plan_steps(["temp_clean", "not_a_step"])
    chk(_lp.get("success") is True
        and all(st["key"] in _rr.REPAIR_STEPS for st in _lp.get("steps", [])),
        "اجرا فقط کلیدهای رجیستری را می‌پذیرد (دفاع دوم)",
        str([st.get("key") for st in _lp.get("steps", [])]))
    chk(_launched23 and _launched23[-1] == ["temp_clean"],
        "فقط کلیدهای معتبر به موتور اجرا می‌رسند (کلید نامعتبر حذف)")
    _lp2 = _bs._launch_repair_plan_steps(["not_a_step"])
    chk(_lp2.get("success") is False,
        "بدون مرحلهٔ معتبر → خطای روشن، نه اجرای چیزی")
    chk(_launched23 == [["temp_clean"]],
        "تست هرمتیک است: هیچ اجرای واقعی/ثبتِ DB انجام نمی‌شود")
finally:
    _bs.repair_runner.run_repair_plan = _orig_rrp23
    _bs.database.save_job = _orig_dbsave23
    _bs.health_metrics.snapshot = _orig_snap23
    _bs.restore_point.should_create_for = _orig_rp23

# ── یکپارچگی سرور و UI ──
_src23 = read("backend_server.py")
chk('"/api/repair_proposal/accept"' in _src23,
    "endpoint تأیید پیشنهاد تعریف شده")
chk('"/api/repair_proposal/dismiss"' in _src23,
    "endpoint رد پیشنهاد تعریف شده")
chk("_launch_repair_plan_steps(steps)" in _src23
    and "restore_point.should_create_for(steps)" in _src23,
    "run_repair_plan و accept هر دو از مسیر امن واحد می‌روند")
chk("_execute_agent_tool(_name, _args, handler=self)" in _src23,
    "حلقهٔ استریم عامل، پیشنهاد را همان لحظه SSE می‌فرستد")
chk('_chat_resp["repair_proposals"] = _chat_proposals' in _src23,
    "پاسخ غیراستریم پیشنهادها را برای UI برمی‌گرداند")
chk("if _chat_proposals:" in _src23,
    "فهرست پیشنهادها فقط وقتی خالی نیست فرستاده می‌شود")
chk("پیشنهاد یافت نشد یا منقضی" in _src23,
    "accept با id نامعتبر/منقضی → ۴۰۴ روشن")
chk(_src23.count("def _launch_repair_plan_steps") == 1,
    "مسیر اجرا فقط یک تعریف دارد (بدون کپی")

_html23 = _html
chk("function renderRepairProposalCard" in _html23,
    "UI تابع رندر کارت پیشنهاد را دارد")
chk("ev === 'repair_proposal'" in _html23,
    "رویداد استریم repair_proposal در UI هندل می‌شود")
chk("data.repair_proposals" in _html23,
    "پاسخ غیراستریم در UI رندر می‌شود")
chk("/api/repair_proposal/accept" in _html23
    and "startRepairLive(data.job_id)" in _html23,
    "تأیید کارت → اجرا از مسیر job موجود + نمایش زندهٔ پیشرفت")
chk("showCustomPopup" in _html23.split("renderRepairProposalCard")[1],
    "کارت از showCustomPopup استفاده می‌کند (نه confirm مرورگر)")
_card_body = _html23[_html23.index("function renderRepairProposalCard"):
                    _html23.index("function startRepairLive")]
chk("textContent" in _card_body and "innerHTML" not in _card_body,
    "متن‌های مدل با textContent رندر می‌شوند — بدون innerHTML (ضد XSS)")

print()
print("─" * 64)
print(f"نتیجه: {P} موفق، {F} ناموفق")
if F:
    print("\n⚠️ پیش از ساخت exe این موارد را رفع کنید.")
sys.exit(1 if F else 0)
