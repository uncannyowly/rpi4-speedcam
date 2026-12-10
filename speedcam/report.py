"""Speeder report numbers for a date range, read from the detection log.

Vehicles are passes at or above the report floor (slower ones are people walking or cars
parking). Speed figures use confident passes only; vehicle counts include every vehicle.
"""
from __future__ import annotations

import csv
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import Settings
from .correction import factor
from .geometry import MPS_TO
from .rules import in_creepersville, in_speederland, is_confident, is_excessive, is_under_line, is_vehicle
from .weather import WEATHER_GROUPS, condition_group

DAYPARTS = ["dawn", "day", "dusk", "night"]
WORST_N = 6
MAX_SPAN_DAYS = 366
PRESETS = ("7d", "30d", "this-month", "last-month")


@dataclass(frozen=True, slots=True)
class Pass:
	time: datetime
	mps: float  # average over the pass
	min_mps: float  # slowest half second
	max_mps: float  # fastest half second
	direction: str
	confident: bool
	weather: str
	temp: float | None
	temp_unit: str
	daypart: str
	snapshot: str
	bbox: tuple[int, int, int, int] | None
	factor: float = 1.0  # the calibration-check correction already applied to the speeds


def _parse(row: dict, factors: dict[str, float] | None = None) -> Pass | None:
	if None in row or None in row.values():
		return None  # missing or extra fields: a line the camera was still writing, or a damaged one
	try:
		t = datetime.fromisoformat(row["time"])
		mps = float(row["speed_mps"])
		k = MPS_TO.get(row.get("unit") or "", 0)
		lo = float(row["speed_min"]) / k if row.get("speed_min") and k else mps
		hi = float(row["speed_max"]) / k if row.get("speed_max") and k else mps
		temp = float(row["temp"]) if row.get("temp") else None
		bbox = None
		if row.get("bbox"):
			parts = tuple(int(v) for v in row["bbox"].split())
			if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
				bbox = parts
	except (KeyError, TypeError, ValueError, AttributeError):
		return None  # damaged, or a line the camera was still writing
	direction = row.get("direction") or ""
	k = factor(direction, factors or {})
	return Pass(t, mps * k, lo * k, hi * k, direction, is_confident(row), row.get("weather") or "",
		temp, row.get("temp_unit") or "", row.get("daypart") or "", row.get("snapshot") or "", bbox, k)


def pass_from_row(row: dict) -> Pass | None:
	"""A logged row as a Pass, or None if it is damaged."""
	return _parse(row)


def read_passes(csv_path: Path, start: datetime, end: datetime, problems: list[str] | None = None,
		factors: dict[str, float] | None = None, removed: frozenset[str] = frozenset()) -> list[Pass]:
	"""Passes with start <= time < end, speeds corrected by `factors` (direction -> factor, from
	the calibration checks). A damaged line is skipped; a missing log or a parse error that stops
	the reader is added to `problems` (when given) so callers can refuse to act on a short read.
	Passes whose snapshot is in `removed` (removed from the Gallery) are left out."""
	csv_path = Path(csv_path)
	if not csv_path.exists():
		if problems is not None:
			problems.append(f"The detection log ({csv_path.name}) is missing.")
		return []
	out = []
	# rows carry ISO times, so a string compare skips rows outside the range without parsing them
	lo, hi = start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")
	with open(csv_path, newline="", encoding="utf-8-sig", errors="replace") as f:
		reader = csv.DictReader(f)
		try:
			for row in reader:
				t = row.get("time") or ""
				if not lo <= t[:19] < hi:
					continue
				p = _parse(row, factors)
				if p is not None and start <= p.time < end and p.snapshot not in removed:
					out.append(p)
		except csv.Error as e:
			if problems is not None:
				problems.append(f"The detection log is damaged near line {reader.line_num} ({e}).")
	return out


@dataclass
class Bucket:
	vehicles: int = 0  # passes at or above the floor, any confidence
	confident: int = 0  # of those, confident readings
	speeders: int = 0  # confident readings by Speeders (over the limit plus the buffer)
	creepers: int = 0  # confident readings by Creepers (10 mph or under)
	sum_mps: float = 0.0  # over confident readings

	@property
	def pct(self) -> float | None:
		"""Share of confident readings by Speeders, in percent, unrounded (the page rounds once)."""
		return 100 * self.speeders / self.confident if self.confident else None

	@property
	def creeper_pct(self) -> float | None:
		"""Share of confident readings by Creepers, in percent, unrounded."""
		return 100 * self.creepers / self.confident if self.confident else None

	@property
	def middle_pct(self) -> float | None:
		"""Share of confident readings in between Creepers and Speeders, unrounded."""
		return 100 * (self.confident - self.speeders - self.creepers) / self.confident if self.confident else None

	@property
	def avg_mps(self) -> float | None:
		return self.sum_mps / self.confident if self.confident else None

	def add(self, p: Pass, s: Settings) -> None:
		self.vehicles += 1
		if p.confident:
			self.confident += 1
			self.sum_mps += p.mps
			if in_speederland(p.mps, s):
				self.speeders += 1
			elif in_creepersville(p.mps, s):
				self.creepers += 1


