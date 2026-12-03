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
	tr = Tracker(max_missed=5)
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


def test_track_samples_capped():
	# continuous motion (a dog, kids) must not grow a track forever
	tr = Tracker(max_samples=50)
	for i in range(80):
		tr.update([blob(100 + i, 300)], i * DT)
	samples = tr.active[0].samples
	assert len(samples) == 50
	assert samples[0].centroid == (130.0, 300.0)
	assert samples[-1].centroid == (179.0, 300.0)


def test_default_coasts_through_short_gaps():
	# two crossing vehicles hide each other for a few frames; their tracks must survive it
	tr = Tracker()
	for i in range(10):
		tr.update([blob(100 + 10 * i, 300)], i * DT)
	for i in range(10, 25):
		assert tr.update([], i * DT) == []
	assert len(tr.update([], 25 * DT)) == 1


def test_prediction_keeps_fast_crossing_objects_apart():
	# A moves right and B left at 60 px/frame on rows 20 px apart; matching on last position would swap them
	tr = Tracker()
	for i in range(8):
		tr.update([blob(20 + 60 * i, 300), blob(440 - 60 * i, 320)], i * DT)
	for t in tr.active:
		xs = [s.centroid[0] for s in t.samples]
		ys = {s.centroid[1] for s in t.samples}
		assert len(ys) == 1
		assert xs == sorted(xs) or xs == sorted(xs, reverse=True)


def test_merged_blob_given_to_neither_track():
	tr = Tracker()
	for i in range(5):
		tr.update([blob(100 + 20 * i, 300), blob(300 - 20 * i, 300)], i * DT)
	before = {t.id: len(t.samples) for t in tr.active}
	tr.update([blob(200, 300)], 5 * DT)  # one blob where both are about to meet
	assert {t.id: len(t.samples) for t in tr.active} == before
