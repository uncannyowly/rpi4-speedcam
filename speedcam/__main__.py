"""python3 -m speedcam: run the speed camera and its web page."""
from __future__ import annotations

import argparse
import os
import signal
import socket
import sys
import threading
from pathlib import Path

# numpy's math in this process (the look-alike search) uses one core, before numpy loads: with
# all four it competes with the camera for memory and the camera drops frames.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

from werkzeug.serving import make_server

from .camera import Camera, CameraBusyError
from .carservice import CarService
from .config import load_config
from .jobs import Jobs, Nightly, locate_until_found
from .loop import run_capture
from .runtime import Runtime
from .store import DetectionStore
from .weather import HomeAssistant, WeatherPoller, load_secrets
from .web import create_app

BUSY = "Camera is in use by another program. Stop it and try again."


def _lan_ip() -> str:
	try:
		with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
			s.connect(("192.0.2.1", 9))  # no packet is sent; picks the outgoing interface
			return s.getsockname()[0]
	except OSError:
		return "localhost"


def start_cars(rt, data_dir: Path, factory=CarService):
	"""Repeat cars run beside the camera. A problem with them is printed and never stops it; a
	service that can't read its files still answers the page, to say why."""
	try:
		cars = factory(rt, data_dir)
	except Exception as e:  # anything at all: the camera matters more
		print(f"Repeat cars are off ({e}).", file=sys.stderr)
		return None
	if not cars.available:
		print(cars.problem, file=sys.stderr)
	cars.start()
	return cars


def main(argv=None) -> int:
	home = Path.home() / "speedcam"
	ap = argparse.ArgumentParser(prog="speedcam", description="Pi speed camera with a web page.")
	ap.add_argument("--port", type=int, default=8080)
	ap.add_argument("--config", type=Path, default=home / "config.json")
	ap.add_argument("--data", type=Path, default=home / "data")
	ap.add_argument("--secrets", type=Path, default=home / "secrets.json", help="Home Assistant url and token")
	args = ap.parse_args(argv)

	try:
		cfg = load_config(args.config)
	except ValueError as e:
		print(e, file=sys.stderr)
		return 1
	try:
		store = DetectionStore(args.data)
	except ValueError as e:  # a detection log it won't rewrite; never risk the data
		print(e, file=sys.stderr)
		return 1
	rt = Runtime(cfg, args.config, store)
	stop = threading.Event()
	secrets = load_secrets(args.secrets)
	ha = HomeAssistant(secrets["ha_url"], secrets["ha_token"]) if secrets.get("ha_url") and secrets.get("ha_token") else None
	rt.weather = WeatherPoller(ha, lambda: rt.cfg.settings.weather_entity)
	rt.weather.start()
	if ha is not None and (rt.cfg.settings.lat is None or rt.cfg.settings.lon is None):
		threading.Thread(target=locate_until_found, args=(rt, ha, stop), daemon=True, name="locate").start()
	rt.jobs = Jobs(args.data, args.config)
	Nightly(rt.jobs).start()
	try:
		cam = Camera(rt.cfg.settings.fps)
	except CameraBusyError:
		print(BUSY, file=sys.stderr)
		return 1
	try:
		server = make_server("0.0.0.0", args.port, create_app(rt), threaded=True)
	except OSError as e:
		cam.close()
		print(f"Port {args.port} is not available ({e.strerror}). Is the speed camera already running?", file=sys.stderr)
		return 1
	threading.Thread(target=server.serve_forever, daemon=True, name="web").start()
	rt.cars = start_cars(rt, args.data)
	print(f"Speed camera running: http://{_lan_ip()}:{args.port}/", flush=True)

	for sig in (signal.SIGINT, signal.SIGTERM):
		signal.signal(sig, lambda *_: stop.set())

	code = 0
	while True:
		reason = run_capture(rt, cam.frames(), stop)
		cam.close()
		if reason != "reopen":
			break
		try:
			cam = Camera(rt.cfg.settings.fps)
		except CameraBusyError:
			print(BUSY, file=sys.stderr)
			code = 1
			break
	server.shutdown()
	if rt.cars is not None:
		rt.cars.stop()
	return code


if __name__ == "__main__":
	sys.exit(main())
