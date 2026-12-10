import csv
import dataclasses
from datetime import date, datetime

import cv2
import pytest
import numpy as np

from speedcam.config import Settings
from speedcam.pipeline import Detection
from speedcam.speed import SpeedResult
from speedcam.store import DetectionStore


NOW = datetime(2026, 12, 3, 13, 0)  # det() logs at 2026-12-03 12:00


def det(second=0, track_id=1, mps=5.0, low=False):
	return Detection(
		time=datetime(2026, 12, 3, 12, 0, second),
		track_id=track_id,
		speed=SpeedResult(mps=mps, direction=1, frames=40, travel_px=700.0, r2=0.999, low_confidence=low),
		label="L→R",
		snapshot=np.full((960, 1280, 3), 80, np.uint8),
		bbox=(500, 400, 80, 60),
	)


def test_add_writes_csv_and_snapshot(tmp_path):
	store = DetectionStore(tmp_path)
	row = store.add(det(), "mph")
	assert row == {
		"time": "2026-12-03T12:00:00",
		"speed": "11.2",
		"unit": "mph",
		"speed_mps": "5.000",
		"direction": "L→R",
		"confidence": "ok",
		"frames": "40",
		"snapshot": "snaps/2026-12-03/120000_000000_1.jpg",
		"speed_min": "11.2",
		"speed_max": "11.2",
		"weather": "",
		"temp": "",
		"temp_unit": "",
		"daypart": "",
		"bbox": "500 400 80 60",
	}
	with open(tmp_path / "detections.csv", newline="", encoding="utf-8") as f:
		rows = list(csv.DictReader(f))
	assert rows == [row]


def test_add_writes_context(tmp_path):
	ctx = {"weather": "rainy", "temp": "55", "temp_unit": "°F", "daypart": "night"}
	row = DetectionStore(tmp_path).add(det(), "mph", ctx)
	assert {k: row[k] for k in ctx} == ctx
	with open(tmp_path / "detections.csv", newline="", encoding="utf-8") as f:
		saved = list(csv.DictReader(f))[0]
	assert {k: saved[k] for k in ctx} == ctx
	img = cv2.imread(str(tmp_path / row["snapshot"]))
	assert img is not None and img.shape == (960, 1280, 3)


def test_low_confidence_marked(tmp_path):
	assert DetectionStore(tmp_path).add(det(low=True), "km/h")["confidence"] == "low"


def test_recent_newest_first_and_survives_restart(tmp_path):
	store = DetectionStore(tmp_path)
	rows = [{**store.add(det(second=s, track_id=s), "mph"), "confident": True} for s in range(3)]  # as the page gets them
	assert store.recent() == rows[::-1]
	assert DetectionStore(tmp_path).recent() == rows[::-1]
	assert DetectionStore(tmp_path).recent(2) == rows[::-1][:2]


def test_prune_by_age(tmp_path):
	from datetime import timedelta
	from speedcam.store import prune_snapshots
	mph = 1 / 2.2369363
	now = datetime(2026, 12, 3, 13, 0)

	def at(t, speed, track_id, low=False):
		d = det(track_id=track_id, mps=speed * mph, low=low)
		return Detection(t, d.track_id, d.speed, d.label, d.snapshot, d.bbox)

	store = DetectionStore(tmp_path)
	old = now - timedelta(days=40)
	rows = [
		store.add(at(old, 11, 1), "mph"),  # slow, 40 days: goes
		store.add(at(old + timedelta(minutes=1), 30, 2), "mph"),  # speeder, 40 days: stays
		store.add(at(old + timedelta(minutes=2), 40, 3, low=True), "mph"),  # wobbly reading: not a speeder, goes
		store.add(at(now - timedelta(days=400), 30, 4), "mph"),  # speeder past a year: goes
		store.add(at(now - timedelta(days=1), 11, 5), "mph"),  # yesterday: stays
	]
	assert prune_snapshots(tmp_path, Settings(), now) == 3
	left = sorted(p.relative_to(tmp_path).as_posix() for p in (tmp_path / "snaps").rglob("*.jpg"))
	assert left == sorted([rows[1]["snapshot"], rows[4]["snapshot"]])
	assert not (tmp_path / rows[3]["snapshot"]).parent.exists()  # its emptied day folder is gone
	with open(tmp_path / "detections.csv", newline="", encoding="utf-8") as f:
		assert len(list(csv.DictReader(f))) == 5  # the log itself is kept forever
	assert prune_snapshots(tmp_path, Settings(), now) == 0


