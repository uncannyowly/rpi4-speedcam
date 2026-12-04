"""Saved configuration: hot spots, calibration and settings (config.json)."""
from __future__ import annotations

import dataclasses
import json
import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .geometry import MPS_TO, Calibration, Point, validate_polygon

# setting name -> (type, min, max); unit is checked separately
SETTING_LIMITS = {
	"min_object_px": (int, 10, 200000),
	"sensitivity": (int, 1, 100),
	"min_log_speed_mps": (float, 0.0, 100.0),
	"fps": (int, 5, 80),
	"stream_fps": (int, 1, 30),
	"speed_limit_mps": (float, 1.0, 60.0),
	"speed_buffer_mps": (float, 0.0, 10.0),
	"creeper_max_mps": (float, 0.0, 30.0),
	"report_floor_mps": (float, 0.0, 20.0),
	"keep_days": (int, 7, 3650),  # floors: a typo can't let tonight's cleanup delete months of snapshots
	"keep_speeder_days": (int, 30, 3650),
}
# text setting name -> pattern the stripped value must fully match
TEXT_SETTINGS = {
	"site_title": r"[^\x00-\x1f\x7f]{1,60}",
	"weather_entity": r"weather\.[a-z0-9_]{1,60}",
	# user@host:path for rsync; never starts with "-", so it can't smuggle in an ssh option
	"publish_target": r"|[a-z_][a-z0-9_-]{0,31}@[A-Za-z0-9.-]{1,253}:[A-Za-z0-9._/-]{0,200}",
}
BOOL_SETTINGS = {"publish_nightly"}
COORD_SETTINGS = {"lat": 90.0, "lon": 180.0}  # None (or "") means not set


@dataclass
class Settings:
	unit: str = "mph"
	min_object_px: int = 1500
	sensitivity: int = 50
	min_log_speed_mps: float = 0.5
	fps: int = 30  # measured: 60 held only while the Pi was not throttling; raise it in Settings with good power
	stream_fps: int = 15  # live view rate, separate from the camera rate (can't exceed it)
	speed_limit_mps: float = 11.176  # 25 mph, the posted limit
	speed_buffer_mps: float = 1.34112  # 3 mph: the report's Speeders are faster than limit + buffer (28)
	creeper_max_mps: float = 4.4704  # 10 mph: the report's Creepers drive this fast or slower
	report_floor_mps: float = 2.2352  # 5 mph: slower passes are people walking or cars parking
	keep_days: int = 30  # snapshots
	keep_speeder_days: int = 365  # snapshots of speeders
	site_title: str = "Golden Eagle Speed Cam"
	weather_entity: str = "weather.home"
	lat: float | None = None
	lon: float | None = None
	publish_nightly: bool = False
	publish_target: str = ""

	@property
	def var_threshold(self) -> float:
		return 8 + (100 - self.sensitivity) * 0.4


@dataclass(frozen=True)
class CalCheck:
	"""A test drive past the camera at a known speed, for the report."""
	date: str  # YYYY-MM-DD
	driven: float  # speed driven (from a GPS app), in unit
	measured: float  # what the camera read, in unit
	unit: str


@dataclass
class Config:
	hotspots: list[list[Point]] = field(default_factory=list)
	calibration: Calibration | None = None
	settings: Settings = field(default_factory=Settings)
	cal_check: CalCheck | None = None


def config_to_json(cfg: Config) -> dict:
	cal = cfg.calibration
	return {
		"hotspots": [[list(p) for p in poly] for poly in cfg.hotspots],
		"calibration": None if cal is None else {"p1": list(cal.p1), "p2": list(cal.p2), "distance_m": cal.distance_m},
		"settings": dataclasses.asdict(cfg.settings),
		"cal_check": None if cfg.cal_check is None else dataclasses.asdict(cfg.cal_check),
	}


def _from_json(data) -> Config:
	"""Build a Config through the same checks the web page's updates go through."""
	if not isinstance(data, dict):
		raise ValueError("expected a JSON object")
	update = dict(data)
	cal = update.get("calibration")
	if isinstance(cal, dict):
		if "distance_m" not in cal:
			raise ValueError("calibration is missing distance_m")
		update["calibration"] = {"p1": cal.get("p1"), "p2": cal.get("p2"), "distance": cal["distance_m"], "unit": "m"}
	return apply_update(Config(), update)


def load_config(path: Path) -> Config:
	"""Load config.json; raise ValueError with a readable reason if it is damaged or invalid."""
	path = Path(path)
	if not path.exists():
		return Config()
	try:
		return _from_json(json.loads(path.read_text()))
	except (ValueError, TypeError, KeyError) as e:
		raise ValueError(f"{path} is invalid: {e}. Fix it or delete it to start fresh.") from None


