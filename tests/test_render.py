import re
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from speedcam.config import CalCheck, Settings
from speedcam.geometry import Calibration
from speedcam.render import crop_box, render_report, svg_days, svg_hours, too_dark, write_crop
from speedcam.report import CalendarMonth, build_report, day_figures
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
			"67% of drivers went under 30 mph.", ">UNDER 30 MPH<",
			"1 slower than 5 mph left out (people walking, cars parking)",
			"1 low-confidence pass left out of the speed figures",
			"peaked at 36", "Measured by a home camera, not an official speed check."):
		assert s in h, s


def test_how_its_measured_states_the_correction():
	h = html(cal_checks=(CalCheck("2026-12-01", 25, 27, "mph", "L→R"), CalCheck("2026-12-02", 25, 27, "mph", "L→R"),
		CalCheck("2026-12-03", 30, 29, "mph", "R→L"), CalCheck("2026-12-04", 10, 13, "mph", "", False)))
	assert ("Speeds are corrected by test drives past the camera at a known speed: Eastbound readings are lowered 7% "
		"(2 test drives) and Westbound readings are raised 3% (1 test drive). Latest test drive Dec 4, 2026.") in h
	assert "Speeds are not corrected by test drives yet." in html(cal_checks=())
	assert "Latest test drive" not in html(cal_checks=())
	h = html(cal_checks=(CalCheck("2026-12-01", 25, 27, "mph", "L→R"),))
	assert "Eastbound readings are lowered 7% (1 test drive) and Westbound readings are not corrected yet." in h
	spot_on = html(cal_checks=(CalCheck("2026-12-01", 25, 25.1, "mph", "R→L"),))
	assert "Westbound readings need no correction (1 test drive)." in spot_on  # not "raised 0%"
	off = html(cal_checks=(CalCheck("2026-12-04", 10, 13, "mph", "", False),))
	assert "Speeds are not corrected by test drives yet. Latest test drive Dec 4, 2026." in off


def test_title_is_escaped():
	h = html(title="<b>Elm</b>")
	assert "&lt;b&gt;Elm&lt;/b&gt;" in h
	assert "<b>Elm" not in h


def test_no_em_dash():
	assert "—" not in html() and "—" not in html(rep([]))


def test_assets_prefix():
	h = html(assets="../")
	assert 'href="../style.css?v=' in h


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


def test_stylesheet_link_carries_its_fingerprint():
	"""Cloudflare and browsers keep style.css for a week; a changed stylesheet needs a new address."""
	import hashlib
	css = (Path(__file__).parent.parent / "speedcam" / "static" / "report.css").read_bytes()
	assert f'href="style.css?v={hashlib.sha1(css).hexdigest()[:10]}"' in html()


def test_too_dark(tmp_path):
	night = np.full((960, 1280, 3), 2, np.uint8)
	night[500:520, 600:630] = 255  # a pair of headlights
	night[500:520, 700:730] = 255
	Image.fromarray(night).save(tmp_path / "night.jpg", "JPEG")
	Image.fromarray(np.full((960, 1280, 3), 25, np.uint8)).save(tmp_path / "dusk.jpg", "JPEG")
	Image.fromarray(np.full((960, 1280, 3), 90, np.uint8)).save(tmp_path / "day.jpg", "JPEG")
	assert too_dark(tmp_path / "night.jpg")
	assert not too_dark(tmp_path / "dusk.jpg")  # dim, but a car shows
	assert not too_dark(tmp_path / "day.jpg")
	assert not too_dark(tmp_path / "gone.jpg")  # missing: the card says "No picture", as before


def test_too_dark_never_stops_the_build(tmp_path):
	Image.fromarray(np.full((4, 4, 3), 0, np.uint8)).save(tmp_path / "tiny.jpg", "JPEG")
	(tmp_path / "junk.jpg").write_bytes(b"not a picture")
	assert not too_dark(tmp_path / "tiny.jpg")
	assert not too_dark(tmp_path / "junk.jpg")


def _fastest(h):
	return h.split(">Fastest passes<", 1)[1].split("</section>", 1)[0]


def test_fastest_passes_note():
	night = lambda x: x.daypart == "night"
	assert "too dark" not in html()
	# the fixture has 6 confident passes; without the dark one the list is short, so no "faster"
	short = _fastest(html(build_report(fixture(), Settings(), date(2026, 11, 30), date(2026, 12, 2), dark=night)))
	assert "1 pass left out: too dark to see." in short and "faster" not in short
	full = [p(10, m, 20 + m) for m in range(8)] + [p(23, 0, 36, part="night"), p(23, 5, 37, part="night")]
	h = html(build_report(full, Settings(), date(2026, 12, 1), date(2026, 12, 1), dark=night))
	assert "2 faster passes left out: too dark to see." in _fastest(h)
	assert '<span class="plate">37</span>' in h.split(">Fastest passes<", 1)[0]  # TOP SPEED is still the fastest
	one = build_report([p(23, 0, 36, part="night")], Settings(), date(2026, 12, 1), date(2026, 12, 1), dark=night)
	dark_only = _fastest(html(one))
	assert "No passes in this range yet." not in dark_only and "1 pass left out: too dark to see." in dark_only
	assert "<figure" not in dark_only


def cal(days, last=date(2026, 12, 1), **kw):
	return CalendarMonth(date(2026, 12, 1), days, last, **kw)


