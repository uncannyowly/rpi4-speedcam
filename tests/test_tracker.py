from speedcam.motion import Blob
from speedcam.tracker import Tracker

DT = 16_666_667  # ns per frame at 60 fps


def blob(x, y, touches=False):
	return Blob(bbox=(int(x) - 20, int(y) - 15, 40, 30), centroid=(float(x), float(y)), area_px=1200.0, touches_edge=touches)


def test_follows_single_object():
	tr = Tracker()
	for i in range(10):
		assert tr.update([blob(100 + 10 * i, 300)], i * DT) == []
	assert len(tr.active) == 1
	assert len(tr.active[0].samples) == 10


def test_track_ends_after_misses():
	tr = Tracker()
	for i in range(10):
		tr.update([blob(100 + 10 * i, 300)], i * DT)
	ended = []
	for i in range(10, 16):
		ended += tr.update([], i * DT)
	assert len(ended) == 1
	assert len(ended[0].samples) == 10
	assert tr.active == []


def test_two_objects_kept_apart():
	tr = Tracker()
	for i in range(10):
		tr.update([blob(100 + 10 * i, 300), blob(1100 - 10 * i, 300 + 300)], i * DT)
	assert len(tr.active) == 2
	for t in tr.active:
		ys = {s.centroid[1] for s in t.samples}
		assert len(ys) == 1


def test_gate_starts_new_track():
	tr = Tracker()
	tr.update([blob(100, 300)], 0)
	tr.update([blob(500, 300)], DT)
	ids = sorted(t.id for t in tr.active)
	assert ids == [1, 2]


def test_edge_samples_unusable():
	tr = Tracker()
	tr.update([blob(100, 300, touches=True)], 0)
	assert tr.active[0].samples[0].usable is False
