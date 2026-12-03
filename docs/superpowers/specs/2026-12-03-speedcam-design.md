# Pi speed camera: design

Date: 2026-12-03
Hardware: Raspberry Pi 4 (4 GB) at pi@192.168.1.236, Raspberry Pi Camera Module v2 (IMX219)

## Intent

Seth is repurposing the Pi and camera from the stereo-navigation robot project
(Simon Gay's PS4 Eye design) into a speed camera. The camera watches one path. When
something moves through it, the web page shows where the motion is and how fast it is
going. Speed comes from real distances Seth measures once on site. He wants to watch it
remotely in a browser, and to mark "hot spots" so that only chosen areas of the image
can trigger a detection (busy areas such as trees, flags or a sidewalk get ignored).

The depth/stereo approach is dropped: one camera cannot measure distance by itself, so
scale comes from a one-time calibration instead.

## Goals

1. Live view in the browser: the camera image with boxes on moving objects, their track,
   and their current speed drawn on it. Works from any machine on the LAN.
2. Hot spots: Seth draws one or more shapes (polygons) on the live image in the page.
   Motion only counts when it is inside a hot spot. Hot spots filter motion only; they
   do not change the speed calibration.
3. Calibration: Seth clicks two points on the image that mark a distance he measured in
   the real scene, along the path things travel, and types that distance. One
   calibration covers the whole scene (single path, chosen by Seth).
4. Speed: each moving object is followed across frames and its speed is computed from
   its movement along the calibration line, using the camera's exact frame capture
   times.
5. Detections: every completed pass is recorded with time, speed, direction and a
   snapshot image (box and speed drawn on it). The page lists recent detections with
   thumbnails. A CSV keeps the full history.
6. Settings on the page: speed unit, minimum object size, motion sensitivity, minimum
   speed worth logging.

## Non-goals

- Stereo depth, the PS4 Eye, robot driving and the Arduino (the robot app is retired).
- Different calibrations per hot spot or per lane (Seth chose one path, one calibration).
- Measuring things that move toward or away from the camera. Speeds are only right for
  motion roughly side-on to the camera, along the calibrated path.
- Enforcement-grade accuracy, license plates, identifying objects (car vs person).
- Login/authentication: home LAN only.
- Cloud upload or Home Assistant integration (possible later, not now).

## Anti-goals (would be a failure even if it technically works)

- Showing a confident speed that is wrong: a track too short, an object cut off at the
  frame edge, or two objects merged into one. Such passes are dropped or marked low
  confidence, never shown as a clean number.
- A laggy live view or dropped frames because processing can't keep up; frame timing
  is the basis of the speed measurement.
- Filling the disk with snapshots (retention cap).

## Constraints

- Pi 4, Raspberry Pi OS (Debian 13 trixie, arm64), headless, Python 3.13.
- Already installed: OpenCV 4.10 (python3-opencv), python3-picamera2 0.3.39, libcamera.
  Only Debian packages via apt; no pip, no virtualenv.
- IMX219 sensor modes: 1640x1232 (full field of view, 2x2 binned) up to ~81 fps;
  1920x1080 crop up to ~47 fps; 3280x2464 up to ~21 fps.
- The camera can be used by only one program at a time.
- The old robot_nav Java app is decommissioned by this build (Seth's call) and the
  speed camera takes its port, 8080. See "Decommissioning the robot app".
- Boot config already loads the IMX219 driver (camera_auto_detect=0, dtoverlay=imx219).

## Approaches considered

1. **New Python app (chosen).** Picamera2 gives frames plus each frame's sensor capture
   time; OpenCV does motion detection and tracking; a small web server streams the
   annotated video and serves a page for hot spots, calibration and detections.
   Exact frame times and click-on-image calibration fit the goal best.
2. Add a "speed mode" to the author's Java program. Keeps one program with the robot
   controls, but Java OpenCV is clunkier, the author's stream is 320x202 and
   one-viewer-only, and exact frame times are hard to get through his camera path.
3. Install pageauc's open-source speed-camera. Proven, but calibration is a config-file
   edit rather than clicking on the image, and its web side mostly serves saved images
   and reports rather than a live annotated view.

Seth handed the how to Claude; option 1 is Claude's pick.

## Design

### Capture

- Picamera2 with two streams from the 1640x1232 full-view sensor mode: a main stream
  (about 1280x960) for the live view and snapshots, and a low-resolution stream
  (about 640x480, grayscale) for motion detection.
- Target frame rate 60 fps, settable. *Claude's call:* the builder measures what the
  Pi sustains end to end and sets the default to the highest rate processed without
  dropping frames.
- Each frame's time comes from the request metadata "SensorTimestamp" (nanoseconds),
  not from wall-clock time when Python receives it.

### Motion detection

- Background subtraction (OpenCV MOG2) on the low-resolution stream, then cleanup
  (threshold, morphology) and contours.
- Hot spots are applied as a mask before contour finding: pixels outside every hot spot
  are ignored. With no hot spots defined, the whole image counts.
- Blobs smaller than the "minimum object size" setting are ignored.

### Tracking

- Simple multi-object tracker: match each blob to the nearest existing track
  (centroid distance with a gating limit); unmatched blobs start tracks; tracks with no
  match for a few frames end.
- *Claude's call:* frames where an object's box touches the edge of the image are not
  used for speed (the visible centroid shifts as an object enters or leaves).

### Calibration and speed

- Calibration = two image points P1, P2 (in main-stream pixel coordinates) and the real
  distance D between them, entered with a unit (feet or meters).
  Scale k = D / |P2 - P1| (real distance per pixel). Unit vector u along P1 to P2.
- For a track, each usable frame gives position s_i = (centroid_i - P1) . u (pixels
  along the path) and time t_i. Speed = k x slope of a least-squares fit of s against t.
  Using every frame, rather than only two crossing times, keeps the result accurate at
  30 to 60 fps.
- Direction from the sign of the slope, shown as left-to-right / right-to-left (or
  "toward P2" / "toward P1" if the line is not horizontal).
- A pass is logged when the track ends, if it has at least a minimum number of usable
  frames (*Claude's call: 6*) and covered at least a minimum distance along the path
  (*Claude's call: 15% of the calibration length*). Otherwise it is dropped. Passes
  whose fit is poor (large residuals) are logged as low confidence.
- Until a calibration exists, the page still shows motion boxes but no speeds, with a
  prompt to calibrate.

### Web page

One page, served by the Pi on port 8080 (Seth's call; it replaces the old robot app).
Sketch:

    +------------------------------------------------------+----------------------+
    |  LIVE VIEW (annotated MJPEG)                          |  RECENT DETECTIONS   |
    |   [hot spots outlined]  [calibration line P1---P2]    |  [thumb] 14:02:11    |
    |      +-------+                                       |          23.4 mph ->  |
    |      | 23 mph|  -->                                  |  [thumb] 14:01:40    |
    |      +-------+                                       |          17.9 mph <-  |
    |                                                      |  ...                 |
    +------------------------------------------------------+----------------------+
    | [Hot spots: draw / clear]  [Calibrate]  [Settings]   fps 58  objects 1      |
    +-----------------------------------------------------------------------------+

- Hot spot editing: click points on the live image to outline a shape, close it, repeat
  for more; clear all. Calibration: click P1, click P2, type the distance and unit.
  Drawing happens on a canvas over the video; coordinates are sent in image pixels.
- Live updates (detections, fps, object count) reach the page without reloading.
  *Claude's call:* the builder picks the mechanism (server-sent events or polling).
- Multiple viewers can watch at once.
- Settings: unit (mph or km/h; *Claude's call: mph default*), minimum object size,
  sensitivity, minimum speed to log.

### Storage

- Project on the Pi in ~/speedcam. Config (hot spots, calibration, settings) in
  ~/speedcam/config.json, saved whenever it changes and loaded at start.
- Detections appended to ~/speedcam/data/detections.csv (time, speed, unit, direction,
  confidence, frames used, snapshot filename).
- Snapshots in ~/speedcam/data/snaps/YYYY-MM-DD/. *Claude's call:* keep the newest
  5,000 snapshots and delete older ones (the SSD has ~430 GB free; the cap is about
  hygiene, not space).

### Decommissioning the robot app

Done first, before the speed camera is installed (Seth's call):

- Stop the robot_nav Java server if it is running (it holds the camera and port 8080).
- Archive ~/robot_nav and ~/ps4eye on the Pi into
  ~/archive/robot_nav-2026-12-03.tar.gz, then delete both folders.
- *Claude's call:* leave the apt packages installed for it (openjdk-21-jdk-headless,
  libopencv-java, libopencv410-jni, libjssc-java) so nothing is unrecoverable; Seth can
  ask for them to be purged. Keep gstreamer1.0-libcamera and python3-picamera2 (the
  speed camera uses Picamera2).
- Keep the boot config (camera_auto_detect=0, dtoverlay=imx219); the speed camera needs
  it.
- The robot_nav copy in Claude's session scratchpad is temporary and is not a backup;
  the tarball is.

### Running

- A start script runs the app in the foreground; it refuses to start if another program
  holds the camera, with a message saying so.
- *Claude's call:* starting at boot is not part of this build. It needs a system
  service, which Seth should approve separately.
- Source lives on Seth's desktop in /mnt/data/git/pi-speedcam and is deployed to the
  Pi by copying.

### Testing

- Unit tests (pytest via apt) for the pure parts: calibration scale and projection,
  speed fit, hot spot masking, track start/end rules, low-confidence rules.
- A synthetic test: generated frames of a shape moving at a known speed, fed through
  detection, tracking and speed. It must come back within 2% of the true speed, in both
  directions, and be ignored when outside every hot spot.
- On the Pi: measured frame rate under load, and a real-world check Seth can do by
  walking or rolling something through a measured distance and timing it.

## Left to the builder

Module layout, web framework (from Debian packages), the live-update mechanism, MOG2
and morphology parameters, tracker gating distance, exact low-confidence threshold,
how overlays look, and the default frame rate after measuring.