@dataclass
class Report:
	start: date
	end: date
	settings: Settings
	total: Bucket
	left_out_slow: int
	low_confidence: int
	excessive: int
	under_pct: float | None  # share of confident readings under the limit plus 5, unrounded
	top: Pass | None
	by_hour: list[Bucket]
	by_daypart: dict[str, Bucket]
	weekday: Bucket
	weekend: Bucket
	by_direction: dict[str, Bucket]
	by_weather: dict[str, Bucket]
	by_day: list[tuple[date, Bucket]]
	worst: list[Pass]  # the fastest confident passes with a picture you can see
	worst_dark: int = 0  # passes skipped while filling worst because their picture is too dark


def build_report(passes: list[Pass], settings: Settings, start: date, end: date,
		dark: Callable[[Pass], bool] | None = None) -> Report:
	"""dark(p): the pass's picture is too dark to see; such passes stay off `worst` (and still count
	everywhere else). Only passes faster than the last card are asked about."""
	s = settings
	total, weekday, weekend = Bucket(), Bucket(), Bucket()
	by_hour = [Bucket() for _ in range(24)]
	by_daypart = {k: Bucket() for k in DAYPARTS}
	by_direction: dict[str, Bucket] = {}
	by_weather = {g: Bucket() for g in WEATHER_GROUPS}
	days = {start + timedelta(days=i): Bucket() for i in range((end - start).days + 1)}
	left_out = low = excessive = 0
	confident = []
	for p in passes:
		day = p.time.date()
		if day not in days:
			continue
		if not is_vehicle(p.mps, s):
			left_out += 1
			continue
		for b in (total, by_hour[p.time.hour], by_daypart.setdefault(p.daypart or "unknown", Bucket()),
				weekend if p.time.weekday() >= 5 else weekday, by_direction.setdefault(p.direction or "unknown", Bucket()),
				by_weather[condition_group(p.weather)], days[day]):
			b.add(p, s)
		if p.confident:
			confident.append(p)
			excessive += is_excessive(p.mps, s)
		else:
			low += 1
	ranked = sorted(confident, key=lambda p: p.mps, reverse=True)
	worst: list[Pass] = []
	skipped = 0
	for p in ranked:
		if len(worst) == WORST_N:
			break
		if dark is not None and dark(p):
			skipped += 1
		else:
			worst.append(p)
	under = sum(is_under_line(p.mps, s) for p in confident)
	return Report(start, end, s, total, left_out, low, excessive, 100 * under / len(confident) if confident else None,
		ranked[0] if ranked else None, by_hour, by_daypart, weekday, weekend, by_direction, by_weather,
		list(days.items()), worst, skipped)


@dataclass(frozen=True)
class DayFigures:
	"""One day's numbers for the report calendar's card."""
	day: date
	bucket: Bucket
	top: Pass | None  # the fastest confident reading
	slowest: Pass | None  # the slowest confident reading (at or above the floor, like every figure)
	photo: Pass | None  # the fastest confident Speeder whose picture isn't too dark
	top_dark: bool  # the top pass was a Speeder whose picture is too dark


def day_figures(passes: list[Pass], settings: Settings, first: date, last: date,
		dark: Callable[[Pass], bool] | None = None) -> dict[date, DayFigures]:
	"""Figures for each day from first to last that had a vehicle. dark(p) is asked about the
	day's Speeders, fastest first, only until one can be seen."""
	s = settings
	days: dict[date, tuple[Bucket, list[Pass]]] = {}
	for p in passes:
		d = p.time.date()
		if not first <= d <= last or not is_vehicle(p.mps, s):
			continue
		bucket, confident = days.setdefault(d, (Bucket(), []))
		bucket.add(p, s)
		if p.confident:
			confident.append(p)
	out = {}
	for d in sorted(days):
		bucket, confident = days[d]
		ranked = sorted(confident, key=lambda p: p.mps, reverse=True)
		speeders = [p for p in ranked if in_speederland(p.mps, s)]  # the first, if any, is the top pass
		photo = next((p for p in speeders if dark is None or not dark(p)), None)
		out[d] = DayFigures(d, bucket, ranked[0] if ranked else None, ranked[-1] if ranked else None, photo,
			bool(speeders) and photo is not speeders[0])
	return out


@dataclass(frozen=True)
class CalendarMonth:
	"""The month a report page's calendar shows. Days after `last` (the pages' last day) stay plain."""
	month: date  # its first day
	days: dict[date, DayFigures]
	last: date
	prev_href: str | None = None  # the nearest earlier month that has a page
	next_href: str | None = None


def resolve_range(preset: str | None, start: str | None, end: str | None, today: date) -> tuple[date, date]:
	"""A preset ("7d", "30d", "this-month", "last-month") or two ISO dates; 7d by default."""
	if start or end:
		try:
			a, b = date.fromisoformat(start or ""), date.fromisoformat(end or "")
		except ValueError:
			raise ValueError("Dates must look like 2026-12-03.") from None
		if b < a:
			raise ValueError("The end date is before the start date.")
		if (b - a).days + 1 > MAX_SPAN_DAYS:
			raise ValueError("Pick a range of a year or less.")
		return a, b
	preset = preset or "7d"
	if preset == "7d":
		return today - timedelta(days=6), today
	if preset == "30d":
		return today - timedelta(days=29), today
	if preset == "this-month":
		return today.replace(day=1), today
	if preset == "last-month":
		last = today.replace(day=1) - timedelta(days=1)
		return last.replace(day=1), last
	raise ValueError(f"Unknown range {preset!r}. Use 7d, 30d, this-month or last-month.")
