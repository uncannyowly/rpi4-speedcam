"""Detection log (CSV) and snapshot files. Snapshots are kept by age (prune_snapshots); the log
itself is kept forever."""
from __future__ import annotations

import csv
import os
import shutil
import threading
from array import array
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path


from .config import DIRECTIONS, Settings
from .correction import correct_row, factor
from .geometry import MPS_TO
from .removed import (ALREADY_REMOVED, DELETED_FOR_GOOD, NOT_IN_GALLERY, NOT_REMOVED, REMOVED_DIR, PassNotFound,
	RemoveConflict, RemovedList, valid_snapshot)
from .rules import is_confident, is_speeder, is_vehicle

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


@dataclass(frozen=True, slots=True)
class _Pass:
	"""The bits of a logged pass the signs and counters need."""
	time: datetime
	mps: float
	lo: float  # slowest half second, m/s
	hi: float  # fastest half second, m/s
	confident: bool
	direction: str  # the correction is per direction, applied when the signs are worked out
	snapshot: str = ""  # so a removed pass can be left out when the signs are worked out


def _parse(row: dict, lo: float | None = None, hi: float | None = None) -> _Pass | None:
	"""lo/hi: exact per-pass min/peak in m/s when known; rows read back from the CSV carry
	them in the display unit at 0.1 resolution. None for a damaged row."""
	try:
		t = datetime.fromisoformat(row["time"])
		mps = float(row["speed_mps"])
		k = MPS_TO.get(row.get("unit"), 0)
		if lo is None:
			lo = float(row["speed_min"]) / k if row.get("speed_min") and k else mps
		if hi is None:
			hi = float(row["speed_max"]) / k if row.get("speed_max") and k else mps
	except (KeyError, TypeError, ValueError):
		return None  # a damaged CSV line doesn't stop the camera
	return _Pass(t, mps, lo, hi, is_confident(row), row.get("direction") or "", row.get("snapshot") or "")


