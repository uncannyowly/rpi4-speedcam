# Report Calendar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every report page shows a month calendar beside its headline numbers; clicking a day opens a card with that day's average, top and slowest speeds (with times), its vehicles and Speeders share, and a photo of its fastest Speeder whose picture can be seen. Days over 50% Speeders (20+ confident readings) are tinted.

**Architecture:** `report.py` computes per-day figures (`day_figures`) and holds the month to draw (`CalendarMonth`). `render.py` draws the calendar into the headline section of `render_report` with the browser's built-in popup (`popover` / `popovertarget`), so no script and no inline styles; `report.css` styles it. `publish.py` builds a `CalendarMonth` for each page: public pages link the neighboring month pages, the Pi's own view links `/report?start=…&end=…`.

**Tech Stack:** Python 3.13 on the Pi (3.14 on the desktop), Pillow, pytest; static HTML and CSS.

**Spec:** docs/superpowers/specs/2026-12-06-report-calendar-design.md

## Global Constraints

- Public pages carry no `<script`, no `style=` attribute, only relative links (no `href="/` or `src="/`), and no em dash.
- Report rules: a vehicle is `is_vehicle(p.mps, s)`; speed figures use confident passes only; passes arrive already corrected (`read_passes` with `factors`).
- A Speeder is `in_speederland(p.mps, s)` (over limit + buffer, 28 mph by default).
- Tint: Speeders share strictly over `BAD_DAY_PCT = 50` and at least `BAD_DAY_MIN = 20` confident readings.
- Weeks start on Sunday. Day names as "Fri, Dec 4"; times as "12:30 PM".
- Each picture is dark-checked at most once per build: reuse the build's `dark` callable.
- Tabs for indentation; no em dashes anywhere in copy.

## Review Focus

1. A day with vehicles but no confident reading: speeds show `--`, no photo, the summary has no share, never tinted. (Task 1 and Task 2 tests.)
2. The day's top pass is dark and no other Speeder can be seen: no photo, the dark note still shows. (Task 1 and Task 2 tests.)
3. First and last months of the history: no ‹ on the first month page, no › on the last; month pages link with `../`. (Task 3 test.)
4. A day after the pages' last day (today, on the nightly build) is plain text, never a button. (Task 2 test.)
5. The fastest Speeder's picture is missing (pruned or never saved): the card says "No picture" instead of a broken image. (Task 3 test.)

---

### Task 1: Day figures

**Files:**
- Modify: `speedcam/report.py`
- Test: `tests/test_report.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class DayFigures: day: date; bucket: Bucket; top: Pass | None; slowest: Pass | None; photo: Pass | None; top_dark: bool`
  - `def day_figures(passes: list[Pass], settings: Settings, first: date, last: date, dark: Callable[[Pass], bool] | None = None) -> dict[date, DayFigures]`: only days in `[first, last]` with at least one vehicle. `top`/`slowest`: fastest/slowest confident vehicle. `photo`: walking confident Speeders from the fastest down, the first whose picture isn't dark (`dark` is asked only until then). `top_dark`: `top` is a Speeder and its picture is dark.
  - `@dataclass(frozen=True) class CalendarMonth: month: date; days: dict[date, DayFigures]; last: date; prev_href: str | None = None; next_href: str | None = None` (`month` is the 1st; days after `last` are plain).

- [ ] **Step 1: Write the failing tests** in `tests/test_report.py` (fixture day 2026-12-01: speeds 3, 20, 24, 25.3, 25.6, 30 R→L at 17:20, 36 at 23:00, and a low-confidence 40):

