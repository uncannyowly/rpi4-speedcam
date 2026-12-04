"""Who counts as a vehicle and who counts as a speeder.

Speeds are judged as people see them: the average speed rounded to a whole number in the
display unit. 25.3 mph shows as 25 and is not over a 25 limit; 25.6 shows as 26 and is "+1".
"""
from __future__ import annotations

import math

from .config import Settings
from .geometry import MPS_TO

EXCESSIVE_OVER = 10  # "10 or more over" is the report's excessive tier
UNDER_OVER = 5  # the report's "under 30" share: drivers under the limit plus 5
CONFIDENT_FRAMES = 20  # whole passes run 50+ frames; pieces of a car split by the tree trunk ran 6 to 15


def is_confident(row: dict) -> bool:
	"""Whether a logged pass's speed counts: a clean fit (confidence "ok") followed for at least
	CONFIDENT_FRAMES frames. A car seen for a moment, like half of one split by the tree trunk,
	still counts as a vehicle, just not as a speed. Applied when reading, so older rows logged
	"ok" before this rule are judged the same way."""
	try:
		return row.get("confidence") == "ok" and int(row.get("frames") or 0) >= CONFIDENT_FRAMES
	except (TypeError, ValueError):
		return False


def display_speed(mps: float, unit: str) -> int:
	"""Whole number as shown on the page, rounding halves up like JavaScript's Math.round."""
	return math.floor(mps * MPS_TO[unit] + 0.5)


def limit(s: Settings) -> int:
	return display_speed(s.speed_limit_mps, s.unit)


def over_by(mps: float, s: Settings) -> int:
	return display_speed(mps, s.unit) - limit(s)


def is_speeder(mps: float, s: Settings) -> bool:
	return over_by(mps, s) > 0


def is_excessive(mps: float, s: Settings) -> bool:
	return over_by(mps, s) >= EXCESSIVE_OVER


def speederland_line(s: Settings) -> int:
	"""The report's line: the posted limit plus the buffer (25 + 3 = 28); faster than it is a Speeder."""
	return limit(s) + display_speed(s.speed_buffer_mps, s.unit)


def in_speederland(mps: float, s: Settings) -> bool:
	return display_speed(mps, s.unit) > speederland_line(s)


def under_line(s: Settings) -> int:
	"""The report's steady line (30 mph): the share of drivers under it is a headline tile."""
	return limit(s) + UNDER_OVER


def is_under_line(mps: float, s: Settings) -> bool:
	return display_speed(mps, s.unit) < under_line(s)


def creepersville_line(s: Settings) -> int:
	"""The report's slow line (10 mph): at or under it is a Creeper."""
	return display_speed(s.creeper_max_mps, s.unit)


def in_creepersville(mps: float, s: Settings) -> bool:
	return display_speed(mps, s.unit) <= creepersville_line(s)


def is_vehicle(mps: float, s: Settings) -> bool:
	"""Slower passes are left out of counts and speeds: people walking, cars parking."""
	return mps >= s.report_floor_mps
