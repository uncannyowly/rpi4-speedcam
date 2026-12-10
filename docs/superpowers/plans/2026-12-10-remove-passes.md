# Remove Passes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Remove button in the pass window and on every Gallery card that takes the whole pass (picture and speed) out of the gallery, the live list and signs, the reports and the car tallies, with Undo on the page and a 30-day grace before the picture is deleted for good.

**Architecture:** The log is never rewritten. `data/removed.json` lists removed snapshots; Remove lists the pass first and then moves its picture to `data/removed/snaps/<day>/`. Every reader of the log filters listed passes when it reads (the store, the report reader, the site build), so Remove and Undo are a list change and a file move, never a recount. The nightly job deletes removed pictures 30 days after removal.

**Tech Stack:** Python 3.13, Flask, vanilla JS (classic scripts sharing one scope), pytest, Node harnesses for the page scripts.

**Spec:** docs/superpowers/specs/2026-12-10-remove-passes-design.md

## Global Constraints

- Tabs for indentation; problems are printed to stderr; the camera service never stops over a removal problem.
- Never press Remove or Undo on the live Pi: check them on a local preview over copied data.
- Don't run the whole test suite on the live Pi in daytime (it cost 6,630 dropped frames on 12-09); run only this plan's test files there, at nice 19.
- Request bodies are JSON read with `request.get_json(silent=True)` (no `force`), so another website's form can't post them.
- Names and text go into the page with `textContent`; no `innerHTML`. No em dashes in any copy.
- Copy, exactly: button **Remove**; its tooltip "Takes this pass out of the gallery, counts and report. The picture is deleted for good after 30 days."; the shrunken card "Removed: 38 mph at 12:55 PM." with a button **Undo**.
- Local tests: `V=/tmp/claude-1000/-mnt-data-git/7e4b857d-8397-49a2-a552-1a73d66a9e80/scratchpad/venv/bin/python; $V -m pytest -q -p no:cacheprovider` (recreate the venv from requirements if the scratchpad was cleared).
- Commits on branch `build`, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- A damaged `data/removed.json` (half written, hand edited): the camera starts, the file is set aside (never overwritten), removed passes count again, nothing is deleted. Test in Task 1.
- Remove pressed twice (double click, two tabs): one removal, the second answer is 409. Test in Task 4.
- A crash between listing a pass and moving its picture: the pass stays hidden, and Undo still works. Test in Task 2.
- Removing the only picture of a day: the day leaves the Day list, and Undo brings it back. Test in Task 4.
- A removed pass in a named car: it leaves the car's tally and the Car filter, and Undo brings it back. Test in Task 3.

---

### Task 1: The removed list

**Files:**
- Create: `speedcam/removed.py`
- Test: `tests/test_removed.py`

**Interfaces:**
- Produces:
  - `REMOVED_FILE = "removed.json"`, `REMOVED_DIR = "removed"`, `KEEP_DAYS = 30`.
  - `valid_snapshot(s: object) -> bool`: a string matching `snaps/YYYY-MM-DD/<name>.jpg` (name of letters, digits, `_`, `-`, `.`), never `..`.
  - `class PassNotFound(LookupError)` and `class RemoveConflict(ValueError)`; their `str()` is the page's message.
  - `class RemovedList(data_dir: Path)`: `has(snapshot) -> bool`, `add(snapshot, when: datetime) -> None`, `discard(snapshot) -> None`, `snapshots() -> frozenset[str]`, `items() -> dict[str, str]` (snapshot -> ISO removal time). Every change is saved at once (written whole to a temporary file, then renamed over). Reads are safe from other threads while the store changes it.
  - `load_removed(data_dir: Path) -> frozenset[str]`: for the report process; missing or damaged file -> empty set (damaged also printed to stderr).
  - `purge_removed(data_dir: Path, now: datetime, keep_days: int = KEEP_DAYS) -> int`: deletes `data/removed/<snapshot>` for entries removed more than `keep_days` days ago, removes emptied day folders under `data/removed/snaps/`, keeps the list entries; returns files deleted; deletes nothing outside `data/removed/`.

