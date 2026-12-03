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
