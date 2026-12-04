"""Per-frame processing: motion -> tracks -> speeds -> detections."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np

from .config import Config
from .correction import factor, factors
from .motion import MotionDetector
from .speed import SpeedResult, direction_label, fit_speed, live_speed
from .tracker import Tracker


@dataclass(frozen=True)
class LiveObject:
	track_id: int
	bbox: tuple[int, int, int, int]
	mps: float | None


@dataclass(frozen=True)
class Detection:
	time: datetime
	track_id: int
	speed: SpeedResult
	label: str
	snapshot: np.ndarray  # the clean frame: the page draws the box and speed from bbox
	bbox: tuple[int, int, int, int]  # where the car was in the snapshot (1280x960)


@dataclass(frozen=True)
class FrameResult:
	objects: list[LiveObject]
	detections: list[Detection]


class Pipeline:
	"""Feed frames in order. main_bgr may be kept as a snapshot, so callers must not
	modify it after process() (draw overlays on a copy)."""

	def __init__(self, cfg: Config):
		self.detector: MotionDetector | None = None  # sized from the first frame
		self.tracker = Tracker()
		self._best: dict[int, tuple[float, np.ndarray, tuple]] = {}  # track id -> (dist to midpoint, frame, bbox)
		self.set_config(cfg)

	def set_config(self, cfg: Config) -> None:
		self.cfg = cfg
		self._factors = factors(cfg.cal_checks)  # live view speeds are corrected; logged passes stay raw
		if self.detector is not None:
			s = cfg.settings
			path_dir = cfg.calibration.unit_vec if cfg.calibration else None
			self.detector.configure(cfg.hotspots, s.var_threshold, s.min_object_px, path_dir)

	def process(self, main_bgr: np.ndarray, lores_gray: np.ndarray, t_ns: int, wall: datetime) -> FrameResult:
		if self.detector is None:
			h, w = lores_gray.shape[:2]
			mh, mw = main_bgr.shape[:2]
			self.detector = MotionDetector((w, h), (mw, mh))
			self.set_config(self.cfg)
		cal = self.cfg.calibration
		ended = self.tracker.update(self.detector.detect(lores_gray), t_ns)

		objects = []
		for track in self.tracker.active:
			if track.missed:
				continue
			mps = None
			if cal is not None:
				last = track.samples[-1]
				if last.usable:
					d = abs(cal.along(last.centroid) - cal.length_px / 2)
					best = self._best.get(track.id)
					if best is None or d < best[0]:
						self._best[track.id] = (d, main_bgr, track.bbox)
				r = live_speed(track.samples, cal)
				mps = r.mps * factor(direction_label(r.direction, cal), self._factors) if r else None
			objects.append(LiveObject(track.id, track.bbox, mps))

		detections = []
		for track in ended:
			best = self._best.pop(track.id, None)
			if cal is None or best is None:
				continue
			r = fit_speed(track.samples, cal, extremes=True)
			if r is None or r.mps < self.cfg.settings.min_log_speed_mps:
				continue
			label = direction_label(r.direction, cal)
			bbox = tuple(int(v) for v in best[2])
			detections.append(Detection(wall, track.id, r, label, best[1].copy(), bbox))
		return FrameResult(objects, detections)
