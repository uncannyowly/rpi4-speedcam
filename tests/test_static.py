"""Cheap guards for the page itself: ids the script needs, no outside font requests, copy rules."""
import re
from pathlib import Path

STATIC = Path(__file__).parent.parent / "speedcam" / "static"
NEW_IDS = {
	"st-over", "avg-label", "avg-sub", "osd-rec", "osd-time", "osd-fps", "osd-weather", "btn-report",
	"set-limit", "set-buffer", "set-creep", "set-floor", "set-title", "set-entity", "set-lat", "set-lon", "set-keep", "set-keep-speeders",
	"set-target", "set-nightly", "ha-status", "cc-form", "cc-date", "cc-driven", "cc-measured", "cc-current", "cc-direction", "cc-list",
	"gallery", "gal-day", "gal-from", "gal-to", "gal-speed", "gal-dir", "gal-per", "gal-list", "gal-empty", "gal-prev", "gal-next", "gal-count",
}


def page_ids() -> set[str]:
	return set(re.findall(r'id="([^"]+)"', (STATIC / "index.html").read_text()))


def test_every_id_the_script_uses_is_on_the_page():
	used = set(re.findall(r'\$\("([^"]+)"\)', (STATIC / "app.js").read_text()))
	assert used - page_ids() == set()


def test_redesign_elements_present():
	assert NEW_IDS - page_ids() == set()


def test_no_outside_font_requests():
	for f in STATIC.rglob("*"):
		if f.suffix in (".html", ".css", ".js"):
			text = f.read_text()
			assert "fonts.googleapis" not in text and "fonts.gstatic" not in text, f


def test_no_em_dash_in_page_copy():
	for name in ("index.html", "app.js", "report-page.js"):
		assert "—" not in (STATIC / name).read_text(), name


def test_report_led_numbers_are_legible():
	"""Doto's percent sign reads as an X: the report's LED tiles use Overpass Mono."""
	rule = next(l for l in (STATIC / "report.css").read_text().splitlines() if l.startswith(".tile.led .num"))
	assert "Doto" not in rule and '"Overpass Mono"' in rule


def test_recent_list_holds_25():
	js = (STATIC / "app.js").read_text()
	assert "const RECENT_N = 25;" in js and "n=50" not in js and "50)" not in js


def test_gallery_cards_are_the_recent_cards():
	assert 'detItem(row, false, "/thumb/" + row.snapshot)' in (STATIC / "app.js").read_text()


def test_gallery_per_page_choices():
	page = (STATIC / "index.html").read_text()
	sel = re.search(r'<select id="gal-per"[^>]*>(.*?)</select>', page, re.S).group(1)
	assert re.findall(r'<option value="(\d+)"', sel) == ["25", "50", "100"]
	assert re.search(r'<option value="25" selected>', sel)
