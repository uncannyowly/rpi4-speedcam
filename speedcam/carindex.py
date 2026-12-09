"""Fingerprints and open flags, in data/cars/prints.sqlite.

A fingerprint stays after its picture ages out (512 bytes a pass), so tallies and learning keep
working. Only the set of fingerprinted passes is held in memory; the numbers are read when needed.
"""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import numpy as np

from .carprints import DIMS

BLOB = DIMS * 4  # float32
CHUNK = 500  # names per IN (...) query


class PrintIndex:
	def __init__(self, path: Path):
		self.path = Path(path)
		self.path.parent.mkdir(parents=True, exist_ok=True)
		self._lock = threading.Lock()
		self._db = sqlite3.connect(self.path, check_same_thread=False)
		with self._db:
			self._db.execute("CREATE TABLE IF NOT EXISTS prints (snapshot TEXT PRIMARY KEY, vec BLOB NOT NULL)")
			self._db.execute("CREATE TABLE IF NOT EXISTS flags (snapshot TEXT PRIMARY KEY, car INTEGER NOT NULL, score REAL NOT NULL)")
		self._names = {s for (s,) in self._db.execute("SELECT snapshot FROM prints WHERE length(vec) = ?", (BLOB,))}

	def has(self, snapshot: str) -> bool:
		return snapshot in self._names

	def names(self) -> set[str]:
		with self._lock:
			return set(self._names)

	@property
	def count(self) -> int:
		return len(self._names)

	def add(self, snapshot: str, vec) -> None:
		blob = np.asarray(vec, np.float32).reshape(DIMS).tobytes()
		with self._lock, self._db:
			self._db.execute("INSERT OR REPLACE INTO prints VALUES (?, ?)", (snapshot, blob))
			self._names.add(snapshot)

	def _rows(self, snapshots) -> list[tuple[str, bytes]]:
		with self._lock:
			if snapshots is None:
				return self._db.execute("SELECT snapshot, vec FROM prints ORDER BY rowid").fetchall()
			names, rows = list(snapshots), []
			for i in range(0, len(names), CHUNK):
				part = names[i:i + CHUNK]
				q = f"SELECT snapshot, vec FROM prints WHERE snapshot IN ({','.join('?' * len(part))})"
				rows += self._db.execute(q, part).fetchall()
		order = {s: i for i, s in enumerate(names)}
		return sorted(rows, key=lambda r: order[r[0]])

	def matrix(self, snapshots=None) -> tuple[list[str], np.ndarray]:
		"""The given passes that have fingerprints (all of them, in the order added, when None)
		and their numbers as an (n, 128) array."""
		rows = [(s, v) for s, v in self._rows(snapshots) if isinstance(v, bytes) and len(v) == BLOB]
		names = [s for s, _ in rows]
		m = np.frombuffer(b"".join(v for _, v in rows), np.float32).reshape(len(rows), DIMS).copy()
		return names, m

	def vectors(self, snapshots) -> dict[str, np.ndarray]:
		names, m = self.matrix(snapshots)
		return dict(zip(names, m))

	def set_flag(self, snapshot: str, car_id: int, score: float) -> None:
		with self._lock, self._db:
			self._db.execute("INSERT OR REPLACE INTO flags VALUES (?, ?, ?)", (snapshot, int(car_id), float(score)))

	def clear_flag(self, snapshot: str) -> None:
		with self._lock, self._db:
			self._db.execute("DELETE FROM flags WHERE snapshot = ?", (snapshot,))

	def flags(self) -> dict[str, tuple[int, float]]:
		with self._lock:
			return {s: (c, sc) for s, c, sc in self._db.execute("SELECT snapshot, car, score FROM flags")}
