"""Nearest-centroid multi-object tracker."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .motion import Blob
from .speed import Sample


@dataclass
class Track:
	id: int
	samples: list[Sample] = field(default_factory=list)
	bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
	missed: int = 0


class Tracker:
	def __init__(self, gate_px: float = 150.0, max_missed: int = 5):
		self.gate_px = gate_px
		self.max_missed = max_missed
		self._tracks: list[Track] = []
		self._next_id = 1

	@property
	def active(self) -> list[Track]:
		return list(self._tracks)

	def update(self, blobs: list[Blob], t_ns: int) -> list[Track]:
		pairs = []
		for ti, track in enumerate(self._tracks):
			last = track.samples[-1].centroid
			for bi, b in enumerate(blobs):
				d = math.dist(last, b.centroid)
				if d <= self.gate_px:
					pairs.append((d, ti, bi))
		pairs.sort()
		used_t, used_b = set(), set()
		for _, ti, bi in pairs:
			if ti in used_t or bi in used_b:
				continue
			used_t.add(ti)
			used_b.add(bi)
			self._extend(self._tracks[ti], blobs[bi], t_ns)

		ended, kept = [], []
		for ti, track in enumerate(self._tracks):
			if ti not in used_t:
				track.missed += 1
			(ended if track.missed > self.max_missed else kept).append(track)
		self._tracks = kept

		for bi, b in enumerate(blobs):
			if bi not in used_b:
				track = Track(id=self._next_id)
				self._next_id += 1
				self._extend(track, b, t_ns)
				self._tracks.append(track)
		return ended

	@staticmethod
	def _extend(track: Track, b: Blob, t_ns: int) -> None:
		track.samples.append(Sample(t_ns, b.centroid, usable=not b.touches_edge))
		track.bbox = b.bbox
		track.missed = 0
