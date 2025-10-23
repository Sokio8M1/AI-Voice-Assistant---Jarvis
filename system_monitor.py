"""
System Monitor module for Jarvis Assistant (laptop-friendly).

This file provides focused, spoken system status in the format requested:
- Operating System : <name> <version>
- CPU usage and loads (warnings if above threshold)
- Battery Level (warning if on battery and below threshold)
- Network usage (instantaneous delta)
- Memory and Disk Status (partition + available space)
- Uptime
- Temperature status and warnings for high temps

Functions:
- gather_system_status() -> dict (same as before, comprehensive)
- format_brief_report(status) -> str (human readable single-block report)
- find_concerns(status, thresholds) -> list[str] (concise concerns/warnings)
- report_detailed_status(speak_func, thresholds=None, network_sample_seconds=1)
    -> Collects a short sample for network usage, builds the report and uses
       speak_func(...) to speak each line. Also returns (status_dict).
"""

from typing import Dict, Any, List, Optional
import time
import platform
import psutil
import os
from datetime import datetime

# Optional GPU support handled gracefully
try:
    import pynvml
    PYNVML_AVAILABLE = True
    pynvml.nvmlInit()
except Exception:
    PYNVML_AVAILABLE = False

# Default thresholds
THRESHOLDS = {
    "cpu_percent_high": 80,        # CPU usage percent -> warning
    "mem_percent_high": 85,        # Memory percent -> warning
    "disk_percent_high": 90,       # Disk used percent -> warning
    "battery_low_percent": 30,     # Battery percent -> warning when not plugged
    "temp_high_c": 85,             # Temp in Celsius -> warning
    "gpu_percent_high": 85,        # GPU usage percent -> warning
}

def _bytes_to_human(n: Optional[int]) -> str:
    if n is None:
        return "N/A"
    symbols = ('B', 'KB', 'MB', 'GB', 'TB')
    i = 0
    value = float(n)
    while value >= 1024 and i < len(symbols) - 1:
        value /= 1024.0
        i += 1
    return f"{value:.1f} {symbols[i]}"

def _secs_to_human(seconds: int) -> str:
    if seconds < 0:
        return "N/A"
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    d, h = divmod(h, 24)
    parts = []
    if d:
        parts.append(f"{d}d")
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    parts.append(f"{s}s")
    return " ".join(parts)

def get_os_info() -> Dict[str,str]:
    try:
        name = platform.system()
        release = platform.release()
        version = platform.version()
        # nicer version string
        return {"name": name, "release": release, "version": version}
    except Exception:
        return {}

def get_cpu_status() -> Dict[str, Any]:
    try:
        cpu_pct = psutil.cpu_percent(interval=0.5)
        # load average on unix
        try:
            loads = os.getloadavg()  # (1,5,15) only on Unix
            loads = {"1min": loads[0], "5min": loads[1], "15min": loads[2]}
        except Exception:
            loads = {}
        return {"percent": cpu_pct, "loads": loads}
    except Exception:
        return {}

def get_memory_status() -> Dict[str, Any]:
    try:
        vm = psutil.virtual_memory()
        return {"total": vm.total, "available": vm.available, "used": vm.used, "percent": vm.percent}
    except Exception:
        return {}

def get_disk_status() -> Dict[str, Any]:
    out = {"partitions": []}
    try:
        for p in psutil.disk_partitions(all=False):
            try:
                du = psutil.disk_usage(p.mountpoint)
                out["partitions"].append({
                    "device": p.device,
                    "mountpoint": p.mountpoint,
                    "fstype": p.fstype,
                    "total": du.total,
                    "free": du.free,
                    "used": du.used,
                    "percent": du.percent
                })
            except PermissionError:
                continue
    except Exception:
        pass
    return out

def get_battery_status() -> Dict[str, Any]:
    try:
        batt = psutil.sensors_battery()
        if not batt:
            return {}
        return {"percent": batt.percent, "secsleft": batt.secsleft, "plugged": batt.power_plugged}
    except Exception:
        return {}

def get_temperature_status() -> Dict[str, Any]:
    try:
        temps = psutil.sensors_temperatures()
        if not temps:
            return {}
        results = {}
        for k, entries in temps.items():
            results[k] = []
            for e in entries:
                results[k].append({
                    "label": e.label or k,
                    "current": getattr(e, "current", None),
                    "high": getattr(e, "high", None),
                    "critical": getattr(e, "critical", None)
                })
        return results
    except Exception:
        return {}

