"use strict";

const W = 1280, H = 960;
const RECENT_N = 25; // passes in the Recent list; older ones are in the gallery
const TO_UNIT = { "mph": 2.2369363, "km/h": 3.6 };
const $ = (id) => document.getElementById(id);

const img = $("stream"), canvas = $("draw"), ctx = canvas.getContext("2d");
let cfg = null;
let mode = "view"; // view | hotspot | cal | cal-form
let pts = [];

// ---------- coordinates: page click -> image pixel (1280x960) ----------
function toImage(e) {
	const r = canvas.getBoundingClientRect();
	const x = (e.clientX - r.left) * W / r.width;
	const y = (e.clientY - r.top) * H / r.height;
	return [Math.round(Math.min(Math.max(x, 0), W)), Math.round(Math.min(Math.max(y, 0), H))];
}

function resizeCanvas() {
	const r = canvas.getBoundingClientRect();
	canvas.width = Math.round(r.width * devicePixelRatio);
	canvas.height = Math.round(r.height * devicePixelRatio);
	redraw();
}

function redraw() {
	ctx.clearRect(0, 0, canvas.width, canvas.height);
	if (!pts.length) return;
	const sx = canvas.width / W, sy = canvas.height / H;
	const color = mode === "hotspot" ? "#ffc14d" : "#4fb3ff";
	ctx.lineWidth = 2 * devicePixelRatio;
	ctx.strokeStyle = color;
	ctx.fillStyle = color;
	ctx.beginPath();
	pts.forEach(([x, y], i) => (i ? ctx.lineTo(x * sx, y * sy) : ctx.moveTo(x * sx, y * sy)));
	ctx.stroke();
	ctx.font = `${13 * devicePixelRatio}px "Overpass", system-ui, sans-serif`;
	pts.forEach(([x, y], i) => {
		ctx.beginPath();
		ctx.arc(x * sx, y * sy, 5 * devicePixelRatio, 0, Math.PI * 2);
		ctx.fill();
		if (mode !== "hotspot") ctx.fillText(`P${i + 1}`, x * sx + 8 * devicePixelRatio, y * sy - 8 * devicePixelRatio);
	});
}

// ---------- modes ----------
const HINTS = {
	view: "Live view. Hot spots are outlined in amber, the calibration line in blue.",
	hotspot: "Click around the area to watch. Close the shape when you have 3 or more points.",
	cal: "Click P1, then P2: two points along the path with a distance you measured between them.",
	"cal-form": "Enter the measured distance between P1 and P2.",
};

function setMode(m) {
	mode = m;
	if (m === "view" || m === "hotspot" || m === "cal") pts = [];
	$("hint").textContent = HINTS[m];
	$("hint").classList.toggle("active", m !== "view");
	canvas.classList.toggle("active", m === "hotspot" || m === "cal");
	$("btn-hotspot").classList.toggle("on", m === "hotspot");
	$("btn-cal").classList.toggle("on", m === "cal" || m === "cal-form");
	$("btn-close").hidden = !(m === "hotspot" && pts.length >= 3);
	$("btn-cancel").hidden = m === "view";
	$("cal-form").hidden = m !== "cal-form";
	redraw();
}

canvas.addEventListener("click", (e) => {
	if (mode === "hotspot") {
		pts.push(toImage(e));
		$("btn-close").hidden = pts.length < 3;
	} else if (mode === "cal") {
		pts.push(toImage(e));
		if (pts.length === 2) {
			setMode("cal-form");
			$("cal-dist").focus();
		}
	}
	redraw();
});

$("btn-hotspot").onclick = () => setMode(mode === "hotspot" ? "view" : "hotspot");
$("btn-cal").onclick = () => setMode(mode === "cal" ? "view" : "cal");
$("btn-cancel").onclick = () => setMode("view");
document.querySelectorAll("form .cancel").forEach((b) => (b.onclick = () => {
	b.closest("form").hidden = true;
	setMode("view");
}));

$("btn-close").onclick = async () => {
	if (await post({ hotspots: [...cfg.hotspots, pts] }, "Hot spot saved.")) setMode("view");
};

