import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

import speedcam
from speedcam.config import Config
from speedcam.jobs import Jobs, Nightly, locate_once
from speedcam.runtime import Runtime
from speedcam.store import DetectionStore


class FakeProc:
	def __init__(self):
		self.done = False

	def poll(self):
		return 0 if self.done else None


def test_start_refuses_while_running(tmp_path):
	proc = FakeProc()
	jobs = Jobs(tmp_path / "data", tmp_path / "config.json", popen=lambda cmd, **kw: proc)
	assert jobs.start("now") is True
	assert jobs.running is True
	assert jobs.start("nightly") is False
	proc.done = True
	assert jobs.running is False
	assert jobs.start("nightly") is True


def test_start_command_is_niced(tmp_path):
	seen = []

	def popen(cmd, **kw):
		seen.append((cmd, kw))
		return FakeProc()
	Jobs(tmp_path / "data", tmp_path / "config.json", popen=popen).start("now")
	cmd, kw = seen[0]
	assert cmd[:7] == ["nice", "-n", "15", sys.executable, "-m", "speedcam.publish", "now"]
	assert cmd[cmd.index("--data") + 1] == str(tmp_path / "data")
	assert cmd[cmd.index("--config") + 1] == str(tmp_path / "config.json")
	assert Path(kw["cwd"]) == Path(speedcam.__file__).parent.parent


def test_page_returns_stdout_and_raises_on_failure(tmp_path):
	seen = []

	def ok(cmd, **kw):
		seen.append(cmd)
		return subprocess.CompletedProcess(cmd, 0, "<html>ok</html>".encode(), b"")
	jobs = Jobs(tmp_path / "data", tmp_path / "config.json", run=ok)
	assert jobs.page(date(2026, 12, 3), date(2026, 12, 9)) == "<html>ok</html>"
	assert seen[0][:3] == ["nice", "-n", "10"]
	assert seen[0][seen[0].index("page"):seen[0].index("page") + 5] == ["page", "--start", "2026-12-03", "--end", "2026-12-09"]

	def broken(cmd, **kw):
		return subprocess.CompletedProcess(cmd, 1, b"", b"Traceback (most recent call last):\nValueError: boom\n")
	with pytest.raises(RuntimeError, match="ValueError: boom"):
		Jobs(tmp_path / "data", tmp_path / "config.json", run=broken).page(date(2026, 12, 3), date(2026, 12, 9))


def test_nightly_due():
	n = Nightly(None, clock=lambda: datetime(2026, 12, 3, 17, 0))  # the service started after 00:15
	assert not n.due(datetime(2026, 12, 3, 17, 1))
	assert not n.due(datetime(2026, 12, 4, 0, 14))
	assert n.due(datetime(2026, 12, 4, 0, 15))
	n.mark_ran(datetime(2026, 12, 4, 0, 15))
	assert not n.due(datetime(2026, 12, 4, 0, 16))
	assert n.due(datetime(2026, 12, 5, 0, 15))


def test_nightly_started_before_the_hour_runs_that_night():
	n = Nightly(None, clock=lambda: datetime(2026, 12, 3, 0, 5))
	assert not n.due(datetime(2026, 12, 3, 0, 10))
	assert n.due(datetime(2026, 12, 3, 0, 15))


def test_locate_once_saves_location(tmp_path):
	rt = Runtime(Config(), tmp_path / "config.json", DetectionStore(tmp_path / "data"))

	class HA:
		def location(self):
			return 41.5, -87.25
	assert locate_once(rt, HA()) is True
	assert (rt.cfg.settings.lat, rt.cfg.settings.lon) == (41.5, -87.25)

	class Down:
		def location(self):
			raise OSError("unreachable")
	rt2 = Runtime(Config(), tmp_path / "c2.json", DetectionStore(tmp_path / "d2"))
	assert locate_once(rt2, Down()) is False
	assert rt2.cfg.settings.lat is None
