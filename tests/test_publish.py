import fcntl
import json
import re
import subprocess
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from speedcam.config import Config, Settings, save_config
from speedcam.geometry import Calibration
from speedcam.pipeline import Detection
from speedcam.publish import build_site, main, publish, render_page, rsync_command, run_job
from speedcam.store import DetectionStore
from tests.test_store import det

MPH = 1 / 2.2369363
TODAY = date(2026, 12, 9)  # a Wednesday; the last full week is Nov 30 to Dec 6 (2026-W49)
CAL = Calibration.from_input((100, 480), (1100, 480), 20, "ft")


def add(store, t, mph, track_id, bbox=(600, 500, 140, 45)):
	d = det(track_id=track_id, mps=mph * MPH)
	return store.add(Detection(t, d.track_id, d.speed, d.label, d.snapshot, bbox), "mph")


@pytest.fixture
def data(tmp_path):
	store = DetectionStore(tmp_path / "data")
	add(store, datetime(2026, 11, 20, 10, 0), 30, 1)
	add(store, datetime(2026, 12, 1, 8, 0), 36, 2)
	add(store, datetime(2026, 12, 2, 17, 0), 26, 3)
	add(store, datetime(2026, 12, 8, 9, 0), 31, 4)
	gone = add(store, datetime(2026, 12, 8, 10, 0), 40, 5)
	(tmp_path / "data" / gone["snapshot"]).unlink()  # its picture was pruned
	return tmp_path / "data"


def cfg(**settings):
	return Config(calibration=CAL, settings=Settings(**settings))


def config_file(tmp_path, **settings):
	path = tmp_path / "config.json"
	save_config(cfg(**settings), path)
	return path


def htmls(site):
	return sorted(site.rglob("*.html"))


def test_build_site_layout(data):
	site = build_site(data, cfg(), TODAY)
	for rel in ("index.html", "30-days.html", "month/2026-11.html", "month/2026-12.html", "week/2026-W49.png",
			"week/latest.png", "style.css", "fonts/Overpass.ttf", "fonts/Doto.ttf", "fonts/OverpassMono.ttf", "robots.txt"):
		assert (site / rel).is_file(), rel
	assert (site / "robots.txt").read_text() == "User-agent: *\nDisallow: /\n"
	for page in htmls(site):
		text = page.read_text()
		assert "<script" not in text.lower() and "—" not in text, page
		assert 'href="/' not in text and 'src="/' not in text, page  # relative links only
	assert "December 2026" in (site / "index.html").read_text()  # the archive list
	assert list((site / "img").glob("*.jpg"))


def test_month_pages_use_parent_paths(data):
	site = build_site(data, cfg(), TODAY)
	text = (site / "month" / "2026-12.html").read_text()
	assert 'href="../style.css?v=' in text and 'href="../index.html"' in text


def test_stale_crop_removed(data):
	stale = data / "site" / "img" / "old.jpg"
	stale.parent.mkdir(parents=True)
	stale.write_bytes(b"x")
	build_site(data, cfg(), TODAY)
	assert not stale.exists()


def test_missing_snapshot_gets_no_crop(data):
	site = build_site(data, cfg(), TODAY)
	assert not [p for p in (site / "img").glob("*.jpg") if "100000_000000_5" in p.name]
	assert "No picture" in (site / "index.html").read_text()


def test_publish_mirrors_local_target_with_delete(data, tmp_path):
	site = build_site(data, cfg(), TODAY)
	target = tmp_path / "target"
	target.mkdir()
	(target / "stale.txt").write_text("old")
	result = publish(site, str(target), tmp_path / "no-key")
	assert result["ok"], result
	assert (target / "index.html").is_file() and (target / "fonts" / "Doto.ttf").is_file()
	assert not (target / "stale.txt").exists()


def test_rsync_command_remote():
	key = Path("/home/pi/.ssh/speedcam_publish")
	assert rsync_command(Path("/d/site"), "speedcam-pub@192.168.1.101:", key) == [
		"rsync", "-a", "--delete", "--chmod=D755,F644", "-e",
		"ssh -i /home/pi/.ssh/speedcam_publish -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15",
		"/d/site/", "speedcam-pub@192.168.1.101:",
	]
	assert "-e" not in rsync_command(Path("/d/site"), "/tmp/target", key)


