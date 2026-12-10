"""python3 -m speedcam.publish nightly|now|page: the report's own process.

All report work (pruning old snapshots, building the static site, crops, the weekly image,
uploading with rsync) runs here, in a separate low-priority process the camera service
starts, so it never competes with capture. The public site is plain files: no scripts,
every link relative, so it works under uncannyowly.com/speeders/ and at a domain root.
"""
from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from pathlib import Path

from .config import Config, load_config
from .correction import factors
from .render import render_report, too_dark, write_crop
from .report import CalendarMonth, Pass, build_report, day_figures, read_passes
from .stamp import STAMP_VERSION, stamp_lines
from .removed import load_removed, purge_removed
from .store import prune_snapshots
from .weekly import last_full_week, render_weekly

SITE = "site"
STATUS = "publish_status.json"
LOCK = "publish.lock"
KEY = Path.home() / ".ssh" / "speedcam_publish"
STATIC = Path(__file__).parent / "static"
ROBOTS = "User-agent: *\nDisallow: /\n"
BUSY = "A publish is already running."
STATE = "site_state.json"  # how many passes the last build saw; the log only ever grows


class SiteError(Exception):
	"""The log can't be trusted right now; the site is left exactly as it was."""


def _now() -> str:
	return datetime.now().isoformat(timespec="seconds")


def _copy_if_changed(src: Path, dst: Path) -> None:
	if dst.exists() and dst.read_bytes() == src.read_bytes():
		return
	dst.parent.mkdir(parents=True, exist_ok=True)
	shutil.copyfile(src, dst)


def ensure_assets(site: Path) -> None:
	"""style.css, fonts/ and robots.txt, copied from the package."""
	site.mkdir(parents=True, exist_ok=True)
	_copy_if_changed(STATIC / "report.css", site / "style.css")
	for f in (STATIC / "fonts").iterdir():
		if f.suffix in (".ttf", ".txt"):
			_copy_if_changed(f, site / "fonts" / f.name)
	if not (site / "robots.txt").exists() or (site / "robots.txt").read_text() != ROBOTS:
		(site / "robots.txt").write_text(ROBOTS)


def _crop_name(p: Pass, unit: str) -> str | None:
	if p.bbox is None or not p.snapshot:
		return None
	snap = Path(p.snapshot)
	# the day folder keeps names unique; the stamp version, unit and correction redraw crops when one changes
	return f"{snap.parent.name}_{snap.stem}-{STAMP_VERSION}-{unit.replace('/', '')}-k{p.factor:.4f}.jpg"


class _Crops:
	"""Writes crops on demand into site/img and remembers which ones a page used."""

	def __init__(self, data_dir: Path, site: Path, unit: str):
		self.data_dir, self.img, self.unit = data_dir, site / "img", unit
		self.used: set[str] = set()

	def path(self, p: Pass) -> Path | None:
		name = _crop_name(p, self.unit)
		if name is None:
			return None
		out = self.img / name
		if not out.exists() and not write_crop(self.data_dir / p.snapshot, p.bbox, out, stamp=stamp_lines(p, self.unit)):
			return None
		self.used.add(name)
		return out

	def url(self, prefix: str):
		return lambda p: (prefix + "img/" + path.name) if (path := self.path(p)) is not None else None


def _dark_check(data_dir: Path) -> Callable[[Pass], bool]:
	"""Whether a pass's picture is too dark to see; each picture is looked at once per build."""
	seen: dict[str, bool] = {}

	def dark(p: Pass) -> bool:
		if not p.snapshot:
			return False
		if p.snapshot not in seen:
			seen[p.snapshot] = too_dark(data_dir / p.snapshot)
		return seen[p.snapshot]
	return dark


def _write(path: Path, text: str) -> None:
	path.parent.mkdir(parents=True, exist_ok=True)
	tmp = path.with_name(path.name + ".tmp")
	tmp.write_text(text, encoding="utf-8")
	os.replace(tmp, path)


def _in(passes: list[Pass], start: date, end: date) -> list[Pass]:
	return [p for p in passes if start <= p.time.date() <= end]


