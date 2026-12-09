"use strict";
// The Gallery page: every pass that still has its picture, as the live page's cards.

// asked numbers each request, so only the newest one's reply is shown. mode: {} a day's passes,
// {car: id} every pass of a named car, {similar: snapshot} the look-alikes of a pass.
const gal = { page: 1, asked: 0, mode: {} };
const RETRY_MS = 2000; // a look-alike search that isn't ready yet asks again this often

function hourName(h) {
	if (h === 0 || h === 24) return "12 AM";
	return h === 12 ? "12 PM" : h < 12 ? `${h} AM` : `${h - 12} PM`;
}

function fillGalleryFilters() {
	for (let h = 0; h < 24; h++) $("gal-from").append(new Option(hourName(h), h));
	for (let h = 1; h <= 24; h++) $("gal-to").append(new Option(h === 24 ? "End of day" : hourName(h), h));
	$("gal-to").value = "24";
	const u = unitNow();
	$("gal-speed").append(new Option(`Over ${cfg.limit} ${u}`, cfg.limit + 1), new Option(`${cfg.remind_at} ${u} and up`, cfg.remind_at));
}

async function loadGalleryDays() {
	const days = await (await fetch("/api/gallery/days")).json();
	const sel = $("gal-day"), keep = sel.value;
	const name = (d) => new Date(d + "T12:00").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
	sel.replaceChildren(...days.map((d) => new Option(name(d), d)));
	if (days.includes(keep)) sel.value = keep;
}

function galleryURL() { // null when there's no day to show
	const common = { min: $("gal-speed").value, dir: $("gal-dir").value, page: gal.page, per: $("gal-per").value };
	if (gal.mode.car != null) return "/api/gallery?" + new URLSearchParams({ car: gal.mode.car, ...common });
	if (gal.mode.similar) return "/api/similar?" + new URLSearchParams({ snapshot: gal.mode.similar, ...common });
	const day = $("gal-day").value;
	return day ? "/api/gallery?" + new URLSearchParams({ day, from: $("gal-from").value, to: $("gal-to").value, ...common }) : null;
}

// The cards come from cars.js when it's on the page; hooks are looked up on globalThis so this
// script also runs alone.
const galleryCardFor = (row, mode) => (globalThis.galleryCard ? globalThis.galleryCard(row, mode) : detItem(row, false, "/thumb/" + row.snapshot));

async function loadGallery() {
	const mine = ++gal.asked, mode = gal.mode;
	const dayMode = mode.car == null && !mode.similar;
	for (const id of ["gal-day", "gal-from", "gal-to"]) $(id).disabled = !dayMode; // they only pick a day's passes
	const url = galleryURL();
	if (!url) {
		$("gal-list").replaceChildren();
		$("gal-empty").hidden = false;
		$("gal-count").textContent = "";
		return;
	}
	try {
		const r = await fetch(url);
		const data = (await r.json().catch(() => null)) || {};
		if (mine !== gal.asked) return; // the filters changed while this was on its way
		if (!r.ok) throw Object.assign(new Error(data.error || "Could not load the gallery."), { status: r.status });
		globalThis.galleryLoaded?.(data, mode);
		if (data.state && data.state !== "ready") { // look-alikes not ready: cars.js says why
			$("gal-list").replaceChildren();
			$("gal-empty").hidden = true;
			$("gal-count").textContent = "";
			$("gal-prev").disabled = $("gal-next").disabled = true;
			if (data.state === "waiting" || data.state === "busy") setTimeout(() => { if (mine === gal.asked) loadGallery(); }, RETRY_MS);
			return;
		}
		gal.page = data.page;
		$("gal-list").replaceChildren(...data.rows.map((row) => galleryCardFor(row, mode)));
		$("gal-empty").hidden = data.total > 0;
		$("gal-count").textContent = `Page ${data.page} of ${data.pages}, ${data.total} ${data.total === 1 ? "picture" : "pictures"}`;
		$("gal-prev").disabled = data.page <= 1;
		$("gal-next").disabled = data.page >= data.pages;
	} catch (err) {
		if (mine !== gal.asked) return;
		$("gal-count").textContent = "Could not load the gallery.";
		globalThis.galleryLoaded?.({ error: err.message, status: err.status }, mode);
	}
}

function galleryShow(mode) { // switch between a day, a named car and look-alikes
	gal.mode = mode || {};
	galleryFrom1();
}

function galleryFrom1() {
	gal.page = 1;
	loadGallery();
}

for (const id of ["gal-day", "gal-speed", "gal-dir", "gal-per"]) $(id).addEventListener("change", galleryFrom1);
$("gal-from").addEventListener("change", () => { // keep From before To
	if (Number($("gal-to").value) <= Number($("gal-from").value)) $("gal-to").value = String(Number($("gal-from").value) + 1);
	galleryFrom1();
});
$("gal-to").addEventListener("change", () => {
	if (Number($("gal-from").value) >= Number($("gal-to").value)) $("gal-from").value = String(Number($("gal-to").value) - 1);
	galleryFrom1();
});
$("gal-day").addEventListener("focus", () => loadGalleryDays().catch(() => {})); // a new day appears after midnight
function galleryPage(step) {
	gal.page += step;
	loadGallery();
	$("gallery").scrollIntoView({ block: "start" });
}
$("gal-prev").onclick = () => galleryPage(-1);
$("gal-next").onclick = () => galleryPage(1);

(async function init() {
	try {
		cfg = await (await fetch("/api/config")).json();
		fillGalleryFilters();
		await loadGalleryDays();
		loadGallery();
	} catch (err) {
		$("gal-count").textContent = "Could not load the gallery. Check that the camera is running.";
	}
})();
