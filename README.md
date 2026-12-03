# Pi speed camera

A speed camera for a Raspberry Pi 4 with a Camera Module v2 (IMX219). It watches one
path, boxes anything moving inside your hot spots, and works out its speed from a
distance you measured once on site. Everything happens in a web page:

    http://192.168.1.236:8080/

The page shows the live camera view with moving objects boxed and their speed drawn on,
your hot spots (amber), the calibration line (blue), and a list of recent detections
with snapshots. Each pass shows its average speed plus its slowest and fastest half
second ("min" and "peak"), in case it sped up or slowed down. The little speed limit
signs at the top show the average of every logged pass since the last clear, with the
slowest stretch (MIN SPEED, left) and the fastest (TOP SPEED, right) of any pass
behind it; low-confidence passes are left out. The header also counts vehicles logged
since the Pi booted (every pass, low-confidence ones included), the average vehicles per
hour since boot (shown after the first 6 minutes), and the boot time.

## Pi panel

The **Pi** button (or the "Pi OK" chip in the header, which turns amber or red when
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
3. **Settings.** Speed unit (mph or km/h), camera frame rate (how often speed is
   measured), live view rate (how often the page gets a new picture, 1 to 30 fps, never
   above the camera rate; over the Pi's Wi-Fi the network may cap it lower), minimum
   object size (in pixels of the 1280x960 image), sensitivity (higher catches fainter
   motion), and the slowest speed worth logging.
4. **Clearing detections.** **Clear all** next to "Recent detections" deletes the whole
   log and every snapshot after you confirm. Every open page empties its list.

## How speed is measured

Each moving object is followed frame to frame. Its position along the P1 to P2 line is
fitted against the camera's own capture time for every frame, and the slope times your
measured scale is the speed. Frames where the object's front or back is cut off (by the
image edge or a hot spot edge) are left out; a hot spot that only trims the top or bottom
of passing objects is fine. When two objects pass each other and merge into one blob for
a moment, neither track uses those frames and both carry on afterwards. A pass is logged only if it was seen in at least 6 usable
frames and covered at least 15% of the calibration length; passes that don't fit a
straight line well (R² under 0.97) are marked "low confidence".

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
    ~/speedcam/config.json       hot spots, calibration, settings
    ~/speedcam/data/detections.csv
                                 every logged pass: time, speed (average), unit,
                                 speed_mps, direction, confidence, frames, snapshot,
                                 speed_min, speed_max
    ~/speedcam/data/snaps/YYYY-MM-DD/
                                 snapshots; the newest 5,000 are kept

The old robot navigation app was retired; it is archived in
`~/archive/robot_nav-2026-12-03.tar.gz`.

## Development

Source lives on the desktop in `/mnt/data/git/pi-speedcam`. Tests need OpenCV, so they
run on the Pi:

    ./deploy.sh && ssh pi@192.168.1.236 'cd ~/speedcam && python3 -m pytest -q'

Packages (all from apt): python3-picamera2, python3-opencv, python3-numpy, python3-flask,
python3-pytest.
