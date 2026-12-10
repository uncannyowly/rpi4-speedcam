import time
from pathlib import Path

import numpy as np

from speedcam import carservice
from speedcam.carlearn import unit
from speedcam.carservice import BACKOFF_S, REFIT_EVERY_S, TRIES
from tests.carfakes import S, printed_service, ranked, run_until_idle, service, vec


def test_nothing_runs_while_a_car_is_in_view(tmp_path):
	svc, client, _ = service(tmp_path, passes=2)
	svc.rt.status["objects"] = 1
	assert svc.step() == "busy" and client.calls == []


def test_passes_are_printed_newest_first_one_per_step(tmp_path):
	svc, client, _ = service(tmp_path, passes=3)
	assert run_until_idle(svc) == ["refit", "print", "print", "print", "idle"]
	assert [c.name for c in client.calls] == ["120002_000000_2.jpg", "120001_000000_1.jpg", "120000_000000_0.jpg"]


def test_an_asked_pass_goes_first(tmp_path):
	svc, client, _ = service(tmp_path, passes=3)
	svc.ask(S(0))
	run_until_idle(svc)
	assert client.calls[0].name == "120000_000000_0.jpg"


def test_small_boxes_are_set_aside(tmp_path):  # 20 px wide: a person
	svc, client, _ = service(tmp_path, passes=1, bbox=(500, 400, 20, 60))
	assert run_until_idle(svc) == ["refit", "idle"] and client.calls == []


def test_a_dead_helper_is_restarted_and_a_bad_pass_skipped(tmp_path):
	svc, client, clock = service(tmp_path, passes=2, dies_on={"120001_000000_1.jpg"})
	results = []
	for _ in range(12):
		results.append(svc.step())
		clock.t += BACKOFF_S[-1]
	assert results.count("failed") == TRIES and results[-1] == "idle"
	assert svc.index.has(S(0)) and not svc.index.has(S(1))
	assert client.starts >= 2


def test_the_helper_waits_before_starting_again(tmp_path):
	svc, client, clock = service(tmp_path, passes=2, dies_on={"120001_000000_1.jpg"})
	assert [svc.step(), svc.step()] == ["refit", "failed"]
	assert svc.step() == "waiting"
	clock.t += BACKOFF_S[0]
	assert svc.step() == "print" and client.starts == 2


def test_a_new_pass_like_a_named_car_is_flagged(tmp_path):
	close = unit(np.stack([vec(7), vec(7) + 0.05 * vec(8)]))  # passes 1 and 2 look alike, pass 0 doesn't
	svc, _, _ = printed_service(tmp_path, passes=3, vectors={"120001_000000_1.jpg": close[0], "120002_000000_2.jpg": close[1]})
	fj = svc.book.tick(S(1), name="blue FJ")
	svc.recheck(S(2))
	svc.recheck(S(0))
	flags = svc.index.flags()
	assert flags[S(2)][0] == fj.id and S(0) not in flags


def test_refit_waits_a_minute_and_starts_from_scratch(tmp_path):
	svc, _, clock = printed_service(tmp_path, passes=4)
	svc.book.tick(S(0), name="FJ", query=S(1))
	assert svc.step() == "idle"  # at most one refit a minute
	clock.t += REFIT_EVERY_S
	assert svc.step() == "refit" and svc.street.plain == (2, 2)
	svc.book.untick(S(0))
	clock.t += REFIT_EVERY_S
	assert svc.step() == "refit" and svc.street.plain == (0, 0)


def test_similar_waits_for_an_unprinted_pass_then_ranks(tmp_path):
	svc, _, _ = service(tmp_path, passes=3, vectors=ranked(3))
	assert svc.similar(S(0))["state"] == "waiting"
	run_until_idle(svc)
	got = svc.similar(S(0))
	assert got["state"] == "ready" and [r["snapshot"] for r in got["rows"]] == [S(1), S(2)] and got["missing"] == 0


def test_similar_is_busy_while_the_road_stays_busy(tmp_path, monkeypatch):
	monkeypatch.setattr(carservice, "SEARCH_WAIT_S", 0.2)
	svc, _, _ = printed_service(tmp_path, passes=2)
	svc.rt.status["objects"] = 1
	t0 = time.monotonic()
	assert svc.similar(S(0)) == {"state": "busy"}
	assert time.monotonic() - t0 < 1


def test_similar_skips_pictures_that_are_gone(tmp_path):
	svc, _, _ = printed_service(tmp_path, passes=3, vectors=ranked(3))
	(tmp_path / "data" / S(1)).unlink()
	assert [r["snapshot"] for r in svc.similar(S(0))["rows"]] == [S(2)]


