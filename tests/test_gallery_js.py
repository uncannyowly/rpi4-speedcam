"""The Gallery keeps the newest filter's pictures when replies come back out of order (runs gallery.js in Node)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
GALLERY_JS = HERE.parent / "speedcam" / "static" / "gallery.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def shown_after(scenario: str) -> dict:
	out = subprocess.run(["node", str(HERE / "js" / "gallery_harness.mjs"), str(GALLERY_JS), scenario],
		capture_output=True, text=True, timeout=60)
	assert out.returncode == 0, out.stderr
	return json.loads(out.stdout)


def test_a_late_reply_for_an_older_filter_is_ignored():
	shown = shown_after("late-ok")
	assert "min=0" in shown["asked"][0] and "min=30" in shown["asked"][1]  # the filter changed while the first request was out
	assert shown["cards"] == ["new.jpg"]
	assert shown["count"] == "Page 1 of 1, 1 picture"


def test_a_late_failure_for_an_older_filter_is_ignored():
	shown = shown_after("late-error")
	assert shown["cards"] == ["new.jpg"]
	assert shown["count"] == "Page 1 of 1, 1 picture"


def test_car_mode_asks_for_the_cars_passes_on_any_day():
	shown = shown_after("car-mode")
	assert shown["url"] == "/api/gallery?car=3&min=0&dir=&page=1&per=25"
	assert shown["off"] == [True, True, True]  # Day, From and To don't apply


def test_a_search_that_isnt_ready_asks_again_after_2_s():
	shown = shown_after("waiting")
	assert shown["delays"] == [2000] and shown["again"] is True and shown["cards"] == 0


def test_a_search_left_behind_doesnt_ask_again():
	shown = shown_after("waiting-left")
	assert shown["again"] is False
