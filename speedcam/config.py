"""Saved configuration: hot spots, calibration and settings (config.json)."""
from __future__ import annotations

import dataclasses
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .geometry import MPS_TO, Calibration, Point, validate_polygon

# setting name -> (type, min, max); unit is checked separately
SETTING_LIMITS = {
	"min_object_px": (int, 10, 200000),
	"sensitivity": (int, 1, 100),
	"min_log_speed_mps": (float, 0.0, 100.0),
	"fps": (int, 5, 80),
	"stream_fps": (int, 1, 30),
}


@dataclass
class Settings:
	unit: str = "mph"
	min_object_px: int = 1500
	sensitivity: int = 50
	min_log_speed_mps: float = 0.5
	fps: int = 30  # measured: 60 held only while the Pi was not throttling; raise it in Settings with good power
	stream_fps: int = 15  # live view rate, separate from the camera rate (can't exceed it)

	@property
	def var_threshold(self) -> float:
		return 8 + (100 - self.sensitivity) * 0.4


@dataclass
class Config:
	hotspots: list[list[Point]] = field(default_factory=list)
	calibration: Calibration | None = None
	settings: Settings = field(default_factory=Settings)


def config_to_json(cfg: Config) -> dict:
	cal = cfg.calibration
	return {
		"hotspots": [[list(p) for p in poly] for poly in cfg.hotspots],
		"calibration": None if cal is None else {"p1": list(cal.p1), "p2": list(cal.p2), "distance_m": cal.distance_m},
		"settings": dataclasses.asdict(cfg.settings),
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
		else:
			raise ValueError(f"unknown setting {key!r}")
	return Settings(**values)


def apply_update(cfg: Config, update: dict) -> Config:
	"""Return a new Config with the update applied; raise ValueError and leave cfg alone on bad input."""
	if not isinstance(update, dict):
		raise ValueError("update must be an object")
	hotspots, calibration, settings = cfg.hotspots, cfg.calibration, cfg.settings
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
	unknown = set(update) - {"hotspots", "calibration", "settings"}
	if unknown:
		raise ValueError(f"unknown field(s): {', '.join(sorted(unknown))}")
	return Config(hotspots=[list(p) for p in hotspots], calibration=calibration, settings=settings)