def test_clear_list_keeps_every_pass(tmp_path):
	# "Clear" empties the recent-passes list only: the log, snapshots and report keep everything
	store = DetectionStore(tmp_path)
	rows = [store.add(det(second=s, track_id=s), "mph") for s in range(3)]
	assert store.clear_list(now=datetime(2026, 12, 3, 12, 0, 30)) == 3
	assert store.recent() == []
	with open(tmp_path / "detections.csv", newline="", encoding="utf-8") as f:
		assert len(list(csv.DictReader(f))) == 3
	assert all((tmp_path / r["snapshot"]).exists() for r in rows)
	assert store.summary(now=NOW)["count"] == 3
	assert DetectionStore(tmp_path).recent() == []  # still cleared after a restart
	row = {**store.add(det(second=40, track_id=9), "mph"), "confident": True}  # passes after the clear show up again
	assert store.recent() == [row]
	assert DetectionStore(tmp_path).recent() == [row]
	assert not hasattr(store, "clear")  # nothing in the app can delete the log any more


def test_summary_averages_confident_passes(tmp_path):
	store = DetectionStore(tmp_path)
	stats = lambda: {k: store.summary(now=NOW)[k] for k in ("count", "avg_mps", "min_mps", "max_mps")}
	assert stats() == {"count": 0, "avg_mps": None, "min_mps": None, "max_mps": None}
	store.add(det(second=0, track_id=0, mps=5.0), "mph")
	store.add(det(second=1, track_id=1, mps=7.0), "mph")
	store.add(det(second=2, track_id=2, mps=20.0, low=True), "mph")  # wobbly reading, left out
	assert stats() == {"count": 2, "avg_mps": 6.0, "min_mps": 5.0, "max_mps": 7.0}
	assert DetectionStore(tmp_path).summary(now=NOW)["avg_mps"] == 6.0  # survives restart


def test_summary_min_and_top_are_the_slowest_and_fastest_cars(tmp_path):
	# MIN and TOP are whole cars (each pass's average): a glitchy half second inside a pass
	# (two cars tracked as one read 0 mph, or 53 mph, for a moment) must not reach the signs
	store = DetectionStore(tmp_path)
	for s, (mps, lo, hi) in enumerate([(5.0, 0.0, 23.7), (8.0, 7.5, 9.5)]):
		d = det(second=s, track_id=s)
		store.add(Detection(d.time, d.track_id, SpeedResult(mps, 1, 40, 700.0, 0.99, False, min_mps=lo, max_mps=hi), d.label, d.snapshot, d.bbox), "mph")
	s = store.summary(now=NOW)
	assert s["min_mps"] == pytest.approx(5.0) and s["max_mps"] == pytest.approx(8.0)
	again = DetectionStore(tmp_path).summary(now=NOW)  # rebuilt from the CSV
	assert again["min_mps"] == pytest.approx(5.0, abs=0.01) and again["max_mps"] == pytest.approx(8.0, abs=0.03)


