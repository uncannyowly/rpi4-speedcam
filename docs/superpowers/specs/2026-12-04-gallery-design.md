# Snapshot gallery (short design)

Approved by Seth 2026-12-04 ("those all work, please proceed"), with his follow-ups: each car
keeps its full card, 25 cards per page by default with 50 and 100 as choices.

## Intent

Recent passes only reaches back 50 cars, so a speeder from this morning or last week can't be
found again, and can't get a printed reminder. Seth wants every saved picture browsable on the
main page, filtered by day and time (and speed and direction), with the same card and Print
reminder button the recent list has. Recent passes shrinks to the last 25.

## Goals

- A Gallery section on the main page with every pass that still has its picture.
- Filters: day, time of day (from and to hour), speed (all, over the limit, limit plus 5 and up),
  direction. Newest first, 25 cards per page (50 or 100 on request), Previous and Next.
- Each card is the Recent passes card: picture with the car's box, speed, direction, time,
  weather, min and peak, +N, low confidence tag, Print reminder at 30 and up, picture view link.
- Print reminder and the stamped picture view work for any pass with a picture, not only listed ones.
- Recent passes holds the last 25.

## Non-goals and anti-goals

- Nothing in the gallery deletes or hides anything; pictures leave only by the existing retention.
- The gallery is the Pi's page only; nothing goes to the public site.
- No live updating of the gallery; changing a filter (or the page) reloads it.

## Approaches

1. **Read the log per request, small previews made on demand (picked):** the gallery asks the
   Pi for one day's passes; the Pi reads that day's lines from detections.csv and serves 400 px
   previews of the snapshots, cached by the browser. No new files on the Pi.
2. **Keep an index or saved thumbnails:** faster for a year of data, but new files to keep in step
   with retention; not needed at ~550 passes a day.
3. **Use the full pictures as thumbnails (as Recent passes does):** 215 KB each, 5 to 20 MB per
   page; too slow on a phone.

## Design

- `GET /api/gallery/days`: days that have a snapshot folder, newest first.
- `GET /api/gallery?day=&from=&to=&min=&dir=&page=&per=`: the day's passes whose picture still
  exists, corrected like the page's rows, filtered (from <= hour < to, shown speed >= min,
  direction), newest first, one page; with the total and page count. `per` is 25, 50 or 100.
- `GET /thumb/<snapshot>`: a 400 px wide preview, cached a week by the browser.
- The pass lookup behind `/view` and `/reminder` falls back to that day's lines in the log.
- Paths for `/view`, `/reminder` and `/thumb` must stay inside `snaps/` (closes the hole the
  reminder review found, where `/view/snaps/../file` served other files in data/).
- Page: Gallery below the live view and Recent passes, full width, green heading like Recent
  passes; controls in one row; cards in a grid; Previous, "Page 1 of 7, 163 pictures", Next.

## Left to the builder

Card grid sizing, control labels, preview size and quality, how the log lines are read quickly.

## Changes after rollout (2026-12-04, Seth)

- **Its own page:** the gallery moved off the main page to `/gallery`, opened by a Gallery button
  beside Report (new tab, like Report). The card code is shared by both pages in `cards.js`.
- **Recent passes holds 10.**
