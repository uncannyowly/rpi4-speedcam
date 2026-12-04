// The Pi's report page toolbar: print, and publish the public site now.
"use strict";

const $ = (id) => document.getElementById(id);
const statusEl = $("publish-status");

$("btn-print").onclick = () => window.print();

function showStatus(s) {
	if (s.running) {
		statusEl.textContent = "Publishing...";
		return;
	}
	if (!s.last) {
		statusEl.textContent = s.target ? "Not published yet." : "Set a publish target in Settings to publish.";
		return;
	}
	const when = new Date(s.last.at).toLocaleString();
	statusEl.textContent = `${s.last.ok ? "Last publish" : "Last publish failed"} (${when}): ${s.last.detail}`;
}

async function refresh() {
	try {
		const s = await (await fetch("/api/report/status")).json();
		showStatus(s);
		return s;
	} catch (err) {
		statusEl.textContent = "Can't reach the camera.";
		return null;
	}
}

$("btn-publish").onclick = async () => {
	if (!confirm("Publish the speeder report (last 7 days, last 30 days and every month) to the public page now?")) return;
	const r = await fetch("/api/report/publish", {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify({ confirm: true }),
	});
	const body = await r.json().catch(() => ({}));
	if (!r.ok) {
		statusEl.textContent = body.error || `Publishing failed (error ${r.status}).`;
		return;
	}
	statusEl.textContent = "Publishing...";
	const poll = setInterval(async () => {
		const s = await refresh();
		if (s && !s.running) clearInterval(poll);
	}, 2000);
};

refresh();
