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
	assert client.get("/api/detections?n=2").get_json() == rows[::-1][:2]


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


def test_page_has_clear_detections_button(client):
	assert b'id="btn-clear-dets"' in client.get("/").data


def test_summary_endpoint_and_clear_event(client, rt):
	rt.store.add(det(second=0, track_id=0, mps=4.0), "mph")
	got = client.get("/api/summary").get_json()
	assert {k: got[k] for k in ("count", "avg_mps", "min_mps", "max_mps")} == {"count": 1, "avg_mps": 4.0, "min_mps": 4.0, "max_mps": 4.0}
	assert "since_boot" in got and "boot_time" in got
	q = rt.subscribe()
	client.post("/api/detections/clear", json={"confirm": True})
	events = dict([q.get_nowait(), q.get_nowait()])
	assert events["summary"]["count"] == 0 and events["summary"]["since_boot"] == 0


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
