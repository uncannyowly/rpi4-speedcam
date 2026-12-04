# Printable Speed Reminder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Print reminder" button on over-the-limit passes that downloads a one-page Word file: speed limit sign, the stamped car picture, and a friendly message.

**Architecture:** A new `speedcam/reminder.py` draws the sign (Pillow), crops and stamps the car picture (reusing `render.crop_box` and `stamp.draw_stamp`), and writes the .docx with `zipfile` from a fixed template. `web.py` serves it at `GET /reminder/<snapshot>` for passes in the recent list; `app.js` adds the link to over-limit rows.

**Tech Stack:** Python 3.13 stdlib (`zipfile`, `xml.sax.saxutils`), Pillow, Flask, vanilla JS, pytest.

**Spec:** docs/superpowers/specs/2026-12-04-speed-reminder-design.md

## Global Constraints

- No em dashes in any copy, code comment or doc.
- No new packages on the Pi: stdlib and Pillow only.
- Nothing is written to `data/`; the file is built in memory per click. The saved snapshot stays clean.
- Message, exactly: `Friendly reminder: the speed limit is {limit} {unit} in residential neighborhoods. There are children with special needs in this area. Thanks!` with `{limit}` = `rules.limit(settings)`, `{unit}` = `settings.unit` ("mph" or "km/h").
- Speeds on the picture are the corrected ones (`store.find` already returns corrected rows).
- Tabs for indentation; commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- A row with no bbox, or a car too big for `crop_box`: the whole picture is used and the page still fits on one sheet (Task 1 tests, including the 4:3 one-page check).
- A pass still listed whose snapshot the nightly cleanup already deleted: 404, not a 500 (Task 2).
- Path tricks (`..`, paths outside `snaps/`, a snapshot not in the recent list): 404 (Task 2).
- Word is stricter than LibreOffice: every relationship target exists in the zip, docPr ids are unique, content types cover png and jpeg (Task 1 parts test). Seth opens one in Word as the last check.
- Unit set to km/h: the sign shows the number only and the message says km/h (Task 1).

---

### Task 1: The reminder document

**Files:**
- Create: `speedcam/reminder.py`
- Test: `tests/test_reminder.py`

**Interfaces:**
- Consumes: `render.crop_box(bbox, size)`, `stamp.stamp_lines(p, unit)`, `stamp.draw_stamp(img, lines)`, `stamp.FONT`-style font loading (Overpass.ttf, Weight axis 100 to 900), `rules.limit(settings)`, `report.Pass`.
- Produces:
  - `message(limit: int, unit: str) -> str`
  - `sign_png(limit: int) -> bytes`: portrait 4:5 PNG, white face, black border, SPEED / LIMIT / number.
  - `car_picture(snapshot: Path, p: Pass, unit: str) -> tuple[bytes, tuple[int, int]]`: JPEG bytes and pixel size; crop around `p.bbox` (whole frame when `p.bbox` is None or `crop_box` returns None), resized to 1280 wide, stamped. Raises `OSError` when the snapshot can't be read.
  - `build_docx(sign: bytes, photo: bytes, photo_size: tuple[int, int], text: str) -> bytes`
  - `reminder_docx(snapshot: Path, p: Pass, settings: Settings) -> bytes`
  - `file_name(p: Pass) -> str`: `speed-reminder-YYYY-MM-DD-HHMM.docx`

- [ ] **Step 1: Write the failing tests** in `tests/test_reminder.py` (build a `Pass` with `time=datetime(2026, 12, 3, 12, 0)`, `mps=15.0`, `bbox=(500, 400, 80, 60)`, weather "clear", temp 50 "°F"; snapshot = a 1280x960 gray JPEG in tmp_path):
  - `test_message_uses_the_limit`: `message(25, "mph")` equals the Global Constraints text with 25 mph; `message(40, "km/h")` contains `"40 km/h"`.
  - `test_sign_is_a_portrait_png_with_the_limit`: opens as PNG, height/width == 5/4 within 1%, has pure black and pure white pixels; `sign_png(25) != sign_png(35)`.
  - `test_car_picture_is_cropped_and_stamped`: size is (1280, 720); the top-left 300x60 region has white pixels (stamp text) though the source is gray.
  - `test_car_picture_falls_back_to_whole_frame`: with `bbox=None` and with `bbox=(100, 300, 500, 200)` the size is (1280, 960).
  - `test_car_picture_missing_snapshot_raises`: `pytest.raises(OSError)`.
  - `test_docx_parts_are_complete`: zip holds `[Content_Types].xml`, `_rels/.rels`, `word/document.xml`, `word/_rels/document.xml.rels`, `word/media/sign.png`, `word/media/car.jpg`; every `.xml`/`.rels` parses with ElementTree; every `r:embed` id in document.xml is in the rels and its target is in the zip; docPr ids are unique; `[Content_Types].xml` has Defaults for png, jpeg, rels, xml and the main document Override; joined `w:t` text equals the message.
  - `test_file_name`: `"speed-reminder-2026-12-03-1200.docx"`.
  - `test_reminder_fits_one_page` (skip when `shutil.which("soffice")` is None; parametrize cropped and whole-frame): `soffice --headless --convert-to pdf` in tmp_path, then the PDF has exactly one page (`re.findall(rb"/Type\s*/Page\b(?!s)", pdf)` has length 1).

