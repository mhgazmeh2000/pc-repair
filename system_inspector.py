# -*- coding: utf-8 -*-
"""
System Inspector Module for PC Repair Toolbox Pro
Gathers Windows system diagnostics, disk space, event logs (Critical/Error), network, and health status.

بهینه‌سازی کش (۲۰۲۶-۱۲):

  هر پیام چتِ AI این ماژول را صدا می‌زد و هر بار ~۱۰ فرایند spawn می‌شد
  (۲×wevtutil + ipconfig + PowerShell نام CPU + ...) یعنی ۳ تا ۸ ثانیه
  تأخیر قبل از رسیدن پیام به مدل، تکرارشونده با هر پیام.

  طراحی دومرحله‌ای:
    • بلوک ایستا (نام CPU، نسخهٔ ویندوز، معماری، ...) — TTL ۱۲ ساعت.
      نام CPU هرگز عملاً عوض نمی‌شود؛ PowerShell فقط یک‌بار در عمر
      برنامه صدا می‌خورد. اگر هم شکست بخورد، ۵ دقیقه بعد دوباره
      امتحان می‌شود (TTL خطای کوتاه).
    • بلوک پویا (RAM، دیسک، شبکه، رویدادها، Temp) — TTL ۳۰ ثانیه.
      دو پیام پشت‌سرهم به جای جمع‌آوری دوباره، از کش می‌خوانند.
    • سرور چندنخی (ThreadingTCPServer) است → قفل double-checked تا
      دو درخواست همزمان، دو بار جمع‌آوری نکنند (thundering herd).
    • پیمایش Temp سقفِ فایل/زمان دارد (max_files/max_seconds) تا
      پوشهٔ Tempِ شلوغ، خودش عامل کندی تشخیص نشود.
    • refresh=True برای اسکن دستی کاربر (/api/diagnose) جمع‌آوری
      اجباری می‌کند — کش هرگز صحت اسکن صریح را قربانی سرعت نمی‌کند.
"""

import os
import sys
import platform
import subprocess
import json
import time
import threading
import copy

# ─────────────────────────── زیرساخت کش ───────────────────────────

_LOCK = threading.Lock()
_STATIC_CACHE = {"data": None, "expires": 0.0}
_DYN_CACHE = {"data": None, "expires": 0.0}
_STATIC_TTL = 12 * 3600      # فیلدهای ایستا: ۱۲ ساعت
_STATIC_FAIL_TTL = 300       # اگر PowerShell نام CPU شکست خورد: ۵ دقیقه
_DYN_TTL = 30                # دادهٔ پویا: ۳۰ ثانیه
_COLLECTS = 0                # شمارندهٔ جمع‌آوری واقعی بلوک پویا (تست/پایش)


def clear_cache():
    """خالی‌کردن کش — برای تست‌ها و اسکن دستی."""
    with _LOCK:
        _STATIC_CACHE.update(data=None, expires=0.0)
        _DYN_CACHE.update(data=None, expires=0.0)


def get_windows_event_errors():
    events = []
    if os.name == 'nt':
        # Query recent Critical (1) and Error (2) events from System log
        try:
            cmd_sys = 'wevtutil qe System /q:"*[System[(Level=1 or Level=2)]]" /f:text /c:5'
            res = subprocess.run(cmd_sys, capture_output=True, text=True, shell=True, timeout=5)
            if res.stdout and len(res.stdout.strip()) > 0:
                lines = [l.strip() for l in res.stdout.split("\n") if l.strip()]
                events.append({
                    "log_name": "System",
                    "event_count": len(lines) // 5 or 1,
                    "details": " ".join(lines[:12])
                })
        except Exception as e:
            events.append({"log_name": "System", "error": str(e)})

        # Query recent Critical (1) and Error (2) events from Application log
        try:
            cmd_app = 'wevtutil qe Application /q:"*[System[(Level=1 or Level=2)]]" /f:text /c:5'
            res = subprocess.run(cmd_app, capture_output=True, text=True, shell=True, timeout=5)
            if res.stdout and len(res.stdout.strip()) > 0:
                lines = [l.strip() for l in res.stdout.split("\n") if l.strip()]
                events.append({
                    "log_name": "Application",
                    "event_count": len(lines) // 5 or 1,
                    "details": " ".join(lines[:12])
                })
        except Exception as e:
            events.append({"log_name": "Application", "error": str(e)})

    return events


