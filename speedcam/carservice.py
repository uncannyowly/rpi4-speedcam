"""Repeat cars: the work behind the Gallery's window, look-alikes, Car filter and flags.

One thread in the camera service does it, one small step at a time, and only after the road has
been empty for QUIET_S seconds: memory-heavy work costs the camera frames, and a car in view must
never lose any. Each step does one of these:
- refits the learning (carlearn) from scratch after Seth's answers, at most once a minute;
- fingerprints one pass through the low-priority helper (carprints): passes the page asked for,
  then new passes, then older ones, newest first; a new fingerprint may raise a flag.
Look-alike searches come from the web page's threads and wait for an empty road the same way.
"""
from __future__ import annotations

import os
import sqlite3
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .carbook import CarBook, CarBookError
from .carindex import PrintIndex
from .carlearn import DISTRACTORS, FLAG_NEIGHBOURS, FLAG_START, Street, apply, best_match, flag_for, learn_street, progress, tune_threshold
from .carprints import DIMS, MIN_BOX_W, PrintClient, PrintDied, PrintError

QUIET_S = 2.0  # seconds with no object in view before background work runs
SEARCH_WAIT_S = 3.0  # a search waits this long for an empty road, then says the road is busy
RESULTS_MAX = 200  # look-alikes returned
REFIT_EVERY_S = 60.0  # at most one refit a minute while Seth is answering
SCAN_EVERY_S = 30.0  # how often today's log is read for new passes
TRIES = 2  # failures before a pass is set aside
BACKOFF_S = (5, 30, 120, 600)  # waits before starting a helper that died again


@dataclass(frozen=True)
class Job:
	snapshot: str
	bbox: tuple[int, int, int, int] | None
	direction: str


def parse_bbox(text) -> tuple[int, int, int, int] | None:
	try:
		x, y, w, h = (int(v) for v in str(text).split())
	except ValueError:
		return None
	return (x, y, w, h) if w > 0 and h > 0 else None


def _usable_box(job: Job) -> bool:
	return job.bbox is not None and job.bbox[2] >= MIN_BOX_W


class _Rows:
	"""A growing (n, 128) float32 array that doesn't copy everything on each new row."""

	def __init__(self, m=None):
		self._buf = np.zeros((0, DIMS), np.float32) if m is None else np.array(m, np.float32).reshape(-1, DIMS)
		self.n = len(self._buf)

	def add(self, v) -> None:
		if self.n == len(self._buf):
			grown = np.zeros((max(256, 2 * len(self._buf)), DIMS), np.float32)
			grown[:self.n] = self._buf[:self.n]
			self._buf = grown
		self._buf[self.n] = v
		self.n += 1

	def set(self, i: int, v) -> None:
		self._buf[i] = v

	@property
	def m(self) -> np.ndarray:
		return self._buf[:self.n]