```python
def test_day_figures_per_day():
	figs = day_figures(fixture() + [p(9, 0, 33, day=2)], Settings(), date(2026, 11, 30), date(2026, 12, 2))
	assert sorted(figs) == [date(2026, 12, 1), date(2026, 12, 2)]  # Nov 30 had no vehicles
	d = figs[date(2026, 12, 1)]
	assert counts(d.bucket) == (7, 6, 2)
	assert (round(d.top.mps / MPH), d.top.time.hour) == (36, 23)
	assert (round(d.slowest.mps / MPH), d.slowest.time.hour) == (20, 8)  # the 3 is under the floor, the 40 low confidence
	assert d.photo is d.top and d.top_dark is False


def test_day_photo_is_the_fastest_speeder_that_can_be_seen():
	night = {"snaps/2026-12-01/230000_000000_1.jpg"}  # the 36
	one_day = lambda passes: day_figures(passes, Settings(), date(2026, 12, 1), date(2026, 12, 1), lambda q: q.snapshot in night)[date(2026, 12, 1)]
	d = one_day(fixture())
	assert d.top_dark is True and round(d.photo.mps / MPH) == 30
	night.add("snaps/2026-12-01/172000_000000_1.jpg")  # the 30 too: 25.6 can be seen, but stayed under the line
	assert one_day(fixture()).photo is None and one_day(fixture()).top_dark is True
	calm = one_day([p(9, 0, 22), p(10, 0, 25)])
	assert calm.photo is None and calm.top_dark is False


def test_day_photo_asks_about_as_few_pictures_as_it_can():
	asked = []
	day_figures(fixture(), Settings(), date(2026, 12, 1), date(2026, 12, 1), lambda q: asked.append(round(q.mps / MPH)) or False)
	assert asked == [36]


def test_day_with_no_confident_reading():
	d = day_figures([p(12, 0, 40, confident=False)], Settings(), date(2026, 12, 1), date(2026, 12, 1))[date(2026, 12, 1)]
	assert counts(d.bucket) == (1, 0, 0) and (d.top, d.slowest, d.photo, d.top_dark) == (None, None, None, False)
```

- [ ] **Step 2: Run them to see them fail**

Run: `python -m pytest -q tests/test_report.py -k day_`
Expected: FAIL with `ImportError` (no `day_figures`).

- [ ] **Step 3: Implement** `DayFigures`, `day_figures` and `CalendarMonth` in `speedcam/report.py`, reusing `Bucket.add` for the counts.

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m pytest -q tests/test_report.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add speedcam/report.py tests/test_report.py
git commit -m "feat: per-day figures for the report calendar"
```

### Task 2: The calendar on the page

**Files:**
- Modify: `speedcam/render.py`, `speedcam/static/report.css`
- Test: `tests/test_render.py`

**Interfaces:**
- Consumes: `DayFigures`, `CalendarMonth`, `day_figures` (Task 1).
- Produces: `render_report(..., calendar: CalendarMonth | None = None)`; `BAD_DAY_PCT = 50`, `BAD_DAY_MIN = 20`; `_clock(t: datetime) -> str` ("12:30 PM").

HTML: the headline becomes `<section class="r-headline"><div class="r-numbers">…summary, tiles, top speed, notes…</div><aside class="cal">…</aside></section>`. In the aside: a head (`‹` link or plain span, "December 2026", `›`), a 7-column grid (S M T W T F S, blank cells before the 1st), a day with figures on or before `last` as `<button type="button" class="cal-day" popovertarget="day-YYYY-MM-DD">`, other days as `<span class="cal-day">`, a key "Tinted: over 50% Speeders", and one `<div class="cal-pop" id="day-YYYY-MM-DD" popover>` per button holding: the day, the dark note, the photo (`<img loading="lazy">` from `image_for`, else "No picture" when a Speeder photo was due), its caption "Pictured: 36 mph at 11:00 PM", Average / Top at / Slowest at, "7 vehicles, 33% Speeders", and a Close button (`popovertargetaction="hide"`). CSS: two columns over 860px wide (tiles in rows of three), one column under; the card centered with a dimmed backdrop; `@supports not selector(:popover-open)` hides the cards.

- [ ] **Step 1: Write the failing tests** in `tests/test_render.py` (helper `cal(days, last=date(2026, 12, 1), **kw)` builds a `CalendarMonth` for December 2026 from `day_figures(...)`):

```python
def test_calendar_grid():
	h = html(calendar=cal(day_figures(fixture() + [p(9, 0, 33, day=2)], Settings(), date(2026, 12, 1), date(2026, 12, 2))))
	c = h.split('<aside class="cal"', 1)[1].split("</aside>", 1)[0]
	assert "December 2026" in c and c.count('class="cal-dow"') == 7 and c.count('class="cal-pad"') == 2  # Dec 1 2026 is a Tuesday
	assert 'popovertarget="day-2026-12-01"' in c
	assert 'popovertarget="day-2026-12-02"' not in c  # after the last day: plain
	assert "style=" not in h and "<script" not in h.lower()
	assert h.index('<aside class="cal"') < h.index(">When<")


