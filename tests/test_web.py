import json

import pytest

from speedcam.config import Config
from speedcam.runtime import Runtime
from speedcam.store import DetectionStore
from speedcam.web import create_app
from tests.test_store import det

CAL = {"p1": [100, 480], "p2": [1100, 480], "distance": 10, "unit": "m"}


@pytest.fixture
def rt(tmp_path):
	return Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))


@pytest.fixture
def client(rt):
	return create_app(rt).test_client()


def test_get_config_has_image_size(client):
	data = client.get("/api/config").get_json()
	assert data["image"] == {"width": 1280, "height": 960}
	assert data["calibration"] is None
	assert data["hotspots"] == []


def test_post_calibration_saves(client, rt):
	r = client.post("/api/config", json={"calibration": CAL})
	assert r.status_code == 200
	assert r.get_json()["calibration"]["distance_m"] == pytest.approx(10.0)
	saved = json.loads(rt.config_path.read_text())
	assert saved["calibration"]["distance_m"] == pytest.approx(10.0)
	assert rt.config_version == 1


def test_post_config_invalid_keeps_old(client):
	client.post("/api/config", json={"calibration": CAL})
	r = client.post("/api/config", json={"calibration": dict(CAL, distance=0)})
	assert r.status_code == 400
	assert "distance" in r.get_json()["error"]
	assert client.get("/api/config").get_json()["calibration"]["distance_m"] == pytest.approx(10.0)


def test_post_config_not_json(client):
	r = client.post("/api/config", data="nope", content_type="application/json")
	assert r.status_code == 400
	assert "error" in r.get_json()


def test_detections_endpoint(client, rt):
	rows = [rt.store.add(det(second=s, track_id=s), "mph") for s in range(3)]
	assert client.get("/api/detections?n=2").get_json() == [{**r, "confident": True} for r in rows[::-1][:2]]


def test_detections_endpoint_can_leave_out_low_confidence(client, rt):
	rows = [rt.store.add(det(second=s, track_id=s, low=s == 1), "mph") for s in range(3)]
	kept = client.get("/api/detections?n=10&confident=1").get_json()
	assert [r["time"] for r in kept] == [rows[2]["time"], rows[0]["time"]]
	assert len(client.get("/api/detections?n=10").get_json()) == 3


def test_snapshot_served(client, rt):
	row = rt.store.add(det(), "mph")
	r = client.get("/" + row["snapshot"])
	assert r.status_code == 200
	assert r.data[:2] == b"\xff\xd8"


@pytest.mark.parametrize("path", ["/snaps/../config.json", "/snaps/..%2F..%2Fconfig.json", "/snaps/%2E%2E/%2E%2E/config.json"])
def test_snaps_path_traversal_blocked(client, rt, path):
	rt.config_path.write_text("{}")
	assert client.get(path).status_code == 404


def test_stream_serves_jpeg(client, rt):
	rt.set_jpeg(b"\xff\xd8x\xff\xd9")
	r = client.get("/stream.mjpg", buffered=False)
	assert r.mimetype == "multipart/x-mixed-replace"
	chunk = next(iter(r.response))
	r.close()
	assert b"--frame" in chunk
	assert b"\xff\xd8x\xff\xd9" in chunk


def test_events_stream_has_status(client, rt):
	r = client.get("/api/events", buffered=False)
	assert r.mimetype == "text/event-stream"
	chunk = next(iter(r.response))
	r.close()
	text = chunk.decode() if isinstance(chunk, bytes) else chunk
	assert text.startswith("event: status\ndata: ")
	assert json.loads(text.split("data: ", 1)[1])["fps"] == 0


def test_index_served(client):
	r = client.get("/")
	assert r.status_code == 200
	assert b"stream.mjpg" in r.data
	assert "—".encode() not in r.data


