"""Moving-object detection (MOG2 background subtraction) limited to hot spots."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .geometry import LORES_SIZE, MAIN_SIZE, Point, edge_band, hotspot_mask

_OPEN = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
_CLOSE = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))  # tuned at 640 px wide; scaled per size
WARMUP_FRAMES = 30  # a fresh background model calls everything motion; learn quietly first


def _odd(n: float) -> int:
	n = max(3, round(n))
	return n if n % 2 else n + 1


@dataclass(frozen=True)
class Blob:
	bbox: tuple[int, int, int, int]  # x, y, w, h in main px
	centroid: Point  # main px
	area_px: float  # main px^2
	touches_edge: bool


class MotionDetector:
	def __init__(self, lores_size=LORES_SIZE, main_size=MAIN_SIZE):
		self.lores_size = lores_size
		self.sx = main_size[0] / lores_size[0]
		self.sy = main_size[1] / lores_size[1]
		self.main_size = main_size
		k = lores_size[0] / 640  # kernels and edge band were tuned on 640 px wide frames
		self._close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(9 * k),) * 2)
		self._band_px = max(2, round(3 * k))
		self._bg = cv2.createBackgroundSubtractorMOG2(history=500, varThreshold=28, detectShadows=False)
		self._frames = 0
		self.configure([], 28.0, 1500)

	def configure(self, hotspots, var_threshold: float, min_object_px: int, path_dir=None) -> None:
		"""path_dir: unit vector of the calibration line (main px), or None if not calibrated.
		With a direction, only cuts across the path (at an object's leading or trailing end)
		make a frame unusable; a cut running along the path doesn't move the centroid along it."""
		self._mask = hotspot_mask(hotspots, self.lores_size, self.main_size)
		self._band = edge_band(self._mask, self._band_px)
		self._bg.setVarThreshold(float(var_threshold))
		self._min_area = min_object_px / (self.sx * self.sy)  # in lores px^2
		self._path = None
		if path_dir is not None:
			ux, uy = path_dir[0] / self.sx, path_dir[1] / self.sy
			n = (ux * ux + uy * uy) ** 0.5
			self._path = (ux / n, uy / n)

	def _cut_off(self, filled: np.ndarray, x: int, y: int) -> bool:
		ys, xs = np.nonzero(filled)
		contact = self._band[y + ys, x + xs] > 0
		if not contact.any():
			return False
		if self._path is None:
			return True
		proj = xs * self._path[0] + ys * self._path[1]
		lo, hi = proj.min(), proj.max()
		return any(contact[end].mean() > 0.5 for end in (proj <= lo + 1.0, proj >= hi - 1.0))

	def _to_main(self, x: float, y: float) -> Point:
		# lores pixel centre -> main pixel centre
		return ((x + 0.5) * self.sx - 0.5, (y + 0.5) * self.sy - 0.5)

	def detect(self, gray: np.ndarray) -> list[Blob]:
		fg = self._bg.apply(gray)
		self._frames += 1
		if self._frames <= WARMUP_FRAMES:
			return []
		_, fg = cv2.threshold(fg, 127, 255, cv2.THRESH_BINARY)
		fg = cv2.bitwise_and(fg, self._mask)
		fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, _OPEN)
		fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, self._close)
		fg = cv2.bitwise_and(fg, self._mask)  # closing can spill past a hot spot edge
		contours, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
		blobs = []
		for c in contours:
			x, y, w, h = cv2.boundingRect(c)
			filled = np.zeros((h, w), np.uint8)
			cv2.drawContours(filled, [c], -1, 255, cv2.FILLED, offset=(-x, -y))
			area = float(cv2.countNonZero(filled))
			if area < self._min_area:
				continue
			m = cv2.moments(filled, binaryImage=True)
			cx, cy = x + m["m10"] / m["m00"], y + m["m01"] / m["m00"]
			touches = self._cut_off(filled, x, y)
			blobs.append(Blob(
				bbox=(round(x * self.sx), round(y * self.sy), round(w * self.sx), round(h * self.sy)),
				centroid=self._to_main(cx, cy),
				area_px=area * self.sx * self.sy,
				touches_edge=touches,
			))
		return blobs
