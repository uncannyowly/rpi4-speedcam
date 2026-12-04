# Calibration Checks That Correct Speeds Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep every calibration check with its direction and correct every shown speed by the per-direction average of the checks in use.

**Architecture:** config.json holds a list of checks; `speedcam/correction.py` turns them into a factor per direction. The CSV log keeps raw readings; the store (signs, page rows, retention), the pipeline (live view), and the report reader apply the factor when they read a speed.

**Tech Stack:** Python 3.13, Flask, vanilla JS page, pytest (desktop venv in the scratchpad, `pillow==11.1.0`).

**Spec:** docs/superpowers/specs/2026-12-04-calibration-checks-design.md

## Global Constraints

- Directions are exactly `"L→R"` and `"R→L"` (the strings in the CSV `direction` column).
- Factor = mean of `driven / measured` over a direction's checks with `use` on; no checks on means factor 1.0.
- Corrected speed = raw × factor, for the average and the half-second min and peak.
- The CSV log is never rewritten; nothing in the page or API removes a check.
- A check is refused if `abs(measured - driven) > 0.5 * driven`; at most 100 checks; a check can't be on without a direction.
- No em dashes in any copy. The report process must never import cv2 (existing test guards it).

## Review Focus

1. config.json from before this change (single `cal_check`, or none) must load: the old check becomes a direction-less check that is off. (Task 1 test)
2. Rows with a blank/unknown direction or damaged speed fields pass through correction unchanged instead of crashing the page or the signs. (Task 2 test)
3. Switching a check on or off changes the signs, the page's rows, and the live view without restarting the service. (Task 3 test)
4. A correction that moves a pass across a threshold (a raw 29 mph pass at factor 0.9 reads 26) changes who is a Speeder on the signs and in the report. (Tasks 3 and 4 tests)
5. An out-of-range index, a non-integer index, or turning on a check without a direction is refused with a readable error and leaves the config alone. (Task 1 test)

---

### Task 1: The check log in config

**Files:**
- Modify: `speedcam/config.py` (CalCheck, Config, config_to_json, _from_json, apply_update, _cal_check)
- Modify: `speedcam/render.py:151,265-267`, `speedcam/publish.py:131,251` (rename `cal_check` to `cal_checks`)
- Test: `tests/test_config.py`, `tests/test_render.py:23,50`

**Interfaces:**
- Produces: `CalCheck(date: str, driven: float, measured: float, unit: str, direction: str = "", use: bool = True)` (frozen); `Config.cal_checks: tuple[CalCheck, ...] = ()` replacing `Config.cal_check`; `MAX_CAL_CHECKS = 100`; `DIRECTIONS = ("L→R", "R→L")` in config.py; JSON key `"cal_checks"` (list of dicts with all six fields); update keys `add_cal_check` (dict with date, driven, measured, unit, direction; saved with `use=True`) and `edit_cal_check` (`{"index": int, "direction"?: str, "use"?: bool}`); `render_report(..., cal_checks: tuple[CalCheck, ...], ...)`.

- [ ] **Step 1: Write the failing tests** (replace the two existing `cal_check` tests)

