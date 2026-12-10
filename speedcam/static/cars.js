"use strict";
// Repeat cars on the Gallery page: the pass window, look-alikes with their Same car boxes, flags on
// the cards, the Car filter and the Repeat cars list. Loaded after gallery.js, which finds
// galleryCard and galleryLoaded on globalThis, and after remove.js, whose Remove button every card
// carries. Car names are typed on this page, so they only ever reach it as text.

const cars = {
	list: [], // the named cars from /api/cars, as the list shows them
	byId: new Map(),
	asked: 0, // numbers each /api/cars request, so only the newest reply is drawn
	unit: null, // the unit the list was drawn in (the settings arrive after the first draw)
	rows: [], // the passes on show
	bar: null, // the pass whose look-alikes are on show (its row)
	ref: null, // the pass whose picture heads the bar
	win: null, // the pass in the window
};
const NO_CARS = "No repeat cars yet. Open a picture and use Find similar to start one.";

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

function tallyText(car) {
	return `${car.name}: ${plural(car.passes, "pass", "passes")}, ${car.speeding} speeding`;
}

const STATE_TEXT = {
	waiting: "Getting this car ready. The camera does it when the road is empty.",
	busy: "The road is busy. Searching as soon as it's empty.",
	small: "This picture is too small to match.",
	unknown: "This picture is gone.",
};

function stateText(data) { // what a look-alike search's reply means, in a line ("" when there's nothing to say)
	if (STATE_TEXT[data.state]) return STATE_TEXT[data.state];
	const n = data.missing || 0;
	return n ? `${n} older ${n === 1 ? "picture isn't" : "pictures aren't"} searched yet.` : "";
}

// A look-alike's Same car control, from its car and the searched pass's car (barCar)
function sameCarState(rowCar, barCar) {
	if (!rowCar) return "free"; // in no car: a box that ticks it into barCar (or a new car)
	if (!barCar) return "join"; // the searched pass is in no car: a box that joins it to this one
	return rowCar.id === barCar.id ? "in" : "other";
}

// ---------- answers ----------

function say(text) { // the answer to a click, where the eye is
	if ($("car-win").open) $("car-win-msg").textContent = text;
	else if (!$("car-bar").hidden) $("car-msg").textContent = text;
	else if (text) $("gal-count").textContent = text;
}

