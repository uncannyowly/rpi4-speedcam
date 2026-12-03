import numpy as np
import pytest

from speedcam.geometry import Calibration, edge_band, hotspot_mask, validate_polygon


def test_calibration_scale():
	cal = Calibration.from_input((100, 480), (1100, 480), 10, "m")
	assert cal.length_px == 1000
	assert cal.m_per_px == pytest.approx(0.01)
	assert cal.unit_vec == (1.0, 0.0)
	assert cal.along((600, 700)) == 500


def test_calibration_feet():
	cal = Calibration.from_input((100, 480), (1100, 480), 32.8084, "ft")
	assert cal.distance_m == pytest.approx(10.0, abs=1e-3)


@pytest.mark.parametrize(
	"p1,p2,distance,unit",
	[
		((100, 480), (1100, 480), 0, "m"),
		((100, 480), (1100, 480), -1, "m"),
		((500, 480), (500, 480), 10, "m"),
		((100, 480), (1100, 480), 10, "yd"),
		((100, 480), (1300, 480), 10, "m"),
	],
)
def test_calibration_rejects(p1, p2, distance, unit):
	with pytest.raises(ValueError):
		Calibration.from_input(p1, p2, distance, unit)


def test_validate_polygon():
	assert validate_polygon([[0, 0], [10, 0], [10, 10]]) == [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]
	with pytest.raises(ValueError):
		validate_polygon([[0, 0], [10, 0]])
	with pytest.raises(ValueError):
		validate_polygon([[0, 0], [10, 0], [2000, 10]])


def test_hotspot_mask_scales_to_lores():
	mask = hotspot_mask([[(0, 0), (640, 0), (640, 480), (0, 480)]])
	assert mask.shape == (480, 640)
	assert mask.dtype == np.uint8
	assert mask[100, 100] == 255
	assert mask[300, 400] == 0
	assert (hotspot_mask([]) == 255).all()


def test_edge_band():
	full = np.full((480, 640), 255, np.uint8)
	band = edge_band(full)
	assert band[0, 320] == 255
	assert band[240, 0] == 255
	assert band[240, 320] == 0

	half = np.zeros((480, 640), np.uint8)
	half[:, :320] = 255
	band = edge_band(half)
	assert band[240, 318] == 255
	assert band[240, 100] == 0
