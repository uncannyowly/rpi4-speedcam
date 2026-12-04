"""Weather from Home Assistant, recorded with every pass.

The token lives only in ~/speedcam/secrets.json and in the Authorization header; it never
appears in a status, an error message or a repr. If Home Assistant is down, passes simply
get no weather; the camera never waits on it for more than the request timeout, and that
happens on the poller's own thread.
"""
from __future__ import annotations

import json
import threading
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError

WEATHER_LABELS = {
	"sunny": "sunny",
	"clear-night": "clear",
	"partlycloudy": "partly cloudy",
	"cloudy": "cloudy",
	"fog": "fog",
	"rainy": "rain",
	"pouring": "heavy rain",
	"lightning": "lightning",
	"lightning-rainy": "storms",
	"hail": "hail",
	"snowy": "snow",
	"snowy-rainy": "sleet",
	"windy": "windy",
	"windy-variant": "windy",
	"exceptional": "unusual",
}
WEATHER_GROUPS = ["clear", "cloudy", "rain", "fog", "snow/ice", "unknown"]
_GROUP = {
	"sunny": "clear", "clear-night": "clear",
	"partlycloudy": "cloudy", "cloudy": "cloudy", "windy": "cloudy", "windy-variant": "cloudy",
	"rainy": "rain", "pouring": "rain", "lightning": "rain", "lightning-rainy": "rain",
	"fog": "fog",
	"snowy": "snow/ice", "snowy-rainy": "snow/ice", "hail": "snow/ice",
}
TIMEOUT_S = 10


def condition_group(condition: str) -> str:
	return _GROUP.get(condition, "unknown")


@dataclass(frozen=True)
class Reading:
	condition: str  # Home Assistant condition, "" if unknown
	temp: float | None
	temp_unit: str
	time: datetime  # naive local, when Home Assistant last updated it


def load_secrets(path: Path) -> dict:
	"""{"ha_url": ..., "ha_token": ...}; {} if the file is missing or damaged."""
	try:
		data = json.loads(Path(path).read_text())
	except (OSError, ValueError):
		return {}
	if not isinstance(data, dict):
		return {}
	return {k: v.strip() if isinstance(v, str) else v for k, v in data.items()}  # a pasted token often ends in a newline


def _local(iso: str) -> datetime:
	return datetime.fromisoformat(iso).astimezone().replace(tzinfo=None)


def _utc_iso(when: datetime) -> str:
	return when.astimezone(UTC).isoformat(timespec="seconds")  # naive means local


def _reading(state: dict) -> Reading:
	condition = state.get("state") or ""
	if condition in ("unavailable", "unknown"):
		condition = ""
	attrs = state.get("attributes") or {}
	temp = None
	if condition and attrs.get("temperature") is not None:
		try:
			temp = float(attrs["temperature"])
		except (TypeError, ValueError):
			temp = None
	unit = str(attrs.get("temperature_unit", "")) if temp is not None else ""
	return Reading(condition, temp, unit, _local(state["last_updated"]))


def describe_error(e: Exception, secret: str = "") -> str:
	"""A short reason for Settings and logs; the token is scrubbed out of anything that quotes it."""
	if isinstance(e, HTTPError):
		hint = " (check the token)" if e.code in (401, 403) else ""
		return f"HTTP {e.code}{hint}"
	text = str(e.reason) if isinstance(e, URLError) else f"{type(e).__name__}: {e}"
	for s in {secret, secret.strip(), repr(secret)[1:-1]} - {""}:
		text = text.replace(s, "[token]")
	return text


class HomeAssistant:
	def __init__(self, url: str, token: str, get: Callable[[str], object] | None = None):
		self.url = url.strip().rstrip("/")
		self._token = token.strip()
		self._get = get or self._http_get

	def __repr__(self) -> str:
		return f"HomeAssistant({self.url!r})"

	def secret(self) -> str:
		"""The token, only so error text can be scrubbed of it."""
		return self._token

	def _http_get(self, path: str):
		req = urllib.request.Request(self.url + path, headers={"Authorization": f"Bearer {self._token}"})
		with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
			return json.loads(r.read().decode("utf-8"))

	def state(self, entity: str) -> Reading:
		return _reading(self._get(f"/api/states/{urllib.parse.quote(entity)}"))

	def location(self) -> tuple[float, float]:
		c = self._get("/api/config")
		return float(c["latitude"]), float(c["longitude"])

	def history(self, entity: str, start: datetime, end: datetime) -> list[Reading]:
		query = urllib.parse.urlencode({"end_time": _utc_iso(end), "filter_entity_id": entity, "significant_changes_only": "0"})
		data = self._get(f"/api/history/period/{urllib.parse.quote(_utc_iso(start))}?{query}")
		readings = []
		for series in data or []:
			for state in series:
				try:
					readings.append(_reading(state))
				except (KeyError, TypeError, ValueError):
					continue
		return sorted(readings, key=lambda r: r.time)


class WeatherPoller:
	"""Keeps the latest weather; a pass uses it only while it is fresh."""

	def __init__(self, ha: HomeAssistant | None, entity: Callable[[], str], interval_s: float = 600,
			max_age_s: float = 1800, clock: Callable[[], datetime] = datetime.now):
		self.ha = ha
		self._entity = entity
		self.interval_s = interval_s
		self.max_age_s = max_age_s
		self._clock = clock
		self._lock = threading.Lock()
		self._reading: Reading | None = None
		self._fetched: datetime | None = None
		self._stop = threading.Event()
		self._status = {"state": "not set up", "detail": "", "checked": None} if ha is None else \
			{"state": "error", "detail": "Not checked yet.", "checked": None}

	@property
	def status(self) -> dict:
		with self._lock:
			return dict(self._status)

	def poll_once(self) -> None:
		if self.ha is None:
			return
		now = self._clock()
		try:
			reading = self.ha.state(self._entity())
		except Exception as e:  # anything from the network or a bad reply; never crash the poller
			detail = describe_error(e, self.ha.secret())
			with self._lock:
				self._status = {"state": "error", "detail": detail, "checked": now.isoformat(timespec="seconds")}
			return
		with self._lock:
			self._reading, self._fetched = reading, now
			self._status = {"state": "connected", "detail": "", "checked": now.isoformat(timespec="seconds")}

	def latest(self, now: datetime) -> Reading | None:
		with self._lock:
			if self._reading is None or self._fetched is None:
				return None
			if (now - self._fetched).total_seconds() > self.max_age_s:
				return None
			return self._reading

	def start(self) -> None:
		if self.ha is None:
			return
		threading.Thread(target=self._run, daemon=True, name="weather").start()

	def _run(self) -> None:
		while not self._stop.is_set():
			self.poll_once()
			self._stop.wait(self.interval_s)

	def stop(self) -> None:
		self._stop.set()
