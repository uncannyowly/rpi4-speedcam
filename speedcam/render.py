"""The speeder report as HTML (one renderer for the Pi's printable page and the public site),
its inline SVG charts, and the cropped pictures of the fastest passes.

The public page has no scripts at all, and every bit of text goes through html.escape.
"""
from __future__ import annotations

import hashlib
import html
import math
from calendar import monthrange
from collections.abc import Callable, Sequence
from functools import cache
from datetime import date, datetime
from pathlib import Path

from PIL import Image, ImageStat

from .config import DIRECTION_NAMES, DIRECTIONS, CalCheck
from .correction import drives, factors
from .geometry import FT_TO_M, Calibration
from .report import WORST_N, Bucket, CalendarMonth, DayFigures, Pass, Report
from .rules import creepersville_line, display_speed, limit, over_by, speederland_line, under_line
from .weather import WEATHER_LABELS

DISCLAIMER = "Measured by a home camera, not an official speed check."
DARK_MEAN = 20  # mean brightness (0 to 255) under which a picture is headlights on black
BAD_DAY_PCT = 50  # a calendar day is tinted when over this share of its confident readings were Speeders
BAD_DAY_MIN = 20  # and it had at least this many, so a quiet day isn't tinted on 2 of 3 cars


@cache
def _style_version() -> str:
	"""A fingerprint of the stylesheet the site gets (publish copies report.css to style.css):
	Cloudflare and browsers keep style.css for a week, so a changed one needs a new address."""
	return hashlib.sha1((Path(__file__).parent / "static" / "report.css").read_bytes()).hexdigest()[:10]


def esc(s) -> str:
	return html.escape(str(s), quote=True)


def _half_up(x: float) -> int:
	return math.floor(x + 0.5)


def _pct(v: float | None) -> str:
	return "--" if v is None else f"{_half_up(v)}%"


def _plural(n: int, one: str, many: str) -> str:
	return f"{n} {one if n == 1 else many}"


def _day(d: date) -> str:
	return f"{d:%b} {d.day}, {d.year}"


def _correction_text(cal_checks: Sequence[CalCheck]) -> str:
	"""How the calibration checks correct the speeds, for "How it's measured"."""
	f, n = factors(cal_checks), drives(cal_checks)
	if not f:
		text = "Speeds are not corrected by test drives yet."
	else:
		parts = []
		for d in DIRECTIONS:
			name = DIRECTION_NAMES[d]
			if d not in f:
				parts.append(f"{name} readings are not corrected yet")
				continue
			pct, drove = round(abs(f[d] - 1) * 100), _plural(n[d], "test drive", "test drives")
			if pct == 0:
				parts.append(f"{name} readings need no correction ({drove})")
			else:
				parts.append(f"{name} readings are {'lowered' if f[d] < 1 else 'raised'} {pct}% ({drove})")
		text = "Speeds are corrected by test drives past the camera at a known speed: " + " and ".join(parts) + "."
	if cal_checks:
		text += f" Latest test drive {_day(max(date.fromisoformat(c.date) for c in cal_checks))}."
	return text


def _range(a: date, b: date) -> str:
	if a == b:
		return _day(a)
	if a.year == b.year:
		return f"{a:%b} {a.day} to {b:%b} {b.day}, {b.year}"
	return f"{_day(a)} to {_day(b)}"


def _clock(t: datetime) -> str:
	return f"{t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}"


def _when(t: datetime) -> str:
	return f"{t:%a} {t:%b} {t.day}, {_clock(t)}"


def _hour(h: int) -> str:
	return f"{h % 12 or 12}{'a' if h < 12 else 'p'}"


def _conditions(p: Pass) -> str:
	parts = [p.daypart] if p.daypart else []
	if WEATHER_LABELS.get(p.weather):
		parts.append(WEATHER_LABELS[p.weather])
	if p.temp is not None:
		parts.append(f"{_half_up(p.temp)}{p.temp_unit}")
	return ", ".join(parts)


