from datetime import datetime, timedelta

import numpy as np
import pytest

from speedcam.config import CalCheck, Config, Settings
from speedcam.geometry import Calibration
from speedcam.overlay import draw_live
from speedcam.pipeline import LiveObject, Pipeline
from tests.synth import Obj, make_frames

CAL = Calibration.from_input((100, 480), (1100, 480), 10, "m")
T0 = datetime(2026, 12, 3, 12, 0, 0)


def run(objects, n_frames, cfg=None, lores=(640, 480)):
	cfg = cfg or Config(hotspots=[], calibration=CAL, settings=Settings())
	p = Pipeline(cfg)
	detections, seen = [], []
	for main, small, t_ns in make_frames(objects, n_frames, lores=lores):
		r = p.process(main, small, t_ns, T0 + timedelta(microseconds=t_ns / 1000))
		detections += r.detections
		seen += r.objects
	return detections, seen


def test_end_to_end_speed():
	dets, _ = run([Obj(-100, 450, 500)], 190)
	assert len(dets) == 1
	assert dets[0].speed.mps == pytest.approx(5.0, rel=0.02)
	assert dets[0].label == "L→R"
	assert dets[0].snapshot.shape == (960, 1280, 3)
	assert dets[0].speed.min_mps == pytest.approx(5.0, rel=0.05)  # steady pass: min and peak match
	assert dets[0].speed.max_mps == pytest.approx(5.0, rel=0.05)


def test_snapshot_is_clean_and_has_the_car_box():
	# snapshots are saved as the camera saw them; the page draws the box from bbox
	dets, _ = run([Obj(-100, 450, 500)], 190)
	snap = dets[0].snapshot
	x, y, w, h = dets[0].bbox
	assert w > 0 and h > 0 and 0 <= x and 0 <= y and x + w <= 1280 and y + h <= 960
	assert (snap[y:y + h, x:x + w] == 255).any()  # the white test car is inside the box
	red = (snap[..., 2] > 200) & (snap[..., 1] < 100) & (snap[..., 0] < 100)
	assert red.sum() == 0


def test_end_to_end_reverse():
	dets, _ = run([Obj(1380, 450, -500)], 190)
	assert len(dets) == 1
	assert dets[0].speed.mps == pytest.approx(5.0, rel=0.02)
	assert dets[0].label == "R→L"


def test_speed_unbiased_at_hotspot_border():
	cfg = Config(hotspots=[[(0, 0), (800, 0), (800, 960), (0, 960)]], calibration=CAL, settings=Settings())
	dets, _ = run([Obj(-100, 450, 500)], 190, cfg)
	assert len(dets) == 1
	assert dets[0].speed.mps == pytest.approx(5.0, rel=0.02)


def test_two_objects_two_speeds():
	dets, _ = run([Obj(-100, 300, 500), Obj(1380, 700, -300)], 310)
	assert len(dets) == 2
	speeds = sorted(d.speed.mps for d in dets)
	assert speeds[0] == pytest.approx(3.0, rel=0.02)
	assert speeds[1] == pytest.approx(5.0, rel=0.02)


def test_short_travel_not_logged():
	dets, seen = run([Obj(400, 450, 500, stop_px=100, hide_after_s=0.8)], 70)
	assert seen  # it was tracked
	assert dets == []


def test_no_calibration_no_speed():
	cfg = Config(hotspots=[], calibration=None, settings=Settings())
	dets, seen = run([Obj(-100, 450, 500)], 190, cfg)
	assert seen
	assert all(o.mps is None for o in seen)
	assert dets == []


def test_outside_hotspot_ignored():
	cfg = Config(hotspots=[[(0, 0), (1280, 0), (1280, 200), (0, 200)]], calibration=CAL, settings=Settings())
	dets, seen = run([Obj(-100, 450, 500)], 190, cfg)
	assert seen == []
	assert dets == []


def test_overlay_draws():
	frame = np.zeros((960, 1280, 3), np.uint8)
	cfg = Config(hotspots=[[(10, 10), (200, 10), (200, 200)]], calibration=CAL, settings=Settings())
	draw_live(frame, cfg, [LiveObject(1, (500, 400, 80, 60), 5.0)])
	assert frame.any()


@pytest.mark.parametrize("vx", [500, -500])
def test_speed_at_production_detection_size(vx):
	# the camera delivers a 320x240 detection stream; accuracy must hold there too
	dets, _ = run([Obj(-100 if vx > 0 else 1380, 450, vx)], 190, lores=(320, 240))
	assert len(dets) == 1
	assert dets[0].speed.mps == pytest.approx(5.0, rel=0.02)