def test_clear_detections_endpoint(client, rt):
	for s in range(2):
		rt.store.add(det(second=s, track_id=s), "mph")
	q = rt.subscribe()
	r = client.post("/api/detections/clear", json={"confirm": True})
	assert r.status_code == 200
	assert r.get_json() == {"cleared": 2}
	assert client.get("/api/detections").get_json() == []
	assert q.get_nowait() == ("cleared", {"cleared": 2})
	with open(rt.store.csv_path, newline="", encoding="utf-8") as f:
		assert len(f.read().strip().splitlines()) == 3  # header + both passes: the log keeps them


def test_page_has_clear_detections_button(client):
	assert b'id="btn-clear-dets"' in client.get("/").data


def test_summary_endpoint_and_clear_event(client, rt):
	from datetime import datetime as _dt
	from speedcam.pipeline import Detection
	d = det(second=0, track_id=0, mps=4.0)
	rt.store.add(Detection(_dt.now().replace(microsecond=0), d.track_id, d.speed, d.label, d.snapshot, d.bbox), "mph")  # the signs show today
	got = client.get("/api/summary").get_json()
	assert {k: got[k] for k in ("count", "avg_mps", "min_mps", "max_mps")} == {"count": 1, "avg_mps": 4.0, "min_mps": 4.0, "max_mps": 4.0}
	assert "since_boot" in got and "boot_time" in got
	q = rt.subscribe()
	client.post("/api/detections/clear", json={"confirm": True})
	assert q.get_nowait() == ("cleared", {"cleared": 1})
	assert q.empty()  # clearing the list changes no numbers
	assert client.get("/api/summary").get_json()["count"] == 1


def test_page_has_average_sign(client):
	assert b'id="avg-sign"' in client.get("/").data


def test_page_has_min_and_top_signs(client):
	page = client.get("/").data
	assert b'id="min-sign"' in page and b'id="top-sign"' in page
	assert b'id="st-boot"' in page and b'id="st-count"' in page and b'id="st-rate"' in page


def test_clear_needs_json_confirm(client, rt):
	# a plain form post (what another website could send) must not wipe the log
	rt.store.add(det(), "mph")
	assert client.post("/api/detections/clear").status_code == 400
	assert client.post("/api/detections/clear", data="confirm=1", content_type="application/x-www-form-urlencoded").status_code == 400
	assert len(rt.store.recent()) == 1


def test_health_endpoint(rt):
	from speedcam import system
	app = create_app(rt, health=lambda: {"status": "ok", "temp_c": 50.0})
	assert app.test_client().get("/api/health").get_json() == {"status": "ok", "temp_c": 50.0}


@pytest.mark.parametrize("action,cmd", [
	("restart", ["sudo", "-n", "systemctl", "restart", "--no-block", "speedcam"]),
	("reboot", ["sudo", "-n", "systemctl", "reboot"]),
])
def test_system_actions_run_the_right_command(rt, action, cmd):
	ran = []
	c = create_app(rt, system_cmd=ran.append).test_client()
	r = c.post(f"/api/system/{action}", json={"confirm": True})
	assert r.status_code == 202
	assert ran == [cmd]


def test_system_actions_need_json_confirm(rt):
	ran = []
	c = create_app(rt, system_cmd=ran.append).test_client()
	assert c.post("/api/system/reboot").status_code == 400
	assert c.post("/api/system/reboot", json={"confirm": False}).status_code == 400
	assert c.post("/api/system/shutdown", json={"confirm": True}).status_code == 404
	assert ran == []


def test_page_has_pi_panel(client):
	page = client.get("/").data
	assert b'id="pi-panel"' in page and b'id="btn-reboot"' in page and b'id="st-health"' in page


def test_timezones_list(client):
	zones = client.get("/api/timezones").get_json()
	assert "America/Chicago" in zones and zones == sorted(zones)


def test_set_timezone_then_restart(rt):
	ran = []
	c = create_app(rt, system_cmd=ran.append).test_client()
	r = c.post("/api/system/timezone", json={"timezone": "America/Chicago"})
	assert r.status_code == 202
	# the app reads the zone at start, so it restarts to pick the new one up
	assert ran == [["sudo", "-n", "timedatectl", "set-timezone", "America/Chicago"],
		["sudo", "-n", "systemctl", "restart", "--no-block", "speedcam"]]


