"""Remove and Undo over HTTP: one pass at a time, and never final on one click."""
from datetime import datetime

import pytest

from speedcam.config import Config
from speedcam.pipeline import Detection
from speedcam.runtime import Runtime
from speedcam.store import DetectionStore
from speedcam.web import create_app
from tests.test_store import det


@pytest.fixture
def rt(tmp_path):
	return Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))


@pytest.fixture
def client(rt):
	return create_app(rt).test_client()


def at(when, track_id):
	d = det(track_id=track_id)
	return Detection(when, d.track_id, d.speed, d.label, d.snapshot, d.bbox)


def two_days(rt):
	"""Three passes on Dec 3 and the only pass of Dec 4."""
	dec3 = [rt.store.add(det(second=s, track_id=s), "mph")["snapshot"] for s in range(3)]
	dec4 = rt.store.add(at(datetime(2026, 12, 4, 9, 30), 9), "mph")["snapshot"]
	return dec3, dec4


def listed(client, day):
	return [r["snapshot"] for r in client.get(f"/api/gallery?day={day}").get_json()["rows"]]


def remove(client, snapshot):
	return client.post("/api/passes/remove", json={"snapshot": snapshot})


def restore(client, snapshot):
	return client.post("/api/passes/restore", json={"snapshot": snapshot})


def test_remove_then_undo(client, rt):
	dec3, _ = two_days(rt)
	r = remove(client, dec3[1])
	assert r.status_code == 200 and r.get_json() == {"removed": dec3[1]}
	assert listed(client, "2026-12-03") == [dec3[2], dec3[0]]
	for url in ("/view/", "/thumb/", "/"):
		assert client.get(url + dec3[1]).status_code == 404, url
	r = restore(client, dec3[1])
	assert r.status_code == 200 and r.get_json() == {"restored": dec3[1]}
	assert listed(client, "2026-12-03") == dec3[::-1]
	assert client.get("/view/" + dec3[1]).status_code == 200


def test_remove_twice_is_409(client, rt):
	dec3, dec4 = two_days(rt)
	assert remove(client, dec3[0]).status_code == 200
	r = remove(client, dec3[0])
	assert r.status_code == 409 and r.get_json() == {"error": "That pass is already removed."}
	r = restore(client, dec4)
	assert r.status_code == 409 and r.get_json() == {"error": "That pass isn't removed."}
	assert listed(client, "2026-12-04") == [dec4]


def test_bad_requests(client, rt):
	dec3, _ = two_days(rt)
	rt.config_path.write_text("{}")
	for url in ("/api/passes/remove", "/api/passes/restore"):
		for bad in ({}, {"data": {"snapshot": dec3[0]}}, {"json": {"snapshot": 5}}, {"json": [dec3[0]]}):
			r = client.post(url, **bad)
			assert r.status_code == 400 and r.get_json() == {"error": "Bad request."}, (url, bad)
	for name in ("snaps/../config.json", "snaps/../../config.json", "snaps/2026-12-03/nope.jpg"):
		r = remove(client, name)
		assert r.status_code == 404 and r.get_json() == {"error": "That pass isn't in the gallery."}, name
	assert rt.config_path.read_text() == "{}"
	assert listed(client, "2026-12-03") == dec3[::-1]
	assert not (rt.store.data_dir / "removed.json").exists()


def test_the_last_picture_of_a_day_takes_the_day_with_it(client, rt):
	_, dec4 = two_days(rt)
	assert client.get("/api/gallery/days").get_json() == ["2026-12-04", "2026-12-03"]
	assert remove(client, dec4).status_code == 200
	assert client.get("/api/gallery/days").get_json() == ["2026-12-03"]
	assert restore(client, dec4).status_code == 200
	assert client.get("/api/gallery/days").get_json() == ["2026-12-04", "2026-12-03"]
	assert listed(client, "2026-12-04") == [dec4]


def test_summary_follows_removals(client, rt):
	now = datetime.now().replace(microsecond=0)
	snaps = [rt.store.add(at(now, t), "mph")["snapshot"] for t in (1, 2)]
	vehicles = lambda: client.get("/api/summary").get_json()["today_vehicles"]
	assert vehicles() == 2
	assert remove(client, snaps[0]).status_code == 200
	assert vehicles() == 1
	assert restore(client, snaps[0]).status_code == 200
	assert vehicles() == 2
