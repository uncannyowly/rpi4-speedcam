"""Named cars: the passes Seth confirmed as one car, and the look-alikes he said aren't it.

Kept in data/cars/cars.json, written whole and swapped in like the config. A pass belongs to at
most one car. Nothing here deletes a pass or a picture: undoing a tick only removes the label, and
a car whose ticks are all undone just has no passes (it keeps its name for next time).
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path

NAME_MAX = 40
FLAG_LOG_MAX = 50  # flag answers kept for the progress line ("9 of the last 10 were right")


class CarBookError(ValueError):
	"""A bad answer (no name, too long) or a cars file that can't be read."""


class CarConflict(CarBookError):
	"""The pass is already in another car, or another car has that name."""


@dataclass(frozen=True)
class Car:
	id: int
	name: str
	passes: tuple[str, ...]
	dismissed: tuple[str, ...]  # flags or look-alikes Seth said aren't this car
	flag_yes: tuple[str, ...]  # passes he confirmed from a flag


def clean_name(name) -> str:
	if not isinstance(name, str):
		raise CarBookError("Name this car first.")
	name = " ".join(name.split())
	if not name:
		raise CarBookError("Name this car first.")
	if len(name) > NAME_MAX:
		raise CarBookError(f"Names can be up to {NAME_MAX} characters.")
	return name


def _strings(value, what: str) -> list[str]:
	if not isinstance(value, list) or not all(isinstance(s, str) and s for s in value):
		raise CarBookError(f"{what} must be a list of pass names")
	return list(value)


