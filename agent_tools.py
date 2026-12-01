# -*- coding: utf-8 -*-
"""
لایهٔ ابزار عامل (Agent Tool Layer) — دسترسی مستقیمِ کنترل‌شدهٔ AI به سیستم

چرا؟
────
قبلاً بک‌اند یک «گزارش کلی» می‌ساخت و با هر پیام برای مدل می‌فرستاد
(بخشی از آن شاید اصلاً به کارش نمی‌آمد) و مدل فقط می‌توانست با
[NEED_INFO: ...] دادهٔ از-پیش‌تعریف‌شده بخواهد.

این ماژول معادلِ MCP را برای معماری ما می‌سازد — جایی که مدل پشت
HTTP است و کلاینتِ ابزار، خودِ برنامه است:

  • پروتکل بومی: function-calling استاندارد OpenAI (تُوِک «tools»)
    — روی Groq/OpenRouter/OpenAI/DeepSeek/... کار می‌کند.
  • پروتکل متنی: نشانگر [TOOL: نام {"پارامتر": "مقدار"}] برای
    مدل‌ها/سرویس‌هایی که تُوِک را پشتیبانی نمی‌کنند — راه‌حل عمومی
    برای «هر» سرویس OpenAI-سازگار (قاعدهٔ پروژه).

مرز امنیتی (قاعدهٔ پروژه — تغییرناپذیر):
  • ابزار فقط-خواندنی (کاوش سیستم، CLI خواندنی) → خودکار اجرا می‌شود.
    همان پیشینهٔ system_query/‎/api/diagnose است: جمع‌آوری داده.
  • هر کار تغییردهنده → AI فقط «پیشنهاد» می‌دهد؛ اجرا همان مسیر همیشگی
    است: command_guard + تأیید کاربر. این لایه هرگز دستور تغییردهنده
    اجرا نمی‌کند.
"""

import json
import re
import shlex
import subprocess

import system_query

# حداکثر دورِ فراخوانی ابزار در یک پیام — جلوی حلقهٔ بی‌پایان و
# مصرف بی‌رویهٔ توکن را می‌گیرد.
AGENT_MAX_ROUNDS = 6

# سقف خروجی هر ابزار که به مدل برمی‌گردد (نویسه)
MAX_OUTPUT_CHARS = 3000


# ─────────────────────────── CLI فقط-خواندنی ───────────────────────────
#
# الگوهای خط-آغاز (بعد از نرمال‌سازی): فقط دستورات «خواندن وضعیت».
# توجه: عمداً کوتاه و محافظه‌کارانه است؛ هر چیز بیرون این فهرست نیاز
# به تأیید کاربر دارد.

READONLY_CLI_PATTERNS = [
    re.compile(r"^ipconfig(?!\s*/(release|renew|setclassid|registerdns))(\s|$)", re.I),
    re.compile(r"^ping\s+\S+", re.I),
    re.compile(r"^(tracert|pathping|nslookup)\s+\S+", re.I),
    re.compile(r"^(systeminfo|tasklist|driverquery|getmac|vol)\s*$", re.I),
    re.compile(r"^(systeminfo|tasklist|driverquery|getmac|vol)\s", re.I),
    re.compile(r"^netstat\s+-[a-z]+", re.I),
    re.compile(r"^wevtutil\s+qe\s+\S+", re.I),
    re.compile(r"^powercfg\s+/(getactivescheme|list|a)\b", re.I),
    re.compile(r"^wmic\s+(cpu|os|bios|baseboard|memorychip|diskdrive|logicaldisk)\s+get\b", re.I),
]

# نشانه‌های خطر — هر مشاهده = نیاز به تأیید کاربر (هرگز خودکار نه).
# شامل اتصال دستورات، تغییر مسیر خروجی و فراخوانی مفسر.
_DANGER_TOKENS = (
    "&", "|", ">", "<", "^", "%", "!!",
    "format", "diskpart", "shutdown", "restart", "logoff",
    " del ", " rd ", " rmdir", "erase", "mkfs", "cipher /w",
    "reg add", "reg delete", "reg import", "regsvr32",
    "net stop", "net start", "net user", "net localgroup",
    "sc delete", "sc config", "sc stop", "sc start",
    "taskkill", "powershell", "cmd /c", "cmd.exe", "wscript", "cscript",
    "curl", "wget", "invoke-expression", "iex ", "start-process",
    "remove-item", "copy-item", "move-item", " set ", " bcdedit",
    "cleanmgr", "sfc", "dism", "chkdsk", "attrib", "takeown", "icacls",
)


