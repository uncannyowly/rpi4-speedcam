# Speeder Report, Weather, Time of Day and A+B Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record weather and time of day on every pass, build a speeder report (printable on the Pi, public at uncannyowly.com/speeders, weekly image), restyle the live page in the approved A+B look, and roll it out on the Pi and mrbubbles.

**Architecture:** The service keeps capturing as today and adds per-pass context (Home Assistant weather, sun-based daypart, car box). All report work (stats, HTML, crops, weekly PNG, retention, rsync upload) runs in a separate niced process, `python3 -m speedcam.publish`, started by the service nightly or on demand, so it never competes with capture. The public side is static files served read-only by a hardened nginx container on mrbubbles, reached through Seth's SWAG proxy at `/speeders/`.

**Tech Stack:** Python 3.13, Picamera2, OpenCV, Flask, Pillow 11.1 (all apt on the Pi), urllib (stdlib) for Home Assistant, rsync + rrsync over SSH, nginx-unprivileged in Docker, plain HTML/CSS/inline SVG.

**Spec:** `docs/superpowers/specs/2026-12-03-speeder-report-design.md`

## Global Constraints

- Raspberry Pi 4, Debian 13, Python 3.13, apt packages only (Pillow 11.1 and rsync are installed). No pip on the Pi.
- The Pi under-volts and throttles to 600 MHz; report building must not cost capture frames (separate niced process).
- Existing CSV, config and endpoints keep working; existing tests keep passing (the two intended behavior changes, retention by age and the signs' "today" window, update their tests; see Tasks 5 and 6).
- No em dashes in any copy (page text, report, README).
- Never test destructive actions (clear, publish --delete) against the live Pi's real data or the real site folder; use temp folders and the local preview.
- The repo indents Python, JS and CSS with tabs. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Local test command (the "suite"): `V=/tmp/claude-1000/-mnt-data-git/7e4b857d-8397-49a2-a552-1a73d66a9e80/scratchpad/venv; $V/bin/python -m pytest -q` from the repo root. On the Pi: `./deploy.sh && ssh pi@192.168.1.236 'cd ~/speedcam && python3 -m pytest -q'`.
- Speed constant for tests: `MPH = 1 / 2.2369363` (m/s per mph, the code's own `MPS_TO`).

## Review Focus

1. Home Assistant unreachable, slow or token revoked: weather fields stay blank, capture and the page keep working, Settings shows the error, and the token never appears in any API response, status or log line. Tests: Task 3 (poller error path, token absent from status), Task 12 (`/api/weather` and `/api/config` never contain the token).
2. A partial or garbled CSV line read by the publish process while the service is appending: skipped, never counted, never a crash. Test: Task 8 (`read_passes` with a truncated last line and a garbage line).
3. A worst pass whose snapshot was pruned, or whose box could not be recovered: "No picture" in the report and weekly image, never a full frame. Tests: Task 9 (`image_for` returns None), Task 11 (build_site with a missing snapshot).
4. An empty range (first night, after Clear all, a week with no passes): every figure shows `--`, charts render empty, no division by zero, the weekly image still renders. Tests: Tasks 8, 9, 10.
5. Publish failure or overlap (network down, key refused, a second Publish now while one runs): status `ok: false` with the reason, the service keeps running, the second request gets "A publish is already running." Tests: Task 11 (rsync failure, lock held), Task 12 (409).

## File map

| File | Responsibility |
|------|----------------|
| `speedcam/rules.py` (new) | speeder / vehicle rules on whole displayed speeds |
| `speedcam/sun.py` (new) | sun elevation and daypart |
| `speedcam/weather.py` (new) | Home Assistant client, weather poller, labels, groups, secrets |
| `speedcam/config.py` | new settings, `CalCheck` |
| `speedcam/pipeline.py`, `overlay.py`, `loop.py` | clean snapshots, bbox, no burned-in fps |
| `speedcam/store.py` | new columns, today-window summary, `prune_snapshots` |
| `speedcam/runtime.py` | `pass_context`, store rules, weather and jobs handles |
| `speedcam/migrate.py` (new) | one-time fix of the existing log |
| `speedcam/report.py` (new) | read passes, stats, ranges |
| `speedcam/render.py` (new) | report HTML, SVG charts, crops |
| `speedcam/weekly.py` (new) | weekly PNG |
| `speedcam/publish.py` (new) | site build, rsync, nightly/now/page CLI |
| `speedcam/jobs.py` (new) | service side: start publish processes, nightly timer |
| `speedcam/web.py`, `__main__.py` | new routes, startup wiring |
| `speedcam/static/` | `index.html`, `style.css`, `app.js` restyled; `report.css`, `report-page.js`, `fonts/` new |
| `deploy/web/` (new) | `compose.yml`, `nginx.conf`, `speeders.subfolder.conf`, `README.md` |
| `deploy.sh`, `.gitignore`, `README.md` | exclude/ignore `secrets.json`, docs |

---

### Task 0: Test environment

- [ ] **Step 1:** `$V/bin/pip install pillow==11.1.0` (matches the Pi's python3-pil 11.1).
- [ ] **Step 2:** Run the suite. Expected: 130 passed.

### Task 1: Settings and speeder rules

**Files:** Create `speedcam/rules.py`, `tests/test_rules.py`. Modify `speedcam/config.py`, `tests/test_config.py`.

**Interfaces:**
- Produces: `Settings` fields `speed_limit_mps: float = 11.176`, `report_floor_mps: float = 2.2352`, `keep_days: int = 30`, `keep_speeder_days: int = 365`, `site_title: str = "Golden Eagle Speed Cam"`, `weather_entity: str = "weather.home"`, `lat: float | None = None`, `lon: float | None = None`, `publish_nightly: bool = False`, `publish_target: str = ""`.
- Produces: `@dataclass(frozen=True) class CalCheck: date: str; driven: float; measured: float; unit: str` and `Config.cal_check: CalCheck | None = None`; JSON key `"cal_check"` (object or null) in `config_to_json` and `apply_update`.
- Produces in `rules.py`: `display_speed(mps: float, unit: str) -> int` (`math.floor(mps * MPS_TO[unit] + 0.5)`, half-up like JS `Math.round`), `limit(s: Settings) -> int`, `over_by(mps: float, s: Settings) -> int`, `is_speeder(mps, s) -> bool` (over_by > 0), `is_excessive(mps, s) -> bool` (over_by >= 10), `is_vehicle(mps, s) -> bool` (mps >= s.report_floor_mps).

Validation: `SETTING_LIMITS` gains `"speed_limit_mps": (float, 1.0, 60.0)`, `"report_floor_mps": (float, 0.0, 20.0)`, `"keep_days": (int, 1, 3650)`, `"keep_speeder_days": (int, 1, 3650)`. Text settings are stripped, then must `re.fullmatch`: `site_title` `[^\x00-\x1f\x7f]{1,60}`; `weather_entity` `weather\.[a-z0-9_]{1,60}`; `publish_target` `|[a-z_][a-z0-9_-]{0,31}@[A-Za-z0-9.-]{1,253}:[A-Za-z0-9._/-]{0,200}` (blocks option injection such as `-oProxyCommand`). `publish_nightly` must be a JSON boolean. `lat`/`lon`: `None` or `""` means unset, else a number within ±90 / ±180. `cal_check`: `date` a valid ISO date not after today, `driven` and `measured` numbers in (0, 200], `unit` in `MPS_TO`.

- [ ] **Step 1: Write failing tests** in `tests/test_rules.py`:

```python
def test_display_speed_rounds_half_up():
	assert display_speed(25.3 * MPH, "mph") == 25
	assert display_speed(25.6 * MPH, "mph") == 26
	assert display_speed(24.5 * MPH, "mph") == 25

def test_speeder_rules_at_default_limit():
	s = Settings()
	assert limit(s) == 25 and limit(Settings(unit="km/h")) == 40
	assert not is_speeder(25.3 * MPH, s) and is_speeder(25.6 * MPH, s)
	assert over_by(25.6 * MPH, s) == 1
	assert is_excessive(35.0 * MPH, s) and not is_excessive(34.4 * MPH, s)
	assert not is_vehicle(4.9 * MPH, s) and is_vehicle(5.1 * MPH, s)
```

and in `tests/test_config.py`: `test_new_settings_defaults` (fields above present in `config_to_json(Config())["settings"]`, `"cal_check": None`), `test_speed_limit_range` (13.4112 accepted; 0.5 rejected with "speed_limit_mps must be between 1.0 and 60.0"), `test_site_title_stripped_and_no_control_chars` ("  Elm  " stored "Elm"; "a\nb" rejected), `test_publish_target_rejects_options` ("-oProxyCommand=x" rejected; "speedcam-pub@192.168.1.101:" accepted), `test_publish_nightly_must_be_bool` ("yes" rejected), `test_coords` (95 lat rejected, "" stored None), `test_cal_check_round_trip` (save then `load_config` gives an equal `CalCheck`), `test_cal_check_future_date_rejected`, `test_old_config_file_loads_with_defaults` (a config.json written before this change, without the new keys, loads).

- [ ] **Step 2:** Run `$V/bin/python -m pytest -q tests/test_rules.py tests/test_config.py`. Expected: FAIL (ImportError for `speedcam.rules`, unknown setting errors).
- [ ] **Step 3:** Implement as specified above.
- [ ] **Step 4:** Run the suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: speed limit, report floor, retention, title, weather, publish and calibration-check settings`.

### Task 2: Sun position and daypart

**Files:** Create `speedcam/sun.py`, `tests/test_sun.py`.

**Interfaces:**
- Produces: `sun_elevation(when: datetime, lat: float, lon: float) -> float` (degrees, NOAA general solar position equations; a naive `when` is the Pi's local time, converted with `.astimezone()`), `daypart(when: datetime, lat: float, lon: float) -> str` returning `"day"` above -0.833°, `"night"` below -6°, otherwise `"dawn"` if the elevation 5 minutes later is higher, else `"dusk"`.

- [ ] **Step 1: Write failing tests** (Chicago, `CHI = (41.8781, -87.6298)`, aware UTC times):

```python
def test_solstice_noon_elevation():
	assert sun_elevation(datetime(2026, 6, 21, 17, 52, tzinfo=UTC), *CHI) == pytest.approx(71.5, abs=0.7)

@pytest.mark.parametrize("utc,part", [
	(datetime(2026, 6, 21, 17, 0, tzinfo=UTC), "day"),
	(datetime(2026, 6, 21, 7, 0, tzinfo=UTC), "night"),
	(datetime(2026, 6, 21, 10, 0, tzinfo=UTC), "dawn"),   # 5:00 AM CDT, sunrise 5:16
	(datetime(2026, 6, 22, 1, 45, tzinfo=UTC), "dusk"),   # 8:45 PM CDT, sunset 8:29
])
def test_daypart(utc, part):
	assert daypart(utc, *CHI) == part

def test_naive_time_is_local():
	naive = datetime(2026, 6, 21, 12, 0)
	assert daypart(naive, *CHI) == daypart(naive.astimezone(), *CHI)
```

- [ ] **Step 2:** Run `tests/test_sun.py`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: sun elevation and daypart`.

### Task 3: Home Assistant weather

**Files:** Create `speedcam/weather.py`, `tests/test_weather.py`.

**Interfaces:**
- Produces: `WEATHER_LABELS: dict[str, str]` = sunny→"sunny", clear-night→"clear", partlycloudy→"partly cloudy", cloudy→"cloudy", fog→"fog", rainy→"rain", pouring→"heavy rain", lightning→"lightning", lightning-rainy→"storms", hail→"hail", snowy→"snow", snowy-rainy→"sleet", windy→"windy", windy-variant→"windy", exceptional→"unusual". `WEATHER_GROUPS = ["clear", "cloudy", "rain", "fog", "snow/ice", "unknown"]`. `condition_group(condition: str) -> str`: sunny, clear-night → clear; partlycloudy, cloudy, windy, windy-variant → cloudy; rainy, pouring, lightning, lightning-rainy → rain; fog → fog; snowy, snowy-rainy, hail → snow/ice; anything else → unknown.
- Produces: `@dataclass(frozen=True) class Reading: condition: str; temp: float | None; temp_unit: str; time: datetime` (naive local; from HA `last_updated`).
- Produces: `load_secrets(path: Path) -> dict` (`{}` when missing, unreadable or not a JSON object; keys `ha_url`, `ha_token`).
- Produces: `class HomeAssistant(url: str, token: str, get=None)` with `state(entity: str) -> Reading` (`unavailable`/`unknown` state → condition `""`, temp None), `location() -> tuple[float, float]` (from `GET /api/config` latitude/longitude), `history(entity: str, start: datetime, end: datetime) -> list[Reading]` (`GET /api/history/period/<start UTC ISO>?end_time=<end UTC ISO>&filter_entity_id=<entity>`, sorted by time). `get(path) -> object` defaults to urllib with `Authorization: Bearer <token>` and `timeout=10`.
- Produces: `class WeatherPoller(ha: HomeAssistant | None, entity: Callable[[], str], interval_s=600, max_age_s=1800, clock=datetime.now)` with `poll_once() -> None` (never raises), `start() -> None` (daemon thread: poll now, then every interval), `latest(now: datetime) -> Reading | None` (None when the last successful fetch is older than `max_age_s`), `status -> dict` (`{"state": "connected" | "not set up" | "error", "detail": str, "checked": iso | None}`).

- [ ] **Step 1: Write failing tests:** `test_state_parses_reading` (fake `get` returning `{"state": "clear-night", "attributes": {"temperature": 58, "temperature_unit": "°F"}, "last_updated": "2026-12-04T01:05:35+00:00"}` gives `Reading("clear-night", 58.0, "°F", <naive local of that instant>)`), `test_unavailable_state_is_unknown`, `test_history_sorted`, `test_default_get_sends_bearer_and_timeout` (monkeypatch `urllib.request.urlopen`, capture the Request: header `Authorization == "Bearer T"`, `timeout == 10`), `test_poller_not_set_up` (ha None → state "not set up", `latest` None), `test_poller_error_never_raises_and_hides_token` (ha whose `state` raises `URLError("timed out")` → state "error", "timed out" in detail, "SECRET" (the token) not in `repr(status)`), `test_poller_staleness` (success at 10:00 → `latest(10:29)` returns it, `latest(10:31)` None), `test_condition_groups` (every `WEATHER_LABELS` key maps to one of `WEATHER_GROUPS`; "exceptional" and "" → "unknown"), `test_load_secrets` (missing → `{}`, invalid JSON → `{}`, valid → dict).
- [ ] **Step 2:** Run `tests/test_weather.py`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: Home Assistant weather client and poller`.

### Task 4: Clean snapshots, car box and per-pass context

**Files:** Modify `speedcam/pipeline.py`, `speedcam/overlay.py`, `speedcam/loop.py`, `speedcam/store.py`, `speedcam/runtime.py`, `tests/test_pipeline.py`, `tests/test_loop.py`, `tests/test_store.py`. Create `tests/test_runtime.py`.

**Interfaces:**
- Consumes: `sun.daypart` (Task 2), `WeatherPoller.latest` (Task 3).
- Produces: `Detection(time, track_id, speed, label, snapshot, bbox: tuple[int, int, int, int])` (bbox of the saved frame, 1280x960 coords). Snapshots are the clean frame (no `draw_detection`; delete that function). `draw_live(frame, cfg, objects)` no longer draws fps (drop the `fps` argument; `_LiveEncoder.submit(main, cfg, objects)`).
- Produces: `store.COLUMNS = [...existing 10..., "weather", "temp", "temp_unit", "daypart", "bbox"]`; `DetectionStore.add(det, unit, context: dict | None = None) -> dict` writes `bbox` as `"x y w h"` and the four context keys (missing → `""`).
- Produces: `Runtime(cfg, config_path, store, weather: WeatherPoller | None = None)`; `Runtime.pass_context(when: datetime) -> dict[str, str]` → `{"weather", "temp" (f"{t:g}"), "temp_unit", "daypart"}`, `""` where unknown (daypart needs `settings.lat`/`lon`). `_DetectionWriter` calls `store.add(det, unit, rt.pass_context(det.time))`.

- [ ] **Step 1: Write failing tests:** in `test_pipeline.py`, the detection's `bbox` has positive size inside 1280x960 and its snapshot has no pure-red pixels (`((s[...,2] > 200) & (s[...,1] < 100) & (s[...,0] < 100)).sum() == 0`); replace the old `draw_detection` arrow test with the same assertion on `overlay.text`. In `test_store.py`, update `det()` to pass `bbox=(500, 400, 80, 60)`; `test_add_writes_csv_and_snapshot` expects the 5 new keys (`bbox == "500 400 80 60"`, the rest `""`); new `test_add_writes_context` (context `{"weather": "rainy", "temp": "55", "temp_unit": "°F", "daypart": "night"}` lands in the row and CSV); extend `test_old_csv_header_upgraded` to a 10-column header gaining the 5 columns blank. In `tests/test_runtime.py`: `test_pass_context_with_weather_and_location` (fake poller returning `Reading("rainy", 55.0, "°F", t)`, lat/lon set → all four filled), `test_pass_context_without_anything` (all `""`).
- [ ] **Step 2:** Run those files. Expected: FAIL (`Detection` has no `bbox`, missing keys).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: clean snapshots with car box, weather and daypart on every pass`.

### Task 5: Signs cover today, vehicles respect the floor

**Files:** Modify `speedcam/store.py`, `speedcam/runtime.py`, `tests/test_store.py`.

**Interfaces:**
- Consumes: `rules` (Task 1).
- Produces: `DetectionStore.set_rules(settings: Settings) -> None` (called by `Runtime.__init__` and `Runtime.update_config`; until then the store uses `Settings()` defaults, so store-only tests need no setup). `summary(now=None) -> dict` with keys `count`, `avg_mps`, `min_mps`, `max_mps` (confident vehicles since local midnight of `now`; min/max from per-pass extremes), `today_vehicles`, `today_speeders`, `today_over_pct` (`round(100 * speeders / confident, 1)` or None), `since_boot` (vehicles since boot), `per_hour`, `boot_time`. Keep today's rows and the since-boot speeds in memory; `clear()` resets them.

- [ ] **Step 1: Update and add tests** (all `summary` calls pass `now=datetime(2026, 12, 3, 13, 0)` since `det()` logs at 2026-12-03 12:00): existing summary/min-top/since-boot/per-hour tests keep their expected numbers; new `test_summary_is_today_only` (same rows, `now` on 2026-12-04 → `count == 0`, `avg_mps is None`); `test_floor_excludes_slow_movers` (a 1.0 m/s pass is left out of `count`, `min_mps` and `since_boot`); `test_today_over_pct` (5.0 m/s and 12.0 m/s passes → `today_speeders == 1`, `today_over_pct == 50.0`).
- [ ] **Step 2:** Run `tests/test_store.py`. Expected: the new tests FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: signs and counters cover today and skip slow movers`.

### Task 6: Retention by age

**Files:** Modify `speedcam/store.py`, `tests/test_store.py`.

**Interfaces:**
- Produces: `prune_snapshots(data_dir: Path, settings: Settings, now: datetime) -> int` (module function; reads the CSV read-only, deletes a row's snapshot file when older than `keep_speeder_days`, or older than `keep_days` unless the row is a confident speeder; removes emptied day folders; never edits the CSV; returns files deleted). `DetectionStore` loses the `keep` parameter and the count cap.

- [ ] **Step 1: Replace `test_retention_keeps_newest`** with `test_prune_by_age`: rows at now-40 days (11 mph, ok), now-40 days (30 mph, ok), now-40 days (40 mph, low), now-400 days (30 mph, ok), now-1 day (11 mph, ok), each with a snapshot file. After `prune_snapshots(..., Settings(), now)`: only the 40-day 30 mph and the 1-day snapshots remain, it returns 3, the CSV still has 5 rows, emptied day folders are gone.
- [ ] **Step 2:** Run it. Expected: FAIL (ImportError).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: keep snapshots 30 days, speeders a year`.

### Task 7: One-time migration of the existing log

**Files:** Create `speedcam/migrate.py`, `tests/test_migrate.py`.

**Interfaces:**
- Consumes: `COLUMNS` (Task 4), `daypart` (Task 2), `HomeAssistant.history`, `Reading` (Task 3).
- Produces: `fix_gmt_rows(rows: list[dict], offset=timedelta(hours=-6), jump=timedelta(hours=5)) -> int` (shift every row before the first backwards time jump larger than `jump`; idempotent); `find_red_box(img: np.ndarray) -> tuple[int, int, int, int] | None` (mask pixels near BGR (60, 60, 255): R ≥ 170, G ≤ 130, B ≤ 130; among external contours, pick the largest whose bounding rectangle has all four 3-px edges at least 85% filled in the mask, which is the box outline and never a text glyph); `fill_weather(rows, history: list[Reading]) -> int` (blank rows at or after the first reading take the latest reading at or before their time); `fill_daypart(rows, lat, lon) -> int`; `migrate(data_dir: Path, cfg: Config, ha: HomeAssistant | None) -> dict` (counts per step; when `lat`/`lon` are unset and HA is available it reads `ha.location()` first and `main` saves them to `config.json`, so daypart can be filled; copies the CSV to `detections.csv.bak-YYYYmmdd-HHMMSS` and rewrites it with `COLUMNS` only if something changed); `main(argv=None, is_active=...) -> int` (`python3 -m speedcam.migrate [--data] [--config] [--secrets]`; exits 1 with "Stop the speed camera first: sudo systemctl stop speedcam" when `systemctl is-active speedcam` says active).

- [ ] **Step 1: Write failing tests:** `test_fix_gmt_rows` (times 22:41, 23:22, 17:27, 17:30 → 16:41, 17:22, 17:27, 17:30; returns 2; second call returns 0); `test_find_red_box_survives_jpeg` (gray 1280x960 image, `cv2.rectangle((500, 400), (640, 445), (60, 60, 255), 3)` plus a red "36.5 mph L->R" label drawn above it with a black outline like the old overlay, JPEG q85 round trip → each value within 2 px of `(499, 399, 143, 48)`; plain gray image → None); `test_fill_weather` (history sunny/60 at 10:00 and rainy/55 at 12:00: rows at 11:30 → sunny, 12:30 → rainy, 09:00 stays blank, an already-filled row is untouched); `test_fill_daypart` (`monkeypatch.setenv("TZ", "America/Chicago"); time.tzset()`, Chicago coords: noon → day, 02:00 → night); `test_migrate_end_to_end` (old 10-column CSV with two GMT rows and one local row plus red-boxed snapshots → header equals `COLUMNS`, times fixed, bboxes filled, one backup file; a second run changes nothing and makes no new backup); `test_main_refuses_while_service_runs`.
- [ ] **Step 2:** Run `tests/test_migrate.py`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: migration for the existing log (GMT rows, boxes, weather, daypart)`.

### Task 8: Report statistics

**Files:** Create `speedcam/report.py`, `tests/test_report.py`.

**Interfaces:**
- Consumes: `rules` (Task 1), `condition_group`, `WEATHER_GROUPS` (Task 3), `COLUMNS` (Task 4).
- Produces: `@dataclass(frozen=True) class Pass: time: datetime; mps: float; min_mps: float; max_mps: float; direction: str; confident: bool; weather: str; temp: float | None; temp_unit: str; daypart: str; snapshot: str; bbox: tuple[int, int, int, int] | None`.
- Produces: `read_passes(csv_path: Path, start: datetime, end: datetime) -> list[Pass]` (start inclusive, end exclusive; skips any row that fails to parse; min/max from `speed_min`/`speed_max` in the row's unit, else `mps`).
- Produces: `@dataclass class Bucket: vehicles: int = 0; confident: int = 0; speeders: int = 0; sum_mps: float = 0.0` with properties `pct -> float | None` and `avg_mps -> float | None` (over confident).
- Produces: `@dataclass class Report: start: date; end: date; settings: Settings; total: Bucket; left_out_slow: int; low_confidence: int; excessive: int; p85_mps: float | None; top: Pass | None; by_hour: list[Bucket]; by_daypart: dict[str, Bucket]; weekday: Bucket; weekend: Bucket; by_direction: dict[str, Bucket]; by_weather: dict[str, Bucket]; by_day: list[tuple[date, Bucket]]; worst: list[Pass]`. `by_daypart` keys in order dawn, day, dusk, night (plus "unknown" only if present); `by_weather` keys `WEATHER_GROUPS` in order; `by_day` one entry per date from start to end inclusive.
- Produces: `build_report(passes: list[Pass], settings: Settings, start: date, end: date) -> Report` (vehicles = passes ≥ floor; speed figures from confident vehicles; `worst` = up to 6 confident vehicles by `mps` descending; `p85` nearest-rank: sorted ascending, element `ceil(0.85 * n) - 1`); `resolve_range(preset: str | None, start: str | None, end: str | None, today: date) -> tuple[date, date]` (presets "7d", "30d", "this-month", "last-month"; explicit ISO dates with end ≥ start and span ≤ 366 days; nothing → "7d"; anything else raises `ValueError` with a readable message).

- [ ] **Step 1: Write failing tests** with this fixture on Tuesday 2026-12-01 (confident unless noted; mph × `MPH`): 3 mph at 07:00; 20 at 08:10, 24 at 08:40, 25.3 at 09:00, 25.6 at 17:10, 30 at 17:20 (all weather "sunny", daypart "day"); 36 at 23:00 (weather "rainy", daypart "night"); 40 at 12:00 low-confidence. `build_report(..., date(2026, 11, 30), date(2026, 12, 2))` gives: `total.vehicles == 7`, `total.confident == 6`, `total.speeders == 3`, `total.pct == 50.0`, `left_out_slow == 1`, `low_confidence == 1`, `excessive == 1`, `p85_mps == approx(36 * MPH)`, `total.avg_mps / MPH == approx(26.82, abs=0.01)`, `top.mps == approx(36 * MPH)`, worst speeds in mph `[36, 30, 25.6, 25.3, 24, 20]`, `by_hour[17]` is (2 vehicles, 2 confident, 2 speeders), `by_hour[12]` is (1, 0, 0), `weekend.confident == 0 and weekend.pct is None`, `by_weather["rain"]` is (1, 1, 1), `by_daypart["night"].speeders == 1`, `len(by_day) == 3` and the middle day has 7 vehicles. Also `test_empty_report` (no passes: every Bucket zero, `pct`/`p85_mps`/`top` None, `worst == []`, 24 hour buckets), `test_read_passes_skips_damaged_lines` (a garbage line and a truncated last line are skipped, good rows read), `test_read_passes_range_is_half_open`, `test_resolve_range` (today 2026-12-03: "7d" → (11-27, 12-03), "30d" → (11-04, 12-03), "this-month" → (12-01, 12-03), "last-month" → (11-01, 11-30), explicit valid pair, reversed pair and a 400-day span raise ValueError).
- [ ] **Step 2:** Run `tests/test_report.py`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: speeder report statistics`.

### Task 9: Report HTML, charts, crops and assets

**Files:** Create `speedcam/render.py`, `speedcam/static/report.css`, `speedcam/static/fonts/` (`Overpass[wght].ttf`, `OverpassMono[wght].ttf`, `Doto[ROND,wght].ttf`, each family's `OFL.txt` renamed `OFL-Overpass.txt`, `OFL-OverpassMono.txt`, `OFL-Doto.txt`), `tests/test_render.py`.

**Interfaces:**
- Consumes: `Report`, `Pass`, `Bucket` (Task 8), `rules`, `CalCheck`, `Calibration`, `WEATHER_LABELS`.
- Produces: `render_report(rep: Report, *, title: str, calibration: Calibration | None, cal_check: CalCheck | None, image_for: Callable[[Pass], str | None], generated: datetime, assets: str, public: bool, nav: Sequence[tuple[str, str]] = (), archive: Sequence[tuple[str, str]] = (), toolbar_html: str = "") -> str` (a full HTML document; every asset URL is `assets + "style.css"` etc.; all text through `html.escape`; `public=True` adds `<meta name="robots" content="noindex">`, and the output never contains `<script`; `toolbar_html` is only allowed when `public=False`).
- Produces: `svg_hours(by_hour: list[Bucket]) -> str`, `svg_days(by_day: list[tuple[date, Bucket]]) -> str` (inline SVG, vehicles bar with the speeders part in yellow), `crop_box(bbox, size=(1280, 960), min_w=480, aspect=16/9, margin=0.5) -> tuple[int, int, int, int]` (width = max(min_w, bw·(1+2·margin), bh·(1+2·margin)·aspect), capped at the image width; height = width / aspect; centered on `(x + bw // 2, y + bh // 2)`, shifted to stay inside), `write_crop(snapshot: Path, bbox, out: Path, width=640) -> bool` (Pillow, JPEG quality 82; False if the snapshot is missing or unreadable).
- Copy (exact strings): headline `"{n} vehicles"`, `"{pct}% over {limit}"`, `"85% of drivers went {p85} {unit} or slower"`, `"{n} slower than {floor} {unit} left out (people walking, cars parking)"`, `"{n} low-confidence passes left out of the speed figures"`, empty range `"No passes in this range yet."`, a worst pass without a picture `"No picture"`, calibration `"Calibration last checked {date}: drove {driven} {unit}, the camera read {measured} {unit}."` or `"Calibration not checked yet."`, disclaimer `"Measured by a home camera, not an official speed check."`, the top speed and each worst pass add `"peaked at {max}"` (the pass's fastest half second). Missing numbers print `--`. Speeds print as whole numbers, percentages as whole percents. The day-by-day chart appears only when the range is longer than one day.
- Look: dark A+B palette from the approved mockup `.superpowers/brainstorm/789359-1796348630/content/visual-style-v2.html` (asphalt `#232528`, guide green `#0b6e3d`, warning yellow `#f2c200`, LED amber `#ffb000`, red `#ff3b2f`; Overpass for text, Doto for big figures, Overpass Mono for times). `report.css` has `@font-face` rules with relative `url("fonts/...")` and an `@media print` block that turns the page black on white with borders kept.

- [ ] **Step 1: Fetch fonts** from the google/fonts repository (SIL OFL): `ofl/overpass/Overpass[wght].ttf`, `ofl/overpassmono/OverpassMono[wght].ttf`, `ofl/doto/Doto[ROND,wght].ttf` and each folder's `OFL.txt` (raw.githubusercontent.com; if a path moved, take the same family from the repo's current folder). Expected: three TTFs that `PIL.ImageFont.truetype` opens.
- [ ] **Step 2: Write failing tests** using the Task 8 fixture report: `test_public_report_has_no_script_and_is_noindex`, `test_headline_numbers` ("7 vehicles", "50% over 25", "85% of drivers went 36 mph or slower", "1 slower than 5 mph left out", disclaimer present), `test_title_is_escaped` (title `<b>Elm</b>` appears as `&lt;b&gt;Elm&lt;/b&gt;` and `<b>Elm` does not appear), `test_no_em_dash`, `test_assets_prefix` (`assets="../"` gives `href="../style.css"`), `test_missing_picture` (image_for returns None → "No picture", no `<img` whose src contains `snaps/`), `test_empty_report_renders` ("No passes in this range yet."), `test_svg_hours_has_24_bars`, `test_crop_box` (`(600, 500, 140, 45)` → `(430, 387, 480, 270)`; `(1200, 10, 70, 40)` → `(800, 0, 480, 270)`), `test_write_crop` (a 1280x960 JPEG → 640x360 output, True; missing file → False).
- [ ] **Step 3:** Run `tests/test_render.py`. Expected: FAIL (module missing).
- [ ] **Step 4:** Implement `render.py` and `report.css`.
- [ ] **Step 5:** Run the suite. Expected: all pass.
- [ ] **Step 6:** Commit `feat: report HTML, charts, crops and bundled fonts`.

### Task 10: Weekly summary image

**Files:** Create `speedcam/weekly.py`, `tests/test_weekly.py`.

**Interfaces:**
- Consumes: `Report` (Task 8), fonts (Task 9).
- Produces: `week_of(d: date) -> tuple[date, date, str]` (Monday, Sunday, ISO label `"YYYY-Www"`), `last_full_week(today: date) -> tuple[date, date, str]`, `render_weekly(rep: Report, *, title: str, label: str, crop: Path | None, out: Path, fonts: Path = <package>/static/fonts) -> None` (1200x675 PNG: guide-sign title, week dates, vehicles, percent over the limit, 85th percentile, top speed, a 24-bar speeders-by-hour chart, the worst pass crop or a "No picture" panel; variable fonts set with `set_variation_by_axes`).

- [ ] **Step 1: Write failing tests:** `last_full_week(date(2026, 12, 7)) == (date(2026, 11, 30), date(2026, 12, 6), "2026-W49")`; `last_full_week(date(2026, 12, 3)) == (date(2026, 11, 23), date(2026, 11, 29), "2026-W48")`; `render_weekly` with the Task 8 fixture report writes a PNG whose `Image.open(...).size == (1200, 675)`; the same with an empty report and `crop=None`.
- [ ] **Step 2:** Run `tests/test_weekly.py`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the suite. Expected: all pass. Open one rendered PNG and look at it.
- [ ] **Step 5:** Commit `feat: weekly summary image`.

### Task 11: Site builder, publishing and the publish process

**Files:** Create `speedcam/publish.py`, `speedcam/static/report-page.js`, `tests/test_publish.py`.

**Interfaces:**
- Consumes: Tasks 6, 8, 9, 10.
- Produces: constants `SITE = "site"`, `STATUS = "publish_status.json"`, `LOCK = "publish.lock"`, `KEY = Path.home() / ".ssh" / "speedcam_publish"`.
- Produces: `build_site(data_dir: Path, cfg: Config, today: date) -> Path` writes `data_dir/site/`: `index.html` (last 7 days), `30-days.html`, `month/YYYY-MM.html` for every month with passes (newest first in an archive list on every page), `week/<label>.png` for the last full week if it has passes and the file is missing, `week/latest.png` (copy of the newest week image), `img/<snapshot stem>.jpg` crops for every worst pass shown on any page (passes without a bbox or without a snapshot get no crop), `style.css` (from `static/report.css`), `fonts/`, `robots.txt` (`User-agent: *\nDisallow: /\n`). Deletes crops no page references. Every link is relative (`month/` pages use `../`).
- Produces: `rsync_command(site: Path, target: str, key: Path) -> list[str]`: `["rsync", "-a", "--delete", "--chmod=D755,F644", "-e", f"ssh -i {key} -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15", f"{site}/", target]`; a target starting with `/` (tests only) drops the `-e` pair.
- Produces: `publish(site: Path, target: str, key: Path, run=subprocess.run) -> dict` (`{"ok", "detail", "at"}`; detail is rsync's last stderr line on failure).
- Produces: `run_job(data_dir: Path, config_path: Path, mode: str, today: date | None = None, run=subprocess.run) -> dict` (mode "nightly" or "now"; holds an `fcntl.flock` on `data_dir/publish.lock` or returns ok False "A publish is already running."; nightly also runs `prune_snapshots`; builds the site; publishes when `mode == "now"` or `publish_nightly` is on, and a target is set; writes `{"ok", "detail", "at", "mode"}` to `data_dir/publish_status.json`). Details: nightly with publishing off → ok True, "Built the site. Nightly publishing is off."; "now" without a target → ok False, "No publish target set in Settings.".
- Produces: `render_page(data_dir: Path, config_path: Path, start: date, end: date) -> str` (the Pi's report page: `render_report(..., assets="/site/", public=False, toolbar_html=...)`, writing the crops it needs into `data_dir/site/img/` and ensuring `site/style.css` and `site/fonts/` exist). The toolbar has preset links (`/report?range=7d` etc.), a GET form with two date inputs, Print / Save as PDF, Download weekly image (`/site/week/latest.png`), and Publish now with the last result; its script is `/static/report-page.js` (print, POST `/api/report/publish` with `{"confirm": true}`, poll `/api/report/status`).
- Produces: `main(argv=None) -> int`: subcommands `nightly`, `now`, `page --start YYYY-MM-DD --end YYYY-MM-DD` (prints HTML to stdout), with `--data` and `--config` defaulting to `~/speedcam/data` and `~/speedcam/config.json`.

- [ ] **Step 1: Write failing tests** (tmp data dir with a CSV and snapshots spanning two months and a full week): `test_build_site_layout` (all files above exist; every `.html` has no `<script` and no `—`; `robots.txt` exact text), `test_month_pages_use_parent_paths` (`month/*.html` links `../style.css`), `test_stale_crop_removed`, `test_missing_snapshot_gets_no_crop`, `test_publish_mirrors_local_target_with_delete` (real `rsync` into a tmp target that holds an extra file → site mirrored, extra file gone), `test_rsync_command_remote` (exact list above), `test_publish_failure_detail` (fake run with returncode 255 and stderr "Permission denied (publickey)." → ok False, detail contains "Permission denied"), `test_nightly_off_builds_without_upload` (fake run never called), `test_now_without_target`, `test_lock_held` (hold the flock in the test → "A publish is already running."), `test_nightly_prunes`, `test_render_page_has_toolbar_and_assets` (contains `/site/style.css`, `/static/report-page.js`).
- [ ] **Step 2:** Run `tests/test_publish.py`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: static site build, rsync publishing and the publish process`.

### Task 12: Service wiring and web routes

**Files:** Create `speedcam/jobs.py`, `tests/test_jobs.py`. Modify `speedcam/web.py`, `speedcam/runtime.py`, `speedcam/__main__.py`, `deploy.sh` (`--exclude secrets.json`), `.gitignore` (`secrets.json`), `tests/test_web.py`.

**Interfaces:**
- Consumes: Tasks 3, 8, 11.
- Produces: `class Jobs(data_dir: Path, config_path: Path, popen=subprocess.Popen, run=subprocess.run)` with `start(mode: str) -> bool` (False while the previous process is still running; launches `["nice", "-n", "15", sys.executable, "-m", "speedcam.publish", mode, "--data", ..., "--config", ...]` with `cwd` = the folder containing the `speedcam` package), `running -> bool`, `page(start: date, end: date) -> str` (runs `["nice", "-n", "10", sys.executable, "-m", "speedcam.publish", "page", ...]` with a 120 s timeout, returns stdout, raises `RuntimeError(stderr tail)` on failure). `class Nightly(threading.Thread)(jobs, at=time(0, 15), clock=datetime.now)` with `due(now: datetime) -> bool` (true once per local day at or after `at`; a service started after `at` waits for the next day) and a 30 s check loop calling `jobs.start("nightly")`.
- Produces: `Runtime.weather`, `Runtime.jobs`, `Runtime.weather_summary() -> dict | None` (`{"condition", "label", "temp", "temp_unit"}`).
- Produces routes: `GET /report` (`resolve_range(request.args.get("range"), request.args.get("start"), request.args.get("end"), date.today())`; ValueError → 400 with the message; returns `rt.jobs.page(...)` as `text/html`; RuntimeError → 500 "The report could not be built: ..."), `GET /site/<path:p>` (`send_from_directory(data/site, p)`), `POST /api/report/publish` (needs `{"confirm": true}`; no target → 400 "Set a publish target in Settings first."; already running → 409 "A publish is already running."; else 202), `GET /api/report/status` (`{"running", "last" (status file or null), "nightly", "target"}`), `GET /api/weather` (`{**poller.status, "reading": weather_summary, "location_set": bool}`; `{"state": "not set up", ...}` without a poller). SSE `status` events add `"time"` (Pi local ISO, seconds) and `"weather"` (weather_summary). `GET /api/config` adds `"weather_labels": WEATHER_LABELS`, `"limit": rules.limit(settings)`, `"floor": rules.display_speed(settings.report_floor_mps, settings.unit)`.
- `__main__`: `--secrets` (default `~/speedcam/secrets.json`); with `ha_url` and `ha_token` build `HomeAssistant` and a started `WeatherPoller(ha, lambda: rt.cfg.settings.weather_entity)`; when `lat`/`lon` are unset, a daemon thread calls `ha.location()` (retry every 10 minutes until it works) and saves them with `rt.update_config({"settings": {"lat": .., "lon": ..}})`; start `Jobs` and `Nightly`.

- [ ] **Step 1: Write failing tests:** `tests/test_jobs.py`: `test_start_refuses_while_running` (fake Popen whose `poll()` returns None), `test_start_command_is_niced`, `test_page_returns_stdout_and_raises_on_failure`, `test_nightly_due` (started 2026-12-03 17:00 → not due 17:01 or 12-04 00:14; due 12-04 00:15; after it ran, not due 00:16). `tests/test_web.py`: `test_report_page` (fake jobs returning "<html>ok"), `test_report_bad_range_400`, `test_site_path_traversal_404` (`/site/../config.json`), `test_publish_needs_confirm_and_target` (no confirm 400; no target 400; fake jobs start False → 409; True → 202), `test_report_status`, `test_weather_endpoint_never_leaks_token` (runtime with a poller whose HomeAssistant token is "SECRET"; neither `/api/weather` nor `/api/config` bodies contain it), `test_config_has_limit_floor_and_labels` (`limit == 25`, `floor == 5`), `test_sse_status_has_time`.
- [ ] **Step 2:** Run those files. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the suite. Expected: all pass.
- [ ] **Step 5:** Commit `feat: report routes, publish jobs, nightly timer, weather wiring`.

### Task 13: A+B redesign of the live page

**Files:** Modify `speedcam/static/index.html`, `speedcam/static/style.css`, `speedcam/static/app.js`. Create `tests/test_static.py`.

**Interfaces:**
- Consumes: `/api/config` (`limit`, `floor`, `weather_labels`, new settings, `cal_check`), `/api/weather`, `/api/summary` (Task 5 keys), SSE `status` (`time`, `weather`, `fps`, `objects`), rows with `bbox`, `weather`, `temp`, `temp_unit`, `daypart`.
- Look and behavior (match the approved mockup `visual-style-v2.html`):
  - Header: green guide sign "SPEED CAMERA" (`h1`); center LED panel (`#avg-sign`: yellow plate `#avg-label` "AVG SPEED", amber Doto digits `#avg-num`, `#avg-sub` unit) with the white MIN (`#min-sign`, left, `rotate(-7deg)`, behind) and TOP (`#top-sign`, right, `rotate(7deg)`, behind) signs; tabs `#st-count` (vehicles since boot), `#st-over` ("N% OVER 25 TODAY", yellow), `#st-rate`, `#st-boot`, `#st-health` (green / yellow / red by health status). Dashed yellow lane line under it.
  - LED: on each SSE `detection`, show "YOUR SPEED" and the rounded speed for 3000 ms; if `rounded > limit`, red digits and a blinking "SLOW DOWN" in `#avg-sub`; a newer pass restarts the timer; then back to the average.
  - Live view: yellow frame, browser-only CCTV layer over the image (scanlines, vignette) with four OSD corners: top-left blinking red "● REC" and "CAM 01" (amber "○ NO LINK" while the event stream is down), top-right "NN FPS · N MOVING", bottom-left Pi date and time from `status.time` as `MM-DD-YYYY HH:MM:SS`, bottom-right `58°F CLEAR` from `status.weather` (hidden when null). The drawing canvas stays on top and still works.
  - Recent passes: white speed plate, time, direction arrow (← R→L, → L→R), daypart and weather label with temperature, yellow diamond "+N" for speeders, "low confidence" tag; the thumbnail shows the car box drawn by the page from `bbox` (percent positions over the image).
  - Buttons: Draw hot spot, Clear hot spots, Calibrate, Settings, Report (green, opens `/report` in a new tab), Pi. Panels get green guide-sign headings.
  - Settings adds: speed limit and report floor (display unit, converted like the minimum speed), site title, weather entity, latitude and longitude, days to keep snapshots and speeder snapshots, publish target, nightly publishing checkbox, a Home Assistant line from `/api/weather` ("connected", "not set up", or "error: ..."), and a Calibration check form (date, drove, camera read) saved as `{"cal_check": {...}}`.
  - Clear all confirm text: "Delete every logged detection and snapshot? This also empties the speeder report history, and the next publish will publish an empty report. This cannot be undone."
  - Fonts from `/static/fonts/` only; no Google requests. Works at 400 px wide.

- [ ] **Step 1: Write a failing guard test** `tests/test_static.py`: every id used as `$("...")` in `app.js` exists as `id="..."` in `index.html`; no file in `speedcam/static/` mentions `fonts.googleapis` or `fonts.gstatic`; no `—` in `index.html`, `app.js` or `report-page.js`. Run it. Expected: FAIL (new ids such as `st-over`, `avg-label` not in the page yet).
- [ ] **Step 2:** Implement the markup, styles and script.
- [ ] **Step 3:** Run the suite. Expected: all pass.
- [ ] **Step 4: Look at it.** Update the scratch preview (`/tmp/claude-1000/-mnt-data-git/7e4b857d-8397-49a2-a552-1a73d66a9e80/scratchpad/preview_page.py`: a fake Runtime with sample rows carrying bbox and weather, a fake weather poller, the real snapshot image as the stream, `system_cmd` print-only) and open it in Chrome at 1280x900 and 400x860. Expected: matches the mockup; no console errors; the network list has no Google requests; injecting a 31 mph detection flashes "SLOW DOWN" for about 3 s; drawing a hot spot still works.
- [ ] **Step 5:** Commit `feat: A+B redesign of the live page`.

### Task 14: Web server container files and a local test

**Files:** Create `deploy/web/compose.yml`, `deploy/web/nginx.conf`, `deploy/web/speeders.subfolder.conf`, `deploy/web/README.md`.

**Interfaces:**
- `compose.yml`: service `speedcam-web`, image `nginxinc/nginx-unprivileged:<X.Y.Z>-alpine` pinned to a stable tag published at least two weeks ago (check Docker Hub), `container_name: speedcam-web`, `restart: unless-stopped`, `read_only: true`, `user: "101:101"`, `cap_drop: [ALL]`, `security_opt: ["no-new-privileges:true"]`, `tmpfs: ["/tmp:size=16m"]`, volumes `./site:/usr/share/nginx/html:ro` and `./nginx.conf:/etc/nginx/conf.d/default.conf:ro`, `ports: ["8095:8080"]`, `mem_limit: 64m`, `cpus: 0.5`, `pids_limit: 64`, its own default network, a healthcheck on `http://127.0.0.1:8080/healthz`, json-file logging capped at 10m x 3.
- `nginx.conf` (included inside `http {}`): `limit_req_zone $binary_remote_addr zone=perip:1m rate=30r/s;` then a server on 8080: `server_tokens off; charset utf-8; autoindex off;` only GET and HEAD (others 405); `limit_req zone=perip burst=100 nodelay;`; `location ~ /\. { return 404; }`; `location = /healthz { return 200 "ok"; }`; headers with `always`: `Content-Security-Policy "default-src 'none'; img-src 'self'; style-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"`, `X-Content-Type-Options nosniff`, `Referrer-Policy no-referrer`, `X-Robots-Tag "noindex, nofollow"`; `Cache-Control` `max-age=300` for `.html` and `week/latest.png`, `max-age=604800` for other images, fonts and css (repeat the security headers inside each location that sets headers, since nginx does not inherit `add_header`).
- `speeders.subfolder.conf`: `location = /speeders { return 301 /speeders/; }` and `location ^~ /speeders/ { proxy_pass http://192.168.1.101:8095/; proxy_set_header Host $host; proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for; proxy_set_header X-Forwarded-Proto $scheme; }`, with a comment that it is the temporary home until goldeneaglespeedcam.com.
- `README.md`: what each file is, the mrbubbles setup steps from Task 16, how to remove the route, and how to point a future domain at port 8095.

- [ ] **Step 1:** Write the files.
- [ ] **Step 2: Local test on the desktop.** Build a site from a temp data dir (`build_site`) into `/tmp/.../scratchpad/webtest/site`, copy `compose.yml` and `nginx.conf` beside it, `docker compose -p speedcam-webtest up -d`, then check with curl on `127.0.0.1:8095`: `/` 200 with the CSP, nosniff, X-Robots-Tag headers and no nginx version in `Server`; `HEAD /` 200; `POST /` 405; `/.hidden` 404; `/fonts/` 403 or 404 (no listing); `/nope` 404; `/healthz` 200; the page opens in Chrome with styles and fonts. Then `docker compose -p speedcam-webtest down`.
- [ ] **Step 3:** Commit `feat: hardened static web server and /speeders proxy route`.

### Task 15: Roll out on the Pi

Nothing here touches the real data destructively; the migration backs up the CSV, and a full copy of the data folder is taken first.

- [ ] **Step 1:** Run the suite locally, then `./deploy.sh` and the suite on the Pi. Expected: all pass on both.
- [ ] **Step 2: Home Assistant token.** Seth either creates a non-admin, local-only HA user `speedcam` with a long-lived token, or approves Claude creating it through HA's API (`config/auth/create`, `config/auth_provider/homeassistant/create`, login flow, `auth/long_lived_access_token`). Write `~/speedcam/secrets.json` on the Pi (`{"ha_url": "http://192.168.1.234:8123", "ha_token": "..."}`, mode 600). Expected: `curl` with the token to `/api/states/weather.home` returns the state; the token is nowhere in the repo.
- [ ] **Step 3: Migrate.** `sudo systemctl stop speedcam`; `cp -a ~/speedcam/data ~/speedcam-data-backup-$(date +%F)`; `python3 -m speedcam.migrate`; `sudo systemctl start speedcam`. Expected: the counts printed show the GMT rows fixed, boxes recovered for most old rows, weather filled for rows HA still has; the service is active.
- [ ] **Step 4: Publish key.** On the Pi: `ssh-keygen -t ed25519 -N "" -C speedcam-pi -f ~/.ssh/speedcam_publish`.
- [ ] **Step 5: Check on the Pi.** The live page in Chrome at 1280 and 400 px; the next real passes carry weather, daypart and bbox; `/report?range=7d` renders with crops; Settings shows Home Assistant connected and the location set; `status.dropped` does not jump while `/report` renders (compare before and after three renders).
- [ ] **Step 6:** Update `README.md` (report, public page, weather, publishing, settings, migration, `secrets.json`); commit `docs: report, weather and publishing`.

### Task 16: Roll out on mrbubbles and open /speeders

- [ ] **Step 1: Account and folder.** `sudo useradd -m -s /bin/sh speedcam-pub && sudo passwd -l speedcam-pub`; `sudo mkdir -p /srv/speedcam-web/site && sudo chown shoots:shoots /srv/speedcam-web && sudo chown speedcam-pub:speedcam-pub /srv/speedcam-web/site && sudo chmod 755 /srv/speedcam-web/site`. Install the key acting as the account (sudo's root here cannot write into another user's home): `sudo -u speedcam-pub sh -c 'umask 077; mkdir -p ~/.ssh; cat > ~/.ssh/authorized_keys'` fed the single line `restrict,command="/usr/bin/rrsync -wo /srv/speedcam-web/site" <the Pi's speedcam_publish.pub>`. Expected: `id speedcam-pub` shows no sudo or docker group.
- [ ] **Step 2: Prove the key.** From the Pi: rsync a temp folder holding `marker.txt` to `speedcam-pub@192.168.1.101:` with the publish key (lands in the site folder); `ssh -i ~/.ssh/speedcam_publish speedcam-pub@192.168.1.101 id` is refused; downloading `speedcam-pub@192.168.1.101:marker.txt` is refused. Then remove `marker.txt` (as speedcam-pub on mrbubbles).
- [ ] **Step 3: Container.** Copy `compose.yml` and `nginx.conf` to `/srv/speedcam-web/`; `docker compose -p speedcam-web up -d`. Run the Task 14 curl checks against `192.168.1.101:8095` (the empty site gives 403 or 404 at `/`, which is fine until the first publish).
- [ ] **Step 4: Proxy route.** Copy `speeders.subfolder.conf` into `/storage/RAIDMain/.configs/revprox/nginx/proxy-confs/` as shoots. Run `docker exec letsencrypt nginx -t`; only if it passes, `docker exec letsencrypt nginx -s reload`; if it fails, delete the file at once and report. Expected: `https://uncannyowly.com/` still returns Ghost; `https://uncannyowly.com/speeders` redirects to `/speeders/`.
- [ ] **Step 5: First publish.** POST `{"confirm": true}` to the Pi's `/api/report/publish`, poll `/api/report/status` until it finishes. Expected: ok true; `https://uncannyowly.com/speeders/` shows the report with styles, fonts and crops at desktop and 400 px widths; the response carries the container's headers.
- [ ] **Step 6:** Leave nightly publishing off. Update the memory notes (Pi speed camera, mrbubbles) with the account, folder, port, proxy file and how to remove it.
