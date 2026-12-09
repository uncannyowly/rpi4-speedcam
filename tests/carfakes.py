"""Test helpers for the repeat-car service: a fake fingerprint helper, a clock, and passes logged on
2026-12-03 at 12:00:0n (pass n, track n)."""
from dataclasses import replace
from pathlib import Path

import numpy as np

from speedcam.carprints import PrintDied
from speedcam.carservice import CarService
from speedcam.config import Config
from speedcam.runtime import Runtime
from speedcam.store import DetectionStore
from tests.test_store import det


class Clock:
	def __init__(self, t: float = 0.0):
		self.t = t

	def __call__(self) -> float:
		return self.t


def vec(seed) -> np.ndarray:
	v = np.random.default_rng(seed).normal(size=128).astype(np.float32)
	return v / np.linalg.norm(v)


def S(n: int) -> str:
	"""Pass n's snapshot name."""
	return f"snaps/2026-12-03/12000{n}_000000_{n}.jpg"


def ranked(n: int) -> dict:
	"""Vectors that put pass 0's look-alikes in order: pass 1 closest, then 2, then 3..."""
	out = {}
	for i in range(n):
		v = np.zeros(128, np.float32)
		v[0] = 1.0
		if i:
			v[i] = 0.2 * i
		out[Path(S(i)).name] = v / np.linalg.norm(v)
	return out


class FakeClient:
	"""Stands in for PrintClient: pass n gets vec(n) unless vectors says otherwise."""

	def __init__(self, vectors=None, dies_on=()):
		self.vectors = dict(vectors or {})
		self.dies_on = set(dies_on)
		self.calls: list[Path] = []
		self.starts = 0
		self._alive = False

	@property
	def alive(self) -> bool:
		return self._alive

	def start(self) -> None:
		self.starts += 1
		self._alive = True

	def fingerprint(self, path, bbox, direction):
		p = Path(path)
		self.calls.append(p)
		if p.name in self.dies_on:
			self._alive = False
			raise PrintDied("the fake helper died")
		if p.name in self.vectors:
			return np.asarray(self.vectors[p.name], np.float32)
		return vec(int(p.stem.split("_")[-1]))

	def close(self) -> None:
		self._alive = False


def service(tmp_path, passes, mps=None, dirs=None, bbox=None, vectors=None, dies_on=()):
	"""A CarService over a fresh store holding passes 0..passes-1: (svc, fake client, clock)."""
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))
	for n in range(passes):
		d = det(second=n, track_id=n, mps=mps[n]) if mps else det(second=n, track_id=n)
		rt.store.add(replace(d, label=dirs[n] if dirs else "L→R", bbox=bbox or (500, 400, 80, 60)), "mph")
	client, clock = FakeClient(vectors, dies_on), Clock()
	return CarService(rt, tmp_path / "data", client_factory=lambda: client, clock=clock), client, clock


def run_until_idle(svc, limit: int = 50) -> list[str]:
	results = []
	for _ in range(limit):
		results.append(svc.step())
		if results[-1] == "idle":
			break
	return results


def printed_service(tmp_path, **kw):
	svc, client, clock = service(tmp_path, **kw)
	run_until_idle(svc)
	return svc, client, clock