@pytest.mark.parametrize("body", [{"timezone": "Mars/Base"}, {"timezone": "../../etc/passwd"}, {}])
def test_set_timezone_rejects_unknown(rt, body):
	ran = []
	c = create_app(rt, system_cmd=ran.append).test_client()
	assert c.post("/api/system/timezone", json=body).status_code == 400
	assert ran == []


# ---------- report, publishing and weather routes ----------
from datetime import date, datetime, timedelta

from speedcam.weather import HomeAssistant, WeatherPoller


class FakeJobs:
	def __init__(self, start_ok=True, html="<html>ok</html>", fail=None):
		self.start_ok, self.html, self.fail = start_ok, html, fail
		self.started, self.pages = [], []
		self.running = False

	def start(self, mode):
		self.started.append(mode)
		return self.start_ok

	def page(self, start, end):
		self.pages.append((start, end))
		if self.fail:
			raise RuntimeError(self.fail)
		return self.html


def test_report_page(client, rt):
	rt.jobs = FakeJobs()
	r = client.get("/report?range=7d")
	assert r.status_code == 200 and r.mimetype == "text/html"
	assert r.get_data(as_text=True) == "<html>ok</html>"
	assert rt.jobs.pages == [(date.today() - timedelta(days=6), date.today())]


def test_report_bad_range_400(client, rt):
	rt.jobs = FakeJobs()
	r = client.get("/report?range=week")
	assert r.status_code == 400 and "Unknown range" in r.get_data(as_text=True)


def test_report_build_failure_500(client, rt):
	rt.jobs = FakeJobs(fail="ValueError: boom")
	r = client.get("/report")
	assert r.status_code == 500 and "The report could not be built: ValueError: boom" in r.get_data(as_text=True)


def test_site_path_traversal_404(client, rt):
	site = rt.store.data_dir / "site"
	site.mkdir(parents=True)
	(site / "index.html").write_text("hi")
	rt.config_path.write_text("{}")
	assert client.get("/site/index.html").status_code == 200
	assert client.get("/site/../config.json").status_code == 404
	assert client.get("/site/..%2f..%2fconfig.json").status_code == 404


def test_publish_needs_confirm_and_target(client, rt):
	rt.jobs = FakeJobs()
	assert client.post("/api/report/publish").status_code == 400
	r = client.post("/api/report/publish", json={"confirm": True})
	assert r.status_code == 400 and r.get_json()["error"] == "Set a publish target in Settings first."
	rt.update_config({"settings": {"publish_target": "speedcam-pub@192.168.1.101:"}})
	rt.jobs = FakeJobs(start_ok=False)
	r = client.post("/api/report/publish", json={"confirm": True})
	assert r.status_code == 409 and r.get_json()["error"] == "A publish is already running."
	rt.jobs = FakeJobs()
	assert client.post("/api/report/publish", json={"confirm": True}).status_code == 202
	assert rt.jobs.started == ["now"]


def test_report_status(client, rt):
	rt.jobs = FakeJobs()
	assert client.get("/api/report/status").get_json() == {"running": False, "last": None, "nightly": False, "target": ""}
	(rt.store.data_dir / "publish_status.json").write_text(json.dumps({"ok": True, "detail": "Published", "at": "2026-12-04T00:15:30", "mode": "nightly"}))
	assert client.get("/api/report/status").get_json()["last"]["detail"] == "Published"


STATE = {"state": "clear-night", "attributes": {"temperature": 58, "temperature_unit": "°F"}, "last_updated": "2026-12-04T01:05:35+00:00"}


