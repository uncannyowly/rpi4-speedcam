"use strict";
// Remove and Undo on the Gallery page, one pass at a time: the Remove button on each card and in the
// pass window. A removed pass leaves the gallery, the counts and the report; its picture is kept out
// of sight for 30 days, so Undo brings it back. Loaded after gallery.js and before cars.js, whose
// cards carry the button.

const REMOVE_TIP = "Takes this pass out of the gallery, counts and report. The picture is deleted for good after 30 days.";
const removedNow = new Map(); // snapshot -> row: removed on this page view, a placeholder until the gallery reloads

function removedText(row) {
	return `Removed: ${toShown(Number(row.speed_mps))} ${unitNow()} at ${fmtTime(row.time)}.`;
}

async function passPost(path, snapshot) { // throws the server's reason
	const r = await fetch("/api/passes/" + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ snapshot }) });
	if (r.ok) return;
	const data = (await r.json().catch(() => null)) || {};
	throw new Error(data.error || "That didn't go through. Try again.");
}

const cardOf = (snapshot) => [...$("gal-list").children].find((li) => li.dataset.snapshot === snapshot); // its card, if on show

async function tallyAgain() { // the Repeat cars list and the bar's tally count the pass, or stop counting it
	await refreshCars();
	drawBar(gal.mode);
}

function removeButton(row) {
	const b = el("button", "small remove-btn", "Remove");
	b.type = "button";
	b.title = REMOVE_TIP;
	b.addEventListener("click", async () => {
		b.disabled = true;
		if (!(await removePass(row))) b.disabled = false; // refused: the card stays
	});
	return b;
}

async function removePass(row) { // true when it's removed
	try {
		await passPost("remove", row.snapshot);
	} catch (err) {
		say(err.message);
		return false;
	}
	removedNow.set(row.snapshot, row);
	const card = cardOf(row.snapshot);
	if (card) card.replaceWith(removedCard(row));
	tallyAgain();
	return true;
}

function removedCard(row) { // what a removed pass's card shrinks to, with Undo
	const li = el("li", "removed");
	li.dataset.snapshot = row.snapshot;
	const undo = el("button", "small", "Undo");
	undo.type = "button";
	undo.title = "Put this pass back in the gallery, counts and report";
	undo.addEventListener("click", async () => {
		undo.disabled = true;
		try {
			await passPost("restore", row.snapshot);
		} catch (err) {
			undo.disabled = false;
			say(err.message);
			return;
		}
		removedNow.delete(row.snapshot); // first: galleryCard draws a placeholder for a pass still in it
		li.replaceWith(galleryCard(row, gal.mode));
		tallyAgain();
	});
	li.append(el("span", "", removedText(row)), undo);
	return li;
}
