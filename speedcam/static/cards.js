"use strict";
// What the live page and the Gallery page share: the settings they read and the pass card.

const W = 1280, H = 960; // snapshot size; card boxes are drawn in percent of it
const TO_UNIT = { "mph": 2.2369363, "km/h": 3.6 };
const $ = (id) => document.getElementById(id);
let cfg = null; // /api/config, loaded by each page's script

const unitNow = () => (cfg ? cfg.settings.unit : "mph");
const toShown = (mps) => Math.round(mps * TO_UNIT[unitNow()]);

function fmtTime(iso) {
	const d = new Date(iso);
	if (isNaN(d)) return iso;
	const sameDay = d.toDateString() === new Date().toDateString();
	return sameDay ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

const ARROWS = { "L→R": "→", "R→L": "←" };
const WAY_NAMES = { "L→R": "Eastbound", "R→L": "Westbound" }; // as config.DIRECTION_NAMES (L→R is east)

function el(tag, cls, text) {
	const e = document.createElement(tag);
	if (cls) e.className = cls;
	if (text != null) e.textContent = text;
	return e;
}

function conditions(row) {
	const parts = [];
	if (row.daypart) parts.push(row.daypart);
	const label = cfg && cfg.weather_labels[row.weather];
	if (label) parts.push(label);
	if (row.temp) parts.push(`${Math.round(Number(row.temp))}${row.temp_unit}`);
	return parts.join(", ");
}

function remindable(row) { // 5 or more over: worth a printed reminder
	const shown = toShown(Number(row.speed_mps));
	return Boolean(cfg && row.confidence === "ok" && shown >= cfg.remind_at);
}

function onPlainClick(link, fn) { // a plain click runs fn; middle-click, modifier clicks and "open in new tab" still follow the link
	link.addEventListener("click", (e) => {
		if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
		e.preventDefault();
		fn();
	});
}

function passInfo(row) { // a pass's numbers as the cards show them
	const info = el("div");
	const line = el("div", "pass-line");
	const shown = toShown(Number(row.speed_mps));
	const dir = el("span", "dir", ARROWS[row.direction] || row.direction);
	if (WAY_NAMES[row.direction]) dir.title = WAY_NAMES[row.direction];
	line.append(el("span", "plate", shown), el("span", "unit", unitNow()), dir);
	if (cfg && row.confidence === "ok" && shown > cfg.limit) {
		const dia = el("span", "dia");
		dia.title = `${shown - cfg.limit} over the limit`;
		dia.append(el("i", "", `+${shown - cfg.limit}`));
		line.append(dia);
	}
	info.append(line, el("div", "pass-when", fmtTime(row.time)));
	const cond = conditions(row);
	if (cond) info.append(el("div", "pass-cond", cond));
	if (row.speed_min && row.speed_max) {
		const range = el("div", "range", `min ${row.speed_min} · peak ${row.speed_max}`);
		range.title = "Slowest and fastest half second of the pass; the big number is the average";
		info.append(range);
	}
	if (row.confident === false) info.append(el("span", "tag", "low confidence")); // the report's rule, from the server
	return info;
}

// src: a smaller picture (the gallery's previews). opts.onOpen: a plain click on the picture calls
// it instead of opening the full picture. opts.extra: an element added to the card's text.
function detItem(row, isNew, src, opts = {}) {
	const li = el("li", isNew ? "new" : "");
	const a = el("a", "thumb");
	a.href = "/view/" + row.snapshot; // the picture with its speeds, time and weather in the corners
	a.target = "_blank";
	if (opts.onOpen) onPlainClick(a, () => opts.onOpen(row));
	const im = el("img");
	im.loading = "lazy";
	im.alt = `Snapshot at ${row.speed} ${row.unit}`;
	im.src = src || "/" + row.snapshot;
	a.append(im);
	const box = (row.bbox || "").split(" ").map(Number);
	if (box.length === 4 && box.every((n) => Number.isFinite(n)) && box[2] > 0) {
		const b = el("span", "box");
		b.style.left = `${box[0] / W * 100}%`;
		b.style.top = `${box[1] / H * 100}%`;
		b.style.width = `${box[2] / W * 100}%`;
		b.style.height = `${box[3] / H * 100}%`;
		a.append(b);
	}
	const info = passInfo(row);
	if (opts.extra) info.append(opts.extra);
	if (remindable(row)) {
		const remind = el("a", "remind", "Print reminder"); // a one-page Word file to hand to the driver
		remind.href = "/reminder/" + row.snapshot;
		remind.download = ""; // the Pi names the file
		remind.title = "Download a friendly speed reminder with this picture, to print and hand to the driver";
		info.append(remind);
	}
	li.append(a, info);
	return li;
}
