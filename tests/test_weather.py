import json
import urllib.request
from datetime import datetime
from urllib.error import URLError

from speedcam.weather import (
	WEATHER_GROUPS, WEATHER_LABELS, HomeAssistant, Reading, WeatherPoller, condition_group, load_secrets,
)


def local(iso: str) -> datetime:
	return datetime.fromisoformat(iso).astimezone().replace(tzinfo=None)


def fake_get(answers: dict, seen: list | None = None):
	def get(path):
		if seen is not None:
			seen.append(path)
		for prefix, answer in answers.items():
			if path.startswith(prefix):
				return answer
		raise AssertionError(f"unexpected path {path}")
	return get


STATE = {"state": "clear-night", "attributes": {"temperature": 58, "temperature_unit": "°F"}, "last_updated": "2026-12-04T01:05:35+00:00"}


def test_state_parses_reading():
	ha = HomeAssistant("http://ha:8123", "T", get=fake_get({"/api/states/weather.home": STATE}))
	assert ha.state("weather.home") == Reading("clear-night", 58.0, "°F", local("2026-12-04T01:05:35+00:00"))


def test_unavailable_state_is_unknown():
	gone = {"state": "unavailable", "attributes": {}, "last_updated": "2026-12-04T01:05:35+00:00"}
	r = HomeAssistant("http://ha:8123", "T", get=fake_get({"/api/states/": gone})).state("weather.home")
	assert (r.condition, r.temp, r.temp_unit) == ("", None, "")


def test_location():
	ha = HomeAssistant("http://ha:8123", "T", get=fake_get({"/api/config": {"latitude": 41.5, "longitude": -87.25}}))
	assert ha.location() == (41.5, -87.25)


def test_history_sorted():
	later = dict(STATE, state="sunny", last_updated="2026-12-03T16:00:00+00:00")
	earlier = dict(STATE, state="rainy", last_updated="2026-12-03T15:00:00+00:00")
	seen = []
	ha = HomeAssistant("http://ha:8123", "T", get=fake_get({"/api/history/period/": [[later, earlier]]}, seen))
	got = ha.history("weather.home", datetime(2026, 12, 3, 8, 0), datetime(2026, 12, 3, 12, 0))
	assert [r.condition for r in got] == ["rainy", "sunny"]
	assert "filter_entity_id=weather.home" in seen[0] and "end_time=" in seen[0]


def test_default_get_sends_bearer_and_timeout(monkeypatch):
	captured = {}

	class Resp:
		def __enter__(self):
			return self

		def __exit__(self, *a):
			return False

		def read(self):
			return json.dumps(STATE).encode()

	def fake_urlopen(req, timeout=None):
		captured["req"], captured["timeout"] = req, timeout
		return Resp()

	monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
	HomeAssistant("http://ha:8123/", "T").state("weather.home")
	assert captured["req"].full_url == "http://ha:8123/api/states/weather.home"
	assert captured["req"].get_header("Authorization") == "Bearer T"
	assert captured["timeout"] == 10


def test_poller_not_set_up():
	p = WeatherPoller(None, lambda: "weather.home")
	p.poll_once()
	assert p.status["state"] == "not set up"
	assert p.latest(datetime.now()) is None


def test_poller_error_never_raises_and_hides_token():
	def broken(path):
		raise URLError("timed out")
	p = WeatherPoller(HomeAssistant("http://ha:8123", "SECRET", get=broken), lambda: "weather.home")
	p.poll_once()
	assert p.status["state"] == "error"
	assert "timed out" in p.status["detail"]
	assert "SECRET" not in repr(p.status)
	assert p.latest(datetime.now()) is None


def test_poller_staleness():
	ha = HomeAssistant("http://ha:8123", "T", get=fake_get({"/api/states/weather.home": STATE}))
	p = WeatherPoller(ha, lambda: "weather.home", clock=lambda: datetime(2026, 12, 3, 10, 0))
	p.poll_once()
	assert p.status["state"] == "connected"
	assert p.latest(datetime(2026, 12, 3, 10, 29)).condition == "clear-night"
	assert p.latest(datetime(2026, 12, 3, 10, 31)) is None


def test_condition_groups():
	assert all(condition_group(c) in WEATHER_GROUPS for c in WEATHER_LABELS)
	assert condition_group("clear-night") == "clear" and condition_group("pouring") == "rain"
	assert condition_group("hail") == "snow/ice" and condition_group("windy") == "cloudy"
	assert condition_group("exceptional") == "unknown" and condition_group("") == "unknown"


def test_load_secrets(tmp_path):
	assert load_secrets(tmp_path / "missing.json") == {}
	bad = tmp_path / "bad.json"
	bad.write_text("{nope")
	assert load_secrets(bad) == {}
	good = tmp_path / "secrets.json"
	good.write_text(json.dumps({"ha_url": "http://ha:8123", "ha_token": "T"}))
	assert load_secrets(good) == {"ha_url": "http://ha:8123", "ha_token": "T"}


def test_token_whitespace_is_stripped(monkeypatch, tmp_path):
	captured = {}

	class Resp:
		def __enter__(self):
			return self

		def __exit__(self, *a):
			return False

		def read(self):
			return json.dumps(STATE).encode()

	def fake_urlopen(req, timeout=None):
		captured["req"] = req
		return Resp()

	monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
	HomeAssistant("http://ha:8123", "T\n").state("weather.home")
	assert captured["req"].get_header("Authorization") == "Bearer T"
	f = tmp_path / "secrets.json"
	f.write_text(json.dumps({"ha_url": " http://ha:8123 \n", "ha_token": "T\n"}))
	assert load_secrets(f) == {"ha_url": "http://ha:8123", "ha_token": "T"}


def test_error_detail_never_contains_the_token():
	def broken(path):
		raise ValueError("Invalid header value b'Bearer SECRETTOKEN\\n'")  # what http.client says
	p = WeatherPoller(HomeAssistant("http://ha:8123", "SECRETTOKEN", get=broken), lambda: "weather.home")
	p.poll_once()
	assert p.status["state"] == "error"
	assert "SECRETTOKEN" not in repr(p.status)
