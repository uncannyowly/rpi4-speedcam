import csv
from datetime import datetime

import cv2
import numpy as np

from speedcam.pipeline import Detection
from speedcam.speed import SpeedResult
from speedcam.store import DetectionStore


def det(second=0, track_id=1, mps=5.0, low=False):
	return Detection(
		time=datetime(2026, 12, 3, 12, 0, second),
		track_id=track_id,
		speed=SpeedResult(mps=mps, direction=1, frames=40, travel_px=700.0, r2=0.999, low_confidence=low),
		label="L→R",
		snapshot=np.full((960, 1280, 3), 80, np.uint8),
	)


def test_add_writes_csv_and_snapshot(tmp_path):
	store = DetectionStore(tmp_path)
	row = store.add(det(), "mph")
	assert row == {
		"time": "2026-12-03T12:00:00",
		"speed": "11.2",
		"unit": "mph",
		"speed_mps": "5.000",
		"direction": "L→R",
		"confidence": "ok",
		"frames": "40",
		"snapshot": "snaps/2026-12-03/120000_000000_1.jpg",
	}
	with open(tmp_path / "detections.csv", newline="", encoding="utf-8") as f:
		rows = list(csv.DictReader(f))
	assert rows == [row]
	img = cv2.imread(str(tmp_path / row["snapshot"]))
	assert img is not None and img.shape == (960, 1280, 3)


def test_low_confidence_marked(tmp_path):
	assert DetectionStore(tmp_path).add(det(low=True), "km/h")["confidence"] == "low"


def test_recent_newest_first_and_survives_restart(tmp_path):
	store = DetectionStore(tmp_path)
	rows = [store.add(det(second=s, track_id=s), "mph") for s in range(3)]
	assert store.recent() == rows[::-1]
	assert DetectionStore(tmp_path).recent() == rows[::-1]
	assert DetectionStore(tmp_path).recent(2) == rows[::-1][:2]


def test_retention_keeps_newest(tmp_path):
	store = DetectionStore(tmp_path, keep=3)
	rows = [store.add(det(second=s, track_id=s), "mph") for s in range(5)]
	snaps = sorted(p.relative_to(tmp_path).as_posix() for p in (tmp_path / "snaps").rglob("*.jpg"))
	assert snaps == sorted(r["snapshot"] for r in rows[2:])
	with open(tmp_path / "detections.csv", newline="", encoding="utf-8") as f:
		assert len(list(csv.DictReader(f))) == 5
