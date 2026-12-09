"""cars.js's plain helpers: the tally line, the look-alike states, and the Same car control (runs in Node)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
CARS_JS = HERE.parent / "speedcam" / "static" / "cars.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def run(*expressions: str) -> list:
	out = subprocess.run(["node", str(HERE / "js" / "cars_harness.mjs"), str(CARS_JS), *expressions],
		capture_output=True, text=True, timeout=60)
	assert out.returncode == 0, out.stderr
	return json.loads(out.stdout)


def test_tally_text():
	assert run('tallyText({name: "blue FJ", passes: 6, speeding: 4})', 'tallyText({name: "x", passes: 1, speeding: 1})') == [
		"blue FJ: 6 passes, 4 speeding", "x: 1 pass, 1 speeding"]


def test_state_text():
	assert run('stateText({state: "waiting"})', 'stateText({state: "busy"})', 'stateText({state: "small"})',
		'stateText({state: "unknown"})', 'stateText({state: "ready", missing: 12})', 'stateText({state: "ready", missing: 0})') == [
		"Getting this car ready. The camera does it when the road is empty.",
		"The road is busy. Searching as soon as it's empty.",
		"This picture is too small to match.",
		"This picture is gone.",
		"12 older pictures aren't searched yet.",
		"",
	]


def test_same_car_state():
	assert run("sameCarState({id: 1}, {id: 1})", "sameCarState(null, {id: 1})", "sameCarState(null, null)",
		"sameCarState({id: 2}, null)", "sameCarState({id: 2}, {id: 1})") == ["in", "free", "free", "join", "other"]


def test_the_look_alikes_show_the_car_being_matched():
	got = run('showSimilar({snapshot: "snaps/2026-12-08/x.jpg", time: "4:06 PM", car: null, speed_mps: 9.4}); '
		'[$("car-bar-pic").src, $("car-bar-ref").href, $("car-bar").hidden, $("car-bar-title").textContent, shown]')
	assert got == [["/carcrop/snaps/2026-12-08/x.jpg", "/view/snaps/2026-12-08/x.jpg", False, "Look-alikes of 4:06 PM",
		[{"similar": "snaps/2026-12-08/x.jpg"}]]]


def test_a_named_car_shows_its_passes_under_its_picture_and_tally():
	got = run('cars.list = [{id: 1, name: "blue FJ", passes: 2, speeding: 1, picture: "snaps/2026-12-08/a.jpg"}]; '
		'cars.byId = new Map([[1, cars.list[0]]]); showCar(1); '
		'[$("car-bar").hidden, $("car-bar-title").textContent, $("car-bar-pic").src, $("car-name").value, $("car-more").hidden, shown]')
	assert got == [[False, "blue FJ: 2 passes, 1 speeding", "/carcrop/snaps/2026-12-08/a.jpg", "blue FJ", True, [{"car": 1}]]]


def test_look_alikes_of_a_named_car_say_its_name():
	got = run('showSimilar({snapshot: "snaps/2026-12-08/x.jpg", time: "4:06 PM", car: {id: 1, name: "blue FJ"}}); $("car-bar-title").textContent')
	assert got == ["Look-alikes of blue FJ"]
