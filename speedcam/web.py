"""Flask app: page, MJPEG stream, config API, detections, server-sent events."""
from __future__ import annotations

import io
import json
import os
import queue
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_file, send_from_directory
from werkzeug.security import safe_join

from .config import DIRECTIONS, config_to_json
from .correction import drives, factors
from .geometry import MAIN_SIZE
from . import system
from .report import pass_from_row, resolve_range
from .rules import display_speed, limit, under_line
from .runtime import Runtime
from .weather import WEATHER_LABELS
from .web_cars import register_car_routes
from .web_remove import register_remove_routes

STATIC = Path(__file__).parent / "static"
IMAGE = {"width": MAIN_SIZE[0], "height": MAIN_SIZE[1]}
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PER_PAGE = (25, 50, 100)  # gallery cards per page; the first is the default
THUMB_W = 400  # gallery previews, px wide


RESTART = ["sudo", "-n", "systemctl", "restart", "--no-block", "speedcam"]
REBOOT = ["sudo", "-n", "systemctl", "reboot"]

_runner = ThreadPoolExecutor(max_workers=1)  # one at a time, in order (set timezone, then restart)


def _run_soon(cmd: list[str]) -> None:
	"""Run a system command shortly, after the HTTP reply has gone out."""
	def go():
		time.sleep(0.5)
		subprocess.run(cmd, timeout=60)
	_runner.submit(go)


def _cached(fn, ttl: float):
	lock, cache = threading.Lock(), {"t": 0.0, "v": None}

	def get():
		with lock:
			if time.monotonic() - cache["t"] > ttl:
				cache["v"], cache["t"] = fn(), time.monotonic()
			return cache["v"]
	return get


def _confirmed() -> bool:
	"""Destructive actions need a JSON body {"confirm": true}. A JSON request from another
	website needs a CORS preflight this server never grants, so they can't trigger these."""
	data = request.get_json(silent=True)
	return isinstance(data, dict) and data.get("confirm") is True


def _sse(kind: str, data) -> str:
	return f"event: {kind}\ndata: {json.dumps(data)}\n\n"


