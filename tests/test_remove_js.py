"""remove.js on a stand-in page: the placeholder's words, Remove then Undo, and a refused Remove (runs in Node)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
REMOVE_JS = HERE.parent / "speedcam" / "static" / "remove.js"
A, B = "snaps/2026-12-09/125528_566584_2401.jpg", "snaps/2026-12-09/130014_036359_2407.jpg"
TIP = "Takes this pass out of the gallery, counts and report. The picture is deleted for good after 30 days."

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def run(scenario: str):
	out = subprocess.run(["node", str(HERE / "js" / "remove_harness.mjs"), str(REMOVE_JS), scenario],
		capture_output=True, text=True, timeout=60)
	assert out.returncode == 0, out.stderr
	return json.loads(out.stdout)


def post(path: str, snapshot: str) -> dict:
	return {"url": f"/api/passes/{path}", "method": "POST", "type": "application/json", "body": {"snapshot": snapshot}}


def cards(shown: list) -> list:
	return [(c["cls"], c["snapshot"]) for c in shown]


def test_removed_text():
	assert run("text") == "Removed: 38 mph at 12:55 PM."


def test_remove_then_undo():
	got = run("remove-ok")
	removed, undone = got["removed"], got["undone"]
	assert cards(removed["list"]) == [("removed", A), ("card", B)]
	assert removed["list"][0]["text"].startswith("Removed: 38 mph at 12:55 PM.")
	assert removed["sameOther"] and removed["remembered"] == [A]
	assert removed["refreshed"] == 1 and removed["barDrawn"] == 1  # the Repeat cars tallies follow
	assert cards(undone["list"]) == [("card", A), ("card", B)]
	assert undone["remembered"] == [] and undone["refreshed"] == 2 and undone["barDrawn"] == 2
	assert got["requests"] == [post("remove", A), post("restore", A)]
	assert got["button"] == {"cls": "small remove-btn", "title": TIP}
	assert got["said"] == []


def test_a_refused_remove_keeps_the_card():
	got = run("remove-refused")
	assert cards(got["list"]) == [("card", A), ("card", B)] and got["same"]
	assert got["enabled"] and got["remembered"] == [] and got["refreshed"] == 0
	assert got["said"] == ["That pass is already removed."]
	assert got["requests"] == [post("remove", A)]