class CarBook:
	def __init__(self, path: Path):
		self.path = Path(path)
		self.version = 0
		self._lock = threading.RLock()
		self._cars: dict[int, dict] = {}
		self._next_id = 1
		self._owner: dict[str, int] = {}  # pass -> car id
		self._flag_log: list[list] = []  # [pass, car id, right] for each flag answer, oldest first
		self._load()

	def _load(self) -> None:
		try:
			raw = self.path.read_text()
		except FileNotFoundError:
			return
		except OSError as e:
			raise CarBookError(str(e)) from None
		try:
			data = json.loads(raw)
		except ValueError as e:
			raise CarBookError(f"not JSON: {e}") from None
		if not isinstance(data, dict) or not isinstance(data.get("cars"), list):
			raise CarBookError("no list of cars")
		names = set()
		for c in data["cars"]:
			if not isinstance(c, dict) or not isinstance(c.get("id"), int) or isinstance(c.get("id"), bool):
				raise CarBookError("a car without a number")
			try:
				name = clean_name(c.get("name"))
			except CarBookError:
				raise CarBookError(f"car {c['id']} has no usable name") from None
			if c["id"] in self._cars or name.casefold() in names:
				raise CarBookError(f"car {c['id']} or its name appears twice")
			car = {"id": c["id"], "name": name, "passes": _strings(c.get("passes", []), "passes"),
				"dismissed": _strings(c.get("dismissed", []), "dismissed"), "flag_yes": _strings(c.get("flag_yes", []), "flag_yes")}
			for s in car["passes"]:
				if s in self._owner:
					raise CarBookError(f"pass {s} is in two cars")
				self._owner[s] = car["id"]
			self._cars[car["id"]] = car
			names.add(name.casefold())
		log = data.get("flag_log", [])
		if not isinstance(log, list) or not all(isinstance(e, list) and len(e) == 3 and isinstance(e[2], bool) for e in log):
			raise CarBookError("flag_log isn't a list of answers")
		self._flag_log = log[-FLAG_LOG_MAX:]
		next_id = data.get("next_id", 1)
		if not isinstance(next_id, int) or isinstance(next_id, bool):
			raise CarBookError("next_id isn't a number")
		self._next_id = max([next_id, 1, *(i + 1 for i in self._cars)])

	def _save(self) -> None:
		self.path.parent.mkdir(parents=True, exist_ok=True)
		data = {"version": 1, "next_id": self._next_id, "cars": [
			{k: self._cars[i][k] for k in ("id", "name", "passes", "dismissed", "flag_yes")} for i in sorted(self._cars)],
			"flag_log": self._flag_log[-FLAG_LOG_MAX:]}
		tmp = self.path.with_name(self.path.name + ".tmp")
		tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False))
		os.replace(tmp, self.path)
		self.version += 1

	@staticmethod
	def _car(c: dict) -> Car:
		return Car(c["id"], c["name"], tuple(c["passes"]), tuple(c["dismissed"]), tuple(c["flag_yes"]))

	def cars(self) -> list[Car]:
		"""Cars with at least one pass, by number."""
		with self._lock:
			return [self._car(self._cars[i]) for i in sorted(self._cars) if self._cars[i]["passes"]]

	def get(self, car_id) -> Car | None:
		with self._lock:
			c = self._cars.get(car_id)
			return self._car(c) if c is not None else None

	def car_of(self, snapshot: str) -> Car | None:
		with self._lock:
			i = self._owner.get(snapshot)
			return self._car(self._cars[i]) if i is not None else None

	def flag_log(self) -> list[bool]:
		"""Whether each flag answer said yes, oldest first (the last FLAG_LOG_MAX)."""
		with self._lock:
			return [e[2] for e in self._flag_log]

	def _by_name(self, name: str) -> dict | None:
		key = name.casefold()
		return next((c for c in self._cars.values() if c["name"].casefold() == key), None)

	def _known(self, car_id) -> dict:
		c = self._cars.get(car_id) if isinstance(car_id, int) and not isinstance(car_id, bool) else None
		if c is None:
			raise CarBookError("That car isn't in the list.")
		return c

	def tick(self, snapshot: str, car_id: int | None = None, name: str | None = None, query: str | None = None,
			via_flag: bool = False) -> Car:
		"""Seth says snapshot is this car (car_id, or the car called name, made if new). query, the
		pass he searched from, joins first when it is in no car yet."""
		if not snapshot:
			raise CarBookError("No pass given.")
		with self._lock:
			if car_id is not None:
				car = self._known(car_id)
			else:
				name = clean_name(name)
				car = self._by_name(name)
			others = [s for s in (query, snapshot) if s]
			for s in others:
				owner = self._owner.get(s)
				if owner is not None and (car is None or owner != car["id"]) and s == snapshot:
					raise CarConflict(f"This pass is already in {self._cars[owner]['name']}.")
			if car is None:
				car = {"id": self._next_id, "name": name, "passes": [], "dismissed": [], "flag_yes": []}
				self._cars[car["id"]] = car
				self._next_id += 1
			changed = False
			for s in others:
				if s in self._owner:
					continue  # already in this car (or, for the query, in another: left alone)
				car["passes"].append(s)
				self._owner[s] = car["id"]
				if s in car["dismissed"]:
					car["dismissed"].remove(s)
				if via_flag and s == snapshot:
					car["flag_yes"].append(s)
					self._flag_log.append([s, car["id"], True])
				changed = True
			if changed:
				self._save()
			return self._car(car)

	def untick(self, snapshot: str) -> Car | None:
		"""Undo a tick: the pass leaves its car. Returns the car it left, or None."""
		with self._lock:
			i = self._owner.pop(snapshot, None)
			if i is None:
				return None
			car = self._cars[i]
			car["passes"].remove(snapshot)
			if snapshot in car["flag_yes"]:
				car["flag_yes"].remove(snapshot)
			self._save()
			return self._car(car)

	def rename(self, car_id: int, name: str) -> Car:
		with self._lock:
			car = self._known(car_id)
			name = clean_name(name)
			other = self._by_name(name)
			if other is not None and other is not car:
				raise CarConflict(f"Another car is already called {other['name']}.")
			if car["name"] != name:
				car["name"] = name
				self._save()
			return self._car(car)

	def dismiss(self, snapshot: str, car_id: int) -> Car:
		"""Seth says snapshot isn't this car (a flag or a look-alike): it won't be flagged for it again."""
		if not snapshot:
			raise CarBookError("No pass given.")
		with self._lock:
			car = self._known(car_id)
			if self._owner.get(snapshot) == car["id"]:
				raise CarBookError(f"This pass is in {car['name']}.")
			if snapshot not in car["dismissed"]:
				car["dismissed"].append(snapshot)
				self._flag_log.append([snapshot, car["id"], False])
				self._save()
			return self._car(car)
