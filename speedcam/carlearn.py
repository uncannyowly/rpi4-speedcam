"""Learning from the answers on the page: which fingerprint differences are the street (light, direction,
lane) rather than the car, and how sure a flag must be.

Everything here is rebuilt from scratch from the current answers, so undoing a wrong tick also
undoes what was learned from it. What it learns is used only when a replay of the confirmed
matches ranks them better than the plain fingerprint does.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

TOP = 10  # a confirmed pass is "found" when another pass of its car is among its first TOP look-alikes
MIN_CARS = 5  # cars with 2+ confirmed passes before learning the street is tried
MIN_GAIN = 0.05  # learned matching must find this much more of them than the plain fingerprint
SHRINK_N0 = 64  # how strongly a few answers are pulled towards "change nothing"
DISTRACTORS = 2000  # unnamed passes mixed into the replay
FLAG_START = 0.65  # measured on 2,312 real passes; see the plan
FLAG_NEIGHBOURS = 2  # a flag needs a named car's pass among a new pass's closest look-alikes
FLAG_PRECISION = 0.8  # flags should be right about four times in five
FLAG_MIN_ANSWERS = 10  # answers before the threshold moves from FLAG_START


def unit(X) -> np.ndarray:
	"""Rows scaled to length 1; zero rows stay zero."""
	X = np.asarray(X)
	if not np.issubdtype(X.dtype, np.floating):
		X = X.astype(np.float64)
	n = np.linalg.norm(X, axis=-1, keepdims=True)
	return np.divide(X, n, out=np.zeros_like(X), where=n > 0)


def fit_street(groups) -> np.ndarray | None:
	"""Within-car whitening: shrinks the directions in which passes of one car differ (light,
	direction, lane), pulled towards no change while there are few answers."""
	parts = [np.asarray(g, np.float64) for g in groups if len(g) >= 2]
	if not parts:
		return None
	D = np.concatenate([g - g.mean(0) for g in parts])
	n = sum(len(g) - 1 for g in parts)
	d = D.shape[1]
	Sw = D.T @ D / n
	a = SHRINK_N0 / (SHRINK_N0 + n)
	Sw = (1 - a) * Sw + a * (np.trace(Sw) / d) * np.eye(d)
	w, V = np.linalg.eigh(Sw)
	return (V / np.sqrt(np.maximum(w, 1e-12))) @ V.T


def apply(T, X) -> np.ndarray:
	"""Fingerprints in the learned street space (unchanged when nothing is learned)."""
	X = np.asarray(X)
	return X if T is None else unit(X @ np.asarray(T, X.dtype))


def best_match(refs, X) -> np.ndarray:
	"""For each row of X, its highest similarity to any row of refs (-inf with no refs)."""
	X, refs = np.asarray(X), np.asarray(refs)
	if len(refs) == 0 or len(X) == 0:
		return np.full(len(X), -np.inf)
	return (X @ refs.T).max(axis=1)


def replay(groups, distractors, learned: bool) -> np.ndarray:
	"""For each confirmed pass (cars with 2+ passes), whether another pass of its car comes up among
	its first TOP look-alikes, competing with the unnamed passes. With learned, each car is tested
	with a street fitted on the other cars only. Other named cars stay out of the pool: passes the
	fit has seen sit differently from new ones and would make the test easier than real use."""
	groups = [np.asarray(g) for g in groups]
	extra = None
	found = []
	for i, g in enumerate(groups):
		if len(g) < 2:
			continue
		if extra is None:
			extra = np.asarray(distractors).reshape(-1, g.shape[1])
		T = fit_street([h for j, h in enumerate(groups) if j != i]) if learned else None
		pool = apply(T, np.concatenate([g, extra]))
		k = len(g)
		S = pool[:k] @ pool.T
		S[np.arange(k), np.arange(k)] = -np.inf  # a pass isn't its own look-alike
		best_same = S[:, :k].max(axis=1)
		found += list((S > best_same[:, None]).sum(axis=1) < TOP)
	return np.array(found, bool)


@dataclass(frozen=True, eq=False)
class Street:
	T: np.ndarray | None  # the learned change, or None for the plain fingerprint
	plain: tuple[int, int]  # replay (found, tested) with the plain fingerprint
	learned: tuple[int, int] | None  # replay with learning, when it was tried


def learn_street(groups, distractors) -> Street:
	"""Learn the street from the confirmed cars, and use it only when the replay finds clearly more
	of them: the passes only learning finds must outnumber the passes only the plain fingerprint
	finds by MIN_GAIN of all tested passes and by twice the chance wobble of that difference."""
	cars = sum(1 for g in groups if len(g) >= 2)
	plain = replay(groups, distractors, False)
	counts = (int(plain.sum()), len(plain))
	if cars < MIN_CARS:
		return Street(None, counts, None)
	learned = replay(groups, distractors, True)
	gained, lost = int((learned & ~plain).sum()), int((plain & ~learned).sum())
	better = gained - lost > 0 and gained - lost >= max(MIN_GAIN * len(plain), 2 * np.sqrt(gained + lost))
	return Street(fit_street(groups) if better else None, counts, (int(learned.sum()), len(learned)))


def tune_threshold(answers, start: float = FLAG_START) -> float:
	"""The lowest score at which flags scoring that or more were right FLAG_PRECISION of the time.
	answers: (score, right) pairs. Until there are enough, start. When no score is good enough,
	just above the highest, so flags stop until answers say otherwise."""
	if len(answers) < FLAG_MIN_ANSWERS:
		return start
	ranked = sorted(((float(s), bool(ok)) for s, ok in answers), key=lambda a: -a[0])
	best, right = None, 0
	for k, (score, ok) in enumerate(ranked, 1):
		right += ok
		if k < len(ranked) and ranked[k][0] == score:
			continue  # ties count together
		if right >= FLAG_PRECISION * k - 1e-9:
			best = score
	return best if best is not None else float(np.nextafter(ranked[0][0], np.inf))


def flag_for(sims, owners, dismissed_best: dict, threshold: float) -> tuple[int, float] | None:
	"""A flag for a new pass: one of its FLAG_NEIGHBOURS closest look-alikes is a named car's pass,
	close enough, and closer than anything answered as not that car."""
	sims = np.asarray(sims)
	if sims.size == 0:
		return None
	for i in np.argsort(-sims, kind="stable")[:FLAG_NEIGHBOURS]:
		c = owners[i]
		if c is not None and sims[i] >= threshold and sims[i] > dismissed_best.get(c, -1.0):
			return c, float(sims[i])
	return None


def progress(street: Street, flag_answers) -> str | None:
	"""One plain line on how matching is doing, or None before any car has two passes."""
	if street.plain[1] == 0:
		return None
	h, n = street.learned if street.T is not None else street.plain
	line = f"Of your confirmed passes, {h} of {n} come up in the first {TOP} look-alikes of their car."
	last = [bool(a) for a in flag_answers][-10:]
	if last:
		line += f" Flags: {sum(last)} of the last {len(last)} were right."
	return line