def test_a_named_car_searches_with_all_its_passes_and_leaves_out_dismissed(tmp_path):
	svc, _, _ = printed_service(tmp_path, passes=4, vectors=ranked(4))
	fj = svc.tick(S(0), name="FJ", query=S(1))
	svc.dismiss(S(2), fj.id)
	got = svc.similar(S(0))
	assert [r["snapshot"] for r in got["rows"]] == [S(3)] and got["car"] == {"id": fj.id, "name": "FJ"}


def test_filters_apply_to_look_alikes(tmp_path):  # 27, 11, 27, 28 mph
	svc, _, _ = printed_service(tmp_path, passes=4, mps=[12.0, 5.0, 12.0, 12.5], dirs=["L→R", "L→R", "R→L", "L→R"])
	assert {r["snapshot"] for r in svc.similar(S(0), min_speed=25)["rows"]} == {S(2), S(3)}
	assert [r["snapshot"] for r in svc.similar(S(0), way="R→L")["rows"]] == [S(2)]


def test_repeat_cars_tally(tmp_path):  # 11, 27, 29, 28 mph; limit 25
	svc, _, _ = printed_service(tmp_path, passes=4, mps=[5.0, 12.0, 13.0, 12.5])
	fj = svc.tick(S(1), name="blue FJ", query=S(2))
	svc.tick(S(3), car_id=fj.id)
	svc.tick(S(0), name="slow one")
	got = svc.repeat_cars()
	assert [c["name"] for c in got["cars"]] == ["blue FJ", "slow one"]
	assert got["cars"][0] == {"id": fj.id, "name": "blue FJ", "passes": 3, "speeding": 3, "fastest": 29,
		"last_seen": "2026-12-03T12:00:03", "usually": "12-2 PM, eastbound", "picture": S(3)}


def test_labels_show_cars_and_open_flags(tmp_path):
	svc, _, _ = printed_service(tmp_path, passes=3)
	fj = svc.tick(S(1), name="blue FJ")
	svc.index.set_flag(S(2), fj.id, 0.9)
	got = svc.labels([S(0), S(1), S(2)])
	assert got[S(0)] == {"car": None, "flag": None}
	assert got[S(1)] == {"car": {"id": fj.id, "name": "blue FJ"}, "flag": None}
	assert got[S(2)] == {"car": None, "flag": {"id": fj.id, "name": "blue FJ"}}
	svc.dismiss(S(2), fj.id)
	assert svc.labels([S(2)])[S(2)]["flag"] is None


def test_similar_waits_until_the_search_set_is_built(tmp_path):
	svc, _, _ = printed_service(tmp_path, passes=3)
	again = carservice.CarService(svc.rt, tmp_path / "data", client_factory=lambda: None)  # a restart
	assert again.similar(S(0))["state"] == "waiting"
	run_until_idle(again)
	assert again.similar(S(0))["state"] == "ready"


def test_a_cars_folder_it_cant_make_turns_repeat_cars_off(tmp_path, monkeypatch):
	def refuse(path):
		raise PermissionError(13, "Permission denied", str(path))
	monkeypatch.setattr(carservice, "PrintIndex", refuse)
	svc, client, _ = service(tmp_path, passes=1)
	assert not svc.available and "can't be read" in svc.problem
	assert svc.step() == "off" and client.calls == []


def test_a_removed_pass_leaves_its_car_and_comes_back(tmp_path):
	svc, _, _ = printed_service(tmp_path, passes=3)
	fj = svc.tick(S(1), name="blue FJ", query=S(0))
	svc.tick(S(2), car_id=fj.id)
	count = lambda: (svc.repeat_cars()["cars"][0]["passes"], len(svc.car_rows(fj.id)))
	assert count() == (3, 3)
	svc.rt.store.remove(S(2))
	assert count() == (2, 2)
	svc.rt.store.restore(S(2))
	assert count() == (3, 3)


def test_a_cars_search_leaves_its_removed_passes_out(tmp_path):
	e = np.eye(128, dtype=np.float32)
	vectors = {Path(S(0)).name: e[0], Path(S(1)).name: e[1], Path(S(2)).name: 0.95 * e[1] + 0.31 * e[2],
		Path(S(3)).name: 0.8 * e[0] + 0.6 * e[3]}
	svc, _, _ = printed_service(tmp_path, passes=4, vectors=vectors)
	svc.tick(S(1), name="blue FJ", query=S(0))
	first = lambda: svc.similar(S(0))["rows"][0]["snapshot"]
	assert first() == S(2)  # close to the car's other pass
	svc.rt.store.remove(S(1))
	assert first() == S(3)  # only the searched pass is left to search with