class DetectionStore:
	def __init__(self, data_dir: Path, boot_time: datetime | None = None):
		self.data_dir = Path(data_dir)
		self.boot_time = boot_time or system_boot_time()
		self.csv_path = self.data_dir / "detections.csv"
		self.marker_path = self.data_dir / "list_cleared_at"  # "Clear" hides passes up to this time from the list
		try:
			self._list_cleared_at = self.marker_path.read_text().strip()
		except OSError:
			self._list_cleared_at = ""
		(self.data_dir / "snaps").mkdir(parents=True, exist_ok=True)
		self._lock = threading.Lock()
		self._remove_lock = threading.Lock()  # one Remove or Undo at a time (a double click, two tabs)
		self.removed = RemovedList(self.data_dir)  # left out whenever the log is read; the log keeps them
		self._recent: deque[dict] = deque(maxlen=RECENT_MAX)
		self._rules = Settings()
		self._factors: dict[str, float] = {}  # direction -> speed correction (the Runtime keeps this current)
		self._spans: dict[bytes, list[int]] = {}  # day (b"YYYY-MM-DD") -> [first byte, end byte] of its lines in the log
		self._indexed_to = 0  # how much of the log the spans cover
		self._index_lock = threading.Lock()  # not the store's lock: the camera's add() never waits on the gallery
		self._reset_tallies()
		if self.csv_path.exists():
			with open(self.csv_path, newline="", encoding="utf-8-sig") as f:  # -sig: a spreadsheet save adds a BOM
				header = csv.DictReader(f).fieldnames or []
			if header != COLUMNS:
				with open(self.csv_path, newline="", encoding="utf-8-sig") as f:  # rare: an older log is upgraded once
					rows = [{c: row.get(c) or "" for c in COLUMNS} for row in csv.DictReader(f)]
				self._upgrade(header, rows)
				del rows
			self._load()

	def _load(self) -> None:
		"""Stream the log once: keep the newest rows for the list, the last two days for the signs,
		and the speeds since boot. A year of passes never sits in memory at once."""
		newest: date | None = None
		with open(self.csv_path, newline="", encoding="utf-8-sig", errors="replace") as f:
			for raw in csv.DictReader(f):
				if None in raw or None in raw.values():
					continue  # a line cut short by a crash mid-write
				row = {c: raw.get(c) or "" for c in COLUMNS}
				self._recent.append(row)
				p = _parse(row)
				if p is None:
					continue
				day = p.time.date()
				if newest is None or day > newest:
					newest = day
					for old in [d for d in self._days if (newest - d).days > 1]:
						del self._days[old]
				if (newest - day).days <= 1:
					self._days.setdefault(day, []).append(p)  # the signs only need today
				self._count_since_boot(p)

	def _upgrade(self, header: list[str], rows: list[dict]) -> None:
		"""An older log of ours (its columns are the start of COLUMNS) gains the new columns, after
		a backup. Anything else is refused untouched: rewriting it would blank its columns."""
		if header and header != COLUMNS[:len(header)]:
			unknown = [c for c in header if c not in COLUMNS] or ["the same columns in a different order"]
			raise ValueError(f"{self.csv_path} has columns this version doesn't know ({', '.join(unknown)}). "
				"Nothing was changed; fix its first line or move it aside.")
		if rows:
			shutil.copy2(self.csv_path, self.csv_path.with_name(f"detections.csv.bak-{datetime.now():%Y%m%d-%H%M%S}"))
		self._rewrite(rows)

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
			import cv2  # loaded on first use; the report process reads this module without OpenCV
			cv2.imwrite(str(path), det.snapshot, [cv2.IMWRITE_JPEG_QUALITY, 85])
			new_file = not self.csv_path.exists()
			with open(self.csv_path, "a", newline="", encoding="utf-8") as f:
				w = csv.DictWriter(f, fieldnames=COLUMNS)
				if new_file:
					w.writeheader()
				w.writerow(row)
			self._recent.append(row)
			p = _parse(row, lo, hi)
			if p is not None:
				self._days.setdefault(p.time.date(), []).append(p)
				self._count_since_boot(p)
		return row

	def clear_list(self, now: datetime | None = None) -> int:
		"""Empty the recent-passes list. Nothing is deleted: the log, the snapshots and the report
		keep every pass. Returns how many passes left the list."""
		stamp = (now or datetime.now()).isoformat(timespec="seconds")
		with self._lock:
			hidden = len(self._visible())
			tmp = self.marker_path.with_name(self.marker_path.name + ".tmp")
			tmp.write_text(stamp + "\n")
			os.replace(tmp, self.marker_path)
			self._list_cleared_at = stamp
			return hidden

	def _visible(self) -> list[dict]:
		removed = self.removed.snapshots()
		return [r for r in self._recent if r.get("time", "") > self._list_cleared_at and r.get("snapshot") not in removed]

	def set_rules(self, settings: Settings) -> None:
		"""Speed limit and report floor for the signs and counters (the Runtime keeps this current)."""
		with self._lock:
			self._rules = settings

	def set_corrections(self, f: dict[str, float]) -> None:
		"""Per-direction speed corrections from the calibration checks (see correction.py)."""
		with self._lock:
			self._factors = dict(f)

	def _mps(self, p: _Pass) -> float:
		return p.mps * factor(p.direction, self._factors)

	def _shown(self, row: dict) -> dict:
		out = correct_row(row, self._factors)
		out["confident"] = is_confident(row)  # whether its speed counts, by the report's rule
		return out

	def shown(self, row: dict) -> dict:
		"""A logged row as the page shows it: a copy with corrected speeds."""
		with self._lock:
			return self._shown(row)

	def _reset_tallies(self) -> None:
		self._days: dict[date, list[_Pass]] = {}  # recent days, for the signs
		self._boot_mps = array("d")  # raw speed of every pass logged since the Pi booted
		self._boot_dir = array("b")  # and its direction: 1 + index in DIRECTIONS, 0 if unknown
		self._boot_snap: list[str] = []  # and its snapshot, so removed passes drop out of the count

	def _count_since_boot(self, p: _Pass) -> None:
		if p.time >= self.boot_time:
			self._boot_mps.append(p.mps)
			self._boot_dir.append(DIRECTIONS.index(p.direction) + 1 if p.direction in DIRECTIONS else 0)
			self._boot_snap.append(p.snapshot)

	def summary(self, now: datetime | None = None) -> dict:
		"""Today's average, slowest and top speed (m/s) over confident vehicles, today's speeders,
		and vehicles since the Pi booted. Passes under the report floor are people walking or
		cars parking and count for nothing."""
		now = now or datetime.now()
		r = lambda v: None if v is None else round(v, 3)
		with self._lock:
			s = self._rules
			for d in [d for d in self._days if (now.date() - d).days > 1]:
				del self._days[d]  # keep memory flat; yesterday stays in case the clock steps back
			removed = self.removed.snapshots()
			today = [(p, self._mps(p)) for p in self._days.get(now.date(), []) if p.snapshot not in removed]  # corrected
			vehicles = [(p, m) for p, m in today if is_vehicle(m, s)]
			confident = [m for p, m in vehicles if p.confident]
			speeders = sum(1 for m in confident if is_speeder(m, s))
			ks = (1.0,) + tuple(factor(d, self._factors) for d in DIRECTIONS)
			since_boot = sum(1 for m, d, snap in zip(self._boot_mps, self._boot_dir, self._boot_snap)
				if m * ks[d] >= s.report_floor_mps and snap not in removed)
			return {
				"count": len(confident),
				"avg_mps": r(sum(confident) / len(confident)) if confident else None,
				"min_mps": r(min(confident, default=None)),  # the slowest and fastest cars, not a glitchy half second
				"max_mps": r(max(confident, default=None)),
				"today_vehicles": len(vehicles),
				"today_speeders": speeders,
				"today_over_pct": 100 * speeders / len(confident) if confident else None,  # unrounded: the page rounds once
				"since_boot": since_boot,
				"per_hour": self._per_hour(since_boot, now),
				"boot_time": self.boot_time.isoformat(timespec="seconds"),
			}

	def _per_hour(self, since_boot: int, now: datetime) -> float | None:
		hours = (now - self.boot_time).total_seconds() / 3600
		return round(since_boot / hours, 1) if hours >= 0.1 else None  # too soon after boot to mean much

	def _index(self, f) -> None:
		"""Extend the day spans over lines appended since the last call. The log is kept forever,
		so reading it whole per gallery click would grow slower each month, inside the camera's
		process. A line without its line end is still being written: it waits for the next call."""
		size = os.fstat(f.fileno()).st_size
		if size < self._indexed_to:  # the log was replaced by a shorter one (a restore): start over
			self._spans, self._indexed_to = {}, 0
		f.seek(self._indexed_to)
		pos = self._indexed_to
		for line in f:
			if not line.endswith(b"\n"):
				break
			span = self._spans.get(line[:10])
			if span is None:
				self._spans[line[:10]] = [pos, pos + len(line)]
			else:
				span[1] = pos + len(line)
			pos += len(line)
		self._indexed_to = pos

	def day_rows(self, day: date) -> list[dict]:
		"""One day's logged rows, in log order, reading only the part of the log that holds them."""
		prefix = day.isoformat()
		try:
			with open(self.csv_path, "rb") as f:
				header = next(csv.reader([f.readline().decode("utf-8-sig", "replace")]), [])
				with self._index_lock:
					self._index(f)
					span = self._spans.get(prefix.encode())
					if span is None:
						return []
					first, end = span
				f.seek(first)
				chunk = f.read(end - first).decode("utf-8", "replace")
		except OSError:
			return []
		lines = [line for line in chunk.splitlines(True) if line.startswith(prefix)]  # other days' lines between
		removed = self.removed.snapshots()
		return [row for fields in csv.reader(lines) if len(fields) == len(header)
			and (row := dict(zip(header, fields))).get("snapshot") not in removed]

	def find(self, snapshot: str) -> dict | None:
		"""The logged row for a snapshot, corrected like the page's rows: from the recent passes,
		else from its day in the log (the day is the snapshot's folder). None for a removed pass."""
		if self.removed.has(snapshot):
			return None
		with self._lock:
			row = next((r for r in reversed(self._recent) if r.get("snapshot") == snapshot), None)
			if row is not None:
				return self._shown(row)
		try:
			day = date.fromisoformat(snapshot.split("/")[1])
		except (IndexError, ValueError):
			return None
		row = next((r for r in reversed(self.day_rows(day)) if r.get("snapshot") == snapshot), None)
		return None if row is None else self.shown(row)

	def is_removed(self, snapshot: str) -> bool:
		return self.removed.has(snapshot)

	def remove(self, snapshot: str, now: datetime | None = None) -> dict:
		"""Take a pass out of the gallery, the list, the signs and the reports: list it, then move its
		picture to data/removed/ (a crash in between leaves it hidden, and Undo still works). The log
		keeps its row. Returns the pass as the page showed it."""
		with self._remove_lock:
			if self.removed.has(snapshot):
				raise RemoveConflict(ALREADY_REMOVED)
			row = self.find(snapshot) if valid_snapshot(snapshot) else None
			picture = self.data_dir / snapshot if row is not None else None
			if picture is None or not picture.is_file():
				raise PassNotFound(NOT_IN_GALLERY)
			self.removed.add(snapshot, now or datetime.now())
			target = self.data_dir / REMOVED_DIR / snapshot
			target.parent.mkdir(parents=True, exist_ok=True)
			os.replace(picture, target)
			return row

	def restore(self, snapshot: str) -> dict:
		"""Undo a removal: the picture goes back to snaps/, then the pass leaves the list."""
		with self._remove_lock:
			if not valid_snapshot(snapshot) or not self.removed.has(snapshot):
				raise RemoveConflict(NOT_REMOVED)
			picture, kept = self.data_dir / snapshot, self.data_dir / REMOVED_DIR / snapshot
			if kept.is_file():
				picture.parent.mkdir(parents=True, exist_ok=True)
				os.replace(kept, picture)
			elif not picture.is_file():
				raise PassNotFound(DELETED_FOR_GOOD)
			self.removed.discard(snapshot)
		return self.find(snapshot) or {"snapshot": snapshot}

	def recent(self, n: int = 20, confident_only: bool = False) -> list[dict]:
		"""The newest n passes in the list, newest first; confident_only leaves out passes whose
		speed doesn't count (the page's "Hide low confidence")."""
		with self._lock:
			rows = self._visible()[::-1]
			if confident_only:
				rows = [r for r in rows if is_confident(r)]
			return [self._shown(r) for r in rows[:n]]


