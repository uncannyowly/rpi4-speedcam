"""Cheap guards for the page itself: ids the script needs, no outside font requests, copy rules."""
import re
from pathlib import Path

STATIC = Path(__file__).parent.parent / "speedcam" / "static"
NEW_IDS = {
	"st-over", "avg-label", "avg-sub", "osd-rec", "osd-time", "osd-fps", "osd-weather", "btn-report",
	"set-limit", "set-buffer", "set-creep", "set-floor", "set-title", "set-entity", "set-lat", "set-lon", "set-keep", "set-keep-speeders",
	"set-target", "set-nightly", "ha-status", "dets-hide-low", "cc-form", "cc-date", "cc-driven", "cc-measured", "cc-current", "cc-direction", "cc-list", "btn-gallery",
}
GALLERY_IDS = {"gallery", "gal-day", "gal-from", "gal-to", "gal-speed", "gal-dir", "gal-per", "gal-list", "gal-empty", "gal-prev",
	"gal-next", "gal-count", "gal-car", "cars", "car-list", "car-progress", "car-win", "car-win-pic", "car-win-info", "car-win-find",
	"car-win-full", "car-win-remind", "car-win-not", "car-win-close", "car-bar", "car-bar-title", "car-name", "car-names", "car-back",
	"car-msg", "car-bar-ref", "car-bar-pic", "car-more", "car-name-label", "car-win-remove"}


def page_ids(page: str = "index.html") -> set[str]:
	return set(re.findall(r'id="([^"]+)"', (STATIC / page).read_text()))


def script_ids(script: str) -> set[str]:
	return set(re.findall(r'\$\("([^"]+)"\)', (STATIC / script).read_text()))


def test_every_id_the_script_uses_is_on_the_page():
	assert script_ids("app.js") - page_ids() == set()
	assert script_ids("gallery.js") - page_ids("gallery.html") == set()
	assert script_ids("cars.js") - page_ids("gallery.html") == set()
	assert script_ids("remove.js") - page_ids("gallery.html") == set()
	assert script_ids("cards.js") - (page_ids() & page_ids("gallery.html")) == set()  # shared by both pages


def test_redesign_elements_present():
	assert NEW_IDS - page_ids() == set()


def test_no_outside_font_requests():
	for f in STATIC.rglob("*"):
		if f.suffix in (".html", ".css", ".js"):
			text = f.read_text()
			assert "fonts.googleapis" not in text and "fonts.gstatic" not in text, f


def test_no_em_dash_in_page_copy():
	for name in ("index.html", "app.js", "report-page.js", "gallery.html", "gallery.js", "cards.js", "cars.js", "remove.js"):
		assert "—" not in (STATIC / name).read_text(), name


def test_names_are_never_html():
	"""Car names are typed on the page: they only ever reach it as text."""
	for name in ("cars.js", "cards.js", "remove.js"):
		js = (STATIC / name).read_text()
		for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
			assert bad not in js, (name, bad)


def test_the_cars_script_loads_after_the_gallery_script():
	gallery = (STATIC / "gallery.html").read_text()
	order = [gallery.index(f'src="/static/{name}"') for name in ("cards.js", "gallery.js", "remove.js", "cars.js")]
	assert order == sorted(order)


def test_the_window_offers_remove_before_close_with_the_cards_tooltip():
	gallery, js = (STATIC / "gallery.html").read_text(), (STATIC / "remove.js").read_text()
	button = re.search(r'<button type="button" id="car-win-remove" title="([^"]+)">Remove</button>', gallery)
	assert button and gallery.index('id="car-win-remove"') < gallery.index('id="car-win-close"')
	assert f'const REMOVE_TIP = "{button.group(1)}";' in js
	assert button.group(1) == "Takes this pass out of the gallery, counts and report. The picture is deleted for good after 30 days."


def test_report_led_numbers_are_legible():
	"""Doto's percent sign reads as an X: the report's LED tiles use Overpass Mono."""
	rule = next(l for l in (STATIC / "report.css").read_text().splitlines() if l.startswith(".tile.led .num"))
	assert "Doto" not in rule and '"Overpass Mono"' in rule


def test_recent_list_holds_10():
	js = (STATIC / "app.js").read_text()
	assert "const RECENT_N = 10;" in js and "n=50" not in js and "/api/detections?n=${RECENT_N}" in js


def test_gallery_has_its_own_page():
	index, gallery = (STATIC / "index.html").read_text(), (STATIC / "gallery.html").read_text()
	assert GALLERY_IDS <= page_ids("gallery.html") and not GALLERY_IDS & page_ids()
	assert re.search(r'id="btn-gallery"[^>]*href="/gallery"', index)
	for page, own in ((index, "app.js"), (gallery, "gallery.js")):  # the shared card code loads first
		assert page.index('src="/static/cards.js"') < page.index(f'src="/static/{own}"')
	assert "function detItem" in (STATIC / "cards.js").read_text() and "function detItem" not in (STATIC / "app.js").read_text()


def test_gallery_cards_are_the_recent_cards():
	assert 'detItem(row, false, "/thumb/" + row.snapshot)' in (STATIC / "gallery.js").read_text()


def test_gallery_per_page_choices():
	page = (STATIC / "gallery.html").read_text()
	sel = re.search(r'<select id="gal-per"[^>]*>(.*?)</select>', page, re.S).group(1)
	assert re.findall(r'<option value="(\d+)"', sel) == ["25", "50", "100"]
	assert re.search(r'<option value="25" selected>', sel)


def test_directions_are_eastbound_and_westbound():
	from speedcam.config import DIRECTION_NAMES
	assert DIRECTION_NAMES == {"L→R": "Eastbound", "R→L": "Westbound"}  # left to right is east
	cards = (STATIC / "cards.js").read_text()
	index, gallery = (STATIC / "index.html").read_text(), (STATIC / "gallery.html").read_text()
	for way, name in DIRECTION_NAMES.items():
		assert f'"{way}": "{name}"' in cards, way  # WAY_NAMES, which app.js uses too
		assert f'<option value="{way}">{name}</option>' in index, way
		assert re.search(f'<option value="{way}">[→←] {name}</option>', gallery), way
	for name in ("index.html", "gallery.html", "app.js", "cards.js"):
		assert not re.search(r"(?i)left to right|right to left|L→R \(", (STATIC / name).read_text()), name
	assert "WAY_NAMES" in (STATIC / "app.js").read_text() and "new Option(w, w)" not in (STATIC / "app.js").read_text()


def test_recent_passes_can_hide_low_confidence():
	app, cards = (STATIC / "app.js").read_text(), (STATIC / "cards.js").read_text()
	assert "confident=1" in app  # the list asks the server for confident passes only
	assert "row.confident === false" in app  # and a live pass without a confident reading is skipped
	assert 'row.confident === false) info.append(el("span", "tag", "low confidence"))' in cards  # the tag uses the same rule