$("btn-clear").onclick = async () => {
	if (!cfg.hotspots.length) return showMsg("There are no hot spots. The whole image is watched.");
	if (!confirm("Remove all hot spots? The whole image will be watched.")) return;
	await post({ hotspots: [] }, "Hot spots cleared. The whole image is watched.");
};

$("cal-form").onsubmit = async (e) => {
	e.preventDefault();
	const update = { calibration: { p1: pts[0], p2: pts[1], distance: Number($("cal-dist").value), unit: $("cal-unit").value } };
	if (await post(update, "Calibration saved.")) setMode("view");
};

// ---------- settings ----------
const round1 = (v) => +v.toFixed(1);
let shownUnit = "mph"; // the unit the settings fields are showing

$("btn-settings").onclick = () => {
	const open = $("settings-form").hidden;
	$("settings-form").hidden = !open;
	$("cc-form").hidden = !open;
	if (open) {
		fillSettings();
		fillCalCheck();
		loadWeatherStatus();
	}
};

function setUnitLabels(unit) {
	document.querySelectorAll(".set-unit-text").forEach((el) => (el.textContent = unit));
}

function fillSettings() {
	const s = cfg.settings, k = TO_UNIT[s.unit];
	shownUnit = s.unit;
	setUnitLabels(s.unit);
	$("set-unit").value = s.unit;
	$("set-fps").value = s.fps;
	$("set-stream").value = s.stream_fps;
	$("set-min").value = s.min_object_px;
	$("set-sens").value = s.sensitivity;
	$("set-sens-val").textContent = s.sensitivity;
	$("set-minspeed").value = round1(s.min_log_speed_mps * k);
	$("set-limit").value = Math.round(s.speed_limit_mps * k);
	$("set-buffer").value = Math.round(s.speed_buffer_mps * k);
	$("set-creep").value = Math.round(s.creeper_max_mps * k);
	$("set-floor").value = round1(s.report_floor_mps * k);
	$("set-title").value = s.site_title;
	$("set-keep").value = s.keep_days;
	$("set-keep-speeders").value = s.keep_speeder_days;
	$("set-entity").value = s.weather_entity;
	$("set-lat").value = s.lat == null ? "" : s.lat;
	$("set-lon").value = s.lon == null ? "" : s.lon;
	$("set-target").value = s.publish_target;
	$("set-nightly").checked = s.publish_nightly;
}

$("set-sens").oninput = () => ($("set-sens-val").textContent = $("set-sens").value);
$("set-unit").onchange = () => {
	const unit = $("set-unit").value, k = TO_UNIT[unit] / TO_UNIT[shownUnit];
	$("set-minspeed").value = round1(Number($("set-minspeed").value) * k);
	$("set-limit").value = Math.round(Number($("set-limit").value) * k);
	$("set-buffer").value = Math.round(Number($("set-buffer").value) * k);
	$("set-creep").value = Math.round(Number($("set-creep").value) * k);
	$("set-floor").value = round1(Number($("set-floor").value) * k);
	shownUnit = unit;
	setUnitLabels(unit);
};

const coord = (id) => ($(id).value.trim() === "" ? null : Number($(id).value));

$("settings-form").onsubmit = async (e) => {
	e.preventDefault();
	const unit = $("set-unit").value, k = TO_UNIT[unit];
	const settings = {
		unit,
		fps: Number($("set-fps").value),
		stream_fps: Number($("set-stream").value),
		min_object_px: Number($("set-min").value),
		sensitivity: Number($("set-sens").value),
		min_log_speed_mps: Number($("set-minspeed").value) / k,
		speed_limit_mps: Number($("set-limit").value) / k,
		speed_buffer_mps: Number($("set-buffer").value) / k,
		creeper_max_mps: Number($("set-creep").value) / k,
		report_floor_mps: Number($("set-floor").value) / k,
		site_title: $("set-title").value,
		keep_days: Number($("set-keep").value),
		keep_speeder_days: Number($("set-keep-speeders").value),
		weather_entity: $("set-entity").value,
		lat: coord("set-lat"),
		lon: coord("set-lon"),
		publish_target: $("set-target").value.trim(),
		publish_nightly: $("set-nightly").checked,
	};
	const was = cfg.settings;
	if ((settings.keep_days < was.keep_days || settings.keep_speeder_days < was.keep_speeder_days) &&
		!confirm("Keep snapshots for fewer days? Tonight's cleanup (12:15 AM) permanently deletes the older ones.")) return;
	if (await post({ settings }, "Settings saved.")) {
		$("settings-form").hidden = true;
		$("cc-form").hidden = true;
	}
};

