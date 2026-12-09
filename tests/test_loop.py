import queue
import threading

import cv2
import pytest

from speedcam.config import Config, Settings
from speedcam.geometry import Calibration
from speedcam.loop import run_capture
from speedcam.runtime import Runtime
from speedcam.stats import FrameStats
from speedcam.store import DetectionStore
from tests.synth import Obj, make_frames

CAL = Calibration.from_input((100, 480), (1100, 480), 10, "m")
DT = 1e9 / 60


def runtime(tmp_path):
	cfg = Config(hotspots=[], calibration=CAL, settings=Settings())
	return Runtime(cfg, tmp_path / "config.json", DetectionStore(tmp_path / "data"))


def test_frame_stats_fps():
	s = FrameStats(60)
	for i in range(61):
		s.update(int(i * DT))
	assert s.fps == pytest.approx(60.0, rel=0.01)
	assert s.dropped == 0


def test_frame_stats_counts_dropped():
	s = FrameStats(60)
	for t in (0, DT, 2 * DT, 5 * DT, 6 * DT):  # frames 3 and 4 missing
		s.update(int(t))
	assert s.dropped == 2


def test_frame_stats_counts_drops_while_a_car_is_in_view():
	s = FrameStats(10)
	s.update(0)
	s.update(100_000_000, busy=True)
	s.update(400_000_000, busy=True)  # 2 lost, car in view
	s.update(700_000_000)  # 2 lost, road empty
	assert s.dropped == 4 and s.dropped_busy == 2


def test_capture_marks_the_road_busy(tmp_path):
	rt = runtime(tmp_path)
	run_capture(rt, make_frames([Obj(-100, 450, 500)], 190), threading.Event())
	assert rt.road_busy_at > float("-inf") and rt.status["dropped_busy"] == 0


def test_capture_loop_logs_and_publishes(tmp_path):
	rt = runtime(tmp_path)
	q = rt.subscribe()
	reason = run_capture(rt, make_frames([Obj(-100, 450, 500)], 190), threading.Event())
	assert reason == "ended"
	rows = rt.store.recent()
	assert len(rows) == 1
	assert float(rows[0]["speed_mps"]) == pytest.approx(5.0, rel=0.02)
	events = []
	while True:
		try:
			events.append(q.get_nowait())
		except queue.Empty:
			break
	assert ("detection", rows[0]) in events
	assert ("summary", rt.store.summary()) in events  # the page's average sign updates live
	_, jpeg = rt.wait_jpeg(-1, 0)
	assert jpeg[:2] == b"\xff\xd8"
	assert rt.status["fps"] > 0


def test_snapshot_has_no_live_overlay(tmp_path):
	# the live view draws an fps counter at the top left; snapshots must not carry it
	rt = runtime(tmp_path)
	run_capture(rt, make_frames([Obj(-100, 450, 500)], 190), threading.Event())
	snap = cv2.imread(str(rt.store.data_dir / rt.store.recent()[0]["snapshot"]), cv2.IMREAD_GRAYSCALE)
	assert snap[10:45, 15:140].max() < 160


def test_stop_event(tmp_path):
	stop = threading.Event()
	stop.set()
	assert run_capture(runtime(tmp_path), make_frames([], 10), stop) == "stopped"


def test_reopen_when_fps_changes(tmp_path):
	rt = runtime(tmp_path)

	def frames():
		for i, f in enumerate(make_frames([], 60)):
			if i == 5:
				rt.update_config({"settings": {"fps": 45}})
			yield f

	assert run_capture(rt, frames(), threading.Event()) == "reopen"


def test_other_config_change_applies_without_reopen(tmp_path):
	rt = runtime(tmp_path)

	def frames():
		for i, f in enumerate(make_frames([Obj(-100, 450, 500)], 190)):
			if i == 5:
				rt.update_config({"calibration": None})
			yield f

	assert run_capture(rt, frames(), threading.Event()) == "ended"
	assert rt.store.recent() == []  # no calibration -> nothing logged


def test_rate_gate_paces_the_live_view():
	from speedcam.loop import RateGate
	gate = RateGate(5)
	ticks = sum(gate.ready(i / 60) for i in range(60))  # one second of 60 fps frames
	assert ticks == 5
	gate.set_fps(30)
	ticks = sum(gate.ready(1 + i / 60) for i in range(60))
	assert ticks == 30


def test_stream_rate_change_does_not_reopen_camera(tmp_path):
	rt = runtime(tmp_path)

	def frames():
		for i, f in enumerate(make_frames([], 60)):
			if i == 5:
				rt.update_config({"settings": {"stream_fps": 25}})
			yield f

	assert run_capture(rt, frames(), threading.Event()) == "ended"