def _scan_temp(temp_dir, max_files=3000, max_seconds=4.0):
    """
    اندازه‌گیری پوشهٔ Temp با بودجهٔ مشخص.

    چرا؟ os.walk بدون سقف روی Temp شلوغ خودش چند ثانیه (یا بیشتر) طول
    می‌کشد — یعنی «تشخیصِ کندی» عاملِ کندی می‌شود. با سقف فایل و زمان،
    حداکثر این‌قدر هزینه می‌دهیم؛ نتیجهٔ جزیی هم برای تشخیص «Temp متورم»
    کاملاً کافی است.

    خروجی: (تعداد فایل، مجموع بایت، آیا شمارش بریده شد)
    """
    count, size, truncated = 0, 0, False
    deadline = time.monotonic() + max_seconds
    for root, dirs, files in os.walk(temp_dir):
        for f in files:
            count += 1
            try:
                size += os.path.getsize(os.path.join(root, f))
            except Exception:
                pass
            if count >= max_files or time.monotonic() > deadline:
                truncated = True
                return count, size, truncated
    return count, size, truncated


def _collect_static():
    """
    فیلدهای تقریباً ثابت سیستم — فقط با TTL طولانی جمع می‌شوند.

    نام CPU: platform.processor() روی ویندوز معمولاً خالی است، لذا از
    CIM می‌پرسیم — این PowerShell در طراحی قبلی «هر پیام» اجرا می‌شد؛
    حالا عملاً یک‌بار در عمر برنامه.
    """
    data = {
        "os": platform.system(),
        "os_release": platform.release(),
        "os_version": platform.version(),
        "architecture": platform.machine(),
        "hostname": platform.node(),
        "python_version": platform.python_version(),
    }
    failed = False
    # CPU and memory — these fields power the System Center UI as well as AI context.
    # platform.processor() is often empty on Windows, therefore query CIM as fallback.
    try:
        cpu_name = platform.processor().strip()
        if os.name == 'nt' and not cpu_name:
            r = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)"],
                capture_output=True, text=True, timeout=6,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            cpu_name = (r.stdout or "").strip()
        data["cpu"] = {"name": cpu_name or "نامشخص"}
    except Exception as e:
        data["cpu"] = {"error": str(e)}
        failed = True
    data["_failed"] = failed
    return data


