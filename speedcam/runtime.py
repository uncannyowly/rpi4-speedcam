"""State shared between the capture loop and the web server."""
from __future__ import annotations

import queue
import threading
import time
from datetime import datetime
from pathlib import Path

from .config import Config, apply_update, save_config
from .correction import factors
from .store import DetectionStore
from .sun import daypart
from .weather import WEATHER_LABELS


class Runtime:
	def __init__(self, cfg: Config, config_path: Path, store: DetectionStore, weather=None):
		self.cfg = cfg
		self.config_path = Path(config_path)
		self.store = store
		self.weather = weather  # WeatherPoller, or None when Home Assistant isn't set up
		self.jobs = None  # Jobs (the report's publish process), set by __main__
		self.cars = None  # CarService (repeat cars), set by __main__
		self.road_busy_at = float("-inf")  # monotonic time of the newest frame with a tracked object
		self.store.set_rules(cfg.settings)
		self.store.set_corrections(factors(cfg.cal_checks))
		self.status = {"fps": 0.0, "objects": 0, "dropped": 0, "dropped_busy": 0}
		self._lock = threading.Lock()
		self._frame = threading.Condition()
		self._jpeg = b""
		self._seq = 0
		self._version = 0
		self._subs: set[queue.Queue] = set()

	def road_quiet(self, quiet_s: float, now: float | None = None) -> bool:
		"""No object in view now, nor for the last quiet_s seconds: background work may run."""
		now = time.monotonic() if now is None else now
		return self.status.get("objects", 0) == 0 and now - self.road_busy_at >= quiet_s

	@property
	def config_version(self) -> int:
		return self._version

	def update_config(self, update: dict) -> Config:
		with self._lock:
			new = apply_update(self.cfg, update)
			save_config(new, self.config_path)
			self.cfg = new
			self.store.set_rules(new.settings)
			self.store.set_corrections(factors(new.cal_checks))
			self._version += 1
			return new

	def pass_context(self, when: datetime) -> dict[str, str]:
		"""Weather and time of day for a pass; "" for anything unknown."""
		ctx = {"weather": "", "temp": "", "temp_unit": "", "daypart": ""}
		reading = self.weather.latest(when) if self.weather is not None else None
		if reading is not None and reading.condition:
			ctx["weather"] = reading.condition
			if reading.temp is not None:
				ctx["temp"], ctx["temp_unit"] = f"{reading.temp:g}", reading.temp_unit
		s = self.cfg.settings
		if s.lat is not None and s.lon is not None:
			ctx["daypart"] = daypart(when, s.lat, s.lon)
		return ctx

	def weather_summary(self, now: datetime | None = None) -> dict | None:
		"""Current weather for the page's camera overlay, or None."""
		reading = self.weather.latest(now or datetime.now()) if self.weather is not None else None
		if reading is None or not reading.condition:
			return None
		return {"condition": reading.condition, "label": WEATHER_LABELS.get(reading.condition, reading.condition),
			"temp": reading.temp, "temp_unit": reading.temp_unit}

	def set_jpeg(self, data: bytes) -> None:
		with self._frame:
			self._jpeg = data
			self._seq += 1
			self._frame.notify_all()

	def wait_jpeg(self, last_seq: int, timeout: float) -> tuple[int, bytes]:
		with self._frame:
			self._frame.wait_for(lambda: self._seq != last_seq, timeout)
			return self._seq, self._jpeg

	def publish(self, kind: str, data: dict) -> None:
		with self._lock:
			subs = list(self._subs)
		for q in subs:
			try:
				q.put_nowait((kind, data))
			except queue.Full:
				pass  # a stalled viewer misses events rather than blocking capture

	def subscribe(self) -> queue.Queue:
		q: queue.Queue = queue.Queue(maxsize=100)
		with self._lock:
			self._subs.add(q)
		return q

	def unsubscribe(self, q: queue.Queue) -> None:
		with self._lock:
			self._subs.discard(q)