def figs(passes, last=date(2026, 12, 1), dark=None):
	return day_figures(passes, Settings(), date(2026, 12, 1), last, dark)


def _cal(h):
	return h.split('<aside class="cal"', 1)[1].split("</aside>", 1)[0]


def _card(h, day):
	"""One day's card, up to its Close button."""
	return h.split(f'id="day-{day}"', 1)[1].split('popovertargetaction="hide"', 1)[0]


def test_calendar_grid():
	h = html(calendar=cal(figs(fixture() + [p(9, 0, 33, day=2)], last=date(2026, 12, 2))))
	c = _cal(h)
	assert "December 2026" in c and c.count('class="cal-dow"') == 7 and c.count('class="cal-pad"') == 2  # Dec 1 2026 is a Tuesday
	assert c.index('<h2 class="sign-h">Daily Avgs</h2>') < c.index("December 2026")  # the title over the calendar
	assert c.count('class="cal-day') == 31
	assert 'popovertarget="day-2026-12-01"' in c and 'id="day-2026-12-01"' in c
	assert 'popovertarget="day-2026-12-02"' not in c and 'id="day-2026-12-02"' not in c  # after the page's last day: plain
	assert 'aria-label="Tue, Dec 1: 7 vehicles, 33% Speeders"' in c
	assert "style=" not in h and "<script" not in h.lower()
	assert '<section class="r-headline with-cal">' in h and h.index('<aside class="cal"') < h.index(">When<")
	assert '<section class="r-headline">' in html()


def test_calendar_card():
	h = html(calendar=cal(figs(fixture())))
	card = _card(h, "2026-12-01")
	for s in ("Tue, Dec 1", ">27<", ">36<", "at 11:00 PM", ">20<", "at 8:10 AM", "7 vehicles, 33% Speeders",
			'src="img/230000_000000_1.jpg"', 'loading="lazy"'):
		assert s in card, s
	assert "too dark" not in card
	assert "Pictured" not in card and card.count("11:00 PM") == 1  # the photo is TOP's pass: no caption saying it again
	# the photo is one car, the numbers are the whole day's: the card must not let them read as the same
	assert card.index("<img") < card.index("The day's fastest car") < card.index("Daily averages, all vehicles") < card.index("AVERAGE")
	assert 'popovertargetaction="hide"' in h.split('id="day-2026-12-01"', 1)[1]


def test_calendar_card_when_the_top_was_too_dark():
	night = {"snaps/2026-12-01/230000_000000_1.jpg"}
	card = _card(html(calendar=cal(figs(fixture(), dark=lambda q: q.snapshot in night))), "2026-12-01")
	assert "The fastest, 36 mph at 11:00 PM, was too dark to see." in card
	assert "Pictured: 30 mph at 5:20 PM" in card and 'src="img/172000_000000_1.jpg"' in card
	assert "The day's fastest car" not in card and "Daily averages, all vehicles" in card
	night.add("snaps/2026-12-01/172000_000000_1.jpg")  # no other Speeder can be seen
	card = _card(html(calendar=cal(figs(fixture(), dark=lambda q: q.snapshot in night))), "2026-12-01")
	assert "The fastest, 36 mph at 11:00 PM, was too dark to see." in card and "<img" not in card and "No picture" not in card


def test_calendar_card_without_a_picture():
	card = _card(html(calendar=cal(figs(fixture())), image_for=lambda q: None), "2026-12-01")
	assert "No picture" in card and "<img" not in card and "Pictured" not in card
	assert card.count("11:00 PM") == 1  # only TOP's time


def test_calendar_tint():
	def day(n, speeders):
		return [p(8, i, 35 if i < speeders else 20) for i in range(n)]

	def tinted(passes):
		return 'class="cal-day bad"' in _cal(html(calendar=cal(figs(passes))))

	assert tinted(day(20, 11)) and not tinted(day(20, 10)) and not tinted(day(19, 15))
	assert not tinted(day(19, 15) + [p(9, 0, 35, confident=False)])  # 20 vehicles, but 19 confident readings
	assert "over 50% Speeders" in _cal(html(calendar=cal({})))


def test_calendar_card_without_confident_readings():
	card = _card(html(calendar=cal(figs([p(12, 0, 40, confident=False)]))), "2026-12-01")
	assert "1 vehicle<" in card and "Speeders" not in card and "<img" not in card and "too dark" not in card
	assert card.count(">--<") == 3  # average, top, slowest


def test_calendar_month_links():
	c = _cal(html(calendar=cal({}, prev_href="month/2026-11.html")))
	assert '<a class="cal-nav" href="month/2026-11.html"' in c and c.count('<a class="cal-nav"') == 1
	c = _cal(html(calendar=cal({}, prev_href="a.html", next_href="b.html")))
	assert '<a class="cal-nav" href="b.html"' in c and c.count('<a class="cal-nav"') == 2
	assert 'class="cal"' not in html()  # no calendar unless asked


def test_directions_are_eastbound_and_westbound():
	h = html()  # the fixture: passes left to right, and one right to left
	way = h.split(">Which way<", 1)[1].split("</section>", 1)[0]
	assert "<th>Eastbound</th>" in way and "<th>Westbound</th>" in way  # left to right is east
	assert "L→R" not in h and "R→L" not in h and "Left to right" not in h and "Right to left" not in h
