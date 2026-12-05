from datetime import datetime

import numpy as np
from PIL import Image

from speedcam.report import Pass
from speedcam.stamp import corner_boxes, draw_stamp, stamp_lines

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


LONG = {"tl": "AVG 43 MPH", "tr": "MAX 43 · MIN 39", "bl": "12-05-2026 10:33:43", "br": "59°F PARTLY CLOUDY"}


def test_corners_never_run_into_each_other():
	# the report's cards are 640 wide; "PARTLY CLOUDY" used to print over the time
	for w, h in ((640, 360), (480, 270), (1280, 960), (1280, 720)):
		boxes = corner_boxes((w, h), LONG)
		for left, right in (("tl", "tr"), ("bl", "br")):
			assert boxes[left][2] + 4 <= boxes[right][0], (w, left)  # a clear gap between them
		assert all(0 <= x0 and x1 <= w and 0 <= y0 and y1 <= h for x0, y0, x1, y1 in boxes.values()), w


def test_drawn_text_stays_in_its_boxes():
	img = Image.fromarray(np.full((360, 640, 3), 60, np.uint8))
	before = np.asarray(img).copy()
	boxes = corner_boxes(img.size, LONG)
	changed = np.argwhere((np.asarray(draw_stamp(img, LONG)) != before).any(axis=2))
	inside = np.zeros(len(changed), bool)
	for x0, y0, x1, y1 in boxes.values():
		inside |= (changed[:, 1] >= x0) & (changed[:, 1] < x1) & (changed[:, 0] >= y0) & (changed[:, 0] < y1)
	assert len(changed) and inside.all()


def test_full_frames_keep_their_lettering():
	# the full-picture view and the printed reminder (1280 wide) had room already: same size as before
	boxes = corner_boxes((1280, 960), LONG)
	assert boxes["bl"][3] - boxes["bl"][1] >= 36
