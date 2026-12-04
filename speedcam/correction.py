"""Speed corrections from calibration checks: test drives past the camera at a known speed.

Each direction is in its own lane, at its own distance from the camera, so each gets its own
factor: the average of driven / measured over that direction's checks that are on. The log
keeps the camera's raw readings; everything that shows or judges a speed multiplies by the
factor, so a new check re-corrects every pass already logged.
"""
from __future__ import annotations

from collections.abc import Iterable

from .config import CalCheck
from .geometry import MPS_TO


def _in_use(checks: Iterable[CalCheck]) -> dict[str, list[CalCheck]]:
	out: dict[str, list[CalCheck]] = {}
	for c in checks:
		if c.use and c.direction:
			out.setdefault(c.direction, []).append(c)
	return out


def factors(checks: Iterable[CalCheck]) -> dict[str, float]:
	"""Direction -> correction factor, for directions with at least one check on."""
	return {d: sum(c.driven / c.measured for c in cs) / len(cs) for d, cs in _in_use(checks).items()}


def drives(checks: Iterable[CalCheck]) -> dict[str, int]:
	"""Direction -> how many checks that are on back its factor."""
	return {d: len(cs) for d, cs in _in_use(checks).items()}


def factor(direction: str, f: dict[str, float]) -> float:
	return f.get(direction, 1.0)


def correct_row(row: dict, f: dict[str, float]) -> dict:
	"""A copy of a logged row with its speeds corrected for its direction. A row with no
	factor, or one it can't read, comes back as an unchanged copy."""
	out = dict(row)
	k = factor(row.get("direction") or "", f)
	if k == 1.0:
		return out
	try:
		to_unit = MPS_TO[row["unit"]]
		mps = float(row["speed_mps"]) * k
		lo = row.get("speed_min") or ""
		hi = row.get("speed_max") or ""
		lo = f"{float(lo) * k:.1f}" if lo else ""
		hi = f"{float(hi) * k:.1f}" if hi else ""
	except (KeyError, TypeError, ValueError):
		return out
	out.update(speed_mps=f"{mps:.3f}", speed=f"{mps * to_unit:.1f}", speed_min=lo, speed_max=hi)
	return out
