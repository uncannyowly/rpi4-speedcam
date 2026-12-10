"""Remove and Undo on the Pi's own Gallery page, one pass per request.

A removed pass leaves the gallery, the counts and the reports; the log keeps its row and the
picture waits in data/removed/ for 30 days, so Undo brings it back (see removed.py). Only a JSON
body is read, so a plain form on another site can't post here.
"""
from __future__ import annotations

from flask import jsonify, request

from .removed import PassNotFound, RemoveConflict


def register_remove_routes(app, rt) -> None:

	def answer(change, key: str):
		data = request.get_json(silent=True)
		snapshot = data.get("snapshot") if isinstance(data, dict) else None
		if not isinstance(snapshot, str):
			return jsonify(error="Bad request."), 400
		try:
			change(snapshot)
		except PassNotFound as e:
			return jsonify(error=str(e)), 404
		except RemoveConflict as e:
			return jsonify(error=str(e)), 409
		return jsonify({key: snapshot})

	@app.post("/api/passes/remove")
	def remove_pass():
		return answer(rt.store.remove, "removed")

	@app.post("/api/passes/restore")
	def restore_pass():
		return answer(rt.store.restore, "restored")