def test_publish_failure_detail(tmp_path):
	stderr = ("speedcam-pub@192.168.1.101: Permission denied (publickey).\n"
		"rsync: connection unexpectedly closed (0 bytes received so far) [sender]\n"
		"rsync error: unexplained error (code 255) at io.c(232) [sender=3.4.1]\n")
	fake = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 255, "", stderr)
	result = publish(tmp_path, "speedcam-pub@192.168.1.101:", tmp_path / "key", run=fake)
	assert result["ok"] is False and "Permission denied" in result["detail"]


def test_nightly_off_builds_without_upload(data, tmp_path):
	calls = []
	result = run_job(data, config_file(tmp_path), "nightly", today=TODAY, run=lambda *a, **k: calls.append(a))
	assert result["ok"] and result["detail"] == "Built the site. Nightly publishing is off."
	assert calls == []
	assert json.loads((data / "publish_status.json").read_text())["mode"] == "nightly"
	assert (data / "site" / "index.html").is_file()


def test_now_without_target(data, tmp_path):
	result = run_job(data, config_file(tmp_path), "now", today=TODAY)
	assert result["ok"] is False and result["detail"] == "No publish target set in Settings."


def test_now_publishes_to_target(data, tmp_path):
	calls = []

	def fake(cmd, **kw):
		calls.append(cmd)
		return subprocess.CompletedProcess(cmd, 0, "", "")
	result = run_job(data, config_file(tmp_path, publish_target="speedcam-pub@192.168.1.101:"), "now", today=TODAY, run=fake)
	assert result["ok"], result
	assert calls and calls[0][0] == "rsync" and calls[0][-1] == "speedcam-pub@192.168.1.101:"


def test_lock_held(data, tmp_path):
	with open(data / "publish.lock", "w") as held:
		fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
		result = run_job(data, config_file(tmp_path), "now", today=TODAY)
	assert result == {**result, "ok": False, "detail": "A publish is already running."}


def test_nightly_prunes(data, tmp_path):
	store = DetectionStore(data)
	old = add(store, datetime(2026, 10, 20, 9, 0), 11, 6)  # 50 days old and not speeding
	run_job(data, config_file(tmp_path), "nightly", today=TODAY, run=lambda *a, **k: None)
	assert not (data / old["snapshot"]).exists()


def test_render_page_has_toolbar_and_assets(data, tmp_path):
	text = render_page(data, config_file(tmp_path), date(2026, 12, 3), TODAY)
	assert "/site/style.css" in text and "/static/report-page.js" in text and "Publish now" in text
	assert (data / "site" / "style.css").is_file() and (data / "site" / "fonts" / "Doto.ttf").is_file()
	assert list((data / "site" / "img").glob("*.jpg"))


def test_main_page_prints_html(data, tmp_path, capsysbinary):
	code = main(["page", "--start", "2026-12-03", "--end", "2026-12-09", "--data", str(data), "--config", str(config_file(tmp_path))])
	assert code == 0
	assert capsysbinary.readouterr().out.startswith(b"<!doctype html>")


def test_publish_process_does_not_load_opencv():
	# importing OpenCV takes ~7 s of CPU on the throttled Pi and cost the camera frames;
	# the report process never needs it
	import sys
	code = "import sys, speedcam.publish, speedcam.jobs; print('cv2' in sys.modules)"
	r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).parent.parent)
	assert r.stdout.strip() == "False", r.stderr


def test_weekly_link_only_when_an_image_exists(data, tmp_path):
	cfg_path = config_file(tmp_path)
	text = render_page(data, cfg_path, date(2026, 12, 3), TODAY)
	assert "/site/week/latest.png" not in text
	assert "The first weekly image is made after the first full week" in text
	build_site(data, cfg(), TODAY)  # makes week/2026-W49.png and latest.png
	assert "/site/week/latest.png" in render_page(data, cfg_path, date(2026, 12, 3), TODAY)


def test_nightly_pages_end_yesterday(data, tmp_path):
	# the nightly run happens at 00:15: its 7- and 30-day pages cover whole days only
	run_job(data, config_file(tmp_path), "nightly", today=TODAY, run=lambda *a, **k: None)
	assert "Dec 2 to Dec 8, 2026" in (data / "site" / "index.html").read_text()
	assert "Nov 9 to Dec 8, 2026" in (data / "site" / "30-days.html").read_text()
	assert (data / "site" / "week" / "2026-W49.png").is_file()  # the weekly image still uses today's last full week