async function post(path, body) { // resolves to the car ({id, name} or null); throws the server's reason
	const r = await fetch("/api/cars/" + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
	const data = (await r.json().catch(() => null)) || {};
	if (!r.ok) throw new Error(data.error || (r.status === 404 ? STATE_TEXT.unknown : "That didn't go through. Try again."));
	return data.car;
}

const shownRows = () => [...cars.rows, cars.win, cars.bar].filter(Boolean); // the cards, the window, the look-alikes bar

function relabel(snapshot, change) { // the same pass wherever it is on show
	for (const row of shownRows()) if (row.snapshot === snapshot) Object.assign(row, change);
}

function renamed(car) {
	for (const row of shownRows()) {
		if (row.car && row.car.id === car.id) row.car = car;
		if (row.flag && row.flag.id === car.id) row.flag = car;
	}
}

async function act(answer) { // send an answer, then bring the list, the filter and the cards up to date
	let ok = true;
	try {
		await answer();
	} catch (err) {
		ok = false;
		say(err.message);
	}
	if (ok) say("");
	await refreshCars();
	if (ok && !gal.mode.similar) loadGallery(); // the server's view: flags it cleared, a car's passes
	else redrawCards(); // look-alikes stay where they are, so the boxes don't jump about
	if ($("car-win").open) drawWindow();
}

const flagYes = (row) => act(async () => relabel(row.snapshot, { car: await post("tick", { snapshot: row.snapshot, car: row.flag.id, via: "flag" }), flag: null }));
const flagNo = (row) => act(async () => {
	await post("dismiss", { snapshot: row.snapshot, car: row.flag.id });
	relabel(row.snapshot, { flag: null });
});

const notThisCar = (row) => act(async () => {
	await post("untick", { snapshot: row.snapshot });
	relabel(row.snapshot, { car: null });
});

function sameCarChanged(row, state) {
	const bar = cars.bar;
	return act(async () => {
		if (state === "in") {
			await post("untick", { snapshot: row.snapshot });
			relabel(row.snapshot, { car: null });
		} else if (state === "join") { // the searched pass joins this pass's car
			bar.car = await post("tick", { snapshot: bar.snapshot, car: row.car.id });
			relabel(bar.snapshot, { car: bar.car, flag: null });
		} else if (bar.car) {
			relabel(row.snapshot, { car: await post("tick", { snapshot: row.snapshot, car: bar.car.id }), flag: null });
		} else { // a new car: the searched pass joins it too
			const name = $("car-name").value;
			if (!name.trim()) throw new Error("Name this car first.");
			bar.car = await post("tick", { snapshot: row.snapshot, name, query: bar.snapshot });
			relabel(row.snapshot, { car: bar.car, flag: null });
			relabel(bar.snapshot, { car: bar.car, flag: null });
		}
	});
}

// ---------- cards ----------

function flagQuestion(row) {
	const q = el("div", "car-flag");
	const yes = el("button", "small", "Yes"), no = el("button", "small", "No");
	yes.type = no.type = "button";
	yes.title = `Yes, this is ${row.flag.name}`;
	no.title = `No, this isn't ${row.flag.name}: don't ask again`;
	yes.addEventListener("click", () => { yes.disabled = no.disabled = true; flagYes(row); });
	no.addEventListener("click", () => { yes.disabled = no.disabled = true; flagNo(row); });
	q.append(el("span", "", `Looks like ${row.flag.name}?`), yes, no);
	return q;
}

function carTag(car) { // a named car on a card: a click shows all its passes
	const tag = el("button", "tag car-tag", car.name);
	tag.type = "button";
	tag.title = `Show every pass of ${car.name}`;
	tag.addEventListener("click", () => showCar(car.id));
	return tag;
}

function sameCarControl(row) {
	const state = sameCarState(row.car, cars.bar && cars.bar.car);
	if (state === "other") return el("div", "same other", `In ${row.car.name}`);
	const label = el("label", "same");
	const box = el("input");
	box.type = "checkbox";
	box.checked = state === "in";
	box.addEventListener("change", () => {
		box.disabled = true;
		sameCarChanged(row, state);
	});
	label.append(box, el("span", "", state === "join" ? `Same car (${row.car.name})` : "Same car"));
	return label;
}

function lookAlikeCard(row) {
	const li = el("li", "alike");
	const a = el("a", "thumb crop");
	a.href = "/view/" + row.snapshot;
	a.target = "_blank";
	onPlainClick(a, () => openWindow(row));
	const shown = toShown(Number(row.speed_mps));
	const im = el("img");
	im.loading = "lazy";
	im.alt = `A look-alike at ${shown} ${unitNow()}`;
	im.src = "/carcrop/" + row.snapshot;
	a.append(im);
	const line = el("div", "pass-line");
	const dir = el("span", "dir", ARROWS[row.direction] || row.direction);
	if (WAY_NAMES[row.direction]) dir.title = WAY_NAMES[row.direction];
	line.append(el("span", "plate", shown), el("span", "unit", unitNow()), dir);
	const info = el("div");
	info.append(line, el("div", "pass-when", fmtTime(row.time)), sameCarControl(row));
	li.append(a, info);
	return li;
}

function galleryCard(row, mode) { // gallery.js asks for each card; a pass removed on this page view stays a placeholder
	if (removedNow.has(row.snapshot)) return removedCard(row);
	const li = mode.similar ? lookAlikeCard(row)
		: detItem(row, false, "/thumb/" + row.snapshot, { onOpen: openWindow, extra: row.car ? carTag(row.car) : row.flag ? flagQuestion(row) : null });
	li.dataset.snapshot = row.snapshot;
	li.lastChild.append(removeButton(row)); // under the card's text
	return li;
}

function redrawCards() {
	$("gal-list").replaceChildren(...cars.rows.map((row) => galleryCard(row, gal.mode)));
	drawBar(gal.mode);
}

function galleryLoaded(data, mode) { // gallery.js calls this with each reply it shows, before its cards
	cars.rows = data.rows || [];
	$("gal-car").value = mode.car != null ? String(mode.car) : "";
	if (cars.unit && cars.unit !== unitNow()) drawCarList(); // the settings arrived after the list was drawn
	if (mode.similar && cars.bar && data.state === "ready") cars.bar.car = data.car;
	drawBar(mode);
	if (mode.similar && cars.bar) $("car-msg").textContent = data.error ? (data.status === 404 ? STATE_TEXT.unknown : data.error) : stateText(data);
}

// ---------- the window ----------

function openWindow(row) {
	cars.win = row;
	$("car-win-msg").textContent = "";
	drawWindow();
	if (!$("car-win").open) $("car-win").showModal();
}

function drawWindow() {
	const row = cars.win;
	const pic = $("car-win-pic");
	if (pic.dataset.snapshot !== row.snapshot) {
		pic.dataset.snapshot = row.snapshot;
		pic.onerror = () => { // no box to crop to: the whole picture
			pic.onerror = null;
			pic.src = "/thumb/" + row.snapshot;
		};
		pic.src = "/carcrop/" + row.snapshot;
	}
	pic.alt = `The car at ${toShown(Number(row.speed_mps))} ${unitNow()}`;
	const info = passInfo(row);
	if (WAY_NAMES[row.direction]) info.append(el("div", "pass-cond", WAY_NAMES[row.direction]));
	if (row.car) {
		const car = cars.byId.get(row.car.id);
		info.append(el("div", "car-tally", car ? tallyText(car) : row.car.name));
	} else if (row.flag) {
		info.append(flagQuestion(row));
	}
	$("car-win-info").replaceChildren(info);
	$("car-win-full").href = "/view/" + row.snapshot;
	$("car-win-remind").href = "/reminder/" + row.snapshot;
	$("car-win-remind").hidden = !remindable(row);
	$("car-win-not").hidden = !row.car;
	$("car-win-remove").hidden = !cardOf(row.snapshot) || removedNow.has(row.snapshot); // Undo needs its card on show
}

// ---------- the Car filter, the list and the bar ----------

// The bar over a named car's passes or a pass's look-alikes: the car's picture, to keep in mind who
// is being matched, a heading, the car's name (a change renames it) and the way back.
function drawBar(mode) {
	const car = mode.car != null ? cars.byId.get(mode.car) : null;
	$("car-bar").hidden = !(mode.similar ? cars.bar : car);
	if ($("car-bar").hidden) return;
	const ref = mode.similar ? cars.bar.snapshot : car.picture;
	$("car-bar-ref").hidden = !ref;
	if (ref && ref !== cars.ref) {
		$("car-bar-ref").href = "/view/" + ref;
		$("car-bar-pic").src = "/carcrop/" + ref;
	}
	cars.ref = ref;
	const named = mode.similar ? cars.bar.car : car;
	$("car-bar-title").textContent = mode.similar ? `Look-alikes of ${named ? named.name : fmtTime(cars.bar.time)}` : tallyText(car);
	$("car-name-label").textContent = mode.similar ? "Same car as:" : "Name:";
	$("car-more").hidden = Boolean(mode.similar) || !cars.rows.length;
	if (named && document.activeElement !== $("car-name")) $("car-name").value = named.name; // not while typing
}

function showCar(id) { // every pass of a named car, under its picture; null: back to the day's passes
	const mode = id == null ? {} : { car: id };
	cars.bar = null;
	cars.rows = [];
	$("car-msg").textContent = "";
	drawBar(mode);
	galleryShow(mode);
}

function showSimilar(row) {
	const mode = { similar: row.snapshot };
	cars.bar = { ...row, car: row.car || null };
	cars.rows = [];
	$("car-name").value = row.car ? row.car.name : "";
	$("car-msg").textContent = "Searching.";
	drawBar(mode);
	galleryShow(mode);
}

function carRow(car) {
	const b = el("button", "car-row");
	b.type = "button";
	b.title = `Show every pass of ${car.name}`;
	let pic = el("span", "car-pic");
	if (car.picture) {
		pic = el("img", "car-pic");
		pic.loading = "lazy";
		pic.alt = "";
		pic.src = "/carcrop/" + car.picture;
	}
	b.append(pic, el("strong", "", car.name), el("span", "", `${plural(car.passes, "pass", "passes")}, ${car.speeding} speeding`));
	if (car.fastest != null) b.append(el("span", "", `Fastest ${car.fastest} ${unitNow()}`));
	if (car.last_seen) b.append(el("span", "", `Last seen ${fmtTime(car.last_seen)}`));
	if (car.usually) b.append(el("span", "", `Usually ${car.usually}`));
	b.addEventListener("click", () => {
		showCar(car.id);
		$("gallery").scrollIntoView({ block: "start" });
	});
	const li = el("li");
	li.append(b);
	return li;
}

function drawCarList() {
	cars.unit = unitNow();
	$("car-list").replaceChildren(...(cars.list.length ? cars.list.map(carRow) : [el("li", "muted", NO_CARS)]));
}

async function refreshCars() {
	const mine = ++cars.asked;
	try {
		const r = await fetch("/api/cars");
		const data = (await r.json().catch(() => null)) || {};
		if (mine !== cars.asked) return;
		if (!r.ok) throw new Error(data.error || "Repeat cars aren't available.");
		cars.list = data.cars;
		cars.byId = new Map(data.cars.map((c) => [c.id, c]));
		drawCarList();
		$("car-progress").textContent = data.progress || "";
		$("gal-car").replaceChildren(new Option("Any car", ""), ...cars.list.map((c) => new Option(`${c.name} (${c.passes})`, c.id)));
		$("car-names").replaceChildren(...cars.list.map((c) => {
			const o = el("option");
			o.value = c.name;
			return o;
		}));
		if (gal.mode.car != null && !cars.byId.has(gal.mode.car)) showCar(null); // its last pass left it
		else $("gal-car").value = gal.mode.car != null ? String(gal.mode.car) : "";
	} catch (err) {
		if (mine !== cars.asked) return;
		$("car-list").replaceChildren(el("li", "muted", err.message));
		$("car-progress").textContent = "";
	}
}

$("gal-car").addEventListener("change", () => showCar($("gal-car").value === "" ? null : Number($("gal-car").value)));
$("car-back").addEventListener("click", () => showCar(null));
$("car-name").addEventListener("change", () => { // renames the car on show
	const car = gal.mode.similar ? cars.bar && cars.bar.car : cars.byId.get(gal.mode.car);
	if (!car) return; // a new car's name is used by its first Same car tick
	const name = $("car-name").value;
	if (name.split(/\s+/).filter(Boolean).join(" ") === car.name) return;
	act(async () => renamed(await post("rename", { car: car.id, name })));
});
$("car-more").addEventListener("click", () => { // look-alikes of the car, searched with all its passes
	const row = cars.rows.find((r) => r.snapshot === cars.ref) || cars.rows[0];
	if (row) showSimilar(row);
});
$("car-win-find").addEventListener("click", () => {
	const row = cars.win;
	$("car-win").close();
	showSimilar(row);
	$("gallery").scrollIntoView({ block: "start" });
});
$("car-win-not").addEventListener("click", () => notThisCar(cars.win));
onPlainClick($("car-bar-ref"), () => { // the pass's window, or its full picture when it isn't on show
	const row = [cars.bar, ...cars.rows].find((r) => r && r.snapshot === cars.ref);
	if (row) openWindow(row);
	else if (cars.ref) window.open("/view/" + cars.ref, "_blank");
});
$("car-win-remove").addEventListener("click", () => {
	const row = cars.win;
	$("car-win").close();
	removePass(row);
});
$("car-win-close").addEventListener("click", () => $("car-win").close());
$("car-win").addEventListener("close", () => {
	cars.win = null;
	$("car-win-msg").textContent = "";
});
refreshCars();
