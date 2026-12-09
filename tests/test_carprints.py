import sys

import cv2
import numpy as np
import pytest

from speedcam.carprints import Fingerprinter, PrintClient, PrintDied, PrintError, car_crop, model_input


def car_picture():  # a grey frame with a lopsided "car", so mirroring shows
	img = np.full((960, 1280, 3), 120, np.uint8)
	img[500:560, 800:960] = (40, 40, 200)
	img[470:500, 820:880] = (200, 200, 200)
	return img


BOX = (800, 470, 160, 90)


def test_car_crop_adds_margin_and_mirrors_right_to_left():
	ltr = car_crop(car_picture(), BOX, "L→R")
	assert ltr.shape == (106, 176, 3)
	assert np.array_equal(car_crop(car_picture(), BOX, "R→L"), ltr[:, ::-1])


def test_car_crop_clamps_at_the_frame_edge():
	assert car_crop(car_picture(), (0, 0, 100, 50), "L→R").shape == (58, 108, 3)


def test_car_crop_refuses_small_boxes():  # people, bikes, pieces of a car split by the tree
	with pytest.raises(ValueError):
		car_crop(car_picture(), (600, 500, 20, 52), "L→R")


def test_model_input_letterboxes_to_224():
	x = model_input(np.zeros((60, 150, 3), np.uint8))
	assert x.shape == (1, 3, 224, 224) and x.dtype == np.float32
	assert x[0, 0, 0, 0] == pytest.approx((124 / 255 - 0.485) / 0.229, abs=1e-5)  # padding is grey


def test_fingerprint_is_128_numbers_of_length_one_and_repeatable():
	fp = Fingerprinter()
	crop = car_crop(car_picture(), BOX, "L→R")
	a, b = fp(crop), fp(crop)
	assert a.shape == (128,) and a.dtype == np.float32 and np.array_equal(a, b)
	assert np.linalg.norm(a) == pytest.approx(1, abs=1e-5)


def test_the_same_car_going_the_other_way_matches():
	fp, img = Fingerprinter(), car_picture()
	ltr = fp(car_crop(img, BOX, "L→R"))
	rtl = fp(car_crop(img[:, ::-1].copy(), (320, 470, 160, 90), "R→L"))
	blue = img.copy()
	blue[500:560, 800:960] = (200, 120, 40)
	assert float(ltr @ rtl) > 0.999 > float(ltr @ fp(car_crop(blue, BOX, "L→R")))


def test_helper_answers_each_line_and_survives_a_bad_one(tmp_path):
	path = tmp_path / "snap.jpg"
	cv2.imwrite(str(path), car_picture())
	c = PrintClient(cmd=[sys.executable, "-m", "speedcam.carprints"])
	c.start()
	try:
		with pytest.raises(PrintError):
			c.fingerprint(tmp_path / "missing.jpg", BOX, "L→R")
		v = c.fingerprint(path, BOX, "L→R")
		assert v.shape == (128,) and np.linalg.norm(v) == pytest.approx(1, abs=1e-4)
	finally:
		c.close()
	assert not c.alive


def test_client_reports_a_dead_helper():
	c = PrintClient(cmd=[sys.executable, "-c", "pass"])
	c.start()
	with pytest.raises(PrintDied):
		c.fingerprint("x.jpg", BOX, "L→R")