def test_summary_leaves_out_a_pass_seen_for_only_a_moment(tmp_path):
	# before the tracker joined split cars, half of one was logged "ok" over 7 frames at 47 mph
	store = DetectionStore(tmp_path)
	store.add(det(second=0, track_id=0, mps=5.0), "mph")
	store.add(det(second=1, track_id=1, mps=21.0), "mph")
	with open(tmp_path / "detections.csv", newline="", encoding="utf-8") as f:
		rows = list(csv.DictReader(f))
	rows[1]["frames"] = "7"
	with open(tmp_path / "detections.csv", "w", newline="", encoding="utf-8") as f:
		w = csv.DictWriter(f, fieldnames=list(rows[0]))
		w.writeheader()
		w.writerows(rows)
	s = DetectionStore(tmp_path).summary(now=NOW)
	assert (s["count"], s["max_mps"], s["today_vehicles"]) == (1, 5.0, 2)  # still a vehicle, not a speed


def test_row_has_min_and_peak(tmp_path):
	d = det()
	d = Detection(d.time, d.track_id, SpeedResult(5.0, 1, 40, 700.0, 0.99, False, min_mps=4.0, max_mps=6.0), d.label, d.snapshot, d.bbox)
	row = DetectionStore(tmp_path).add(d, "mph")
	assert (row["speed"], row["speed_min"], row["speed_max"]) == ("11.2", "8.9", "13.4")


def test_old_csv_header_upgraded(tmp_path):
	# logs written before min/peak existed gain the new columns instead of breaking
	old = "time,speed,unit,speed_mps,direction,confidence,frames,snapshot\n2026-12-03T10:00:00,11.2,mph,5.000,L→R,ok,40,snaps/x.jpg\n"
	(tmp_path / "detections.csv").write_text(old, encoding="utf-8")
	store = DetectionStore(tmp_path)
	store.add(det(second=5, track_id=5), "mph")
	with open(tmp_path / "detections.csv", newline="", encoding="utf-8") as f:
		rows = list(csv.DictReader(f))
	assert len(rows) == 2
	assert rows[0]["speed"] == "11.2" and rows[0]["speed_min"] == ""
	assert rows[1]["speed_max"] == "11.2"
	assert store.summary(now=NOW)["count"] == 2


def test_ten_column_log_gains_context_columns(tmp_path):
	header = "time,speed,unit,speed_mps,direction,confidence,frames,snapshot,speed_min,speed_max\n"
	old = header + "2026-12-03T10:00:00,11.2,mph,5.000,L→R,ok,40,snaps/x.jpg,10.9,11.6\n"
	(tmp_path / "detections.csv").write_text(old, encoding="utf-8")
	DetectionStore(tmp_path).add(det(second=5, track_id=5), "mph")
	with open(tmp_path / "detections.csv", newline="", encoding="utf-8") as f:
		reader = csv.DictReader(f)
		rows = list(reader)
	assert reader.fieldnames[-5:] == ["weather", "temp", "temp_unit", "daypart", "bbox"]
	assert rows[0]["speed_max"] == "11.6" and rows[0]["bbox"] == "" and rows[0]["weather"] == ""
	assert rows[1]["bbox"] == "500 400 80 60"


def test_vehicles_since_boot(tmp_path):
	boot = datetime(2026, 12, 3, 12, 0, 1)
	store = DetectionStore(tmp_path, boot_time=boot)
	store.add(det(second=0, track_id=0), "mph")  # logged before this boot
	store.add(det(second=5, track_id=5), "mph")
	store.add(det(second=9, track_id=9, low=True), "mph")  # wobbly speed, still a vehicle
	s = store.summary(now=NOW)
	assert s["since_boot"] == 2
	assert s["boot_time"] == "2026-12-03T12:00:01"
	assert DetectionStore(tmp_path, boot_time=boot).summary(now=NOW)["since_boot"] == 2  # app restart, same boot


def test_system_boot_time_reads_proc_stat(tmp_path):
	from speedcam.store import system_boot_time
	stat = tmp_path / "stat"
	stat.write_text("cpu  1 2 3\nbtime 1764800000\nprocesses 42\n")
	assert system_boot_time(stat) == datetime.fromtimestamp(1764800000)