def test_weather_endpoint_never_leaks_token(client, rt):
	assert client.get("/api/weather").get_json()["state"] == "not set up"
	rt.weather = WeatherPoller(HomeAssistant("http://ha:8123", "SECRET", get=lambda path: STATE), lambda: "weather.home")
	rt.weather.poll_once()
	body = client.get("/api/weather").get_data(as_text=True)
	assert "SECRET" not in body and "SECRET" not in client.get("/api/config").get_data(as_text=True)
	data = json.loads(body)
	assert data["state"] == "connected" and data["reading"]["label"] == "clear" and data["location_set"] is False


def test_config_has_limit_floor_and_labels(client):
	data = client.get("/api/config").get_json()
	assert data["limit"] == 25 and data["floor"] == 5
	assert data["weather_labels"]["clear-night"] == "clear"


def test_sse_status_has_time(client):
	r = client.get("/api/events", buffered=False)
	first = next(iter(r.response)).decode()
	r.close()
	assert first.startswith("event: status")
	status = json.loads(first.split("data: ", 1)[1])
	assert "time" in status and "weather" in status


def test_view_serves_the_picture_with_corners(client, rt):
	row = rt.store.add(det(), "mph")
	raw = (rt.store.data_dir / row["snapshot"]).read_bytes()
	r = client.get("/view/" + row["snapshot"])
	assert r.status_code == 200 and r.mimetype == "image/jpeg"
	assert r.data != raw  # the corners are drawn on a copy
	assert (rt.store.data_dir / row["snapshot"]).read_bytes() == raw  # the saved snapshot stays clean
	assert client.get("/view/snaps/../config.json").status_code == 404
	assert client.get("/view/snaps/2026-01-01/missing.jpg").status_code == 404


def test_thumbnails_open_the_stamped_view():
	from pathlib import Path
	js = (Path(__file__).parent.parent / "speedcam" / "static" / "cards.js").read_text()
	assert 'a.href = "/view/" + row.snapshot' in js


def test_checks_through_the_api(client, rt):
	from tests.test_store import det
	rt.store.add(det(second=1, track_id=1, mps=29 / 2.2369363), "mph")  # 29 mph L→R
	r = client.post("/api/config", json={"add_cal_check": {"date": "2026-12-01", "driven": 25, "measured": 27, "unit": "mph", "direction": "L→R"}})
	assert r.status_code == 200 and r.json["corrections"] == {"L→R": {"factor": pytest.approx(25 / 27), "drives": 1}}
	assert client.get("/api/detections").json[0]["speed"] == "26.9"  # the page's rows follow the correction
	r = client.post("/api/config", json={"edit_cal_check": {"index": 0, "use": False}})
	assert r.json["corrections"] == {} and r.json["cal_checks"][0]["use"] is False
	assert client.get("/api/detections").json[0]["speed"] == "29.0"
	r = client.post("/api/config", json={"edit_cal_check": {"index": 3, "use": True}})
	assert r.status_code == 400 and "no such" in r.json["error"].lower()


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def test_reminder_downloads_a_word_file(client, rt):
	import io
	import zipfile
	row = rt.store.add(det(), "mph")
	raw = (rt.store.data_dir / row["snapshot"]).read_bytes()
	r = client.get("/reminder/" + row["snapshot"])
	assert r.status_code == 200 and r.mimetype == DOCX
	assert r.headers["Content-Disposition"] == "attachment; filename=speed-reminder-2026-12-03-1200.docx"
	assert r.headers["Cache-Control"] == "no-store"
	assert "word/document.xml" in zipfile.ZipFile(io.BytesIO(r.data)).namelist()
	assert (rt.store.data_dir / row["snapshot"]).read_bytes() == raw  # the saved snapshot stays clean


def test_reminder_refuses_what_it_cant_show(client, rt):
	import shutil
	assert client.get("/reminder/snaps/../config.json").status_code == 404
	assert client.get("/reminder/snaps/2026-01-01/missing.jpg").status_code == 404
	listed = rt.store.add(det(second=1, track_id=1), "mph")
	unlisted = rt.store.data_dir / "snaps" / "2026-12-03" / "unlisted.jpg"
	shutil.copy(rt.store.data_dir / listed["snapshot"], unlisted)
	assert client.get("/reminder/snaps/2026-12-03/unlisted.jpg").status_code == 404  # not a pass in the list
	gone = rt.store.add(det(second=2, track_id=2), "mph")
	(rt.store.data_dir / gone["snapshot"]).unlink()  # the nightly cleanup took the picture
	assert client.get("/reminder/" + gone["snapshot"]).status_code == 404


