"""Picamera2 capture: main BGR frame, lores gray frame, sensor timestamp."""
from __future__ import annotations

from collections.abc import Iterator

import numpy as np

from .geometry import MAIN_SIZE

SENSOR_MODE = (1640, 1232)  # IMX219 full field of view, 2x2 binned
DETECT_SIZE = (320, 240)  # motion detection stream; MOG2 at 640x480 cost 13-17 ms/frame on the Pi 4, 320x240 about 3.4 ms


class CameraBusyError(RuntimeError):
	pass


class Camera:
	def __init__(self, fps: int, main_size=MAIN_SIZE, lores_size=DETECT_SIZE):
		from picamera2 import Picamera2  # imported here so tests never need a camera

		self.lores_size = lores_size
		try:
			self.picam2 = Picamera2()
		except (RuntimeError, IndexError) as e:
			raise CameraBusyError(str(e)) from e
		d = int(1_000_000 / fps)
		config = self.picam2.create_video_configuration(
			main={"size": main_size, "format": "RGB888"},  # numpy order is B, G, R
			lores={"size": lores_size, "format": "YUV420"},
			sensor={"output_size": SENSOR_MODE},
			controls={"FrameDurationLimits": (d, d)},
			buffer_count=6,
		)
		try:
			self.picam2.configure(config)
			self.picam2.start()
		except RuntimeError as e:
			self.picam2.close()
			raise CameraBusyError(str(e)) from e

	def frames(self) -> Iterator[tuple[np.ndarray, np.ndarray, int]]:
		w, h = self.lores_size
		while True:
			req = self.picam2.capture_request()
			try:
				main = req.make_array("main")
				lores = req.make_array("lores")[:h, :w]  # Y plane of YUV420
				t_ns = req.get_metadata()["SensorTimestamp"]
			finally:
				req.release()
			yield main, lores, t_ns

	def close(self) -> None:
		try:
			self.picam2.stop()
		finally:
			self.picam2.close()
