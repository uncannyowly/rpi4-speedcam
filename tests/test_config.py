import copy

import pytest

from speedcam.config import Config, Settings, apply_update, load_config, save_config
from speedcam.geometry import Calibration


def _cfg():
	return Config(
		hotspots=[[(0.0, 0.0), (640.0, 0.0), (640.0, 480.0)]],
		calibration=Calibration.from_input((100, 480), (1100, 480), 10, "m"),
		settings=Settings(),
	)


def test_config_roundtrip(tmp_path):
	path = tmp_path / "config.json"
	cfg = _cfg()
	save_config(cfg, path)
	assert load_config(path) == cfg


def test_missing_config_defaults(tmp_path):
	cfg = load_config(tmp_path / "nope.json")
	assert cfg.settings == Settings()
	assert cfg.calibration is None
	assert cfg.hotspots == []


def test_apply_update_sets_calibration():
	cfg = Config(hotspots=[], calibration=None, settings=Settings())
	new = apply_update(cfg, {"calibration": {"p1": [100, 480], "p2": [1100, 480], "distance": 10, "unit": "m"}})
	assert new.calibration.distance_m == pytest.approx(10.0)
	assert cfg.calibration is None


def test_apply_update_rejects_zero_distance():
	cfg = _cfg()
	before = copy.deepcopy(cfg)
	with pytest.raises(ValueError):
		apply_update(cfg, {"calibration": {"p1": [100, 480], "p2": [1100, 480], "distance": 0, "unit": "m"}})
	assert cfg == before


def test_apply_update_rejects_two_point_polygon():
	cfg = _cfg()
	before = copy.deepcopy(cfg)
	with pytest.raises(ValueError):
		apply_update(cfg, {"hotspots": [[[0, 0], [10, 10]]]})
	assert cfg == before


def test_apply_update_rejects_bad_unit():
	cfg = _cfg()
	before = copy.deepcopy(cfg)
	with pytest.raises(ValueError):
		apply_update(cfg, {"settings": {"unit": "knots"}})
	assert cfg == before


def test_var_threshold():
	assert Settings(sensitivity=50).var_threshold == pytest.approx(28.0)
	assert Settings(sensitivity=100).var_threshold == pytest.approx(8.0)


def test_default_fps_is_30():
	# 60 fps dropped frames once the Pi throttled (under-voltage, 80 C); 30 held with motion in view
	assert Settings().fps == 30


@pytest.mark.parametrize(
	"text",
	[
		"{not json",
		'{"calibration": {"p1": [500, 480], "p2": [500, 480], "distance_m": 10}}',
		'{"settings": {"unit": "kph"}}',
		'{"settings": {"fps": 0}}',
		'{"hotspots": [[[0, 0], [10, 10]]]}',
		'{"surprise": 1}',
	],
)
def test_load_config_rejects_bad_file(tmp_path, text):
	# a hand-edited config.json must fail at start with a readable message, not crash later
	path = tmp_path / "config.json"
	path.write_text(text)
	with pytest.raises(ValueError):
		load_config(path)


def test_stream_fps_setting():
	assert Settings().stream_fps == 15
	cfg = apply_update(Config(), {"settings": {"stream_fps": 30}})
	assert cfg.settings.stream_fps == 30
	for bad in (0, 31):
		with pytest.raises(ValueError):
			apply_update(Config(), {"settings": {"stream_fps": bad}})


# ---------- report, weather and publishing settings ----------
import json
from datetime import date, timedelta

from speedcam.config import CalCheck, config_to_json


def _settings(**kw):
	return apply_update(Config(), {"settings": kw}).settings


def test_new_settings_defaults():
	data = config_to_json(Config())
	s = data["settings"]
	assert s["speed_limit_mps"] == 11.176 and s["report_floor_mps"] == 2.2352
	assert s["keep_days"] == 30 and s["keep_speeder_days"] == 365
	assert s["site_title"] == "Golden Eagle Speed Cam"
	assert s["weather_entity"] == "weather.home"
	assert s["lat"] is None and s["lon"] is None
	assert s["publish_nightly"] is False and s["publish_target"] == ""
	assert data["cal_check"] is None


