"""Service side of the report: start the publish process (niced, separate from capture), run
it every night, and find the home's location from Home Assistant once."""
from __future__ import annotations

import subprocess
import sys
import threading
from datetime import date, datetime, time, timedelta
from pathlib import Path

PACKAGE_PARENT = Path(__file__).resolve().parent.parent  # where `python3 -m speedcam.publish` resolves
NIGHTLY_AT = time(0, 15)
PAGE_TIMEOUT_S = 120


class Jobs:
	def __init__(self, data_dir: Path, config_path: Path, popen=subprocess.Popen, run=subprocess.run):
		self.data_dir, self.config_path = Path(data_dir), Path(config_path)
		self._popen, self._run = popen, run
		self._proc = None
		self._lock = threading.Lock()

	def _cmd(self, nice: int, *args: str) -> list[str]:
		return ["nice", "-n", str(nice), sys.executable, "-m", "speedcam.publish", *args,
			"--data", str(self.data_dir), "--config", str(self.config_path)]

	@property
	def running(self) -> bool:
		with self._lock:
			return self._proc is not None and self._proc.poll() is None

	def start(self, mode: str) -> bool:
		"""Start `speedcam.publish <mode>` in the background; False if one is still running."""
		with self._lock:
			if self._proc is not None and self._proc.poll() is None:
				return False
			self.data_dir.mkdir(parents=True, exist_ok=True)
			with open(self.data_dir / "publish.log", "ab") as log:
				self._proc = self._popen(self._cmd(15, mode), cwd=str(PACKAGE_PARENT), stdout=log, stderr=log,
					stdin=subprocess.DEVNULL)
			return True

	def page(self, start: date, end: date) -> str:
		"""The Pi's report page, built in its own process so it can't stall capture."""
		cmd = self._cmd(10, "page", "--start", start.isoformat(), "--end", end.isoformat())
		try:
			r = self._run(cmd, cwd=str(PACKAGE_PARENT), capture_output=True, timeout=PAGE_TIMEOUT_S)
		except subprocess.TimeoutExpired:
			raise RuntimeError(f"it took longer than {PAGE_TIMEOUT_S} seconds") from None
		if r.returncode != 0:
			tail = [line for line in r.stderr.decode("utf-8", "replace").splitlines() if line.strip()][-1:]
			raise RuntimeError(tail[0] if tail else f"exit code {r.returncode}")
		return r.stdout.decode("utf-8")


class Nightly(threading.Thread):
	"""Starts the nightly job once a day at 00:15 local time."""

	def __init__(self, jobs: Jobs | None, at: time = NIGHTLY_AT, clock=datetime.now, interval_s: float = 30):
		super().__init__(daemon=True, name="nightly")
		self.jobs, self.at, self.clock, self.interval_s = jobs, at, clock, interval_s
		now = clock()
		# a service started after today's run time waits for tomorrow (a restart doesn't publish)
		self._last = now.date() if now.time() >= at else now.date() - timedelta(days=1)
		self._stop = threading.Event()

	def due(self, now: datetime) -> bool:
		return now.time() >= self.at and now.date() > self._last

	def mark_ran(self, now: datetime) -> None:
		self._last = now.date()

	def run(self) -> None:
		while not self._stop.wait(self.interval_s):
			now = self.clock()
			if self.due(now) and self.jobs.start("nightly"):
				self.mark_ran(now)  # if a publish was running, try again in 30 s

	def stop(self) -> None:
		self._stop.set()


def locate_once(rt, ha) -> bool:
	"""Save the home's latitude/longitude from Home Assistant; False if it can't be reached."""
	try:
		lat, lon = ha.location()
		rt.update_config({"settings": {"lat": lat, "lon": lon}})
		return True
	except Exception:  # HA down, or an odd reply; try again later
		return False


def locate_until_found(rt, ha, stop: threading.Event, retry_s: float = 600) -> None:
	while not locate_once(rt, ha) and not stop.wait(retry_s):
		pass