def classify_cli_command(cmd):
    """
    دستور CLI را دسته‌بندی می‌کند.

    خروجی: (mode, reason)
        mode = "auto"    → فقط-خواندنی و امن؛ خودکار اجرا می‌شود
        mode = "confirm" → نیاز به تأیید کاربر (مسیر همیشگی تعمیر)

    سه لایهٔ دفاع:
      ۱) بدون نشانهٔ خطر (اتصال/تغییرمسیر/مفسر/تخریب)
      ۲) تطبیق کامل با الگوهای فقط-خواندنی (نه فقط پیشوند!)
      ۳) ردِ command_guard.blocked (اگر گارد تخریب تشخیص داد، هرگز auto)
    """
    if not cmd or not isinstance(cmd, str):
        return "confirm", "دستور خالی است."
    norm = " " + re.sub(r"\s+", " ", cmd.strip().lower()) + " "
    for tok in _DANGER_TOKENS:
        if tok in norm:
            reason = ("دستور تغییردهنده/خطرناک یا دارای اتصالِ دستورات است — "
                      "برای اجرا باید تأیید کاربر را بگیرد.")
            return "confirm", reason
    first = norm.strip()
    if any(p.search(first) for p in READONLY_CLI_PATTERNS):
        # لایهٔ سوم: گارد اگر «blocked» بدهد هرگز خودکار اجرا نکن
        try:
            import command_guard
            g = command_guard.analyze(cmd)
            if g and g.get("risk") == "blocked":
                return "confirm", g.get("reason", "دستور توسط گارد امنیتی مسدود شد.")
        except Exception:
            pass
        return "auto", "دستور فقط-خواندنی است."
    return "confirm", ("دستور در فهرست فقط-خواندنی نیست — "
                       "اجرا فقط با تأیید کاربر ممکن است.")


def _run_cli(cmd, timeout=15):
    """اجرای امن دستور فقط-خواندنی — بدون shell، آرگومان‌به‌آرگومان."""
    try:
        tokens = shlex.split(cmd, posix=False)
    except ValueError as e:
        return f"[خطا در تجزیهٔ دستور: {e}]"
    if not tokens:
        return "[دستور خالی]"
    try:
        r = subprocess.run(
            tokens, capture_output=True, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (r.stdout or b"").decode("utf-8", errors="replace")
        err = (r.stderr or b"").decode("utf-8", errors="replace")
        text = (out or err or "(خروجی خالی)").strip()
    except Exception as e:
        text = f"[خطا در اجرا: {e}]"
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS] + "\n...[بریده شد]"
    return text


# ─────────────────────────── رجیستری ابزارها ───────────────────────────

def _t_query_system(args):
    key = (args or {}).get("query_key") or (args or {}).get("key") or ""
    key = str(key).strip()
    if not key:
        return {"success": False,
                "output": "پارامتر query_key الزامی است. کلیدها را با ابزار list_queries بگیر."}
    r = system_query.run_query(key)
    if not r.get("success"):
        return {"success": False, "output": r.get("error", "پرس‌وجو ناموفق بود.")}
    out = r.get("output") or "(خروجی خالی)"
    head = f"[{key}] {r.get('desc', '')}"
    text = head + "\n" + str(out)
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS] + "\n...[بریده شد]"
    return {"success": True, "output": text}


def _t_list_queries(args):
    items = system_query.list_queries()
    lines = [f"{q['key']} — {q['desc']}" for q in items]
    return {"success": True, "output": "کلیدهای پرس‌وجوی سیستم:\n" + "\n".join(lines)}


def _t_health_snapshot(args):
    import local_diagnosis
    try:
        res = local_diagnosis.diagnose(fast=True)
        out = local_diagnosis.format_for_ai(res)
    except Exception as e:
        return {"success": False, "output": f"[خطا در عکس وضعیت: {e}]"}
    if len(out) > MAX_OUTPUT_CHARS:
        out = out[:MAX_OUTPUT_CHARS] + "\n...[بریده شد]"
    return {"success": True, "output": out}