def test_vehicles_per_hour_since_boot(tmp_path):
	boot = datetime(2026, 12, 3, 12, 0, 0)
	store = DetectionStore(tmp_path, boot_time=boot)
	for s in range(6):
		store.add(det(second=10 + s, track_id=s), "mph")
	assert store.summary(now=datetime(2026, 12, 3, 14, 0, 0))["per_hour"] == 3.0  # 6 in 2 hours
	assert store.summary(now=datetime(2026, 12, 3, 12, 5, 0))["per_hour"] is None  # too soon to say


def test_summary_is_today_only(tmp_path):
	store = DetectionStore(tmp_path)
	store.add(det(second=0, track_id=0, mps=5.0), "mph")
	s = store.summary(now=datetime(2026, 12, 4, 9, 0))
	assert s["count"] == 0 and s["avg_mps"] is None and s["today_vehicles"] == 0


def test_floor_excludes_slow_movers(tmp_path):
	boot = datetime(2026, 12, 3, 11, 0)
	store = DetectionStore(tmp_path, boot_time=boot)
	store.add(det(second=0, track_id=0, mps=1.0), "mph")  # 2.2 mph: someone walking
	store.add(det(second=1, track_id=1, mps=5.0), "mph")
	s = store.summary(now=NOW)
	assert s["count"] == 1 and s["min_mps"] == 5.0 and s["since_boot"] == 1 and s["today_vehicles"] == 1
	again = DetectionStore(tmp_path, boot_time=boot).summary(now=NOW)  # rebuilt from the CSV
	assert again["since_boot"] == 1 and again["count"] == 1


def test_today_over_pct(tmp_path):
	store = DetectionStore(tmp_path)
	store.add(det(second=0, track_id=0, mps=5.0), "mph")  # 11 mph
	store.add(det(second=1, track_id=1, mps=12.0), "mph")  # 27 mph, over 25
	s = store.summary(now=NOW)
	assert s["today_speeders"] == 1 and s["today_over_pct"] == 50.0
	assert DetectionStore(tmp_path).summary(now=NOW)["today_over_pct"] == 50.0


def test_set_rules_moves_the_limit(tmp_path):
	store = DetectionStore(tmp_path)
	store.add(det(second=1, track_id=1, mps=12.0), "mph")  # 27 mph
	store.set_rules(Settings(speed_limit_mps=13.4112))  # 30 mph limit
	assert store.summary(now=NOW)["today_speeders"] == 0


def test_today_over_pct_is_not_pre_rounded(tmp_path):
	# the page rounds once (Math.round); a value pre-rounded to 45.5 would show 46%
	import math
	store = DetectionStore(tmp_path)
	for i in range(11):
		store.add(det(second=i, track_id=i, mps=12.0 if i < 5 else 5.0), "mph")  # 5 of 11 over 25 mph
	assert math.floor(store.summary(now=NOW)["today_over_pct"] + 0.5) == 45


def test_bom_header_is_read_not_rewritten(tmp_path):
	# a spreadsheet "save" adds a byte-order mark; that must not blank every timestamp
	DetectionStore(tmp_path).add(det(), "mph")
	path = tmp_path / "detections.csv"
	path.write_text("﻿" + path.read_text(encoding="utf-8"), encoding="utf-8")
	again = DetectionStore(tmp_path)
	assert again.recent()[0]["time"] == "2026-12-03T12:00:00"
	assert "2026-12-03T12:00:00" in path.read_text(encoding="utf-8-sig")


def test_unknown_header_refuses_and_keeps_the_file(tmp_path):
	from speedcam.store import COLUMNS
	path = tmp_path / "detections.csv"
	content = ",".join(COLUMNS + ["note"]) + "\n2026-12-03T12:00:00,11.2,mph,5.000,L→R,ok,40,snaps/x.jpg,,,,,,,,hello\n"
	path.write_text(content, encoding="utf-8")
	with pytest.raises(ValueError, match="columns this version doesn't know"):
		DetectionStore(tmp_path)
	assert path.read_text(encoding="utf-8") == content