async function loadWeatherStatus() {
	const el = $("ha-status");
	try {
		const w = await (await fetch("/api/weather")).json();
		let text = "Home Assistant: " + (w.state === "error" ? `error: ${w.detail}` : w.state);
		if (w.reading) text += `. Now: ${w.reading.label}${w.reading.temp == null ? "" : `, ${Math.round(w.reading.temp)}${w.reading.temp_unit}`}`;
		if (!w.location_set) text += ". Location not set yet, so time of day can't be worked out.";
		el.textContent = text;
		el.className = "note " + (w.state === "connected" ? "" : "muted");
	} catch (err) {
		el.textContent = "Home Assistant: could not check.";
	}
}

// ---------- calibration checks ----------
const WAYS = ["L→R", "R→L"];

function offBy(measured, driven) {
	const pct = Math.round(Math.abs(measured / driven - 1) * 100);
	return pct === 0 ? "right on" : `${pct}% ${measured > driven ? "high" : "low"}`;
}

function fillCalCheck() {
	const corr = cfg.corrections || {};
	$("cc-current").replaceChildren(...WAYS.map((w) => {
		const c = corr[w];
		if (!c) return el("p", "note", `${w}: not corrected yet.`);
		const drives = `${c.drives} drive${c.drives === 1 ? "" : "s"}`;
		return el("p", "note", `${w}: the camera reads ${offBy(1, c.factor)}, corrected from ${drives}.`);
	}));
	const list = $("cc-list");
	list.replaceChildren();
	cfg.cal_checks.map((c, i) => [c, i]).reverse().forEach(([c, i]) => list.append(checkItem(c, i))); // newest first
	if (!$("cc-date").value) $("cc-date").value = new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD, local
}

function checkItem(c, i) {
	const li = el("li", "cc-item" + (c.use ? "" : " off"));
	const way = c.direction || "way not recorded";
	li.append(el("span", "cc-what",
		`${c.date}, ${way}: drove ${c.driven} ${c.unit}, the camera read ${c.measured} ${c.unit} (${offBy(c.measured, c.driven)})`));
	if (!c.direction) {
		const pick = el("select");
		const ask = new Option("Which way? Needed to use it", "", true, true);
		ask.disabled = true;
		pick.append(ask, ...WAYS.map((w) => new Option(w, w)));
		pick.onchange = () => editCheck(i, { direction: pick.value }, `Check from ${c.date} marked ${pick.value}. Tick Use to correct speeds with it.`);
		li.append(pick);
	} else {
		const label = el("label", "check");
		const box = el("input");
		box.type = "checkbox";
		box.checked = c.use;
		box.onchange = () => editCheck(i, { use: box.checked },
			box.checked ? "Check switched on: speeds are corrected with it." : "Check switched off: it no longer corrects speeds.");
		label.append(box, "Use");
		li.append(label);
	}
	return li;
}

async function checksChanged() {
	fillCalCheck();
	try { // the recent passes are shown with the new correction
		const rows = await (await fetch(`/api/detections?n=${RECENT_N}`)).json();
		emptyList();
		rows.reverse().forEach((r) => addDetection(r, false));
	} catch (err) { /* the list catches up with the next pass */ }
}

async function editCheck(index, change, okText) {
	if (await post({ edit_cal_check: { index, ...change } }, okText)) checksChanged();
	else fillCalCheck(); // put the switch back
}

$("cc-form").onsubmit = async (e) => {
	e.preventDefault();
	const add_cal_check = { date: $("cc-date").value, direction: $("cc-direction").value,
		driven: Number($("cc-driven").value), measured: Number($("cc-measured").value), unit: cfg.settings.unit };
	if (await post({ add_cal_check }, "Check saved. Speeds are corrected with it.")) {
		$("cc-driven").value = "";
		$("cc-measured").value = "";
		checksChanged();
	}
};