def prune_snapshots(data_dir: Path, settings: Settings, now: datetime, factors: dict[str, float] | None = None) -> int:
	"""Delete snapshot files past their age: speeders' after keep_speeder_days, everyone else's
	after keep_days. Reads the log without changing it, so the publish process can run this
	while the camera keeps appending. Returns how many files were deleted."""
	data_dir = Path(data_dir)
	csv_path = data_dir / "detections.csv"
	if not csv_path.exists():
		return 0
	rows = []
	with open(csv_path, newline="", encoding="utf-8-sig", errors="replace") as f:  # the camera may be mid-append
		try:
			rows = [r for r in csv.DictReader(f) if None not in r and None not in r.values()]
		except csv.Error:
			return 0  # a damaged log: delete nothing tonight
	snaps_root = (data_dir / "snaps").resolve()
	deleted = 0
	for row in rows:
		p = _parse(row)
		snap = row.get("snapshot") or ""
		if p is None or not snap:
			continue
		age = (now - p.time).days
		# raw or corrected: a check can be switched off again, a deleted picture can't come back
		speeder = p.confident and (is_speeder(p.mps, settings) or is_speeder(p.mps * factor(p.direction, factors or {}), settings))
		if age <= settings.keep_days or (speeder and age <= settings.keep_speeder_days):
			continue
		path = (data_dir / snap).resolve()
		if snaps_root not in path.parents or not path.is_file():
			continue  # only ever delete inside snaps/
		path.unlink()
		deleted += 1
		folder = path.parent
		if folder != snaps_root and not any(folder.iterdir()):
			folder.rmdir()
	return deleted
