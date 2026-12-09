import numpy as np
import pytest

from speedcam.carlearn import FLAG_START, MIN_CARS, MIN_GAIN, Street, fit_street, flag_for, learn_street, progress, tune_threshold, unit


def street(seed, cars=8, per=4, light=5.0, spread=0.05, size=0.2, unnamed=75, unnamed_per=4):
	"""Made-up fingerprints: cars differ a little; every pass also slides along one shared 'light'
	direction much more than cars differ, as sun and shade do. The unnamed passes are other cars."""
	rng = np.random.default_rng(seed)
	light_dir = unit(rng.normal(size=(1, 128)))[0]
	def passes(n, centre):
		return unit(centre + spread * rng.normal(size=(n, 128)) + light * rng.normal(size=(n, 1)) * light_dir)
	groups = [passes(per, size * rng.normal(size=128)) for _ in range(cars)]
	return groups, np.concatenate([passes(unnamed_per, size * rng.normal(size=128)) for _ in range(unnamed)])


def nonsense(seed):
	"""Ticks that mean nothing: 40 'cars' of four passes that are each a different car, among 75
	unnamed passes (few unnamed passes make a lucky-looking replay likelier)."""
	singles, others = street(seed, cars=160, per=1, unnamed_per=1)
	rows = np.concatenate(singles)
	return [rows[i:i + 4] for i in range(0, 160, 4)], others


def test_learning_the_street_switches_on_when_it_ranks_better():
	groups, others = street(0)
	s = learn_street(groups, others)
	assert s.T is not None and s.learned[0] / s.learned[1] >= s.plain[0] / s.plain[1] + MIN_GAIN


def test_learning_stays_off_with_too_few_cars():
	groups, others = street(1, cars=MIN_CARS - 1)
	assert learn_street(groups, others).T is None


def test_labels_that_mean_nothing_leave_it_off():
	assert sum(learn_street(*nonsense(seed)).T is not None for seed in range(20)) <= 1


def test_a_street_with_nothing_to_learn_leaves_it_off():
	assert not any(learn_street(*street(seed, light=0.0)).T is not None for seed in range(10))


def test_refits_depend_only_on_the_answers():
	groups, _ = street(4)
	assert np.array_equal(fit_street(groups), fit_street([g.copy() for g in groups]))
	assert not np.allclose(fit_street(groups), fit_street(groups[:-1]))  # an undone car changes the fit


def test_threshold_waits_for_enough_answers():
	assert tune_threshold([(0.9, True)] * 9) == FLAG_START


def test_threshold_is_the_lowest_that_stays_four_in_five_right():
	answers = [(0.9, True), (0.85, True), (0.8, True), (0.75, False), (0.7, True), (0.65, True),
		(0.6, False), (0.55, False), (0.5, True), (0.45, False)]
	assert tune_threshold(answers) == 0.65


def test_threshold_turns_flags_off_when_none_are_right():
	assert tune_threshold([(0.7, False)] * 10) > 0.7


def test_flag_needs_a_close_neighbour_that_is_a_named_car():
	sims, owners = np.array([0.9, 0.8, 0.3]), [None, 7, 7]
	assert flag_for(sims, owners, {}, 0.65) == (7, pytest.approx(0.8))
	assert flag_for(sims, owners, {}, 0.85) is None
	assert flag_for(np.array([0.9, 0.85, 0.8]), [None, None, 7], {}, 0.65) is None  # only third closest
	assert flag_for(sims, owners, {7: 0.82}, 0.65) is None  # closer to a pass Seth said isn't car 7


def test_progress_line():
	line = progress(Street(None, (17, 20), None), [True] * 9 + [False])
	assert line == ("Of your confirmed passes, 17 of 20 come up in the first 10 look-alikes of their car. "
		"Flags: 9 of the last 10 were right.")
	assert progress(Street(None, (0, 0), None), []) is None
