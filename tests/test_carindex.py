import sqlite3

import numpy as np
import pytest

from speedcam.carindex import PrintIndex


def vec(seed):
	v = np.random.default_rng(seed).normal(size=128).astype(np.float32)
	return v / np.linalg.norm(v)


def test_prints_survive_a_restart(tmp_path):
	idx = PrintIndex(tmp_path / "prints.sqlite")
	idx.add("a", vec(1))
	idx.add("b", vec(2))
	again = PrintIndex(tmp_path / "prints.sqlite")
	names, m = again.matrix()
	assert names == ["a", "b"] and np.array_equal(m[1], vec(2)) and again.has("a")


def test_adding_again_replaces(tmp_path):
	idx = PrintIndex(tmp_path / "p.sqlite")
	idx.add("a", vec(1))
	idx.add("a", vec(3))
	assert idx.count == 1 and np.array_equal(idx.vectors(["a", "zz"])["a"], vec(3))


def test_flags_round_trip(tmp_path):
	idx = PrintIndex(tmp_path / "p.sqlite")
	idx.set_flag("a", 7, 0.81)
	assert PrintIndex(tmp_path / "p.sqlite").flags() == {"a": (7, pytest.approx(0.81))}
	idx.clear_flag("a")
	assert idx.flags() == {}


def test_a_damaged_row_is_skipped(tmp_path):
	idx = PrintIndex(tmp_path / "p.sqlite")
	idx.add("a", vec(1))
	sqlite3.connect(tmp_path / "p.sqlite").execute("INSERT INTO prints VALUES ('bad', x'00')").connection.commit()
	assert PrintIndex(tmp_path / "p.sqlite").matrix()[0] == ["a"]


def test_names_lists_printed_passes(tmp_path):
	idx = PrintIndex(tmp_path / "p.sqlite")
	idx.add("a", vec(1))
	assert idx.names() == {"a"}
