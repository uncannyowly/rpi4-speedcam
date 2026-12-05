# Dark Pictures Off Fastest Passes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The report's Fastest passes skips passes whose picture is too dark to see; TOP SPEED and every count still include them; the weekly image says "Too dark to see" instead of a black picture.

**Architecture:** `render.too_dark(path)` measures a picture's mean brightness. `build_report` takes an optional `dark(p) -> bool` and fills `worst` with the fastest passes that are not dark, counting the skipped ones in `worst_dark`; `top` is the fastest confident pass regardless. `publish.py` passes a per-build cached `dark` to every `build_report` and tells `render_weekly` when the top pass is dark.

**Tech Stack:** Python 3.13, Pillow, pytest.

**Spec:** docs/superpowers/specs/2026-12-05-dark-pictures-design.md

## Global Constraints

- Too dark: whole-frame mean brightness (grayscale, 0 to 255) under `DARK_MEAN = 20`.
- A missing or unreadable picture is not dark.
- Night passes still count in every number, chart and table.
- No em dashes in copy, comments or docs. Tabs. Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- The report process must never import cv2.

## Review Focus

- A month page in winter where most fast passes are at night: the build checks only passes faster than the sixth visible card, each picture once per build (cache shared by all pages and weekly images).
- Fewer than six visible passes in range: the list is short, the note counts every dark pass, no crash; all dark: no cards, the note only.
- `build_report` without `dark` (the Pi's `/api/report` numbers, tests): behaves exactly as before.

---

### Task 1: Report skips dark pictures

**Files:** Modify `speedcam/render.py`, `speedcam/report.py`; Test `tests/test_render.py`, `tests/test_report.py`

**Interfaces:**
- Produces: `render.DARK_MEAN = 20`; `render.too_dark(snapshot: Path) -> bool`; `build_report(passes, settings, start, end, dark: Callable[[Pass], bool] | None = None)`; `Report.worst_dark: int` (dark passes skipped while filling the list).

- [ ] **Step 1: Failing tests:** `test_too_dark` (black frame with two bright headlight spots: True; gray 90: False; missing file: False); `test_dark_pictures_skip_fastest_passes` (dark = the 36 mph night pass: `worst` is `[30, 25.6, 25.3, 24, 20]`, `worst_dark == 1`, `top` still 36, `total` counts unchanged); `test_fastest_passes_note` (full list: "1 faster pass left out: too dark to see."; short list says "left out: too dark to see" without "faster"; all dark: no "No passes in this range yet.", the note shows).
- [ ] **Step 2:** Run them; expect ImportError / TypeError.
- [ ] **Step 3:** Implement. `too_dark` decodes in draft mode to about 1/8 size, grayscale, `ImageStat` mean.
- [ ] **Step 4:** Tests pass; full suite.
- [ ] **Step 5:** Commit `feat: Fastest passes skips pictures too dark to see`.

### Task 2: The site build uses it

**Files:** Modify `speedcam/publish.py`, `speedcam/weekly.py`, `README.md`; Test `tests/test_publish.py`, `tests/test_weekly.py`

**Interfaces:**
- Consumes: `too_dark`, `build_report(..., dark=)`, `Report.worst_dark` (Task 1).
- Produces: `render_weekly(..., dark: bool = False)`.

- [ ] **Step 1: Failing tests:** `test_dark_pictures_stay_off_fastest_passes` (overwrite the 36 mph pass's snapshot with a black frame; the built `index.html` and the `render_page` output have no crop for it and carry the note; TOP SPEED still 36); `test_dark_top_pass_in_the_weekly_image` (with the week's fastest pass dark, `render_weekly` is called with `dark=True` and `crop=None`); `test_render_weekly_too_dark` (the dark placeholder differs from "No picture").
- [ ] **Step 2:** Run them; expect failures.
- [ ] **Step 3:** Implement: one `dark` memo per `build_site` / `render_page` keyed by snapshot path.
- [ ] **Step 4:** Full suite; build the site from a copy of the Pi's real data and look at the 7-day page.
- [ ] **Step 5:** Commit `feat: site build leaves dark pictures off Fastest passes and the weekly image`.
- [ ] **Step 6:** Pi suite in `~/speedcam-next`, deploy, restart, check the Pi's report page.
