// Runs static/gallery.js in Node with a stand-in page and a fetch whose replies the script
// below releases by hand, to see what the Gallery shows when a reply for an older filter
// arrives after the reply for the newer one.
// usage: node gallery_harness.mjs <path to gallery.js> <late-ok | late-error>
import fs from "node:fs";
import vm from "node:vm";

const [script, scenario] = process.argv.slice(2);

class Option {
	constructor(text, value) {
		this.text = text;
		this.value = String(value);
	}
}

class Element {
	constructor(id) {
		Object.assign(this, { id, value: "", hidden: false, textContent: "", disabled: false, children: [], listeners: {} });
	}
	append(...kids) {
		this.children.push(...kids);
		if (this.value === "" && kids[0] instanceof Option) this.value = kids[0].value; // a select shows its first option
	}
	replaceChildren(...kids) {
		this.children = kids;
		if (kids[0] instanceof Option && !kids.some((k) => k.value === this.value)) this.value = kids[0].value;
	}
	addEventListener(type, fn) {
		(this.listeners[type] ||= []).push(fn);
	}
	fire(type) {
		for (const fn of this.listeners[type] || []) fn();
	}
	scrollIntoView() {}
}

const elements = {};
const $ = (id) => (elements[id] ||= new Element(id));
// the page's own defaults (gallery.html)
$("gal-day").value = "2026-12-04";
$("gal-speed").value = "0";
$("gal-per").value = "25";

const requests = [];
const fetch = (url) => new Promise((resolve) => requests.push({ url, resolve, taken: false }));
function take(prefix) {
	const req = requests.find((r) => !r.taken && r.url.startsWith(prefix));
	if (!req) throw new Error(`no request for ${prefix}; saw ${requests.map((r) => r.url).join(", ")}`);
	req.taken = true;
	return req;
}
const answer = (req, body, ok = true) => req.resolve({ ok, status: ok ? 200 : 500, json: async () => body });
async function settle() {
	for (let i = 0; i < 10; i++) await new Promise((resolve) => setImmediate(resolve));
}

vm.runInContext(fs.readFileSync(script, "utf8"), vm.createContext({
	$, fetch, Option, URLSearchParams, Date, cfg: null,
	unitNow: () => "mph",
	detItem: (row) => ({ snapshot: row.snapshot }),
}));
await settle();
answer(take("/api/config"), { limit: 25, remind_at: 30 });
await settle();
answer(take("/api/gallery/days"), ["2026-12-04"]);
await settle();
const older = take("/api/gallery?"); // still on its way when the filter changes
$("gal-speed").value = "30";
$("gal-speed").fire("change");
await settle();
const newer = take("/api/gallery?");
answer(newer, { page: 1, pages: 1, total: 1, rows: [{ snapshot: "new.jpg" }] });
await settle();
if (scenario === "late-error") answer(older, null, false);
else answer(older, { page: 1, pages: 1, total: 2, rows: [{ snapshot: "old1.jpg" }, { snapshot: "old2.jpg" }] });
await settle();

console.log(JSON.stringify({
	cards: $("gal-list").children.map((card) => card.snapshot),
	count: $("gal-count").textContent,
	asked: [older.url, newer.url],
}));
