import pytest

from speedcam.geometry import Calibration
from speedcam.speed import Sample, direction_label, fit_speed, format_speed

CAL = Calibration.from_input((100, 480), (1100, 480), 10, "m")
FPS = 60


def track(v_px_s, n=20, x0=300.0, y=500.0, jitter=0.0):
	out = []
	for i in range(n):
		t = i / FPS
		dx = jitter if i % 2 else -jitter
		out.append(Sample(int(t * 1e9), (x0 + v_px_s * t + dx, y), True))
	return out


def test_constant_speed():
	r = fit_speed(track(500), CAL)
	assert r.mps == pytest.approx(5.0, rel=1e-6)
	assert r.direction == 1
	assert r.r2 > 0.999
	assert r.low_confidence is False
	assert r.frames == 20


def test_reverse_direction():
	r = fit_speed(track(-500, x0=900), CAL)
	assert r.mps == pytest.approx(5.0, rel=1e-6)
	assert r.direction == -1
	assert direction_label(r.direction, CAL) == "R→L"
	assert direction_label(1, CAL) == "L→R"


def test_unusable_samples_ignored():
	clean = track(500)
	noisy = list(clean)
	for k in range(5):
		noisy.insert(3 * k + 1, Sample(clean[3 * k].t_ns + 1, (5000.0 * (k + 1), -900.0), False))
	a, b = fit_speed(clean, CAL), fit_speed(noisy, CAL)
	assert b.mps == pytest.approx(a.mps)
	assert b.frames == a.frames


def test_too_few_frames():
	assert fit_speed(track(3000, n=5), CAL) is None


def test_too_little_travel():
	# 10 frames over 9/60 s at 933.3 px/s = 140 px, under 15% of 1000 px
	assert fit_speed(track(140 * FPS / 9, n=10), CAL) is None


def test_short_track_low_confidence():
	# a clean fit over 12 frames (183 px, enough travel) is still too brief to trust: it is
	# how a car split in two by a tree trunk shows up
	r = fit_speed(track(1000, n=12), CAL)
	assert r is not None and r.r2 > 0.999
	assert r.low_confidence is True


def test_noisy_track_low_confidence():
	r = fit_speed(track(500, jitter=60), CAL)
	assert r is not None
	assert r.low_confidence is True


def test_format_speed():
	assert format_speed(10.0, "mph") == "22.4 mph"
	assert format_speed(10.0, "km/h") == "36.0 km/h"


def test_vertical_label():
	cal = Calibration.from_input((640, 100), (640, 900), 10, "m")
	assert direction_label(1, cal) == "toward P2"
	assert direction_label(-1, cal) == "toward P1"


def test_live_speed_uses_recent_window():
	from speedcam.speed import live_speed
	# 1 s at 200 px/s (2 m/s), then 2 s at 400 px/s (4 m/s)
	samples, x = [], 300.0
	for i in range(180):
		samples.append(Sample(int(i / FPS * 1e9), (x, 500.0), True))
		x += (200 if i < 60 else 400) / FPS
	assert live_speed(samples, CAL).mps == pytest.approx(4.0, rel=0.02)
	assert fit_speed(samples, CAL).mps < 3.8  # the whole-track fit blends both


def test_constant_speed_min_and_peak_match_average():
	r = fit_speed(track(500, n=60), CAL, extremes=True)
	assert r.min_mps == pytest.approx(5.0, rel=1e-6)
	assert r.max_mps == pytest.approx(5.0, rel=1e-6)


def test_accelerating_min_and_peak():
	# speeds up steadily from 2 m/s to 8 m/s over 1.5 s (200 -> 800 px/s)
	samples = [Sample(int(i / FPS * 1e9), (300 + 200 * (i / FPS) + 200 * (i / FPS) ** 2, 500.0), True) for i in range(90)]
	r = fit_speed(samples, CAL, extremes=True)
	assert 2.8 < r.min_mps < 3.2  # speed around the middle of the first half second
	assert 6.7 < r.max_mps < 7.1  # and of the last half second
	assert r.min_mps < r.mps < r.max_mps


def test_extremes_off_by_default():
	# the live view refits every frame; it skips the window scan
	r = fit_speed(track(500, n=60), CAL)
	assert r.min_mps is None and r.max_mps is None
