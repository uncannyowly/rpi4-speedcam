from datetime import datetime

import numpy as np
from PIL import Image

from speedcam.report import Pass
from speedcam.stamp import draw_stamp, stamp_lines

MPH = 1 / 2.2369363


def a_pass(weather="sunny", temp=65.0):
	return Pass(datetime(2026, 12, 3, 16, 52, 10), 26.1 * MPH, 24.4 * MPH, 31.2 * MPH, "L→R", True, weather, temp, "°F",
		"day", "snaps/2026-12-03/165210_000000_1.jpg", (600, 500, 140, 45))


def test_stamp_lines():
	assert stamp_lines(a_pass(), "mph") == {
		"tl": "AVG 26 MPH",
		"tr": "MAX 31 · MIN 24",
		"bl": "12-03-2026 16:52:10",
		"br": "65°F SUNNY",
	}


def test_stamp_lines_without_weather_and_in_kmh():
	lines = stamp_lines(a_pass(weather="", temp=None), "km/h")
	assert lines["br"] == "" and lines["tl"] == "AVG 42 KM/H"
	assert stamp_lines(a_pass(weather="clear-night", temp=None), "mph")["br"] == "CLEAR"


def test_draw_stamp_writes_in_the_corners_only():
	img = Image.fromarray(np.full((360, 640, 3), 60, np.uint8))
	before = np.asarray(img).copy()
	draw_stamp(img, stamp_lines(a_pass(), "mph"))
	after = np.asarray(img)
	changed = np.argwhere((after != before).any(axis=2))
	assert len(changed)  # something was drawn
	h, w = before.shape[:2]
	# every changed pixel is in a top or bottom band: the middle, where the car is, stays clear
	assert ((changed[:, 0] < h * 0.22) | (changed[:, 0] > h * 0.78)).all()
	for (r0, r1), (c0, c1) in (((0, h // 4), (0, w // 3)), ((0, h // 4), (2 * w // 3, w)), ((3 * h // 4, h), (0, w // 3)), ((3 * h // 4, h), (2 * w // 3, w))):
		assert (after[r0:r1, c0:c1] != before[r0:r1, c0:c1]).any()  # all four corners carry text
