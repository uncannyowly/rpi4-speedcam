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

JPEG_MAX_FPS = 15
JPEG_QUALITY = 80


class _LiveEncoder(threading.Thread):
	"""Draws the live overlay on a copy of the newest frame and JPEG-encodes it,
	off the capture thread so encoding never delays frame processing."""

	def __init__(self, rt: Runtime):
		super().__init__(daemon=True, name="live-encoder")
		self.rt = rt
		self._cond = threading.Condition()
		self._job = None
		self._closing = False

	def submit(self, main, cfg, objects, fps: float) -> None:
		with self._cond:
			self._job = (main, cfg, objects, fps)
			self._cond.notify()

	def run(self) -> None:
		while True:
			with self._cond:
				self._cond.wait_for(lambda: self._job is not None or self._closing)
				job, self._job = self._job, None
			if job is None:
				return
			main, cfg, objects, fps = job
			frame = main.copy()  # main may be kept as a snapshot; never draw on it
			draw_live(frame, cfg, objects, fps)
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
			self.rt.publish("detection", self.rt.store.add(det, unit))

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
	next_jpeg = 0.0
	reason = "ended"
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
			stats.update(t_ns)
			result = pipeline.process(main, lores, t_ns, datetime.now())
			for det in result.detections:
				writer.submit(det, cfg.settings.unit)
			rt.status = {"fps": round(stats.fps, 1), "objects": len(result.objects), "dropped": stats.dropped}
			now = clock()
			if now >= next_jpeg:
				encoder.submit(main, cfg, result.objects, stats.fps)
				next_jpeg = now + 1 / JPEG_MAX_FPS
	finally:
		encoder.close()
		writer.close()
	return reason
