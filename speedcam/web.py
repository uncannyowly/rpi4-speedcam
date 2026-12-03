"""Flask app: page, MJPEG stream, config API, detections, server-sent events."""
from __future__ import annotations

import json
import queue
import time
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

from .config import config_to_json
from .geometry import MAIN_SIZE
from .runtime import Runtime

STATIC = Path(__file__).parent / "static"
IMAGE = {"width": MAIN_SIZE[0], "height": MAIN_SIZE[1]}


def _sse(kind: str, data) -> str:
	return f"event: {kind}\ndata: {json.dumps(data)}\n\n"


def create_app(rt: Runtime) -> Flask:
	app = Flask(__name__, static_folder=str(STATIC), static_url_path="/static")

	def config_json():
		return {**config_to_json(rt.cfg), "image": IMAGE}

	@app.get("/")
	def index():
		return send_from_directory(STATIC, "index.html")

	@app.get("/stream.mjpg")
	def stream():
		def frames():
			last = -1
			while True:
				seq, data = rt.wait_jpeg(last, 2.0)
				if seq == last:
					continue
				last = seq
				if data:
					yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n%s\r\n" % (len(data), data)

		return Response(frames(), mimetype="multipart/x-mixed-replace; boundary=frame",
			headers={"Cache-Control": "no-store"})

	@app.get("/api/config")
	def get_config():
		return jsonify(config_json())

	@app.post("/api/config")
	def post_config():
		update = request.get_json(silent=True)
		if not isinstance(update, dict):
			return jsonify(error="The request was not valid JSON."), 400
		try:
			rt.update_config(update)
		except ValueError as e:
			return jsonify(error=str(e)), 400
		return jsonify(config_json())

	@app.get("/api/detections")
	def detections():
		try:
			n = max(1, min(int(request.args.get("n", 20)), 200))
		except ValueError:
			n = 20
		return jsonify(rt.store.recent(n))

	@app.post("/api/detections/clear")
	def clear_detections():
		n = rt.store.clear()
		rt.publish("cleared", {"cleared": n})  # every open page empties its list
		rt.publish("summary", rt.store.summary())
		return jsonify(cleared=n)

	@app.get("/api/summary")
	def summary():
		return jsonify(rt.store.summary())

	@app.get("/api/events")
	def events():
		q = rt.subscribe()

		def gen():
			try:
				yield _sse("status", rt.status)
				next_status = time.monotonic() + 1.0
				while True:
					try:
						kind, data = q.get(timeout=max(0.05, next_status - time.monotonic()))
						yield _sse(kind, data)
					except queue.Empty:
						pass
					if time.monotonic() >= next_status:
						yield _sse("status", rt.status)
						next_status = time.monotonic() + 1.0
			finally:
				rt.unsubscribe(q)

		return Response(gen(), mimetype="text/event-stream", headers={"Cache-Control": "no-store"})

	@app.get("/snaps/<path:p>")
	def snaps(p):
		return send_from_directory(rt.store.data_dir / "snaps", p)

	return app