// ---------- server ----------
async function post(update, okText) {
	try {
		const r = await fetch("/api/config", {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify(update),
		});
		const data = await r.json();
		if (!r.ok) {
			showMsg(data.error || "The camera rejected that change.", true);
			return false;
		}
		cfg = data;
		renderSigns(); // the unit or limit may have changed
		showMsg(okText);
		fetch("/api/summary").then((s) => s.json()).then((s) => setSummary(s, false)).catch(() => {}); // today's % over uses the limit
		return true;
	} catch (err) {
		showMsg("Could not reach the camera. Check that it is running.", true);
		return false;
	}
}

function showMsg(text, isError = false) {
	const m = $("msg");
	m.textContent = text;
	m.className = "msg " + (isError ? "error" : "ok");
}

// ---------- signs, LED and tabs ----------
let summary = null;
let showingPass = false; // the LED is showing a passing car's speed
let ledTimer = null;

const SIDE_SIGNS = [
	["min", "min_mps", "Slowest car today", "the slowest average speed of"],
	["top", "max_mps", "Top speed today", "the fastest average speed of"],
];

function bump(id) {
	const face = $(id);
	face.classList.remove("wobble");
	void face.offsetWidth; // restart the animation
	face.classList.add("wobble");
}

const unitNow = () => (cfg ? cfg.settings.unit : "mph");
const toShown = (mps) => Math.round(mps * TO_UNIT[unitNow()]);

function renderLed() {
	if (showingPass) return;
	const s = summary || {};
	const unit = unitNow();
	$("avg-label").textContent = "AVG SPEED";
	$("avg-num").textContent = s.avg_mps == null ? "--" : toShown(s.avg_mps);
	$("avg-sub").textContent = unit.toUpperCase();
	const label = s.avg_mps == null
		? "Average speed today: no passes logged yet"
		: `Average speed today ${(s.avg_mps * TO_UNIT[unit]).toFixed(1)} ${unit} over ${s.count} pass${s.count === 1 ? "" : "es"} (low-confidence passes left out)`;
	$("avg-sign").setAttribute("aria-label", label);
	$("avg-sign").title = label;
}

function renderSigns(wobble = false) {
	const unit = unitNow();
	const s = summary || {};
	document.querySelectorAll(".sign-unit-text").forEach((el) => (el.textContent = unit.toUpperCase()));
	renderLed();
	for (const [key, field, name, how] of SIDE_SIGNS) {
		const v = s[field] == null ? null : s[field] * TO_UNIT[unit];
		const num = $(`${key}-num`);
		const before = num.textContent;
		num.textContent = v == null ? "--" : Math.round(v);
		const label = v == null
			? `${name}: no passes logged yet`
			: `${name} ${v.toFixed(1)} ${unit}: ${how} today's ${s.count} pass${s.count === 1 ? "" : "es"}`;
		$(`${key}-sign`).setAttribute("aria-label", label);
		$(`${key}-sign`).title = label;
		if (wobble && num.textContent !== before) bump(`${key}-face`);
	}
	const limit = cfg ? cfg.limit : "--";
	$("st-over").textContent = `${s.today_over_pct == null ? "--" : Math.round(s.today_over_pct)}% OVER ${limit} TODAY`;
	if (s.since_boot != null) {
		$("st-count").textContent = `${s.since_boot} VEHICLE${s.since_boot === 1 ? "" : "S"} SINCE BOOT`;
		$("st-rate").textContent = s.per_hour == null ? "-- / HR" : `${s.per_hour} / HR`;
	}
	if (s.boot_time) {
		const b = new Date(s.boot_time);
		$("st-boot").textContent = "BOOTED " + fmtTime(s.boot_time).toUpperCase();
		$("st-boot").title = `The Pi booted ${b.toLocaleString()}`;
	}
}

function setSummary(s, wobble) {
	summary = s;
	renderSigns(wobble);
}

