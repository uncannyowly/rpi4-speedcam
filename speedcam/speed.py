"""Speed of a tracked object along the calibration line."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .geometry import MPS_TO, Calibration, Point

LOW_CONFIDENCE_R2 = 0.97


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


def fit_speed(samples: Sequence[Sample], cal: Calibration, min_frames: int = 6, min_travel_frac: float = 0.15) -> SpeedResult | None:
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
	return SpeedResult(
		mps=abs(float(slope)) * cal.m_per_px,
		direction=1 if slope >= 0 else -1,
		frames=len(usable),
		travel_px=travel,
		r2=r2,
		low_confidence=r2 < LOW_CONFIDENCE_R2,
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