def test_older_header_upgrade_keeps_a_backup(tmp_path):
	old = "time,speed,unit,speed_mps,direction,confidence,frames,snapshot,speed_min,speed_max\n2026-12-03T10:00:00,11.2,mph,5.000,L→R,ok,40,snaps/x.jpg,10.9,11.6\n"
	(tmp_path / "detections.csv").write_text(old, encoding="utf-8")
	DetectionStore(tmp_path)
	backups = list(tmp_path.glob("detections.csv.bak-*"))
	assert len(backups) == 1 and backups[0].read_text(encoding="utf-8") == old


def big_log(path, n=20000):
	"""n passes, 3 minutes apart (about 6 weeks), written straight to the CSV."""
	from datetime import timedelta
	from speedcam.store import COLUMNS
	t0 = datetime(2026, 10, 1)
	with open(path / "detections.csv", "w", newline="", encoding="utf-8") as f:
		w = csv.writer(f)
		w.writerow(COLUMNS)
		for i in range(n):
			t = (t0 + timedelta(minutes=3 * i)).isoformat()
			w.writerow([t, "26.1", "mph", "11.668", "R→L", "ok", "30", f"snaps/x/{i}.jpg", "25.6", "26.6",
				"clear-night", "57", "°F", "night", "676 444 100 76"])


def test_store_startup_memory_stays_small(tmp_path):
	# a year of passes is ~330k rows; startup must not hold them all in memory
	import tracemalloc
	big_log(tmp_path)
	tracemalloc.start()
	store = DetectionStore(tmp_path, boot_time=datetime(2030, 1, 1))
	peak = tracemalloc.get_traced_memory()[1]
	tracemalloc.stop()
	assert peak < 6 * 1024 * 1024, f"peak {peak / 1e6:.1f} MB"
	assert len(store.recent(200)) == 200
	assert store.summary(now=datetime(2026, 11, 11, 23, 0))["count"] == 320  # the last day (00:00 to 15:57) still counts


def test_prune_survives_a_torn_multibyte_tail(tmp_path):
	from speedcam.store import prune_snapshots
	DetectionStore(tmp_path).add(det(), "mph")
	with open(tmp_path / "detections.csv", "ab") as f:
		f.write("2026-12-03T12:00:05,11.2,mph,5.000,L→R".encode()[:-2])  # the camera was mid-write inside "→"
	assert prune_snapshots(tmp_path, Settings(), datetime(2026, 12, 4)) == 0


def test_signs_and_rows_use_the_correction_and_follow_changes(tmp_path):
	store = DetectionStore(tmp_path)
	row = store.add(det(second=0, track_id=0, mps=29 / 2.2369362920544), "mph")  # 29 mph L→R
	assert store.summary(now=NOW)["today_speeders"] == 1  # over the posted 25
	store.set_corrections({"L→R": 0.85})
	s = store.summary(now=NOW)
	assert s["max_mps"] == pytest.approx(29 * 0.85 / 2.2369362920544, abs=0.001) and s["today_speeders"] == 0
	assert store.recent(1)[0]["speed"] == "24.6" and store.find(row["snapshot"])["speed"] == "24.6"
	assert store.shown(row)["speed"] == "24.6"
	assert row["speed"] == "29.0"  # add() returns what was logged
	store.set_corrections({"R→L": 0.5})  # the other lane's correction leaves this pass alone
	assert store.recent(1)[0]["speed"] == "29.0"
	assert store.summary(now=NOW)["today_speeders"] == 1