```python
def test_cal_checks_add_edit_round_trip(tmp_path):
	path = tmp_path / "config.json"
	c = apply_update(Config(), {"add_cal_check": {"date": "2026-12-01", "driven": 25, "measured": 27, "unit": "mph", "direction": "L→R"}})
	c = apply_update(c, {"add_cal_check": {"date": "2026-12-02", "driven": 30, "measured": 29, "unit": "mph", "direction": "R→L"}})
	c = apply_update(c, {"edit_cal_check": {"index": 0, "use": False}})
	assert c.cal_checks == (CalCheck("2026-12-01", 25.0, 27.0, "mph", "L→R", False), CalCheck("2026-12-02", 30.0, 29.0, "mph", "R→L", True))
	save_config(c, path)
	assert load_config(path).cal_checks == c.cal_checks

def test_old_single_check_loads_off_without_direction(tmp_path):
	path = tmp_path / "config.json"
	path.write_text(json.dumps({"cal_check": {"date": "2026-12-04", "driven": 10, "measured": 13, "unit": "mph"}}))
	assert load_config(path).cal_checks == (CalCheck("2026-12-04", 10.0, 13.0, "mph", "", False),)
	path.write_text("{}")
	assert load_config(path).cal_checks == ()

@pytest.mark.parametrize("update", [
	{"add_cal_check": {"date": "2026-12-01", "driven": 20, "measured": 31, "unit": "mph", "direction": "L→R"}},  # 55% off: a typo
	{"add_cal_check": {"date": "2026-12-01", "driven": 20, "measured": 21, "unit": "mph"}},  # no direction
	{"add_cal_check": {"date": "2026-12-01", "driven": 20, "measured": 21, "unit": "mph", "direction": "up"}},
	{"edit_cal_check": {"index": 5, "use": False}},
	{"edit_cal_check": {"index": True, "use": False}},
	{"edit_cal_check": {"index": 0, "use": True}},  # the old check has no direction yet
	{"cal_checks": []},  # the list can't be replaced (that could remove checks)
	{"cal_check": None},
])
def test_bad_check_updates_refused(update):
	old = Config(cal_checks=(CalCheck("2026-12-04", 10.0, 13.0, "mph", "", False),))
	with pytest.raises(ValueError):
		apply_update(old, update)

def test_picking_a_direction_lets_a_check_be_used():
	old = Config(cal_checks=(CalCheck("2026-12-04", 10.0, 13.0, "mph", "", False),))
	c = apply_update(old, {"edit_cal_check": {"index": 0, "direction": "R→L", "use": True}})
	assert c.cal_checks == (CalCheck("2026-12-04", 10.0, 13.0, "mph", "R→L", True),)

def test_at_most_100_checks():
	c = Config(cal_checks=tuple(CalCheck("2026-12-01", 25.0, 25.0, "mph", "L→R") for _ in range(100)))
	with pytest.raises(ValueError):
		apply_update(c, {"add_cal_check": {"date": "2026-12-01", "driven": 25, "measured": 25, "unit": "mph", "direction": "L→R"}})
```

Keep the existing future-date and zero-speed refusals, now sent through `add_cal_check`.

- [ ] **Step 2: Run to verify they fail**

Run: `$V/bin/python -m pytest -q tests/test_config.py`
Expected: FAIL (CalCheck has no `direction`; `cal_checks` unknown)

- [ ] **Step 3: Implement in `speedcam/config.py`**

`_from_json` pops `cal_checks` (validated through the same per-check validator, with `use` and `direction` read from the dict) and the legacy `cal_check` (becomes one check with `direction=""`, `use=False`), builds the tuple, then calls `apply_update(Config(cal_checks=...), rest)`. `apply_update` accepts only `add_cal_check` and `edit_cal_check` for checks. Validation messages are plain sentences, for example "Pick which way you drove before using this check." Update `render_report` to take `cal_checks` and keep today's sentence using the newest check (`cal_checks[-1]`); update the two publish.py calls and test_render.

- [ ] **Step 4: Run the whole suite**

Run: `$V/bin/python -m pytest -q`
Expected: all pass

- [ ] **Step 5: Commit** `feat: keep every calibration check, with its direction`

### Task 2: Correction factors

**Files:**
- Create: `speedcam/correction.py`
- Test: `tests/test_correction.py`

**Interfaces:**
- Consumes: `CalCheck`, `DIRECTIONS` (Task 1); `MPS_TO` from geometry.
- Produces: `factors(checks: Iterable[CalCheck]) -> dict[str, float]` (only directions with at least one check on); `drives(checks) -> dict[str, int]`; `factor(direction: str, f: dict[str, float]) -> float` (1.0 when absent); `correct_row(row: dict, f: dict[str, float]) -> dict` (a copy; `speed_mps` as `%.3f`, `speed`, `speed_min`, `speed_max` as `%.1f` in the row's unit; blank fields stay blank; a row it can't read comes back as an unchanged copy).

