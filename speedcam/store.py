"""Detection log (CSV) and snapshot files with a retention cap."""
from __future__ import annotations

import csv
import threading
from collections import deque
from pathlib import Path

import cv2

from .geometry import MPS_TO

COLUMNS = ["time", "speed", "unit", "speed_mps", "direction", "confidence", "frames", "snapshot"]
RECENT_MAX = 200


class DetectionStore:
	def __init__(self, data_dir: Path, keep: int = 5000):
		self.data_dir = Path(data_dir)
		self.keep = keep
		self.csv_path = self.data_dir / "detections.csv"
		(self.data_dir / "snaps").mkdir(parents=True, exist_ok=True)
		self._lock = threading.Lock()
		self._recent: deque[dict] = deque(maxlen=RECENT_MAX)
		if self.csv_path.exists():
			with open(self.csv_path, newline="", encoding="utf-8") as f:
				self._recent.extend(csv.DictReader(f))
		self._snaps = sorted(p.relative_to(self.data_dir).as_posix() for p in (self.data_dir / "snaps").rglob("*.jpg"))

	def add(self, det, unit: str) -> dict:
		t = det.time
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
			self._snaps.append(snap)
			while len(self._snaps) > self.keep:
				old = self.data_dir / self._snaps.pop(0)
				old.unlink(missing_ok=True)
				if old.parent != self.data_dir / "snaps" and not any(old.parent.iterdir()):
					old.parent.rmdir()
		return row

	def recent(self, n: int = 20) -> list[dict]:
		with self._lock:
			return list(self._recent)[::-1][:n]
