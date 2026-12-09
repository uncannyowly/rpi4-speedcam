// Loads static/cars.js in Node with a stand-in page and evaluates each expression given on the
// command line against it, printing the results as a JSON list. Only for cars.js's pure helpers.
// usage: node cars_harness.mjs <path to cars.js> <expression>...
import fs from "node:fs";
import vm from "node:vm";

const [script, ...expressions] = process.argv.slice(2);

class Element {
	constructor(id) {
		Object.assign(this, { id, value: "", hidden: false, textContent: "", disabled: false, children: [], listeners: {}, style: {} });
	}
	append(...kids) { this.children.push(...kids); }
	replaceChildren(...kids) { this.children = kids; }
	addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
	scrollIntoView() {}
}

const elements = {};
const shown = []; // the modes galleryShow was asked for
const ctx = vm.createContext({
	$: (id) => (elements[id] ||= new Element(id)),
	fetch: () => new Promise(() => {}), // never answers: only the helpers are under test
	document: { createElement: (tag) => new Element(tag) },
	Option: class { constructor(text, value) { Object.assign(this, { text, value: String(value) }); } },
	URLSearchParams, JSON, Map, Number, String, Math,
	// from cards.js and gallery.js, which aren't loaded here
	fmtTime: (iso) => iso,
	onPlainClick: () => {},
	shown,
	galleryShow: (mode) => shown.push(mode),
});
vm.runInContext(fs.readFileSync(script, "utf8"), ctx);
console.log(JSON.stringify(expressions.map((e) => vm.runInContext(e, ctx))));
