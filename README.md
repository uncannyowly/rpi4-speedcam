# rpi4-speedcam

A speed camera for a residential street, built on a Raspberry Pi 4 and a Camera Module v2. It
clocks every car that drives past, keeps a picture of each one with its speed, the time and the
weather, and publishes a speed report for the neighbors. Everything runs on the Pi and is used
from a web page styled like road signs.

![The live page: a car boxed at 17.5 mph on the camera view, YOUR SPEED 17 on the LED sign with today's slowest and fastest cars on the signs beside it, and the latest passes down the right side](docs/images/live.jpg)

## What it does

- **Measures speed** of anything moving along a stretch of road you measured once (P1 to P2),
  up to 60 times a second, timed by the camera's own frame clock.
- **Live page** with a radar-sign LED (today's average, then each car's speed for 3 seconds, red
  with SLOW DOWN when it was over the limit), today's slowest and fastest cars, and a CCTV-style
  view of the street.
- **Keeps every pass:** speed, direction, slowest and fastest half second, weather from Home
  Assistant, time of day, and a clean picture. The Gallery browses them by day, hour, speed and
  direction.
- **Speeder report** for any dates, published every night as a plain static website, plus a
  weekly summary image to share.
- **Print reminder:** a one-page Word file for a driver who was 5 or more over the limit, with a
  speed limit sign, the car's picture and its speed.
- **Calibration checks:** drive past at a known speed, enter what the camera read, and every speed
  in that direction is corrected, including passes already logged.
- **Pi panel:** power, temperature, CPU speed and Wi-Fi at a glance, plus restart and reboot.

## A look around

### The speeder report

The **Report** button opens the report for the last 7 days, the last 30 days, this month, last
month or any dates. The same pages are published for the neighbors at
[uncannyowly.com/speeders](https://uncannyowly.com/speeders/).

![The report: 1314 vehicles in a week, 41% Speeders, 65% under 30 mph, the top speed, a bar chart of vehicles and speeders by hour of day, and a table for dawn, day, dusk, night, weekdays and weekends](docs/images/report.jpg)

The six fastest passes get a cropped picture of the car with its numbers in the corners. Pictures
too dark to see (night, late dusk, early dawn: just headlights on black) are left off these cards,
with a line saying how many. They still count in every number.

![Fastest passes: six cards with cropped pictures of the cars, each with its average, max and min speed, date and time and weather in the corners, and a yellow diamond for how far over the limit it was](docs/images/fastest.jpg)

Each Monday the report also draws a summary image of the week before, sized for sharing:

![The weekly image: Speeders 36%, under 30 mph 69%, 1540 vehicles, top speed 51 mph, a chart by hour of day, and the fastest pass, which was at night, so its picture reads Too dark to see](docs/images/weekly.png)

### Gallery

Every pass that still has its picture, 25, 50 or 100 to a page, newest first. Pick a day, a time
window, a speed (all, over the limit, or 30 and up) and a direction.

**Remove**, on a card or in a pass's window, takes that one pass out of the gallery, the counts
and the report (a night picture with nothing to see, say). The card shrinks to "Removed: 38 mph
at 12:55 PM." with **Undo** until the page reloads. The picture is kept out of sight for 30 days,
then deleted for good; the log keeps the pass's line either way.

![The Gallery filtered to Friday from 9 AM to 4 PM, 30 mph and up: a grid of passes from 30 to 39 mph, each with its thumbnail, time, weather, slowest and fastest half second, a diamond for how far over it was and a Print reminder link](docs/images/gallery.jpg)

### Repeat cars

Click a pass in the Gallery for a small window with the car up close, its speeds, direction,
time and weather. **Find similar** lists look-alikes from every day that still has pictures,
best match first. Tick the ones that really are that car and name it once ("blue FJ"). A tick
can be undone, and ticking never deletes anything. The **Car** filter then shows every pass of that car
across all days, and the **Repeat cars** list counts each named car's passes, speeding passes,
fastest pass, last sighting and usual time and direction, most speeding passes first. Click a car
in the list to see all its passes under its picture; **Find more like it** then searches with
every pass of that car at once. The car being matched stays pinned above its look-alikes.

A new pass that looks like a named car gets a "Looks like blue FJ?" tag, answered Yes or No with
one click. Every answer helps. A named car searches with all of its passes at once, and once five
cars have two or more passes each, the Pi also learns which differences between pictures come
from the street (light, shadow, angle) rather than the car. It uses what it learned only when
that finds your own confirmed passes better than before. The line under the list says how
matching is doing, for example "Of your confirmed passes, 14 of 16 come up in the first 10
look-alikes of their car. Flags: 9 of the last 10 were right."

Matching goes by looks: plates are too small to read from the side. Names and matches stay on
the Pi and never reach the public report.

### Pictures carry their numbers

Click any pass for the full picture with its average speed (top left), max and min (top right),
date and time (bottom left) and weather (bottom right). The saved snapshots stay clean: the
corners are drawn when a picture is shown.

![A full picture of a dark SUV at 37 mph on a sunny afternoon, with AVG 37 MPH, MAX 43 and MIN 32, the date and time, and 63°F SUNNY in the corners](docs/images/picture.jpg)

### Print reminder

<img src="docs/images/reminder.jpg" width="360" align="right" alt="The printable reminder: a speed limit 25 sign, the car's picture with its numbers, a friendly reminder of the limit with the driver's estimated speed of 37 mph, and a link to the street's speed report">

A pass 5 or more over the limit (30 mph and up here) gets a **Print reminder** link. It downloads
a one-page Word file to print and hand to the driver, inside a solid black border:

- a SPEED LIMIT sign with the limit from Settings,
- the car's picture, cropped around it, with the same corner numbers,
- "Friendly reminder: the speed limit is 25 mph in residential neighborhoods." with "Your
  estimated speed was: 37 mph" (the pass's average) under it,
- after a blank line, "There are children with special needs in this area." and "Please do the
  right thing. Thanks!",
- a small line at the bottom pointing to the public report.

The file is made when you click and isn't saved on the Pi. Edit it in Word before printing if you
like.

<br clear="right">

### Pi panel

The **Pi** button (or the "PI OK" tab in the header, which turns yellow or red when something is
wrong) shows the Pi's health, refreshed every 5 seconds. From there you can set the timezone (the
camera restarts to use it), restart the camera service or reboot the Pi. Each asks first, and
these actions only accept requests from the page itself, so another website open in your browser
can't trigger them.

![The Pi panel: power OK, CPU temperature 70.6 °C, CPU speed 1800 MHz, core voltage, no limits hit now or since boot, uptime, load, memory, disk, Wi-Fi signal and timezone, with Set timezone, Restart camera service and Reboot Pi buttons](docs/images/pi-panel.png)

"Power" is the Pi's under-voltage alarm. A Pi 4 can't measure its input voltage, but it notices
when the supply can't keep up, and then it slows itself to 600 MHz to protect itself.

## How it works

```mermaid
flowchart TD
    cam["Camera Module v2<br/>full 1280x960 picture + 320x240 copy"] --> motion["Motion detection<br/>OpenCV MOG2 on the small copy"]
    motion --> track["Tracker<br/>follows each car"]
    track --> speed["Speed<br/>position along P1 to P2 against frame times"]
    speed --> log[("detections.csv + clean snapshots")]
    ha["Home Assistant weather"] --> log
    log --> web["Live page, Gallery and Report<br/>Flask on port 8080"]
    log --> pub["Report builder<br/>its own low-priority process"]
    pub --> site["Static site + weekly image"]
    site -->|"rsync, write-only key"| server["Locked-down web server"]
```

The camera hands over every frame twice: the full 1280x960 picture, kept for snapshots, and a
320x240 copy that motion detection runs on. Each moving object is followed from frame to frame,
and its speed comes from how fast it moves along the calibration line, timed by the camera's own
capture clock (details in [How speed is measured](#how-speed-is-measured)). Every pass goes into
a CSV log with a clean snapshot. The live page reads the log and listens for new passes. The
report is built from the same log by a separate low-priority process, so it never costs the
camera frames.

## Hardware

| Part | Notes |
|---|---|
| Raspberry Pi 4 Model B | Runs everything. Uses about 1.4 of its 4 cores at 60 fps. |
| Camera Module v2 (IMX219) | Full field of view (1640x1232, 2x2 binned). Aim it side-on at the road. |
| Power supply | One that keeps up. Under-voltage drops the Pi to 600 MHz and costs frames. `vcgencmd get_throttled` should say `0x0`. |
| Storage | Here a Geekworm X825 board with a SATA SSD (the X825 needs its own 5 V, ~4 A supply). An SD card also works. |
| Network | Wi-Fi works. Its upload speed limits the live view in a browser elsewhere, not detection (see [Performance](#performance)). |

## Install

On Raspberry Pi OS (Debian 13 "trixie" here, with Python 3.13), install the packages:

    sudo apt install python3-picamera2 python3-opencv python3-numpy python3-flask python3-pil python3-pytest rsync

From a computer with this repository, copy it to the Pi. Change `pi@192.168.1.175` at the end of
`deploy.sh` to your Pi first:

    ./deploy.sh

`deploy.sh` never touches the Pi's `config.json`, `secrets.json` or `data/`, so it's safe to run
again after any change. Then, on the Pi, install and start the service:

    sudo cp ~/speedcam/deploy/speedcam.service /etc/systemd/system/
    sudo systemctl enable --now speedcam

Open `http://<pi>:8080/` in a browser and set it up.

## Set it up

1. **Calibrate.** Measure a stretch along the path things travel, for example 20 ft between two
   marks on the road or two cones. Click **Calibrate**, click the first mark (P1) on the live
   image, click the second (P2), type the distance, pick feet or meters, and save. Until you do
   this, the page shows boxes but no speeds, and nothing is logged.
2. **Hot spots (optional).** Click **Draw hot spot**, click around the area to watch, then
   **Close shape**. Draw as many as you like. Motion outside every hot spot is ignored (trees,
   flags, a sidewalk). With no hot spots, the whole image is watched. **Clear hot spots** removes
   them all.
3. **Settings.**

   | Group | Settings |
   |---|---|
   | Camera | Speed unit (mph or km/h). Camera frame rate: how often speed is measured, 30 by default, 60 with good power. Live view rate: 1 to 30 fps, never above the camera rate. Minimum object size, in pixels of the 1280x960 picture. Sensitivity: higher catches fainter motion. The slowest speed worth logging. |
   | Report | Posted speed limit, the Speeders buffer (3 mph) and Creepers line (10 mph), the speed below which passes are ignored (5 mph), the report title, and how long to keep snapshots (30 days; speeders' 365 days). |
   | Weather and location | The Home Assistant weather entity, and the latitude and longitude (filled in from Home Assistant automatically). |
   | Publishing | The upload target (`user@host:path` for rsync) and **Publish every night**. |

4. **Calibration checks** (see [below](#calibration-checks)) once you can drive past at a steady,
   known speed.

## The live page

The page shows the live camera view with a CCTV overlay drawn by the browser (REC, the Pi's date
and time, frame rate, moving objects and current weather), your hot spots in amber and the
calibration line in blue. Moving objects get a green box with their speed.

The header's LED readout shows today's average speed. When a car passes it shows that car's speed
for 3 seconds ("YOUR SPEED"), red with a flashing SLOW DOWN if it was over the limit, like a radar
sign. Behind it, MIN SPEED (left) is today's slowest car and TOP SPEED (right) is today's fastest,
each the car's average over its pass, so a momentary glitch can't show a parked car. The tabs
count vehicles since the Pi booted, today's share over the limit, vehicles per hour since boot,
and the boot time. Passes slower than 5 mph (people walking, cars parking) count for nothing, and
low-confidence passes are left out of every speed.

**Recent passes** holds the last 10. Each shows its speed on a white plate, which way it went, the
time of day and weather, its slowest and fastest half second ("min" and "peak"), and a yellow
"+N" diamond when it was over the limit. The thumbnail has the car's box drawn on it; click it for
the full picture. **Hide low confidence** leaves out passes whose speed doesn't count (a reading
that didn't fit cleanly, or a car seen for only a moment), and the browser remembers the choice.
**Clear list** empties the list on every open page. Nothing is deleted: every
pass stays in the log, the snapshots and the report. Nothing on the page deletes data.

## Speeder report

The report covers vehicles, the share of **Speeders** and **Creepers**, the share of drivers under
30 mph (the limit plus 5), the top speed, Speeders by hour of day, by dawn, day, dusk and night,
weekdays against weekends, by direction and by weather, day by day, and the 6 fastest passes with
a cropped picture of each car. **Print / Save as PDF** gives a clean black-on-white copy.

Drivers are sorted by their speed as shown (rounded to a whole number): drivers faster than the
posted limit plus a 3 mph buffer (28) are Speeders, drivers at 10 mph or under are Creepers, and
everyone from 11 to 28 drove in between. Both lines are settings. The live page, its signs, the
"+N" diamonds and the "% over 25 today" tab use the posted 25 mph limit itself.

Passes whose picture is too dark to see are left off the Fastest passes cards, with a line saying
how many. They still count in every number, and the top speed is still the fastest pass of all.
The weekly image says "Too dark to see" in place of such a picture.

**Calendar.** Beside the headline numbers sits the Daily Avgs calendar: the month of the page's last day,
or a month page's own month, with arrows to the months before and after. Pick a day to open its
card: the average, top and slowest speeds with the time of each, how many vehicles passed and the
share of Speeders, and a picture of the day's fastest Speeder whose picture can be seen (a line
says so when the very fastest was too dark). A day without a Speeder shows no picture. Days with
over 50% Speeders, out of at least 20 confident readings, are tinted yellow. The cards are the
browser's own popups (Chrome 114, Safari 17, Firefox 125 or newer), so the public pages still have
no scripts; an older browser shows the calendar and its tint without the cards.

**Publishing.** The Pi builds the pages as plain files: the last 7 days, the last 30 days and every
month, with a weekly summary picture (`week/latest.png`) made each Monday for the week before. The
public pages have no scripts, aren't indexed by search engines, and only show cropped pictures of
cars, never the whole street. The Pi uploads them with rsync to a locked-down web server (an
unprivileged, read-only nginx container; see [`deploy/web/README.md`](deploy/web/README.md)). The
upload key can only write into that one folder. **Publish now** is on the Report page; **Publish
every night** (Settings) does it at 12:15 AM. The report work runs in its own low-priority
process, so it doesn't cost the camera frames.

## Calibration checks

Settings has a form to record a test drive: drive past at a steady speed shown on a GPS app (25 to
30 mph works best) and enter which way you drove, what you drove and what the camera read. Every
check is kept.

For each direction, the average of "drove ÷ camera read" over the checks switched on corrects
every speed the Pi shows or judges: the signs, the recent list, the LED, the live view, the picture
corners, the report and the weekly image. The two directions are separate lanes at different
distances from the camera, so each gets its own correction.

The log keeps the camera's raw readings, so a new check re-corrects every pass already logged, and
switching a check off undoes it. Snapshots are kept as a speeder's if either the raw or the
corrected speed is over the limit, so a check never causes a picture to be deleted. Nothing on the
page deletes a check: a mistyped one is switched off. A reading more than 50% away from what you
drove is refused as a typo. Checks describe the current calibration line: if you redraw the line,
switch the old checks off.

## Weather and time of day

Every pass records the weather from Home Assistant (`weather.home`, polled every 10 minutes) and
whether it was dawn, day, dusk or night, worked out on the Pi from the sun's position at your
location. If Home Assistant is down, passes just get no weather. Settings shows whether it's
connected.

Use a non-admin, local-network-only Home Assistant user for the camera, and put its long-lived
token in `~/speedcam/secrets.json`, readable only by `pi`:

```json
{"ha_url": "http://homeassistant.local:8123", "ha_token": "<long-lived access token>"}
```

The token is never shown by the page and never copied by `deploy.sh`.

## How speed is measured

Each moving object is followed frame to frame. Its position along the P1 to P2 line is fitted
against the camera's own capture time for every frame, and the slope times your measured scale is
the speed. Frames where the object's front or back is cut off (by the image edge or a hot spot
edge) are left out; a hot spot that only trims the top or bottom of passing objects is fine. When
two objects pass each other and merge into one blob for a moment, neither track uses those frames
and both carry on afterwards. A car split in two by something in front of it (here, a tree trunk)
is joined back into one pass.

A pass is logged only if it was seen in at least 6 usable frames and covered at least 15% of the
calibration length. Passes that don't fit a straight line well (R² under 0.97), or that were
followed for fewer than 20 frames, are marked "low confidence". They still count as vehicles, but
not in any speed. The 20-frame rule is applied when the log is read, so older passes are judged
the same way.

Speeds are only right for things moving roughly side-on to the camera along the calibrated path,
at about the same distance from the camera as the P1 to P2 line. This is a home camera, not an
official speed check.

## Start and stop

It runs as a system service (`speedcam`) that starts when the Pi boots and restarts itself if it
crashes:

    sudo systemctl status speedcam     # is it running?
    sudo systemctl restart speedcam    # restart (for example after ./deploy.sh)
    sudo systemctl stop speedcam       # stop until the next boot
    journalctl -u speedcam -f          # follow its log

The unit file is [`deploy/speedcam.service`](deploy/speedcam.service). `~/speedcam/run.sh` runs it
by hand instead, but stop the service first: only one program can use the camera at a time, and a
second copy says "Camera is in use by another program" and exits.

## WiFi check

The Pi's built-in WiFi can stop passing traffic while it still looks connected, to the Pi and to
the router. The camera keeps recording, but nothing can reach it. The WiFi check in
[`deploy/wifi-check/`](deploy/wifi-check/) pings the router every 5 minutes, and when the router
stops answering it:

1. reconnects to the main network,
2. switches to the fallback network,
3. reboots the Pi, at most once an hour, so a long router outage can't turn into a reboot loop
   (it keeps trying steps 1 and 2 every 5 minutes meanwhile).

When it ends up on the fallback network, it tries the main one again once an hour and goes
straight back if the main one still fails. It logs only what it does, to
`/var/log/wifi-check.log` and the journal (`journalctl -u wifi-check`).

To install it on the Pi (the network names are the NAME column of `nmcli connection show`):

    cd ~/speedcam/deploy/wifi-check
    sudo install -m 755 wifi-check /usr/local/sbin/
    sudo install -m 644 wifi-check.service wifi-check.timer /etc/systemd/system/
    sudo install -m 644 wifi-check.default /etc/default/wifi-check   # first time only
    sudo nano /etc/default/wifi-check                                # your network names
    sudo systemctl daemon-reload
    sudo systemctl enable --now wifi-check.timer

`sudo systemctl stop wifi-check.timer` pauses it until the next boot.

Raspberry Pi OS keeps the system log in memory, so a reboot or a power cut erases the clues to
what went wrong. To keep the log on disk:

    sudo mkdir -p /etc/systemd/journald.conf.d
    printf '[Journal]\nStorage=persistent\nSystemMaxUse=500M\n' | sudo tee /etc/systemd/journald.conf.d/90-persistent.conf
    sudo systemctl restart systemd-journald && sudo journalctl --flush

After that, `journalctl -b -1` shows the log from before the last reboot.

## Performance

- Motion detection runs on the 320x240 copy of each frame. At 640x480 the background model alone
  cost 13 to 17 ms per frame, too slow for 60 fps; 320x240 costs about 3 ms.
- 60 fps holds with no dropped frames while the Pi runs at full speed (1.8 GHz). On a supply that
  can't keep up, the Pi under-volts, drops to 600 MHz and 60 fps drops frames; 30 fps (the
  default) held then. Check with `vcgencmd get_throttled` (`0x0` means no throttling since boot).
- The live view runs at up to 30 frames per second on the Pi itself, but each full-size frame is
  about 220 KB, so a browser elsewhere gets what the Wi-Fi allows: about 3 frames per second here,
  where the Pi's upload measured 8 to 9 Mbit/s on 5 GHz. Detection is not affected.
- Memory-heavy work costs camera frames even on an idle core: a big copy loop on one core made
  the camera drop over 1,300 frames in 30 seconds, while a CPU-only loop dropped none. So the
  repeat cars' fingerprints (about a second each) are made only after the road has been empty for
  2 seconds, one at a time, at the lowest priority and on one core, and a look-alike search waits
  for an empty road too. The live page's `dropped_busy` counts frames dropped while a car was in
  view.

## Files on the Pi

| Path | What |
|---|---|
| `~/speedcam/` | The program, copied with `./deploy.sh`. |
| `~/speedcam/config.json` | Hot spots, calibration, settings and calibration checks. |
| `~/speedcam/secrets.json` | Home Assistant URL and token (mode 600, not in git). |
| `~/speedcam/data/detections.csv` | Every logged pass, kept forever: time, speed (average), unit, speed_mps, direction, confidence, frames, snapshot, speed_min, speed_max, weather, temp, temp_unit, daypart, and bbox (the car's box in the snapshot: x y w h). |
| `~/speedcam/data/snaps/YYYY-MM-DD/` | Clean snapshots, kept 30 days, speeders' 365 days. |
| `~/speedcam/data/site/` | The built report, as uploaded. |
| `~/speedcam/data/cars/cars.json` | Named cars: their passes, the look-alikes said not to be them, and the last 50 flag answers. |
| `~/speedcam/data/removed.json` | Passes removed in the Gallery, and when. The log keeps their lines; every count, list and report leaves them out. |
| `~/speedcam/data/removed/snaps/YYYY-MM-DD/` | Removed passes' pictures, kept 30 days so Undo can bring them back, then deleted. |
| `~/speedcam/data/cars/prints.sqlite` | Each pass's car fingerprint (512 bytes, kept after its picture ages out) and open flags. |
| `~/speedcam/data/publish_status.json`, `publish.log` | The last publish result and the publish process's log. |
| `~/.ssh/speedcam_publish` | The upload key (write-only into the web server's folder). |
| `/usr/local/sbin/wifi-check`, `/etc/default/wifi-check` | The WiFi check and its network names. |
| `/var/log/wifi-check.log` | What the WiFi check did, one line per step. |

## Development

Tests need OpenCV, NumPy, Pillow (11.1, the Pi's version) and Flask, and run anywhere with:

    python3 -m pytest -q

That takes about 20 seconds on a desktop and 6 minutes on the Pi. Two tests check that the
printable reminder fits on one page; they need LibreOffice and skip without it. Two more run the
Gallery's script in Node.js and skip without it. To test on the Pi
without touching the running copy, rsync the repository to another folder there and run the tests
in it.

The design notes and implementation plans for each feature are in
[`docs/superpowers/`](docs/superpowers/).

<details>
<summary>Notes from this install</summary>

- **One-time migration (done 2026-12-03).** `python3 -m speedcam.migrate` (camera stopped) moved the
  passes logged before the timezone change from GMT to local time, recovered each old snapshot's
  box from the red box burned into it, and filled in weather (from Home Assistant's history) and
  time of day. It backs the log up first (`detections.csv.bak-*`); a full copy of the data from
  before is in `~/speedcam-data-backup-2026-12-03`.
- **Clear list.** Until 2026-12-04 the list's button deleted every pass and picture; it was changed
  after it wiped the overnight passes. It now only hides older passes from the list.
- The robot navigation app that ran on this Pi before was retired and archived in
  `~/archive/robot_nav-2026-12-03.tar.gz`.
- **WiFi stall (2026-12-06).** Around 12:05 the Pi stopped passing traffic while the router still
  listed it as connected. The camera kept recording (those passes have no weather, because it
  couldn't reach Home Assistant either) until the power was cut at 12:40. The WiFi check and the
  on-disk log were added that day.

</details>

## Credits

Fonts (Overpass, Overpass Mono and Doto) are bundled in `speedcam/static/fonts` under the SIL Open
Font License.

The car fingerprint model in `speedcam/models` is MobileNetV2 from the
[ONNX model zoo](https://github.com/onnx/models), cut short to give features rather than labels,
under the Apache License 2.0 (`speedcam/models/LICENSE-Apache-2.0.txt`). Where it came from and
how it was cut and fitted is in [`speedcam/models/README.md`](speedcam/models/README.md).