def test_since_boot_count_uses_the_correction(tmp_path):
	boot = datetime(2026, 12, 3, 11, 0)
	store = DetectionStore(tmp_path, boot_time=boot)
	store.add(det(second=0, track_id=0, mps=2.4), "mph")  # 5.4 mph: just over the 5 mph floor
	assert store.summary(now=NOW)["since_boot"] == 1
	store.set_corrections({"L→R": 0.9})  # 4.8 mph: a walker
	assert store.summary(now=NOW)["since_boot"] == 0
	assert DetectionStore(tmp_path, boot_time=boot).summary(now=NOW)["since_boot"] == 1  # a fresh store starts uncorrected


def test_retention_never_deletes_more_because_of_a_correction(tmp_path):
	# a check can be switched off again, but a deleted picture can't come back: a pass is kept
	# as a speeder's if either its raw or its corrected speed is over the 25 limit
	from datetime import timedelta
	from speedcam.store import prune_snapshots
	now = datetime(2026, 12, 3, 13, 0)
	store = DetectionStore(tmp_path)
	rows = []
	for i, mph in enumerate((27, 24)):  # both L→R, 40 days old (past keep_days 30)
		d = det(track_id=i, mps=mph / 2.2369363)
		rows.append(store.add(Detection(now - timedelta(days=40, minutes=i), d.track_id, d.speed, d.label, d.snapshot, d.bbox), "mph"))
	assert prune_snapshots(tmp_path, Settings(), now, factors={"L→R": 1.15}) == 0  # 24 corrects to 28: a speeder
	assert prune_snapshots(tmp_path, Settings(), now, factors={"L→R": 0.9}) == 1  # 27 corrects to 24 but stays
	assert (tmp_path / rows[0]["snapshot"]).exists() and not (tmp_path / rows[1]["snapshot"]).exists()


def test_day_rows_reads_one_day(tmp_path):
	from dataclasses import replace
	store = DetectionStore(tmp_path)
	store.add(det(second=1), "mph")
	store.add(replace(det(second=2, track_id=2), time=datetime(2026, 12, 4, 7, 30, 2)), "mph")
	store.add(det(second=3, track_id=3), "mph")
	with open(store.csv_path, "a", encoding="utf-8") as f:
		f.write("2026-12-03T12:00:04,11.2,mph")  # the camera mid-write
	rows = store.day_rows(date(2026, 12, 3))
	assert [r["time"] for r in rows] == ["2026-12-03T12:00:01", "2026-12-03T12:00:03"]
	assert [r["time"] for r in store.day_rows(date(2026, 12, 4))] == ["2026-12-04T07:30:02"]
	assert store.day_rows(date(2026, 12, 5)) == []


def test_find_falls_back_to_the_log(tmp_path, monkeypatch):
	import speedcam.store as store_mod
	monkeypatch.setattr(store_mod, "RECENT_MAX", 2)
	store = DetectionStore(tmp_path)
	store.set_corrections({"L→R": 0.5})
	first = store.add(det(second=1, mps=10.0), "mph")
	store.add(det(second=2, track_id=2), "mph")
	store.add(det(second=3, track_id=3), "mph")
	assert first["snapshot"] not in [r["snapshot"] for r in store.recent(10)]
	found = store.find(first["snapshot"])
	assert found is not None and float(found["speed_mps"]) == 5.0  # corrected like the page's rows
	assert store.find("snaps/2026-12-03/nope.jpg") is None
	assert store.find("snaps/not-a-day/x.jpg") is None


class _ReadSpy:
	"""Counts the bytes a file hands out, however it is read."""
	def __init__(self, f, counter):
		self._f, self._n = f, counter
	def __enter__(self):
		return self
	def __exit__(self, *a):
		self._f.close()
	def __iter__(self):
		for line in self._f:
			self._n[0] += len(line)
			yield line
	def read(self, *a):
		data = self._f.read(*a)
		self._n[0] += len(data)
		return data
	def readline(self, *a):
		data = self._f.readline(*a)
		self._n[0] += len(data)
		return data
	def __getattr__(self, name):
		return getattr(self._f, name)


