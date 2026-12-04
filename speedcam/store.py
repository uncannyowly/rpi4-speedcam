"""Detection log (CSV) and snapshot files with a retention cap."""
from __future__ import annotations

import csv
import os
import shutil
import threading
from collections import deque
from datetime import datetime
from pathlib import Path

import cv2

from .geometry import MPS_TO

def system_boot_time(stat_path="/proc/stat") -> datetime:
	"""When the Pi booted (local time), from the kernel's btime; now if unreadable."""
	try:
		for line in Path(stat_path).read_text().splitlines():
			if line.startswith("btime "):
				return datetime.fromtimestamp(int(line.split()[1]))
	except (OSError, ValueError):
		pass
	return datetime.now()


COLUMNS = ["time", "speed", "unit", "speed_mps", "direction", "confidence", "frames", "snapshot", "speed_min", "speed_max",
	"weather", "temp", "temp_unit", "daypart", "bbox"]
CONTEXT = ("weather", "temp", "temp_unit", "daypart")  # filled by Runtime.pass_context
RECENT_MAX = 200


class DetectionStore:
	def __init__(self, data_dir: Path, keep: int = 5000, boot_time: datetime | None = None):
		self.data_dir = Path(data_dir)
		self.keep = keep
		self.boot_time = boot_time or system_boot_time()
		self.csv_path = self.data_dir / "detections.csv"
		(self.data_dir / "snaps").mkdir(parents=True, exist_ok=True)
		self._lock = threading.Lock()
		self._recent: deque[dict] = deque(maxlen=RECENT_MAX)
		self._reset_tallies()
		if self.csv_path.exists():
			with open(self.csv_path, newline="", encoding="utf-8") as f:
				reader = csv.DictReader(f)
				rows = [{c: row.get(c) or "" for c in COLUMNS} for row in reader]
				header = reader.fieldnames
			if header != COLUMNS:
				self._rewrite(rows)  # older log: add the new columns so appended rows line up
			for row in rows:
				self._recent.append(row)
				self._tally(row)
		self._snaps = sorted(p.relative_to(self.data_dir).as_posix() for p in (self.data_dir / "snaps").rglob("*.jpg"))

	def _rewrite(self, rows: list[dict]) -> None:
		tmp = self.csv_path.with_name(self.csv_path.name + ".tmp")
		with open(tmp, "w", newline="", encoding="utf-8") as f:
			w = csv.DictWriter(f, fieldnames=COLUMNS)
			w.writeheader()
			w.writerows(rows)
		os.replace(tmp, self.csv_path)

	def add(self, det, unit: str, context: dict | None = None) -> dict:
		"""Save the snapshot and append the CSV row. context: weather, temp, temp_unit, daypart."""
		context = context or {}
		t = det.time
		k = MPS_TO[unit]
		lo = det.speed.min_mps if det.speed.min_mps is not None else det.speed.mps
		hi = det.speed.max_mps if det.speed.max_mps is not None else det.speed.mps
		snap = f"snaps/{t:%Y-%m-%d}/{t:%H%M%S_%f}_{det.track_id}.jpg"
		row = {
			"time": t.isoformat(timespec="seconds"),
			"speed": f"{det.speed.mps * MPS_TO[unit]:.1f}",
			"unit": unit,
			"speed_mps": f"{det.speed.mps:.3f}",
			"direction": det.label,
			"confidence": "low" if det.speed.low_confidence else "ok",
			"frames": str(det.speed.frames),
			"snapshot": snap,
			"speed_min": f"{lo * k:.1f}",
			"speed_max": f"{hi * k:.1f}",
			**{key: str(context.get(key, "")) for key in CONTEXT},
			"bbox": " ".join(str(int(v)) for v in det.bbox),
		}
		with self._lock:
			path = self.data_dir / snap
			path.parent.mkdir(parents=True, exist_ok=True)
			cv2.imwrite(str(path), det.snapshot, [cv2.IMWRITE_JPEG_QUALITY, 85])
			new_file = not self.csv_path.exists()
			with open(self.csv_path, "a", newline="", encoding="utf-8") as f:
				w = csv.DictWriter(f, fieldnames=COLUMNS)
				if new_file:
					w.writeheader()
				w.writerow(row)
			self._recent.append(row)
			self._tally(row, lo, hi)
			self._snaps.append(snap)
			while len(self._snaps) > self.keep:
				old = self.data_dir / self._snaps.pop(0)
				old.unlink(missing_ok=True)
				if old.parent != self.data_dir / "snaps" and not any(old.parent.iterdir()):
					old.parent.rmdir()
		return row

	def clear(self) -> int:
		"""Delete the whole log and every snapshot. Returns how many detections were removed."""
		with self._lock:
			count = 0
			if self.csv_path.exists():
				with open(self.csv_path, newline="", encoding="utf-8") as f:
					count = sum(1 for _ in csv.DictReader(f))
				self.csv_path.unlink()
			snaps = self.data_dir / "snaps"
			shutil.rmtree(snaps, ignore_errors=True)
			snaps.mkdir(parents=True, exist_ok=True)
			self._recent.clear()
			self._snaps.clear()
			self._reset_tallies()
			return count

	def _reset_tallies(self) -> None:
		self._sum_mps, self._count = 0.0, 0  # confident passes only, for the signs
		self._min_mps = self._max_mps = None
		self._since_boot = 0  # every logged pass since the Pi booted

	def _tally(self, row: dict, lo: float | None = None, hi: float | None = None) -> None:
		"""lo/hi: exact per-pass min/peak in m/s when known; rows read back from the CSV
		carry them in the display unit at 0.1 resolution."""
		try:
			if datetime.fromisoformat(row["time"]) >= self.boot_time:
				self._since_boot += 1
		except (KeyError, ValueError):
			pass
		if row.get("confidence") != "ok":
			return
		try:
			mps = float(row["speed_mps"])
		except (KeyError, ValueError):
			return  # a damaged CSV line doesn't stop the camera
		k = MPS_TO.get(row.get("unit"), 0)
		if lo is None:
			lo = float(row["speed_min"]) / k if row.get("speed_min") and k else mps
		if hi is None:
			hi = float(row["speed_max"]) / k if row.get("speed_max") and k else mps
		self._sum_mps += mps
		self._count += 1
		self._min_mps = lo if self._min_mps is None else min(self._min_mps, lo)
		self._max_mps = hi if self._max_mps is None else max(self._max_mps, hi)

	def summary(self, now: datetime | None = None) -> dict:
		"""Average, slowest and top speed (m/s) over every confident pass in the log, plus
		how many vehicles were logged since the Pi booted."""
		r = lambda v: None if v is None else round(v, 3)
		with self._lock:
			return {
				"count": self._count,
				"avg_mps": r(self._sum_mps / self._count) if self._count else None,
				"min_mps": r(self._min_mps),
				"max_mps": r(self._max_mps),
				"since_boot": self._since_boot,
				"per_hour": self._per_hour(now or datetime.now()),
				"boot_time": self.boot_time.isoformat(timespec="seconds"),
			}

	def _per_hour(self, now: datetime) -> float | None:
		hours = (now - self.boot_time).total_seconds() / 3600
		return round(self._since_boot / hours, 1) if hours >= 0.1 else None  # too soon after boot to mean much

	def recent(self, n: int = 20) -> list[dict]:
		with self._lock:
			return list(self._recent)[::-1][:n]
