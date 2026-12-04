import csv
import time
from datetime import datetime

import cv2
import numpy as np
import pytest

from speedcam.config import Config
from speedcam.migrate import fill_daypart, fill_weather, find_red_box, fix_gmt_rows, main, migrate
from speedcam.store import COLUMNS
from speedcam.weather import Reading

OLD_HEADER = ["time", "speed", "unit", "speed_mps", "direction", "confidence", "frames", "snapshot", "speed_min", "speed_max"]
CHI = (41.8781, -87.6298)


@pytest.fixture
def chicago(monkeypatch):
	monkeypatch.setenv("TZ", "America/Chicago")
	time.tzset()
	yield
	monkeypatch.undo()
	time.tzset()


def old_snapshot(bbox, label="36.5 mph L->R", label2="min 33.1 mph  peak 38.0"):
	"""A snapshot the way the camera saved them before this change: red box, red labels."""
	img = np.full((960, 1280, 3), 100, np.uint8)
	x, y, w, h = bbox
	cv2.rectangle(img, (x, y), (x + w, y + h), (60, 60, 255), 3)
	top = max(y - 12, 62)
	for s, org, scale in ((label, (x, top - 30), 1.0), (label2, (x, top), 0.7)):
		cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 4, cv2.LINE_AA)
		cv2.putText(img, s, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (60, 60, 255), 2, cv2.LINE_AA)
	ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
	return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def test_fix_gmt_rows():
	rows = [{"time": t} for t in ("2026-12-03T22:41:10", "2026-12-03T23:22:42", "2026-12-03T17:27:24", "2026-12-03T17:30:00")]
	assert fix_gmt_rows(rows) == 2
	assert [r["time"] for r in rows] == ["2026-12-03T16:41:10", "2026-12-03T17:22:42", "2026-12-03T17:27:24", "2026-12-03T17:30:00"]
	assert fix_gmt_rows(rows) == 0


def test_fix_gmt_rows_leaves_a_clean_log_alone():
	rows = [{"time": "2026-12-03T17:27:24"}, {"time": "2026-12-03T23:59:00"}, {"time": "2026-12-04T00:01:00"}]
	assert fix_gmt_rows(rows) == 0


def test_find_red_box_survives_jpeg():
	got = find_red_box(old_snapshot((500, 400, 140, 45)))
	assert got is not None
	for a, b in zip(got, (499, 399, 143, 48)):
		assert abs(a - b) <= 2
	assert find_red_box(np.full((960, 1280, 3), 100, np.uint8)) is None


def test_fill_weather():
	history = [Reading("sunny", 60.0, "°F", datetime(2026, 12, 3, 10, 0)), Reading("rainy", 55.0, "°F", datetime(2026, 12, 3, 12, 0))]
	rows = [
		{"time": "2026-12-03T11:30:00", "weather": "", "temp": "", "temp_unit": ""},
		{"time": "2026-12-03T12:30:00", "weather": "", "temp": "", "temp_unit": ""},
		{"time": "2026-12-03T09:00:00", "weather": "", "temp": "", "temp_unit": ""},
		{"time": "2026-12-03T12:40:00", "weather": "fog", "temp": "50", "temp_unit": "°F"},
	]
	assert fill_weather(rows, history) == 2
	assert (rows[0]["weather"], rows[0]["temp"], rows[0]["temp_unit"]) == ("sunny", "60", "°F")
	assert (rows[1]["weather"], rows[1]["temp"]) == ("rainy", "55")
	assert rows[2]["weather"] == ""
	assert rows[3]["weather"] == "fog"


def test_fill_daypart(chicago):
	rows = [{"time": "2026-06-21T12:00:00", "daypart": ""}, {"time": "2026-06-21T02:00:00", "daypart": ""}]
	assert fill_daypart(rows, *CHI) == 2
	assert [r["daypart"] for r in rows] == ["day", "night"]


def write_old_log(data, entries):
	snaps = data / "snaps" / "2026-12-03"
	snaps.mkdir(parents=True)
	with open(data / "detections.csv", "w", newline="", encoding="utf-8") as f:
		w = csv.writer(f)
		w.writerow(OLD_HEADER)
		for i, (t, bbox) in enumerate(entries):
			name = f"snaps/2026-12-03/{t[11:].replace(':', '')}_000000_{i}.jpg"
			cv2.imwrite(str(data / name), old_snapshot(bbox), [cv2.IMWRITE_JPEG_QUALITY, 85])
			w.writerow([t, "26.1", "mph", "11.668", "R→L", "ok", "30", name, "25.6", "26.6"])


def test_migrate_end_to_end(tmp_path):
	data = tmp_path / "data"
	write_old_log(data, [
		("2026-12-03T22:41:10", (500, 400, 140, 45)),
		("2026-12-03T23:22:42", (300, 450, 180, 50)),
		("2026-12-03T17:27:24", (600, 480, 120, 40)),
	])
	result = migrate(data, Config(), None)
	assert result["gmt_fixed"] == 2 and result["boxes"] == 3
	with open(data / "detections.csv", newline="", encoding="utf-8") as f:
		reader = csv.DictReader(f)
		rows = list(reader)
	assert reader.fieldnames == COLUMNS
	assert [r["time"] for r in rows] == ["2026-12-03T16:41:10", "2026-12-03T17:22:42", "2026-12-03T17:27:24"]
	assert all(len(r["bbox"].split()) == 4 for r in rows)
	assert rows[0]["speed_max"] == "26.6"
	assert len(list(data.glob("detections.csv.bak-*"))) == 1
	again = migrate(data, Config(), None)
	assert again["gmt_fixed"] == 0 and again["boxes"] == 0
	assert len(list(data.glob("detections.csv.bak-*"))) == 1  # nothing changed, no new backup


def test_main_refuses_while_service_runs(tmp_path, capsys):
	code = main(["--data", str(tmp_path), "--config", str(tmp_path / "config.json")], is_active=lambda: True)
	assert code == 1
	assert "Stop the speed camera first: sudo systemctl stop speedcam" in capsys.readouterr().err
