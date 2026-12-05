from datetime import date

import numpy as np
from PIL import Image

from speedcam.config import Settings
from speedcam.report import build_report
from speedcam.weekly import last_full_week, render_weekly, week_of
from tests.test_report import fixture


def test_week_bounds():
	assert week_of(date(2026, 12, 3)) == (date(2026, 11, 30), date(2026, 12, 6), "2026-W49")
	assert last_full_week(date(2026, 12, 7)) == (date(2026, 11, 30), date(2026, 12, 6), "2026-W49")
	assert last_full_week(date(2026, 12, 3)) == (date(2026, 11, 23), date(2026, 11, 29), "2026-W48")


def test_render_weekly(tmp_path):
	crop = tmp_path / "crop.jpg"
	Image.fromarray(np.full((360, 640, 3), 120, np.uint8)).save(crop, "JPEG")
	rep = build_report(fixture(), Settings(), date(2026, 11, 30), date(2026, 12, 6))
	out = tmp_path / "week" / "2026-W49.png"
	render_weekly(rep, title="Golden Eagle Speed Cam", label="2026-W49", crop=crop, out=out)
	assert Image.open(out).size == (1200, 675)


def test_render_weekly_empty_week_without_picture(tmp_path):
	rep = build_report([], Settings(), date(2026, 11, 23), date(2026, 11, 29))
	out = tmp_path / "empty.png"
	render_weekly(rep, title="Golden Eagle Speed Cam", label="2026-W48", crop=None, out=out)
	assert Image.open(out).size == (1200, 675)


def test_weekly_led_numbers_are_legible(tmp_path, monkeypatch):
	"""Doto's percent sign reads as an X, so the LED numbers use Overpass Mono; the tile shows the share under 30."""
	import speedcam.weekly as weekly
	fonts, labels = [], []
	real_font, real_tile = weekly._font, weekly._tile
	monkeypatch.setattr(weekly, "_font", lambda f, name, *a: fonts.append(name) or real_font(f, name, *a))
	monkeypatch.setattr(weekly, "_tile", lambda d, box, label, *a: labels.append(label) or real_tile(d, box, label, *a))
	rep = build_report(fixture(), Settings(), date(2026, 11, 30), date(2026, 12, 6))
	render_weekly(rep, title="Golden Eagle Speed Cam", label="2026-W49", crop=None, out=tmp_path / "w.png")
	assert "Doto.ttf" not in fonts and "OverpassMono.ttf" in fonts
	assert "UNDER 30 MPH" in labels and "85% DROVE AT OR UNDER" not in labels


def test_render_weekly_too_dark(tmp_path):
	rep = build_report(fixture(), Settings(), date(2026, 11, 30), date(2026, 12, 6))
	plain, dark = tmp_path / "plain.png", tmp_path / "dark.png"
	render_weekly(rep, title="Golden Eagle Speed Cam", label="2026-W49", crop=None, out=plain)
	render_weekly(rep, title="Golden Eagle Speed Cam", label="2026-W49", crop=None, out=dark, dark=True)
	assert Image.open(dark).size == (1200, 675)
	assert dark.read_bytes() != plain.read_bytes()  # "Too dark to see", not "No picture"