class CarService(threading.Thread):
	def __init__(self, rt, data_dir: Path, client_factory=PrintClient, clock=time.monotonic):
		super().__init__(name="repeat-cars", daemon=True)
		self.rt = rt
		self.data_dir = Path(data_dir)
		self.client_factory = client_factory
		self.clock = clock
		self.lock = threading.RLock()
		self._halt = threading.Event()
		self.client = None
		self.street = Street(None, (0, 0), None)
		self.threshold = FLAG_START
		self.progress_line: str | None = None
		self.book: CarBook | None = None
		self.index: PrintIndex | None = None
		self.available, self.problem = False, None
		folder = self.data_dir / "cars"
		try:
			self.book = CarBook(folder / "cars.json")
		except CarBookError as e:
			self.problem = f"The repeat cars file {folder / 'cars.json'} can't be read ({e}). Nothing was changed."
			return
		try:
			self.index = PrintIndex(folder / "prints.sqlite")
		except sqlite3.Error as e:
			self.problem = f"The fingerprint file {folder / 'prints.sqlite'} can't be read ({e}). Nothing was changed."
			return
		self.available = True
		self._jobs: dict[str, Job] = {}  # every pass with a picture
		self._pictures: set[str] = set()
		self._asked: deque[str] = deque()
		self._new: deque[str] = deque()
		self._backlog: deque[str] = deque()
		self._pending: Job | None = None  # a job put back while the helper's restart waits
		self._failures: dict[str, int] = {}
		self._set_aside: set[str] = set()
		self._restarts = 0
		self._next_start = float("-inf")
		self._listed_day: date | None = None
		self._last_scan = float("-inf")
		self._fitted_version: int | None = None
		self._last_fit = float("-inf")
		self._names: list[str] = []  # the search set: passes with pictures, and every named pass
		self._pos: dict[str, int] = {}
		self._rows = _Rows()

	# The work loop

	def run(self) -> None:
		if not self.available:
			return
		last_error = None
		while not self._halt.is_set():
			try:
				done = self.step()
			except Exception as e:  # noqa: BLE001  never take the camera service down
				error = f"Repeat cars: a step failed ({type(e).__name__}: {e})"
				if error != last_error:  # once, not four times a second
					print(error, file=sys.stderr)
				last_error, done = error, "error"
			if done not in ("print", "refit"):
				self._halt.wait(0.25)
		if self.client is not None:
			self.client.close()

	def stop(self) -> None:
		self._halt.set()
		if self.is_alive():
			self.join(timeout=25)
		if self.client is not None:
			self.client.close()

	def step(self) -> str:
		"""One unit of work: "off", "busy" (a car in view), "refit", "print", "failed", "waiting"
		(the helper's restart is waiting) or "idle"."""
		if not self.available:
			return "off"
		if not self.rt.road_quiet(QUIET_S):
			return "busy"
		if self._listed_day != date.today():
			self._list()  # at start, and after midnight when old pictures have been pruned
			self._fitted_version = None
		if self._fitted_version is None or (self.book.version != self._fitted_version
				and self.clock() - self._last_fit >= REFIT_EVERY_S):
			self._refit()
			return "refit"
		job = self._next_job()
		return "idle" if job is None else self._print(job)

	def ask(self, snapshot: str) -> None:
		"""Fingerprint this pass before anything else (the page is waiting for its look-alikes)."""
		if not self.available:
			return
		with self.lock:
			if snapshot not in self._asked:
				self._asked.append(snapshot)

	def _list(self) -> None:
		"""Every pass with a picture: the log's rows of each day that has a picture folder."""
		jobs = {}
		try:
			days = [d for d in os.scandir(self.data_dir / "snaps") if d.is_dir()]
		except OSError:
			days = []
		for d in days:
			try:
				day = date.fromisoformat(d.name)
				files = {f.name for f in os.scandir(d.path) if f.name.endswith(".jpg")}
			except (ValueError, OSError):
				continue
			if not files:
				continue
			for row in self.rt.store.day_rows(day):
				snap = row.get("snapshot") or ""
				if snap.startswith(f"snaps/{d.name}/") and snap.rsplit("/", 1)[-1] in files:
					jobs[snap] = Job(snap, parse_bbox(row.get("bbox")), row.get("direction") or "")
		with self.lock:
			self._jobs, self._pictures = jobs, set(jobs)
			self._backlog = deque(sorted((s for s in jobs if not self.index.has(s)), reverse=True))
			self._listed_day = date.today()

	def _scan_new(self) -> None:
		now = self.clock()
		if now - self._last_scan < SCAN_EVERY_S:
			return
		self._last_scan = now
		today = date.today()
		fresh = []
		for day in (today - timedelta(days=1), today):
			for row in self.rt.store.day_rows(day):
				snap = row.get("snapshot") or ""
				if snap and snap not in self._jobs and (self.data_dir / snap).is_file():
					fresh.append(Job(snap, parse_bbox(row.get("bbox")), row.get("direction") or ""))
		if fresh:
			with self.lock:
				for job in fresh:
					self._jobs[job.snapshot] = job
					self._pictures.add(job.snapshot)
				self._new = deque(sorted(set(self._new) | {j.snapshot for j in fresh}, reverse=True))

	def _job(self, snap: str) -> Job | None:
		job = self._jobs.get(snap)
		if job is None:  # asked for before the scan saw it
			row = self.rt.store.find(snap)
			if row is None or not (self.data_dir / snap).is_file():
				return None
			job = Job(snap, parse_bbox(row.get("bbox")), row.get("direction") or "")
			with self.lock:
				self._jobs[snap] = job
				self._pictures.add(snap)
		return job

	def _usable(self, snap: str) -> Job | None:
		if self.index.has(snap) or snap in self._set_aside:
			return None
		job = self._job(snap)
		if job is None:
			return None
		if not _usable_box(job) or not (self.data_dir / snap).is_file():
			with self.lock:
				self._set_aside.add(snap)
			return None
		return job

	def _next_job(self) -> Job | None:
		if self._pending is not None:
			job, self._pending = self._pending, None
			return job
		while True:
			with self.lock:
				snap = self._asked.popleft() if self._asked else None
			if snap is None:
				break
			if job := self._usable(snap):
				return job
		self._scan_new()
		for queue in (self._new, self._backlog):
			while queue:
				if job := self._usable(queue.popleft()):
					return job
		return None

	def _print(self, job: Job) -> str:
		if self.client is None or not self.client.alive:
			if self.clock() < self._next_start:
				self._pending = job
				return "waiting"
			if self.client is not None:
				self.client.close()
			self.client = self.client_factory()
			self.client.start()
		try:
			vec = self.client.fingerprint(self.data_dir / job.snapshot, job.bbox, job.direction)
		except PrintDied as e:
			wait = BACKOFF_S[min(self._restarts, len(BACKOFF_S) - 1)]
			self._restarts += 1
			self._next_start = self.clock() + wait
			print(f"Repeat cars: the fingerprint helper stopped ({e}); starting it again in {wait} s", file=sys.stderr)
			self._fail(job, e)
			return "failed"
		except PrintError as e:
			self._fail(job, e)
			return "failed"
		self._restarts = 0
		with self.lock:
			self.index.add(job.snapshot, vec)
			self._add_to_search(job.snapshot, vec)
			self._flag(job.snapshot, vec)
		return "print"

	def _fail(self, job: Job, e: Exception) -> None:
		n = self._failures.get(job.snapshot, 0) + 1
		self._failures[job.snapshot] = n
		if n >= TRIES:
			with self.lock:
				self._set_aside.add(job.snapshot)
			print(f"Repeat cars: skipping {job.snapshot} ({e})", file=sys.stderr)
		else:
			self._backlog.append(job.snapshot)  # again later, after the others

	# The search set and flags

	def _add_to_search(self, snapshot: str, vec) -> None:
		v = apply(self.street.T, np.asarray(vec, np.float32)[None])[0]
		i = self._pos.get(snapshot)
		if i is None:
			self._pos[snapshot] = len(self._names)
			self._names.append(snapshot)
			self._rows.add(v)
		else:
			self._rows.set(i, v)

	def _flag(self, snapshot: str, vec) -> None:
		"""Flag a pass whose closest look-alikes include a named car's pass (lock held)."""
		if self.book.car_of(snapshot) is not None or self._rows.n < 2:
			return
		v = apply(self.street.T, np.asarray(vec, np.float32)[None])[0]
		sims = self._rows.m @ v
		me = self._pos.get(snapshot)
		if me is not None:
			sims[me] = -np.inf
		k = min(FLAG_NEIGHBOURS, len(sims))
		top = np.argpartition(-sims, k - 1)[:k]
		top = top[np.argsort(-sims[top], kind="stable")]
		owners = []
		for i in top:
			car = self.book.car_of(self._names[i])
			owners.append(car.id if car is not None else None)
		dismissed = {}
		for c in {o for o in owners if o is not None}:
			vecs = self.index.vectors(self.book.get(c).dismissed)
			if vecs:
				refs = apply(self.street.T, np.stack(list(vecs.values())))
				dismissed[c] = float(best_match(refs, v[None])[0])
		found = flag_for(sims[top], owners, dismissed, self.threshold)
		if found is not None:
			self.index.set_flag(snapshot, *found)

	def recheck(self, snapshot: str) -> None:
		"""Run the flag check again for a fingerprinted pass."""
		if not self.available:
			return
		with self.lock:
			vecs = self.index.vectors([snapshot])
			if snapshot in vecs:
				self._flag(snapshot, vecs[snapshot])

	# Learning

	def _refit(self) -> None:
		with self.lock:
			cars = self.book.cars()
			named = {s for c in cars for s in c.passes}
			vecs = self.index.vectors(sorted(named | {s for c in cars for s in c.dismissed}))
			groups = [np.stack(g) for c in cars if (g := [vecs[s] for s in c.passes if s in vecs])]
			free = sorted(self.index.names() - named)
			pick = np.random.default_rng(0).choice(len(free), size=min(DISTRACTORS, len(free)), replace=False) if free else []
			_, distractors = self.index.matrix([free[i] for i in sorted(pick)])
			street = learn_street(groups, distractors)
			self.street = street
			self.threshold = tune_threshold(self._answers(street, cars, vecs))
			self.progress_line = progress(street, self.book.flag_log())
			live = sorted(s for s in self.index.names() if s in self._pictures or s in named)
			names, m = self.index.matrix(live)
			self._names, self._pos, self._rows = names, {s: i for i, s in enumerate(names)}, _Rows(apply(street.T, m))
			self._fitted_version, self._last_fit = self.book.version, self.clock()

	@staticmethod
	def _answers(street: Street, cars, vecs) -> list[tuple[float, bool]]:
		"""Seth's answers as (score, right) for the flag threshold: every confirmed pass (flagged or
		ticked) scored against its car's other passes is right; every pass he said isn't the car,
		scored against the car's passes, is wrong."""
		answers = []
		for c in cars:
			mine = [s for s in c.passes if s in vecs]
			if not mine:
				continue
			R = apply(street.T, np.stack([vecs[s] for s in mine]))
			for i in range(len(mine)) if len(mine) >= 2 else ():
				answers.append((float(best_match(np.delete(R, i, axis=0), R[i:i + 1])[0]), True))
			wrong = [vecs[s] for s in c.dismissed if s in vecs]
			if wrong:
				answers += [(float(s), False) for s in best_match(R, apply(street.T, np.stack(wrong)))]
		return answers