// A radar sign moment: show the passing car's speed for 3 seconds, red and flashing when it sped.
function ledShowPass(row) {
	if (!cfg || row.confidence !== "ok") return; // never flash a wobbly reading at the street
	const v = toShown(Number(row.speed_mps));
	const sped = v > cfg.limit;
	showingPass = true;
	$("avg-label").textContent = "YOUR SPEED";
	$("avg-num").textContent = v;
	$("avg-sub").textContent = sped ? "SLOW DOWN" : unitNow().toUpperCase();
	$("avg-face").classList.toggle("flash", sped);
	clearTimeout(ledTimer);
	ledTimer = setTimeout(() => {
		showingPass = false;
		$("avg-face").classList.remove("flash");
		renderLed();
	}, 3000);
}

// ---------- recent passes ----------
function fmtTime(iso) {
	const d = new Date(iso);
	if (isNaN(d)) return iso;
	const sameDay = d.toDateString() === new Date().toDateString();
	return sameDay ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

const ARROWS = { "L→R": "→", "R→L": "←" };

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

function detItem(row, isNew, src) { // src: a smaller picture (the gallery's previews)
	const li = el("li", isNew ? "new" : "");
	const a = el("a", "thumb");
	a.href = "/view/" + row.snapshot; // the picture with its speeds, time and weather in the corners
	a.target = "_blank";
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
	const info = el("div");
	const line = el("div", "pass-line");
	const shown = toShown(Number(row.speed_mps));
	line.append(el("span", "plate", shown), el("span", "unit", unitNow()), el("span", "dir", ARROWS[row.direction] || row.direction));
	let remind = null;
	if (cfg && row.confidence === "ok" && shown > cfg.limit) {
		const dia = el("span", "dia");
		dia.title = `${shown - cfg.limit} over the limit`;
		dia.append(el("i", "", `+${shown - cfg.limit}`));
		line.append(dia);
	}
	if (cfg && row.confidence === "ok" && shown >= cfg.remind_at) { // 5 or more over: worth a printed reminder
		remind = el("a", "remind", "Print reminder"); // a one-page Word file to hand to the driver
		remind.href = "/reminder/" + row.snapshot;
		remind.download = ""; // the Pi names the file
		remind.title = "Download a friendly speed reminder with this picture, to print and hand to the driver";
	}
	info.append(line, el("div", "pass-when", fmtTime(row.time)));
	const cond = conditions(row);
	if (cond) info.append(el("div", "pass-cond", cond));
	if (row.speed_min && row.speed_max) {
		const range = el("div", "range", `min ${row.speed_min} · peak ${row.speed_max}`);
		range.title = "Slowest and fastest half second of the pass; the big number is the average";
		info.append(range);
	}
	if (row.confidence === "low") info.append(el("span", "tag", "low confidence"));
	if (remind) info.append(remind);
	li.append(a, info);
	return li;
}

let rowsShown = [];

// ---------- gallery: every pass that still has its picture ----------
const gal = { page: 1 };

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
		gal.page = data.page;
		$("gal-list").replaceChildren(...data.rows.map((row) => detItem(row, false, "/thumb/" + row.snapshot)));
		$("gal-empty").hidden = data.total > 0;
		$("gal-count").textContent = `Page ${data.page} of ${data.pages}, ${data.total} ${data.total === 1 ? "picture" : "pictures"}`;
		$("gal-prev").disabled = data.page <= 1;
		$("gal-next").disabled = data.page >= data.pages;
	} catch (err) {
		$("gal-count").textContent = "Could not load the gallery.";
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

function addDetection(row, isNew) {
	rowsShown.unshift(row);
	rowsShown = rowsShown.slice(0, RECENT_N);
	const list = $("dets");
	list.prepend(detItem(row, isNew));
	while (list.children.length > RECENT_N) list.lastChild.remove();
	$("dets-empty").hidden = true;
	$("btn-clear-dets").hidden = false;
}

function emptyList() {
	rowsShown = [];
	$("dets").replaceChildren();
	$("dets-empty").hidden = false;
	$("btn-clear-dets").hidden = true;
}

$("btn-clear-dets").onclick = async () => {
	if (!confirm("Clear the recent passes list? Nothing is deleted: every pass stays in the log, the snapshots and the speeder report.")) return;
	try {
		const r = await fetch("/api/detections/clear", {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({ confirm: true }),
		});
		if (!r.ok) throw new Error(r.status);
		const { cleared } = await r.json();
		emptyList();
		showMsg(`Cleared ${cleared} pass${cleared === 1 ? "" : "es"} from the list. They're still in the log and the report.`);
	} catch (err) {
		showMsg("Could not clear the list. Check that the camera is running.", true);
	}
};

// ---------- Pi panel: health, timezone, restart, reboot ----------
let piTimer = null;

function fmtUptime(sec) {
	if (sec == null) return "--";
	const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
	return d ? `${d} d ${h} h` : h ? `${h} h ${m} min` : `${m} min`;
}

function healthRows(h) {
	const tempCls = h.temp_c == null ? "" : h.temp_c >= 80 ? "bad" : h.temp_c >= 70 ? "warn" : "good";
	const powerCls = h.power === "ok" ? "good" : h.power.endsWith("now") ? "bad" : "warn";
	const thr = h.throttle || { now: [], since_boot: [] };
	const wifi = h.wifi ? `${h.wifi.signal_dbm} dBm (quality ${h.wifi.quality}/70)` : "--";
	return [
		["Power", h.power === "ok" ? "OK" : h.power, powerCls],
		["CPU temperature", h.temp_c == null ? "--" : `${h.temp_c.toFixed(1)} °C`, tempCls],
		["CPU speed", h.arm_mhz ? `${h.arm_mhz} MHz${h.arm_mhz < 1500 ? " (slowed down)" : ""}` : "--", h.arm_mhz && h.arm_mhz < 1500 ? "warn" : ""],
		["Core voltage", h.core_volts == null ? "--" : `${h.core_volts.toFixed(2)} V`, ""],
		["Limits hit now", thr.now.length ? thr.now.join(", ") : "none", thr.now.length ? "bad" : "good"],
		["Limits hit since boot", thr.since_boot.length ? thr.since_boot.join(", ") : "none", thr.since_boot.length ? "warn" : "good"],
		["Up for", fmtUptime(h.uptime_s), ""],
		["Load (1/5/15 min)", h.load ? h.load.join(" / ") : "--", ""],
		["Memory free", h.mem_available_mb ? `${h.mem_available_mb} of ${h.mem_total_mb} MB` : "--", ""],
		["Disk free", `${h.disk_free_gb} of ${h.disk_total_gb} GB`, ""],
		["Wi-Fi signal", wifi, ""],
		["Timezone", h.timezone || "--", ""],
	];
}

function renderHealth(h) {
	const dl = $("pi-health");
	dl.replaceChildren();
	for (const [k, v, cls] of healthRows(h)) {
		const dd = el("dd", cls, v);
		dl.append(el("dt", "", k), dd);
	}
	$("pi-checked").textContent = "checked " + new Date(h.checked * 1000).toLocaleTimeString();
	const tab = $("st-health");
	if (h.status === "ok") {
		tab.textContent = "PI OK";
	} else if (h.power === "under-voltage now") {
		tab.textContent = "PI: LOW POWER";
	} else if (h.temp_c != null && h.temp_c >= 80) {
		tab.textContent = `PI: HOT ${Math.round(h.temp_c)} °C`;
	} else if (h.status === "problem") {
		tab.textContent = "PI: SLOWED DOWN";
	} else {
		tab.textContent = "PI: CHECK POWER";
	}
	tab.className = "tab tab-btn " + (h.status === "ok" ? "ok" : h.status === "warning" ? "warn" : "bad");
	const sel = $("pi-tz");
	if (h.timezone && sel.dataset.loaded && document.activeElement !== sel) sel.value = h.timezone;
}

async function fetchHealth() {
	try {
		const h = await (await fetch("/api/health")).json();
		renderHealth(h);
		return h;
	} catch (err) {
		$("st-health").textContent = "PI: NOT REACHABLE";
		$("st-health").className = "tab tab-btn bad";
		return null;
	}
}

async function loadTimezones(current) {
	const sel = $("pi-tz");
	if (sel.dataset.loaded) return;
	const zones = await (await fetch("/api/timezones")).json();
	sel.replaceChildren(...zones.map((z) => new Option(z, z)));
	sel.dataset.loaded = "1";
	if (current) sel.value = current;
}

async function togglePi(show) {
	const panel = $("pi-panel");
	panel.hidden = show === undefined ? !panel.hidden : !show;
	clearInterval(piTimer);
	if (panel.hidden) return;
	const h = await fetchHealth();
	loadTimezones(h && h.timezone).catch(() => showMsg("Could not load the timezone list.", true));
	piTimer = setInterval(fetchHealth, 5000);
	panel.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

async function systemAction(path, body, okText) {
	try {
		const r = await fetch(path, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify(body),
		});
		const data = await r.json();
		if (!r.ok) return showMsg(data.error || "The Pi refused that.", true);
		showMsg(okText);
	} catch (err) {
		showMsg("Could not reach the Pi.", true);
	}
}

$("btn-pi").onclick = () => togglePi();
$("st-health").onclick = () => togglePi(true);

$("btn-tz").onclick = () => {
	const tz = $("pi-tz").value;
	if (!confirm(`Set the Pi's timezone to ${tz}? The camera restarts to use it.`)) return;
	systemAction("/api/system/timezone", { timezone: tz }, `Timezone set to ${tz}. The camera is restarting; this page reconnects by itself.`);
};

$("btn-restart").onclick = () => {
	if (!confirm("Restart the camera service? The live view drops for a few seconds.")) return;
	systemAction("/api/system/restart", { confirm: true }, "Restarting the camera service. This page reconnects by itself.");
};

$("btn-reboot").onclick = () => {
	if (!confirm("Reboot the Pi? The camera is offline for about a minute.")) return;
	systemAction("/api/system/reboot", { confirm: true }, "Rebooting the Pi. This page reconnects when it's back, in about a minute.");
};

setInterval(() => { if ($("pi-panel").hidden) fetchHealth(); }, 15000);
// the per-hour rate drifts as time passes, and "today" rolls over at midnight
setInterval(async () => {
	try { setSummary(await (await fetch("/api/summary")).json(), false); } catch (err) { /* offline; the overlay shows it */ }
}, 60000);

// ---------- camera overlay (browser only; snapshots stay clean) ----------
function osdTime(iso) {
	const [d, t] = String(iso).split("T");
	const [y, m, dd] = (d || "").split("-");
	return y && t ? `${m}-${dd}-${y}  ${t}` : "--";
}

function renderStatus(s) {
	$("osd-fps").textContent = `${Math.round(s.fps)} FPS · ${s.objects} MOVING`;
	if (s.time) $("osd-time").textContent = osdTime(s.time);
	const w = s.weather;
	$("osd-weather").hidden = !w;
	if (w) $("osd-weather").textContent = `${w.temp == null ? "" : `${Math.round(w.temp)}${w.temp_unit} `}${w.label}`;
}

function setLink(up) {
	$("osd-rec").textContent = up ? "● REC" : "○ NO LINK";
	$("osd-rec").className = up ? "rec" : "rec nolink";
}

// ---------- live connection ----------
function connect() {
	const es = new EventSource("/api/events");
	es.onopen = () => setLink(true);
	es.onerror = () => setLink(false);
	es.addEventListener("status", (e) => renderStatus(JSON.parse(e.data)));
	es.addEventListener("detection", (e) => {
		const row = JSON.parse(e.data);
		addDetection(row, true);
		ledShowPass(row);
	});
	es.addEventListener("cleared", emptyList); // cleared from this or another open page
	es.addEventListener("summary", (e) => setSummary(JSON.parse(e.data), true));
}

img.addEventListener("error", () => setTimeout(() => (img.src = "/stream.mjpg?" + Date.now()), 2000));
window.addEventListener("resize", resizeCanvas);
new ResizeObserver(resizeCanvas).observe(canvas);

(async function init() {
	try {
		cfg = await (await fetch("/api/config")).json();
		const rows = await (await fetch(`/api/detections?n=${RECENT_N}`)).json();
		rows.reverse().forEach((r) => addDetection(r, false));
		setSummary(await (await fetch("/api/summary")).json(), false);
		fillGalleryFilters();
		await loadGalleryDays();
		loadGallery();
	} catch (err) {
		showMsg("Could not load the camera settings.", true);
	}
	setMode("view");
	connect();
	fetchHealth();
})();
