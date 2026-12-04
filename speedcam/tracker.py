"""Multi-object tracker: constant-velocity prediction, greedy matching, merge handling."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from .geometry import Point
from .motion import Blob
from .speed import Sample

VELOCITY_SAMPLES = 5  # recent samples used to estimate an object's velocity
PIECE_GAP_MAIN = 64  # main px: an unclaimed piece of motion this close beside a followed vehicle is part of it
PIECE_OVERLAP = 0.5  # ...when they overlap vertically by at least this share of the shorter one
MAX_VEHICLE_PX = 300  # main px: joined pieces can't be longer than one vehicle (cars here are ~140-200)


def _beside(a: Blob, b: Blob) -> float | None:
	"""Horizontal gap between two blobs side by side on the road (overlapping vertically), else None."""
	xa, ya, wa, ha = a.bbox
	xb, yb, wb, hb = b.bbox
	if min(ya + ha, yb + hb) - max(ya, yb) < PIECE_OVERLAP * min(ha, hb):
		return None
	return max(0, max(xa, xb) - min(xa + wa, xb + wb))


def _combine(blobs: list[Blob]) -> Blob:
	"""One vehicle seen as several pieces (a trunk or post hides its middle)."""
	x0 = min(b.bbox[0] for b in blobs)
	y0 = min(b.bbox[1] for b in blobs)
	x1 = max(b.bbox[0] + b.bbox[2] for b in blobs)
	y1 = max(b.bbox[1] + b.bbox[3] for b in blobs)
	area = sum(b.area_px for b in blobs)
	cx = sum(b.centroid[0] * b.area_px for b in blobs) / area
	cy = sum(b.centroid[1] * b.area_px for b in blobs) / area
	return Blob((x0, y0, x1 - x0, y1 - y0), (cx, cy), area, any(b.touches_edge for b in blobs))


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
	def __init__(self, gate_px: float = 150.0, max_missed: int = 15, max_samples: int = 1800, piece_gap_px: float = PIECE_GAP_MAIN):
		self.gate_px = gate_px
		self.piece_gap_px = piece_gap_px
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
		claimed: dict[int, list[int]] = {}  # track index -> blobs that make up its vehicle this frame
		for _, ti, bi in pairs:
			if ti in used_t or bi in used_b:
				continue
			used_t.add(ti)
			used_b.add(bi)
			claimed[ti] = [bi]

		# A trunk, post or trash can in front of the road splits one vehicle into pieces. A piece no
		# track claimed, right beside a piece a track did claim, is the rest of that vehicle: it
		# joins it instead of starting a second (duplicate) track. Crossing cars each keep their own
		# track, so they are never joined.
		for bi, b in enumerate(blobs):
			if bi in used_b:
				continue
			near = [(gap, ti) for ti, mine in claimed.items() for mi in mine
				if (gap := _beside(blobs[mi], b)) is not None and gap <= self.piece_gap_px
				and _combine([blobs[i] for i in mine] + [b]).bbox[2] <= MAX_VEHICLE_PX]  # a car close behind stays its own
			if near:
				claimed[min(near)[1]].append(bi)
				used_b.add(bi)
		for ti, mine in claimed.items():
			self._extend(self._tracks[ti], _combine([blobs[i] for i in mine]) if len(mine) > 1 else blobs[mine[0]], t_ns)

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
