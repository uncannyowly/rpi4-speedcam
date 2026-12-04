from datetime import datetime

from speedcam.config import Config, Settings
from speedcam.runtime import Runtime
from speedcam.store import DetectionStore
from speedcam.weather import Reading

NOON = datetime(2026, 12, 3, 12, 0)


class FakePoller:
	def __init__(self, reading):
		self.reading = reading

	def latest(self, now):
		return self.reading


def test_pass_context_with_weather_and_location(tmp_path):
	cfg = Config(settings=Settings(lat=41.8781, lon=-87.6298))
	rt = Runtime(cfg, tmp_path / "config.json", DetectionStore(tmp_path / "data"),
		weather=FakePoller(Reading("rainy", 55.0, "°F", NOON)))
	ctx = rt.pass_context(NOON)
	assert (ctx["weather"], ctx["temp"], ctx["temp_unit"]) == ("rainy", "55", "°F")
	assert ctx["daypart"] in ("dawn", "day", "dusk", "night")


def test_pass_context_without_anything(tmp_path):
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))
	assert rt.pass_context(NOON) == {"weather": "", "temp": "", "temp_unit": "", "daypart": ""}


def test_runtime_passes_rules_to_the_store(tmp_path):
	from tests.test_store import det
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))
	rt.store.add(det(second=1, track_id=1, mps=12.0), "mph")  # 27 mph
	assert rt.store.summary(now=datetime(2026, 12, 3, 13, 0))["today_speeders"] == 1
	rt.update_config({"settings": {"speed_limit_mps": 13.4112}})  # 30 mph
	assert rt.store.summary(now=datetime(2026, 12, 3, 13, 0))["today_speeders"] == 0
