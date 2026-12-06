# Day calendar on the speeder report (short design)

Approved by Seth 2026-12-06 ("go").

## Intent

Neighbors reading the report want to check one day: how fast people drove that day and who went
fastest. Seth wants a month calendar inline on the report, easy to see near a corner rather than on
a page of its own. Clicking a day opens a popup with that day's numbers and a photo of its fastest
car. Days that were worse, with over 50% Speeders, are tinted so they stand out before anyone
clicks.

## What the data showed

Dec 3 to 5, by the report's rules and corrections: daily Speeders share 24.7% (Dec 3, a partial
day), 40.5% and 19.5%; daily top 37 to 51 mph; daily slowest 5.1 to 6.8 mph, which is someone
turning in or parking just above the 5 mph floor. Saturday's top pass (51 mph at 12:54 AM) is too
dark to see.

## Goals

- Every report page shows a month calendar at the top right, beside the headline numbers: Last 7
  days, Last 30 days, each month page, and the Pi's own report view. On narrow screens it sits
  under the numbers. On wide screens the six tiles become two rows of three to make room.
- A month page shows its own month. The 7- and 30-day pages and the Pi's view show the month of
  the page's last day. ‹ and › link to the nearest earlier and later months that have a page
  (public: `month/YYYY-MM.html`; the Pi's view: `/report?start=…&end=…` for that month).
- Weeks start on Sunday. A day is a button when it has passes and is on or before the day the
  pages end (yesterday for the nightly build, today for Publish now). Other days are plain.
- A day is tinted when over 50% of its confident readings are Speeders and it has at least 20
  confident readings, so a quiet day can't be tinted on 2 of 3 cars.
- Clicking a day opens a card over the page that closes with Close, Esc, or a click outside it:
  - the day, e.g. "Fri, Dec 4";
  - a photo of the day's fastest car: the fastest confident pass that was a Speeder and whose
    picture can be seen, as the stamped crop the report already makes. When the day's fastest
    pass was too dark, a line says so, e.g. "The fastest, 51 mph at 12:54 AM, was too dark to
    see.";
  - AVERAGE; TOP with its time; SLOWEST with its time;
  - "934 vehicles, 41% Speeders", which explains the tint.
- The numbers follow the report's rules: vehicles at or above the floor, speeds from confident
  readings only, calibration corrections applied.

## Non-goals and anti-goals

- No JavaScript and no inline styles: the public site's policy is
  `default-src 'none'; style-src 'self'`.
- No photo of a driver who wasn't a Speeder. On a day without a Speeder whose picture can be seen,
  the card has no photo, so a calm day's fastest driver isn't singled out.
- Photos download only when a card opens (lazy images inside a closed popup), so the page doesn't
  get heavier.
- Day by day and every existing figure stay as they are.

## Approaches

1. **The browser's built-in popup (HTML `popover`, picked):** each day is a button with
   `popovertarget`, and the card is a `popover` element styled from style.css. No script, fine
   under the site's policy, with Esc and click-outside built in. Supported since Chrome 114,
   Safari 17 and Firefox 125; older browsers show the calendar without cards.
2. **`:target` cards:** each day links to `#day-YYYY-MM-DD` and CSS shows the matching card. Works
   in old browsers, but every click changes the address and the back button, and closing needs a
   link.
3. **`<details>` flyouts:** each day opens inline and pushes the grid apart, which is awkward in a
   7-column grid.

## Left to the builder

Wording and styling in the report's road-sign look (Overpass Mono numbers like the tiles), card
width, tint color (legible on the dark theme), where day figures are computed (report.py) and drawn
(render.py), and reusing publish.py's dark check and crops. Times as "12:30 PM". A day whose
picture is missing shows no photo, like a card with "No picture" today.
