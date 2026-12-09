# Repeat Cars Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Gallery window per pass, look-alike search, named repeat cars with a filter, a tally list and flags, and matching that learns from Seth's answers, without costing camera frames while a car is in view.

**Architecture:** A stateless helper process (`python3 -m speedcam.carprints`, nice 19, one OpenCV and BLAS thread) turns a pass's car crop into a 128-number fingerprint (MobileNetV2 cut at its pooling layer, then a fixed PCA). Inside the camera service, a `CarService` thread does everything else: it feeds the helper one car at a time only after the road has been empty for 2 s, stores fingerprints in SQLite, keeps named cars in `data/cars/cars.json`, flags new passes, refits the learning from Seth's answers (kept in memory, rebuilt at start), and answers the Gallery's searches (also only on an empty road) from an in-memory set of the prints whose pictures still exist. The Gallery page gets the window, a look-alikes mode, a Car filter and a Repeat cars list, mostly in a new `cars.js`.

**Departures from the spec's text** (ledgered as rulings at setup): one process owns every car file (the spec had a worker process write prints and flags); refits live in memory, not in a file; a search reads about 2 MB today and about 40 MB at a year's steady state (spec: "a few MB"); names are unique, and a look-alike already in a car can take the searched pass into that car.

**Tech Stack:** Python 3.13 on the Pi (3.14 locally), OpenCV `cv2.dnn` (4.10 on the Pi, 5.1 locally), numpy, sqlite3, PIL, Flask; plain browser JavaScript; pytest; Node for JS harnesses (they skip on the Pi).

**Spec:** docs/superpowers/specs/2026-12-09-repeat-cars-design.md

## Global Constraints

- No new packages on the Pi: `cv2.dnn`, numpy, sqlite3 and PIL only.
- Heavy work (fingerprints, refits, searches) runs only when `rt.road_quiet(QUIET_S)` with `QUIET_S = 2.0`, one car at a time. The model never runs in the camera's process.
- Nothing deletes a pass, a picture or the log. Undoing a tick only removes the label. No delete button.
- Names, matches, flags and tallies stay on the Pi's own pages; `publish.py` never reads `data/cars/`.
- Copy: plain words, no em dashes (test_static checks every page and script). Names reach the page only through `textContent`.
- A pass belongs to at most one car. Names are trimmed, inner spaces collapsed, 1 to 40 characters, and unique ignoring case.
- The camera service's own numpy math uses one BLAS thread (`OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` set before numpy loads), so idle BLAS threads never spin on the cores capture needs.
- Speeding pass: `is_confident(row) and is_speeder(float(shown["speed_mps"]), settings)` (rules.py, corrected speed).
- Data files: `data/cars/cars.json` (named cars, written whole to a `.tmp` then `os.replace`) and `data/cars/prints.sqlite` (fingerprints and flags). If cars.json can't be read, the car features turn off with the reason and the file is never written.
- Look-alike search answers within about 2 s on an empty road.
- Local tests: `V=/tmp/claude-1000/-mnt-data-git/7e4b857d-8397-49a2-a552-1a73d66a9e80/scratchpad/venv/bin/python; $V -m pytest -q -p no:cacheprovider`. Pi tests: rsync to `~/speedcam-next` (excluding `__pycache__`, `.superpowers`, `data`, `config.json`, `secrets.json`) and run `python3 -m pytest -q -p no:cacheprovider` there.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Work on branch `build`.

## Review Focus

1. **The road stays busy for minutes** (wind moving shadows, someone at a parked car): a search must come back "busy" within `SEARCH_WAIT_S` instead of hanging a request, the page retries by itself, and the backlog just waits. Test: Task 7 `test_similar_is_busy_while_the_road_stays_busy`.
2. **A picture pruned or unreadable** between fingerprinting and display: results, car rows and tallies skip it; no 500. Test: Task 7 `test_similar_skips_pictures_that_are_gone`.
3. **The helper dies or hangs mid-job**: the service restarts it with a back-off, skips a pass that failed twice, and capture never notices. Test: Task 6 `test_a_dead_helper_is_restarted_and_a_bad_pass_skipped`.
4. **A damaged cars.json at start** (a hand edit): features off with the reason, file untouched, the rest of the camera fine. Tests: Task 3 `test_a_damaged_file_is_never_overwritten`, Task 8 `test_car_routes_say_why_when_off`.
5. **Odd input from the browser**: names with HTML, blank or 200 characters; snapshot paths like `snaps/../config.json`. Rejected or trimmed, shown as text. Tests: Task 3 `test_names_are_trimmed_and_capped`, Task 8 `test_car_routes_refuse_paths_outside_snaps`.

---

### Task 1: Fingerprint model and helper process

**Files:**

- Create: `speedcam/models/car_features.onnx` (copy of scratchpad `models/mnv2_features.onnx`), `speedcam/models/car_pca.npz` (copy of scratchpad `pca_fit.npz`: `mean` (1280,) float32, `components` (128, 1280) float32), `speedcam/models/README.md`
- Create: `speedcam/carprints.py`
- Test: `tests/test_carprints.py`

**Interfaces:**