def test_reminder_uses_corrected_speeds(client, rt, monkeypatch):
	import speedcam.reminder as reminder
	seen = []
	real = reminder.car_picture
	monkeypatch.setattr(reminder, "car_picture", lambda snap, p, unit: seen.append(p) or real(snap, p, unit))
	row = rt.store.add(det(mps=20 / 2.2369363), "mph")  # 20 mph L→R
	assert client.post("/api/config", json={"add_cal_check": {"date": "2026-12-01", "driven": 18, "measured": 20,
		"unit": "mph", "direction": "L→R"}}).status_code == 200
	assert client.get("/reminder/" + row["snapshot"]).status_code == 200
	assert seen[0].mps * 2.2369363 == pytest.approx(18, abs=0.01)


def test_over_limit_rows_offer_the_reminder():
	from pathlib import Path
	js = (Path(__file__).parent.parent / "speedcam" / "static" / "cards.js").read_text()
	assert '"/reminder/" + row.snapshot' in js and '"Print reminder"' in js and ".download" in js


def test_reminder_starts_at_the_limit_plus_five(client):
	from pathlib import Path
	assert client.get("/api/config").get_json()["remind_at"] == 30
	js = (Path(__file__).parent.parent / "speedcam" / "static" / "cards.js").read_text()
	assert "shown >= cfg.remind_at" in js  # the +N diamond still marks anything over the limit


MPH = 2.2369363


def at(hh, mm, ss, mph, way="L→R", track=1):
	"""A pass on 2026-12-03 at a given time, speed and direction."""
	from dataclasses import replace
	from datetime import datetime
	return replace(det(track_id=track, mps=mph / MPH), time=datetime(2026, 12, 3, hh, mm, ss), label=way)


def test_gallery_days(client, rt):
	snaps = rt.store.data_dir / "snaps"
	rt.store.add(det(), "mph")  # makes snaps/2026-12-03
	(snaps / "2026-12-01").mkdir()
	(snaps / "2026-12-01" / "a.jpg").write_bytes(b"x")
	(snaps / "2026-11-30").mkdir()  # emptied by retention
	(snaps / "junk").mkdir()
	assert client.get("/api/gallery/days").get_json() == ["2026-12-03", "2026-12-01"]


def test_gallery_filters_and_pages(client, rt):
	for hh, mm, ss, mph, way in ((7, 10, 0, 20, "L→R"), (12, 0, 1, 31, "L→R"), (12, 0, 2, 26, "R→L"), (17, 30, 0, 40, "R→L")):
		rt.store.add(at(hh, mm, ss, mph, way, track=ss + mm), "mph")
	def times(query):
		data = client.get("/api/gallery?day=2026-12-03" + query).get_json()
		return [r["time"][11:] for r in data["rows"]]
	everything = client.get("/api/gallery?day=2026-12-03").get_json()
	assert (everything["total"], everything["page"], everything["pages"], everything["per"]) == (4, 1, 1, 25)
	assert times("") == ["17:30:00", "12:00:02", "12:00:01", "07:10:00"]  # newest first
	assert times("&from=12&to=17") == ["12:00:02", "12:00:01"]  # 17:30 is past "to 5 PM"
	assert times("&min=30") == ["17:30:00", "12:00:01"]
	assert times("&dir=R%E2%86%92L") == ["17:30:00", "12:00:02"]
	assert times("&min=30&dir=L%E2%86%92R&from=12") == ["12:00:01"]
	assert client.get("/api/gallery?day=2026-12-04").get_json()["total"] == 0