- [ ] **Step 1: Write the failing tests** in `tests/test_removed.py`:
  - `test_valid_snapshot`: true for `"snaps/2026-12-09/125528_566584_2401.jpg"`; false for `"snaps/../config.json"`, `"snaps/2026-12-09/../../x.jpg"`, `"/etc/passwd"`, `"snaps/2026-12-09/a.png"`, `5`, `None`.
  - `test_add_and_discard_survive_a_restart`: add two at `datetime(2026, 12, 10, 8)`, discard one; a new `RemovedList(tmp_path)` has exactly the other, and `items()` maps it to `"2026-12-10T08:00:00"`.
  - `test_missing_file_is_empty`: `RemovedList(tmp_path).snapshots() == frozenset()` and no file is created by reading.
  - `test_damaged_file_is_set_aside_not_overwritten` (Review Focus): write `{"snaps/2026-12-09/a.jpg": "2026-12` to `removed.json`; `RemovedList(tmp_path).snapshots() == frozenset()`; a file `removed.json.damaged-*` holds the original bytes; `add()` then writes a fresh `removed.json`; `load_removed(tmp_path)` on a damaged file returns `frozenset()` and prints to stderr (capsys).
  - `test_purge_deletes_old_removed_pictures_only`: two listed pictures under `removed/snaps/2026-11-01/` and `removed/snaps/2026-12-09/`, removed 31 and 2 days before `now`; one unlisted file in `removed/`; a file in `snaps/`; `purge_removed(tmp_path, now) == 1`; only the 31-day picture is gone, its emptied day folder too; both list entries remain.
- [ ] **Step 2: Run** `$V -m pytest -q -p no:cacheprovider tests/test_removed.py`. Expected: fails to import `speedcam.removed`.
- [ ] **Step 3: Implement** `speedcam/removed.py` as in Interfaces. The damaged file is renamed `removed.json.damaged-<YYYYmmdd-HHMMSS>` and the problem printed once.
- [ ] **Step 4: Run** the same command. Expected: 5 passed.
- [ ] **Step 5: Commit** `git add speedcam/removed.py tests/test_removed.py && git commit -m "Removed passes list: saved whole, damaged file set aside, 30-day purge"`

### Task 2: The store leaves removed passes out

**Files:**
- Modify: `speedcam/store.py`
- Test: `tests/test_store.py`

