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


def test_switching_a_check_updates_the_signs(tmp_path):
	from datetime import date
	from tests.test_store import det
	now = datetime(2026, 12, 3, 13, 0)
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))
	rt.store.add(det(second=1, track_id=1, mps=29 / 2.2369363), "mph")  # 29 mph L→R
	mph = lambda: round(rt.store.summary(now=now)["max_mps"] * 2.2369363, 1)
	assert mph() == 29.0
	rt.update_config({"add_cal_check": {"date": date.today().isoformat(), "driven": 25, "measured": 29, "unit": "mph", "direction": "L→R"}})
	assert mph() == 25.0
	rt.update_config({"edit_cal_check": {"index": 0, "use": False}})
	assert mph() == 29.0


def test_runtime_starts_with_the_saved_corrections(tmp_path):
	from tests.test_store import det
	from speedcam.config import CalCheck
	store = DetectionStore(tmp_path / "data")
	store.add(det(second=1, track_id=1, mps=29 / 2.2369363), "mph")
	rt = Runtime(Config(cal_checks=(CalCheck("2026-12-01", 25.0, 29.0, "mph", "L→R"),)), tmp_path / "config.json", store)
	assert round(rt.store.summary(now=datetime(2026, 12, 3, 13, 0))["max_mps"] * 2.2369363, 1) == 25.0


def test_road_quiet_needs_no_object_for_quiet_s(tmp_path):
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))
	assert rt.road_quiet(2.0, now=100.0)
	rt.road_busy_at = 99.0
	assert not rt.road_quiet(2.0, now=100.0) and rt.road_quiet(2.0, now=101.0)
	rt.status["objects"] = 1
	assert not rt.road_quiet(2.0, now=500.0)