- [ ] **Step 1: Write the failing tests**

```python
def test_factors_average_each_direction_over_checks_in_use():
	checks = [CalCheck("2026-12-01", 25, 27, "mph", "L→R"), CalCheck("2026-12-02", 30, 33, "mph", "L→R"),
		CalCheck("2026-12-02", 30, 29, "mph", "R→L"), CalCheck("2026-12-03", 10, 20, "mph", "R→L", use=False),
		CalCheck("2026-12-04", 10, 13, "mph", "", use=False)]
	f = factors(checks)
	assert f == pytest.approx({"L→R": (25 / 27 + 30 / 33) / 2, "R→L": 30 / 29})
	assert drives(checks) == {"L→R": 2, "R→L": 1}
	assert factor("L→R", {}) == 1.0 and factor("", f) == 1.0

def test_correct_row_scales_every_speed_in_the_rows_unit():
	row = {"direction": "L→R", "unit": "mph", "speed": "29.0", "speed_mps": "12.964", "speed_min": "27.0", "speed_max": "31.0", "frames": "60"}
	got = correct_row(row, {"L→R": 0.9})
	assert (got["speed"], got["speed_mps"], got["speed_min"], got["speed_max"]) == ("26.1", "11.668", "24.3", "27.9")
	assert got["frames"] == "60" and row["speed"] == "29.0"  # a copy; the original is untouched

@pytest.mark.parametrize("row", [
	{"direction": "", "unit": "mph", "speed": "29.0", "speed_mps": "12.964", "speed_min": "", "speed_max": ""},
	{"direction": "L→R", "unit": "mph", "speed": "fast", "speed_mps": "x", "speed_min": "", "speed_max": ""},
	{"direction": "L→R"},
])
def test_correct_row_leaves_rows_it_cant_correct_alone(row):
	assert correct_row(row, {"L→R": 0.9}) == row
```

- [ ] **Step 2: Run to verify they fail** Run: `$V/bin/python -m pytest -q tests/test_correction.py`. Expected: FAIL (no module)
- [ ] **Step 3: Implement `speedcam/correction.py`** (imports only config and geometry; no cv2, no numpy)
- [ ] **Step 4: Run the whole suite**. Expected: all pass
- [ ] **Step 5: Commit** `feat: per-direction correction factors from the checks`

### Task 3: The Pi applies the correction (signs, page rows, live view, retention)

**Files:**
- Modify: `speedcam/store.py` (`_Pass` gains `direction`; `set_corrections`; summary, since-boot count, `recent`, `find`, new `shown`; `prune_snapshots`)
- Modify: `speedcam/runtime.py` (`__init__`, `update_config` call `store.set_corrections(factors(cfg.cal_checks))`)
- Modify: `speedcam/loop.py:89` (publish `store.shown(row)`)
- Modify: `speedcam/pipeline.py` (`set_config` keeps `self._factors`; live `LiveObject` mps × `factor(direction_label(r.direction, cal), self._factors)`)
- Modify: `speedcam/publish.py:203` (prune with factors)
- Test: `tests/test_store.py`, `tests/test_runtime.py`, `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `factors`, `factor`, `correct_row` (Task 2).
- Produces: `DetectionStore.set_corrections(f: dict[str, float]) -> None`; `DetectionStore.shown(row: dict) -> dict`; `recent()` and `find()` return corrected copies; `add()` still returns the raw row it wrote; `prune_snapshots(data_dir, settings, now, factors: dict[str, float] | None = None)`.

- [ ] **Step 1: Write the failing tests**

```python
# test_store.py
def test_signs_and_rows_use_the_correction_and_follow_changes(tmp_path):
	store = DetectionStore(tmp_path)
	row = store.add(det(second=0, track_id=0, mps=29 / 2.2369362920544), "mph")  # 29 mph L→R
	assert store.summary(now=NOW)["today_speeders"] == 1  # over the posted 25
	store.set_corrections({"L→R": 0.85})
	s = store.summary(now=NOW)
	assert s["max_mps"] == pytest.approx(29 * 0.85 / 2.2369362920544, abs=0.001) and s["today_speeders"] == 0
	assert store.recent(1)[0]["speed"] == "24.6" and store.find(row["snapshot"])["speed"] == "24.6"
	assert row["speed"] == "29.0"  # add() returns what was logged
	store.set_corrections({})
	assert store.recent(1)[0]["speed"] == "29.0"

