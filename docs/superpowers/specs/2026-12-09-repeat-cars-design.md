# Repeat cars in the gallery: design

Asked by Seth on 2026-12-09. Approved by Seth on 2026-12-09 ("approve, proceed").

## Why

Seth: "I'm trying to find repeat offenders." In the gallery he wants to click a caught vehicle,
get a small window with its picture, speed details and weather, and from there filter by the
same car and find similar vehicles. Of the two ways offered he picked the second: search for
look-alikes, then keep a list of repeat cars that he confirms and names, so the tally builds
up over time.

Then: "Can you make it more intelligent so that the more accurate matches I give it, the
better it recognizes?" How it learns is Claude's pick of three ways (see Approaches), part of
this approval.

## What the data allows (checked 2026-12-09)

- Every pass keeps the full 1280x960 frame and the car's box (`bbox`). Cars are usually
  140 to 180 px wide: colour, body shape, wheels, roof and lettering show clearly. Plates
  don't (side view, too small), so "same car" means "looks the same", confirmed by Seth.
- About 600 passes a day; 4,000 since Dec 3. Speeders' pictures are kept 365 days, others'
  30 (`keep_speeder_days`, `keep_days`). Night passes are mostly headlights.
- **Memory traffic costs camera frames.** With capture at 65 fps, one low-priority core
  doing memory-heavy work made the camera drop frames: a 64 MB copy loop 1,337 per 30 s,
  the fingerprint model about 3 per second while it runs, a CPU-only loop none. Normal
  background rate is about 5 an hour. This is also the likely cause of the shelved H.264
  live view's drops.

## Goals

- Clicking a gallery card opens a small window: the picture, speeds, direction, time,
  weather, and the car's name and tally when it is a named car.
- **Find similar:** look-alikes of that pass from every day that still has pictures, best
  match first.
- **Same car:** Seth ticks the look-alikes that really are that car and names the car once
  ("blue FJ"). A tick can be undone.
- **Car filter:** the gallery shows every pass of a named car across all days.
- **Repeat cars list:** named cars with passes, speeding passes, fastest, last seen and
  usual time and direction, sorted by speeding passes.
- **Flags:** a new pass that looks like a named car gets a "Looks like blue FJ?" tag on its
  card, confirmed or dismissed with one click.
- **Learns from Seth's answers:** every tick, confirmed flag and dismissed flag makes
  matching better: for that car at once, and for every car once enough cars are confirmed.
  The page shows how well matching is doing, so he can see it improve.

Non-goals: plate reading; the live page's recent-pass cards (they keep opening the stamped
picture); alerts or notifications; changing how long pictures are kept; night matching
beyond what the model manages; retraining the image model itself.

Anti-goals:

- Costing camera frames while a car is in view (speed measurement comes first).
- Names, matches or tallies anywhere on the public report or uncannyowly.com.
- A button that deletes a pass, a picture or the log. Undoing a tick only removes the label.
- A gallery that gets slow: a look-alike search answers in a couple of seconds.
- Matching that gets worse as Seth answers: what it learns is used only when it beats the
  plain fingerprint on his own confirmed matches.

## Approaches

How look-alikes are found:

- A. Colour and shape only: costs the Pi nothing, but most cars are white, silver, grey or
  black, so a white SUV would bring back every white SUV.
- **B. A small image-recognition model on the Pi, run only while the road is empty.
  Picked** (Seth: "go with ... your rec"). MobileNetV2 from the ONNX model zoo, cut at its
  pooling layer (9 MB, 1,280 numbers per car), on the Pi's own OpenCV 4.10 `cv2.dnn`: no
  new packages. Tested on 2,312 daytime passes: the first match was the same car for the
  blue FJ (other direction, two hours later), the red utility truck (5 of its top 10), a red
  CX-5 and a teal Equinox; the rest were same-colour, same-shape look-alikes. Cars going
  right to left are mirrored so every car faces the same way. The Pi's fingerprints equal
  the PC's (cosine 1.0000). 0.15 s per car on one core; the 224 px input matched better
  than 128 px, and the empty-road rule makes its cost harmless.
- C. A bigger model on Seth's PC: best matching and word search, but the search works only
  while the PC is on, and pictures must be copied off the Pi.

How it learns from Seth's answers:

- L1. Each car remembers its looks: confirmed passes become reference pictures, dismissed
  flags "not this car" examples. Helps each named car at once; nothing for cars not named.
- **L2. L1, plus it learns the street. Picked.** Flag sensitivity tunes itself from his
  answers, and once several cars are confirmed it learns from all his ticks which
  fingerprint details tell cars apart here and which are lighting, direction or background.
  That improves Find similar for every car, even ones never named. It replays his past
  matches and switches to what it learned only when that ranks them better than the plain
  fingerprint. A refit takes about a second on the Pi.
- L3. Retrain the image model itself on Seth's PC graphics card: the biggest possible gain,
  but it needs hundreds of confirmed cars, a training setup on the PC, and fingerprinting
  every picture again after each retrain.

## Design

### Fingerprints

- One per pass with a picture, from the car's box (a little margin), mirrored when going
  right to left, letterboxed to 224 px, through the cut model, scaled to length 1.
- A worker in its own low-priority process, like the nightly report. It never runs in the
  camera's process: OpenCV's thread setting is per process and would change capture's.
- It fingerprints one car at a time, only while the camera tracks no object, and stops
  between cars until the road is empty again. New passes first, then the backlog newest
  first (about 4,000 now: ten minutes of empty road).
- Stored under `data/` next to the log, kept after a picture ages out (small; tallies and
  flags keep working).
- Searches must stay light on memory too: fingerprints compact enough that a search over a
  year of passes reads a few MB, and only passes that still have pictures are searched.