def _t_run_cli(args):
    cmd = str((args or {}).get("command") or "").strip()
    if not cmd:
        return {"success": False, "output": "پارامتر command الزامی است."}
    mode, reason = classify_cli_command(cmd)
    if mode != "auto":
        return {
            "success": False,
            "needs_approval": True,
            "output": (f"«{cmd}» {reason} "
                       "دستور را در پاسخ نهایی به کاربر پیشنهاد بده تا با "
                       "تأیید خودش اجرا شود."),
        }
    import os
    if os.name != "nt":
        return {"success": False,
                "output": "(اجرای CLI فقط روی ویندوز ممکن است — این محیط ویندوز نیست.)"}
    return {"success": True, "output": _run_cli(cmd)}


# ═════════════════ ابزار پیشنهاد تعمیر (بدون اجرا) ═════════════════
#
# مرز امنیتی: این ابزار «هیچ چیز اجرا نمی‌کند». مدل فقط کلیدهای
# مراحل تعمیر از رجیستری بستهٔ repair_runner.REPAIR_STEPS را می‌فرستد
# (نه دستور!)؛ بک‌اند هر کلید را به دستور/ریسک/مدیر-بودن همان رجیستری
# تبدیل می‌کند و کارت تأیید برای کاربر می‌سازد. اجرا فقط بعد از کلیک
# کاربر و از همان مسیر امن همیشگی (guard + job system) انجام می‌شود.
#
# سقف مراحل: ۸ — پیشنهاد غول‌پیکر که کاربر نمی‌خواند، پیشنهاد نیست.

_PROPOSAL_MAX_STEPS = 8
_PROPOSAL_REASON_MAX = 300


def _t_propose_repair(args):
    a = args or {}
    raw_steps = a.get("steps")
    if isinstance(raw_steps, str):
        keys = [k.strip().strip('`"\'') for k in re.split(r"[,،\n;\s]+", raw_steps)]
    elif isinstance(raw_steps, list):
        keys = [str(k).strip() for k in raw_steps]
    else:
        keys = []

    import repair_runner
    valid = [k for k in keys if k in repair_runner.REPAIR_STEPS]
    invalid = [k for k in keys if k and k not in repair_runner.REPAIR_STEPS]

    if not valid:
        known = "، ".join(repair_runner.REPAIR_STEPS.keys())
        return {"success": False,
                "output": (f"هیچ مرحلهٔ معتبری در steps نبود"
                           + (f" (ناشناخته: {invalid})" if invalid else "")
                           + f". مراحل مجاز: {known} — دوباره فراخوانی کن.")}

    valid = valid[:_PROPOSAL_MAX_STEPS]
    reason = str(a.get("reason") or a.get("why") or "").strip()
    if len(reason) > _PROPOSAL_REASON_MAX:
        reason = reason[:_PROPOSAL_REASON_MAX] + "…"

    steps_info = []
    for k in valid:
        st = dict(repair_runner.REPAIR_STEPS[k])
        # تحلیل گارد برای نمایش ریسک روی کارت (نه برای اجرا!)
        try:
            import command_guard
            g = command_guard.analyze(st.get("cmd", ""))
            guard = {"risk": g.get("risk"), "reason": g.get("reason"),
                     "needs_admin": bool(g.get("needs_admin"))}
        except Exception:
            guard = {"risk": None, "reason": "", "needs_admin": bool(st.get("admin"))}
        steps_info.append({
            "key": k,
            "title_fa": st.get("title_fa", k),
            "cmd": st.get("cmd", ""),
            "eta_min": st.get("eta_min"),
            "admin": bool(st.get("admin")),
            "needs_reboot": bool(st.get("needs_reboot")),
            "guard": guard,
        })

    proposal = {
        "steps": [si["key"] for si in steps_info],
        "steps_info": steps_info,
        "reason": reason,
    }
    titles = "، ".join(si["title_fa"] for si in steps_info)
    return {
        "success": True,
        # کلید proposal را بک‌اند جدا می‌کند و به UI می‌فرستد
        "proposal": proposal,
        "output": (f"پیشنهاد تعمیر ثبت شد ({len(valid)} مرحله: {titles}). "
                   "کارت تأیید همین حالا برای کاربر نمایش داده می‌شود؛ "
                   "در پاسخ نهایی توضیح بده چرا این مراحل و ترتیبشان. "
                   "اجرای دستورها فقط با تأیید کاربر انجام می‌شود."
                   + (f" (نامعتبر نادیده گرفته شد: {invalid})" if invalid else "")),
    }