def test_retention_judges_speeders_by_corrected_speed(tmp_path): ...
	# a 27 mph pass 40 days old: kept as a speeder with no correction; deleted once factor 0.9 makes it 24
```

```python
# test_runtime.py
def test_switching_a_check_updates_the_signs(tmp_path):
	# Runtime with one L→R pass at 29 mph; update_config add_cal_check driven 25 measured 29 L→R;
	# store.summary()["max_mps"] reads 25 mph; edit_cal_check use False brings it back to 29
```

```python
# test_pipeline.py
def test_live_speed_uses_the_correction():
	# run() with cfg = Config(..., cal_checks=(CalCheck("2026-12-01", 16.2, 18.0, "km/h", "L→R"),)) (factor 0.9); the live
	# LiveObject mps for the L→R object reads about 4.5 m/s while the logged Detection stays 5.0
```

- [ ] **Step 2: Run to verify they fail**. Expected: FAIL (`set_corrections` missing; live mps 5.0)
- [ ] **Step 3: Implement.** The store keeps raw speeds with each pass's direction (flat arrays for the since-boot count are fine) and applies the factor in `summary`; `shown` is `correct_row(row, self._factors)` under the lock.
- [ ] **Step 4: Run the whole suite**. Expected: all pass
- [ ] **Step 5: Commit** `feat: signs, page, live view and retention use the correction`

### Task 4: The report applies and explains the correction

**Files:**
- Modify: `speedcam/report.py` (`Pass` gains `factor: float = 1.0`; `read_passes(..., factors: dict[str, float] | None = None)` scales mps, min_mps, max_mps)
- Modify: `speedcam/publish.py:63-68,112,248` (pass `factors(cfg.cal_checks)`; crop name ends `-{STAMP_VERSION}-{unit}-k{p.factor:.4f}.jpg`)
- Modify: `speedcam/render.py:265-267` (correction sentence)
- Test: `tests/test_report.py`, `tests/test_publish.py`, `tests/test_render.py`

**Interfaces:**
- Consumes: `factors`, `drives`, `factor` (Task 2); `cal_checks` render param (Task 1).
- Produces: corrected `Pass` objects everywhere the report reads the log.

- [ ] **Step 1: Write the failing tests**

```python
# test_report.py
def test_read_passes_applies_the_correction(tmp_path):
	path = tmp_path / "detections.csv"
	write_csv(path, [row("2026-12-01T09:00:00", mph=29.0)])  # direction L→R
	p, = read_passes(path, datetime(2026, 12, 1), datetime(2026, 12, 2), factors={"L→R": 0.9})
	assert p.mps == pytest.approx(29 * 0.9 * MPH) and p.max_mps == pytest.approx(30 * 0.9 * MPH) and p.factor == 0.9
	rep = build_report([p], Settings(), date(2026, 12, 1), date(2026, 12, 1))
	assert rep.total.speeders == 0  # 26 mph is no longer over 28
```

```python
# test_render.py
def test_how_its_measured_states_the_correction():
	h = html(cal_checks=(CalCheck("2026-12-01", 25, 27, "mph", "L→R"), CalCheck("2026-12-02", 25, 27, "mph", "L→R"),
		CalCheck("2026-12-03", 30, 29, "mph", "R→L"), CalCheck("2026-12-04", 10, 13, "mph", "", False)))
	assert "L→R readings are lowered 7% (2 test drives)" in h and "R→L readings are raised 3% (1 test drive)" in h
	assert "Latest test drive December 4, 2026" in h
	assert "Speeds are not corrected by test drives yet." in html(cal_checks=())
	assert "R→L readings are not corrected yet" in html(cal_checks=(CalCheck("2026-12-01", 25, 27, "mph", "L→R"),))
