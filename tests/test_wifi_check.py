"""deploy/wifi-check/wifi-check against stand-in nmcli, ip, ping, iw and systemctl commands.

The script runs with a PATH that holds only the stand-ins plus a few harmless real tools, so nothing
real (the network, a reboot) can be touched even if the script calls something unexpected.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).parent.parent / "deploy" / "wifi-check"
SCRIPT = DEPLOY / "wifi-check"
BASH = shutil.which("bash")
REAL_TOOLS = ("awk", "cat", "grep", "mkdir", "rm", "timeout")
NOW = 1_800_000_000

# A connection passes traffic when its name is in world/works; world/stalled means connected
# but nothing gets through (what happened on 2026-12-06) until the next "connection up".
FAKES = {
	"nmcli": r'''
case "$*" in
	"-g GENERAL.CONNECTION device show wlan0") cat "$WORLD/active" ;;
	"-w 60 connection up id "*)
		args="$*"
		name=${args#-w 60 connection up id }
		echo "up $name" >> "$WORLD/calls"
		rm -f "$WORLD/stalled"
		if grep -qxF -- "$name" "$WORLD/works"; then echo "$name" > "$WORLD/active"; exit 0; fi
		: > "$WORLD/active"
		exit 4 ;;
	*) echo "unexpected: nmcli $*" >> "$WORLD/calls"; exit 99 ;;
esac''',
	"ip": r'''
[ "$*" = "-4 route show default dev wlan0" ] || { echo "unexpected: ip $*" >> "$WORLD/calls"; exit 99; }
[ -s "$WORLD/active" ] && echo "default via 192.168.1.1 proto dhcp src 192.168.1.175 metric 600 "
exit 0''',
	"ping": r'''
echo "ping $*" >> "$WORLD/calls"
[ -e "$WORLD/stalled" ] && exit 1
[ -s "$WORLD/active" ] && grep -qxF -- "$(cat "$WORLD/active")" "$WORLD/works"''',
	"iw": r'''printf 'Connected to 94:83:c4:00:00:01 (on wlan0)\n\tSSID: x\n\tsignal: -65 dBm\n\ttx bitrate: 260.0 MBit/s\n' ''',
	"systemctl": r'''echo "systemctl $*" >> "$WORLD/calls"''',
	"sleep": "exit 0",
	"date": r'''if [ "$1" = "+%s" ]; then cat "$WORLD/now"; else exec REAL_DATE -d "@$(cat "$WORLD/now")" "$@"; fi''',
}


class World:
	def __init__(self, tmp: Path, active: str = "main", works: tuple = ("main", "backup"), stalled: bool = False):
		self.dir = tmp / "world"
		self.bin = tmp / "bin"
		self.state = tmp / "state"
		self.log = tmp / "wifi-check.log"
		self.dir.mkdir()
		self.bin.mkdir()
		for tool in REAL_TOOLS:
			(self.bin / tool).symlink_to(shutil.which(tool))
		for name, body in FAKES.items():
			fake = self.bin / name
			fake.write_text(f"#!{BASH}\n" + body.replace("REAL_DATE", shutil.which("date")) + "\n")
			fake.chmod(0o755)
		(self.dir / "active").write_text(active + "\n" if active else "")
		(self.dir / "works").write_text("".join(w + "\n" for w in works))
		(self.dir / "now").write_text(f"{NOW}\n")
		(self.dir / "calls").write_text("")
		if stalled:
			(self.dir / "stalled").write_text("")

	def last(self, what: str, minutes_ago: int):
		self.state.mkdir(exist_ok=True)
		(self.state / what).write_text(f"{NOW - minutes_ago * 60}\n")

	def run(self, main: str | None = "main", fallback: str = "backup") -> subprocess.CompletedProcess:
		env = {"PATH": str(self.bin), "WORLD": str(self.dir), "FALLBACK": fallback,
			"STATE_DIRECTORY": str(self.state), "LOG_FILE": str(self.log)}
		if main is not None:
			env["MAIN"] = main
		done = subprocess.run([BASH, str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)
		assert "command not found" not in done.stderr, done.stderr
		assert not [c for c in self.calls(all_calls=True) if c.startswith("unexpected")], self.calls(all_calls=True)
		return done

	def calls(self, all_calls: bool = False) -> list[str]:
		lines = (self.dir / "calls").read_text().splitlines()
		return lines if all_calls else [c for c in lines if not c.startswith("ping")]

	def pings(self) -> list[str]:
		return [c for c in self.calls(all_calls=True) if c.startswith("ping")]

	def logged(self) -> str:
		return self.log.read_text() if self.log.exists() else ""

	def active(self) -> str:
		return (self.dir / "active").read_text().strip()


def test_does_nothing_while_the_router_answers(tmp_path):
	world = World(tmp_path)
	done = world.run()
	assert done.returncode == 0
	assert world.calls() == []
	assert world.pings() == ["ping -q -c 4 -W 2 -I wlan0 192.168.1.1"]  # the router, through the WiFi
	assert world.logged() == ""


def test_reconnects_to_main_when_the_router_stops_answering(tmp_path):
	world = World(tmp_path, stalled=True)
	done = world.run()
	assert done.returncode == 0
	assert world.calls() == ["up main"]
	log = world.logged()
	assert "no answer from the router on main (signal -65 dBm)" in log
	assert "online again on main" in log


def test_switches_to_the_fallback_when_main_will_not_come_back(tmp_path):
	world = World(tmp_path, works=("backup",))
	done = world.run()
	assert done.returncode == 0
	assert world.calls() == ["up main", "up backup"]
	assert world.active() == "backup"
	assert "online on backup" in world.logged()


def test_reboots_when_no_network_works(tmp_path):
	world = World(tmp_path, works=())
	done = world.run()
	assert done.returncode == 0
	assert world.calls() == ["up main", "up backup", "systemctl reboot"]
	assert (world.state / "reboot").read_text().strip() == str(NOW)
	assert "rebooting" in world.logged()


def test_reboots_at_most_once_an_hour(tmp_path):
	world = World(tmp_path, works=())
	world.last("reboot", minutes_ago=10)
	done = world.run()
	assert done.returncode == 1  # still offline: the service shows as failed until the WiFi is back
	assert world.calls() == ["up main", "up backup"]
	assert "not again yet" in world.logged()


def test_reboots_again_once_the_hour_is_up(tmp_path):
	world = World(tmp_path, works=())
	world.last("reboot", minutes_ago=61)
	world.run()
	assert world.calls()[-1] == "systemctl reboot"


def test_no_connection_at_all_counts_as_no_answer(tmp_path):
	world = World(tmp_path, active="")
	done = world.run()
	assert done.returncode == 0
	assert world.calls() == ["up main"]
	assert "no answer from the router on no network" in world.logged()


def test_on_the_fallback_it_tries_main_again_once_an_hour(tmp_path):
	world = World(tmp_path, active="backup")
	world.run()
	assert world.calls() == ["up main"]
	assert world.active() == "main"
	assert "on backup; trying main again" in world.logged()
	assert "back on main" in world.logged()


def test_on_the_fallback_it_waits_an_hour_between_tries(tmp_path):
	world = World(tmp_path, active="backup")
	world.last("main-retry", minutes_ago=20)
	done = world.run()
	assert done.returncode == 0
	assert world.calls() == []


def test_back_to_the_fallback_when_main_still_fails(tmp_path):
	world = World(tmp_path, active="backup", works=("backup",))
	done = world.run()
	assert done.returncode == 0
	assert world.calls() == ["up main", "up backup"]  # main is not tried a second time
	assert world.active() == "backup"
	log = world.logged()
	assert "main didn't work" in log and "online on backup" in log


def test_without_a_fallback_it_goes_from_main_to_reboot(tmp_path):
	world = World(tmp_path, works=())
	world.run(fallback="")
	assert world.calls() == ["up main", "systemctl reboot"]


def test_needs_main_to_be_set(tmp_path):
	world = World(tmp_path)
	done = world.run(main=None)
	assert done.returncode == 2
	assert "MAIN" in done.stderr
	assert world.calls(all_calls=True) == []


def test_runs_every_5_minutes_as_root_with_the_settings_file():
	timer = (DEPLOY / "wifi-check.timer").read_text()
	assert "OnBootSec=5min" in timer and "OnUnitActiveSec=5min" in timer
	service = (DEPLOY / "wifi-check.service").read_text()
	assert "ExecStart=/usr/local/sbin/wifi-check" in service
	assert "EnvironmentFile=/etc/default/wifi-check" in service
	assert "StateDirectory=wifi-check" in service
