"""Where the sun is, worked out locally (no outside service), for labeling passes by time of day.

Uses NOAA's general solar position equations, good to well under a degree, which is plenty
to tell day from dusk.
"""
from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

SUNRISE_DEG = -0.833  # sun's upper edge on the horizon, with refraction
CIVIL_DEG = -6.0  # end of civil twilight


def sun_elevation(when: datetime, lat: float, lon: float) -> float:
	"""Sun's elevation in degrees. A naive `when` is local time, like the detection log."""
	t = when.astimezone(UTC)
	days = 366 if t.year % 4 == 0 and (t.year % 100 != 0 or t.year % 400 == 0) else 365
	hour = t.hour + t.minute / 60 + t.second / 3600
	g = 2 * math.pi / days * (t.timetuple().tm_yday - 1 + (hour - 12) / 24)
	eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
		- 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
	decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
		- 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
		- 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
	solar_minutes = hour * 60 + eqtime + 4 * lon
	ha = math.radians(solar_minutes / 4 - 180)
	phi = math.radians(lat)
	cos_zenith = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(ha)
	return 90 - math.degrees(math.acos(max(-1.0, min(1.0, cos_zenith))))


def daypart(when: datetime, lat: float, lon: float) -> str:
	""""day", "dawn", "dusk" or "night" (civil twilight counts as dawn or dusk)."""
	e = sun_elevation(when, lat, lon)
	if e > SUNRISE_DEG:
		return "day"
	if e < CIVIL_DEG:
		return "night"
	return "dawn" if sun_elevation(when + timedelta(minutes=5), lat, lon) > e else "dusk"