def create_app(rt: Runtime, system_cmd=_run_soon, health=None) -> Flask:
	app = Flask(__name__, static_folder=str(STATIC), static_url_path="/static")
	health = health or _cached(system.health, 2.0)
	zones = system.timezones()
	zone_set = set(zones)

	def config_json():
		s, checks = rt.cfg.settings, rt.cfg.cal_checks
		n = drives(checks)
		return {**config_to_json(rt.cfg), "image": IMAGE, "limit": limit(s), "remind_at": under_line(s),
			"floor": display_speed(s.report_floor_mps, s.unit), "weather_labels": WEATHER_LABELS,
			"corrections": {d: {"factor": f, "drives": n[d]} for d, f in factors(checks).items()}}

	def status_json():
		return {**rt.status, "time": datetime.now().isoformat(timespec="seconds"), "weather": rt.weather_summary()}

	@app.get("/")
	def index():
		return send_from_directory(STATIC, "index.html")

	@app.get("/gallery")
	def gallery_page():
		return send_from_directory(STATIC, "gallery.html")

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
		return jsonify(rt.store.recent(n, confident_only=request.args.get("confident") == "1"))

	@app.post("/api/detections/clear")
	def clear_detections():
		"""Empty the recent-passes list; the log and the report keep every pass."""
		if not _confirmed():
			return jsonify(error="Send {\"confirm\": true} as JSON to clear the list."), 400
		n = rt.store.clear_list()
		rt.publish("cleared", {"cleared": n})  # every open page empties its list
		return jsonify(cleared=n)

	@app.get("/api/health")
	def get_health():
		return jsonify(health())

	@app.get("/api/timezones")
	def get_timezones():
		return jsonify(zones)

	@app.post("/api/system/restart")
	def restart():
		if not _confirmed():
			return jsonify(error="Restart needs confirmation."), 400
		system_cmd(RESTART)
		return jsonify(ok=True, action="restart"), 202

	@app.post("/api/system/reboot")
	def reboot():
		if not _confirmed():
			return jsonify(error="Reboot needs confirmation."), 400
		system_cmd(REBOOT)
		return jsonify(ok=True, action="reboot"), 202

	@app.post("/api/system/timezone")
	def set_timezone():
		data = request.get_json(silent=True)
		tz = data.get("timezone") if isinstance(data, dict) else None
		if tz not in zone_set:
			return jsonify(error=f"Unknown timezone: {tz!r}"), 400
		system_cmd(["sudo", "-n", "timedatectl", "set-timezone", tz])
		system_cmd(RESTART)  # the app reads the zone at start
		return jsonify(ok=True, action="timezone", timezone=tz), 202

	@app.get("/api/summary")
	def summary():
		return jsonify(rt.store.summary())

	@app.get("/api/events")
	def events():
		q = rt.subscribe()

		def gen():
			try:
				yield _sse("status", status_json())
				next_status = time.monotonic() + 1.0
				while True:
					try:
						kind, data = q.get(timeout=max(0.05, next_status - time.monotonic()))
						yield _sse(kind, data)
					except queue.Empty:
						pass
					if time.monotonic() >= next_status:
						yield _sse("status", status_json())
						next_status = time.monotonic() + 1.0
			finally:
				rt.unsubscribe(q)

		return Response(gen(), mimetype="text/event-stream", headers={"Cache-Control": "no-store"})

	@app.get("/snaps/<path:p>")
	def snaps(p):
		return send_from_directory(rt.store.data_dir / "snaps", p)

	def _snap_file(p: str) -> str | None:
		"""A snapshot's file, only from inside data/snaps: "snaps/../x" and absolute paths are refused."""
		if not p.startswith("snaps/"):
			return None
		path = safe_join(str(rt.store.data_dir / "snaps"), p[len("snaps/"):])
		return path if path is not None and os.path.isfile(path) else None

	register_car_routes(app, rt, _snap_file, PER_PAGE)
	register_remove_routes(app, rt)

	@app.get("/thumb/<path:p>")
	def thumb(p):
		"""A small preview for the gallery; snapshots never change, so the browser keeps it."""
		path = _snap_file(p)
		if path is None:
			abort(404)
		from PIL import Image
		try:
			with Image.open(path) as im:
				im.draft("RGB", (THUMB_W, THUMB_W))  # JPEG decodes at 1/2 or 1/4 size: fast on the Pi
				img = im.convert("RGB")
		except OSError:
			abort(404)
		img.thumbnail((THUMB_W, THUMB_W))
		buf = io.BytesIO()
		img.save(buf, "JPEG", quality=80)
		return Response(buf.getvalue(), mimetype="image/jpeg", headers={"Cache-Control": "max-age=604800, immutable"})

	@app.get("/api/gallery/days")
	def gallery_days():
		"""Days that still have pictures, newest first."""
		snaps = rt.store.data_dir / "snaps"
		days = []
		for d in snaps.iterdir() if snaps.is_dir() else []:
			try:
				date.fromisoformat(d.name)
			except ValueError:
				continue
			if len(d.name) == 10 and d.is_dir() and any(d.glob("*.jpg")):
				days.append(d.name)
		return jsonify(sorted(days, reverse=True))

	@app.get("/api/gallery")
	def gallery():
		"""One page of a day's passes that still have pictures, newest first, corrected like the
		list's rows. Filters: from <= hour < to, shown speed >= min, direction. With car=<id>, every
		pass of that named car instead, on any day (hours don't apply). Each row says its car and
		open flag (None when repeat cars are off)."""
		a = request.args
		car = a.get("car")
		try:
			car_id = int(car) if car is not None else None
			day = date.fromisoformat(a.get("day", "")) if car is None else None
			lo, hi, least = int(a.get("from", 0)), int(a.get("to", 24)), int(a.get("min", 0))
			page, per = int(a.get("page", 1)), int(a.get("per", PER_PAGE[0]))
		except ValueError:
			return jsonify(error="Bad gallery filter."), 400
		way = a.get("dir", "")
		if not 0 <= lo < hi <= 24 or least < 0 or page < 1 or per not in PER_PAGE or way not in ("", *DIRECTIONS):
			return jsonify(error="Bad gallery filter."), 400
		cars = rt.cars if rt.cars is not None and rt.cars.available else None
		if car_id is not None:  # a car's rows are already corrected: correcting again would be wrong
			rows, shown, lo, hi = (cars.car_rows(car_id) if cars is not None else []), (lambda r: r), 0, 24
		else:
			rows, shown = rt.store.day_rows(day), rt.store.shown
		unit, picked = rt.cfg.settings.unit, []
		for row in rows:
			if way and row.get("direction") != way:
				continue
			try:
				hour = int(row["time"][11:13])
				out = shown(row)
				speed = display_speed(float(out["speed_mps"]), unit)
			except (KeyError, ValueError):
				continue  # a damaged line
			if lo <= hour < hi and speed >= least and _snap_file(row.get("snapshot") or "") is not None:
				picked.append(out)
		picked.sort(key=lambda r: (r["time"], r["snapshot"]), reverse=True)
		pages = max(1, -(-len(picked) // per))
		page = min(page, pages)
		part = picked[(page - 1) * per:page * per]
		labels = cars.labels([r["snapshot"] for r in part]) if cars is not None else {}
		part = [{**r, **labels.get(r["snapshot"], {"car": None, "flag": None})} for r in part]
		return jsonify(rows=part, total=len(picked), page=page, pages=pages, per=per)

	@app.get("/view/<path:p>")
	def view(p):
		"""A snapshot with its numbers in the corners, drawn on a copy; the file stays clean."""
		path = _snap_file(p)
		if path is None:
			abort(404)
		row = rt.store.find(p)
		passed = pass_from_row(row) if row is not None else None
		if passed is None:
			return send_file(path, mimetype="image/jpeg")  # an older pass: the plain picture
		from PIL import Image
		from .stamp import draw_stamp, stamp_lines
		with Image.open(path) as im:
			img = draw_stamp(im.convert("RGB"), stamp_lines(passed, rt.cfg.settings.unit))
		buf = io.BytesIO()
		img.save(buf, "JPEG", quality=88)
		return Response(buf.getvalue(), mimetype="image/jpeg", headers={"Cache-Control": "no-store"})

	@app.get("/reminder/<path:p>")
	def reminder(p):
		"""A printable Word reminder for a pass with a picture: sign, stamped picture, friendly message."""
		path = _snap_file(p)
		if path is None:
			abort(404)
		row = rt.store.find(p)
		passed = pass_from_row(row) if row is not None else None
		if passed is None:
			abort(404)
		from .reminder import file_name, reminder_docx
		try:
			data = reminder_docx(Path(path), passed, rt.cfg.settings)
		except OSError:
			abort(404)  # the picture went away (or broke) between the check and the read
		return Response(data, mimetype=DOCX, headers={"Cache-Control": "no-store",
			"Content-Disposition": f"attachment; filename={file_name(passed)}"})

	@app.get("/site/<path:p>")
	def site(p):
		return send_from_directory(rt.store.data_dir / "site", p)

	@app.get("/report")
	def report_page():
		try:
			start, end = resolve_range(request.args.get("range"), request.args.get("start"), request.args.get("end"), date.today())
		except ValueError as e:
			return Response(str(e), status=400, mimetype="text/plain")
		if rt.jobs is None:
			return Response("The report isn't available right now.", status=503, mimetype="text/plain")
		try:
			html = rt.jobs.page(start, end)
		except RuntimeError as e:
			return Response(f"The report could not be built: {e}", status=500, mimetype="text/plain")
		return Response(html, mimetype="text/html")

	@app.post("/api/report/publish")
	def report_publish():
		if not _confirmed():
			return jsonify(error="Publishing needs confirmation."), 400
		if not rt.cfg.settings.publish_target:
			return jsonify(error="Set a publish target in Settings first."), 400
		if rt.jobs is None or not rt.jobs.start("now"):
			return jsonify(error="A publish is already running."), 409
		return jsonify(ok=True), 202

	@app.get("/api/report/status")
	def report_status():
		try:
			last = json.loads((rt.store.data_dir / "publish_status.json").read_text())
		except (OSError, ValueError):
			last = None
		s = rt.cfg.settings
		return jsonify(running=bool(rt.jobs and rt.jobs.running), last=last, nightly=s.publish_nightly, target=s.publish_target)

	@app.get("/api/weather")
	def weather():
		s = rt.cfg.settings
		status = rt.weather.status if rt.weather is not None else {"state": "not set up", "detail": "", "checked": None}
		return jsonify(**status, reading=rt.weather_summary(), location_set=s.lat is not None and s.lon is not None)

	return app
