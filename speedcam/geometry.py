"""Image geometry: calibration line, hot spot masks, edge bands.

All coordinates passed in and out are main-stream pixels (MAIN_SIZE) unless a
function says otherwise.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

Point = tuple[float, float]

MAIN_SIZE = (1280, 960)
LORES_SIZE = (640, 480)
FT_TO_M = 0.3048
MPS_TO = {"mph": 2.2369363, "km/h": 3.6}
DISTANCE_UNITS = {"m": 1.0, "ft": FT_TO_M}
MIN_CAL_LENGTH_PX = 10


def _point(p, size=MAIN_SIZE) -> Point:
	try:
		x, y = float(p[0]), float(p[1])
	except (TypeError, ValueError, IndexError):
		raise ValueError(f"not a point: {p!r}") from None
	if not (0 <= x <= size[0] and 0 <= y <= size[1]):
		raise ValueError(f"point ({x:.0f}, {y:.0f}) is outside the {size[0]}x{size[1]} image")
	return (x, y)


@dataclass(frozen=True)
class Calibration:
	p1: Point
	p2: Point
	distance_m: float

	@classmethod
	def from_input(cls, p1, p2, distance, unit: str) -> "Calibration":
		if unit not in DISTANCE_UNITS:
			raise ValueError(f"unknown distance unit {unit!r} (use ft or m)")
		try:
			distance = float(distance)
		except (TypeError, ValueError):
			raise ValueError("distance must be a number") from None
		if not distance > 0:
			raise ValueError("distance must be greater than 0")
		cal = cls(_point(p1), _point(p2), distance * DISTANCE_UNITS[unit])
		if cal.length_px < MIN_CAL_LENGTH_PX:
			raise ValueError("the two calibration points are too close together")
		return cal

	@property
	def length_px(self) -> float:
		return math.dist(self.p1, self.p2)

	@property
	def m_per_px(self) -> float:
		return self.distance_m / self.length_px

	@property
	def unit_vec(self) -> tuple[float, float]:
		n = self.length_px
		return ((self.p2[0] - self.p1[0]) / n, (self.p2[1] - self.p1[1]) / n)

	def along(self, p: Point) -> float:
		ux, uy = self.unit_vec
		return (p[0] - self.p1[0]) * ux + (p[1] - self.p1[1]) * uy


def validate_polygon(points, size=MAIN_SIZE) -> list[Point]:
	if not isinstance(points, (list, tuple)) or len(points) < 3:
		raise ValueError("a hot spot needs at least 3 points")
	return [_point(p, size) for p in points]


def hotspot_mask(polygons, lores_size=LORES_SIZE, main_size=MAIN_SIZE) -> np.ndarray:
	w, h = lores_size
	if not polygons:
		return np.full((h, w), 255, np.uint8)
	sx, sy = w / main_size[0], h / main_size[1]
	mask = np.zeros((h, w), np.uint8)
	pts = [np.array([[round(x * sx), round(y * sy)] for x, y in poly], np.int32) for poly in polygons]
	import cv2  # here, not at the top: the report process imports this module and never needs OpenCV
	cv2.fillPoly(mask, pts, 255)
	return mask


def edge_band(mask: np.ndarray, width_px: int = 3) -> np.ndarray:
	k = 2 * width_px + 1
	import cv2
	inner = cv2.bitwise_xor(mask, cv2.erode(mask, np.ones((k, k), np.uint8)))
	band = inner.copy()
	band[:width_px, :] = 255
	band[-width_px:, :] = 255
	band[:, :width_px] = 255
	band[:, -width_px:] = 255
	return band