- [ ] **Step 2: Run to verify they fail**

Run: `$VENV/bin/python -m pytest tests/test_reminder.py -q`
Expected: collection error, `No module named 'speedcam.reminder'`.

- [ ] **Step 3: Implement `speedcam/reminder.py`**

Page: US Letter portrait (12240 x 15840 twips), 0.75 in margins. Sign 2.0 x 2.5 in, centered; photo centered, scaled to fit 7.0 in wide by 4.6 in tall; message centered, Arial 20 pt, "Friendly reminder:" in bold, the rest regular. Pictures are inline `w:drawing`/`wp:inline` with EMU extents (914400 per inch), rIds `rIdSign` and `rIdCar`, docPr ids 1 and 2. Escape text with `xml.sax.saxutils.escape`. Sign drawn at 600 x 750 px: black rounded border inset, "SPEED" and "LIMIT" in Overpass weight 700, the number much larger in weight 800, all centered.

- [ ] **Step 4: Run to verify they pass**

Run: `$VENV/bin/python -m pytest tests/test_reminder.py -q`
Expected: all pass (the one-page tests run on the desktop, where soffice exists).

- [ ] **Step 5: Look at it.** Convert one cropped and one whole-frame reminder to PDF, then PNG, and view both. Expected: sign on top, picture with corner numbers in the middle, message below, one page.

- [ ] **Step 6: Commit**

```bash
git add speedcam/reminder.py tests/test_reminder.py
git commit -m "feat: printable speed reminder document"
```

### Task 2: Route, button, deploy

**Files:**
- Modify: `speedcam/web.py` (new route beside `/view`)
- Modify: `speedcam/static/app.js` (`detItem`, inside the over-limit block)
- Modify: `speedcam/static/style.css`
- Modify: `README.md` (one paragraph)
- Test: `tests/test_web.py`

**Interfaces:**
- Consumes: `reminder.reminder_docx`, `reminder.file_name` (Task 1); `rt.store.find`, `pass_from_row`.
- Produces: `GET /reminder/<path:p>` returning `application/vnd.openxmlformats-officedocument.wordprocessingml.document`, `Content-Disposition: attachment; filename=speed-reminder-...docx`, `Cache-Control: no-store`.

- [ ] **Step 1: Write the failing tests** in `tests/test_web.py`:
  - `test_reminder_downloads_a_word_file`: `row = rt.store.add(det(), "mph")`; GET `/reminder/` + snapshot is 200 with the docx mimetype, attachment filename `speed-reminder-2026-12-03-1200.docx`, a valid zip holding `word/document.xml`; the saved snapshot bytes are unchanged.
  - `test_reminder_refuses_what_it_cant_show`: 404 for `/reminder/snaps/../config.json`, `/reminder/snaps/2026-01-01/missing.jpg`, a real file under `snaps/` that is not in the recent list, and a listed pass whose snapshot file was deleted.
  - `test_reminder_uses_corrected_speeds`: add an L→R pass at 20 mph and a used L→R check (driven 18, measured 20) through `rt.update_config`; monkeypatch `speedcam.reminder.car_picture` to record the `Pass` it gets; its `mps` equals 18 mph in m/s within 0.01.
  - `test_over_limit_rows_offer_the_reminder`: app.js has `"/reminder/" + row.snapshot`, `"Print reminder"` and `.download`.

- [ ] **Step 2: Run to verify they fail**

Run: `$VENV/bin/python -m pytest tests/test_web.py -q -k reminder`
Expected: 404s where 200 is expected, and the app.js assertion fails.

- [ ] **Step 3: Implement.** Route: same `safe_join` and `snaps/` guard as `/view`; `find` then `pass_from_row`, 404 when either is None; build with `reminder_docx(path, passed, rt.cfg.settings)`, 404 on `OSError`. Button: in `detItem`'s over-limit block, an `a.remind` with text "Print reminder", `href = "/reminder/" + row.snapshot`, `download` set to the file name, appended to `info`. Style it like a small outline button in the row's colors. README: one paragraph under the page features saying what the button makes and that only listed passes have it.

- [ ] **Step 4: Run the whole suite**

Run: `$VENV/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add speedcam/web.py speedcam/static/app.js speedcam/static/style.css README.md tests/test_web.py
git commit -m "feat: Print reminder button on over-the-limit passes"
```

- [ ] **Step 6: Deploy and verify on the Pi.** Run the suite on the Pi from `~/speedcam-next` (rsync, then `python3 -m pytest -q`; the one-page tests skip there). Then `./deploy.sh`, `sudo systemctl restart speedcam`, confirm the service is active, download a reminder for a real over-limit pass from the recent list, and view it as PDF/PNG on the desktop.
  Expected: Pi suite passes; the downloaded file shows the real car with its stamp on one page.
