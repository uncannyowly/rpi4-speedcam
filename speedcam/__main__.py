"""python3 -m speedcam: run the speed camera and its web page."""
from __future__ import annotations

import argparse
import signal
import socket
import sys
import threading
from pathlib import Path

from werkzeug.serving import make_server

from .camera import Camera, CameraBusyError
from .config import load_config
from .loop import run_capture
from .runtime import Runtime
from .store import DetectionStore
from .web import create_app

BUSY = "Camera is in use by another program. Stop it and try again."


def _lan_ip() -> str:
	try:
		with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
			s.connect(("192.0.2.1", 9))  # no packet is sent; picks the outgoing interface
			return s.getsockname()[0]
	except OSError:
		return "localhost"


def main(argv=None) -> int:
	home = Path.home() / "speedcam"
	ap = argparse.ArgumentParser(prog="speedcam", description="Pi speed camera with a web page.")
	ap.add_argument("--port", type=int, default=8080)
	ap.add_argument("--config", type=Path, default=home / "config.json")
	ap.add_argument("--data", type=Path, default=home / "data")
	args = ap.parse_args(argv)

	try:
		cfg = load_config(args.config)
	except ValueError as e:
		print(e, file=sys.stderr)
		return 1
	rt = Runtime(cfg, args.config, DetectionStore(args.data))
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
	print(f"Speed camera running: http://{_lan_ip()}:{args.port}/", flush=True)

	stop = threading.Event()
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
	return code


if __name__ == "__main__":
	sys.exit(main())