- A pass not fingerprinted yet (the road has been busy) goes to the front of the queue when
  Seth asks for its look-alikes, still at the next empty moment; the page says it's getting
  ready. While the backlog lasts, look-alike results say how many older pictures aren't in
  them yet.
- The worker writes only fingerprints and flags; the page's actions write only the
  named-cars file. Neither process writes the other's files.

### Named cars

- Kept in one file under `data/` (written whole, then swapped in, like the config): each
  car's name, its confirmed passes (by snapshot name), and passes dismissed for it.
- A pass belongs to at most one car. Renaming is allowed; there is no delete button, and a
  car whose ticks are all undone simply drops off the list.
- The first tick in a look-alike search makes the searched pass part of the car too. A
  look-alike already in another car shows that car's name instead of a tick box (undo it
  there first).
- A pass is a speeding pass by the report's own rule (confident, shown speed over the
  limit), the same as the cards' diamond.
- When the worker fingerprints a pass (new or backlog), it compares it with every named
  car (see Learning). Above the flag threshold, the pass's card and window show the flag.
  Confirming it is the same as a tick; dismissing it is remembered so it doesn't come back.
  Cars named later find their older passes through Find similar, not flags.

### Learning from Seth's answers

- **Answers:** a tick or a confirmed flag says "same car"; a dismissed flag says "not this
  car"; a pass confirmed as one car is "not" every other named car. Look-alikes he scrolled
  past without ticking count for nothing (he may not have looked closely).
- **Each car's looks:** a named car is matched against all its confirmed passes (closest
  one counts), so each tick adds a look: the other direction, sun, shade. A pass closer to
  the car's dismissed look-alikes than to its confirmed passes isn't flagged. Find similar
  on a pass of a named car searches with all its confirmed passes and leaves out passes
  already dismissed for it.
- **Self-tuning flags:** the flag threshold starts at a value measured on the real passes
  (rather mostly right than catching all) and is reset from his answers: flags confirmed,
  flags dismissed, and ticks that were never flagged. It keeps flags right about four times
  in five.
- **Learning the street:** from all confirmed cars, the worker learns a change to the
  fingerprints that shrinks the differences between passes of one car (light, direction,
  lane, background) next to the differences between cars; for example, within-car
  whitening on reduced fingerprints. Searches and flags use it only after a replay of his
  confirmed matches (each confirmed pass: does another pass of its car come up among its
  first look-alikes?) shows it ranks them better than the plain fingerprint, and only with
  enough confirmed cars; otherwise the plain fingerprint stays.
- **Rebuilt from the answers:** each refit starts from scratch from all current answers, so
  undoing a wrong tick also undoes what was learned from it. Refits run in the worker after
  new answers, while the road is empty (about a second), and go in their own file under
  `data/` for the page to read.
- **Progress:** the Repeat cars list ends with one plain line from the same replay and the
  flag answers, for example "Of your confirmed passes, 17 of 20 come up in the first 10
  look-alikes of their car. Flags: 9 of the last 10 were right."

### The window

Gallery only; clicking the card's picture opens it instead of a new tab:

```text
+---------------------------------------------------+
| [ picture, cropped around the car's box ]      X  |
|  34 mph ->  +9         Mon Dec 8, 2:24 PM          |
|  min 28 . peak 37      Eastbound                   |
|  day, sunny, 46 F                                  |
|  Blue FJ: 6 passes, 4 speeding        (if named)   |
|  [Find similar] [Full picture] [Print reminder]    |
+---------------------------------------------------+
```

### Look-alikes

Find similar turns the gallery into ranked results; Back returns to it:

```text
Look-alikes of Mon Dec 8, 2:24 PM                   [Back to gallery]
Same car as: [ blue FJ      ]   (name once; each tick adds to it)
[pic 21 <- Dec 8 4:06 PM  (x) same]  [pic 27 -> Dec 8  ( ) same]  ...
```

The Speed and Way filters still apply (for example, only speeding look-alikes); Day and
hours don't, since results span days.

### Car filter and repeat cars

A Car filter in the gallery (named cars) shows that car's
passes across all days, newest first. A Repeat cars list on the Gallery page:

```text
Repeat cars          passes  speeding  fastest   last seen   usually
[pic] Blue FJ           6        4      37 mph    Dec 8       2-4 PM, eastbound
[pic] Red truck        11        2      31 mph    Dec 9       10 AM-2 PM, both ways
```

Clicking a car applies the Car filter.

### Copy

Plain words, no em dashes; the gallery's existing card style.

## Left to the builder

File formats and names, API routes, how the worker learns the road is empty, fingerprint
compaction, the flag threshold's starting value (measured on the real passes) and its
tuning rule, the learning method, how many confirmed cars before learning the street is
tried, the replay measure and the progress line's words, layout details, model file
placement (committed with its source and Apache-2.0 notice, license to confirm), test split.

## Verification

- On the Pi, the test cars above: Find similar puts their known repeats in the top results.
- The `dropped` counter with the worker running through a day stays near the usual rate
  while cars pass; the backlog never runs with a car in view.
- In Chrome against the Pi: window, look-alikes, ticking and naming, Car filter, Repeat
  cars list, a flag on a new pass, undoing a tick. A search answers within about 2 s.
- The public report and published site show nothing new.
- Learning, with made-up fingerprints in tests: when passes of one car differ along a
  nuisance direction (like light or direction), the learned version ranks them higher and
  switches on; with labels that mean nothing it stays off; undoing ticks changes the refit.
- On the Pi after Seth has confirmed a few cars: the progress line shows, and refits don't
  raise `dropped` while cars pass.