```

Plus in test_publish: a crop name changes when the factor changes (two `_crop_name` calls with factor 1.0 and 0.9 differ).

- [ ] **Step 2: Run to verify they fail**. Expected: FAIL
- [ ] **Step 3: Implement.** Sentence copy, exactly: `"Speeds are corrected by test drives past the camera at a known speed: L→R readings are lowered 7% (2 test drives) and R→L readings are raised 3% (1 test drive). Latest test drive December 4, 2026."` A direction with no checks on reads `"R→L readings are not corrected yet"`; with no checks on at all: `"Speeds are not corrected by test drives yet."` Percent is `round(abs(factor - 1) * 100)`; "lowered" when factor < 1.
- [ ] **Step 4: Run the whole suite**. Expected: all pass
- [ ] **Step 5: Commit** `feat: the report uses and explains the correction`

### Task 5: The check form and list on the page

**Files:**
- Modify: `speedcam/web.py:72-75` (`config_json` adds `"corrections": {dir: {"factor": f, "drives": n}}` for directions with checks on)
- Modify: `speedcam/static/index.html:140-153`, `speedcam/static/app.js:211-224`, page CSS
- Test: `tests/test_web.py`, `tests/test_static.py` (`NEW_IDS` gains `cc-direction`, `cc-list`)

**Interfaces:**
- Consumes: update keys from Task 1; `factors`, `drives` (Task 2).

- [ ] **Step 1: Write the failing tests**

```python
# test_web.py
def test_checks_through_the_api(client):
	r = client.post("/api/config", json={"add_cal_check": {"date": "2026-12-01", "driven": 25, "measured": 27, "unit": "mph", "direction": "L→R"}})
	assert r.status_code == 200 and r.json["corrections"] == {"L→R": {"factor": pytest.approx(25 / 27), "drives": 1}}
	r = client.post("/api/config", json={"edit_cal_check": {"index": 0, "use": False}})
	assert r.json["corrections"] == {} and r.json["cal_checks"][0]["use"] is False
```

- [ ] **Step 2: Run to verify they fail**. Expected: FAIL
- [ ] **Step 3: Implement.** Form: a required `#cc-direction` select ("Which way did you drive?", options L→R and R→L, no default); save posts `add_cal_check`. `#cc-list`: one line per check, newest first: date, way, drove, read, how far off ("read 8% high"), and a Use checkbox that posts `edit_cal_check`; a check with no direction shows a way select instead of an enabled checkbox. `#cc-current`: one line per direction, e.g. "L→R: the camera reads 8% high, corrected from 2 drives." or "R→L: not corrected yet." Form note: "Drive past at a steady speed shown on a GPS app, ideally 25 to 30 mph, then record which way you drove, what you drove and what the camera read. Every check is kept; speeds are corrected by the average of the checks you use, for each direction."
- [ ] **Step 4: Run the whole suite, then check the page in a local preview** (Flask app on a temp data folder, never the live Pi): add two checks, switch one off, pick a direction for a direction-less check; the list, status line and recent rows update.
- [ ] **Step 5: Commit** `feat: calibration check list with direction and Use switch`

### Task 6: Docs, deploy, verify on the Pi

**Files:**
- Modify: `README.md` (calibration check section), spec "Changes after rollout" not needed (new spec).

- [ ] **Step 1:** Update the README's calibration check text to describe the list and correction (no em dashes; a grep for U+2014 finds none).
- [ ] **Step 2:** Run the suite on the Pi without touching the live copy: rsync to `~/speedcam-next`, run pytest there. Expected: all pass.
- [ ] **Step 3:** `./deploy.sh`, `sudo systemctl restart speedcam`. Verify: service active; `/api/config` lists Seth's 2026-12-04 check with `direction ""`, `use false`, and `corrections` `{}`; signs unchanged (no checks on). Don't add checks to the live config.
- [ ] **Step 4: Commit** docs; update memory (pi-speedcam.md).
