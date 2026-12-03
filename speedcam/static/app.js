"use strict";

const W = 1280, H = 960;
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
	ctx.font = `${13 * devicePixelRatio}px system-ui, sans-serif`;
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
$("btn-settings").onclick = () => {
	const f = $("settings-form");
	f.hidden = !f.hidden;
	if (!f.hidden) fillSettings();
};

function fillSettings() {
	const s = cfg.settings;
	$("set-unit").value = s.unit;
	$("set-fps").value = s.fps;
	$("set-stream").value = s.stream_fps;
	$("set-min").value = s.min_object_px;
	$("set-sens").value = s.sensitivity;
	$("set-sens-val").textContent = s.sensitivity;
	$("set-minspeed-unit").textContent = s.unit;
	$("set-minspeed").value = +(s.min_log_speed_mps * TO_UNIT[s.unit]).toFixed(1);
}

$("set-sens").oninput = () => ($("set-sens-val").textContent = $("set-sens").value);
$("set-unit").onchange = () => {
	const old = $("set-minspeed-unit").textContent, unit = $("set-unit").value;
	const mps = Number($("set-minspeed").value) / TO_UNIT[old];
	$("set-minspeed-unit").textContent = unit;
	$("set-minspeed").value = +(mps * TO_UNIT[unit]).toFixed(1);
};

