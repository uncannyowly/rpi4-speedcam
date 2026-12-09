import numpy as np

from speedcam.carlearn import unit
from speedcam.carservice import BACKOFF_S, REFIT_EVERY_S, TRIES
from tests.carfakes import S, printed_service, run_until_idle, service, vec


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