def _collect_dynamic():
    """
    دادهٔ پویا — با TTL کوتاه (۳۰ ثانیه) کش می‌شود.
    ساختار خروجی دقیقاً همان طراحی قبلی است تا AI/UI تغییری نخورند.
    """
    info = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "disk_c": {},
        "memory": {},
        "network": {},
        "event_viewer_logs": get_windows_event_errors(),
        "health_issues": []
    }

    # RAM — ctypes بدون هیچ subprocess
    try:
        if os.name == 'nt':
            import ctypes
            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            mem = _MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                total = round(mem.ullTotalPhys / (1024 ** 3), 1)
                available = round(mem.ullAvailPhys / (1024 ** 3), 1)
                info["memory"] = {
                    "total_gb": total, "available_gb": available,
                    "percent_used": int(mem.dwMemoryLoad),
                }
    except Exception as e:
        info["memory"] = {"error": str(e)}

    # Disk Space C:\ — ctypes بدون subprocess
    try:
        if os.name == 'nt':
            import ctypes
            free_bytes = ctypes.c_ulonglong(0)
            total_bytes = ctypes.c_ulonglong(0)
            ctypes.windll.kernel32.GetDiskFreeSpaceExW(
                ctypes.c_wchar_p("C:\\"),
                None,
                ctypes.pointer(total_bytes),
                ctypes.pointer(free_bytes)
            )
            total_gb = round(total_bytes.value / (1024**3), 2)
            free_gb = round(free_bytes.value / (1024**3), 2)
            used_gb = round(total_gb - free_gb, 2)
            percent_used = round((used_gb / total_gb) * 100, 1) if total_gb > 0 else 0

            info["disk_c"] = {
                "total_gb": total_gb,
                "free_gb": free_gb,
                "used_gb": used_gb,
                "percent_used": percent_used
            }

            if percent_used > 85:
                info["health_issues"].append(f"کمبود فضای درایو C: {percent_used}% اشغال شده است ({free_gb} گیگابایت آزاد).")
    except Exception as e:
        info["disk_c"]["error"] = str(e)

    # Network Diagnostic
    try:
        if os.name == 'nt':
            res = subprocess.run("ipconfig /all", capture_output=True, text=True, shell=True, timeout=5)
            has_ip = "IPv4" in res.stdout or "IP Address" in res.stdout
            info["network"] = {
                "connected": has_ip,
                "details": "IP Address detected" if has_ip else "No active IPv4 address found"
            }
            if not has_ip:
                info["health_issues"].append("عدم شناسایی آدرس IP فعال در کارت شبکه.")
    except Exception as e:
        info["network"]["error"] = str(e)

    # Temp Files Scan — با بودجه (سقف فایل/زمان)
    try:
        temp_dir = os.environ.get("TEMP", "")
        if temp_dir and os.path.exists(temp_dir):
            temp_files_count, temp_size_bytes, truncated = _scan_temp(
                temp_dir, max_files=3000, max_seconds=4.0)
            temp_mb = round(temp_size_bytes / (1024**2), 1)
            info["temp_files"] = {
                "count": temp_files_count,
                "size_mb": temp_mb
            }
            if truncated:
                # به AI بگو شمارش کامل نیست تا «دادهٔ کم» را با «Temp کوچک» اشتباه نگیرد
                info["temp_files"]["truncated"] = True
            if temp_mb > 500:
                info["health_issues"].append(f"حجم زیاد فایل‌های موقت Temp: {temp_mb} مگابایت ({temp_files_count} فایل).")
    except Exception as e:
        info["temp_files_error"] = str(e)

    if info["event_viewer_logs"]:
        info["health_issues"].append(f"تعداد {len(info['event_viewer_logs'])} گزارش خطای مهم در Event Viewer ویندوز ثبت شده است.")

    return info


def get_system_diagnostics(refresh=False):
    """
    عکسِ کامل سیستم — با کش دومرحله‌ای.

    refresh=True: جمع‌آوری اجباری بلوک پویا (اسکن دستی کاربر از
    /api/diagnose) — کش هرگز صحتِ اسکنِ صریح را قربانی سرعت نمی‌کند.

    خروجی: همان ساختار همیشه (فیلدها + event_viewer_logs + ...)؛ فقط
    مصرفِ CPU/فرایند به‌شدت کم شده است. کپیِ عمیق برگردانده می‌شود تا
    مصرف‌کننده‌ها نتوانند کشِ مشترک را تغییر بدهند.
    """
    global _COLLECTS
    with _LOCK:
        now = time.time()
        # ── بلوک ایستا ──
        if _STATIC_CACHE["data"] is None or now >= _STATIC_CACHE["expires"]:
            st = _collect_static()
            ttl = _STATIC_FAIL_TTL if st.pop("_failed", False) else _STATIC_TTL
            _STATIC_CACHE["data"] = st
            _STATIC_CACHE["expires"] = now + ttl
        else:
            st = _STATIC_CACHE["data"]
        # ── بلوک پویا ──
        if (refresh or _DYN_CACHE["data"] is None
                or now >= _DYN_CACHE["expires"]):
            dyn = _collect_dynamic()
            _DYN_CACHE["data"] = dyn
            _DYN_CACHE["expires"] = time.time() + _DYN_TTL
            _COLLECTS += 1
        else:
            dyn = _DYN_CACHE["data"]

    info = {}
    info.update(st)
    info.update(copy.deepcopy(dyn))
    return info


if __name__ == "__main__":
    print(json.dumps(get_system_diagnostics(), ensure_ascii=False, indent=2))