def test_day_rows_reads_only_that_day_once_indexed(tmp_path, monkeypatch):
	"""The log is kept forever; a gallery click must not re-read all of it inside the camera process."""
	import builtins
	import speedcam.store as store_mod
	from speedcam.store import COLUMNS
	line = ",".join(DetectionStore(tmp_path / "template").add(det(), "mph").values())
	(tmp_path / "data").mkdir()
	with open(tmp_path / "data" / "detections.csv", "w", encoding="utf-8") as f:
		f.write(",".join(COLUMNS) + "\r\n")
		for i in range(5000):  # a long history before the day asked for
			f.write("2026-11-01" + line[10:] + "\r\n")
	store = DetectionStore(tmp_path / "data")
	store.add(det(), "mph")
	store.add(det(second=5, track_id=5), "mph")
	store.day_rows(date(2026, 12, 3))  # the first call indexes the log once
	counter = [0]
	real_open = builtins.open
	def spy_open(path, *a, **kw):
		f = real_open(path, *a, **kw)
		return _ReadSpy(f, counter) if str(path) == str(store.csv_path) else f
	monkeypatch.setattr(store_mod, "open", spy_open, raising=False)
	rows = store.day_rows(date(2026, 12, 3))
	assert [r["time"] for r in rows] == ["2026-12-03T12:00:00", "2026-12-03T12:00:05"]
	assert counter[0] < 20_000, counter[0]  # the whole log is ~1 MB
	store.add(det(second=9, track_id=9), "mph")  # appended after the index was built
	assert [r["time"][11:] for r in store.day_rows(date(2026, 12, 3))] == ["12:00:00", "12:00:05", "12:00:09"]


def test_day_rows_skips_a_line_still_being_written(tmp_path):
	store = DetectionStore(tmp_path)
	row = store.add(det(), "mph")
	whole = ",".join(row.values())
	with open(store.csv_path, "a", encoding="utf-8") as f:
		f.write(whole.replace("12:00:00", "12:00:07")[:-2])  # every field there, the last one cut short, no line end
	assert [r["time"] for r in store.day_rows(date(2026, 12, 3))] == ["2026-12-03T12:00:00"]
	with open(store.csv_path, "a", encoding="utf-8") as f:
		f.write(whole[-2:] + "\r\n")  # the camera finishes the line
	assert [r["time"] for r in store.day_rows(date(2026, 12, 3))][-1] == "2026-12-03T12:00:07"


def test_day_rows_follows_a_replaced_log(tmp_path):
	store = DetectionStore(tmp_path)
	store.add(det(), "mph")
	store.add(det(second=1, track_id=2), "mph")
	assert len(store.day_rows(date(2026, 12, 3))) == 2
	lines = store.csv_path.read_text(encoding="utf-8").splitlines(True)
	store.csv_path.write_text("".join(lines[:2]), encoding="utf-8")  # a restore from a shorter backup
	assert len(store.day_rows(date(2026, 12, 3))) == 1


def test_recent_can_leave_out_low_confidence(tmp_path):
	store = DetectionStore(tmp_path)
	d = det(second=3)
	short = Detection(d.time, d.track_id, dataclasses.replace(d.speed, frames=7), d.label, d.snapshot, d.bbox)  # seen for a moment
	rows = [store.add(x, "mph") for x in (det(second=1, low=True), det(second=2), short)]
	assert [r["confident"] for r in store.recent(10)] == [False, True, False]  # newest first; the report's rule
	assert [r["time"] for r in store.recent(10, confident_only=True)] == [rows[1]["time"]]
	assert len(store.recent(1, confident_only=True)) == 1  # n counts the passes kept, not the ones looked at


# ---------- removing a pass ----------

from speedcam.removed import PassNotFound, RemoveConflict  # noqa: E402

BOOT = datetime(2026, 12, 3, 6, 0)
DAY = date(2026, 12, 3)


