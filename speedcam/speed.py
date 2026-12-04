"""Speed of a tracked object along the calibration line."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .geometry import MPS_TO, Calibration, Point
from .rules import CONFIDENT_FRAMES

LOW_CONFIDENCE_R2 = 0.97
PEAK_WINDOW_S = 0.5  # min/peak come from fits over this long a stretch; frame-to-frame is too noisy
MIN_WINDOW_SAMPLES = 5


@dataclass(frozen=True)
class Sample:
	t_ns: int
	centroid: Point
	usable: bool


@dataclass(frozen=True)
class SpeedResult:
	mps: float
	direction: int  # +1 toward P2, -1 toward P1
	frames: int
	travel_px: float
	r2: float
	low_confidence: bool
	min_mps: float | None = None  # slowest and fastest stretch of the pass (only with extremes=True)
	max_mps: float | None = None


def _window_slopes(t: np.ndarray, pos: np.ndarray, window_s: float) -> list[float]:
	"""Least-squares slope over every run of samples spanning window_s, via running sums."""
	n = len(t)
	ct, cp = np.concatenate(([0.0], np.cumsum(t))), np.concatenate(([0.0], np.cumsum(pos)))
	ctt, ctp = np.concatenate(([0.0], np.cumsum(t * t))), np.concatenate(([0.0], np.cumsum(t * pos)))
	slopes, j = [], 0
	for i in range(n):
		while j < n and t[j] - t[i] <= window_s + 1e-9:
			j += 1
		k = j - i
		if k >= MIN_WINDOW_SAMPLES and t[j - 1] - t[i] >= 0.8 * window_s:
			st, sp = ct[j] - ct[i], cp[j] - cp[i]
			den = (ctt[j] - ctt[i]) - st * st / k
			if den > 0:
				slopes.append(((ctp[j] - ctp[i]) - st * sp / k) / den)
		if j == n:
			break  # later windows would only be shorter
	return slopes


def fit_speed(samples: Sequence[Sample], cal: Calibration, min_frames: int = 6, min_travel_frac: float = 0.15, extremes: bool = False) -> SpeedResult | None:
	usable = [s for s in samples if s.usable]
	if len(usable) < min_frames:
		return None
	t = np.array([s.t_ns for s in usable], dtype=np.float64) / 1e9
	pos = np.array([cal.along(s.centroid) for s in usable], dtype=np.float64)
	travel = float(pos.max() - pos.min())
	if travel < min_travel_frac * cal.length_px:
		return None
	slope, intercept = np.polyfit(t - t[0], pos, 1)
	resid = pos - (slope * (t - t[0]) + intercept)
	ss_tot = float(((pos - pos.mean()) ** 2).sum())
	r2 = 1.0 - float((resid ** 2).sum()) / ss_tot if ss_tot > 0 else 0.0
	mps = abs(float(slope)) * cal.m_per_px
	direction = 1 if slope >= 0 else -1
	lo = hi = None
	if extremes:
		speeds = [max(0.0, w * direction) * cal.m_per_px for w in _window_slopes(t - t[0], pos, PEAK_WINDOW_S)]
		lo, hi = (min(speeds), max(speeds)) if speeds else (mps, mps)
	return SpeedResult(
		mps=mps,
		direction=direction,
		frames=len(usable),
		travel_px=travel,
		r2=r2,
		low_confidence=r2 < LOW_CONFIDENCE_R2 or len(usable) < CONFIDENT_FRAMES,
		min_mps=lo,
		max_mps=hi,
	)


LIVE_WINDOW_S = 2.0


def live_speed(samples: Sequence[Sample], cal: Calibration, window_s: float = LIVE_WINDOW_S) -> SpeedResult | None:
	"""Speed over the last window_s seconds only: cheap per frame and follows speed changes."""
	if not samples:
		return None
	cutoff = samples[-1].t_ns - int(window_s * 1e9)
	start = len(samples)
	while start > 0 and samples[start - 1].t_ns >= cutoff:
		start -= 1
	return fit_speed(samples[start:], cal)


def direction_label(direction: int, cal: Calibration) -> str:
	ux, uy = cal.unit_vec
	if abs(ux) >= abs(uy):
		return "L→R" if direction * ux > 0 else "R→L"
	return "toward P2" if direction > 0 else "toward P1"


def format_speed(mps: float, unit: str) -> str:
	return f"{mps * MPS_TO[unit]:.1f} {unit}"
