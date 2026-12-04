# Speeder report, weather and time of day, and a new look

Date: 2026-12-03. Builds on the speed camera in `2026-12-03-speedcam-design.md` (branch `build`).

## Why

Seth wants an ongoing record of speeders on his street that he can share with his
neighbors. Weather and time of day back that up: they show when speeding happens and in
what conditions. The page should also stop looking bland. Posting to X was considered and
dropped (Seth's call).

Success: a neighbor opens one link and sees, for the last week or month, how many cars
passed, how many sped, when and in what weather, the speed 85% of drivers stay under,
and the worst passes with a cropped picture. Seth can also print the same report to PDF
and drop a weekly summary picture into a group chat.

## Goals

1. Each pass records the weather and the time of day (dawn, day, dusk, night).
2. A speeder report for any date range: on the Pi (printable), on a public web page
   refreshed nightly, and as a weekly summary image.
3. A redesigned live page in the "A + B" style Seth picked (details below).
4. Snapshots saved clean (no burned-in labels); boxes and speeds are drawn by the page.

## Non-goals

- Posting to X or any social network.
- Plate reading, plate blurring (plates aren't legible at this distance), identifying
  drivers.
- Exposing the Pi to the internet. Only finished static files leave the house.
- Accounts or logins on the Pi page (it stays LAN-only, as today).

## Anti-goals (would make it a failure even if it works)

- A wrong number publicly pinned on a neighbor: only confident passes count toward
  speeds, the report shows how many low-confidence passes were left out, and it states
  the date of the last calibration check.
- Anything on the public site that runs code or can be written to from the internet.
- The report work making the camera drop frames (the Pi is already under-volting).
- Full frames on the public site: they show Seth's house and the neighbors' homes and
  driveways. Shared pictures are crops around the car.

## Decided by Seth

- Report audience: neighbors. All three outputs: printable report, public web page,
  weekly summary image.
- Posted limit: **25 mph**.
- Hosting: a hardened web server container on his Docker host (mrbubbles,
  192.168.1.101, Portainer), behind his reverse proxy, on uncannyowly.com or another
  domain.
- Delivery: **the Pi uploads finished files** (approach 1 below).
- Look: **A + B** from the mockups: A's road-sign layout (green guide signs, white speed
  plates, yellow warning diamonds, dashed yellow lane line, dark asphalt background,
  highway-sign lettering), B's CCTV overlay on the live view, and B's LED readout for the
  average speed, with the white MIN and TOP speed signs tilted behind it on either side.
- The CCTV overlay appears only in the browser, never in saved snapshots.

## Approaches considered (how the public page gets its data)

1. **Pi uploads finished files (chosen).** The Pi builds the whole report as static files
   and copies them over SSH (rsync) to one folder on mrbubbles. The Pi's key there is
   locked to writing into that folder. The container only serves that folder, read-only.
   No code runs on the public side.
2. Container pulls from the Pi. No credentials on the Pi, but the internet-facing
   container would run code and need a path into the LAN. Rejected: one hop from the LAN
   if broken into.
3. Pi uploads to a web form in the container. No SSH key, but the public container runs
   upload code that must be guarded. Rejected for the same reason.

## Design

### 1. Data recorded per pass

New CSV columns, appended after the existing ones (old logs are rewritten in place, as
the store already does for new columns):

| column      | content |
|-------------|---------|
| `weather`   | Home Assistant condition string at the time of the pass (`sunny`, `clear-night`, `cloudy`, `partlycloudy`, `rainy`, `pouring`, `fog`, `snowy`, ...), blank if unknown |
| `temp`      | outside temperature as a number, blank if unknown |
| `temp_unit` | `°F` or `°C`, from HA |
| `daypart`   | `dawn`, `day`, `dusk` or `night` |
| `bbox`      | `x y w h` of the car in the 1280x960 snapshot |

**Weather source.** Home Assistant at `http://192.168.1.234:8123`, entity `weather.home`
(met.no; configurable). The service polls `GET /api/states/<entity>` every 10 minutes and
keeps the latest reading; a pass gets the latest reading if it is under 30 minutes old,
otherwise blank. HA being down never affects the camera. Auth: a long-lived token from a
**dedicated non-admin HA user** (`speedcam`), stored on the Pi in `~/speedcam/secrets.json`
(mode 600, never returned by any API, excluded from `deploy.sh`). The Settings panel shows
"Home Assistant: connected / not set up / error (with the reason)".

**Time of day.** Computed on the Pi from the sun's elevation at the pass time and the
home's latitude/longitude (no outside service): `day` above -0.833° (sunrise/sunset),
`dawn`/`dusk` between -6° and -0.833° (civil twilight, morning vs evening), `night` below
-6°. Latitude/longitude are read once from HA's `GET /api/config` and saved in
`config.json` (editable in Settings if HA isn't set up).

**Speed limit.** New setting `speed_limit` (default 25, in the display unit). A pass is a
**speeder** when its average speed, rounded to a whole number as displayed, is above the
limit (25.3 shows as 25 and is not a speeder; 25.6 shows as 26 and is "+1"). "10 or more
over" (35+ at 25) is the excessive tier shown in the report.

**Clean snapshots.** `draw_detection` is no longer burned into saved snapshots; the
snapshot is the clean frame and `bbox` records where the car was. The Pi page draws the
box and speed over the thumbnail. The live MJPEG stream keeps its server-drawn hot spots,
calibration line and live boxes (that is "in the UI"), but drops the burned-in fps text,
which moves to the browser overlay.

**One-time migration of the existing log** (run once, idempotent, backs up the CSV first):
- Rows logged before the timezone switch (2026-12-03 17:26 CST) were stamped in GMT: they
  are the rows before the first backwards time jump of more than 5 hours; subtract 6 hours.
- `bbox` for old rows is recovered from the burned-in red box in their snapshot (pixels
  close to BGR (60, 60, 255), bounding rectangle of the largest such outline). Crops of
  old snapshots will still show the old label; acceptable.
- `weather`/`temp` filled from HA history (`/api/history/period`, HA keeps ~10 days);
  `daypart` computed.

**Report floor (Claude's call, a setting).** The camera can't tell a car from a person.
Passes slower than `report_floor` (default **5 mph**) are left out of the vehicle count
and every speed figure, and the report says how many ("N slower than 5 mph left out:
people walking, cars parking"). Evidence for 5 rather than higher: of the first 95
confident passes only 1 was under 5 mph, and an 8.5 mph pass was a pickup slowing to
park, a real vehicle. Cyclists (10 to 15 mph) count; they are vehicles on the street.

**Retention.** Today the store keeps the newest 5,000 snapshots, a few days at the
current traffic (about 900 passes a day), so monthly reports would lose their pictures. New rule by age: all
snapshots kept 30 days; snapshots of speeders kept 365 days; CSV rows kept forever. The
SSD has 434 GB free; this is roughly 10 GB. Both ages are settings.

### 2. Report

One report builder (Python, on the Pi) produces the same report for any date range. All
speed figures use confident passes only; counts of vehicles include every logged pass at
or above the report floor. "Top speed" and the "6 fastest" are ranked by each pass's
average speed (the same number the speeder rule and "+N over" use, and less noisy than
a half second); each also shows that pass's half-second peak ("peaked at 47"). Claude's
call.

Contents, top to bottom:
1. **Header:** the site title (setting `site_title`, default "Golden Eagle Speed Cam"),
   date range, posted limit.
2. **Headline:** vehicles counted; percent over the limit; percent 10 or more over; the
   speed 85% of drivers stayed at or under (85th percentile, nearest-rank); average speed;
   top speed with its date, time, daypart and weather; low-confidence passes left out.
3. **When:** speeders by hour of day (24 bars: all vehicles vs speeders); percent speeding
   by daypart (dawn/day/dusk/night, with counts); weekdays vs weekends.
4. **Which way:** each direction's vehicle count, percent speeding, average.
5. **Weather:** percent speeding by condition group (clear, cloudy, rain, fog, snow/ice,
   unknown), with counts.
6. **Day by day:** vehicles and percent speeding per day (shown when the range is longer
   than one day).
7. **Worst passes:** the 6 fastest confident passes: crop around the car (bbox plus a
   margin, at least 480 px wide, scaled to 640 px), speed, "+N over", date and time,
   daypart, weather. Night crops show headlights; that is expected.
8. **How it's measured:** one paragraph (follow the car along a measured line, fit speed
   against the camera's own timestamps), the calibration distance, and the last
   calibration check, plus "Measured by a home camera, not an official speed check."

Charts are inline SVG generated by the builder. No JavaScript in the report.

**Calibration check.** Settings gets a "Calibration check" record: date, the speed Seth
drove (from a GPS app), and what the camera read. The report prints the latest one, or
"not checked yet".

### 3. Where the report shows up

**On the Pi:** a **Report** button opens `/report` with presets (last 7 days, last 30 days,
this month, last month) and a custom date range, the rendered report, and buttons for
Print / Save as PDF, Download weekly image, and Publish now with the last publish result.
The print stylesheet switches to a light page (black on white, borders kept) so it prints
well.

**Public site** (static, built into `~/speedcam/data/site/`), served at
**https://uncannyowly.com/speeders/** for now and later at **goldeneaglespeedcam.com**
(Seth's decision; he will set up the custom domain's proxy himself):
- `index.html`: last 7 days. `30-days.html`: last 30 days. `month/YYYY-MM.html`: one per
  month that has data, linked from an archive list. `week/YYYY-Www.png` plus
  `week/latest.png`: weekly images. `img/`: crops. `fonts/`, `style.css`.
- Every link and asset URL is relative (`style.css`, `../style.css`, `img/...`), so the
  same files work under `/speeders/` and at the root of the future domain.
- Page title "Golden Eagle Speed Cam" (setting `site_title`, Claude's call from the
  domain name).
- No JavaScript at all (also immune to Cloudflare Rocket Loader on uncannyowly.com).
- `<meta name="robots" content="noindex">` plus an `X-Robots-Tag: noindex` header: it is
  for neighbors with the link, not search engines. A `robots.txt` that disallows
  everything is included for the future domain root (crawlers ignore it under a path).
- Dark A+B style, same as the Pi page.

**Weekly image:** a 1200x675 PNG drawn with Pillow: title sign, week dates, vehicles,
percent over the limit, 85th percentile, top speed, a small speeders-by-hour chart, and
the worst pass crop. Made every Monday for the previous Monday to Sunday.

**Publishing:** nightly at 00:15 local, and on "Publish now". Runs as a separate, niced
process (`nice -n 15 python3 -m speedcam.publish`) started by the service, so report work
can't stall the capture loop. It rebuilds the site into a staging folder, then
`rsync -a --delete` to the target. Settings: publish on/off, target
(`user@192.168.1.101:`), key path (`~/.ssh/speedcam_publish`, ed25519, generated on the
Pi). A failure is logged and shown on the Report page; it never affects the camera.
"Clear all" detections now warns that it also empties the report history (the next
publish will then publish an empty report).

### 4. The web server container (on mrbubbles)

- Folder: `/srv/speedcam-web/` on mrbubbles' root disk (compose file, nginx.conf,
  `site/`). Not on `/storage`: that is the mergerfs pool whose stale bind mounts broke
  the Mellow container.
- Uploads come in through a dedicated account `speedcam-pub` (no sudo, not in the docker
  group, password locked, shell `/bin/sh` so sshd can run the forced command). Its only
  key is the Pi's, with
  `restrict,command="/usr/bin/rrsync -wo /srv/speedcam-web/site"`, so the key can only
  write into that folder (no shell, no forwarding, no reads).
- Image: `nginxinc/nginx-unprivileged` (pinned version, alpine). `read_only: true`,
  tmpfs for `/tmp`, runs as uid 101, `cap_drop: [ALL]`,
  `security_opt: [no-new-privileges:true]`, memory/CPU/pids limits, the site folder
  mounted read-only. Its own Docker network (not shared with Ghost or anything else);
  published on host port **8095** (free; Seth's proxy reaches its other services the
  same way, by host IP and port).
- nginx config: GET/HEAD only, `server_tokens off`, no autoindex, dotfiles denied, rate
  limit per IP, headers: `Content-Security-Policy: default-src 'none'; img-src 'self';
  style-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none';
  frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy:
  no-referrer`, `X-Robots-Tag: noindex`, short cache on HTML, long on images and fonts.
- Lives in the repo as `deploy/web/` (compose file, nginx.conf, the proxy snippet, README
  with setup steps). Deployed with plain `docker compose` like the codex-relay stack.
- **The /speeders path on uncannyowly.com (Claude sets it up, temporary):** Seth's reverse
  proxy is the SWAG container `letsencrypt` (config in
  `/storage/RAIDMain/.configs/revprox`). Its uncannyowly.com server block already includes
  `/config/nginx/proxy-confs/*.subfolder.conf`, so the route is one new file,
  `proxy-confs/speeders.subfolder.conf`: `location = /speeders` redirects to `/speeders/`,
  and `location ^~ /speeders/` proxies to `http://192.168.1.101:8095/` (the trailing slash
  strips the prefix). The main config is not edited. A fixed IP and port means nginx
  never fails to start if the container is down; only /speeders returns an error. Apply
  with `docker exec letsencrypt nginx -t` and only then `nginx -s reload`. Removing the
  route is deleting that file and reloading.

### 5. The new live page (A + B)

Same functions and controls as today, new look, matching the approved mockup
(`.superpowers/brainstorm/.../visual-style-v2.html`):
- **Header:** green guide-sign title "SPEED CAMERA"; center: LED "AVG SPEED" readout (amber
  LED digits on a black radar-sign housing with a yellow label plate), with the white MIN
  and TOP speed signs tilted behind it on either side; right: green stat tabs (vehicles
  since boot, "N% over 25 today" in yellow, per hour, booted time) and the Pi tab, which
  turns yellow or red with the Pi's health.
- **Sign window (Claude's call):** the AVG, MIN and TOP signs cover **today** (since local
  midnight) instead of "since the last Clear all", because Clear all now also wipes the
  report history and won't be used routinely. MIN and TOP keep their current meaning
  (slowest and fastest half second of any pass, as Seth asked) and ignore passes under
  the report floor.
- **LED behavior:** when a car passes, the LED shows "YOUR SPEED" with that car's speed for
  3 seconds, red with a flashing "SLOW DOWN" if it was a speeder, then returns to the
  average.
- Dashed yellow lane line under the header.
- **Live view with CCTV overlay (browser only):** scanlines, darkened corners, blinking red
  REC dot, "CAM 01", the Pi's date and time, current fps, current weather and temperature.
  Yellow frame. Drawing hot spots and calibration still works on top.
- **Recent passes:** white speed plate, time, direction arrow, daypart and weather, yellow
  diamond "+N" for speeders; thumbnail with the box drawn by the page.
- Buttons, Settings, Calibrate and Pi panels restyled to match (green guide-sign headings).
- Fonts bundled on the Pi (Overpass, Overpass Mono, Doto; all SIL OFL), no Google
  requests. Must work at phone width (400 px).

## Constraints

- Raspberry Pi 4, Debian 13, Python 3.13, apt packages only (Pillow 11.1 and rsync are
  installed). No pip on the Pi.
- The Pi under-volts and throttles to 600 MHz; report building must not cost capture
  frames (separate niced process).
- Existing CSV, config and endpoints keep working; existing tests keep passing.
- No em dashes in any copy (page text, report, README).
- Never test destructive actions (clear, publish --delete) against the live Pi's real data
  or the real site folder; use temp folders and the local preview.

## Left to the builder

- Module boundaries (suggested: `weather.py`, `sun.py`, `report.py` for stats,
  `render.py` for HTML/SVG, `weekly.py` for the PNG, `publish.py`, `migrate.py`).
- Exact SVG chart styling, exact crop margin, colors within the A+B palette.
- How the page gets the Pi's clock and weather for the overlay (SSE status is fine).
- The weather condition grouping table.

## Rollout on mrbubbles

Seth's answer: **Claude sets up mrbubbles.** Order:
1. Test publishing end to end locally first: the site builder into a temp folder, rsync
   into a throwaway target, the nginx container serving it on the desktop.
2. On mrbubbles: create the `speedcam-pub` account and `/srv/speedcam-web/site` (owned by
   that account, world-readable so the container's uid 101 can serve it). Install the
   Pi's key as the account's only key, acting as that account (mrbubbles' sudo root lacks
   CAP_DAC_OVERRIDE and cannot write into another user's home). Prove from the Pi that the
   key can upload, cannot open a shell, and cannot download.
3. Start the container with `docker compose` in `/srv/speedcam-web/`. Check it on
   port 8095: GET works, POST is refused, dotfiles are refused, headers are present.
4. Add `speeders.subfolder.conf` to the proxy, `nginx -t`, reload, and check
   https://uncannyowly.com/speeders/ end to end.
5. First real publish from the Pi with "Publish now"; confirm the page loads at
   uncannyowly.com/speeders.
6. The nightly publish stays off until Seth has seen the page; Seth turns it on (or tells
   Claude to).

## Open (Seth's, not blocking the build)

- The goldeneaglespeedcam.com proxy (Seth, later). The site needs no changes for it.
- Creating the non-admin HA user and token (or letting Claude do it).
- The first calibration check drive.

## Changes after rollout (2026-12-04, Seth)

- **Clear list instead of Clear all:** the button only empties the recent-passes list
  (`data/list_cleared_at`); nothing in the app deletes the log or snapshots any more. The
  old behavior wiped the overnight passes.
- **Report buffer:** the report judges passes against the posted limit plus a 3 mph buffer
  (setting `speed_buffer_mps`): drivers above 28 mph are **Speeders**, drivers at 10 mph or
  under are **Creepers** (setting `creeper_max_mps`, below the limit), and 11 to 28 drove "in
  between". (Named Speederland/Creepersville, then Speedsville, before Seth settled on
  people rather than places on 2026-12-04.) The live page keeps the posted limit; snapshot retention still treats
  anything over the posted limit as a speeder (it keeps more, which is the safe side).
- **Numbers in the picture corners (approved 2026-12-04):** every shown or published picture
  of a pass (the Pi's full-picture view at `/view/<snapshot>`, the report's crops on the Pi
  and the public site, the weekly image) carries AVG speed top left, MAX and MIN top right,
  date and time bottom left, weather bottom right, in the live overlay's white-on-black
  lettering (`speedcam/stamp.py`). Drawn on copies only; saved snapshots stay clean. Crop
  names carry the stamp version and unit so a change redraws them. Thumbnails stay plain.
- **MIN and TOP are whole cars (2026-12-04):** the MIN and TOP signs show the slowest and
  fastest pass averages today, not the slowest and fastest half second. Two cars briefly
  tracked as one gave half-second readings of 0 mph (MIN) and 53 mph (TOP); Seth asked for
  both signs to drop those glitches. Each pass still carries its half-second min and peak.
- **Short tracks are low confidence (2026-12-04):** a pass followed for fewer than 20 frames
  (`rules.CONFIDENT_FRAMES`) still counts as a vehicle but not as a speed, on the signs, in
  the report and for snapshot retention. Before the tracker joined cars split by the tree
  trunk, half an SUV was logged "ok" over 7 frames at 47 mph and topped the TOP sign. The
  rule is applied when rows are read, so older rows are judged the same way; new short
  tracks are also written as "low". Checked on the log to date: whole passes since the
  tracker fix run 50+ frames (median 98); a whole pass at 37 mph took 72 frames, so even a
  very fast car stays well above 20 at the current 50 fps setting. A much lower fps
  setting would bring fast cars closer to the cutoff.
- **Under 30 replaces the 85th percentile:** Seth asked for the share of drivers under 30 mph
  instead of "85% drove at or under 34". The tile, the headline sentence and the weekly image
  show the share of confident readings that display under the limit plus 5 (29 or less at a 25
  limit), so it follows a changed limit like the "35+" tile does.
- **LED numbers in Overpass Mono:** Doto's percent sign reads as an X, so the report's and the
  weekly image's amber LED numbers use Overpass Mono (bold), keeping the amber glow.
