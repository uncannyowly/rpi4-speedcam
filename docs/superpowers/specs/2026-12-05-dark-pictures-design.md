# Dark pictures off the report's Fastest passes (short design)

Approved by Seth 2026-12-05 ("go").

## Intent

The report's Fastest passes cards show the six fastest passes with their pictures. At night those
pictures are black with a pair of headlights, so the cards show nothing a reader can see. Seth wants
night passes off those cards.

## What the pictures showed

Mean brightness (0 to 255, whole frame) of the saved pictures on 2026-12-05: day 88 to 103, night 2
to 3. Dusk and dawn are split: about half are as black as night (5:41 pm, 7:01 am), the rest range
from dim to clear. Looked at by eye: under about 20 is headlights only, 23 shows a dark sedan, 35
shows a school bus plainly. So the clock's daypart label alone would leave black dusk and dawn
cards in.

## Goals

- A pass whose picture's mean brightness is under 20 is "too dark", whatever its daypart.
- Fastest passes shows the six fastest confident passes that are not too dark. When too-dark passes
  were skipped, one line under the cards says how many, e.g. "2 faster passes left out: too dark
  to see."
- TOP SPEED stays the fastest confident pass, dark or not (a number, no picture).
- The weekly image's Fastest pass panel keeps the true fastest pass's numbers; when its picture is
  too dark, the picture box says "Too dark to see" instead of showing a black picture.

## Non-goals and anti-goals

- Night passes still count everywhere else: totals, tiles, charts, tables, the under-30 share.
- Nothing is deleted or hidden on the Pi's own pages (Recent passes, gallery).
- No new column in the log; brightness is measured when the report is built.

## Approaches

1. **Measure each picture's brightness when the report is built (picked):** matches what Seth sees,
   catches black dusk and dawn pictures, keeps lit twilight ones. Costs a small decode per checked
   picture in the report's own low-priority process; only passes faster than the sixth card are
   checked, and each is checked once per build.
2. **Use the logged daypart (night only):** no image work, but half the dusk and dawn cards stay
   black.
3. **Drop night, dusk and dawn:** also drops well-lit twilight pictures (5:20 pm reads 84, about as
   bright as day).

## Left to the builder

Where the brightness check lives, the exact note wording for a short list, caching within a build.
A picture that is missing or unreadable is not "too dark" (the card shows "No picture", as before).