def test_calendar_card():
	c = html(calendar=cal(day_figures(fixture(), Settings(), date(2026, 12, 1), date(2026, 12, 1))))
	for s in ('id="day-2026-12-01"', "Tue, Dec 1", ">27<", ">36<", "at 11:00 PM", ">20<", "at 8:10 AM", "7 vehicles, 33% Speeders",
			'src="img/230000_000000_1.jpg"', 'loading="lazy"', "Pictured: 36 mph at 11:00 PM", 'popovertargetaction="hide"'):
		assert s in c, s


def test_calendar_card_when_the_top_was_too_dark():
	night = {"snaps/2026-12-01/230000_000000_1.jpg"}
	c = html(calendar=cal(day_figures(fixture(), Settings(), date(2026, 12, 1), date(2026, 12, 1), lambda q: q.snapshot in night)))
	assert "The fastest, 36 mph at 11:00 PM, was too dark to see." in c and "Pictured: 30 mph at 5:20 PM" in c


def test_calendar_tint():
	def day(n, speeders):
		return [p(8, i, 35 if i < speeders else 20) for i in range(n)]
	tinted = lambda passes: 'cal-day bad' in html(calendar=cal(day_figures(passes, Settings(), date(2026, 12, 1), date(2026, 12, 1))))
	assert tinted(day(20, 11)) and not tinted(day(20, 10)) and not tinted(day(19, 15))
	assert "over 50% Speeders" in html(calendar=cal({}))


def test_calendar_card_without_confident_readings():
	c = html(calendar=cal(day_figures([p(12, 0, 40, confident=False)], Settings(), date(2026, 12, 1), date(2026, 12, 1))))
	assert "1 vehicle<" in c and "Speeders<" not in c and "<img" not in c.split('id="day-2026-12-01"', 1)[1]


def test_calendar_month_links():
	c = html(calendar=cal({}, prev_href="month/2026-11.html"))
	assert '<a class="cal-nav" href="month/2026-11.html"' in c and c.count('<a class="cal-nav"') == 1
	assert 'class="cal"' not in html()  # no calendar unless asked
```

- [ ] **Step 2: Run them to see them fail**

Run: `python -m pytest -q tests/test_render.py -k calendar`
Expected: FAIL (`render_report` has no `calendar` argument).

- [ ] **Step 3: Implement** the calendar HTML in `render.py` (escape everything; `_when` reuses `_clock`) and its styles in `report.css` (print: black on white like the rest).

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m pytest -q tests/test_render.py tests/test_static.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add speedcam/render.py speedcam/static/report.css tests/test_render.py
git commit -m "feat: calendar with day cards on the report"
```

### Task 3: A calendar on every page

**Files:**
- Modify: `speedcam/publish.py`
- Test: `tests/test_publish.py`

