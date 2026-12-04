import re
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from speedcam.config import CalCheck, Settings
from speedcam.geometry import Calibration
from speedcam.render import crop_box, render_report, svg_days, svg_hours, write_crop
from speedcam.report import build_report
from tests.test_report import fixture, p

CAL = Calibration.from_input((100, 480), (1100, 480), 20, "ft")


def rep(passes=None):
	return build_report(fixture() if passes is None else passes, Settings(), date(2026, 11, 30), date(2026, 12, 2))


def html(r=None, **kw):
	args = dict(title="Golden Eagle Speed Cam", calibration=CAL, cal_checks=(),
		image_for=lambda p: f"img/{Path(p.snapshot).stem}.jpg", generated=datetime(2026, 12, 3, 0, 15),
		assets="", public=True)
	args.update(kw)
	return render_report(rep() if r is None else r, **args)


def test_public_report_has_no_script_and_is_noindex():
	h = html()
	assert "<script" not in h.lower()
	assert '<meta name="robots" content="noindex">' in h
	with pytest.raises(ValueError):
		html(toolbar_html="<form></form>")  # the public page never carries the Pi's toolbar


def test_headline_numbers():
	h = html()
	for s in ("7 vehicles", "33% were Speeders (over 28 mph)", "0% were Creepers (10 mph or under)", "67% drove in between",
			"85% of drivers went 36 mph or slower",
			"1 slower than 5 mph left out (people walking, cars parking)",
			"1 low-confidence pass left out of the speed figures",
			"peaked at 36", "Measured by a home camera, not an official speed check."):
		assert s in h, s


def test_calibration_check_line():
	assert "Calibration not checked yet." in html()
	h = html(cal_checks=(CalCheck("2026-11-20", 30.0, 33.0, "mph", "R→L"), CalCheck("2026-12-01", 25.0, 24.6, "mph", "L→R")))
	assert "Calibration last checked" in h and "drove 25 mph, the camera read 24.6 mph." in h


def test_title_is_escaped():
	h = html(title="<b>Elm</b>")
	assert "&lt;b&gt;Elm&lt;/b&gt;" in h
	assert "<b>Elm" not in h


def test_no_em_dash():
	assert "—" not in html() and "—" not in html(rep([]))


def test_assets_prefix():
	h = html(assets="../")
	assert 'href="../style.css"' in h


def test_missing_picture():
	h = html(image_for=lambda p: None)
	assert "No picture" in h
	assert not [src for src in re.findall(r'<img[^>]+src="([^"]+)"', h) if "snaps/" in src]


def test_empty_report_renders():
	h = html(rep([]))
	assert "No passes in this range yet." in h
	assert "--" in h


def test_day_chart_only_for_longer_ranges():
	one_day = build_report(fixture(), Settings(), date(2026, 12, 1), date(2026, 12, 1))
	assert "Day by day" not in html(one_day)
	assert "Day by day" in html()


def test_svg_hours_has_24_bars():
	svg = svg_hours(rep().by_hour)
	assert svg.startswith("<svg") and svg.count('<g class="bar"') == 24
	assert svg_days(rep().by_day).count('<g class="bar"') == 3


def test_crop_box():
	assert crop_box((600, 500, 140, 45)) == (430, 387, 480, 270)
	assert crop_box((1200, 10, 70, 40)) == (800, 0, 480, 270)


def test_write_crop(tmp_path):
	snap = tmp_path / "snap.jpg"
	Image.fromarray(np.full((960, 1280, 3), 90, np.uint8)).save(snap, "JPEG")
	out = tmp_path / "img" / "crop.jpg"
	assert write_crop(snap, (600, 500, 140, 45), out)
	assert Image.open(out).size == (640, 360)
	assert not write_crop(tmp_path / "gone.jpg", (600, 500, 140, 45), tmp_path / "x.jpg")


def test_percent_is_rounded_once():
	# 5 speeders out of 11 is 45.45%: rounding to 45.5 first and then again would print 46%
	passes = [p(9, i, 30) for i in range(5)] + [p(10, i, 20) for i in range(6)]
	assert "45% were Speeders" in html(rep(passes))


def test_huge_box_gets_no_picture(tmp_path):
	# a bogus box as wide as the street would publish most of the frame; show "No picture" instead
	assert crop_box((100, 300, 500, 200)) is None
	assert crop_box((500, 400, 300, 90))[2] == 600  # a big but real vehicle still gets its crop
	snap = tmp_path / "snap.jpg"
	Image.fromarray(np.full((960, 1280, 3), 90, np.uint8)).save(snap, "JPEG")
	assert not write_crop(snap, (100, 300, 500, 200), tmp_path / "crop.jpg")
	assert not (tmp_path / "crop.jpg").exists()


def test_write_crop_draws_the_corners(tmp_path):
	from tests.test_stamp import a_pass
	from speedcam.stamp import stamp_lines
	snap = tmp_path / "snap.jpg"
	Image.fromarray(np.full((960, 1280, 3), 90, np.uint8)).save(snap, "JPEG")
	write_crop(snap, (600, 500, 140, 45), tmp_path / "plain.jpg")
	write_crop(snap, (600, 500, 140, 45), tmp_path / "stamped.jpg", stamp=stamp_lines(a_pass(), "mph"))
	plain = np.asarray(Image.open(tmp_path / "plain.jpg")).astype(int)
	stamped = np.asarray(Image.open(tmp_path / "stamped.jpg")).astype(int)
	assert np.abs(stamped[:60, :200] - plain[:60, :200]).max() > 100  # text in the top-left corner


def test_groups_are_people_not_places():
	h = html()
	assert "Speeders" in h and "Creepers" in h
	for old in ("Speederland", "Speedsville", "Creepersville", "SPEEDERLAND", "SPEEDSVILLE", "CREEPERSVILLE"):
		assert old not in h, old
