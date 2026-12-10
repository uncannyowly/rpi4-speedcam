# Remove passes from the Gallery: design

Date: 2026-12-10. Status: approved by Seth on 2026-12-10.

## Intent

Seth wants to clean up the Gallery: night pictures where nothing can be seen, and other passes he
doesn't want (people, glare, junk). He asked for a Remove button in the pass window and in the
gallery. When asked whether a removed pass should still count, he chose the whole pass: the
picture and its speed both leave the counts, the report and the signs. The camera keeps saving
overnight pictures as it does now.

## Goals

- A **Remove** button in the pass window and on every Gallery card (day, car and look-alike views).
- A removed pass disappears everywhere the camera shows passes: the Gallery, the live page's list
  and signs, the Pi's report page, the public website and its weekly image, named cars' tallies
  and look-alike searches.
- A slip is never final on one click: Undo right on the page, and the picture is kept out of
  sight for 30 days before it is deleted for good.

## Non-goals

- A bulk "remove this day's dark pictures" button (offered; not taken up).
- A page listing removed passes. Recovering one after leaving the page is a job for Claude
  within the 30 days.
- A Remove button on the live page's Recent passes.
- Any change to which pictures are saved.

## Anti-goals

- One click that can take away more than one pass.
- Anything labeled "Clear" (Seth read "Clear all" as "clear the list" on Dec 4 and lost passes).
- Rewriting the detection log on a click.
- Extra work on the camera's busy path: removal is a small file move and a list update.

## Constraints

- Never press Remove on the live Pi to test it: check it on a local preview over copied data.
- Names and text go into the page with `textContent` only. No em dashes in any copy.
- The public repo gets no data, config or secrets.

## Approaches

1. **A "removed" list (picked).** The log stays as it is. Remove adds the pass to a list file and
   moves its picture to a hidden folder; every reader of the log skips listed passes. Undo takes
   it off the list and puts the picture back. Costs: the two readers of the log must honor the
   list. Gains: the original record stays, so no removal is final by accident.
2. **Rewrite the log on every Remove.** Rejected: each click rewrites the file the camera is
   appending to, and a crash mid-write (the Dec 5 power cut left a damaged line) could damage the
   whole log; Undo is hard; the report's safety check refuses a shorter log.
3. **A "removed" column in the log.** Rejected: it needs the same rewrite.

Seth handed over the how; Claude picked 1 and said so before writing this.

## Decisions

Seth's: Remove takes the whole pass (picture and speed), in the window and in the gallery; keep
saving overnight pictures.

Claude's calls (Seth can change any of them when approving):

- **List file:** `data/removed.json`, snapshot path -> removal time. Written whole to a temporary
  file and renamed over the old one.
- **Pictures:** moved to `data/removed/` under the same path (`data/removed/snaps/<day>/<file>.jpg`).
  The nightly job deletes removed pictures 30 days after their removal; the list entry stays, so
  the pass stays removed.
- **Readers:** the store (live list, today's signs, the since-boot count, gallery day rows, `find`)
  and the report reader (Pi report page, public site, weekly images) both skip listed passes. The
  car service drops them from searches and car tallies. `cars.json` is not touched, so Undo
  brings a pass back into its car.
- **Public site:** its "the log got shorter" safety check counts the log's rows, removed ones
  included, so removals don't block publishing; weekly images are redrawn when the list changes.
  The website updates at the next nightly publish, or at once with Publish.
- **Page:** one click, no pop-up. In the Gallery the card shrinks in place to
  "Removed: 38 mph at 12:55 PM." with an **Undo** button, until the page reloads. In the pass
  window, Remove closes the window and shrinks that card the same way. The button's tooltip:
  "Takes this pass out of the gallery, counts and report. The picture is deleted for good after
  30 days."
- **API:** `POST /api/passes/remove` and `POST /api/passes/restore` with `{"snapshot": ...}`.
  Unknown or missing picture: 404; already removed (or not removed, for restore): 409.

## Left to the builder

How the store recomputes today's signs after a removal; locking between the camera's appends and
a removal; the shrunken card's styling (it should look like the gallery's cards).
