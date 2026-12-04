import pytest

from speedcam.config import CalCheck
from speedcam.correction import correct_row, drives, factor, factors


def test_factors_average_each_direction_over_checks_in_use():
	checks = [CalCheck("2026-12-01", 25, 27, "mph", "L→R"), CalCheck("2026-12-02", 30, 33, "mph", "L→R"),
		CalCheck("2026-12-02", 30, 29, "mph", "R→L"), CalCheck("2026-12-03", 10, 20, "mph", "R→L", use=False),
		CalCheck("2026-12-04", 10, 13, "mph", "", use=False)]
	f = factors(checks)
	assert f == pytest.approx({"L→R": (25 / 27 + 30 / 33) / 2, "R→L": 30 / 29})
	assert drives(checks) == {"L→R": 2, "R→L": 1}
	assert factor("L→R", {}) == 1.0 and factor("", f) == 1.0
	assert factors([]) == {} and drives([]) == {}


def test_correct_row_scales_every_speed_in_the_rows_unit():
	row = {"direction": "L→R", "unit": "mph", "speed": "29.0", "speed_mps": "12.964", "speed_min": "27.0", "speed_max": "31.0", "frames": "60"}
	got = correct_row(row, {"L→R": 0.9})
	assert (got["speed"], got["speed_mps"], got["speed_min"], got["speed_max"]) == ("26.1", "11.668", "24.3", "27.9")
	assert got["frames"] == "60" and row["speed"] == "29.0"  # a copy; the original is untouched


@pytest.mark.parametrize("row", [
	{"direction": "", "unit": "mph", "speed": "29.0", "speed_mps": "12.964", "speed_min": "", "speed_max": ""},
	{"direction": "R→L", "unit": "mph", "speed": "29.0", "speed_mps": "12.964", "speed_min": "", "speed_max": ""},
	{"direction": "L→R", "unit": "mph", "speed": "fast", "speed_mps": "x", "speed_min": "", "speed_max": ""},
	{"direction": "L→R", "unit": "furlongs", "speed": "29.0", "speed_mps": "12.964", "speed_min": "", "speed_max": ""},
	{"direction": "L→R"},
])
def test_correct_row_leaves_rows_it_cant_correct_alone(row):
	got = correct_row(row, {"L→R": 0.9})
	assert got == row and got is not row