def test_speed_limit_range():
	assert _settings(speed_limit_mps=13.4112).speed_limit_mps == 13.4112
	with pytest.raises(ValueError, match="speed_limit_mps must be between 1.0 and 60.0"):
		_settings(speed_limit_mps=0.5)


def test_site_title_stripped_and_no_control_chars():
	assert _settings(site_title="  Elm  ").site_title == "Elm"
	with pytest.raises(ValueError):
		_settings(site_title="a\nb")
	with pytest.raises(ValueError):
		_settings(site_title="")


def test_publish_target_rejects_options():
	with pytest.raises(ValueError):
		_settings(publish_target="-oProxyCommand=x")
	assert _settings(publish_target="speedcam-pub@192.168.1.101:").publish_target == "speedcam-pub@192.168.1.101:"
	assert _settings(publish_target="").publish_target == ""


def test_publish_nightly_must_be_bool():
	assert _settings(publish_nightly=True).publish_nightly is True
	with pytest.raises(ValueError):
		_settings(publish_nightly="yes")


def test_coords():
	with pytest.raises(ValueError):
		_settings(lat=95)
	with pytest.raises(ValueError):
		_settings(lon=-181)
	assert _settings(lat="", lon=None).lat is None
	s = _settings(lat=41.5, lon=-87.25)
	assert (s.lat, s.lon) == (41.5, -87.25)


def test_weather_entity_pattern():
	assert _settings(weather_entity="weather.monkey_island").weather_entity == "weather.monkey_island"
	with pytest.raises(ValueError):
		_settings(weather_entity="sensor.outside")


def test_cal_check_round_trip(tmp_path):
	path = tmp_path / "config.json"
	cfg = apply_update(Config(), {"cal_check": {"date": "2026-12-01", "driven": 25, "measured": 24.6, "unit": "mph"}})
	assert cfg.cal_check == CalCheck("2026-12-01", 25.0, 24.6, "mph")
	save_config(cfg, path)
	assert load_config(path).cal_check == cfg.cal_check
	assert apply_update(cfg, {"cal_check": None}).cal_check is None


def test_cal_check_future_date_rejected():
	tomorrow = (date.today() + timedelta(days=1)).isoformat()
	with pytest.raises(ValueError):
		apply_update(Config(), {"cal_check": {"date": tomorrow, "driven": 25, "measured": 25, "unit": "mph"}})
	with pytest.raises(ValueError):
		apply_update(Config(), {"cal_check": {"date": "2026-12-01", "driven": 0, "measured": 25, "unit": "mph"}})


def test_old_config_file_loads_with_defaults(tmp_path):
	path = tmp_path / "config.json"
	path.write_text(json.dumps({
		"hotspots": [],
		"calibration": None,
		"settings": {"unit": "mph", "min_object_px": 1500, "sensitivity": 50, "min_log_speed_mps": 0.5, "fps": 45, "stream_fps": 15},
	}))
	cfg = load_config(path)
	assert cfg.settings.fps == 45
	assert cfg.settings.speed_limit_mps == 11.176
	assert cfg.cal_check is None


def test_retention_has_safe_minimums():
	# a typo here would let tonight's cleanup delete months of snapshots for good
	with pytest.raises(ValueError):
		_settings(keep_days=3)
	with pytest.raises(ValueError):
		_settings(keep_speeder_days=10)
	with pytest.raises(ValueError, match="keep_speeder_days"):
		_settings(keep_days=60, keep_speeder_days=40)
	s = _settings(keep_days=7, keep_speeder_days=30)
	assert (s.keep_days, s.keep_speeder_days) == (7, 30)


def test_speed_buffer_setting():
	assert config_to_json(Config())["settings"]["speed_buffer_mps"] == 1.34112  # 3 mph
	assert _settings(speed_buffer_mps=2.2352).speed_buffer_mps == 2.2352
	with pytest.raises(ValueError):
		_settings(speed_buffer_mps=-1)


def test_creepersville_setting():
	assert config_to_json(Config())["settings"]["creeper_max_mps"] == 4.4704  # 10 mph
	assert _settings(creeper_max_mps=3.0).creeper_max_mps == 3.0
	with pytest.raises(ValueError, match="creeper_max_mps"):
		_settings(creeper_max_mps=12.0)  # above the 25 mph limit
