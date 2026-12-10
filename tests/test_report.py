import csv
from datetime import date, datetime

import pytest

from speedcam.config import Settings
from speedcam.report import Pass, build_report, day_figures, read_passes, resolve_range
from speedcam.store import COLUMNS

MPH = 1 / 2.2369363


def p(hh, mm, mph, weather="sunny", part="day", confident=True, direction="L→R", day=1):
	mps = mph * MPH
	return Pass(datetime(2026, 12, day, hh, mm), mps, mps, mps, direction, confident, weather, 60.0, "°F", part,
		f"snaps/2026-12-0{day}/{hh:02d}{mm:02d}00_000000_1.jpg", (500, 400, 80, 60))


def fixture():
	"""Tuesday 2026-12-01."""
	return [
		p(7, 0, 3),
		p(8, 10, 20), p(8, 40, 24), p(9, 0, 25.3), p(17, 10, 25.6), p(17, 20, 30, direction="R→L"),
		p(23, 0, 36, weather="rainy", part="night"),
		p(12, 0, 40, weather="", confident=False),
	]


def counts(b):
	return (b.vehicles, b.confident, b.speeders)


def test_report_numbers():
	rep = build_report(fixture(), Settings(), date(2026, 11, 30), date(2026, 12, 2))
	assert counts(rep.total) == (7, 6, 2)  # Speeders are over 28 (25 + 3 mph buffer): 30 and 36
	assert rep.total.pct == pytest.approx(100 * 2 / 6)
	assert (rep.left_out_slow, rep.low_confidence, rep.excessive) == (1, 1, 1)
	assert rep.under_pct == pytest.approx(100 * 4 / 6)  # under 30 (limit + 5): 20, 24, 25.3, 25.6; a 30 is not under
	assert rep.total.avg_mps / MPH == pytest.approx(26.82, abs=0.01)
	assert rep.top.mps == pytest.approx(36 * MPH)
	assert [round(x.mps / MPH, 1) for x in rep.worst] == [36, 30, 25.6, 25.3, 24, 20]
	assert counts(rep.by_hour[17]) == (2, 2, 1)  # 25.6 is over the limit but inside the buffer
	assert counts(rep.by_hour[12]) == (1, 0, 0)
	assert counts(rep.by_hour[7]) == (0, 0, 0)  # the 3 mph walker counts for nothing
	assert rep.weekend.confident == 0 and rep.weekend.pct is None
	assert counts(rep.by_weather["rain"]) == (1, 1, 1)
	assert list(rep.by_weather) == ["clear", "cloudy", "rain", "fog", "snow/ice", "unknown"]
	assert rep.by_daypart["night"].speeders == 1
	assert list(rep.by_daypart)[:4] == ["dawn", "day", "dusk", "night"]
	assert counts(rep.by_direction["R→L"]) == (1, 1, 1)
	assert [d for d, _ in rep.by_day] == [date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)]
	assert rep.by_day[1][1].vehicles == 7 and rep.by_day[0][1].vehicles == 0



def test_day_figures_per_day():
	passes = fixture() + [p(9, 0, 33, day=2)]
	figs = day_figures(passes, Settings(), date(2026, 11, 30), date(2026, 12, 2))
	assert sorted(figs) == [date(2026, 12, 1), date(2026, 12, 2)]  # Nov 30 had no vehicles
	d = figs[date(2026, 12, 1)]
	assert counts(d.bucket) == (7, 6, 2)
	assert (round(d.top.mps / MPH), d.top.time.hour) == (36, 23)
	assert (round(d.slowest.mps / MPH), d.slowest.time.hour) == (20, 8)  # the 3 is under the floor, the 40 low confidence
	assert d.photo is d.top and d.top_dark is False
	assert list(day_figures(passes, Settings(), date(2026, 12, 2), date(2026, 12, 2))) == [date(2026, 12, 2)]


def test_day_photo_is_the_fastest_speeder_that_can_be_seen():
	night = {"snaps/2026-12-01/230000_000000_1.jpg"}  # the 36

	def one_day(passes):
		return day_figures(passes, Settings(), date(2026, 12, 1), date(2026, 12, 1), lambda q: q.snapshot in night)[date(2026, 12, 1)]

	d = one_day(fixture())
	assert d.top_dark is True and round(d.photo.mps / MPH) == 30 and round(d.top.mps / MPH) == 36
	night.add("snaps/2026-12-01/172000_000000_1.jpg")  # the 30 too; the 25.6 can be seen, but it stayed under the line
	d = one_day(fixture())
	assert d.photo is None and d.top_dark is True
	calm = one_day([p(9, 0, 22), p(10, 0, 25)])
	assert calm.photo is None and calm.top_dark is False