def test_publish_now_pages_include_today(data, tmp_path):
	ok = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", "")
	run_job(data, config_file(tmp_path, publish_target="speedcam-pub@192.168.1.101:"), "now", today=TODAY, run=ok)
	assert "Dec 3 to Dec 9, 2026" in (data / "site" / "index.html").read_text()


def site_files(data):
	return sorted(p.relative_to(data / "site").as_posix() for p in (data / "site").rglob("*") if p.is_file())


def first_build(data, tmp_path):
	cfgp = config_file(tmp_path)
	assert run_job(data, cfgp, "nightly", today=TODAY, run=lambda *a, **k: None)["ok"]
	return cfgp, site_files(data)


def test_missing_log_keeps_the_site(data, tmp_path):
	cfgp, before = first_build(data, tmp_path)
	(data / "detections.csv").rename(data / "moved-away.csv")
	result = run_job(data, cfgp, "nightly", today=TODAY, run=lambda *a, **k: None)
	assert result["ok"] is False and "missing" in result["detail"]
	assert site_files(data) == before


def test_shrunken_log_keeps_the_site_and_publishes_nothing(data, tmp_path):
	cfgp, before = first_build(data, tmp_path)
	lines = (data / "detections.csv").read_text(encoding="utf-8").splitlines(keepends=True)
	lines[1] = lines[1].replace(",mph,", ',"mph,', 1)  # a stray quote swallows every later row
	(data / "detections.csv").write_text("".join(lines), encoding="utf-8")
	calls = []
	cfgp = config_file(tmp_path, publish_target="speedcam-pub@192.168.1.101:")
	result = run_job(data, cfgp, "now", today=TODAY, run=lambda cmd, **kw: calls.append(cmd))
	assert result["ok"] is False and "fewer" in result["detail"]
	assert calls == [] and site_files(data) == before


def test_damaged_log_is_reported(data, tmp_path):
	from speedcam.report import read_passes
	with open(data / "detections.csv", "a", encoding="utf-8") as f:
		f.write('2026-12-09T08:00:00,"' + "x" * 200000 + '"\n')  # a field past the csv limit
	problems = []
	read_passes(data / "detections.csv", datetime.min, datetime.max, problems)
	assert problems and "damaged" in problems[0]


def test_crops_carry_the_corner_stamp_version_and_unit(data):
	site = build_site(data, cfg(), TODAY)
	names = [p.name for p in (site / "img").glob("*.jpg")]
	from speedcam.stamp import STAMP_VERSION
	assert names and all(n.endswith(f"-{STAMP_VERSION}-mph-k1.0000.jpg") for n in names)


def test_crop_name_changes_with_the_correction():
	from speedcam.publish import _crop_name
	from speedcam.report import Pass
	p = Pass(datetime(2026, 12, 3, 16, 52, 10), 11.0, 10.0, 12.0, "L→R", True, "sunny", 60.0, "°F", "day",
		"snaps/2026-12-03/165210_000000_1.jpg", (500, 400, 80, 60))
	a = _crop_name(p, "mph")
	b = _crop_name(Pass(*[getattr(p, f) for f in Pass.__slots__ if f != "factor"], factor=0.9), "mph")
	assert a and b and a != b and a.endswith(".jpg") and b.endswith(".jpg")


def test_weekly_images_follow_the_correction(data):
	# a new check re-corrects every pass, so every weekly image is redrawn, not just this week's
	from speedcam.config import CalCheck
	site = data / "site"
	build_site(data, cfg(), date(2026, 11, 25))  # draws 2026-W47 (Nov 16 to 22, the Nov 20 pass)
	build_site(data, cfg(), TODAY)  # draws 2026-W49
	images = [site / "week" / n for n in ("2026-W47.png", "2026-W49.png", "latest.png")]
	before = [p.read_bytes() for p in images]
	checked = Config(calibration=CAL, settings=Settings(), cal_checks=(CalCheck("2026-12-01", 25.0, 29.0, "mph", "L→R"),))
	build_site(data, checked, TODAY)
	after = [p.read_bytes() for p in images]
	assert all(a != b for a, b in zip(after, before))
	build_site(data, cfg(), TODAY)  # the check switched off again: back to the raw readings
	assert [p.read_bytes() for p in images] == before