def test_two_objects_at_production_detection_size():
	dets, _ = run([Obj(-100, 300, 500), Obj(1380, 700, -300)], 310, lores=(320, 240))
	assert sorted(round(d.speed.mps, 1) for d in dets) == [3.0, 5.0]


def test_overlay_text_renders_arrow_as_ascii():
	# OpenCV's Hershey fonts are ASCII-only; "→" came out as "???" on the live view
	from speedcam.overlay import text
	a = np.zeros((960, 1280, 3), np.uint8)
	b = a.copy()
	text(a, "8.7 mph L→R", (500, 380))
	text(b, "8.7 mph L->R", (500, 380))
	assert (a == b).all()


def test_speed_when_object_taller_than_hotspot():
	# a strip over the road shorter than the vehicles: every frame is clipped top and bottom
	cfg = Config(hotspots=[[(0, 440), (1280, 440), (1280, 500), (0, 500)]], calibration=CAL, settings=Settings())
	dets, _ = run([Obj(-100, 420, 500, h=120)], 190, cfg)
	assert len(dets) == 1
	assert dets[0].speed.mps == pytest.approx(5.0, rel=0.02)


def test_crossing_objects_two_speeds():
	# opposite directions on overlapping rows: the blobs merge while the objects pass each other
	dets, _ = run([Obj(-100, 420, 500), Obj(1380, 440, -300)], 320)
	assert len(dets) == 2
	by_label = {d.label: d.speed.mps for d in dets}
	assert by_label["L→R"] == pytest.approx(5.0, rel=0.02)
	assert by_label["R→L"] == pytest.approx(3.0, rel=0.02)


def passes(vx, occluders=()):
	p = Pipeline(Config(hotspots=[], calibration=CAL, settings=Settings()))
	dets = []
	for main, small, t_ns in make_frames([Obj(-100 if vx > 0 else 1380, 450, vx, w=200, h=60)], 240, lores=(320, 240), occluders=occluders):
		dets += p.process(main, small, t_ns, T0 + timedelta(microseconds=t_ns / 1000)).detections
	return dets


@pytest.mark.parametrize("vx", [500, -500])
def test_car_behind_a_tree_trunk_is_one_pass(vx):
	# a trunk or post in front of the road splits a passing car in two; it is still one vehicle,
	# measured the same as when nothing is in the way
	dets = passes(vx, occluders=[(620, 50)])
	assert len(dets) == 1, [round(d.speed.mps, 2) for d in dets]
	clear = passes(vx)
	assert dets[0].speed.mps == pytest.approx(clear[0].speed.mps, rel=0.01)


def test_car_first_seen_already_split_is_one_pass():
	# the first frame a car shows up in, it is already in two pieces either side of the trunk
	p = Pipeline(Config(hotspots=[], calibration=CAL, settings=Settings()))
	dets = []
	for main, small, t_ns in make_frames([Obj(540, 450, 500, w=200, h=60)], 200, lores=(320, 240), occluders=[(620, 50)]):
		dets += p.process(main, small, t_ns, T0 + timedelta(microseconds=t_ns / 1000)).detections
	assert len(dets) == 1, [round(d.speed.mps, 2) for d in dets]


def test_two_cars_close_together_stay_two_passes():
	# a second car 60 px behind the first is beside it, but together they're far longer than one vehicle
	p = Pipeline(Config(hotspots=[], calibration=CAL, settings=Settings()))
	dets = []
	cars = [Obj(-100, 450, 500, w=160, h=60), Obj(-320, 450, 500, w=160, h=60)]
	for main, small, t_ns in make_frames(cars, 260, lores=(320, 240)):
		dets += p.process(main, small, t_ns, T0 + timedelta(microseconds=t_ns / 1000)).detections
	assert len(dets) == 2, [round(d.speed.mps, 2) for d in dets]


def test_live_speed_uses_the_correction():
	# the live view shows corrected speeds; the logged pass keeps the camera's raw reading
	checks = (CalCheck("2026-12-01", 16.2, 18.0, "km/h", "L→R"),)  # factor 0.9
	dets, seen = run([Obj(-100, 450, 500)], 190, Config(hotspots=[], calibration=CAL, settings=Settings(), cal_checks=checks))
	live = [o.mps for o in seen if o.mps is not None]
	assert live and max(live) == pytest.approx(4.5, rel=0.03)
	assert len(dets) == 1 and dets[0].speed.mps == pytest.approx(5.0, rel=0.02)
