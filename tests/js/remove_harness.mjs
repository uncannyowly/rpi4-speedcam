// Runs static/remove.js in Node with a stand-in page, a fetch that answers from a list, and stand-ins
// for what cards.js, gallery.js and cars.js give it, then prints what the page shows as JSON.
// Scenarios: text (removedText), remove-ok (Remove on a card, then Undo, both answered 200),
// remove-refused (Remove answered 409).
// usage: node remove_harness.mjs <path to remove.js> <text | remove-ok | remove-refused>
import fs from "node:fs";
import vm from "node:vm";

const [script, scenario] = process.argv.slice(2);

class Element {
	constructor(tag) {
		Object.assign(this, { tag, className: "", textContent: "", title: "", type: "", hidden: false, disabled: false,
			dataset: {}, children: [], parent: null, listeners: {} });
	}
	append(...kids) {
		for (const k of kids) k.parent = this;
		this.children.push(...kids);
	}
	replaceChildren(...kids) {
		for (const k of kids) k.parent = this;
		this.children = kids;
	}
	replaceWith(other) {
		const kids = this.parent.children;
		kids[kids.indexOf(this)] = other;
		other.parent = this.parent;
		this.parent = null;
	}
	addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
	click() { return Promise.all((this.listeners.click || []).map((fn) => fn())); }
	get text() { return this.textContent + this.children.map((k) => k.text).join(""); }
}

function el(tag, cls, text) {
	const e = new Element(tag);
	if (cls) e.className = cls;
	if (text != null) e.textContent = String(text);
	return e;
}

const elements = {}, requests = [], said = [], answers = [];
let refreshed = 0, barDrawn = 0;
const ctx = vm.createContext({
	$: (id) => (elements[id] ||= new Element("#" + id)),
	el,
	fetch: async (url, opts = {}) => {
		requests.push({ url, method: opts.method || "GET", type: (opts.headers || {})["Content-Type"], body: opts.body ? JSON.parse(opts.body) : null });
		const { status, body } = answers.shift();
		return { ok: status < 400, status, json: async () => body };
	},
	toShown: (mps) => Math.round(mps * 2.2369363),
	unitNow: () => "mph",
	fmtTime: () => "12:55 PM",
	say: (text) => said.push(text),
	refreshCars: async () => { refreshed++; },
	drawBar: () => { barDrawn++; },
	gal: { mode: {} },
	galleryCard: (row) => { // as cars.js's cards: the pass's snapshot on the card, and a Remove button
		const li = el("li", "card", `card ${row.snapshot}`);
		li.dataset.snapshot = row.snapshot;
		li.append(ctx.removeButton(row));
		return li;
	},
	JSON, Map, Number, String, Math, Promise,
});
vm.runInContext(fs.readFileSync(script, "utf8"), ctx);

const rows = [
	{ snapshot: "snaps/2026-12-09/125528_566584_2401.jpg", speed_mps: "16.808", time: "2026-12-09T12:55:28" },
	{ snapshot: "snaps/2026-12-09/130014_036359_2407.jpg", speed_mps: "12.100", time: "2026-12-09T13:00:14" },
];
const list = ctx.$("gal-list");
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
const shown = () => list.children.map((li) => ({ cls: li.className, snapshot: li.dataset.snapshot, text: li.text }));
const remembered = () => vm.runInContext("[...removedNow.keys()]", ctx);
function find(e, label) { // the button with this label in e
	if (e.tag === "button" && e.textContent === label) return e;
	for (const k of e.children) {
		const f = find(k, label);
		if (f) return f;
	}
	return null;
}

let out;
if (scenario === "text") {
	out = vm.runInContext('removedText({speed_mps: "16.808", time: "2026-12-09T12:55:28"})', ctx);
} else {
	list.replaceChildren(...rows.map((r) => ctx.galleryCard(r)));
	const before = [...list.children];
	const remove = find(before[0], "Remove");
	const button = { cls: remove.className, title: remove.title };
	if (scenario === "remove-ok") {
		answers.push({ status: 200, body: { removed: rows[0].snapshot } }, { status: 200, body: { restored: rows[0].snapshot } });
		await remove.click();
		await settle();
		const removed = { list: shown(), remembered: remembered(), sameOther: list.children[1] === before[1], refreshed, barDrawn };
		await find(list.children[0], "Undo").click();
		await settle();
		out = { removed, undone: { list: shown(), remembered: remembered(), refreshed, barDrawn }, requests, said, button };
	} else if (scenario === "remove-refused") {
		answers.push({ status: 409, body: { error: "That pass is already removed." } });
		await remove.click();
		await settle();
		out = { list: shown(), same: list.children.every((li, i) => li === before[i]), enabled: !remove.disabled,
			remembered: remembered(), refreshed, requests, said, button };
	} else {
		throw new Error(`unknown scenario ${scenario}`);
	}
}
console.log(JSON.stringify(out));