$("settings-form").onsubmit = async (e) => {
	e.preventDefault();
	const unit = $("set-unit").value;
	const settings = {
		unit,
		fps: Number($("set-fps").value),
		stream_fps: Number($("set-stream").value),
		min_object_px: Number($("set-min").value),
		sensitivity: Number($("set-sens").value),
		min_log_speed_mps: Number($("set-minspeed").value) / TO_UNIT[unit],
	};
	if (await post({ settings }, "Settings saved.")) $("settings-form").hidden = true;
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
		renderSigns(); // the unit may have changed
		showMsg(okText);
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

// ---------- speed signs and since-boot counter ----------
let summary = null;

const SIGNS = [
	["avg", "avg_mps", "Average speed", "over"],
	["min", "min_mps", "Slowest speed", "slowest half second of"],
	["top", "max_mps", "Top speed", "fastest half second of"],
];

function bump(id) {
	const face = $(id);
	face.classList.remove("wobble");
	void face.offsetWidth; // restart the animation
	face.classList.add("wobble");
}

function renderSigns(wobble = false) {
	const unit = cfg ? cfg.settings.unit : "mph";
	const s = summary || {};
	document.querySelectorAll(".sign-unit-text").forEach((el) => (el.textContent = unit.toUpperCase()));
	for (const [key, field, name, how] of SIGNS) {
		const v = s[field] == null ? null : s[field] * TO_UNIT[unit];
		const num = $(`${key}-num`);
		const before = num.textContent;
		num.textContent = v == null ? "--" : Math.round(v);
		const passes = `${s.count} pass${s.count === 1 ? "" : "es"}`;
		const label = v == null
			? `${name}: no passes logged yet`
			: key === "avg"
				? `${name} ${v.toFixed(1)} ${unit} over ${passes} (low-confidence passes left out)`
				: `${name} ${v.toFixed(1)} ${unit}: the ${how} any of ${passes}`;
		$(`${key}-sign`).setAttribute("aria-label", label);
		$(`${key}-sign`).title = label;
		if (wobble && num.textContent !== before) bump(`${key}-face`);
	}
	if (s.since_boot != null) {
		$("st-count").textContent = `${s.since_boot} vehicle${s.since_boot === 1 ? "" : "s"} since boot`;
		$("st-rate").textContent = s.per_hour == null ? "-- per hour" : `${s.per_hour} per hour`;
	}
	if (s.boot_time) {
		const b = new Date(s.boot_time);
		$("st-boot").textContent = "booted " + fmtTime(s.boot_time);
		$("st-boot").title = `The Pi booted ${b.toLocaleString()}`;
	}
}

function setSummary(s, wobble) {
	summary = s;
	renderSigns(wobble);
}

// ---------- detections ----------
function fmtTime(iso) {
	const d = new Date(iso);
	if (isNaN(d)) return iso;
	const sameDay = d.toDateString() === new Date().toDateString();
	return sameDay ? d.toLocaleTimeString() : d.toLocaleString();
}

function detItem(row, isNew) {
	const li = document.createElement("li");
	if (isNew) li.className = "new";
	const a = document.createElement("a");
	a.href = "/" + row.snapshot;
	a.target = "_blank";
	const im = document.createElement("img");
	im.loading = "lazy";
	im.alt = `Snapshot at ${row.speed} ${row.unit}`;
	im.src = "/" + row.snapshot;
	a.append(im);
	const info = document.createElement("div");
	const sp = document.createElement("span");
	sp.className = "speed";
	sp.textContent = `${row.speed} ${row.unit}`;
	const dir = document.createElement("span");
	dir.className = "dir";
	dir.textContent = row.direction;
	info.append(sp, dir);
	if (row.speed_min && row.speed_max) {
		const range = document.createElement("div");
		range.className = "range";
		range.textContent = `min ${row.speed_min} · peak ${row.speed_max}`;
		range.title = "Slowest and fastest half second of the pass; the big number is the average";
		info.append(range);
	}
	const when = document.createElement("div");
	when.className = "muted";
	when.textContent = fmtTime(row.time);
	info.append(when);
	if (row.confidence === "low") {
		const tag = document.createElement("span");
		tag.className = "tag";
		tag.textContent = "low confidence";
		info.append(tag);
	}
	li.append(a, info);
	return li;
}

function addDetection(row, isNew) {
	const list = $("dets");
	list.prepend(detItem(row, isNew));
	while (list.children.length > 50) list.lastChild.remove();
	$("dets-empty").hidden = true;
	$("btn-clear-dets").hidden = false;
}

function emptyList() {
	$("dets").replaceChildren();
	$("dets-empty").hidden = false;
	$("btn-clear-dets").hidden = true;
}

$("btn-clear-dets").onclick = async () => {
	if (!confirm("Delete every logged detection and its snapshot? This cannot be undone.")) return;
	try {
		const r = await fetch("/api/detections/clear", {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({ confirm: true }),
		});
		if (!r.ok) throw new Error(r.status);
		const { cleared } = await r.json();
		emptyList();
		showMsg(`Cleared ${cleared} detection${cleared === 1 ? "" : "s"}.`);
	} catch (err) {
		showMsg("Could not clear the detections. Check that the camera is running.", true);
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
		const dt = document.createElement("dt");
		dt.textContent = k;
		const dd = document.createElement("dd");
		dd.textContent = v;
		if (cls) dd.className = cls;
		dl.append(dt, dd);
	}
	$("pi-checked").textContent = "checked " + new Date(h.checked * 1000).toLocaleTimeString();
	const chip = $("st-health");
	if (h.status === "ok") {
		chip.textContent = "Pi OK";
	} else if (h.power === "under-voltage now") {
		chip.textContent = "Pi: under-voltage";
	} else if (h.temp_c != null && h.temp_c >= 80) {
		chip.textContent = `Pi: hot ${Math.round(h.temp_c)} °C`;
	} else if (h.status === "problem") {
		chip.textContent = "Pi: slowed down";
	} else {
		chip.textContent = "Pi: check power";
	}
	chip.className = "chip chip-btn " + (h.status === "ok" ? "ok" : h.status === "warning" ? "warn" : "bad");
	const sel = $("pi-tz");
	if (h.timezone && sel.dataset.loaded && document.activeElement !== sel) sel.value = h.timezone;
}

async function fetchHealth() {
	try {
		const h = await (await fetch("/api/health")).json();
		renderHealth(h);
		return h;
	} catch (err) {
		$("st-health").textContent = "Pi: not reachable";
		$("st-health").className = "chip chip-btn bad";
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
// the per-hour rate drifts as time passes even with no new vehicles
setInterval(async () => {
	try { setSummary(await (await fetch("/api/summary")).json(), false); } catch (err) { /* offline; SSE shows it */ }
}, 60000);

// ---------- live connection ----------
function connect() {
	const es = new EventSource("/api/events");
	es.onopen = () => {
		$("st-conn").textContent = "live";
		$("st-conn").className = "chip live";
	};
	es.onerror = () => {
		$("st-conn").textContent = "reconnecting";
		$("st-conn").className = "chip down";
	};
	es.addEventListener("status", (e) => {
		const s = JSON.parse(e.data);
		$("st-fps").textContent = `${Math.round(s.fps)} fps`;
		$("st-obj").textContent = `${s.objects} moving`;
	});
	es.addEventListener("detection", (e) => addDetection(JSON.parse(e.data), true));
	es.addEventListener("cleared", emptyList); // cleared from this or another open page
	es.addEventListener("summary", (e) => setSummary(JSON.parse(e.data), true));
}

img.addEventListener("error", () => setTimeout(() => (img.src = "/stream.mjpg?" + Date.now()), 2000));
window.addEventListener("resize", resizeCanvas);
new ResizeObserver(resizeCanvas).observe(canvas);

(async function init() {
	try {
		cfg = await (await fetch("/api/config")).json();
		const rows = await (await fetch("/api/detections?n=50")).json();
		rows.reverse().forEach((r) => addDetection(r, false));
		setSummary(await (await fetch("/api/summary")).json(), false);
	} catch (err) {
		showMsg("Could not load the camera settings.", true);
	}
	setMode("view");
	connect();
	fetchHealth();
})();
