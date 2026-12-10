from datetime import datetime, timedelta

from speedcam.removed import RemovedList, load_removed, purge_removed, valid_snapshot

A = "snaps/2026-12-09/125528_566584_2401.jpg"
B = "snaps/2026-12-09/130014_036359_2407.jpg"


def test_valid_snapshot():
	assert valid_snapshot(A)
	for bad in ("snaps/../config.json", "snaps/2026-12-09/../../x.jpg", "/etc/passwd", "snaps/2026-12-09/a.png",
			"snaps/2026-12-09/..jpg", "snaps/2026-13-09x/a.jpg", 5, None):
		assert not valid_snapshot(bad), bad


def test_add_and_discard_survive_a_restart(tmp_path):
	r = RemovedList(tmp_path)
	r.add(A, datetime(2026, 12, 10, 8))
	r.add(B, datetime(2026, 12, 10, 9))
	r.discard(B)
	again = RemovedList(tmp_path)
	assert again.snapshots() == frozenset({A}) and again.has(A) and not again.has(B)
	assert again.items() == {A: "2026-12-10T08:00:00"}


def test_missing_file_is_empty(tmp_path):
	assert RemovedList(tmp_path).snapshots() == frozenset()
	assert load_removed(tmp_path) == frozenset()
	assert not (tmp_path / "removed.json").exists()


def test_damaged_file_is_set_aside_not_overwritten(tmp_path, capsys):
	damaged = b'{"snaps/2026-12-09/a.jpg": "2026-12'
	(tmp_path / "removed.json").write_bytes(damaged)
	assert load_removed(tmp_path) == frozenset()
	assert "removed.json" in capsys.readouterr().err
	assert (tmp_path / "removed.json").read_bytes() == damaged  # the report process only reads
	r = RemovedList(tmp_path)
	assert r.snapshots() == frozenset()
	aside = list(tmp_path.glob("removed.json.damaged-*"))
	assert len(aside) == 1 and aside[0].read_bytes() == damaged
	r.add(A, datetime(2026, 12, 10, 8))
	assert RemovedList(tmp_path).snapshots() == frozenset({A})
	assert aside[0].read_bytes() == damaged


def test_purge_deletes_old_removed_pictures_only(tmp_path):
	now = datetime(2026, 12, 10, 0, 15)
	old, new = "snaps/2026-11-01/080000_000000_1.jpg", "snaps/2026-12-09/080000_000000_2.jpg"
	for s in (old, new, "snaps/2026-12-09/090000_000000_3.jpg"):  # the last one isn't listed
		p = tmp_path / "removed" / s
		p.parent.mkdir(parents=True, exist_ok=True)
		p.write_bytes(b"jpg")
	kept = tmp_path / "snaps" / "2026-11-01" / "070000_000000_4.jpg"
	kept.parent.mkdir(parents=True)
	kept.write_bytes(b"jpg")
	r = RemovedList(tmp_path)
	r.add(old, now - timedelta(days=31))
	r.add(new, now - timedelta(days=2))
	assert purge_removed(tmp_path, now) == 1
	assert not (tmp_path / "removed" / old).exists() and not (tmp_path / "removed/snaps/2026-11-01").exists()
	assert (tmp_path / "removed" / new).exists() and (tmp_path / "removed/snaps/2026-12-09/090000_000000_3.jpg").exists()
	assert kept.exists()
	assert RemovedList(tmp_path).snapshots() == frozenset({old, new})