- Produces:
  - Constants `MARGIN = 8`, `INPUT = 224`, `GRAY = 124`, `DIMS = 128`, `MIN_BOX_W = 60`, `MODEL`, `PCA` (paths under `speedcam/models/`).
  - `car_crop(img: np.ndarray, bbox: tuple[int, int, int, int], direction: str) -> np.ndarray`: the box plus MARGIN px each side, clamped to the frame, contiguous BGR; mirrored left to right when `direction == "R→L"`. `ValueError` when the box is narrower than MIN_BOX_W.
  - `model_input(crop: np.ndarray) -> np.ndarray`: (1, 3, 224, 224) float32. Longer side scaled to 224 (INTER_AREA), centred on GRAY, BGR to RGB, /255, ImageNet mean (0.485, 0.456, 0.406) and std (0.229, 0.224, 0.225).
  - `class Fingerprinter(model: Path = MODEL, pca: Path = PCA)`, `__call__(crop) -> np.ndarray`: shape (128,), float32, length 1. Order: forward, to length 1, minus `mean`, times `components.T`, to length 1.
  - `main(argv=None) -> int`: the helper. `cv2.setNumThreads(1)`, one Fingerprinter, then per stdin line `{"id": int, "path": str, "bbox": [x, y, w, h], "direction": str}` one stdout line `{"id": id, "vec": [128 floats]}` or `{"id": id, "error": str}`, flushed. Exits 0 at end of input. `if __name__ == "__main__": sys.exit(main())`.
  - `class PrintError(Exception)`, `class PrintDied(Exception)`.
  - `class PrintClient(cmd: list[str] | None = None, timeout_s: float = 20.0)`: `start()`, `fingerprint(path, bbox, direction) -> np.ndarray` (raises PrintError on an error line, PrintDied when the helper has exited or doesn't answer within timeout_s; a timed-out helper is killed), `close()`, property `alive`. Default cmd `["nice", "-n", "19", sys.executable, "-m", "speedcam.carprints"]`, env adds `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, cwd = the package's parent.

- [ ] **Step 1: Copy the model files and write `speedcam/models/README.md`**: source `https://github.com/onnx/models` `validated/vision/classification/mobilenet/model/mobilenetv2-12.onnx`, Apache License 2.0 (repo LICENSE and the model's README); cut with `onnx.utils.extract_model` at `GlobalAveragePool_97`'s output `464`; PCA fit on 2,312 daytime car crops from Dec 4 to 9, 2026 (unit vectors, centred, first 128 components, 88% of the variance).

- [ ] **Step 2: Write the failing tests** in `tests/test_carprints.py`:

```python
def car_picture():  # a grey frame with a lopsided "car", so mirroring shows
	img = np.full((960, 1280, 3), 120, np.uint8)
	img[500:560, 800:960] = (40, 40, 200)
	img[470:500, 820:880] = (200, 200, 200)
	return img

BOX = (800, 470, 160, 90)

def test_car_crop_adds_margin_and_mirrors_right_to_left():
	ltr = car_crop(car_picture(), BOX, "L→R")
	assert ltr.shape == (106, 176, 3)
	assert np.array_equal(car_crop(car_picture(), BOX, "R→L"), ltr[:, ::-1])

def test_car_crop_clamps_at_the_frame_edge():
	assert car_crop(car_picture(), (0, 0, 100, 50), "L→R").shape == (58, 108, 3)

def test_car_crop_refuses_small_boxes():  # people, bikes, pieces of a car split by the tree
	with pytest.raises(ValueError):
		car_crop(car_picture(), (600, 500, 20, 52), "L→R")

def test_model_input_letterboxes_to_224():
	x = model_input(np.zeros((60, 150, 3), np.uint8))
	assert x.shape == (1, 3, 224, 224) and x.dtype == np.float32
	assert x[0, 0, 0, 0] == pytest.approx((124 / 255 - 0.485) / 0.229, abs=1e-5)  # padding is grey

def test_fingerprint_is_128_numbers_of_length_one_and_repeatable():
	fp = Fingerprinter()
	crop = car_crop(car_picture(), BOX, "L→R")
	a, b = fp(crop), fp(crop)
	assert a.shape == (128,) and a.dtype == np.float32 and np.array_equal(a, b)
	assert np.linalg.norm(a) == pytest.approx(1, abs=1e-5)

def test_the_same_car_going_the_other_way_matches():
	fp, img = Fingerprinter(), car_picture()
	ltr = fp(car_crop(img, BOX, "L→R"))
	rtl = fp(car_crop(img[:, ::-1].copy(), (320, 470, 160, 90), "R→L"))
	blue = img.copy()
	blue[500:560, 800:960] = (200, 120, 40)
	assert float(ltr @ rtl) > 0.999 > float(ltr @ fp(car_crop(blue, BOX, "L→R")))

def test_helper_answers_each_line_and_survives_a_bad_one(tmp_path):
	path = tmp_path / "snap.jpg"
	cv2.imwrite(str(path), car_picture())
	c = PrintClient(cmd=[sys.executable, "-m", "speedcam.carprints"])
	c.start()
	try:
		with pytest.raises(PrintError):
			c.fingerprint(tmp_path / "missing.jpg", BOX, "L→R")
		v = c.fingerprint(path, BOX, "L→R")
		assert v.shape == (128,) and np.linalg.norm(v) == pytest.approx(1, abs=1e-4)
	finally:
		c.close()
	assert not c.alive

def test_client_reports_a_dead_helper():
	c = PrintClient(cmd=[sys.executable, "-c", "pass"])
	c.start()
	with pytest.raises(PrintDied):
		c.fingerprint("x.jpg", BOX, "L→R")
```

- [ ] **Step 3: Run** `$V -m pytest -q tests/test_carprints.py`. Expected: collection error, `ModuleNotFoundError: speedcam.carprints`.
- [ ] **Step 4: Implement** the Produces list in `speedcam/carprints.py`. The helper reads pictures with `cv2.imread` (None means an error line). The client reads replies with a `select` timeout on the pipe.
- [ ] **Step 5: Run** the same command. Expected: all pass.
- [ ] **Step 6: Commit** `git add speedcam/models speedcam/carprints.py tests/test_carprints.py && git commit -m "Car fingerprints: MobileNetV2 + PCA in a low-priority helper"`

### Task 2: Road gate and drops while a car is in view

**Files:**

- Modify: `speedcam/runtime.py`, `speedcam/stats.py`, `speedcam/loop.py` (run_capture: `stats.update` and `rt.status`)
- Test: `tests/test_runtime.py`, `tests/test_loop.py`

**Interfaces:**

- Produces:
  - `Runtime.road_busy_at: float` (monotonic time of the newest frame with a tracked object; starts at `float("-inf")`), `Runtime.cars = None` (the CarService, set by `__main__`).
  - `Runtime.road_quiet(quiet_s: float, now: float | None = None) -> bool`: True when `status["objects"] == 0` and `now - road_busy_at >= quiet_s` (now defaults to `time.monotonic()`).
  - `FrameStats.update(t_ns: int, busy: bool = False)` and `FrameStats.dropped_busy`: drops in a gap that started on a frame with a tracked object.
  - `rt.status` gains `"dropped_busy"`. run_capture passes the previous frame's busy flag to `stats.update` and sets `rt.road_busy_at = clock()` on frames with objects.

- [ ] **Step 1: Write the failing tests:**

```python
# tests/test_runtime.py
def test_road_quiet_needs_no_object_for_quiet_s(tmp_path):
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))
	assert rt.road_quiet(2.0, now=100.0)
	rt.road_busy_at = 99.0
	assert not rt.road_quiet(2.0, now=100.0) and rt.road_quiet(2.0, now=101.0)
	rt.status["objects"] = 1
	assert not rt.road_quiet(2.0, now=500.0)

# tests/test_loop.py
def test_frame_stats_counts_drops_while_a_car_is_in_view():
	s = FrameStats(10)
	s.update(0)
	s.update(100_000_000, busy=True)
	s.update(400_000_000, busy=True)  # 2 lost, car in view
	s.update(700_000_000)  # 2 lost, road empty
	assert s.dropped == 4 and s.dropped_busy == 2

def test_capture_marks_the_road_busy(tmp_path):
	rt = runtime(tmp_path)
	run_capture(rt, make_frames([Obj(-100, 450, 500)], 190), threading.Event())
	assert rt.road_busy_at > float("-inf") and rt.status["dropped_busy"] == 0
```

- [ ] **Step 2: Run** `$V -m pytest -q tests/test_runtime.py tests/test_loop.py`. Expected: the three new tests fail (`AttributeError` / `TypeError`).
- [ ] **Step 3: Implement** the Produces list.
- [ ] **Step 4: Run** the same command. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "Road gate for background work; count drops while a car is in view"`

### Task 3: Named cars file

**Files:**

- Create: `speedcam/carbook.py`
- Test: `tests/test_carbook.py`

**Interfaces:**

- Produces:
  - `NAME_MAX = 40`; `class CarBookError(ValueError)`; `class CarConflict(CarBookError)`.
  - `@dataclass(frozen=True) class Car: id: int; name: str; passes: tuple[str, ...]; dismissed: tuple[str, ...]; flag_yes: tuple[str, ...]`.
  - `class CarBook(path: Path)`: loads at start (missing file: empty; bad JSON or shape: `CarBookError`, file untouched). One lock. Saves `{"version": 1, "next_id": n, "cars": [{"id", "name", "passes", "dismissed", "flag_yes"}]}` after every change.
    - `version: int` (0 after load, +1 per change), `cars() -> list[Car]` (cars with at least one pass, by id), `get(car_id) -> Car | None`, `car_of(snapshot) -> Car | None`.
    - `tick(snapshot, car_id=None, name=None, query=None, via_flag=False) -> Car`: without car_id, `name` (required) picks the car with that name ignoring case, or makes a new one; `query` (when given and in no car) joins first, then `snapshot`. A snapshot in another car: `CarConflict`. Already in this car: no change. Removes it from this car's `dismissed`; `via_flag` also adds it to `flag_yes`.
    - `untick(snapshot) -> Car | None` (the car it left; also leaves `flag_yes`), `rename(car_id, name) -> Car` (another car with that name ignoring case: `CarConflict("Another car is already called {name}.")`), `dismiss(snapshot, car_id) -> Car` (`CarBookError` if the snapshot is in that car).
    - `clean_name(name) -> str`: strip, collapse inner whitespace; empty or over NAME_MAX: `CarBookError`.

- [ ] **Step 1: Write the failing tests:**

```python
def test_first_tick_makes_a_named_car_with_the_searched_pass(tmp_path):
	b = CarBook(tmp_path / "cars" / "cars.json")
	car = b.tick("snaps/d/b.jpg", name="  blue   FJ ", query="snaps/d/a.jpg")
	assert car.name == "blue FJ" and car.passes == ("snaps/d/a.jpg", "snaps/d/b.jpg")
	assert CarBook(tmp_path / "cars" / "cars.json").car_of("snaps/d/a.jpg").id == car.id

def test_a_pass_belongs_to_one_car(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	b.tick("a", name="blue FJ")
	truck = b.tick("b", name="red truck")
	with pytest.raises(CarConflict):
		b.tick("a", car_id=truck.id)
	b.untick("a")
	assert b.tick("a", car_id=truck.id).passes == ("b", "a")

def test_untick_only_removes_the_label(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	fj = b.tick("a", name="blue FJ")
	assert b.untick("a").id == fj.id and b.cars() == [] and b.get(fj.id).name == "blue FJ"

def test_flag_answers_are_kept(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	fj = b.tick("a", name="blue FJ")
	b.dismiss("x", fj.id)
	fj = b.tick("x", car_id=fj.id, via_flag=True)
	assert fj.flag_yes == ("x",) and fj.dismissed == ()
	with pytest.raises(CarBookError):
		b.dismiss("a", fj.id)

def test_names_are_trimmed_and_capped(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	for bad in ("", "   ", "x" * 41, "y" * 200):
		with pytest.raises(CarBookError):
			b.tick("a", name=bad)
	assert b.tick("a", name="<b>FJ</b>").name == "<b>FJ</b>"  # kept as text; the page shows it with textContent

def test_a_damaged_file_is_never_overwritten(tmp_path):
	p = tmp_path / "cars.json"
	p.write_text("{oops")
	with pytest.raises(CarBookError):
		CarBook(p)
	assert p.read_text() == "{oops"

def test_names_are_unique_ignoring_case(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	fj = b.tick("a", name="Blue FJ")
	assert b.tick("b", name="blue fj").id == fj.id  # typing a known name adds to that car
	truck = b.tick("c", name="red truck")
	with pytest.raises(CarConflict):
		b.rename(truck.id, "BLUE FJ")

def test_version_counts_changes(tmp_path):
	b = CarBook(tmp_path / "cars.json")
	b.tick("a", name="FJ")
	b.rename(b.car_of("a").id, "blue FJ")
	assert b.version == 2
```

- [ ] **Step 2: Run** `$V -m pytest -q tests/test_carbook.py`. Expected: `ModuleNotFoundError: speedcam.carbook`.
- [ ] **Step 3: Implement** the Produces list.
- [ ] **Step 4: Run** the same command. Expected: all pass.
- [ ] **Step 5: Commit** `git add speedcam/carbook.py tests/test_carbook.py && git commit -m "Named cars file: ticks, names, flag answers"`

### Task 4: Fingerprint store

**Files:**

- Create: `speedcam/carindex.py`
- Test: `tests/test_carindex.py`

**Interfaces:**

- Produces: `class PrintIndex(path: Path)`: SQLite (`check_same_thread=False`, one lock), tables `prints(snapshot TEXT PRIMARY KEY, vec BLOB NOT NULL)` and `flags(snapshot TEXT PRIMARY KEY, car INTEGER NOT NULL, score REAL NOT NULL)`. Only the set of printed snapshots is held in memory; vectors are read from the file when asked for (the CarService keeps its own search set).
  - `has(snapshot) -> bool`, `add(snapshot, vec)` (128 float32 as a 512-byte blob; replaces), `count -> int`.
  - `matrix(snapshots=None) -> tuple[list[str], np.ndarray]`: the given snapshots that have prints (all when None, in the order added) and an (n, 128) float32 array. Rows whose blob isn't 512 bytes are skipped.
  - `vectors(snapshots) -> dict[str, np.ndarray]` (only those present).
  - `set_flag(snapshot, car_id, score)`, `clear_flag(snapshot)`, `flags() -> dict[str, tuple[int, float]]`.

- [ ] **Step 1: Write the failing tests:**

```python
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
```

- [ ] **Step 2: Run** `$V -m pytest -q tests/test_carindex.py`. Expected: `ModuleNotFoundError`.
- [ ] **Step 3: Implement** the Produces list.
- [ ] **Step 4: Run** the same command. Expected: all pass.
- [ ] **Step 5: Commit** `git add speedcam/carindex.py tests/test_carindex.py && git commit -m "Fingerprint store: SQLite, held in memory"`

### Task 5: Learning from Seth's answers

**Files:**

- Create: `speedcam/carlearn.py`
- Test: `tests/test_carlearn.py`

**Interfaces:**

- Produces:
  - Constants `TOP = 10`, `MIN_CARS = 5`, `MIN_GAIN = 0.05`, `SHRINK_N0 = 64`, `DISTRACTORS = 2000`, `FLAG_START = 0.65`, `FLAG_NEIGHBOURS = 2`, `FLAG_PRECISION = 0.8`, `FLAG_MIN_ANSWERS = 10`. FLAG_START was measured on 2,312 real daytime passes with 4 known cars named: 0.65 still flags 8 of the 11 held-out same-car passes (as 0.45 does) while flagging 7 other passes in six days instead of 12 at 0.55 and 14 at 0.5.
  - `unit(X) -> np.ndarray` (rows to length 1; zero rows stay zero).
  - `fit_street(groups: list[np.ndarray]) -> np.ndarray | None`: within-car whitening from the groups with 2+ rows; None when there are none:
    ```
    D = rows of (g - g.mean(0)) for each g with len(g) >= 2;  n = sum(len(g) - 1)
    Sw = D.T @ D / n;  a = SHRINK_N0 / (SHRINK_N0 + n)
    Sw = (1 - a) * Sw + a * (trace(Sw) / 128) * I
    w, V = eigh(Sw);  return V @ diag(1 / sqrt(w)) @ V.T
    ```
  - `apply(T, X) -> np.ndarray`: `unit(X @ T)`, or X itself when T is None.
  - `best_match(refs, X) -> np.ndarray`: for each row of X, its highest dot product with any row of refs.
  - `replay(groups, distractors, learned: bool) -> tuple[int, int]`: for each car with 2+ rows, T = `fit_street` of the *other* cars when learned (None otherwise); the pool is every car's rows plus the distractors, through T; each of that car's rows ranks the pool (itself left out) and scores a hit when another row of its car is among the TOP best. Returns (hits, total rows tested).
  - `@dataclass(frozen=True) class Street: T: np.ndarray | None; plain: tuple[int, int]; learned: tuple[int, int] | None`.
  - `learn_street(groups, distractors) -> Street`: fewer than MIN_CARS cars with 2+ rows: `Street(None, replay(plain), None)`. Otherwise both replays; `T = fit_street(groups)` only when the learned hit rate is at least the plain rate plus MIN_GAIN.
  - `tune_threshold(answers: list[tuple[float, bool]], start=FLAG_START) -> float`: under FLAG_MIN_ANSWERS answers: start. Otherwise the lowest answer score t at which answers scoring t or more are right FLAG_PRECISION of the time or better; when no score qualifies, just above the highest score (flags off until answers improve).
  - `flag_for(sims, owners, dismissed_best: dict[int, float], threshold) -> tuple[int, float] | None`: among the FLAG_NEIGHBOURS highest `sims`, the first whose `owners[i]` is a car c with `sims[i] >= threshold` and `sims[i] > dismissed_best.get(c, -1)` gives `(c, sims[i])`.
  - `progress(street: Street, flag_answers: list[bool]) -> str | None`: None when `street.plain[1] == 0`; else the spec's line, `f"Of your confirmed passes, {h} of {n} come up in the first {TOP} look-alikes of their car."` (from `street.learned` when T is set, else `street.plain`) plus, with flag answers, `f" Flags: {right} of the last {k} were right."` over the last 10.

- [ ] **Step 1: Write the failing tests:**

```python
def street(seed, cars=8, per=4, light=5.0, spread=0.05, size=0.2):
	"""Made-up fingerprints: cars differ a little; every pass also slides along one shared 'light'
	direction much more than cars differ, as sun and shade do."""
	rng = np.random.default_rng(seed)
	light_dir = unit(rng.normal(size=(1, 128)))[0]
	def passes(n, centre):
		return unit(centre + spread * rng.normal(size=(n, 128)) + light * rng.normal(size=(n, 1)) * light_dir)
	groups = [passes(per, size * rng.normal(size=128)) for _ in range(cars)]
	return groups, passes(300, np.zeros(128))

def test_learning_the_street_switches_on_when_it_ranks_better():
	groups, others = street(0)
	s = learn_street(groups, others)
	assert s.T is not None and s.learned[0] / s.learned[1] >= s.plain[0] / s.plain[1] + MIN_GAIN

def test_learning_stays_off_with_too_few_cars():
	groups, others = street(1, cars=MIN_CARS - 1)
	assert learn_street(groups, others).T is None

def test_labels_that_mean_nothing_leave_it_off():
	groups, others = street(2, cars=40)
	mixed = np.concatenate(groups)[np.random.default_rng(3).permutation(160)]
	assert learn_street([mixed[i:i + 4] for i in range(0, 160, 4)], others).T is None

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
```

- [ ] **Step 2: Run** `$V -m pytest -q tests/test_carlearn.py`. Expected: `ModuleNotFoundError`.
- [ ] **Step 3: Implement** the Produces list (numpy only).
- [ ] **Step 4: Run** the same command. Expected: all pass. If `street(0)` doesn't switch on or `street(2)` does, check the algorithm against the Produces block before touching the test data; ledger any change to the made-up street.
- [ ] **Step 5: Commit** `git add speedcam/carlearn.py tests/test_carlearn.py && git commit -m "Car matching learns from confirmed passes, only when it ranks better"`

### Task 6: CarService work loop

**Files:**

- Create: `speedcam/carservice.py`, `tests/carfakes.py` (test helpers that Task 7 and 8 tests import)
- Test: `tests/test_carservice.py`

**Interfaces:**

- Consumes: `PrintClient`, `PrintError`, `PrintDied`, `MIN_BOX_W` (Task 1); `rt.road_quiet`, `rt.store` (Task 2); `CarBook`, `CarBookError` (Task 3); `PrintIndex` (Task 4); `learn_street`, `apply`, `best_match`, `tune_threshold`, `flag_for`, `progress`, `Street`, `DISTRACTORS`, `FLAG_START`, `FLAG_NEIGHBOURS` (Task 5).
- Produces:
  - Constants `QUIET_S = 2.0`, `SEARCH_WAIT_S = 3.0`, `RESULTS_MAX = 200`, `REFIT_EVERY_S = 60.0`, `SCAN_EVERY_S = 30.0`, `TRIES = 2`, `BACKOFF_S = (5, 30, 120, 600)`.
  - `class CarService(threading.Thread)(rt, data_dir: Path, client_factory=PrintClient, clock=time.monotonic)`, daemon thread. Data under `data_dir / "cars"`. A `CarBookError` at start sets `available = False` and `problem = f"The repeat cars file {path} can't be read ({e}). Nothing was changed."`; otherwise `available = True`, `problem = None`. Attributes later tasks read: `book`, `index`, `street` (a `Street`; plain `(0, 0)` before the first refit), `threshold` (FLAG_START at first), `progress_line`.
  - The search set (in memory, one lock shared with Task 7): every print whose picture exists plus every print of a pass in a car, in the street space (`apply(street.T, ...)`), with its snapshot names. Rebuilt at each refit; a new print is appended.
  - The picture list: `data/snaps/<day>/*.jpg` read once at start and again when the date changes (a date change also makes a refit due); new passes found by the scan are added.
  - `step() -> str`, one unit of work. Returns `"off"` when not available, `"busy"` unless `rt.road_quiet(QUIET_S)`, `"waiting"` while a restart back-off runs; otherwise the first of these that has work:
    1. A refit when due: never run yet, or `book.version` changed and REFIT_EVERY_S has passed since the last one. Returns `"refit"`.
    2. Asked passes (`ask(snapshot)`, oldest ask first), then new passes (today's and yesterday's rows, read again at most every SCAN_EVERY_S, newest first), then the backlog (all other rows whose pictures exist, newest first, listed at start). One fingerprint per step: `"print"`, or `"failed"` when it raised.
    3. Otherwise `"idle"`.
  - A pass is fingerprinted when its picture exists and its box is at least MIN_BOX_W wide (otherwise it's set aside for good, and so is a row without a usable box). After `index.add` the pass joins the search set and gets `recheck`ed.
  - `recheck(snapshot)`: the flag check for one stored print. Neighbours = the FLAG_NEIGHBOURS best of the search set (itself left out); owners = `book.car_of`; `dismissed_best[c]` = its best match to car c's dismissed passes; `flag_for(..., self.threshold)`; a result is stored with `index.set_flag`. Answers don't call it: flags come only when a pass is fingerprinted (the spec: cars named later find older passes through Find similar).
  - Failures: `PrintError` counts a failure for that pass (tried again later, set aside after TRIES). `PrintDied` also counts one, closes the client, and the next start waits `BACKOFF_S[k]` (k = restarts in a row, capped at the last; a good print resets k).
  - `run()`: returns at once when not available; else `step()` in a loop until `stop()`, sleeping 0.25 s after anything but `"print"` and `"refit"`. An exception in a step is logged and the loop goes on. `stop()` sets the stop flag and closes the client.
  - `ask(snapshot)`.
  - Refit: groups = each car's confirmed passes that have prints; distractors = up to DISTRACTORS prints in no car (sample with `np.random.default_rng(0)` from the sorted names); `street = learn_street(groups, distractors)`. Flag answers, each scored as `best_match` against that car's *other* confirmed passes in the new street space: `flag_yes` and other ticked passes are right; `dismissed` passes and other cars' passes are wrong. `threshold = tune_threshold(answers)`; `progress_line = progress(street, [True for each flag_yes] + [False for each dismissed], in the book's order)`. Then the search set is rebuilt.

- [ ] **Step 1: Write the failing tests.** Helpers in `tests/carfakes.py`:
  - `Clock` (attribute `t`, callable), `vec(seed)` (as in Task 4), `S(n)` = `f"snaps/2026-12-03/12000{n}_000000_{n}.jpg"`.
  - `FakeClient(vectors, dies_on)`: `start()` counts `starts` and sets `alive`; `fingerprint(path, bbox, direction)` records `Path(path)` in `calls`, raises `PrintDied` (and clears `alive`) for names in `dies_on`, else returns `vectors[name]` or `vec(n)` for pass n; `close()` clears `alive`.
  - `service(tmp_path, passes, mps=None, dirs=None, bbox=None, vectors=None, dies_on=())` returns `(svc, client, clock)`: a Runtime over `DetectionStore(tmp_path / "data")`, pass n added with `store.add(replace(det(second=n, track_id=n, mps=mps[n]), label=dirs[n], bbox=bbox or (500, 400, 80, 60)), "mph")` (`det` as in `tests/test_store.py`), and `CarService(rt, tmp_path / "data", client_factory=lambda: client, clock=clock)`.
  - `run_until_idle(svc)` steps until `"idle"` (at most 50) and returns the results; `printed_service(...)` is `service(...)` then `run_until_idle`.

```python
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
	assert client.starts == TRIES + 1

def test_a_new_pass_like_a_named_car_is_flagged(tmp_path):
	close = unit(np.stack([vec(7), vec(7) + 0.05 * vec(8)]))  # carlearn.unit; passes 1 and 2 look alike, pass 0 doesn't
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
```

- [ ] **Step 2: Run** `$V -m pytest -q tests/test_carservice.py`. Expected: `ModuleNotFoundError: speedcam.carservice`.
- [ ] **Step 3: Implement** the Produces list. The helper call runs outside the lock; everything that reads or changes the search set, street or flags holds it.
- [ ] **Step 4: Run** the same command. Expected: all pass.
- [ ] **Step 5: Commit** `git add speedcam/carservice.py tests/test_carservice.py && git commit -m "Car service: prints passes one at a time on an empty road, flags, refits"`

### Task 7: CarService searches, car rows and tallies

**Files:**

- Modify: `speedcam/carservice.py`
- Test: `tests/test_carservice.py`

**Interfaces:**

- Consumes: Task 6; `display_speed`, `is_confident`, `is_speeder` (rules.py); `DIRECTIONS` as `/api/gallery` uses it (`"L→R"`, `"R→L"`).
- Produces (rows are copies of `store.shown(row)` with `"car"` and `"flag"` added, each `{"id", "name"}` or None):
  - `labels(snapshots: list[str]) -> dict[str, dict]`: `{snapshot: {"car": ..., "flag": ...}}`. A flag shows only while the pass is in no car, isn't dismissed for that car, and the car still has passes.
  - `similar(snapshot: str, min_speed: int = 0, way: str = "") -> dict`:
    - `{"state": "unknown"}` when the pass or its picture is missing; `{"state": "small"}` when its box is missing or under MIN_BOX_W.
    - `{"state": "waiting", "missing": n}` when it has no print yet (it's asked first).
    - `{"state": "busy"}` when the road isn't quiet within SEARCH_WAIT_S. This wait uses real time (`time.monotonic`, `time.sleep(0.1)`), not the injected clock.
    - Otherwise `{"state": "ready", "rows": [...], "missing": n, "car": {"id", "name"} | None}`: refs = every printed pass of the searched pass's car (or the pass itself), in the street space; candidates = the search set minus the refs' passes and that car's dismissed passes; ranked by `best_match(refs, candidates)`; walked in order (rows through `store.find`) keeping those whose picture still exists, whose shown speed in the display unit is at least `min_speed`, and whose direction is `way` when given, up to RESULTS_MAX. `missing` = passes in the picture list with usable boxes that have no print and aren't set aside.
  - `car_rows(car_id: int) -> list[dict]`: that car's passes whose pictures exist, newest first.
  - `repeat_cars() -> dict`: `{"cars": [...], "progress": progress_line}`; each car `{"id", "name", "passes", "speeding", "fastest", "last_seen", "usually", "picture"}`:
    - `passes`: every pass in the car, pictures or not. `speeding`: by the Global Constraints rule.
    - `fastest`: highest shown speed of its confident passes, display unit, int, or None.
    - `last_seen`: newest pass time (ISO). `picture`: newest pass whose picture exists, or None.
    - `usually`: the 2-hour span starting on the hour with the most passes (ties: earliest), then the direction: `"2-4 PM, eastbound"`, `"10 AM-12 PM, both ways"`, `"12-2 PM, westbound"` (eastbound = L→R, westbound = R→L; "both ways" unless one direction has two thirds or more).
    - Sorted by speeding, then passes (both most first), then name.
  - Answers, each also clearing that pass's flag: `tick(snapshot, car_id=None, name=None, query=None, via_flag=False) -> Car`, `untick(snapshot) -> Car | None`, `rename(car_id, name) -> Car`, `dismiss(snapshot, car_id) -> Car`.

- [ ] **Step 1: Write the failing tests** (Task 6's helpers, plus `ranked(n)` in `tests/carfakes.py`: a `vectors` dict `{"120001_000000_1.jpg": ..., ...}` vectors built so pass 0's look-alikes come in a known order: pass n's vector is `unit(e0 + k_n * e_n)` with k growing with n):

```python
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
```

- [ ] **Step 2: Run** `$V -m pytest -q tests/test_carservice.py`. Expected: the new tests fail (`AttributeError`).
- [ ] **Step 3: Implement** the Produces list.
- [ ] **Step 4: Run** the same command. Expected: all pass.
- [ ] **Step 5: Commit** `git commit -am "Car service: look-alikes, car rows, repeat car tallies, answers"`

### Task 8: Routes and wiring

**Files:**

- Create: `speedcam/web_cars.py`
- Modify: `speedcam/web.py` (call `register_car_routes`; `/api/gallery` gains `car=` and labels), `speedcam/__main__.py` (one BLAS thread; start and stop the CarService), `README.md` (a Repeat cars section; the models notice)
- Test: `tests/test_web_cars.py`, `tests/test_publish.py`, `tests/test_main.py`

**Interfaces:**

- Consumes: Task 7's CarService methods; `CarBookError`, `CarConflict` (Task 3); `tests/carfakes.py` (Task 6); web.py's `_snap_file`; `render.crop_box`.
- Produces: `register_car_routes(app, rt, snap_file: Callable[[str], str | None]) -> None` with:
  - `GET /api/similar?snapshot=&min=&dir=&page=&per=`: `similar()` paged like `/api/gallery` (`rows, total, page, pages, per`, plus `state`, `missing`, `car`). Not ready: 200 with the state (and `missing`) alone. Bad paging or filter: 400 `"Bad gallery filter."`.
  - `GET /api/cars`: `repeat_cars()`.
  - `POST /api/cars/tick {snapshot, car?, name?, query?, via?: "flag"}`, `POST /api/cars/untick {snapshot}`, `POST /api/cars/rename {car, name}`, `POST /api/cars/dismiss {snapshot, car}`. Each answers `{"car": {"id", "name"} | None}`. Body not a JSON object, or a field of the wrong type (`car` an int, the rest strings): 400. `CarConflict`: 409 with its message. Other `CarBookError`: 400 with its message. `snapshot` and `query` must pass `snap_file` (404 otherwise), except for untick.
  - `GET /carcrop/<path:p>`: the picture around the car's box (`render.crop_box(bbox)`), resized to 480 px wide, JPEG quality 82, `Cache-Control: max-age=604800, immutable`; 404 without picture, row or box.
  - With `rt.cars` None or not available: 503 `{"error": problem or "Repeat cars aren't available."}`.
  - `/api/gallery?car=<id>` ignores day and hours, keeps min/dir/paging over `car_rows(id)` (an unknown car has no rows); every gallery row (both modes) gets `"car"` and `"flag"` from `labels()`, both None when the service is off.
  - `__main__`: `os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")` and the same for `OMP_NUM_THREADS`, after the stdlib imports and before the first `from .` import; after the Runtime is made, `rt.cars = CarService(rt, <the data dir>)` and `start()`; `rt.cars.stop()` after the web server shuts down.

- [ ] **Step 1: Write the failing tests:**

```python
# tests/test_web_cars.py
@pytest.fixture
def app_cars(tmp_path):
	svc, _, _ = printed_service(tmp_path, passes=3, vectors=ranked(3))
	svc.rt.cars = svc
	return create_app(svc.rt).test_client(), svc

def test_similar_route_pages_results(app_cars):
	c, _ = app_cars
	got = c.get(f"/api/similar?snapshot={S(0)}&per=25").get_json()
	assert got["state"] == "ready" and [r["snapshot"] for r in got["rows"]] == [S(1), S(2)]
	assert (got["total"], got["page"], got["pages"], got["car"]) == (2, 1, 1, None)
	assert got["rows"][0]["car"] is None and got["rows"][0]["flag"] is None
	assert c.get(f"/api/similar?snapshot={S(0)}&per=7").status_code == 400

def test_answers_round_trip(app_cars):
	c, _ = app_cars
	r = c.post("/api/cars/tick", json={"snapshot": S(1), "name": "blue FJ", "query": S(0)})
	assert r.status_code == 200 and r.get_json()["car"]["name"] == "blue FJ"
	car = r.get_json()["car"]["id"]
	assert [x["name"] for x in c.get("/api/cars").get_json()["cars"]] == ["blue FJ"]
	day = {x["snapshot"]: x for x in c.get("/api/gallery?day=2026-12-03").get_json()["rows"]}
	assert day[S(1)]["car"] == {"id": car, "name": "blue FJ"}
	assert c.post("/api/cars/rename", json={"car": car, "name": "FJ"}).get_json()["car"]["name"] == "FJ"
	assert c.post("/api/cars/dismiss", json={"snapshot": S(2), "car": car}).status_code == 200
	c.post("/api/cars/untick", json={"snapshot": S(1)})
	c.post("/api/cars/untick", json={"snapshot": S(0)})
	assert c.get("/api/cars").get_json()["cars"] == []

def test_tick_conflict_is_409(app_cars):
	c, _ = app_cars
	c.post("/api/cars/tick", json={"snapshot": S(1), "name": "blue FJ"})
	other = c.post("/api/cars/tick", json={"snapshot": S(2), "name": "red truck"}).get_json()["car"]["id"]
	r = c.post("/api/cars/tick", json={"snapshot": S(1), "car": other})
	assert r.status_code == 409 and "blue FJ" in r.get_json()["error"]

def test_bad_answers_are_400(app_cars):
	c, _ = app_cars
	for body in ([], {"snapshot": 5, "name": "x"}, {"snapshot": S(1)}, {"snapshot": S(1), "name": " "}, {"snapshot": S(1), "name": "x" * 41}):
		assert c.post("/api/cars/tick", json=body).status_code == 400
	assert c.post("/api/cars/tick", data="nope", content_type="application/json").status_code == 400
	assert c.post("/api/cars/rename", json={"car": "1", "name": "x"}).status_code == 400

def test_car_routes_refuse_paths_outside_snaps(app_cars):
	c, _ = app_cars
	for p in ("snaps/../config.json", "/etc/passwd", "data/detections.csv"):
		assert c.post("/api/cars/tick", json={"snapshot": p, "name": "x"}).status_code == 404
		assert c.get("/carcrop/" + p).status_code == 404

def test_car_routes_say_why_when_off(tmp_path):
	(tmp_path / "data" / "cars").mkdir(parents=True)
	(tmp_path / "data" / "cars" / "cars.json").write_text("{oops")
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))
	rt.store.add(det(), "mph")
	rt.cars = CarService(rt, tmp_path / "data", client_factory=FakeClient)
	c = create_app(rt).test_client()
	r = c.get("/api/cars")
	assert r.status_code == 503 and "can't be read" in r.get_json()["error"]
	assert (tmp_path / "data" / "cars" / "cars.json").read_text() == "{oops"
	row = c.get("/api/gallery?day=2026-12-03").get_json()["rows"][0]
	assert row["car"] is None and row["flag"] is None

def test_gallery_car_mode_spans_days(app_cars):
	c, svc = app_cars
	later = svc.rt.store.add(replace(det(track_id=9), time=datetime(2026, 12, 4, 9, 0, 0)), "mph")["snapshot"]
	car = c.post("/api/cars/tick", json={"snapshot": later, "name": "FJ", "query": S(0)}).get_json()["car"]["id"]
	got = c.get(f"/api/gallery?car={car}&per=25").get_json()
	assert [r["snapshot"] for r in got["rows"]] == [later, S(0)] and got["total"] == 2
	assert c.get(f"/api/gallery?car={car}&min=99&per=25").get_json()["rows"] == []
	assert c.get("/api/gallery?car=999&per=25").get_json()["rows"] == []

def test_carcrop_is_a_cached_jpeg(app_cars):
	c, _ = app_cars
	r = c.get("/carcrop/" + S(0))
	assert r.status_code == 200 and r.mimetype == "image/jpeg" and "immutable" in r.headers["Cache-Control"]
	assert Image.open(io.BytesIO(r.data)).width == 480

# tests/test_publish.py (with that file's own fixtures for the data folder, settings and day)
def test_the_public_site_never_has_car_names(...):
	# write data/cars/cars.json holding a car named "zzblueFJzz" with one of the fixture's passes, build the site,
	# then no file under the site folder contains "zzblueFJzz"

# tests/test_main.py
def test_the_service_uses_one_blas_thread():
	src = (Path(speedcam.__file__).parent / "__main__.py").read_text()
	first_local_import = src.index("\nfrom .")
	assert -1 < src.find('setdefault("OPENBLAS_NUM_THREADS", "1")') < first_local_import
	assert -1 < src.find('setdefault("OMP_NUM_THREADS", "1")') < first_local_import
```

- [ ] **Step 2: Run** `$V -m pytest -q tests/test_web_cars.py tests/test_publish.py tests/test_main.py`. Expected: the new tests fail (404s, `ModuleNotFoundError`, the BLAS line missing); the publish guard may already pass (publish never reads `data/cars/`), and stays as a guard.
- [ ] **Step 3: Implement** the Produces list; README section in plain words (what the window, Find similar, naming, flags and the matching line do; that it runs only on an empty road; that names stay on the Pi).
- [ ] **Step 4: Run** the whole suite `$V -m pytest -q -p no:cacheprovider`. Expected: all pass.
- [ ] **Step 5: Commit** `git add -A speedcam tests README.md && git commit -m "Repeat cars: routes, car filter in the gallery API, service wiring"`

### Task 9: Gallery page

**Files:**

- Create: `speedcam/static/cars.js`, `tests/js/cars_harness.mjs`, `tests/test_cars_js.py`
- Modify: `speedcam/static/gallery.html`, `speedcam/static/gallery.js`, `speedcam/static/cards.js`, `speedcam/static/style.css`, `tests/test_static.py`, `tests/js/gallery_harness.mjs`, `tests/test_gallery_js.py`

**Interfaces:**

- Consumes: Task 8's routes and row fields.
- Produces:
  - `cards.js`: `detItem(row, isNew, src, opts = {})`. With `opts.onOpen`, a plain click on the picture calls `opts.onOpen(row)` instead of opening the stamped picture (the link stays for middle-click and new tabs). `opts.extra` (an element) is appended to the card's text.
  - `gallery.js`: `gal.mode` is `{}` (day), `{car: id}` or `{similar: snapshot}`; `galleryShow(mode)` sets it, goes to page 1 and loads. URLs: day as now; car `/api/gallery?car=&min=&dir=&page=&per=`; similar `/api/similar?snapshot=&min=&dir=&page=&per=`. A reply with `state` `waiting` or `busy` loads again after 2 s if it's still the newest request. Day, From and To are disabled outside day mode. Cards come from `globalThis.galleryCard(row, mode)` when defined, else `detItem(row, false, "/thumb/" + row.snapshot)`; after each reply `globalThis.galleryLoaded?.(data, mode)`. Hooks are looked up on `globalThis`, so gallery.js still runs alone in the Node harness.
  - `cars.js` (loaded after gallery.js), ids added to `gallery.html`:
    - `gal-car` (Car filter: "Any car", then "name (passes)"; choosing one calls `galleryShow({car})`, "Any car" `galleryShow({})`).
    - `cars` section with `car-list` (rows: crop, name, passes, speeding, fastest, last seen, usually; a click picks that car in `gal-car`), `car-progress` (the progress line), empty text "No repeat cars yet. Open a picture and use Find similar to start one."
    - `car-win` (a `<dialog>`): `car-win-pic` (`/carcrop/`), `car-win-info` (speed, arrow, over-limit, min and peak, time, way name, conditions, `tallyText(car)` when in a car, the flag question with Yes and No when open), buttons `car-win-find` "Find similar", `car-win-full` "Full picture" (`/view/`, new tab), `car-win-remind` "Print reminder" (shown by the card's rule), `car-win-not` "Not this car" (in a car; unticks), `car-win-close`.
    - `car-bar` (look-alikes mode): `car-bar-title` "Look-alikes of {time}", `car-name` (label "Same car as:", with `<datalist id="car-names">` of the current names; shows the car's name when the searched pass is in one, and a change then renames), `car-back` "Back to gallery", `car-msg` (`stateText(data)`, or an error from the server).
    - Look-alike cards: the `/carcrop/` picture (opens the window), speed, arrow, time, and the Same car control from `sameCarState(rowCar, barCar)` (barCar = the searched pass's car):
      - `"in"` (same car): a checked "Same car" box; unchecking unticks that pass.
      - `"free"` (in no car): an unchecked box; checking ticks it into barCar, or with no car yet needs a name in `car-name` (else "Name this car first." in `car-msg` and the box unchecks) and ticks with that name and `query` = the searched pass.
      - `"join"` (in a car, searched pass in none): an unchecked "Same car ({name})" box; checking ticks the searched pass into that car, which becomes the bar's car.
      - `"other"` (in a car other than barCar): the text "In {name}", no box.
    - Gallery cards get `opts.onOpen` (the window) and `opts.extra`: the car's name as a tag, or the flag question "Looks like {name}?" with "Yes" (tick with `via: "flag"`) and "No" (dismiss).
    - After every answer: reload `/api/cars`, refresh the Car filter, the datalist and the shown cards.
    - Pure helpers for the harness: `tallyText(car)`, `stateText(data)`, `sameCarState(rowCar, barCar)`.
  - Every name is set with `textContent`.

- [ ] **Step 1: Write the failing tests:**
  - `tests/test_static.py`: add `"gal-car", "cars", "car-list", "car-progress", "car-win", "car-win-pic", "car-win-info", "car-win-find", "car-win-full", "car-win-remind", "car-win-not", "car-win-close", "car-bar", "car-bar-title", "car-name", "car-names", "car-back", "car-msg"` to GALLERY_IDS; `script_ids("cars.js") - page_ids("gallery.html") == set()`; cars.js in the em dash check; `test_names_are_never_html`: `"innerHTML" not in` cars.js and cards.js.
  - `tests/test_cars_js.py` + `tests/js/cars_harness.mjs` (loads cars.js in a vm with stub `$`, `fetch`, `document`):
    - `tallyText({name: "blue FJ", passes: 6, speeding: 4}) == "blue FJ: 6 passes, 4 speeding"`; one pass and one speeding read `"1 pass, 1 speeding"`.
    - `stateText({state: "waiting"}) == "Getting this car ready. The camera does it when the road is empty."`, `stateText({state: "busy"}) == "The road is busy. Searching as soon as it's empty."`, `stateText({state: "small"}) == "This picture is too small to match."`, `stateText({state: "unknown"}) == "This picture is gone."`, `stateText({state: "ready", missing: 12}) == "12 older pictures aren't searched yet."`, `stateText({state: "ready", missing: 0}) == ""`.
    - `sameCarState({id: 1}, {id: 1}) == "in"`, `sameCarState(null, {id: 1}) == "free"`, `sameCarState(null, null) == "free"`, `sameCarState({id: 2}, null) == "join"`, `sameCarState({id: 2}, {id: 1}) == "other"`.
  - `tests/test_gallery_js.py` + harness scenario `car-mode`: after `galleryShow({car: 3})` the request is `/api/gallery?car=3&min=0&dir=&page=1&per=25`; scenario `waiting`: a `{state: "waiting"}` reply asks again after 2 s (harness fakes `setTimeout`).
- [ ] **Step 2: Run** `$V -m pytest -q tests/test_static.py tests/test_cars_js.py tests/test_gallery_js.py`. Expected: the new checks fail; the old gallery scenarios still pass.
- [ ] **Step 3: Implement** the Produces list. The `<dialog>` closes on Escape and its close button; CSS follows the gallery's card look.
- [ ] **Step 4: Run** the whole suite. Expected: all pass.
- [ ] **Step 5: Check in Chrome against a local preview** (never the live Pi for answers): copy two days of the Pi's data (`detections.csv`, those days' `snaps/`) into the scratchpad, run `create_app` on `127.0.0.1:8099` with a Runtime over the copy and a started CarService (real helper), and drive it with the Chrome DevTools tools: open a card (window shows picture, speeds, weather), Find similar on the blue FJ pass `snaps/2026-12-08/142433_184121_1225.jpg`, tick its 4:06 PM pass with name "blue FJ", Car filter shows both, Repeat cars lists it, Find similar from a third pass shows the FJ passes as "join", untick, rename; console clean.
- [ ] **Step 6: Commit** `git add -A speedcam/static tests && git commit -m "Gallery: pass window, look-alikes, Car filter, Repeat cars list"`

### Task 10: Deploy and verify on the Pi

- [ ] **Step 1: Pi tests.** rsync to `~/speedcam-next`; `python3 -m pytest -q -p no:cacheprovider`. Expected: all pass (Node tests skip).
- [ ] **Step 2: Baseline.** Note `dropped` and `dropped_busy` from `/api/events` and the time.
- [ ] **Step 3: Deploy.** `./deploy.sh`, `sudo systemctl restart speedcam`, `systemctl is-active speedcam` (active), and the helper process exists at nice 19 (`ps -o ni,cmd -C python3`).
- [ ] **Step 4: Backfill.** Watch the print count (read-only `sqlite3 data/cars/prints.sqlite "select count(*) from prints"`) climb to all passes with pictures and boxes of 60 px or more. Expected: about 4,000 within an hour of daytime.
- [ ] **Step 5: Measurement untouched.** Over the backfill and at least two more hours: `dropped_busy` rises no faster than before deploy (compare per hour with Step 2), whatever `dropped` does.
- [ ] **Step 6: Matching on real passes** (read-only `GET /api/similar`): the FJ `142433_184121_1225` finds `160642_993465_1420` in its first 5; the teal Equinox `132304_109467_1121` finds `135156_520951_1170` in its first 5; the CX-5 `131122_881747_1096` finds `125155_446066_1079` in its first 5; the utility truck `123501_089823_1069` finds at least 2 of `113922_862526_954`, `102823_546142_951`, `140740_119208_28`, `133029_075549_1142` in its first 10 (all `snaps/2026-12-0x/`). Search time on an empty road under 2 s.
- [ ] **Step 7: Live page, read only:** Gallery loads, the window opens, Find similar answers, Repeat cars shows its empty text; console clean. No answers on the live Pi: naming cars is Seth's.
- [ ] **Step 8: Finish.** Push main and build (`git fetch -q . build:main && git push -q origin main build`), update the pi-speedcam memory note.