def _snapshot_at(data, t):
	import csv
	with open(data / "detections.csv", newline="") as f:
		return next(r["snapshot"] for r in csv.DictReader(f) if r["time"].startswith(t))


def _night(path):
	frame = np.full((960, 1280, 3), 2, np.uint8)
	frame[540:560, 600:640] = 255  # headlights
	Image.fromarray(frame).save(path, "JPEG")


def test_dark_pictures_stay_off_fastest_passes(data, tmp_path, monkeypatch):
	import speedcam.publish as pub
	snap = _snapshot_at(data, "2026-12-08T10:00")  # the 40 mph pass, the week's fastest
	_night(data / snap)
	asked = []
	real = pub.too_dark
	monkeypatch.setattr(pub, "too_dark", lambda path: asked.append(path) or real(path))
	site = build_site(data, cfg(), TODAY)
	assert len(asked) == len(set(asked))  # each picture is looked at once per build
	assert not [p for p in (site / "img").glob("*.jpg") if Path(snap).stem in p.name]
	for page in ((site / "index.html").read_text(), render_page(data, config_file(tmp_path), date(2026, 12, 3), TODAY)):
		top, fastest = page.split(">Fastest passes<", 1)
		assert '<span class="plate">40</span>' in top  # TOP SPEED still counts it
		assert "1 pass left out: too dark to see." in fastest
		assert '<span class="plate">40</span>' not in fastest.split("</section>", 1)[0]


def test_dark_top_pass_in_the_weekly_image(data, monkeypatch):
	_night(data / _snapshot_at(data, "2026-12-01T08:00"))  # the 36 mph pass, 2026-W49's fastest
	drawn = []
	monkeypatch.setattr("speedcam.publish.render_weekly", lambda rep, **kw: drawn.append((rep.top, kw)))
	build_site(data, cfg(), TODAY)
	top, kw = drawn[-1]
	assert round(top.mps / MPH) == 36 and kw["dark"] is True and kw["crop"] is None


def _cal(page):
	text = page if isinstance(page, str) else page.read_text()
	return text.split('<aside class="cal"', 1)[1].split("</aside>", 1)[0]


def _card(text, day):
	"""One day's card, up to its Close button."""
	return text.split(f'id="day-{day}"', 1)[1].split('popovertargetaction="hide"', 1)[0]


def test_every_page_has_its_month_calendar(data):
	site = build_site(data, cfg(), TODAY)
	for name in ("index.html", "30-days.html"):
		c = _cal(site / name)
		assert "December 2026" in c and '<a class="cal-nav" href="month/2026-11.html"' in c and c.count('<a class="cal-nav"') == 1
	nov, dec = _cal(site / "month" / "2026-11.html"), _cal(site / "month" / "2026-12.html")
	assert "November 2026" in nov and '<a class="cal-nav" href="../month/2026-12.html"' in nov and nov.count('<a class="cal-nav"') == 1
	assert '<a class="cal-nav" href="../month/2026-11.html"' in dec and dec.count('<a class="cal-nav"') == 1
	assert 'popovertarget="day-2026-11-20"' in nov and 'popovertarget="day-2026-12-08"' in dec


def test_calendar_days_stop_at_the_pages_last_day(data):
	add(DetectionStore(data), datetime(2026, 12, 9, 7, 0), 33, 6)
	site = build_site(data, cfg(), TODAY, date(2026, 12, 8))  # the nightly build: its pages end yesterday
	for name in ("index.html", "month/2026-12.html"):
		c = _cal(site / name)
		assert 'popovertarget="day-2026-12-08"' in c and 'popovertarget="day-2026-12-09"' not in c, name


def test_calendar_photos_are_on_the_site(data):
	site = build_site(data, cfg(), TODAY)
	dec = _cal(site / "month" / "2026-12.html")
	src = re.search(r'<img src="\.\./(img/[^"]+)"', _card(dec, "2026-12-01")).group(1)
	assert (site / src).is_file()
	pruned = _card(dec, "2026-12-08")  # the day's fastest, 40 mph, lost its picture
	assert "No picture" in pruned and "<img" not in pruned
	assert "<img" not in _card(dec, "2026-12-02")  # 26 mph: no Speeder that day, so nobody is pictured


