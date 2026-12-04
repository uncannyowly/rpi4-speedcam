from speedcam.config import Settings
from speedcam.rules import display_speed, is_confident, is_excessive, is_speeder, is_vehicle, limit, over_by

MPH = 1 / 2.2369363  # m/s per mph


def test_display_speed_rounds_half_up():
	assert display_speed(25.3 * MPH, "mph") == 25
	assert display_speed(25.6 * MPH, "mph") == 26
	assert display_speed(24.5 * MPH, "mph") == 25


def test_speeder_rules_at_default_limit():
	s = Settings()
	assert limit(s) == 25 and limit(Settings(unit="km/h")) == 40
	assert not is_speeder(25.3 * MPH, s) and is_speeder(25.6 * MPH, s)
	assert over_by(25.6 * MPH, s) == 1
	assert is_excessive(35.0 * MPH, s) and not is_excessive(34.4 * MPH, s)
	assert not is_vehicle(4.9 * MPH, s) and is_vehicle(5.1 * MPH, s)


def test_speederland_line_has_a_buffer():
	from speedcam.rules import in_speederland, speederland_line
	s = Settings()
	assert speederland_line(s) == 28  # posted 25 plus a 3 mph buffer
	assert not in_speederland(28.4 * MPH, s) and in_speederland(28.6 * MPH, s)
	assert not in_speederland(25.6 * MPH, s)  # over the posted limit, but not a Speeder for the report
	assert speederland_line(Settings(speed_buffer_mps=0.0)) == 25


def test_creepersville_is_10_or_under():
	from speedcam.rules import creepersville_line, in_creepersville
	s = Settings()
	assert creepersville_line(s) == 10
	assert in_creepersville(10.4 * MPH, s) and not in_creepersville(10.6 * MPH, s)  # 10.6 shows as 11


def test_a_speed_counts_only_for_a_clean_fit_followed_long_enough():
	assert is_confident({"confidence": "ok", "frames": "20"})
	assert not is_confident({"confidence": "ok", "frames": "19"})  # a piece of a car, seen for a moment
	assert not is_confident({"confidence": "low", "frames": "80"})
	assert not is_confident({"confidence": "ok", "frames": ""})
	assert not is_confident({"confidence": "ok"})


def test_under_line_is_the_limit_plus_five():
	from speedcam.rules import is_under_line, under_line
	s = Settings()
	assert under_line(s) == 30
	assert is_under_line(29.4 / 2.2369363, s)  # shows as 29
	assert not is_under_line(29.5 / 2.2369363, s)  # shows as 30
