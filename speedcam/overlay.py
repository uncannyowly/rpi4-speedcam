"""Drawing on frames: hot spots, calibration line, boxes and speeds."""
from __future__ import annotations

import cv2
import numpy as np

from .speed import format_speed

FONT = cv2.FONT_HERSHEY_SIMPLEX
HOTSPOT = (0, 215, 255)  # amber (BGR)
CAL = (255, 200, 0)  # light blue
BOX = (80, 220, 80)  # green
DET = (60, 60, 255)  # red


def text(frame, s: str, org, color=(255, 255, 255), scale=0.8) -> None:
	# OpenCV's Hershey fonts are ASCII-only: anything else prints as "?"
	s = s.replace("→", "->").encode("ascii", "replace").decode("ascii")
	x, y = int(org[0]), int(org[1])
	cv2.putText(frame, s, (x, y), FONT, scale, (0, 0, 0), 4, cv2.LINE_AA)
	cv2.putText(frame, s, (x, y), FONT, scale, color, 2, cv2.LINE_AA)


def draw_live(frame: np.ndarray, cfg, objects, fps: float) -> None:
	for poly in cfg.hotspots:
		pts = np.array([[round(x), round(y)] for x, y in poly], np.int32)
		cv2.polylines(frame, [pts], True, HOTSPOT, 2, cv2.LINE_AA)
	cal = cfg.calibration
	if cal is not None:
		p1 = tuple(round(v) for v in cal.p1)
		p2 = tuple(round(v) for v in cal.p2)
		cv2.line(frame, p1, p2, CAL, 2, cv2.LINE_AA)
		for p, name in ((p1, "P1"), (p2, "P2")):
			cv2.circle(frame, p, 6, CAL, -1, cv2.LINE_AA)
			text(frame, name, (p[0] + 8, p[1] - 8), CAL, 0.7)
	else:
		text(frame, "Not calibrated", (20, frame.shape[0] - 20), (0, 200, 255))
	for o in objects:
		x, y, w, h = o.bbox
		cv2.rectangle(frame, (x, y), (x + w, y + h), BOX, 2)
		if o.mps is not None:
			text(frame, format_speed(o.mps, cfg.settings.unit), (x, max(y - 10, 20)), BOX)
	text(frame, f"{fps:.0f} fps", (20, 35))


def draw_detection(frame: np.ndarray, bbox, s: str, s2: str | None = None) -> None:
	x, y, w, h = bbox
	cv2.rectangle(frame, (x, y), (x + w, y + h), DET, 3)
	top = max(y - 12, 62 if s2 else 28)
	text(frame, s, (x, top - (30 if s2 else 0)), DET, 1.0)
	if s2:
		text(frame, s2, (x, top), DET, 0.7)
