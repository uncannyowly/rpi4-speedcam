# Pi speed camera

A speed camera for a Raspberry Pi 4 with a Camera Module v2 (IMX219). It watches one
path, boxes anything moving inside your hot spots, and works out its speed from a
distance you measured once on site. Everything happens in a web page:

    http://192.168.1.236:8080/

The page is styled like road signage. It shows the live camera view with a CCTV
overlay drawn by the browser (REC, the Pi's date and time, frame rate, moving objects,
current weather; saved snapshots stay clean), your hot spots (amber), the calibration
line (blue), and the recent passes. Each pass shows its speed on a white plate, which
way it went, the time of day and weather, its slowest and fastest half second ("min"
and "peak"), and a yellow "+N" diamond when it was over the limit; the thumbnail has the
car's box drawn on it. Clicking it opens the full picture with the pass's numbers in the
corners: average speed (top left), max and min (top right), date and time (bottom left)
and weather (bottom right). The report's pictures carry the same corners; the saved
snapshots themselves stay clean.

A pass 5 or more over the limit (30 mph and up) also gets a **Print reminder** link. It downloads a one-page Word
file to print and hand to the driver, inside a solid black border: a SPEED LIMIT sign (the limit from Settings), the
car's picture cropped around it with the same corner numbers, and "Friendly reminder: the
speed limit is 25 mph in residential neighborhoods." with "Your estimated speed was: 47 mph"
(the pass's average, as in the picture's corner) under it, then, after a blank line, "There
are children with special needs in this area." and "Please do the right thing. Thanks!" on
the next line. A small line at the bottom points to the public report
(https://uncannyowly.com/speeders). The file is made when you click and isn't saved on the Pi; edit it
in Word before printing if you like.

Recent passes holds the last 10. Every pass that still has its picture is on the **Gallery**
page (the Gallery button next to Report): pick a day, a time window (from and to the hour), a speed (all, over the limit, or 30
and up) and a direction; 25 cards a page (or 50 or 100), newest first, with Previous and Next.
Each card is the same as in Recent passes, Print reminder included, with a small preview of the
picture (click it for the full picture with its numbers). The gallery reads the log and the
pictures only; pictures leave it when the nightly cleanup removes them.

The header's LED readout shows today's average speed. When a car passes it shows that
car's speed for 3 seconds ("YOUR SPEED"), red with a flashing SLOW DOWN if it was over
the limit, like a radar sign. Behind it, MIN SPEED (left) is today's slowest car (its
average over the pass, so a momentary glitch can't show a parked car) and TOP SPEED
(right) is today's fastest car, the same way. The tabs count vehicles since the
Pi booted, today's share over the limit, vehicles per hour since boot, and the boot
time. Passes slower than 5 mph (people walking, cars parking) count for nothing, and
low-confidence passes are left out of every speed.

## Speeder report

The **Report** button opens the report for the last 7 days (or 30 days, this month,
last month, or any dates): vehicles, the share of **Speeders** and **Creepers**,
the share of drivers under 30 mph (the limit plus 5), the top speed, Speeders by hour of day, by
dawn / day / dusk / night, weekdays vs weekends, by direction and by weather, day by day,
and the 6 fastest passes with a cropped picture of the car. Passes whose picture is too
dark to see (night, late dusk, early dawn: just headlights on black) are left off those
cards, with a line saying how many; they still count in every number, and the top speed
is still the fastest pass of all. The weekly image says "Too dark to see" in place of such
a picture. **Print / Save as PDF** gives a clean black-on-white copy.

The report sorts drivers by their speed as shown (rounded to a whole number): drivers
faster than the posted limit plus a 3 mph buffer (28) are Speeders, drivers at 10 mph or
under are Creepers, and everyone from 11 to 28 drove in between. Both lines are settings. The live page and its signs, the "+N" diamonds and
the "% over 25 today" tab use the posted 25 mph limit itself.

The same report is published for the neighbors at **https://uncannyowly.com/speeders/**
(later goldeneaglespeedcam.com): the last 7 days, the last 30 days and every month, with
a weekly summary picture (`week/latest.png`) made each Monday for the week before. The
public pages have no scripts, aren't indexed by search engines, and only show cropped
pictures of the car, never the whole street.

**Publishing.** The Pi builds the pages as plain files and uploads them with rsync to
mrbubbles, where a locked-down web server serves them (see `deploy/web/README.md`). The
upload key can only write into that one folder. **Publish now** is on the Report page;
**Publish every night** (Settings) does it at 12:15 AM. The report work runs in its own
low-priority process, so it doesn't cost the camera frames.

**Calibration checks.** Settings has a form to record a test drive: drive past at a
steady speed shown on a GPS app (25 to 30 mph works best) and enter which way you drove,
what you drove and what the camera read. Every check is kept. For each direction, the
average of "drove ÷ camera read" over the checks switched on corrects every speed the Pi
shows or judges: the signs, the recent list, the LED, the live view, the picture corners,
the report and the weekly image. Snapshots are kept as a speeder's if either the raw or the
corrected speed is over the limit, so a check never causes a picture to be deleted. The two
directions are separate lanes at different distances from the camera, so each gets its own
correction. The log keeps the camera's raw readings, so a new check re-corrects every pass
already logged, and switching a check off undoes it. Nothing on the page deletes a check; a
mistyped one is switched off. A reading more than 50% away from what you drove is refused as
a typo. Checks describe the current calibration line: if you redraw the line, switch the old
checks off.

## Weather and time of day

Every pass records the weather from Home Assistant (`weather.home`, polled every 10
minutes) and whether it was dawn, day, dusk or night (worked out on the Pi from the sun's
position at your location). Home Assistant access uses a non-admin, local-network-only
HA user `speedcam`; its token is in `~/speedcam/secrets.json` (readable only by pi, never
shown by the page or copied by `deploy.sh`). Settings shows whether Home Assistant is
connected. If it's down, passes just get no weather.

## Pi panel

The **Pi** button (or the "PI OK" tab in the header, which turns yellow or red when
something is wrong) opens a panel with the Pi's health, refreshed every 5 seconds:
power (the Pi 4 can't measure its input voltage; this is its under-voltage alarm, now
and since boot), CPU temperature, CPU speed (it drops to 600 MHz when the Pi protects
itself), core voltage, uptime, load, memory, disk, Wi-Fi signal and timezone. From
there you can set the timezone (the camera restarts to use it), restart the camera
service, or reboot the Pi; each asks first. These actions only accept requests from
this page itself, so another website open in your browser can't trigger them.

## Start and stop

It runs as a system service (`speedcam`) that starts when the Pi boots and restarts
itself if it crashes. On the Pi:

    sudo systemctl status speedcam     # is it running?
    sudo systemctl restart speedcam    # restart (for example after ./deploy.sh)
    sudo systemctl stop speedcam       # stop until the next boot
    journalctl -u speedcam -f          # follow its log

The unit file is `deploy/speedcam.service`, installed to `/etc/systemd/system/`.
`~/speedcam/run.sh` runs it by hand instead, but stop the service first: only one
program can use the camera at a time, and a second copy says "Camera is in use by
another program" and exits.

## Set it up

1. **Calibrate.** Measure a stretch along the path things travel, for example 20 ft
   between two marks on the road or two cones. Click **Calibrate**, click the first mark
   (P1) on the live image, click the second (P2), type the distance, pick feet or meters,
   save. Until you do this, the page shows boxes but no speeds, and nothing is logged.
2. **Hot spots (optional).** Click **Draw hot spot**, click around the area to watch,
   then **Close shape**. Draw as many as you like. Motion outside every hot spot is
   ignored (trees, flags, a sidewalk). With no hot spots, the whole image is watched.
   **Clear hot spots** removes them all.
3. **Settings.**
   - Camera: speed unit (mph or km/h), camera frame rate (how often speed is measured),
     live view rate (1 to 30 fps, never above the camera rate; over the Pi's Wi-Fi the
     network may cap it lower), minimum object size (in pixels of the 1280x960 image),
     sensitivity (higher catches fainter motion), and the slowest speed worth logging.
   - Report: posted speed limit, the speed below which passes are ignored (5 mph), the
     report title, and how long to keep snapshots (30 days; speeders' 365 days).
   - Weather and location: the Home Assistant weather entity, latitude and longitude
     (filled in from Home Assistant automatically).
   - Publishing: the upload target (`speedcam-pub@192.168.1.101:`) and nightly publishing.
4. **Clearing the list.** **Clear list** next to "Recent passes" empties that list on
   every open page. Nothing is deleted: every pass stays in the log, the snapshots and
   the speeder report. (Until 2026-12-04 this button deleted everything; it was changed
   after it wiped the overnight passes.)

## How speed is measured

Each moving object is followed frame to frame. Its position along the P1 to P2 line is
fitted against the camera's own capture time for every frame, and the slope times your
measured scale is the speed. Frames where the object's front or back is cut off (by the
image edge or a hot spot edge) are left out; a hot spot that only trims the top or bottom
of passing objects is fine. When two objects pass each other and merge into one blob for
a moment, neither track uses those frames and both carry on afterwards. A pass is logged only if it was seen in at least 6 usable
frames and covered at least 15% of the calibration length; passes that don't fit a
straight line well (R² under 0.97), or that were followed for fewer than 20 frames (a car
seen for a moment, like half of one split by the tree trunk), are marked "low confidence".
They still count as vehicles. The 20-frame rule is applied when the log is read, so older
passes logged before it are judged the same way.

Speeds are only right for things moving roughly side-on to the camera along the
calibrated path, at about the same distance from the camera as the P1 to P2 line.

## Performance (measured 2026-12-03)

- Motion detection runs on a 320x240 copy of each frame. At 640x480 the background
  model alone cost 13 to 17 ms per frame, too slow for 60 fps; 320x240 costs about 3 ms.
- 60 fps held with zero dropped frames while the Pi ran at full speed (1.8 GHz).
- On the current power supply the Pi under-volts and drops to 600 MHz under load, and it
  runs near 80 C. Then 60 fps dropped frames, so the default is **30 fps**, which held with
  motion in view. With a proper supply (the Geekworm X825 board needs its own 5 V, ~4 A
  supply) and cooling, raise it to 60 in Settings for better accuracy on fast objects.
  Check with `vcgencmd get_throttled` (0x0 means no throttling has happened since boot).
- The live view defaults to 15 frames per second (Settings: live view rate) and reached about 14 on the Pi but
  about 8 over the Pi's Wi-Fi (each frame is ~170 KB). Detection is not affected.

## Files on the Pi

    ~/speedcam/                  program (copied from the desktop with ./deploy.sh)
    ~/speedcam/config.json       hot spots, calibration, settings, calibration checks
    ~/speedcam/secrets.json      Home Assistant url and token (mode 600, not in git)
    ~/speedcam/data/detections.csv
                                 every logged pass, kept forever: time, speed (average),
                                 unit, speed_mps, direction, confidence, frames, snapshot,
                                 speed_min, speed_max, weather, temp, temp_unit, daypart,
                                 bbox (the car's box in the snapshot: x y w h)
    ~/speedcam/data/snaps/YYYY-MM-DD/
                                 clean snapshots; kept 30 days, speeders' 365 days
    ~/speedcam/data/site/        the built report (what gets uploaded)
    ~/speedcam/data/publish_status.json, publish.log
                                 the last publish result, and the publish process's log
    ~/.ssh/speedcam_publish      the upload key (write-only into the web server's folder)

**One-time migration (done 2026-12-03).** `python3 -m speedcam.migrate` (camera stopped)
moved the passes logged before the timezone change from GMT to local time, recovered each
old snapshot's box from the red box burned into it, and filled in weather (from Home
Assistant's history) and time of day. It backs the log up first
(`detections.csv.bak-*`); a full copy of the data from before is in
`~/speedcam-data-backup-2026-12-03`.

The old robot navigation app was retired; it is archived in
`~/archive/robot_nav-2026-12-03.tar.gz`.

## Development

Source lives on the desktop in `/mnt/data/git/pi-speedcam`. Tests need OpenCV and
Pillow, so they run on the Pi (about 4 minutes):

    ./deploy.sh && ssh pi@192.168.1.236 'cd ~/speedcam && python3 -m pytest -q'

Packages (all from apt): python3-picamera2, python3-opencv, python3-numpy, python3-flask,
python3-pil, python3-pytest, rsync. Fonts (Overpass, Overpass Mono, Doto) are bundled in
`speedcam/static/fonts` under the SIL Open Font License.