# kind: "read" = همیشه خودکار · "cli" = فقط-خواندنیِ بررسی‌شده خودکار
# "propose" = چیزی اجرا نمی‌کند؛ فقط کارت تأیید می‌سازد
AGENT_TOOLS = {
    "query_system": {
        "desc": "اجرای یک پرس‌وجوی سیستم (رویدادها، فرآیندها، درایورها، ...) — کلید را از list_queries بگیر",
        "kind": "read",
        "params": {"query_key": "کلید پرس‌وجو (مثل top_cpu یا events_system)"},
        "handler": _t_query_system,
    },
    "list_queries": {
        "desc": "فهرست همهٔ کلیدهای پرس‌وجوی سیستم با توضیح",
        "kind": "read",
        "params": {},
        "handler": _t_list_queries,
    },
    "health_snapshot": {
        "desc": "عکس سریع سلامت سیستم: فضای دیسک C، رم، استارتاپ، درایورهای مشکل‌دار، ری‌استارت معلق",
        "kind": "read",
        "params": {},
        "handler": _t_health_snapshot,
    },
    "run_cli": {
        "desc": "اجرای دستور CLI فقط-خواندنی ویندوز (مثل ipconfig /all، ping 8.8.8.8، tasklist). دستورات تغییردهنده خودکار اجرا نمی‌شوند و باید به کاربر پیشنهاد شوند.",
        "kind": "cli",
        "params": {"command": "دستور کامل فقط-خواندنی"},
        "handler": _t_run_cli,
    },
    "propose_repair": {
        "desc": "پیشنهاد پلن تعمیر برای تأیید کاربر — هیچ چیز اجرا نمی‌کند. فقط کلیدهای مجاز: sfc، dism_check، dism_restore، flushdns، winsock، renew_ip، temp_clean، cleanmgr، chkdsk",
        "kind": "propose",
        "params": {
            "steps": "کلیدهای مراحل با کاما (مثل: temp_clean,flushdns)",
            "reason": "چرا این پلن — یک-دو جمله",
        },
        "handler": _t_propose_repair,
    },
}


def execute_tool(name, args):
    """
    اجرای یک ابزار با مرز امنیتی.
    هر ابزار فقط-خواندنی است یا CLIِ بررسی‌شده؛ تغییر وضعیت سیستم
    از این لایه غیرممکن است.
    """
    tool = AGENT_TOOLS.get(name)
    if not tool:
        return {"success": False,
                "output": f"ابزار «{name}» وجود ندارد. موجود: "
                          + "، ".join(AGENT_TOOLS.keys())}
    try:
        if isinstance(args, str):
            try:
                args = json.loads(args) if args.strip() else {}
            except ValueError:
                args = {}
        args = args if isinstance(args, dict) else {}
        return tool["handler"](args)
    except Exception as e:
        return {"success": False, "output": f"[خطای ابزار: {e}]"}


def openai_tools_schema():
    """اسکیمای استاندارد OpenAI (tools) برای فراخوانی بومی."""
    out = []
    for name, t in AGENT_TOOLS.items():
        props = {k: {"type": "string", "description": d}
                 for k, d in (t.get("params") or {}).items()}
        out.append({
            "type": "function",
            "function": {
                "name": name,
                "description": t["desc"],
                "parameters": {
                    "type": "object",
                    "properties": props,
                    "required": list(props.keys()) if props else [],
                },
            },
        })
    return out


# ─────────────────────────── پروتکل متنی ───────────────────────────

TOOL_MARKER_RE = re.compile(
    r"\[\s*TOOL\s*:\s*([a-zA-Z_][\w]*)\s*(\{[^{}]*\}|[\w=\s,.\-/:\"']+?)?\s*\]",
    re.I)


def _parse_args(raw):
    """آرگومان متن نشانگر: JSON یا زوج‌های key=value."""
    raw = (raw or "").strip()
    if not raw:
        return {}
    try:
        v = json.loads(raw)
        return v if isinstance(v, dict) else {}
    except ValueError:
        pass
    args = {}
    for part in re.split(r"[,\n]+", raw):
        if "=" in part:
            k, _, v = part.partition("=")
            k = k.strip().strip('`"\'')
            v = v.strip().strip('`"\'')
            if k:
                args[k] = v
    return args


def extract_tool_calls(text):
    """
    فراخوانی‌های متنی از متن پاسخ: خروجی [(نام, args), ...]
    """
    out = []
    for m in TOOL_MARKER_RE.finditer(text or ""):
        name = m.group(1)
        if name in AGENT_TOOLS:
            out.append((name, _parse_args(m.group(2))))
    return out


