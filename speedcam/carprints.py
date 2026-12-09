"""Car fingerprints: 128 numbers that describe how a car looks, for finding the same car again.

The model (models/car_features.onnx, MobileNetV2 cut at its pooling layer, then the fixed PCA in
models/car_pca.npz) never runs in the camera's process: `python3 -m speedcam.carprints` is a helper
that reads one JSON line per car on stdin and answers one JSON line on stdout, at the lowest
priority with one thread. The camera service talks to it through PrintClient.
"""
from __future__ import annotations

import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

MARGIN = 8  # px kept around the car's box
INPUT = 224  # the model's picture size
GRAY = 124  # padding around a picture that isn't square
DIMS = 128  # numbers in a fingerprint
MIN_BOX_W = 60  # narrower boxes are people, bikes or a piece of a car
MODELS = Path(__file__).resolve().parent / "models"
MODEL = MODELS / "car_features.onnx"
PCA = MODELS / "car_pca.npz"
MEAN = np.array([0.485, 0.456, 0.406], np.float32)  # ImageNet colour statistics
STD = np.array([0.229, 0.224, 0.225], np.float32)


def car_crop(img: np.ndarray, bbox, direction: str) -> np.ndarray:
	"""The car's box plus MARGIN px, clamped to the frame. Cars going right to left are mirrored,
	so every car faces the same way."""
	x, y, w, h = (int(v) for v in bbox)
	if w < MIN_BOX_W:
		raise ValueError(f"the box is {w} px wide, under {MIN_BOX_W}")
	height, width = img.shape[:2]
	x0, y0 = max(0, x - MARGIN), max(0, y - MARGIN)
	x1, y1 = min(width, x + w + MARGIN), min(height, y + h + MARGIN)
	if x1 <= x0 or y1 <= y0:
		raise ValueError("the box is outside the picture")
	crop = img[y0:y1, x0:x1]
	if direction == "R→L":
		crop = crop[:, ::-1]
	return np.ascontiguousarray(crop)


def model_input(crop: np.ndarray) -> np.ndarray:
	"""The crop scaled to fit INPUT x INPUT on grey, as the model wants it: (1, 3, 224, 224) RGB."""
	import cv2
	h, w = crop.shape[:2]
	s = INPUT / max(h, w)
	nw, nh = max(1, round(w * s)), max(1, round(h * s))
	small = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA)
	canvas = np.full((INPUT, INPUT, 3), GRAY, np.uint8)
	y0, x0 = (INPUT - nh) // 2, (INPUT - nw) // 2
	canvas[y0:y0 + nh, x0:x0 + nw] = small
	rgb = canvas[:, :, ::-1].astype(np.float32) / 255
	return ((rgb - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)


class Fingerprinter:
	"""The model and the PCA, loaded once. Calling it with a crop gives 128 numbers of length 1."""

	def __init__(self, model: Path = MODEL, pca: Path = PCA):
		import cv2
		self.net = cv2.dnn.readNetFromONNX(str(model))
		with np.load(pca) as f:
			self.mean = f["mean"].astype(np.float32)
			self.components = f["components"].astype(np.float32)

	def __call__(self, crop: np.ndarray) -> np.ndarray:
		self.net.setInput(model_input(crop))
		v = self.net.forward().reshape(-1).astype(np.float32)
		v /= np.linalg.norm(v) + 1e-9
		p = (v - self.mean) @ self.components.T
		return (p / (np.linalg.norm(p) + 1e-9)).astype(np.float32)


def main(argv=None) -> int:
	"""The helper: one JSON line in per car, one JSON line out. A bad car gets an error line; the
	helper keeps going until its input ends."""
	import cv2
	cv2.setNumThreads(1)
	fp = Fingerprinter()
	for line in sys.stdin:
		ident = None
		try:
			job = json.loads(line)
			ident = job["id"]
			img = cv2.imread(str(job["path"]), cv2.IMREAD_COLOR)
			if img is None:
				raise ValueError("the picture can't be read")
			reply = {"id": ident, "vec": fp(car_crop(img, job["bbox"], job["direction"])).tolist()}
		except Exception as e:  # noqa: BLE001  one bad car must not stop the helper
			reply = {"id": ident, "error": f"{type(e).__name__}: {e}"}
		sys.stdout.write(json.dumps(reply) + "\n")
		sys.stdout.flush()
	return 0


class PrintError(Exception):
	"""The helper couldn't fingerprint this car (picture unreadable, box odd)."""


class PrintDied(Exception):
	"""The helper exited or stopped answering."""


class PrintClient:
	"""Talks to the helper process: one car at a time, a reply within timeout_s or it is killed."""

	def __init__(self, cmd: list[str] | None = None, timeout_s: float = 20.0):
		self.cmd = cmd or ["nice", "-n", "19", sys.executable, "-m", "speedcam.carprints"]
		self.timeout_s = timeout_s
		self.proc: subprocess.Popen | None = None
		self.next_id = 0
		self.buf = b""

	@property
	def alive(self) -> bool:
		return self.proc is not None and self.proc.poll() is None

	def start(self) -> None:
		self.close()
		env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
		self.proc = subprocess.Popen(self.cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
			cwd=Path(__file__).resolve().parent.parent, env=env)
		self.buf = b""

	def fingerprint(self, path, bbox, direction: str) -> np.ndarray:
		if not self.alive:
			self.close()
			raise PrintDied("the fingerprint helper isn't running")
		self.next_id += 1
		ident = self.next_id
		job = {"id": ident, "path": str(path), "bbox": [int(v) for v in bbox], "direction": direction}
		try:
			self.proc.stdin.write((json.dumps(job) + "\n").encode())
			self.proc.stdin.flush()
		except OSError as e:
			self.close()
			raise PrintDied(f"the fingerprint helper stopped ({e})") from None
		reply = self._reply()
		if reply.get("id") != ident:
			self.close()
			raise PrintDied("the fingerprint helper answered out of turn")
		if "error" in reply:
			raise PrintError(str(reply["error"]))
		vec = np.asarray(reply.get("vec"), np.float32)
		if vec.shape != (DIMS,):
			raise PrintError(f"the fingerprint has {vec.size} numbers, not {DIMS}")
		return vec

	def _reply(self) -> dict:
		fd = self.proc.stdout.fileno()
		deadline = time.monotonic() + self.timeout_s
		while b"\n" not in self.buf:
			left = deadline - time.monotonic()
			if left <= 0 or not select.select([fd], [], [], left)[0]:
				self.close()
				raise PrintDied(f"the fingerprint helper didn't answer within {self.timeout_s:g} s")
			chunk = os.read(fd, 65536)
			if not chunk:
				self.close()
				raise PrintDied("the fingerprint helper exited")
			self.buf += chunk
		line, _, self.buf = self.buf.partition(b"\n")
		try:
			reply = json.loads(line)
		except ValueError:
			self.close()
			raise PrintDied("the fingerprint helper sent something unreadable") from None
		if not isinstance(reply, dict):
			self.close()
			raise PrintDied("the fingerprint helper sent something unreadable")
		return reply

	def close(self) -> None:
		p, self.proc = self.proc, None
		self.buf = b""
		if p is None:
			return
		try:
			p.stdin.close()
		except OSError:
			pass
		try:
			p.wait(timeout=2)
		except subprocess.TimeoutExpired:
			p.kill()
			p.wait()
		if p.stdout is not None:
			p.stdout.close()


if __name__ == "__main__":
	sys.exit(main())