def test_gallery_pages_of_25_50_100(client, rt):
	for i in range(27):
		rt.store.add(at(9, 0, i, 20, track=i + 1), "mph")
	first = client.get("/api/gallery?day=2026-12-03").get_json()
	assert (len(first["rows"]), first["total"], first["pages"]) == (25, 27, 2)
	second = client.get("/api/gallery?day=2026-12-03&page=2").get_json()
	assert [r["time"][11:] for r in second["rows"]] == ["09:00:01", "09:00:00"]
	assert len(client.get("/api/gallery?day=2026-12-03&per=50").get_json()["rows"]) == 27
	assert client.get("/api/gallery?day=2026-12-03&page=9").get_json()["page"] == 2  # past the end: the last page


def test_gallery_rows_are_corrected(client, rt):
	rt.store.add(at(8, 0, 0, 20), "mph")
	assert client.post("/api/config", json={"add_cal_check": {"date": "2026-12-01", "driven": 18, "measured": 20,
		"unit": "mph", "direction": "L→R"}}).status_code == 200
	row = client.get("/api/gallery?day=2026-12-03").get_json()["rows"][0]
	assert float(row["speed_mps"]) * MPH == pytest.approx(18, abs=0.01)
	assert client.get("/api/gallery?day=2026-12-03&min=19").get_json()["total"] == 0  # filtered on the corrected speed


def test_gallery_leaves_out_missing_pictures(client, rt):
	keep = rt.store.add(at(8, 0, 0, 20), "mph")
	gone = rt.store.add(at(8, 0, 1, 20, track=2), "mph")
	(rt.store.data_dir / gone["snapshot"]).unlink()
	data = client.get("/api/gallery?day=2026-12-03").get_json()
	assert data["total"] == 1 and data["rows"][0]["snapshot"] == keep["snapshot"]


def test_gallery_rejects_bad_params(client):
	for q in ("", "?day=yesterday", "?day=2026-12-03&per=30", "?day=2026-12-03&page=0", "?day=2026-12-03&from=5&to=5",
			"?day=2026-12-03&to=25", "?day=2026-12-03&min=-1", "?day=2026-12-03&dir=up", "?day=2026-12-03&page=x"):
		assert client.get("/api/gallery" + q).status_code == 400, q


def test_thumb_is_a_small_cached_jpeg(client, rt):
	import io
	from PIL import Image
	row = rt.store.add(det(), "mph")
	r = client.get("/thumb/" + row["snapshot"])
	assert r.status_code == 200 and r.mimetype == "image/jpeg"
	assert Image.open(io.BytesIO(r.data)).size == (400, 300)
	assert "immutable" in r.headers["Cache-Control"]
	assert client.get("/thumb/snaps/2026-12-03/missing.jpg").status_code == 404


def test_snapshot_routes_stay_inside_snaps(client, rt):
	rt.store.add(det(), "mph")  # detections.csv now exists beside snaps/
	for route in ("/view/", "/reminder/", "/thumb/"):
		for p in ("snaps/../detections.csv", "snaps//etc/hostname", "detections.csv"):
			assert client.get(route + p).status_code == 404, route + p


def test_reminder_and_view_for_a_pass_only_in_the_log(tmp_path, monkeypatch):
	import speedcam.store as store_mod
	monkeypatch.setattr(store_mod, "RECENT_MAX", 1)
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))
	client = create_app(rt).test_client()
	old = rt.store.add(at(8, 0, 0, 33), "mph")
	rt.store.add(at(8, 0, 1, 20, track=2), "mph")  # pushes the first out of the list
	assert old["snapshot"] not in [r["snapshot"] for r in rt.store.recent(10)]
	assert client.get("/reminder/" + old["snapshot"]).status_code == 200
	raw = (rt.store.data_dir / old["snapshot"]).read_bytes()
	assert client.get("/view/" + old["snapshot"]).data != raw  # stamped, not the plain picture


def test_gallery_page_is_served(client):
	r = client.get("/gallery")
	assert r.status_code == 200 and r.mimetype == "text/html"
	assert b'id="gal-list"' in r.data
