import numpy as np

from speedcam.motion import MotionDetector

LEFT_HALF = [[(0, 0), (640, 0), (640, 960), (0, 960)]]  # main px -> lores x 0..320


def frame(rect=None):
	"""Lores gray frame; rect = (x, y, w, h) in lores px drawn white."""
	f = np.full((480, 640), 100, np.uint8)
	if rect:
		x, y, w, h = rect
		f[y:y + h, x:x + w] = 255
	return f


def detector(hotspots=(), min_object_px=1500):
	d = MotionDetector()
	d.configure(list(hotspots), 28.0, min_object_px)
	for _ in range(40):
		d.detect(frame())
	return d


def run(d, rects):
	blobs = []
	for r in rects:
		blobs = d.detect(frame(r))
	return blobs


def test_detects_moving_box():
	blobs = run(detector(), [(280, 200, 30, 20), (290, 200, 30, 20), (300, 200, 30, 20)])
	assert len(blobs) == 1
	cx, cy = blobs[0].centroid
	assert abs(cx - 315 * 2) <= 3 and abs(cy - 210 * 2) <= 3
	assert blobs[0].touches_edge is False


def test_ignores_outside_hotspot():
	assert run(detector(LEFT_HALF), [(440, 200, 30, 20), (450, 200, 30, 20)]) == []


def test_min_size_filter():
	assert run(detector(), [(300, 200, 4, 4), (304, 200, 4, 4)]) == []


def test_touches_frame_edge():
	blobs = run(detector(), [(0, 200, 30, 20), (0, 202, 30, 20)])
	assert len(blobs) == 1
	assert blobs[0].touches_edge is True


def test_touches_hotspot_border():
	# 60x30 box straddling lores x=320; the 30x30 part inside the hot spot clears the size filter
	blobs = run(detector(LEFT_HALF), [(285, 200, 60, 30), (290, 200, 60, 30)])
	assert len(blobs) == 1
	assert blobs[0].touches_edge is True


def test_no_phantom_blob_while_learning():
	# a fresh background model sees everything as motion on its first frame
	d = MotionDetector()
	d.configure(LEFT_HALF, 28.0, 1500)
	assert d.detect(frame()) == []