def test_day_photo_asks_about_as_few_pictures_as_it_can():
	asked = []
	day_figures(fixture(), Settings(), date(2026, 12, 1), date(2026, 12, 1), lambda q: asked.append(round(q.mps / MPH)) or False)
	assert asked == [36]


def test_day_with_no_confident_reading():
	d = day_figures([p(12, 0, 40, confident=False)], Settings(), date(2026, 12, 1), date(2026, 12, 1))[date(2026, 12, 1)]
	assert counts(d.bucket) == (1, 0, 0) and (d.top, d.slowest, d.photo, d.top_dark) == (None, None, None, False)

def test_empty_report():
	rep = build_report([], Settings(), date(2026, 11, 27), date(2026, 12, 3))
	assert counts(rep.total) == (0, 0, 0)
	assert rep.total.pct is None and rep.total.avg_mps is None
	assert rep.under_pct is None and rep.top is None and rep.worst == [] and rep.worst_dark == 0
	assert len(rep.by_hour) == 24 and all(counts(b) == (0, 0, 0) for b in rep.by_hour)
	assert len(rep.by_day) == 7


def write_csv(path, rows, tail=""):
	with open(path, "w", newline="", encoding="utf-8") as f:
		w = csv.DictWriter(f, fieldnames=COLUMNS)
		w.writeheader()
		for r in rows:
			w.writerow(r)
		f.write(tail)


def row(t, mph=30.0, confidence="ok", bbox="500 400 80 60", temp="58"):
	mps = mph * MPH
	return {"time": t, "speed": f"{mph:.1f}", "unit": "mph", "speed_mps": f"{mps:.3f}", "direction": "L→R",
		"confidence": confidence, "frames": "30", "snapshot": "snaps/x.jpg", "speed_min": f"{mph - 1:.1f}",
		"speed_max": f"{mph + 1:.1f}", "weather": "sunny", "temp": temp, "temp_unit": "°F" if temp else "",
		"daypart": "day", "bbox": bbox}


def test_read_passes_skips_damaged_lines(tmp_path):
	path = tmp_path / "detections.csv"
	write_csv(path, [row("2026-12-01T10:00:00"), {"time": "nonsense"}, row("2026-12-01T11:00:00", bbox="", temp="")],
		tail="2026-12-01T12:00:00,30.0,mp")  # the camera was mid-append
	got = read_passes(path, datetime(2026, 12, 1), datetime(2026, 12, 2))
	assert [x.time.hour for x in got] == [10, 11]
	assert got[0].bbox == (500, 400, 80, 60) and got[1].bbox is None
	assert got[0].temp == 58.0 and got[1].temp is None
	assert got[0].min_mps == pytest.approx(29 * MPH, abs=0.01) and got[0].max_mps == pytest.approx(31 * MPH, abs=0.01)
	assert read_passes(tmp_path / "missing.csv", datetime(2026, 12, 1), datetime(2026, 12, 2)) == []


def test_a_pass_seen_for_only_a_moment_is_low_confidence(tmp_path):
	# half of a car split by the tree trunk, logged "ok" over 7 frames before the tracker fix
	path = tmp_path / "detections.csv"
	write_csv(path, [row("2026-12-01T09:00:00", mph=30.0), dict(row("2026-12-01T10:00:00", mph=47.0), frames="7")])
	got = read_passes(path, datetime(2026, 12, 1), datetime(2026, 12, 2))
	assert [p.confident for p in got] == [True, False]


def test_read_passes_applies_the_correction(tmp_path):
	path = tmp_path / "detections.csv"
	write_csv(path, [row("2026-12-01T09:00:00", mph=29.0)])  # direction L→R
	p, = read_passes(path, datetime(2026, 12, 1), datetime(2026, 12, 2), factors={"L→R": 0.9})
	assert p.mps == pytest.approx(29 * 0.9 * MPH, abs=1e-3) and p.max_mps == pytest.approx(30 * 0.9 * MPH, abs=1e-3)
	assert p.min_mps == pytest.approx(28 * 0.9 * MPH, abs=1e-3) and p.factor == 0.9
	rep = build_report([p], Settings(), date(2026, 12, 1), date(2026, 12, 1))
	assert rep.total.speeders == 0  # 26 mph is no longer over 28
	raw, = read_passes(path, datetime(2026, 12, 1), datetime(2026, 12, 2), factors={"R→L": 0.9})
	assert raw.mps == pytest.approx(29 * MPH, abs=1e-3) and raw.factor == 1.0