def strip_tool_markers(text):
    """حذف نشانگرهای [TOOL: ...] از متنِ نمایش‌داده‌شده به کاربر."""
    return TOOL_MARKER_RE.sub("", text or "").strip()


def parse_native_tool_calls(message):
    """
    فراخوانی‌های بومی (function calling) از پیام مدل.

    message: dict همان message در choices[0] — شاید «tool_calls» داشته
    باشد (پاسخ غیراستریم) یا قطعات جمع‌شده (استریم).

    خروجی: [(نام, args_dict, tool_call_id), ...]
    """
    calls = []
    for tc in (message or {}).get("tool_calls") or []:
        try:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
            except ValueError:
                args = _parse_args(raw_args if isinstance(raw_args, str) else "")
            calls.append((fn.get("name") or "", args if isinstance(args, dict) else {},
                          tc.get("id") or ""))
        except Exception:
            continue
    return [c for c in calls if c[0] in AGENT_TOOLS]


def assemble_stream_tool_calls(fragments):
    """
    سرهم‌بندی قطعات استریمی tool_calls (index → نام/آرگومان).

    fragments: هر تکهٔ delta.tool_calls که در استریم دیدیم.
    خروجی: dict آمادهٔ message برای parse_native_tool_calls
    """
    acc = {}
    for tc in fragments or []:
        try:
            idx = tc.get("index", 0)
            slot = acc.setdefault(idx, {"id": "", "name": "", "arguments": ""})
            if tc.get("id"):
                slot["id"] = tc["id"]
            fn = tc.get("function") or {}
            if fn.get("name"):
                slot["name"] = fn["name"]
            slot["arguments"] += fn.get("arguments") or ""
        except Exception:
            continue
    return {"tool_calls": [
        {"id": s["id"], "type": "function",
         "function": {"name": s["name"], "arguments": s["arguments"]}}
        for _, s in sorted(acc.items())
    ]}


# ─────────────────────────── قواعد پرامپت ───────────────────────────

def _compact_key_list():
    items = system_query.list_queries()
    return "\n".join(f"  {q['key']} — {q['desc']}" for q in items)


AGENT_RULES = (
    "\n\n=== ابزارهای دسترسی مستقیم به سیستم ===\n"
    "به‌جای حدس زدن، دادهٔ واقعی بخواه. دو راه داری:\n"
    "۱) اگر فراخوانی ابزار (function calling) در دسترس است، ابزار را صدا بزن.\n"
    "۲) وگرنه این خط را در پاسخ بنویس و ادامه نده:\n"
    "   [TOOL: نام_ابزار {\"پارامتر\": \"مقدار\"}]\n"
    "   (مثال: [TOOL: query_system {\"query_key\": \"top_cpu\"}])\n"
    "سیستم ابزار را اجرا و نتیجه را برایت می‌فرستد؛ سپس تحلیل را ادامه بده.\n"
    "حداکثر " + str(AGENT_MAX_ROUNDS) + " فراخوانی در هر پیام. وقتی داده کافی است، "
    "پاسخ نهایی بده و نشانگر [TOOL:...] در پاسخ نهایی نگذار.\n"
    "ابزارها:\n"
    "  query_system — {\"query_key\": \"...\"} یکی از پرس‌وجوهای زیر\n"
    "  list_queries — فهرست پرس‌وجوها\n"
    "  health_snapshot — عکس سریع سلامت (دیسک/رم/استارتاپ/درایور)\n"
    "  run_cli — {\"command\": \"...\"} دستور فقط-خواندنی ویندوز؛ دستورات\n"
    "            تغییردهنده خودکار اجرا نمی‌شوند — آن‌ها را در قالب دستورِ\n"
    "            تعمیر به کاربر پیشنهاد بده (اجرا با تأیید اوست).\n"
    "  propose_repair — {\"steps\": \"temp_clean,flushdns\", \"reason\": \"...\"}\n"
    "            پلن تعمیر را برای تأیید کاربر ثبت می‌کند (کارت تأیید در\n"
    "            چت باز می‌شود)؛ چیزی اجرا نمی‌کند. بعد از تشخیص، پلنِ\n"
    "            دقیق را با همین ابزار پیشنهاد بده و در متن توضیح بده.\n"
    "کلیدهای query_system:\n" + _compact_key_list()
)
