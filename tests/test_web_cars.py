import io
from dataclasses import replace
from datetime import datetime

import pytest
from PIL import Image

from speedcam.carservice import CarService
from speedcam.config import Config
from speedcam.runtime import Runtime
from speedcam.store import DetectionStore
from speedcam.web import create_app
from tests.carfakes import FakeClient, S, printed_service, ranked
from tests.test_store import det


@pytest.fixture

def app_cars(tmp_path):
	svc, _, _ = printed_service(tmp_path, passes=3, vectors=ranked(3))
	svc.rt.cars = svc
	return create_app(svc.rt).test_client(), svc


def test_similar_route_pages_results(app_cars):
	c, _ = app_cars
	got = c.get(f"/api/similar?snapshot={S(0)}&per=25").get_json()
	assert got["state"] == "ready" and [r["snapshot"] for r in got["rows"]] == [S(1), S(2)]
	assert (got["total"], got["page"], got["pages"], got["car"]) == (2, 1, 1, None)
	assert got["rows"][0]["car"] is None and got["rows"][0]["flag"] is None
	assert c.get(f"/api/similar?snapshot={S(0)}&per=7").status_code == 400


def test_answers_round_trip(app_cars):
	c, _ = app_cars
	r = c.post("/api/cars/tick", json={"snapshot": S(1), "name": "blue FJ", "query": S(0)})
	assert r.status_code == 200 and r.get_json()["car"]["name"] == "blue FJ"
	car = r.get_json()["car"]["id"]
	assert [x["name"] for x in c.get("/api/cars").get_json()["cars"]] == ["blue FJ"]
	day = {x["snapshot"]: x for x in c.get("/api/gallery?day=2026-12-03").get_json()["rows"]}
	assert day[S(1)]["car"] == {"id": car, "name": "blue FJ"}
	assert c.post("/api/cars/rename", json={"car": car, "name": "FJ"}).get_json()["car"]["name"] == "FJ"
	assert c.post("/api/cars/dismiss", json={"snapshot": S(2), "car": car}).status_code == 200
	c.post("/api/cars/untick", json={"snapshot": S(1)})
	c.post("/api/cars/untick", json={"snapshot": S(0)})
	assert c.get("/api/cars").get_json()["cars"] == []


def test_tick_conflict_is_409(app_cars):
	c, _ = app_cars
	c.post("/api/cars/tick", json={"snapshot": S(1), "name": "blue FJ"})
	other = c.post("/api/cars/tick", json={"snapshot": S(2), "name": "red truck"}).get_json()["car"]["id"]
	r = c.post("/api/cars/tick", json={"snapshot": S(1), "car": other})
	assert r.status_code == 409 and "blue FJ" in r.get_json()["error"]


def test_bad_answers_are_400(app_cars):
	c, _ = app_cars
	for body in ([], {"snapshot": 5, "name": "x"}, {"snapshot": S(1)}, {"snapshot": S(1), "name": " "}, {"snapshot": S(1), "name": "x" * 41}):
		assert c.post("/api/cars/tick", json=body).status_code == 400
	assert c.post("/api/cars/tick", data="nope", content_type="application/json").status_code == 400
	assert c.post("/api/cars/rename", json={"car": "1", "name": "x"}).status_code == 400


def test_car_routes_refuse_paths_outside_snaps(app_cars):
	c, _ = app_cars
	for p in ("snaps/../config.json", "/etc/passwd", "data/detections.csv"):
		assert c.post("/api/cars/tick", json={"snapshot": p, "name": "x"}).status_code == 404
		assert c.get("/carcrop/" + p, follow_redirects=True).status_code == 404  # "//etc" is redirected first


def test_car_routes_say_why_when_off(tmp_path):
	(tmp_path / "data" / "cars").mkdir(parents=True)
	(tmp_path / "data" / "cars" / "cars.json").write_text("{oops")
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))
	rt.store.add(det(), "mph")
	rt.cars = CarService(rt, tmp_path / "data", client_factory=FakeClient)
	c = create_app(rt).test_client()
	r = c.get("/api/cars")
	assert r.status_code == 503 and "can't be read" in r.get_json()["error"]
	assert (tmp_path / "data" / "cars" / "cars.json").read_text() == "{oops"
	row = c.get("/api/gallery?day=2026-12-03").get_json()["rows"][0]
	assert row["car"] is None and row["flag"] is None


def test_gallery_car_mode_spans_days(app_cars):
	c, svc = app_cars
	later = svc.rt.store.add(replace(det(track_id=9), time=datetime(2026, 12, 4, 9, 0, 0)), "mph")["snapshot"]
	car = c.post("/api/cars/tick", json={"snapshot": later, "name": "FJ", "query": S(0)}).get_json()["car"]["id"]
	got = c.get(f"/api/gallery?car={car}&per=25").get_json()
	assert [r["snapshot"] for r in got["rows"]] == [later, S(0)] and got["total"] == 2
	assert c.get(f"/api/gallery?car={car}&min=99&per=25").get_json()["rows"] == []
	assert c.get("/api/gallery?car=999&per=25").get_json()["rows"] == []


def test_carcrop_is_a_cached_jpeg(app_cars):
	c, _ = app_cars
	r = c.get("/carcrop/" + S(0))
	assert r.status_code == 200 and r.mimetype == "image/jpeg" and "immutable" in r.headers["Cache-Control"]
	assert Image.open(io.BytesIO(r.data)).width == 480