**Interfaces:**
- Consumes: Task 1's `RemovedList`, `PassNotFound`, `RemoveConflict`, `valid_snapshot`, `REMOVED_DIR`.
- Produces (`DetectionStore`):
  - `removed: RemovedList` (made in `__init__`).
  - `is_removed(snapshot: str) -> bool`.
  - `remove(snapshot: str, now: datetime | None = None) -> dict`: the pass's shown row. Raises `RemoveConflict("That pass is already removed.")` when listed; `PassNotFound("That pass isn't in the gallery.")` for an invalid name, a pass not in the log, or a missing picture. Order: list it, then move `data/<snapshot>` to `data/removed/<snapshot>`.
  - `restore(snapshot: str) -> dict`: raises `RemoveConflict("That pass isn't removed.")` when not listed; `PassNotFound("That picture was deleted for good.")` when the picture is in neither place. Order: move the picture back (skip if already in `snaps/`), then take it off the list.
  - Leaves listed passes out of `recent()`, `summary()` (today's figures and `since_boot`), `day_rows()` and `find()`. `_Pass` gains `snapshot: str`; the since-boot arrays gain a parallel list of snapshots, so the filter runs at read time and nothing is recounted.

- [ ] **Step 1: Write the failing tests** in `tests/test_store.py` (use `det()` and `store.add`):
  - `test_remove_hides_a_pass_everywhere`: three passes today; remove the middle one; it is gone from `recent()`, `day_rows(today)`, `find()` is `None`, `summary()["today_vehicles"]` and `["since_boot"]` drop by one; its picture is at `data/removed/<snapshot>`, not in `snaps/`.
  - `test_restore_brings_it_back`: after `restore()` every figure above is as before removal and the picture is back in `snaps/`.
  - `test_removal_survives_a_restart`: a new `DetectionStore` on the same folder still leaves it out of `recent()`, `summary()` and `day_rows()`.
  - `test_remove_twice_and_restore_unremoved_conflict`: second `remove()` raises `RemoveConflict`; `restore()` of a pass never removed raises `RemoveConflict`.
  - `test_remove_refuses_unknown_and_unsafe_names`: `"snaps/../config.json"`, a well-formed name not in the log, and a logged pass whose picture file is missing all raise `PassNotFound`; nothing is listed or moved.
  - `test_listed_but_not_moved_stays_hidden_and_restores` (Review Focus): list a pass through `store.removed.add()` without moving its picture; it is hidden from `day_rows()`; `restore()` succeeds and leaves the picture in `snaps/`.
  - `test_restore_after_purge_says_deleted_for_good`: remove, delete the file in `removed/`, `restore()` raises `PassNotFound` with that message.
- [ ] **Step 2: Run** `$V -m pytest -q -p no:cacheprovider tests/test_store.py`. Expected: the new tests fail (`AttributeError: ... 'remove'`); the old ones pass.
- [ ] **Step 3: Implement** the Produces list in `speedcam/store.py`. `remove`/`restore` hold the store's lock; `day_rows` filters with `self.removed.has` after parsing.
- [ ] **Step 4: Run** the whole suite. Expected: all pass.
- [ ] **Step 5: Commit** `git add speedcam/store.py tests/test_store.py && git commit -m "Store: remove and restore a pass; removed passes leave the list, signs and gallery"`

### Task 3: Reports, the site and the car service leave removed passes out

**Files:**
- Modify: `speedcam/report.py`, `speedcam/publish.py`, `speedcam/carservice.py`
- Test: `tests/test_report.py`, `tests/test_publish.py`, `tests/test_carservice.py`

**Interfaces:**
- Consumes: Task 1's `load_removed`, `purge_removed`; Task 2's `DetectionStore.is_removed`, `remove`, `restore`.
- Produces:
  - `read_passes(csv_path, start, end, problems=None, factors=None, removed: frozenset[str] = frozenset()) -> list[Pass]`: rows whose snapshot is in `removed` are skipped.
  - `build_site`: reads every pass, checks the shrunken-log guard against that count (removed included), then drops removed passes for every page, calendar and weekly image. The weekly redraw signature becomes `json.dumps({"factors": ..., "removed": <sha1 of the sorted removed snapshots>}, sort_keys=True)`, so a removal redraws the weekly images once.
  - `render_page` passes `removed=load_removed(data_dir)`.
  - Nightly mode runs `purge_removed(data_dir, datetime.now())` next to `prune_snapshots`.
  - `CarService.similar`: a named car's search uses its passes that aren't removed (the searched pass alone if none are left). Tallies and car rows already follow `day_rows`.

- [ ] **Step 1: Write the failing tests:**
  - `tests/test_report.py::test_read_passes_skips_removed`: a log of three passes; `read_passes(..., removed=frozenset({snap2}))` returns the other two.
  - `tests/test_publish.py::test_removed_passes_leave_the_site_without_tripping_the_guard`: build once; remove a pass with `DetectionStore(data).remove(...)`; build again: no `SiteError`, the 30-day page's vehicle count drops by one, `site_state.json` still holds the full row count.
  - `tests/test_publish.py::test_a_removal_redraws_the_weekly_images`: after a build, a removal makes the next build redraw an existing week image (mtime changes or the render is called, as `test_weekly_images_follow_the_correction` checks).
  - `tests/test_publish.py::test_nightly_purges_old_removed_pictures`: a pass removed 31 days before the run has its picture deleted by `run_job(data, config_file(tmp_path), "nightly", today=TODAY, run=lambda *a, **k: None)` (as `test_nightly_prunes`); its list entry stays.
  - `tests/test_publish.py::test_pi_report_page_leaves_removed_out`: `render_page` over a log with one removed pass shows one vehicle fewer.
  - `tests/test_carservice.py::test_a_removed_pass_leaves_its_car_and_comes_back` (Review Focus): a car of three passes; `store.remove` one: `repeat_cars()` tally shows 2 passes and `car_rows()` lists 2; `restore` it: 3 again.
- [ ] **Step 2: Run** `$V -m pytest -q -p no:cacheprovider tests/test_report.py tests/test_publish.py tests/test_carservice.py`. Expected: the new tests fail; the old ones pass.
- [ ] **Step 3: Implement** the Produces list.
- [ ] **Step 4: Run** the whole suite. Expected: all pass.
- [ ] **Step 5: Commit** `git add speedcam tests && git commit -m "Reports, site, weekly images and car tallies leave removed passes out; nightly purge"`

### Task 4: Remove and Undo routes

**Files:**
- Create: `speedcam/web_remove.py`
- Modify: `speedcam/web.py` (one `register_remove_routes(app, rt)` call next to `register_car_routes`)
- Test: `tests/test_web_remove.py`

**Interfaces:**
- Consumes: Task 2's `remove`, `restore`, exceptions.
- Produces:
  - `POST /api/passes/remove` and `POST /api/passes/restore`, body `{"snapshot": "<snaps/...jpg>"}`.
  - 200 `{"removed": snapshot}` / `{"restored": snapshot}`; 400 `{"error": "Bad request."}` for a missing JSON body or a non-string snapshot; 404 and 409 `{"error": str(exception)}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_web_remove.py` (app over a tmp data folder with two days of passes, built like `tests/test_web.py`):
  - `test_remove_then_undo`: remove a pass: 200; `/api/gallery?day=` no longer lists it; `/view/<snapshot>` and `/thumb/<snapshot>` are 404; restore: 200 and it is listed again.
  - `test_remove_twice_is_409` (Review Focus): second remove 409 "That pass is already removed."; restore of a pass never removed 409.
  - `test_bad_requests`: no body, a form post (`data="snapshot=..."`), `{"snapshot": 5}`: 400; `"snaps/../config.json"` and an unknown name: 404; `config.json` still in place.
  - `test_the_last_picture_of_a_day_takes_the_day_with_it` (Review Focus): removing a day's only pass drops it from `/api/gallery/days`; restore brings it back.
  - `test_summary_follows_removals`: `/api/summary` `today_vehicles` drops by one after a remove and returns after the undo.
- [ ] **Step 2: Run** `$V -m pytest -q -p no:cacheprovider tests/test_web_remove.py`. Expected: 404s for the routes (not found).
- [ ] **Step 3: Implement** `speedcam/web_remove.py` with `register_remove_routes(app, rt) -> None` and the call in `web.py`.
- [ ] **Step 4: Run** the whole suite. Expected: all pass.
- [ ] **Step 5: Commit** `git add speedcam/web_remove.py speedcam/web.py tests/test_web_remove.py && git commit -m "Remove and Undo routes"`

### Task 5: Remove on the page

**Files:**
- Create: `speedcam/static/remove.js`, `tests/js/remove_harness.mjs`, `tests/test_remove_js.py`
- Modify: `speedcam/static/cars.js`, `speedcam/static/gallery.html`, `speedcam/static/style.css`, `tests/test_static.py`, `README.md`

**Interfaces:**
- Consumes: Task 4's routes; cards.js's `el`, `toShown`, `unitNow`, `fmtTime`, `$`; cars.js's `say`, `refreshCars`, `openWindow`, `cars`.
- Produces:
  - `remove.js`, loaded after gallery.js and before cars.js:
    - `REMOVE_TIP` (the tooltip copy) and `removedText(row) -> string` ("Removed: 38 mph at 12:55 PM.").
    - `removedNow: Map` (snapshot -> row) of passes removed on this page view.
    - `removeButton(row) -> HTMLButtonElement` ("Remove", class `remove-btn`, `title = REMOVE_TIP`); a click calls `removePass(row)`.
    - `async removePass(row)`: posts remove; on success records it in `removedNow`, swaps the card in `#gal-list` whose `dataset.snapshot` is the pass for `removedCard(row)` and calls `refreshCars()`; on failure `say(message)` and the card stays.
    - `removedCard(row) -> li.removed` holding `removedText(row)` and an **Undo** button: posts restore; on success the original card comes back (`galleryCard(row, gal.mode)`), `removedNow` forgets it, `refreshCars()`.
  - `cars.js`: every card from `galleryCard` and `lookAlikeCard` sets `li.dataset.snapshot` and appends `removeButton(row)`; `galleryCard` returns `removedCard(row)` for a pass in `removedNow` (so redraws keep the placeholder until the gallery reloads from the server).
  - Window: `<button type="button" id="car-win-remove" title="...">Remove</button>` before Close; shown only when a card for the pass is in `#gal-list`; a click closes the window and calls `removePass(cars.win)`.
  - CSS: `.remove-btn` as the gallery's small buttons; `li.removed` keeps a card's frame with muted text.
  - README: one line in the Gallery section about Remove and Undo; files table rows for `data/removed.json` and `data/removed/`.

- [ ] **Step 1: Write the failing tests:**
  - `tests/test_static.py`: `"car-win-remove"` in `GALLERY_IDS`; `script_ids("remove.js") - page_ids("gallery.html") == set()`; remove.js in the em dash and names-never-html checks; script order cards.js < gallery.js < remove.js < cars.js.
  - `tests/test_remove_js.py` via `tests/js/remove_harness.mjs` (vm with stub `$`, `el`, `fetch`, `toShown = mps => Math.round(mps * 2.2369363)`, `unitNow = () => "mph"`, `fmtTime = () => "12:55 PM"`, `say`, `refreshCars`, `galleryCard`; skips without Node like the other harnesses):
    - `removedText({speed_mps: "16.808", time: "2026-12-09T12:55:28"}) == "Removed: 38 mph at 12:55 PM."`.
    - Flow `remove-ok`: a list with two cards; `removePass(row)` with a fetch answering 200 leaves the list as [placeholder, other card], the placeholder's text starts "Removed:", the request was `POST /api/passes/remove` with `{"snapshot": ...}`; pressing Undo with a 200 answer gives [card, other card] and `POST /api/passes/restore`.
    - Flow `remove-refused`: a 409 answer leaves both cards and `say` got "That pass is already removed.".
- [ ] **Step 2: Run** `$V -m pytest -q -p no:cacheprovider tests/test_static.py tests/test_remove_js.py`. Expected: the new checks fail.
- [ ] **Step 3: Implement** the Produces list.
- [ ] **Step 4: Run** the whole suite. Expected: all pass.
- [ ] **Step 5: Check in Chrome on a local preview** (never the live Pi): copy Dec 8 and Dec 9 of the Pi's data read-only into the scratchpad (`detections.csv` rows of those days, their `snaps/` folders), run the preview server on `127.0.0.1:8099`, and check: Remove on a card shrinks it to "Removed: N mph at TIME." and the count of the 30-day report on the preview's `/report` drops; Undo brings the card back; Remove in the window closes it and shrinks the card; the window hides Remove when opened from the look-alikes bar's picture; Remove on a look-alike card; a pass in a named car leaves its tally in Repeat cars and returns on Undo; console clean.
- [ ] **Step 6: Commit** `git add speedcam/static tests README.md && git commit -m "Gallery: Remove and Undo on cards and in the pass window"`

### Task 6: Deploy and verify

- [ ] **Step 1: Pi tests, this plan's files only:** rsync to `~/speedcam-next`; `nice -n 19 python3 -m pytest -q -p no:cacheprovider tests/test_removed.py tests/test_store.py tests/test_report.py tests/test_publish.py tests/test_web_remove.py tests/test_carservice.py`, reading `dropped` before and after. Expected: all pass (Node tests skip), `dropped_busy` unchanged.
- [ ] **Step 2: Deploy:** `./deploy.sh`, `sudo systemctl restart speedcam`, `systemctl is-active speedcam` (active).
- [ ] **Step 3: Live page, read only:** the Gallery loads, cards and the window show Remove (not pressed), console clean; `data/removed.json` does not exist; `/api/summary` answers.
- [ ] **Step 4: Finish:** push main and build (`git fetch -q . build:main && git push -q origin main build`), update the pi-speedcam memory note.