def test_pi_report_page_has_the_calendar(data, tmp_path):
	cfgp = config_file(tmp_path)
	c = _cal(render_page(data, cfgp, date(2026, 12, 3), date(2026, 12, 8), today=TODAY))
	assert "December 2026" in c and c.count('<a class="cal-nav"') == 1
	assert '<a class="cal-nav" href="/report?start=2026-11-01&amp;end=2026-11-30"' in c
	assert 'popovertarget="day-2026-12-01"' in c and 'popovertarget="day-2026-12-08"' in c  # the month, not just the range
	assert 'src="/site/img/' in _card(c, "2026-12-01")
	nov = _cal(render_page(data, cfgp, date(2026, 11, 1), date(2026, 11, 30), today=TODAY))
	assert '<a class="cal-nav" href="/report?start=2026-12-01&amp;end=2026-12-09"' in nov
	assert nov.count('<a class="cal-nav"') == 1  # the log starts in November
	assert 'popovertarget="day-2026-11-20"' in nov


def test_the_public_site_never_has_car_names(data):
	snap = sorted((data / "snaps").rglob("*.jpg"))[0].relative_to(data).as_posix()
	(data / "cars").mkdir()
	(data / "cars" / "cars.json").write_text(json.dumps({"version": 1, "next_id": 2, "cars": [
		{"id": 1, "name": "zzblueFJzz", "passes": [snap], "dismissed": [], "flag_yes": []}]}))
	site = build_site(data, cfg(), TODAY)
	assert not any("zzblueFJzz" in f.read_text(errors="ignore") for f in site.rglob("*") if f.is_file())


# ---------- removed passes ----------

def _dec8(page):
	return _card(_cal(page), "2026-12-08")


def test_removed_passes_leave_the_site_without_tripping_the_guard(data, tmp_path):
	cfgp, _ = first_build(data, tmp_path)
	month = data / "site" / "month" / "2026-12.html"
	assert "2 vehicles" in _dec8(month)
	DetectionStore(data).remove(_snapshot_at(data, "2026-12-08T09"), now=datetime(2026, 12, 9, 8))
	result = run_job(data, cfgp, "nightly", today=TODAY, run=lambda *a, **k: None)
	assert result["ok"], result
	assert "1 vehicle," in _dec8(month)
	assert json.loads((data / "site_state.json").read_text())["passes"] == 5  # the log's rows, removed ones too


def test_a_removal_redraws_the_weekly_images(data):
	site = data / "site"
	build_site(data, cfg(), TODAY)  # draws 2026-W49 (Nov 30 to Dec 6: the Dec 1 and Dec 2 passes)
	before = (site / "week" / "2026-W49.png").read_bytes()
	DetectionStore(data).remove(_snapshot_at(data, "2026-12-01"), now=datetime(2026, 12, 9, 8))
	build_site(data, cfg(), TODAY)
	assert (site / "week" / "2026-W49.png").read_bytes() != before


def test_nightly_purges_old_removed_pictures(data, tmp_path):
	from datetime import timedelta
	store = DetectionStore(data)
	old, recent = _snapshot_at(data, "2026-12-01"), _snapshot_at(data, "2026-12-02")
	store.remove(old, now=datetime.now() - timedelta(days=31))
	store.remove(recent, now=datetime.now() - timedelta(days=2))
	run_job(data, config_file(tmp_path), "nightly", today=TODAY, run=lambda *a, **k: None)
	assert not (data / "removed" / old).exists() and (data / "removed" / recent).exists()
	assert DetectionStore(data).is_removed(old)


def test_pi_report_page_leaves_removed_out(data, tmp_path):
	cfgp = config_file(tmp_path)
	page = lambda: render_page(data, cfgp, date(2026, 12, 3), date(2026, 12, 8), today=TODAY)
	assert "2 vehicles" in _dec8(page())
	DetectionStore(data).remove(_snapshot_at(data, "2026-12-08T09"), now=datetime(2026, 12, 9, 8))
	assert "1 vehicle," in _dec8(page())
