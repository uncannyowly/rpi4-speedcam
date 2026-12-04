"""python3 -m speedcam.migrate: bring the existing detection log up to date, once.

- Rows logged before the Pi's timezone switch were stamped in GMT; they move back 6 hours.
- Old snapshots have the box burned in (red); its position becomes the row's bbox.
- Weather comes from Home Assistant's history (it keeps about 10 days); time of day from
  the sun.

Run it with the camera stopped (it rewrites the log). It backs the log up first, only
writes when something changed, and is safe to run again.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np

from .config import Config, apply_update, load_config, save_config
from .store import COLUMNS
from .sun import daypart
from .weather import HomeAssistant, Reading, describe_error, load_secrets

STOP_FIRST = "Stop the speed camera first: sudo systemctl stop speedcam"
EDGE_FILL = 0.85  # share of a box edge that must be red
MIN_BOX = 12  # px; smaller red shapes are text (a hyphen, a period)


def fix_gmt_rows(rows: list[dict], offset=timedelta(hours=-6), jump=timedelta(hours=5)) -> int:
	"""Shift every row before the first backwards jump in time bigger than `jump`."""
	times = [datetime.fromisoformat(r["time"]) for r in rows]
	for i in range(1, len(times)):
		if times[i] < times[i - 1] - jump:
			for r, t in zip(rows[:i], times[:i]):
				r["time"] = (t + offset).isoformat(timespec="seconds")
			return i
	return 0


def find_red_box(img: np.ndarray) -> tuple[int, int, int, int] | None:
	"""Where the old overlay drew its red box (BGR 60, 60, 255), or None."""
	b, g, r = img[..., 0].astype(np.int16), img[..., 1].astype(np.int16), img[..., 2].astype(np.int16)
	mask = ((r >= 170) & (g <= 130) & (b <= 130)).astype(np.uint8)
	contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
	best = None
	for c in contours:
		x, y, w, h = cv2.boundingRect(c)
		if w < MIN_BOX or h < MIN_BOX:
			continue
		edges = (mask[y:y + 3, x:x + w], mask[y + h - 3:y + h, x:x + w], mask[y:y + h, x:x + 3], mask[y:y + h, x + w - 3:x + w])
		# an edge counts as drawn when most of its columns (or rows) have red somewhere in the 3-px band
		filled = [e.max(axis=0).mean() if i < 2 else e.max(axis=1).mean() for i, e in enumerate(edges)]
		if min(filled) < EDGE_FILL:
			continue
		if best is None or w * h > best[2] * best[3]:
			best = (x, y, w, h)
	return best


def fill_weather(rows: list[dict], history: list[Reading]) -> int:
	"""Blank rows take the weather in effect at their time (the latest reading at or before it)."""
	usable = [h for h in history if h.condition]
	times = [h.time for h in usable]
	n = 0
	for row in rows:
		if row.get("weather"):
			continue
		i = bisect.bisect_right(times, datetime.fromisoformat(row["time"])) - 1
		if i < 0:
			continue
		h = usable[i]
		row["weather"] = h.condition
		row["temp"] = "" if h.temp is None else f"{h.temp:g}"
		row["temp_unit"] = h.temp_unit if h.temp is not None else ""
		n += 1
	return n


def fill_daypart(rows: list[dict], lat: float, lon: float) -> int:
	n = 0
	for row in rows:
		if not row.get("daypart"):
			row["daypart"] = daypart(datetime.fromisoformat(row["time"]), lat, lon)
			n += 1
	return n


def _fill_boxes(rows: list[dict], data_dir: Path) -> int:
	n = 0
	for row in rows:
		if row.get("bbox") or not row.get("snapshot"):
			continue
		img = cv2.imread(str(data_dir / row["snapshot"]), cv2.IMREAD_COLOR)
		if img is None:
			continue
		box = find_red_box(img)
		if box is not None:
			row["bbox"] = " ".join(str(v) for v in box)
			n += 1
	return n


def migrate(data_dir: Path, cfg: Config, ha: HomeAssistant | None) -> dict:
	data_dir = Path(data_dir)
	csv_path = data_dir / "detections.csv"
	result = {"rows": 0, "gmt_fixed": 0, "boxes": 0, "weather": 0, "daypart": 0, "backup": None,
		"location": None, "weather_error": None}
	if not csv_path.exists():
		return result
	with open(csv_path, newline="", encoding="utf-8-sig") as f:
		reader = csv.DictReader(f)
		rows = [{c: row.get(c) or "" for c in COLUMNS} for row in reader]
		header = reader.fieldnames
	result["rows"] = len(rows)

	result["gmt_fixed"] = fix_gmt_rows(rows)
	result["boxes"] = _fill_boxes(rows, data_dir)

	s = cfg.settings
	lat, lon = s.lat, s.lon
	if (lat is None or lon is None) and ha is not None:
		try:
			lat, lon = ha.location()
			result["location"] = (lat, lon)
		except Exception as e:  # HA down: daypart waits for the next run
			result["weather_error"] = describe_error(e, ha.secret())
	blank = [datetime.fromisoformat(r["time"]) for r in rows if not r["weather"]]
	if ha is not None and blank:
		try:
			history = ha.history(s.weather_entity, min(blank), max(blank) + timedelta(minutes=1))
			result["weather"] = fill_weather(rows, history)
		except Exception as e:
			result["weather_error"] = describe_error(e, ha.secret())
	if lat is not None and lon is not None:
		result["daypart"] = fill_daypart(rows, lat, lon)

	changed = header != COLUMNS or any(result[k] for k in ("gmt_fixed", "boxes", "weather", "daypart"))
	if changed:
		backup = csv_path.with_name(f"detections.csv.bak-{datetime.now():%Y%m%d-%H%M%S}")
		shutil.copy2(csv_path, backup)
		tmp = csv_path.with_name(csv_path.name + ".tmp")
		with open(tmp, "w", newline="", encoding="utf-8") as f:
			w = csv.DictWriter(f, fieldnames=COLUMNS)
			w.writeheader()
			w.writerows(rows)
		os.replace(tmp, csv_path)
		result["backup"] = str(backup)
	return result


def _service_active() -> bool:
	try:
		return subprocess.run(["systemctl", "is-active", "--quiet", "speedcam"], timeout=10).returncode == 0
	except (OSError, subprocess.TimeoutExpired):
		return False


def main(argv=None, is_active=_service_active) -> int:
	home = Path.home() / "speedcam"
	ap = argparse.ArgumentParser(prog="speedcam.migrate", description="Bring the detection log up to date (run once, camera stopped).")
	ap.add_argument("--data", type=Path, default=home / "data")
	ap.add_argument("--config", type=Path, default=home / "config.json")
	ap.add_argument("--secrets", type=Path, default=home / "secrets.json")
	args = ap.parse_args(argv)
	if is_active():
		print(STOP_FIRST, file=sys.stderr)
		return 1
	try:
		cfg = load_config(args.config)
	except ValueError as e:
		print(e, file=sys.stderr)
		return 1
	secrets = load_secrets(args.secrets)
	ha = HomeAssistant(secrets["ha_url"], secrets["ha_token"]) if secrets.get("ha_url") and secrets.get("ha_token") else None
	result = migrate(args.data, cfg, ha)
	if result["location"] is not None:
		lat, lon = result["location"]
		save_config(apply_update(cfg, {"settings": {"lat": lat, "lon": lon}}), args.config)
	print(f"{result['rows']} rows: {result['gmt_fixed']} GMT times fixed, {result['boxes']} boxes recovered, "
		f"{result['weather']} given weather, {result['daypart']} given a time of day.")
	if result["location"] is not None:
		print("Saved the location from Home Assistant to the config.")
	if result["weather_error"]:
		print(f"Home Assistant: {result['weather_error']}", file=sys.stderr)
	print(f"Backup: {result['backup']}" if result["backup"] else "Nothing to change.")
	return 0


if __name__ == "__main__":
	sys.exit(main())
