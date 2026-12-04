from speedcam.config import Settings
from speedcam.rules import display_speed, is_excessive, is_speeder, is_vehicle, limit, over_by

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
