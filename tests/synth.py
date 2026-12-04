"""Synthetic camera frames: white rectangles moving over a flat gray background."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import cv2
import numpy as np

MAIN = (1280, 960)
LORES = (640, 480)


@dataclass
class Obj:
	x0: float  # left edge at the first moving frame, main px
	y: float  # top edge, main px
	vx: float  # px/s (negative = right to left)
	w: int = 80
	h: int = 60
	stop_px: float | None = None  # stop after moving this far
	hide_after_s: float | None = None  # disappear after this many seconds

	def x_at(self, t: float) -> float:
		dx = self.vx * t
		if self.stop_px is not None and abs(dx) > self.stop_px:
			dx = self.stop_px if dx > 0 else -self.stop_px
		return self.x0 + dx


def make_frames(objects, n_frames: int, fps: int = 60, bg_frames: int = 40, lores=LORES,
		occluders=()) -> Iterator[tuple[np.ndarray, np.ndarray, int]]:
	"""Yield (main_bgr, lores_gray, t_ns): bg_frames empty frames, then n_frames with the objects moving.
	occluders: (x, width) columns standing in front of the road (a tree trunk, a post), drawn over
	everything in every frame, so a passing object is split in two while behind one."""
	dt = 1e9 / fps
	for i in range(bg_frames + n_frames):
		main = np.full((MAIN[1], MAIN[0], 3), 100, np.uint8)
		if i >= bg_frames:
			t = (i - bg_frames) / fps
			for o in objects:
				if o.hide_after_s is not None and t > o.hide_after_s:
					continue
				x = round(o.x_at(t))
				x1, x2 = max(x, 0), min(x + o.w, MAIN[0])
				if x2 > x1:
					main[int(o.y):int(o.y) + o.h, x1:x2] = 255
		for ox, ow in occluders:
			main[:, ox:ox + ow] = 40
		small = cv2.resize(cv2.cvtColor(main, cv2.COLOR_BGR2GRAY), lores, interpolation=cv2.INTER_AREA)
		yield main, small, int(i * dt)
