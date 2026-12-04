# Calibration checks that correct speeds (short design)

Approved by Seth 2026-12-04.

## Intent

Seth drives past the camera at a known speed (GPS app) and logs what he drove and what the
camera read. Today only the latest check is kept and it is only printed on the report. He
wants every check kept and averaged into a correction, so speeds get more accurate as he logs
more drives, and he chose to **re-correct everything**: a new check changes the speeds of
passes already logged, everywhere they are shown.

## Goals

- Keep every calibration check, with the direction driven.
- Correct speeds per direction by the average of that direction's checks.
- Apply the correction everywhere a speed is shown or judged; the log keeps raw readings.

## Non-goals and anti-goals

- No fixed mph offset: a calibration error grows with speed, so the correction is a ratio.
- Nothing in the page deletes a check (Seth reads "clear" as "clear the list"; data stays).
- The CSV log is never rewritten with corrected speeds.

## Approaches

1. **Correct when reading (picked):** the log keeps the camera's raw readings and the Pi
   applies the current per-direction factor wherever it reads or shows a speed. History is
   always judged by the best average; switching a bad check off undoes it.
2. **Correct when logging:** bakes one factor into each pass; can't re-correct history,
   which Seth ruled out.
3. **Correct in the browser:** misses the report, the pictures and retention, and splits
   the math across two languages.

## Design

- **Check record:** date, driven, measured, unit, **direction** ("L→R" or "R→L"), **use**
  (on/off). Kept in config.json as a list, oldest first, at most 100. A check can't be used
  without a direction. A check whose camera reading is more than 50% away from the driven
  speed is refused as a likely typo.
- **Today's check** (2026-12-04, drove 10, read 13, mph) has no direction: it is kept, off,
  until Seth picks its direction in the list. The old single `cal_check` key in config.json
  is read into the list this way.
- **Factor per direction** = mean of driven ÷ measured over that direction's checks that are
  on. A direction with no checks on has factor 1 (uncorrected). Corrected speed = raw × factor,
  for the pass average and its half-second min and peak.
- **Where it applies:** the signs (store summary, including the since-boot count's floor),
  the recent list and the LED flash (rows the page gets are corrected copies), the live
  view's per-car speeds, the picture corners (`/view` and report crops), every report page
  and the weekly image, and the speeder test that decides which snapshots are kept longer.
  Report crop file names carry the factor so a new correction redraws them.
- **Page:** the check form gets a "Which way did you drive?" choice and a list of every check
  (date, way, drove, read, how far off) with a Use switch, and a way picker on checks that
  have no direction. A status line says, per direction, how far off the camera reads and how
  many drives that comes from.
- **Report:** "How it's measured" says each direction's correction and how many drives it
  rests on (or that speeds are not corrected yet), and the latest check date.
- **API:** config updates gain `add_cal_check` (one new check) and `edit_cal_check`
  (index plus direction and/or use). Neither can remove a check.

## Known limit

Checks describe the current calibration line. If Seth redraws it, the old checks no longer
apply and he should switch them off.

## Left to the builder

Module layout, how the store keeps directions for the since-boot count, exact copy and
styling of the list (follow the existing form's look; no em dashes).

## Changes after review (2026-12-04)

- **Retention keeps more, never less:** a snapshot is kept as a speeder's if either its raw or
  its corrected speed is over the limit. Judging by the corrected speed alone would let a check
  that is later switched off cause pictures to be deleted for good.
- **Weekly images follow the correction:** each weekly image is still drawn once, but when the
  checks in use change, every week's image is redrawn (the factors used are recorded in
  `data/week_corrections.json`, off the public site).