def get_gpu_status() -> Dict[str, Any]:
    if not PYNVML_AVAILABLE:
        return {}
    try:
        gpus = []
        count = pynvml.nvmlDeviceGetCount()
        for i in range(count):
            h = pynvml.nvmlDeviceGetHandleByIndex(i)
            mem = pynvml.nvmlDeviceGetMemoryInfo(h)
            util = pynvml.nvmlDeviceGetUtilizationRates(h)
            try:
                temp = pynvml.nvmlDeviceGetTemperature(h, pynvml.NVML_TEMPERATURE_GPU)
            except Exception:
                temp = None
            name = pynvml.nvmlDeviceGetName(h)
            if isinstance(name, bytes):
                name = name.decode(errors="ignore")
            gpus.append({
                "index": i,
                "name": name,
                "mem_total": mem.total,
                "mem_used": mem.used,
                "util_gpu": util.gpu,
                "util_mem": util.memory,
                "temp": temp
            })
        return {"gpus": gpus}
    except Exception:
        return {}

def get_network_snapshot() -> Dict[str, Any]:
    """Return overall network bytes sent/recv at the instant."""
    try:
        io = psutil.net_io_counters(pernic=False)
        return {"bytes_sent": io.bytes_sent, "bytes_recv": io.bytes_recv}
    except Exception:
        return {}

def get_uptime() -> Dict[str, Any]:
    try:
        boot = psutil.boot_time()
        uptime_seconds = int(time.time() - boot)
        return {"boot_time": boot, "uptime_seconds": uptime_seconds}
    except Exception:
        return {}

def gather_system_status() -> Dict[str, Any]:
    """Lightweight gathering suitable for speaking."""
    status = {}
    status["os"] = get_os_info()
    status["cpu"] = get_cpu_status()
    status["memory"] = get_memory_status()
    status["disk"] = get_disk_status()
    status["battery"] = get_battery_status()
    status["temps"] = get_temperature_status()
    status["gpu"] = get_gpu_status()
    status["uptime"] = get_uptime()
    # network left to sampling by report function because we need delta
    return status

def find_concerns(status: Dict[str, Any], thresholds: Dict[str,int]=THRESHOLDS) -> List[str]:
    concerns = []
    cpu = status.get("cpu", {})
    cpu_pct = cpu.get("percent")
    if cpu_pct is not None and cpu_pct >= thresholds["cpu_percent_high"]:
        concerns.append(f"High CPU usage: {cpu_pct:.0f}%")

    mem = status.get("memory", {})
    mem_pct = mem.get("percent")
    if mem_pct is not None and mem_pct >= thresholds["mem_percent_high"]:
        concerns.append(f"High memory usage: {mem_pct:.0f}%")

    disk = status.get("disk", {})
    for p in disk.get("partitions", []):
        pct = p.get("percent")
        if pct is not None and pct >= thresholds["disk_percent_high"]:
            concerns.append(f"Low disk space on {p.get('mountpoint') or p.get('device')}: {pct:.0f}% used")

    batt = status.get("battery")
    if batt:
        pct = batt.get("percent")
        plugged = batt.get("plugged")
        if pct is not None and not plugged and pct <= thresholds["battery_low_percent"]:
            concerns.append(f"Low battery: {pct:.0f}% (not plugged)")

    temps = status.get("temps", {})
    for sensor, entries in temps.items():
        for e in entries:
            cur = e.get("current")
            if cur is not None and cur >= thresholds["temp_high_c"]:
                concerns.append(f"High temperature at {e.get('label')}: {cur:.0f}°C")

    gpu = status.get("gpu", {})
    for g in gpu.get("gpus", []) if gpu else []:
        util = g.get("util_gpu")
        if util is not None and util >= thresholds["gpu_percent_high"]:
            concerns.append(f"High GPU utilization: {util:.0f}% on {g.get('name')}")

    return concerns

