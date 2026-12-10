"""Passes removed from the Gallery. The detection log is never rewritten: a removed pass is listed
in data/removed.json (snapshot -> when it was removed) and its picture waits in data/removed/ for
KEEP_DAYS, so Undo can bring it back. Every reader of the log leaves listed passes out."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

REMOVED_FILE = "removed.json"
REMOVED_DIR = "removed"
KEEP_DAYS = 30  # then the removed picture is deleted for good; the pass stays removed

_SNAPSHOT = re.compile(r"snaps/\d{4}-\d{2}-\d{2}/[\w.-]+\.jpg")


def valid_snapshot(s: object) -> bool:
	"""A snapshot name as the camera writes it: snaps/YYYY-MM-DD/<name>.jpg, never "..". """
	return isinstance(s, str) and _SNAPSHOT.fullmatch(s) is not None and ".." not in s


NOT_IN_GALLERY = "That pass isn't in the gallery."
ALREADY_REMOVED = "That pass is already removed."
NOT_REMOVED = "That pass isn't removed."
DELETED_FOR_GOOD = "That picture was deleted for good."


class PassNotFound(LookupError):
	"""The pass or its picture isn't there; str() is the page's message."""


class RemoveConflict(ValueError):
	"""Already removed, or not removed; str() is the page's message."""


def _read(path: Path) -> dict[str, str]:
	"""The list, or {} when there is none. Raises ValueError for a damaged file."""
	try:
		text = path.read_text(encoding="utf-8")
	except FileNotFoundError:
		return {}
	data = json.loads(text)
	if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
		raise ValueError("not a list of removed passes")
	return data


class RemovedList:
	"""The removed passes of one data folder. Every change is saved at once; reads are safe from
	other threads while one thread changes it (the set is replaced, never changed in place)."""

	def __init__(self, data_dir: Path):
		self.path = Path(data_dir) / REMOVED_FILE
		self._lock = threading.Lock()
		try:
			self._items = _read(self.path)
		except (OSError, ValueError) as e:  # never overwrite it: set it aside and start empty
			aside = self.path.with_name(f"{REMOVED_FILE}.damaged-{datetime.now():%Y%m%d-%H%M%S}")
			print(f"Removed passes: {self.path} couldn't be read ({e}); set aside as {aside.name}. "
				"The passes it listed count again until they are removed again.", file=sys.stderr)
			try:
				os.replace(self.path, aside)
			except OSError:
				pass
			self._items = {}
		self._set = frozenset(self._items)

	def has(self, snapshot: str) -> bool:
		return snapshot in self._set

	def snapshots(self) -> frozenset[str]:
		return self._set

	def items(self) -> dict[str, str]:
		with self._lock:
			return dict(self._items)

	def add(self, snapshot: str, when: datetime) -> None:
		with self._lock:
			items = {**self._items, snapshot: when.isoformat(timespec="seconds")}
			self._save(items)

	def discard(self, snapshot: str) -> None:
		with self._lock:
			if snapshot in self._items:
				self._save({k: v for k, v in self._items.items() if k != snapshot})

	def _save(self, items: dict[str, str]) -> None:
		tmp = self.path.with_name(self.path.name + ".tmp")
		with open(tmp, "w", encoding="utf-8") as f:
			json.dump(items, f, indent=1, sort_keys=True)
			f.flush()
			os.fsync(f.fileno())
		os.replace(tmp, self.path)
		self._items, self._set = items, frozenset(items)


def load_removed(data_dir: Path) -> frozenset[str]:
	"""The removed snapshots, for the report process: it only reads (a damaged file reads as none)."""
	path = Path(data_dir) / REMOVED_FILE
	try:
		return frozenset(_read(path))
	except (OSError, ValueError) as e:
		print(f"Removed passes: {path} couldn't be read ({e}); the report counts every pass.", file=sys.stderr)
		return frozenset()


def purge_removed(data_dir: Path, now: datetime, keep_days: int = KEEP_DAYS) -> int:
	"""Delete removed pictures keep_days after their removal; the list keeps them (they stay
	removed). Only ever deletes inside data/removed/snaps/. Returns how many files went."""
	data_dir = Path(data_dir)
	root = (data_dir / REMOVED_DIR / "snaps").resolve()
	try:
		items = _read(data_dir / REMOVED_FILE)
	except (OSError, ValueError):
		return 0  # a damaged list: delete nothing tonight
	deleted = 0
	for snapshot, when in items.items():
		try:
			removed_at = datetime.fromisoformat(when)
		except ValueError:
			continue
		if not valid_snapshot(snapshot) or now - removed_at <= timedelta(days=keep_days):
			continue
		path = (data_dir / REMOVED_DIR / snapshot).resolve()
		if root not in path.parents or not path.is_file():
			continue
		path.unlink()
		deleted += 1
		folder = path.parent
		if folder != root and not any(folder.iterdir()):
			folder.rmdir()
	return deleted
