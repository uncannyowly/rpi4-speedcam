"""The capture loop: frames -> pipeline -> detections, status and live JPEGs."""
from __future__ import annotations

import queue
import threading
import time
from collections.abc import Iterable
from datetime import datetime

import cv2

from .overlay import draw_live
from .pipeline import Pipeline
from .runtime import Runtime
from .stats import FrameStats

JPEG_QUALITY = 80


class RateGate:
	"""Says when the next live-view frame is due, at a rate set apart from the camera's."""

	def __init__(self, fps: float):
		self._next = float("-inf")
		self.set_fps(fps)

	def set_fps(self, fps: float) -> None:
		self.interval = 1.0 / fps

	def ready(self, now: float) -> bool:
		if now + 1e-6 < self._next:
			return False
		nxt = self._next + self.interval
		self._next = nxt if nxt > now else now + self.interval  # no catch-up burst after a stall
		return True


class _LiveEncoder(threading.Thread):
	"""Draws the live overlay on a copy of the newest frame and JPEG-encodes it,
	off the capture thread so encoding never delays frame processing."""

	def __init__(self, rt: Runtime):
		super().__init__(daemon=True, name="live-encoder")
		self.rt = rt
		self._cond = threading.Condition()
		self._job = None
		self._closing = False

	def submit(self, main, cfg, objects) -> None:
		with self._cond:
			self._job = (main, cfg, objects)
			self._cond.notify()

	def run(self) -> None:
		while True:
			with self._cond:
				self._cond.wait_for(lambda: self._job is not None or self._closing)
				job, self._job = self._job, None
			if job is None:
				return
			main, cfg, objects = job
			frame = main.copy()  # main may be kept as a snapshot; never draw on it
			draw_live(frame, cfg, objects)
			ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
			if ok:
				self.rt.set_jpeg(buf.tobytes())

	def close(self) -> None:
		with self._cond:
			self._closing = True
			self._cond.notify()
		self.join()


class _DetectionWriter(threading.Thread):
	"""Saves detections (snapshot JPEG + CSV row) and tells the page, off the capture thread."""

	def __init__(self, rt: Runtime):
		super().__init__(daemon=True, name="detection-writer")
		self.rt = rt
		self._q: queue.Queue = queue.Queue()

	def submit(self, det, unit: str) -> None:
		self._q.put((det, unit))

	def run(self) -> None:
		while (item := self._q.get()) is not None:
			det, unit = item
			row = self.rt.store.add(det, unit, self.rt.pass_context(det.time))
			self.rt.publish("detection", self.rt.store.shown(row))  # the page sees corrected speeds
			self.rt.publish("summary", self.rt.store.summary())

	def close(self) -> None:
		self._q.put(None)
		self.join()


def run_capture(rt: Runtime, frames: Iterable, stop: threading.Event, clock=time.monotonic) -> str:
	"""Process frames until they run out ("ended"), stop is set ("stopped"), or the
	frame rate setting changes and the camera must be reopened ("reopen")."""
	cfg, version = rt.cfg, rt.config_version
	pipeline = Pipeline(cfg)
	stats = FrameStats(cfg.settings.fps)
	encoder, writer = _LiveEncoder(rt), _DetectionWriter(rt)
	encoder.start()
	writer.start()
	gate = RateGate(cfg.settings.stream_fps)
	reason, busy = "ended", False
	try:
		for main, lores, t_ns in frames:
			if stop.is_set():
				reason = "stopped"
				break
			if rt.config_version != version:
				new, version = rt.cfg, rt.config_version
				if new.settings.fps != cfg.settings.fps:
					reason = "reopen"
					break
				cfg = new
				pipeline.set_config(cfg)
				gate.set_fps(cfg.settings.stream_fps)
			stats.update(t_ns, busy)
			result = pipeline.process(main, lores, t_ns, datetime.now())
			busy = bool(result.objects)
			if busy:
				rt.road_busy_at = clock()
			for det in result.detections:
				writer.submit(det, cfg.settings.unit)
			rt.status = {"fps": round(stats.fps, 1), "objects": len(result.objects), "dropped": stats.dropped,
				"dropped_busy": stats.dropped_busy}
			if gate.ready(clock()):
				encoder.submit(main, cfg, result.objects)
	finally:
		encoder.close()
		writer.close()
	return reason
