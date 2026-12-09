"""Repeat cars on the Pi's own Gallery page: look-alikes, named cars, answers and car crops.

Only the Pi's page uses these; nothing here reaches the public report. Nothing here deletes a pass
or a picture: undoing a tick only removes the label.
"""
from __future__ import annotations

import io

from flask import Response, abort, jsonify, request

from .carbook import CarBookError, CarConflict
from .carservice import parse_bbox
from .config import DIRECTIONS
from .render import crop_box

CROP_W = 480  # width of a car crop on the page


def _int(v) -> bool:
	return isinstance(v, int) and not isinstance(v, bool)


def _text(v) -> bool:
	return v is None or isinstance(v, str)


def register_car_routes(app, rt, snap_file, per_page) -> None:
	"""snap_file: the web app's check that a path is a picture inside data/snaps (None if not).
	per_page: the page sizes the gallery offers (web.PER_PAGE; passed in, web imports this module)."""

	def service():
		svc = rt.cars
		if svc is None or not svc.available:
			problem = svc.problem if svc is not None and svc.problem else "Repeat cars aren't available."
			return None, (jsonify(error=problem), 503)
		return svc, None

	def body() -> dict | None:
		data = request.get_json(silent=True)
		return data if isinstance(data, dict) else None

	def answer(fn):
		try:
			car = fn()
		except CarConflict as e:
			return jsonify(error=str(e)), 409
		except CarBookError as e:
			return jsonify(error=str(e)), 400
		return jsonify(car=None if car is None else {"id": car.id, "name": car.name})

	@app.get("/api/similar")
	def similar():
		svc, err = service()
		if err:
			return err
		a = request.args
		try:
			page, per, least = int(a.get("page", 1)), int(a.get("per", per_page[0])), int(a.get("min", 0))
		except ValueError:
			return jsonify(error="Bad gallery filter."), 400
		way = a.get("dir", "")
		if page < 1 or per not in per_page or least < 0 or way not in ("", *DIRECTIONS):
			return jsonify(error="Bad gallery filter."), 400
		snapshot = a.get("snapshot", "")
		if snap_file(snapshot) is None:
			abort(404)
		got = svc.similar(snapshot, least, way)
		if got.get("state") != "ready":
			return jsonify(got)
		rows = got["rows"]
		pages = max(1, -(-len(rows) // per))
		page = min(page, pages)
		return jsonify(state="ready", rows=rows[(page - 1) * per:page * per], total=len(rows), page=page, pages=pages,
			per=per, missing=got["missing"], car=got["car"])

	@app.get("/api/cars")
	def cars():
		svc, err = service()
		return err or jsonify(svc.repeat_cars())

	@app.post("/api/cars/tick")
	def tick():
		svc, err = service()
		if err:
			return err
		b = body()
		if (b is None or not isinstance(b.get("snapshot"), str) or not _text(b.get("name")) or not _text(b.get("query"))
				or not (b.get("car") is None or _int(b.get("car"))) or b.get("via") not in (None, "flag")):
			return jsonify(error="Bad answer."), 400
		if snap_file(b["snapshot"]) is None or (b.get("query") is not None and snap_file(b["query"]) is None):
			abort(404)
		return answer(lambda: svc.tick(b["snapshot"], car_id=b.get("car"), name=b.get("name"), query=b.get("query"),
			via_flag=b.get("via") == "flag"))

	@app.post("/api/cars/untick")
	def untick():
		svc, err = service()
		if err:
			return err
		b = body()
		if b is None or not isinstance(b.get("snapshot"), str):
			return jsonify(error="Bad answer."), 400
		return answer(lambda: svc.untick(b["snapshot"]))

	@app.post("/api/cars/rename")
	def rename():
		svc, err = service()
		if err:
			return err
		b = body()
		if b is None or not _int(b.get("car")) or not isinstance(b.get("name"), str):
			return jsonify(error="Bad answer."), 400
		return answer(lambda: svc.rename(b["car"], b["name"]))

	@app.post("/api/cars/dismiss")
	def dismiss():
		svc, err = service()
		if err:
			return err
		b = body()
		if b is None or not isinstance(b.get("snapshot"), str) or not _int(b.get("car")):
			return jsonify(error="Bad answer."), 400
		if snap_file(b["snapshot"]) is None:
			abort(404)
		return answer(lambda: svc.dismiss(b["snapshot"], b["car"]))

	@app.get("/carcrop/<path:p>")
	def carcrop(p):
		"""The picture around the car, for the window and look-alike cards. Pictures never change,
		so the browser keeps it."""
		path = snap_file(p)
		row = rt.store.find(p) if path is not None else None
		box = parse_bbox(row.get("bbox")) if row is not None else None
		if box is None:
			abort(404)
		from PIL import Image
		try:
			with Image.open(path) as im:
				frame = crop_box(box, im.size, max_w=im.size[0])
				if frame is None:
					abort(404)
				x, y, w, h = frame
				crop = im.convert("RGB").crop((x, y, x + w, y + h)).resize((CROP_W, round(h * CROP_W / w)))
		except OSError:
			abort(404)  # the picture went away (or broke) between the check and the read
		buf = io.BytesIO()
		crop.save(buf, "JPEG", quality=82)
		return Response(buf.getvalue(), mimetype="image/jpeg", headers={"Cache-Control": "max-age=604800, immutable"})
