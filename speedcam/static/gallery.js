"use strict";
// The Gallery page: every pass that still has its picture, as the live page's cards.

const gal = { page: 1, asked: 0 }; // asked numbers each request, so only the newest one's reply is shown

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

async function loadGallery() {
	const mine = ++gal.asked;
	const day = $("gal-day").value;
	if (!day) {
		$("gal-list").replaceChildren();
		$("gal-empty").hidden = false;
		$("gal-count").textContent = "";
		return;
	}
	const q = new URLSearchParams({ day, from: $("gal-from").value, to: $("gal-to").value, min: $("gal-speed").value,
		dir: $("gal-dir").value, page: gal.page, per: $("gal-per").value });
	try {
		const r = await fetch("/api/gallery?" + q);
		if (!r.ok) throw new Error(r.status);
		const data = await r.json();
		if (mine !== gal.asked) return; // the filters changed while this was on its way
		gal.page = data.page;
		$("gal-list").replaceChildren(...data.rows.map((row) => detItem(row, false, "/thumb/" + row.snapshot)));
		$("gal-empty").hidden = data.total > 0;
		$("gal-count").textContent = `Page ${data.page} of ${data.pages}, ${data.total} ${data.total === 1 ? "picture" : "pictures"}`;
		$("gal-prev").disabled = data.page <= 1;
		$("gal-next").disabled = data.page >= data.pages;
	} catch (err) {
		if (mine === gal.asked) $("gal-count").textContent = "Could not load the gallery.";
	}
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