def format_brief_report(status: Dict[str, Any], net_rate: Optional[Dict[str,Any]]=None) -> str:
    """Compose the spoken report in the requested format (as one multiline string)."""
    lines = []
    osinfo = status.get("os", {})
    os_line = "Operating System: "
    if osinfo:
        name = osinfo.get("name", "Unknown")
        rel = osinfo.get("release") or osinfo.get("version") or ""
        os_line += f"{name} {rel}".strip()
    else:
        os_line += "Unknown"
    lines.append(os_line)

    # CPU
    cpu = status.get("cpu", {})
    cpu_pct = cpu.get("percent")
    loads = cpu.get("loads", {})
    cpu_line = "CPU Usage: "
    if cpu_pct is not None:
        cpu_line += f"{cpu_pct:.0f}%"
    else:
        cpu_line += "N/A"
    if loads:
        # include 1min load if present
        load_1 = loads.get("1min")
        if load_1 is not None:
            cpu_line += f" ; Load(1m): {load_1:.2f}"
    lines.append(cpu_line)

    # Battery
    batt = status.get("battery", {})
    if batt:
        pct = batt.get("percent")
        plugged = batt.get("plugged")
        batt_line = "Battery Level: "
        if pct is not None:
            batt_line += f"{pct:.0f}%"
            if plugged:
                batt_line += " (plugged in)"
            else:
                batt_line += " (on battery)"
        else:
            batt_line += "N/A"
        lines.append(batt_line)
    else:
        lines.append("Battery Level: N/A")

    # Network (use net_rate if provided)
    if net_rate:
        sent_h = _bytes_to_human(net_rate.get("sent_per_sec"))
        recv_h = _bytes_to_human(net_rate.get("recv_per_sec"))
        lines.append(f"Network Usage: upload {sent_h}/s, download {recv_h}/s")
    else:
        lines.append("Network Usage: N/A")

    # Memory and Disk
    mem = status.get("memory", {})
    if mem:
        lines.append(f"Memory: {mem.get('percent', 'N/A'):.0f}% used ({_bytes_to_human(mem.get('available'))} available)")
    else:
        lines.append("Memory: N/A")

    disk = status.get("disk", {})
    parts = disk.get("partitions", [])
    if parts:
        d_lines = []
        for p in parts:
            try:
                free = _bytes_to_human(p.get("free"))
                mount = p.get("mountpoint") or p.get("device")
                d_lines.append(f"{mount}: {p.get('percent',0):.0f}% used, {free} free")
            except Exception:
                continue
        lines.append("Disk: " + " ; ".join(d_lines))
    else:
        lines.append("Disk: N/A")

    # Uptime
    up = status.get("uptime", {})
    if up:
        uptime_str = _secs_to_human(up.get("uptime_seconds", 0))
        lines.append(f"Uptime: {uptime_str}")
    else:
        lines.append("Uptime: N/A")

    # Temperatures
    temps = status.get("temps", {})
    if temps:
        temp_entries = []
        for sensor, entries in temps.items():
            for e in entries:
                cur = e.get("current")
                if cur is not None:
                    label = e.get("label") or sensor
                    temp_entries.append(f"{label}: {cur:.0f}°C")
        if temp_entries:
            lines.append("Temperatures: " + " ; ".join(temp_entries))
        else:
            lines.append("Temperatures: N/A")
    else:
        lines.append("Temperatures: N/A")

    return "\n".join(lines)

def _sample_network_rate(sample_seconds:int=1) -> Optional[Dict[str,float]]:
    """
    Sample net_io_counters for sample_seconds and return bytes/sec for sent/recv.
    """
    try:
        a = psutil.net_io_counters(pernic=False)
        t0_sent, t0_recv = a.bytes_sent, a.bytes_recv
        time.sleep(sample_seconds)
        b = psutil.net_io_counters(pernic=False)
        t1_sent, t1_recv = b.bytes_sent, b.bytes_recv
        sent_per_sec = max(0, (t1_sent - t0_sent) / sample_seconds)
        recv_per_sec = max(0, (t1_recv - t0_recv) / sample_seconds)
        return {"sent_per_sec": int(sent_per_sec), "recv_per_sec": int(recv_per_sec)}
    except Exception:
        return None

def report_detailed_status(speak_func, thresholds: Optional[Dict[str,int]] = None, network_sample_seconds:int = 1) -> Dict[str,Any]:
    """
    Collects metrics, composes the requested formatted report, speaks it via speak_func,
    and then raises spoken concerns (if any). Returns the status dict with added keys:
      - 'net_rate' : sampled network rate
      - 'summary'  : the formatted string
      - 'concerns' : list of detected concerns
    speak_func: callable(str)
    """
    if thresholds is None:
        thresholds = THRESHOLDS

    # Gather basic status
    status = gather_system_status()

    # Sample network quickly
    net_rate = _sample_network_rate(network_sample_seconds)

    # Format report
    summary = format_brief_report(status, net_rate=net_rate)

    # Detect concerns
    concerns = find_concerns(status, thresholds)

    # Speak the report in clear lines (speak once per line to keep TTS understandable)
    try:
        # opening line
        speak_func("System status report as requested, Sir.")
        # Speak each line separately
        for line in summary.split("\n"):
            speak_func(line)
        # If any concerns, speak them
        if concerns:
            speak_func("Attention, Sir!. I have some concerns regarding your system")
            for c in concerns:
                speak_func(c)
        else:
            speak_func("No concerns, Sir. System is operating within acceptable parameters.")
    except Exception as e:
        # If speak fails, fallback to printing
        print("Speak failed:", e)
        print("SUMMARY:")
        print(summary)
        if concerns:
            print("CONCERNS:")
            for c in concerns:
                print("-", c)

    # Attach extras and return
    status["net_rate"] = net_rate
    status["summary"] = summary
    status["concerns"] = concerns
    return status

# Expose a convenience alias used by earlier guidance
def report_to_jarvis(speak_func, thresholds: Optional[Dict[str,int]] = None):
    return report_detailed_status(speak_func, thresholds=thresholds)

# Quick test when executed directly
if __name__ == "__main__":
    def _s(t): print("JARVIS WOULD SAY:", t)
    st = report_detailed_status(_s, network_sample_seconds=1)
    import pprint
    pprint.pprint(st)