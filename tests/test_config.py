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