def test_read_passes_range_is_half_open(tmp_path):
	path = tmp_path / "detections.csv"
	write_csv(path, [row("2026-12-01T00:00:00"), row("2026-12-02T00:00:00")])
	got = read_passes(path, datetime(2026, 12, 1), datetime(2026, 12, 2))
	assert [x.time for x in got] == [datetime(2026, 12, 1)]


def test_resolve_range():
	today = date(2026, 12, 3)
	assert resolve_range("7d", None, None, today) == (date(2026, 11, 27), today)
	assert resolve_range(None, None, None, today) == (date(2026, 11, 27), today)
	assert resolve_range("30d", None, None, today) == (date(2026, 11, 4), today)
	assert resolve_range("this-month", None, None, today) == (date(2026, 12, 1), today)
	assert resolve_range("last-month", None, None, today) == (date(2026, 11, 1), date(2026, 11, 30))
	assert resolve_range(None, "2026-11-01", "2026-11-15", today) == (date(2026, 11, 1), date(2026, 11, 15))
	for bad in (("week", None, None), (None, "2026-11-15", "2026-11-01"), (None, "2025-10-01", "2026-11-05"), (None, "soon", "2026-11-05")):
		with pytest.raises(ValueError):
			resolve_range(*bad, today)


def test_read_passes_skips_rows_outside_the_range_unparsed(tmp_path, monkeypatch):
	import speedcam.report as report
	from tests.test_store import big_log
	big_log(tmp_path, n=2000)  # Oct 1 to Oct 5
	calls = []
	real = report._parse
	monkeypatch.setattr(report, "_parse", lambda row, factors=None: calls.append(1) or real(row, factors))
	got = read_passes(tmp_path / "detections.csv", datetime(2026, 10, 2), datetime(2026, 10, 3))
	assert len(got) == 480
	assert len(calls) <= 481


def test_pass_records_are_compact():
	assert not hasattr(p(9, 0, 30), "__dict__")  # slots: a year of passes stays small in the publish process


def test_torn_last_line_is_never_counted(tmp_path):
	import io
	buf = io.StringIO()
	csv.DictWriter(buf, fieldnames=COLUMNS).writerow(row("2026-12-01T11:00:00", mph=30.0))
	line = buf.getvalue()
	for cut in (line.index(",mph,") + 6, line.index(",mph,") + 9, line.index(",ok,") + 3):  # "...,mph,1" "...,mph,13.4" "...,ok"
		path = tmp_path / f"cut{cut}.csv"
		write_csv(path, [row("2026-12-01T10:00:00")], tail=line[:cut])
		assert len(read_passes(path, datetime(2026, 12, 1), datetime(2026, 12, 2))) == 1, line[:cut]


def test_creepersville_counts():
	rep = build_report([p(9, i, v) for i, v in enumerate((8, 10, 12, 20, 30))], Settings(), date(2026, 12, 1), date(2026, 12, 1))
	t = rep.total
	assert (t.confident, t.creepers, t.speeders) == (5, 2, 1)
	assert t.creeper_pct == 40.0 and t.pct == 20.0


def test_dark_pictures_skip_fastest_passes():
	rep = build_report(fixture(), Settings(), date(2026, 11, 30), date(2026, 12, 2), dark=lambda x: x.daypart == "night")
	assert [round(x.mps / MPH, 1) for x in rep.worst] == [30, 25.6, 25.3, 24, 20]
	assert rep.worst_dark == 1
	assert rep.top.mps == pytest.approx(36 * MPH)  # TOP SPEED is a number, not a picture
	assert counts(rep.total) == (7, 6, 2) and rep.by_daypart["night"].speeders == 1


def test_dark_check_stops_once_the_list_is_full():
	passes = [p(10, m, 20 + m) for m in range(10)]  # 20 to 29 mph
	asked = []
	rep = build_report(passes, Settings(), date(2026, 12, 1), date(2026, 12, 1),
		dark=lambda x: asked.append(x) or x.mps > 28.5 * MPH)
	assert [round(x.mps / MPH) for x in rep.worst] == [28, 27, 26, 25, 24, 23]
	assert rep.worst_dark == 1 and len(asked) == 7  # the slower four are never looked at


def test_read_passes_skips_removed(tmp_path):
	path = tmp_path / "detections.csv"
	rows = [{**row(f"2026-12-01T1{h}:00:00"), "snapshot": f"snaps/2026-12-01/1{h}0000_000000_{h}.jpg"} for h in range(3)]
	write_csv(path, rows)
	got = read_passes(path, datetime(2026, 12, 1), datetime(2026, 12, 2), removed=frozenset({rows[1]["snapshot"]}))
	assert [x.time.hour for x in got] == [10, 12]