def _month_end(first: date) -> date:
	return (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _first_day(csv_path: Path) -> date | None:
	"""The log's first day (it only ever grows, oldest first), or None for an empty or missing log."""
	try:
		with open(csv_path, newline="", encoding="utf-8-sig", errors="replace") as f:
			for row in csv.DictReader(f):
				try:
					return datetime.fromisoformat(row.get("time") or "").date()
				except ValueError:
					continue  # a damaged line
	except (OSError, csv.Error):
		pass
	return None


def _week_signature(cal_factors: dict[str, float], removed: frozenset[str]) -> str:
	"""What the weekly images were drawn with: the corrections and the removed passes."""
	return json.dumps({"factors": cal_factors, "removed": hashlib.sha1("\n".join(sorted(removed)).encode()).hexdigest()},
		sort_keys=True)


def build_site(data_dir: Path, cfg: Config, today: date, pages_end: date | None = None) -> Path:
	"""pages_end: last day on the 7- and 30-day pages (the nightly run uses yesterday, a whole
	day; "now" uses today). The weekly image always follows `today`'s last full week."""
	data_dir = Path(data_dir)
	pages_end = pages_end or today
	site = data_dir / SITE
	ensure_assets(site)
	s = cfg.settings
	problems: list[str] = []
	passes = read_passes(data_dir / "detections.csv", datetime.min, datetime.max, problems, factors(cfg.cal_checks))
	if problems:
		raise SiteError(" ".join(problems) + " The site was left as it was.")
	state_path = data_dir / STATE
	try:
		before = json.loads(state_path.read_text()).get("passes")
	except (OSError, ValueError, AttributeError):
		before = None
	removed = load_removed(data_dir)
	if isinstance(before, int) and len(passes) < before:  # every row counts here: removing a pass doesn't shrink the log
		raise SiteError(f"The detection log has {len(passes)} passes, fewer than the {before} at the last build, so the "
			f"site was left as it was. If that's expected (a restored log), delete data/{STATE}.")
	logged = len(passes)
	passes = [p for p in passes if p.snapshot not in removed]  # removed from the Gallery: off every page
	crops = _Crops(data_dir, site, s.unit)
	dark = _dark_check(data_dir)
	generated = datetime.now()
	months = sorted({(p.time.year, p.time.month) for p in passes}, reverse=True)
	figures = day_figures(passes, s, date.min, pages_end, dark)  # the calendars' days, up to the pages' last day

	def calendar(month: date, prefix: str) -> CalendarMonth:
		ym = (month.year, month.month)
		earlier, later = [x for x in months if x < ym], [x for x in months if x > ym]
		href = lambda x: f"{prefix}month/{x[0]}-{x[1]:02d}.html"
		return CalendarMonth(month, figures, pages_end, href(max(earlier)) if earlier else None,
			href(min(later)) if later else None)

	def page(path: Path, start: date, end: date, prefix: str, month: date) -> None:
		rep = build_report(_in(passes, start, end), s, start, end, dark)
		nav = [("Last 7 days", prefix + "index.html"), ("Last 30 days", prefix + "30-days.html")]
		archive = [(f"{date(y, m, 1):%B %Y}", f"{prefix}month/{y}-{m:02d}.html") for y, m in months]
		_write(path, render_report(rep, title=s.site_title, calibration=cfg.calibration, cal_checks=cfg.cal_checks,
			image_for=crops.url(prefix), generated=generated, assets=prefix, public=True, nav=nav, archive=archive,
			calendar=calendar(month, prefix)))

	page(site / "index.html", pages_end - timedelta(days=6), pages_end, "", pages_end.replace(day=1))
	page(site / "30-days.html", pages_end - timedelta(days=29), pages_end, "", pages_end.replace(day=1))
	month_pages = set()
	for y, m in months:
		first = date(y, m, 1)
		name = f"{y}-{m:02d}.html"
		page(site / "month" / name, first, _month_end(first), "../", first)
		month_pages.add(name)
	for old in (site / "month").glob("*.html") if (site / "month").exists() else []:
		if old.name not in month_pages:
			old.unlink()

	monday, sunday, label = last_full_week(today)
	week_png = site / "week" / f"{label}.png"
	# each image is drawn once, unless the calibration checks change: then every week is redrawn,
	# because a new check re-corrects every pass (images from before checks carry no file: "{}")
	drawn_with = data_dir / "week_corrections.json"  # kept off the public site
	sig = _week_signature(factors(cfg.cal_checks), removed)  # a removal redraws them too
	redraw = (drawn_with.read_text() if drawn_with.exists() else "{}") != sig
	todo = {label: monday} if not week_png.exists() or redraw else {}
	if redraw:
		for old in (site / "week").glob("????-W??.png") if (site / "week").exists() else []:
			y, w = old.stem.split("-W")
			todo.setdefault(old.stem, date.fromisocalendar(int(y), int(w), 1))
	for name, first in sorted(todo.items()):
		last = first + timedelta(days=6)
		week = _in(passes, first, last)
		if week:
			rep = build_report(week, s, first, last, dark)
			top_dark = rep.top is not None and dark(rep.top)
			render_weekly(rep, title=s.site_title, label=name,
				crop=crops.path(rep.top) if rep.top and not top_dark else None, dark=top_dark,
				out=site / "week" / f"{name}.png")
	if todo or redraw:
		drawn_with.parent.mkdir(parents=True, exist_ok=True)
		drawn_with.write_text(sig)
	images = sorted((site / "week").glob("????-W??.png")) if (site / "week").exists() else []
	if images:
		_copy_if_changed(images[-1], site / "week" / "latest.png")

	for f in crops.img.glob("*.jpg") if crops.img.exists() else []:
		if f.name not in crops.used:
			f.unlink()
	_write(state_path, json.dumps({"passes": logged}))
	return site


def rsync_command(site: Path, target: str, key: Path) -> list[str]:
	cmd = ["rsync", "-a", "--delete", "--chmod=D755,F644"]
	if not target.startswith("/"):
		cmd += ["-e", f"ssh -i {key} -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15"]
	return cmd + [f"{site}/", target]


def publish(site: Path, target: str, key: Path, run=subprocess.run) -> dict:
	try:
		r = run(rsync_command(Path(site), target, Path(key)), capture_output=True, text=True, timeout=600)
	except (OSError, subprocess.TimeoutExpired) as e:
		return {"ok": False, "detail": f"rsync could not run: {e}", "at": _now()}
	if r.returncode == 0:
		return {"ok": True, "detail": f"Published to {target}", "at": _now()}
	lines = [line.strip() for line in (r.stderr or "").splitlines() if line.strip()]
	useful = [line for line in lines if not line.startswith("rsync error:")] or lines
	detail = " / ".join(useful)[:300] or f"rsync exited with code {r.returncode}"
	return {"ok": False, "detail": detail, "at": _now()}


def _status(data_dir: Path, result: dict) -> None:
	path = data_dir / STATUS
	tmp = path.with_name(path.name + ".tmp")
	tmp.write_text(json.dumps(result))
	os.replace(tmp, path)


def run_job(data_dir: Path, config_path: Path, mode: str, today: date | None = None, run=subprocess.run, key: Path = KEY) -> dict:
	data_dir = Path(data_dir)
	data_dir.mkdir(parents=True, exist_ok=True)
	with open(data_dir / LOCK, "w") as lock:
		try:
			fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
		except BlockingIOError:
			return {"ok": False, "detail": BUSY, "at": _now(), "mode": mode}
		try:
			cfg = load_config(config_path)
			s = cfg.settings
			if mode == "nightly":
				prune_snapshots(data_dir, s, datetime.now(), factors(cfg.cal_checks))
				purge_removed(data_dir, datetime.now())  # removed pictures 30 days on
			today = today or date.today()
			# at 00:15 "today" is 15 minutes old; the nightly pages end on yesterday, a whole day
			site = build_site(data_dir, cfg, today, today - timedelta(days=1) if mode == "nightly" else today)
			if mode == "now" and not s.publish_target:
				result = {"ok": False, "detail": "No publish target set in Settings.", "at": _now()}
			elif mode == "now" or (s.publish_nightly and s.publish_target):
				result = publish(site, s.publish_target, key, run)
			elif s.publish_nightly:
				result = {"ok": False, "detail": "Nightly publishing is on, but no publish target is set.", "at": _now()}
			else:
				result = {"ok": True, "detail": "Built the site. Nightly publishing is off.", "at": _now()}
		except SiteError as e:
			result = {"ok": False, "detail": str(e), "at": _now()}
		except Exception as e:  # recorded for the Report page; the camera never sees it
			result = {"ok": False, "detail": f"{type(e).__name__}: {e}", "at": _now()}
		result["mode"] = mode
		_status(data_dir, result)
		return result


def _toolbar(start: date, end: date, has_weekly: bool) -> str:
	presets = [("Last 7 days", "7d"), ("Last 30 days", "30d"), ("This month", "this-month"), ("Last month", "last-month")]
	links = "".join(f'<a class="tb-btn" href="/report?range={key}">{label}</a>' for label, key in presets)
	return ('<div class="toolbar">'
		f'<nav class="presets">{links}</nav>'
		'<form class="range" method="get" action="/report">'
		f'<label>From <input type="date" name="start" value="{start.isoformat()}"></label>'
		f'<label>To <input type="date" name="end" value="{end.isoformat()}"></label>'
		'<button type="submit" class="tb-btn">Show</button></form>'
		'<button type="button" class="tb-btn" id="btn-print">Print / Save as PDF</button>'
		+ ('<a class="tb-btn" href="/site/week/latest.png" download>Download weekly image</a>' if has_weekly else
			'<span class="muted">The first weekly image is made after the first full week (Monday, 12:15 AM).</span>')
		+ '<button type="button" class="tb-btn go" id="btn-publish">Publish now</button>'
		'<span id="publish-status" class="muted"></span>'
		'<a class="tb-btn" href="/">Back to the camera</a>'
		'</div><script src="/static/report-page.js"></script>')


def render_page(data_dir: Path, config_path: Path, start: date, end: date, today: date | None = None) -> str:
	"""The Pi's own report page for any range (with its toolbar); assets come from /site/. Its
	calendar shows the month of `end` up to `end`, and steps a month at a time from the log's
	first month to the current one."""
	data_dir = Path(data_dir)
	cfg = load_config(config_path)
	site = data_dir / SITE
	ensure_assets(site)
	today = today or date.today()
	month = end.replace(day=1)
	log = data_dir / "detections.csv"
	passes = read_passes(log, datetime.combine(min(start, month), time.min), datetime.combine(end + timedelta(days=1), time.min),
		factors=factors(cfg.cal_checks), removed=load_removed(data_dir))
	dark = _dark_check(data_dir)
	rep = build_report(passes, cfg.settings, start, end, dark)  # it counts only the days from start to end
	first = _first_day(log)
	prev_m, next_m = (month - timedelta(days=1)).replace(day=1), (month + timedelta(days=31)).replace(day=1)
	href = lambda m: f"/report?start={m.isoformat()}&end={min(_month_end(m), today).isoformat()}"
	calendar = CalendarMonth(month, day_figures(passes, cfg.settings, month, end, dark), end,
		href(prev_m) if first is not None and prev_m >= first.replace(day=1) else None,
		href(next_m) if next_m <= today.replace(day=1) else None)
	crops = _Crops(data_dir, site, cfg.settings.unit)
	return render_report(rep, title=cfg.settings.site_title, calibration=cfg.calibration, cal_checks=cfg.cal_checks,
		image_for=crops.url("/site/"), generated=datetime.now(), assets="/site/", public=False,
		toolbar_html=_toolbar(start, end, (site / "week" / "latest.png").exists()), calendar=calendar)


def main(argv=None) -> int:
	home = Path.home() / "speedcam"
	ap = argparse.ArgumentParser(prog="speedcam.publish", description="Build and publish the speeder report.")
	ap.add_argument("mode", choices=["nightly", "now", "page"])
	ap.add_argument("--start", help="page: first day, YYYY-MM-DD")
	ap.add_argument("--end", help="page: last day, YYYY-MM-DD")
	ap.add_argument("--data", type=Path, default=home / "data")
	ap.add_argument("--config", type=Path, default=home / "config.json")
	args = ap.parse_args(argv)
	if args.mode == "page":
		html = render_page(args.data, args.config, date.fromisoformat(args.start), date.fromisoformat(args.end))
		sys.stdout.buffer.write(html.encode("utf-8"))
		sys.stdout.flush()
		return 0
	result = run_job(args.data, args.config, args.mode)
	print(result["detail"])
	return 0 if result["ok"] else 1


if __name__ == "__main__":
	sys.exit(main())
