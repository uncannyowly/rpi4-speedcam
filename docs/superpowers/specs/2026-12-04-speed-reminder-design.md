# Printable speed reminder (short design)

Approved by Seth 2026-12-04.

## Intent

Seth wants to hand a driver who sped past a printed, friendly reminder: a speed limit sign, the
picture of their car with what the camera measured, and a note that the limit is 25 mph in
residential neighborhoods and that children with special needs live here. He prints it from a
Word file so he can add a line or sign it first.

## Goals

- A button on a pass that downloads a one-page Word (.docx) reminder for that pass.
- The page: speed limit sign at the top, the car's picture in the middle with the corner numbers
  (speed, date and time, weather), the message at the bottom.

## Non-goals and anti-goals

- Nothing is saved on the Pi; the file is made when the button is clicked.
- The reminder never appears on the public report or site.
- No new system packages on the Pi.

## Approaches

1. **Build the .docx on the Pi with the standard library (picked):** a .docx is a zip of XML
   parts; a fixed one-page template with two pictures needs only `zipfile`. Works offline, nothing
   to install.
2. **python-docx from apt on the Pi:** a nicer API, but another system package (and lxml) to keep
   on the Pi for one fixed page.
3. **Build it in the browser:** needs a JavaScript docx library fetched from the internet; the
   page is vanilla JS with no bundler.

## Design

- **Button:** "Print reminder" on each Recent passes row that is over the limit (the rows that
  get the red +N). It downloads `speed-reminder-YYYY-MM-DD-HHMM.docx` (the pass's local time).
- **Page:** US Letter, portrait, one page.
  - **Sign:** drawn on the Pi as a picture: white, black border, SPEED / LIMIT / the limit, in
    the bundled Overpass font (modeled on road-sign lettering).
  - **Picture:** cropped around the car as the report crops cars, with the same corner stamp as
    the full-picture view (`/view`): average speed top left, max and min top right, date and time
    bottom left, weather bottom right, using corrected speeds. When the car is too big to crop
    around, the whole picture is used.
  - **Message:** "Friendly reminder: the speed limit is 25 mph in residential neighborhoods.
    There are children with special needs in this area. Thanks!" (Seth's words, reworded to
    "children with special needs"; he may ask for his original wording.)
- **Limit:** the sign and the message use the limit and unit from Settings (25 mph today).
- **Editable:** the text is real Word text, not part of a picture.

## Known limit

Only passes still in the Recent passes list (the last 50) show the button.

## Left to the builder

Route name, module layout, sizes and spacing on the page, the sign's exact drawing, the button's
look (follow the existing row style; no em dashes).

## Changes after rollout (2026-12-04, Seth)

- **Message in blocks:** the speed limit sentence is its own paragraph; after a blank line comes
  "There are children with special needs in this area." with "Thanks!" on the next line.
- **Button from 5 over:** only passes at the limit plus 5 or more (30 mph and up, the same line as
  the report's "under 30" share) get Print reminder; the +N diamond still marks anything over 25.
- **Closing line:** "Thanks!" became "Please do the right thing. Thanks!" (Seth).
- **Page border:** a solid black 3 pt line around the page, 1/3 in in from the paper's edge (Seth).
- **Estimated speed:** "Your estimated speed was: {speed} {unit}" on the line under the speed limit
  sentence; the speed is the pass's corrected average, the same number as the picture's AVG corner
  (Seth).
- **Report link:** a 14 pt line at the bottom, "See our street's speed report:
  https://uncannyowly.com/speeders" (Seth). To keep one page, the picture fits 7 x 4.3 in and the
  top and bottom margins are 0.6 in.