**Interfaces:**
- Consumes: `day_figures`, `CalendarMonth` (Task 1); `render_report(calendar=…)` (Task 2).
- `build_site`: one `dark = _dark_check(data_dir)` and one `figures = day_figures(passes, s, first day of the log, pages_end, dark)` per build; the 7- and 30-day pages show the month of `pages_end`, each month page its own month; ‹ › go to the nearest months that have a page (`{prefix}month/YYYY-MM.html`).
- `render_page`: the month of `end`, figures read for that month up to `end`, the same `dark` for the report and the calendar, ‹ › as `/report?start=YYYY-MM-01&end=YYYY-MM-DD` (› only up to the current month).

- [ ] **Step 1: Write the failing tests** in `tests/test_publish.py` (the `data` fixture: Nov 20 30 mph; Dec 1 36; Dec 2 26; Dec 8 31 and 40 whose picture was pruned; `TODAY` Dec 9):

```python
def _cal(page):
	return page.read_text().split('<aside class="cal"', 1)[1].split("</aside>", 1)[0]


def test_every_page_has_its_month_calendar(data):
	site = build_site(data, cfg(), TODAY)
	for name in ("index.html", "30-days.html"):
		c = _cal(site / name)
		assert "December 2026" in c and '<a class="cal-nav" href="month/2026-11.html"' in c and c.count('<a class="cal-nav"') == 1
	nov, dec = _cal(site / "month" / "2026-11.html"), _cal(site / "month" / "2026-12.html")
	assert "November 2026" in nov and '<a class="cal-nav" href="../month/2026-12.html"' in nov and nov.count('<a class="cal-nav"') == 1
	assert '<a class="cal-nav" href="../month/2026-11.html"' in dec and dec.count('<a class="cal-nav"') == 1
	assert 'popovertarget="day-2026-11-20"' in nov and 'popovertarget="day-2026-12-08"' in dec


def test_calendar_photos_are_on_the_site(data):
	site = build_site(data, cfg(), TODAY)
	card = _cal(site / "month" / "2026-12.html").split('id="day-2026-12-01"', 1)[1].split("</div>", 1)[0]
	src = re.search(r'<img src="\.\./(img/[^"]+)"', card).group(1)
	assert (site / src).is_file()
	pruned = _cal(site / "month" / "2026-12.html").split('id="day-2026-12-08"', 1)[1]
	assert "No picture" in pruned.split("Close", 1)[0]  # the 40's picture is gone


def test_pi_report_page_has_the_calendar(data, tmp_path):
	c = render_page(data, config_file(tmp_path), date(2026, 12, 1), date(2026, 12, 8)).split('<aside class="cal"', 1)[1]
	assert "December 2026" in c and 'href="/report?start=2026-11-01&amp;end=2026-11-30"' in c
	assert 'src="/site/img/' in c and 'popovertarget="day-2026-12-08"' in c
```

- [ ] **Step 2: Run them to see them fail**

Run: `python -m pytest -q tests/test_publish.py -k calendar`
Expected: FAIL (no `<aside class="cal"` in the pages).

- [ ] **Step 3: Implement** the wiring in `publish.py`.

- [ ] **Step 4: Run the whole suite**

Run: `python -m pytest -q`
Expected: all pass, including `test_dark_pictures_stay_off_fastest_passes` (each picture looked at once per build).

- [ ] **Step 5: Commit**

```bash
git add speedcam/publish.py tests/test_publish.py
git commit -m "feat: every report page carries its month's calendar"
```

### Task 4: README, deploy, publish, look

**Files:**
- Modify: `README.md` (the Speeder report section: the calendar and its tint)

- [ ] **Step 1:** Add the calendar to the README's report section; grep for em dashes.
- [ ] **Step 2:** `./deploy.sh` (no restart needed: the report runs in its own process).
- [ ] **Step 3:** Open the Pi's view `/report?range=7d` in Chrome DevTools at 1280 and 390 wide, click a day, check the card, close it with Esc.
- [ ] **Step 4:** Publish (`POST /api/report/publish {"confirm": true}` on the Pi) and check the public page: the calendar shows and a day's card opens with the site's no-script policy.
- [ ] **Step 5:** Commit and push main and build.
