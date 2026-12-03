"""Detection log (CSV) and snapshot files with a retention cap."""
from __future__ import annotations

import csv
import os
import shutil
import threading
from collections import deque
from pathlib import Path

import cv2

from .geometry import MPS_TO

COLUMNS = ["time", "speed", "unit", "speed_mps", "direction", "confidence", "frames", "snapshot", "speed_min", "speed_max"]
RECENT_MAX = 200


class DetectionStore:
	def __init__(self, data_dir: Path, keep: int = 5000):
		self.data_dir = Path(data_dir)
		self.keep = keep
		self.csv_path = self.data_dir / "detections.csv"
		(self.data_dir / "snaps").mkdir(parents=True, exist_ok=True)
		self._lock = threading.Lock()
		self._recent: deque[dict] = deque(maxlen=RECENT_MAX)
		self._sum_mps, self._count = 0.0, 0  # confident passes only, for the average sign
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

	def add(self, det, unit: str) -> dict:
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
			self._tally(row)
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
			self._sum_mps, self._count = 0.0, 0
			return count

	def _tally(self, row: dict) -> None:
		if row.get("confidence") == "ok":
			try:
				self._sum_mps += float(row["speed_mps"])
				self._count += 1
			except (KeyError, ValueError):
				pass  # a damaged CSV line doesn't stop the camera

	def summary(self) -> dict:
		"""Average speed (m/s) over every confident pass in the log."""
		with self._lock:
			avg = round(self._sum_mps / self._count, 3) if self._count else None
			return {"count": self._count, "avg_mps": avg}

	def recent(self, n: int = 20) -> list[dict]:
		with self._lock:
			return list(self._recent)[::-1][:n]