def three(tmp_path):
	store = DetectionStore(tmp_path, boot_time=BOOT)
	rows = [store.add(det(second=s, track_id=s, mps=5.0 + s), "mph") for s in range(3)]
	return store, [r["snapshot"] for r in rows]


def seen(store):
	"""Everywhere a pass shows: the list, the day's rows, find(), today's signs, since boot."""
	s = store.summary(now=NOW)
	return ([r["snapshot"] for r in store.recent()], [r["snapshot"] for r in store.day_rows(DAY)],
		s["today_vehicles"], s["count"], s["since_boot"])


def test_remove_hides_a_pass_everywhere(tmp_path):
	store, snaps = three(tmp_path)
	row = store.remove(snaps[1], now=NOW)
	assert row["snapshot"] == snaps[1]
	assert seen(store) == ([snaps[2], snaps[0]], [snaps[0], snaps[2]], 2, 2, 2)
	assert store.find(snaps[1]) is None and store.is_removed(snaps[1])
	assert summary_max(store) == 7.0  # today's TOP sign is the fastest pass left
	assert (tmp_path / "removed" / snaps[1]).is_file() and not (tmp_path / snaps[1]).exists()


def summary_max(store):
	return store.summary(now=NOW)["max_mps"]


def test_restore_brings_it_back(tmp_path):
	store, snaps = three(tmp_path)
	before = seen(store)
	store.remove(snaps[1], now=NOW)
	assert store.restore(snaps[1])["snapshot"] == snaps[1]
	assert seen(store) == before and store.find(snaps[1]) is not None and not store.is_removed(snaps[1])
	assert (tmp_path / snaps[1]).is_file() and not (tmp_path / "removed" / snaps[1]).exists()


def test_removal_survives_a_restart(tmp_path):
	store, snaps = three(tmp_path)
	store.remove(snaps[2], now=NOW)
	again = DetectionStore(tmp_path, boot_time=BOOT)
	assert seen(again) == ([snaps[1], snaps[0]], [snaps[0], snaps[1]], 2, 2, 2)
	assert summary_max(again) == 6.0


def test_remove_twice_and_restore_unremoved_conflict(tmp_path):
	store, snaps = three(tmp_path)
	store.remove(snaps[0], now=NOW)
	with pytest.raises(RemoveConflict, match="That pass is already removed."):
		store.remove(snaps[0], now=NOW)
	with pytest.raises(RemoveConflict, match="That pass isn't removed."):
		store.restore(snaps[1])


def test_remove_refuses_unknown_and_unsafe_names(tmp_path):
	store, snaps = three(tmp_path)
	(tmp_path / "config.json").write_text("{}")
	(tmp_path / snaps[2]).unlink()  # a logged pass whose picture is gone
	for bad in ("snaps/../config.json", "snaps/2026-12-03/235959_000000_9.jpg", snaps[2], 7):
		with pytest.raises(PassNotFound, match="That pass isn't in the gallery."):
			store.remove(bad, now=NOW)
	assert store.removed.snapshots() == frozenset() and not (tmp_path / "removed").exists()
	assert (tmp_path / "config.json").exists()


def test_listed_but_not_moved_stays_hidden_and_restores(tmp_path):
	store, snaps = three(tmp_path)
	store.removed.add(snaps[0], NOW)  # a crash between listing it and moving its picture
	assert snaps[0] not in [r["snapshot"] for r in store.day_rows(DAY)]
	store.restore(snaps[0])
	assert (tmp_path / snaps[0]).is_file() and snaps[0] in [r["snapshot"] for r in store.day_rows(DAY)]


def test_restore_after_purge_says_deleted_for_good(tmp_path):
	store, snaps = three(tmp_path)
	store.remove(snaps[0], now=NOW)
	(tmp_path / "removed" / snaps[0]).unlink()
	with pytest.raises(PassNotFound, match="That picture was deleted for good."):
		store.restore(snaps[0])
	assert store.is_removed(snaps[0])
