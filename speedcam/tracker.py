"""Multi-object tracker: constant-velocity prediction, greedy matching, merge handling."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from .geometry import Point
from .motion import Blob
from .speed import Sample

VELOCITY_SAMPLES = 5  # recent samples used to estimate an object's velocity


@dataclass
class Track:
	id: int
	samples: list[Sample] = field(default_factory=list)
	bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
	missed: int = 0


def predict(track: Track, t_ns: int) -> Point:
	"""Where the track should be at t_ns if it keeps its recent velocity."""
	s = track.samples
	last = s[-1]
	first = s[-min(len(s), VELOCITY_SAMPLES)]
	dt = last.t_ns - first.t_ns
	if dt <= 0:
		return last.centroid
	gap = t_ns - last.t_ns
	return (
		last.centroid[0] + (last.centroid[0] - first.centroid[0]) / dt * gap,
		last.centroid[1] + (last.centroid[1] - first.centroid[1]) / dt * gap,
	)


class Tracker:
	def __init__(self, gate_px: float = 150.0, max_missed: int = 15, max_samples: int = 1800):
		self.gate_px = gate_px
		self.max_missed = max_missed  # frames a track may go unseen (objects hiding each other) before it ends
		self.max_samples = max_samples  # bounds memory and the final fit for endless motion
		self._tracks: list[Track] = []
		self._next_id = 1

	@property
	def active(self) -> list[Track]:
		return list(self._tracks)

	def update(self, blobs: list[Blob], t_ns: int) -> list[Track]:
		pairs, nearest = [], {}
		for ti, track in enumerate(self._tracks):
			p = predict(track, t_ns)
			best = None
			for bi, b in enumerate(blobs):
				d = math.dist(p, b.centroid)
				if d <= self.gate_px:
					pairs.append((d, ti, bi))
					if best is None or d < best[0]:
						best = (d, bi)
			if best is not None:
				nearest[ti] = best[1]

		# One blob that is the closest match for two or more tracks is objects merged
		# while passing each other: give it to no one, let those tracks coast, start nothing.
		merged = {bi for bi, n in Counter(nearest.values()).items() if n > 1}
		coasting = {ti for ti, bi in nearest.items() if bi in merged}

		pairs.sort()
		used_t, used_b = set(coasting), set(merged)
		for _, ti, bi in pairs:
			if ti in used_t or bi in used_b:
				continue
			used_t.add(ti)
			used_b.add(bi)
			self._extend(self._tracks[ti], blobs[bi], t_ns)

		ended, kept = [], []
		for ti, track in enumerate(self._tracks):
			if ti in coasting or ti not in used_t:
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

	def _extend(self, track: Track, b: Blob, t_ns: int) -> None:
		track.samples.append(Sample(t_ns, b.centroid, usable=not b.touches_edge))
		if len(track.samples) > self.max_samples:
			del track.samples[:-self.max_samples]
		track.bbox = b.bbox
		track.missed = 0
