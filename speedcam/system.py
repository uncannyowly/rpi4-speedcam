"""Pi health readings: temperature, power alarms, CPU clock, memory, disk, Wi-Fi, timezone.

A Pi 4 can't measure its input voltage; its firmware only raises an under-voltage
alarm (get_throttled bit 0 now, bit 16 since boot), which is what "power" reports.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from zoneinfo import available_timezones

THROTTLE_NAMES = ["under-voltage", "arm frequency capped", "throttled", "soft temperature limit"]
WARM_C, HOT_C = 70.0, 80.0  # the Pi 4 starts slowing itself down at 80 C


def parse_throttled(text: str) -> dict:
	try:
		value = int(text.strip().split("=", 1)[1], 16)
	except (IndexError, ValueError):
		return {"raw": None, "now": [], "since_boot": []}
	return {
		"raw": hex(value),
		"now": [n for i, n in enumerate(THROTTLE_NAMES) if value >> i & 1],
		"since_boot": [n for i, n in enumerate(THROTTLE_NAMES) if value >> (16 + i) & 1],
	}


def parse_value(text: str):
	m = re.search(r"=\s*([0-9]+(?:\.[0-9]+)?)", text or "")
	if not m:
		return None
	return float(m.group(1)) if "." in m.group(1) else int(m.group(1))


def _vcgencmd(*args: str) -> str:
	try:
		return subprocess.run(["vcgencmd", *args], capture_output=True, text=True, timeout=2).stdout
	except (OSError, subprocess.TimeoutExpired):
		return ""


def _read(path) -> str | None:
	try:
		return Path(path).read_text()
	except OSError:
		return None


def read_temp_c(path="/sys/class/thermal/thermal_zone0/temp") -> float | None:
	text = _read(path)
	try:
		return round(int(text) / 1000, 1)
	except (TypeError, ValueError):
		return None


def read_wifi(path="/proc/net/wireless") -> dict | None:
	text = _read(path)
	for line in (text or "").splitlines()[2:]:
		parts = line.split()
		try:
			return {"iface": parts[0].rstrip(":"), "quality": int(float(parts[2])), "signal_dbm": int(float(parts[3]))}
		except (IndexError, ValueError):
			continue
	return None


def read_timezone(path="/etc/timezone", localtime_path="/etc/localtime") -> str | None:
	"""The zone the system runs on. timedatectl moves the /etc/localtime link and can
	leave /etc/timezone stale, so the link wins."""
	target = os.path.realpath(localtime_path)
	if "zoneinfo/" in target and os.path.exists(target):
		return target.split("zoneinfo/", 1)[1]
	text = _read(path)
	return text.strip() if text and text.strip() else None


def timezones() -> list[str]:
	return sorted(z for z in available_timezones() if not z.startswith(("posix/", "right/")))


def _meminfo() -> dict:
	out = {}
	for line in (_read("/proc/meminfo") or "").splitlines():
		key, _, rest = line.partition(":")
		if key in ("MemTotal", "MemAvailable"):
			out[key] = int(rest.split()[0]) // 1024  # MB
	return out


def health(vcgencmd=_vcgencmd, temp_path="/sys/class/thermal/thermal_zone0/temp",
		tz_path="/etc/timezone", wifi_path="/proc/net/wireless", localtime_path="/etc/localtime") -> dict:
	thr = parse_throttled(vcgencmd("get_throttled"))
	temp = read_temp_c(temp_path)
	clock = parse_value(vcgencmd("measure_clock", "arm"))
	volts = parse_value(vcgencmd("measure_volts", "core"))
	if "under-voltage" in thr["now"]:
		power = "under-voltage now"
	elif "under-voltage" in thr["since_boot"]:
		power = "under-voltage since boot"
	else:
		power = "ok"
	hot = temp is not None and temp >= HOT_C
	warm = temp is not None and temp >= WARM_C
	status = "problem" if thr["now"] or hot else "warning" if thr["since_boot"] or warm else "ok"
	uptime = _read("/proc/uptime")
	mem = _meminfo()
	disk = shutil.disk_usage("/")
	return {
		"status": status,
		"power": power,
		"throttle": thr,
		"temp_c": temp,
		"arm_mhz": round(clock / 1e6) if clock else None,
		"core_volts": volts,
		"uptime_s": int(float(uptime.split()[0])) if uptime else None,
		"load": [round(x, 2) for x in os.getloadavg()],
		"mem_available_mb": mem.get("MemAvailable"),
		"mem_total_mb": mem.get("MemTotal"),
		"disk_free_gb": round(disk.free / 1e9, 1),
		"disk_total_gb": round(disk.total / 1e9, 1),
		"wifi": read_wifi(wifi_path),
		"timezone": read_timezone(tz_path, localtime_path),
		"checked": time.time(),
	}