def save_config(cfg: Config, path: Path) -> None:
	path = Path(path)
	tmp = path.with_name(path.name + ".tmp")
	tmp.write_text(json.dumps(config_to_json(cfg), indent=2))
	os.replace(tmp, path)


def _settings_update(current: Settings, update) -> Settings:
	if not isinstance(update, dict):
		raise ValueError("settings must be an object")
	values = dataclasses.asdict(current)
	for key, value in update.items():
		if key == "unit":
			if value not in MPS_TO:
				raise ValueError(f"unknown speed unit {value!r} (use {' or '.join(MPS_TO)})")
			values["unit"] = value
		elif key in SETTING_LIMITS:
			kind, lo, hi = SETTING_LIMITS[key]
			try:
				v = kind(value)
			except (TypeError, ValueError):
				raise ValueError(f"{key} must be a number") from None
			if not lo <= v <= hi:
				raise ValueError(f"{key} must be between {lo} and {hi}")
			values[key] = v
		elif key in TEXT_SETTINGS:
			if not isinstance(value, str):
				raise ValueError(f"{key} must be text")
			v = value.strip()
			if not re.fullmatch(TEXT_SETTINGS[key], v):
				raise ValueError(f"{key} is not valid: {v!r}")
			values[key] = v
		elif key in BOOL_SETTINGS:
			if not isinstance(value, bool):
				raise ValueError(f"{key} must be true or false")
			values[key] = value
		elif key in COORD_SETTINGS:
			values[key] = _coord(key, value, COORD_SETTINGS[key])
		else:
			raise ValueError(f"unknown setting {key!r}")
	if values["creeper_max_mps"] >= values["speed_limit_mps"]:
		raise ValueError("creeper_max_mps must be below the speed limit")
	if values["keep_speeder_days"] < values["keep_days"]:
		raise ValueError("keep_speeder_days must be at least keep_days (speeders' snapshots are kept longer)")
	return Settings(**values)


def _coord(key: str, value, bound: float) -> float | None:
	if value is None or value == "":
		return None
	if isinstance(value, bool):
		raise ValueError(f"{key} must be a number")
	try:
		v = float(value)
	except (TypeError, ValueError):
		raise ValueError(f"{key} must be a number") from None
	if not -bound <= v <= bound:
		raise ValueError(f"{key} must be between {-bound:g} and {bound:g}")
	return v


def _cal_check(c) -> CalCheck | None:
	if c is None:
		return None
	if not isinstance(c, dict):
		raise ValueError("cal_check must be an object or null")
	try:
		day = date.fromisoformat(str(c.get("date")))
	except ValueError:
		raise ValueError("cal_check date must be YYYY-MM-DD") from None
	if day > date.today():
		raise ValueError("cal_check date can't be in the future")
	speeds = []
	for name in ("driven", "measured"):
		v = c.get(name)
		if isinstance(v, bool):
			raise ValueError(f"cal_check {name} must be a number")
		try:
			v = float(v)
		except (TypeError, ValueError):
			raise ValueError(f"cal_check {name} must be a number") from None
		if not 0 < v <= 200:
			raise ValueError(f"cal_check {name} must be above 0 and at most 200")
		speeds.append(v)
	unit = c.get("unit")
	if unit not in MPS_TO:
		raise ValueError(f"cal_check unit must be {' or '.join(MPS_TO)}")
	return CalCheck(day.isoformat(), speeds[0], speeds[1], unit)


def apply_update(cfg: Config, update: dict) -> Config:
	"""Return a new Config with the update applied; raise ValueError and leave cfg alone on bad input."""
	if not isinstance(update, dict):
		raise ValueError("update must be an object")
	hotspots, calibration, settings, cal_check = cfg.hotspots, cfg.calibration, cfg.settings, cfg.cal_check
	if "hotspots" in update:
		if not isinstance(update["hotspots"], list):
			raise ValueError("hotspots must be a list of shapes")
		hotspots = [validate_polygon(poly) for poly in update["hotspots"]]
	if "calibration" in update:
		c = update["calibration"]
		if c is None:
			calibration = None
		elif isinstance(c, dict):
			calibration = Calibration.from_input(c.get("p1"), c.get("p2"), c.get("distance"), c.get("unit"))
		else:
			raise ValueError("calibration must be an object or null")
	if "settings" in update:
		settings = _settings_update(settings, update["settings"])
	if "cal_check" in update:
		cal_check = _cal_check(update["cal_check"])
	unknown = set(update) - {"hotspots", "calibration", "settings", "cal_check"}
	if unknown:
		raise ValueError(f"unknown field(s): {', '.join(sorted(unknown))}")
	return Config(hotspots=[list(p) for p in hotspots], calibration=calibration, settings=settings, cal_check=cal_check)