def _bars(groups: list[tuple[str, str, Bucket]], width: int, height: int, label_every: int, aria: str) -> str:
	"""Vehicle bars with the speeding part in yellow at the bottom. groups: (axis label, tooltip label, bucket)."""
	pad_b, pad_t = 24, 8
	n = max(len(groups), 1)
	step = width / n
	gap = min(3.0, step * 0.15)
	peak = max((b.vehicles for _, _, b in groups), default=0) or 1
	scale = (height - pad_b - pad_t) / peak
	out = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{esc(aria)}" xmlns="http://www.w3.org/2000/svg">',
		f'<line class="base" x1="0" y1="{height - pad_b}" x2="{width}" y2="{height - pad_b}"/>']
	for i, (axis, tip, b) in enumerate(groups):
		w = min(step - 2 * gap, 56)  # a few days of data shouldn't draw slabs
		x = i * step + (step - w) / 2
		vh, sh = b.vehicles * scale, b.speeders * scale
		tip_text = f"{tip}: {_plural(b.vehicles, 'vehicle', 'vehicles')}, {_plural(b.speeders, 'speeder', 'speeders')}"
		out.append(f'<g class="bar"><title>{esc(tip_text)}</title>'
			f'<rect class="veh" x="{x:.1f}" y="{height - pad_b - vh:.1f}" width="{w:.1f}" height="{vh:.1f}"/>'
			f'<rect class="spd" x="{x:.1f}" y="{height - pad_b - sh:.1f}" width="{w:.1f}" height="{sh:.1f}"/></g>')
		if axis and i % label_every == 0:
			out.append(f'<text class="axis" x="{x + w / 2:.1f}" y="{height - 7}" text-anchor="middle">{esc(axis)}</text>')
	out.append("</svg>")
	return "".join(out)


def svg_hours(by_hour: list[Bucket]) -> str:
	return _bars([(_hour(h), _hour(h), b) for h, b in enumerate(by_hour)], 720, 200, 3, "Vehicles and speeders by hour of day")


def svg_days(by_day: list[tuple[date, Bucket]]) -> str:
	every = 1 if len(by_day) <= 10 else 7
	groups = [(f"{d:%b} {d.day}", f"{d:%a} {d:%b} {d.day}", b) for d, b in by_day]
	return _bars(groups, 720, 200, every, "Vehicles and speeders by day")


def crop_box(bbox, size=(1280, 960), min_w=480, max_w=640, aspect=16 / 9, margin=0.5) -> tuple[int, int, int, int] | None:
	"""A 16:9 frame around the car, never smaller than min_w. None when the box would need more
	than max_w (half the frame): that much of the street isn't shown publicly."""
	x, y, bw, bh = bbox
	W, H = size
	w = max(min_w, round(bw * (1 + 2 * margin)), round(bh * (1 + 2 * margin) * aspect))
	if w > max_w:
		return None
	w = min(w, W)
	h = round(w / aspect)
	if h > H:
		h, w = H, round(H * aspect)
	cx, cy = x + bw // 2, y + bh // 2
	return min(max(cx - w // 2, 0), W - w), min(max(cy - h // 2, 0), H - h), w, h


def too_dark(snapshot: Path) -> bool:
	"""The whole picture is too dark to see a car (night, late dusk, early dawn). A missing or
	unreadable picture is not: its card says "No picture", as before."""
	try:
		with Image.open(snapshot) as im:
			im.draft("L", (im.width // 8, im.height // 8))  # JPEG decodes small and fast
			return ImageStat.Stat(im.convert("L")).mean[0] < DARK_MEAN
	except Exception:  # noqa: BLE001 - an odd file (Pillow divides by zero on tiny JPEGs) must never stop the build
		return False


def write_crop(snapshot: Path, bbox, out: Path, width: int = 640, stamp: dict[str, str] | None = None) -> bool:
	"""Crop around the car and, given stamp lines, draw them in the corners (see stamp.py)."""
	try:
		with Image.open(snapshot) as im:
			box = crop_box(bbox, im.size)
			if box is None:
				return False
			im = im.convert("RGB")
			x, y, w, h = box
			crop = im.crop((x, y, x + w, y + h)).resize((width, round(width * h / w)), Image.LANCZOS)
		if stamp:
			from .stamp import draw_stamp  # here: stamp imports report, which render's callers already load
			draw_stamp(crop, stamp)
		Path(out).parent.mkdir(parents=True, exist_ok=True)
		crop.save(out, "JPEG", quality=82)
		return True
	except (OSError, ValueError):
		return False


def _table(rows: list[tuple[str, Bucket]], sp: Callable[[float | None], str], unit: str) -> str:
	body = "".join(
		f"<tr><th>{esc(label)}</th><td>{b.vehicles}</td>"
		f"<td>{_pct(b.pct)} <small>({b.speeders} of {b.confident})</small></td>"
		f"<td>{_pct(b.creeper_pct)} <small>({b.creepers} of {b.confident})</small></td><td>{sp(b.avg_mps)} {esc(unit)}</td></tr>"
		for label, b in rows)
	return ('<table class="r-table"><thead><tr><th></th><th>Vehicles</th><th>Speeders</th><th>Creepers</th><th>Average</th></tr></thead>'
		f"<tbody>{body}</tbody></table>")


def _weekday(d: date) -> str:
	return f"{d:%a}, {d:%b} {d.day}"


def _day_summary(b: Bucket) -> str:
	return _plural(b.vehicles, "vehicle", "vehicles") + (f", {_pct(b.pct)} Speeders" if b.pct is not None else "")


def _bad_day(b: Bucket) -> bool:
	return b.pct is not None and b.pct > BAD_DAY_PCT and b.confident >= BAD_DAY_MIN


def _day_card(f: DayFigures, sp: Callable[[float | None], str], unit: str, image_for: Callable[[Pass], str | None]) -> str:
	"""A day's popup card: the browser opens and closes it (popover), so the page needs no script."""
	key, u = f"day-{f.day.isoformat()}", esc(unit)
	out = [f'<div class="cal-pop" id="{key}" popover><h3>{esc(_weekday(f.day))}</h3>']
	if f.top_dark:
		out.append(f'<p class="cal-dark">The fastest, {sp(f.top.mps)} {u} at {_clock(f.top.time)}, was too dark to see.</p>')
	if f.photo is not None:
		src = image_for(f.photo)
		# TOP already gives the fastest pass's speed and time: say whose picture it is, numbers only for another pass
		cap = ("<figcaption>The day's fastest car</figcaption>" if f.photo is f.top else
			f"<figcaption>{'Pictured: ' if src else ''}{sp(f.photo.mps)} {u} at {_clock(f.photo.time)}</figcaption>")
		out.append('<figure class="cal-photo">' + (
			f'<img src="{esc(src)}" alt="Car at {sp(f.photo.mps)} {u}" loading="lazy">' if src
			else '<div class="nopic">No picture</div>') + cap + "</figure>")

	def stat(label: str, mps: float | None, t: datetime | None = None) -> str:
		return (f'<div><dt>{label}</dt><dd><b class="cal-num">{sp(mps)}</b>' + (f" {u}" if mps is not None else "")
			+ (f"<span>at {_clock(t)}</span>" if t is not None else "") + "</dd></div>")
	top, low = f.top, f.slowest
	out.append('<p class="cal-label">Daily averages, all vehicles</p>')  # the picture is one car, these are the whole day
	out.append('<dl class="cal-stats">' + stat("AVERAGE", f.bucket.avg_mps)
		+ stat("TOP", top and top.mps, top and top.time) + stat("SLOWEST", low and low.mps, low and low.time) + "</dl>")
	out.append(f'<p class="cal-sum">{esc(_day_summary(f.bucket))}</p>'
		f'<button type="button" class="cal-close" popovertarget="{key}" popovertargetaction="hide">Close</button></div>')
	return "".join(out)


def _calendar(cal: CalendarMonth, sp: Callable[[float | None], str], unit: str, image_for: Callable[[Pass], str | None]) -> str:
	"""The month beside the headline numbers: a day with passes, up to the page's last day, opens its card."""
	m = cal.month

	def nav(href: str | None, sign: str, label: str) -> str:
		return (f'<a class="cal-nav" href="{esc(href)}" aria-label="{label}">{sign}</a>' if href
			else f'<span class="cal-nav off" aria-hidden="true">{sign}</span>')
	cells = [f'<span class="cal-dow" aria-hidden="true">{c}</span>' for c in "SMTWTFS"]
	cells += ['<span class="cal-pad"></span>'] * ((m.weekday() + 1) % 7)  # weeks start on Sunday
	cards = []
	for n in range(1, monthrange(m.year, m.month)[1] + 1):
		d = m.replace(day=n)
		f = cal.days.get(d)
		if f is None or d > cal.last:
			cells.append(f'<span class="cal-day">{n}</span>')
			continue
		bad = " bad" if _bad_day(f.bucket) else ""
		cells.append(f'<button type="button" class="cal-day{bad}" popovertarget="day-{d.isoformat()}" '
			f'aria-label="{esc(_weekday(d) + ": " + _day_summary(f.bucket))}">{n}</button>')
		cards.append(_day_card(f, sp, unit, image_for))
	return ('<aside class="cal"><h2 class="sign-h">Daily Avgs</h2><div class="cal-box">'
		f'<div class="cal-head">{nav(cal.prev_href, "‹", "Earlier month")}<b class="cal-month">{m:%B %Y}</b>'
		f'{nav(cal.next_href, "›", "Later month")}</div>'
		f'<div class="cal-grid">{"".join(cells)}</div>'
		f'<p class="cal-key"><span><i class="cal-swatch"></i>over {BAD_DAY_PCT}% Speeders</span>'
		+ ("<span>Pick a day to see its numbers.</span>" if cards else "") + "</p></div>"
		+ "".join(cards) + "</aside>")


def render_report(rep: Report, *, title: str, calibration: Calibration | None, cal_checks: tuple[CalCheck, ...],
		image_for: Callable[[Pass], str | None], generated: datetime, assets: str, public: bool,
		nav: Sequence[tuple[str, str]] = (), archive: Sequence[tuple[str, str]] = (), toolbar_html: str = "",
		calendar: CalendarMonth | None = None) -> str:
	if public and toolbar_html:
		raise ValueError("the public page has no toolbar")
	s = rep.settings
	unit, lim, line, slow = s.unit, limit(s), speederland_line(s), creepersville_line(s)
	floor = display_speed(s.report_floor_mps, unit)
	sp = lambda mps: "--" if mps is None else str(display_speed(mps, unit))
	t = rep.total
	excessive_pct = 100 * rep.excessive / t.confident if t.confident else None
	steady = under_line(s)

	out = ["<!doctype html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
		'<meta name="viewport" content="width=device-width, initial-scale=1">']
	if public:
		out.append('<meta name="robots" content="noindex">')
	out += [f"<title>{esc(title)}: {esc(_range(rep.start, rep.end))}</title>",
		f'<link rel="stylesheet" href="{esc(assets)}style.css?v={_style_version()}">', "</head>", '<body class="report">']

	links = "".join(f'<a href="{esc(href)}">{esc(label)}</a>' for label, href in nav)
	out.append('<header class="r-head">'
		f'<div class="guide"><span class="guide-title">{esc(title.upper())}</span><small>Speeds on our street</small></div>'
		f'<div class="r-range"><div class="limit-sign" role="img" aria-label="Speed limit {lim}">'
		f'<span>SPEED</span><span>LIMIT</span><b>{lim}</b></div>'
		f'<div class="r-dates"><b>{esc(_range(rep.start, rep.end))}</b><span>Posted limit {lim} {esc(unit)}. Speeders: over {line}. Creepers: {slow} or under.</span></div></div>'
		+ (f'<nav class="r-nav">{links}</nav>' if links else "") + "</header>")
	out.append('<div class="lane"></div>')
	if toolbar_html:
		out.append(toolbar_html)
	out.append('<main class="r-main">')

	# headline
	out.append(f'<section class="r-headline{" with-cal" if calendar is not None else ""}"><div class="r-numbers">')
	if t.vehicles == 0:
		out.append('<p class="summary">No passes in this range yet.</p>')
	else:
		out.append(f'<p class="summary">{_plural(t.vehicles, "vehicle", "vehicles")}. '
			f"{_pct(t.pct)} were Speeders (over {line} {esc(unit)}). {_pct(t.creeper_pct)} were Creepers ({slow} {esc(unit)} or under). "
			f"{_pct(t.middle_pct)} drove in between. "
			f"{_pct(rep.under_pct)} of drivers went under {steady} {esc(unit)}.</p>")
	tiles = [
		("led", "SPEEDERS", _pct(t.pct), f"over {line} {unit}"),
		("led", f"UNDER {steady} {unit.upper()}", _pct(rep.under_pct), ""),
		("", "CREEPERS", _pct(t.creeper_pct), f"{slow} {unit} or under"),
		("", "VEHICLES", str(t.vehicles), ""),
		("", f"{lim + 10}+ {unit.upper()}", _pct(excessive_pct), ""),
		("", "AVERAGE", sp(t.avg_mps), unit),
	]
	out.append('<div class="tiles">' + "".join(
		f'<div class="tile {cls}"><span class="lbl">{esc(lbl)}</span><span class="num">{esc(num)}</span>'
		+ (f'<span class="unit">{esc(u)}</span>' if u else "") + "</div>" for cls, lbl, num, u in tiles) + "</div>")
	if rep.top is not None:
		p = rep.top
		cond = _conditions(p)
		out.append(f'<div class="top-speed"><span class="lbl">TOP SPEED</span><span class="plate">{sp(p.mps)}</span>'
			f'<span class="unit">{esc(unit)}</span><span class="when">{esc(_when(p.time))}'
			+ (f", {esc(cond)}" if cond else "") + f". peaked at {sp(p.max_mps)}.</span></div>")
	notes = []
	if rep.left_out_slow:
		notes.append(f"{rep.left_out_slow} slower than {floor} {unit} left out (people walking, cars parking)")
	if rep.low_confidence:
		notes.append(f"{_plural(rep.low_confidence, 'low-confidence pass', 'low-confidence passes')} left out of the speed figures")
	if notes:
		out.append('<ul class="notes">' + "".join(f"<li>{esc(n)}</li>" for n in notes) + "</ul>")
	out.append("</div>")
	if calendar is not None:
		out.append(_calendar(calendar, sp, unit, image_for))
	out.append("</section>")

	# when
	part_rows = [(k.capitalize(), b) for k, b in rep.by_daypart.items() if k != "unknown" or b.vehicles]
	out.append('<section><h2 class="sign-h">When</h2>'
		f'<figure class="chart-fig">{svg_hours(rep.by_hour)}<figcaption><span class="key veh"></span>vehicles '
		'<span class="key spd"></span>speeders, by hour of day</figcaption></figure>'
		+ _table(part_rows + [("Weekdays", rep.weekday), ("Weekends", rep.weekend)], sp, unit) + "</section>")

	# which way
	dir_rows = [(DIRECTION_NAMES.get(k, k), b) for k, b in rep.by_direction.items()]
	out.append('<section><h2 class="sign-h">Which way</h2>'
		+ (_table(dir_rows, sp, unit) if dir_rows else '<p class="muted">No passes in this range yet.</p>') + "</section>")

	# weather
	wx_rows = [(k.capitalize(), b) for k, b in rep.by_weather.items() if b.vehicles]
	out.append('<section><h2 class="sign-h">Weather</h2>'
		+ (_table(wx_rows, sp, unit) if wx_rows else '<p class="muted">No passes in this range yet.</p>') + "</section>")

	# day by day
	if rep.end > rep.start:
		out.append('<section><h2 class="sign-h">Day by day</h2>'
			f'<figure class="chart-fig">{svg_days(rep.by_day)}<figcaption><span class="key veh"></span>vehicles '
			'<span class="key spd"></span>speeders, per day</figcaption></figure></section>')

	# fastest passes
	out.append('<section><h2 class="sign-h">Fastest passes</h2>')
	if not rep.worst and not rep.worst_dark:
		out.append('<p class="muted">No passes in this range yet.</p>')
	elif rep.worst:
		cards = []
		for p in rep.worst:
			src = image_for(p)
			pic = (f'<img src="{esc(src)}" alt="Car at {sp(p.mps)} {esc(unit)}" loading="lazy">' if src
				else '<div class="nopic">No picture</div>')
			over = over_by(p.mps, s)
			dia = f'<span class="dia"><i>+{over}</i></span>' if over > 0 else ""
			cond = _conditions(p)
			cards.append(f'<figure class="pass">{pic}<figcaption><span class="plate">{sp(p.mps)}</span>'
				f'<span class="unit">{esc(unit)}</span>{dia}<span class="when">{esc(_when(p.time))}</span>'
				+ (f'<span class="cond">{esc(cond)}</span>' if cond else "")
				+ f'<span class="peak">peaked at {sp(p.max_mps)}</span></figcaption></figure>')
		out.append('<div class="cards">' + "".join(cards) + "</div>")
	if rep.worst_dark:
		# a full list means every skipped pass was faster than the last card
		kind = ("faster pass", "faster passes") if len(rep.worst) == WORST_N else ("pass", "passes")
		out.append(f'<p class="muted">{_plural(rep.worst_dark, *kind)} left out: too dark to see.</p>')
	out.append("</section>")

	# how it's measured
	dist = ""
	if calibration is not None:
		dist = f" ({calibration.distance_m / FT_TO_M:.0f} ft)" if unit == "mph" else f" ({calibration.distance_m:.1f} m)"
	check = _correction_text(cal_checks)
	out.append('<section class="how"><h2 class="sign-h">How it\'s measured</h2>'
		f"<p>A camera at the edge of the street follows each car along a stretch of road we measured{esc(dist)}, "
		"timing it with the camera's own clock many times a second. The speed is the steadiest straight-line fit of "
		"distance against time. Readings that don't fit cleanly, or that only caught a car for a moment, are marked "
		"low confidence and left out of the speed "
		f"figures, and anything slower than {floor} {esc(unit)} (people walking, cars parking) isn't counted.</p>"
		f"<p>Each driver is judged against the posted {lim} {esc(unit)} limit plus a "
		f"{display_speed(s.speed_buffer_mps, unit)} {esc(unit)} buffer: drivers faster than {line} {esc(unit)} are "
		f"Speeders, and drivers at {slow} {esc(unit)} or under are Creepers.</p>"
		f"<p>{esc(check)}</p><p><b>{esc(DISCLAIMER)}</b></p></section>")

	if archive:
		out.append('<section class="archive"><h2 class="sign-h">Past months</h2><ul>'
			+ "".join(f'<li><a href="{esc(href)}">{esc(label)}</a></li>' for label, href in archive) + "</ul></section>")
	out.append(f'</main><footer class="r-foot">Updated {esc(_when(generated))}.</footer></body></html>')
	return "\n".join(out)
