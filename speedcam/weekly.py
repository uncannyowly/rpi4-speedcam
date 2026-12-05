"""The weekly summary picture (1200x675 PNG) for a group chat, drawn with Pillow in the same
road-sign look as the report."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .render import DISCLAIMER, _half_up, _range, _when
from .report import Report
from .rules import display_speed, limit, speederland_line, under_line

FONTS = Path(__file__).parent / "static" / "fonts"
W, H = 1200, 675
ASPHALT = (35, 37, 40)
PANEL = (44, 47, 51)
LINE = (61, 64, 70)
TEXT = (236, 234, 228)
MUTED = (169, 166, 158)
GREEN = (11, 110, 61)
YELLOW = (242, 194, 0)
AMBER = (255, 176, 0)
LED_BG = (18, 18, 20)


def week_of(d: date) -> tuple[date, date, str]:
	monday = d - timedelta(days=d.weekday())
	year, week, _ = monday.isocalendar()
	return monday, monday + timedelta(days=6), f"{year}-W{week:02d}"


def last_full_week(today: date) -> tuple[date, date, str]:
	return week_of(today - timedelta(days=today.weekday() + 1))


def _font(fonts: Path, name: str, size: int, *axes: float) -> ImageFont.FreeTypeFont:
	f = ImageFont.truetype(str(fonts / name), size)
	if axes:
		try:
			f.set_variation_by_axes(list(axes))
		except (OSError, ValueError):
			pass  # a FreeType without variation support still draws the default weight
	return f


def _led(img: Image.Image, xy: tuple[int, int], text: str, font) -> None:
	"""Amber LED digits with a soft glow."""
	glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
	ImageDraw.Draw(glow).text(xy, text, font=font, fill=AMBER + (200,))
	img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(8)))
	ImageDraw.Draw(img).text(xy, text, font=font, fill=AMBER + (255,))


def _tile(d: ImageDraw.ImageDraw, box, label: str, f_label, led: bool) -> None:
	x0, y0, x1, y1 = box
	d.rounded_rectangle(box, 12, fill=LED_BG if led else PANEL, outline=(46, 47, 51) if led else LINE, width=3)
	if led:
		lw = d.textlength(label, font=f_label)
		d.rounded_rectangle((x0 + 16, y0 + 14, x0 + 30 + lw, y0 + 40), 4, fill=(255, 212, 0))
		d.text((x0 + 23, y0 + 16), label, font=f_label, fill=(17, 17, 17))
	else:
		d.text((x0 + 18, y0 + 16), label, font=f_label, fill=MUTED)


def render_weekly(rep: Report, *, title: str, label: str, crop: Path | None, out: Path, fonts: Path = FONTS,
		dark: bool = False) -> None:
	"""dark: the fastest pass's picture is too dark to see, so the picture box says so."""
	s = rep.settings
	unit, lim = s.unit, limit(s)
	sp = lambda mps: "--" if mps is None else str(display_speed(mps, unit))
	t = rep.total
	pct = "--" if t.pct is None else f"{_half_up(t.pct)}%"

	f_title = _font(fonts, "Overpass.ttf", 40, 900)
	f_sub = _font(fonts, "Overpass.ttf", 22, 600)
	f_label = _font(fonts, "Overpass.ttf", 18, 900)
	f_body = _font(fonts, "Overpass.ttf", 22, 600)
	f_small = _font(fonts, "Overpass.ttf", 17, 500)
	f_big = _font(fonts, "Overpass.ttf", 56, 900)
	f_led = _font(fonts, "OverpassMono.ttf", 92, 700)  # Doto's percent sign reads as an X
	f_sign = _font(fonts, "Overpass.ttf", 15, 900)
	f_sign_num = _font(fonts, "Overpass.ttf", 54, 900)

	img = Image.new("RGBA", (W, H), ASPHALT + (255,))
	d = ImageDraw.Draw(img)
	for y in range(0, H, 8):  # the asphalt's faint dots
		for x in range((y // 8) % 2 * 4, W, 8):
			d.point((x, y), fill=(42, 44, 47))

	# guide sign with the title and the week
	tw = max(d.textlength(title.upper(), font=f_title), 360)
	d.rounded_rectangle((34, 30, 74 + tw, 130), 14, fill=GREEN, outline=(255, 255, 255), width=5)
	d.text((54, 40), title.upper(), font=f_title, fill=(255, 255, 255))
	d.text((56, 92), f"Week of {_range(rep.start, rep.end)}", font=f_sub, fill=(255, 255, 255))
	# speed limit sign
	d.rounded_rectangle((1060, 24, 1166, 150), 10, fill=(255, 255, 255), outline=(17, 17, 17), width=5)
	for i, word in enumerate(("SPEED", "LIMIT")):
		d.text((1113, 42 + i * 18), word, font=f_sign, fill=(17, 17, 17), anchor="mt")
	d.text((1113, 118), str(lim), font=f_sign_num, fill=(17, 17, 17), anchor="mm")
	# lane line
	for x in range(34, W - 34, 58):
		d.rectangle((x, 166, x + 34, 172), fill=YELLOW)

	# headline tiles
	_tile(d, (34, 196, 324, 360), f"SPEEDERS (OVER {speederland_line(s)})", f_label, True)
	_led(img, (54, 230), pct, f_led)
	_tile(d, (340, 196, 630, 360), f"UNDER {under_line(s)} {unit.upper()}", f_label, True)
	_led(img, (360, 230), "--" if rep.under_pct is None else f"{_half_up(rep.under_pct)}%", f_led)
	d = ImageDraw.Draw(img)
	_tile(d, (34, 376, 324, 470), "VEHICLES", f_label, False)
	d.text((52, 404), str(t.vehicles), font=f_big, fill=TEXT)
	_tile(d, (340, 376, 630, 470), "TOP SPEED", f_label, False)
	d.text((358, 404), sp(rep.top.mps) if rep.top else "--", font=f_big, fill=TEXT)
	d.text((358 + d.textlength(sp(rep.top.mps) if rep.top else "--", font=f_big) + 10, 436), unit, font=f_small, fill=MUTED)

	# speeders by hour
	d.rounded_rectangle((34, 486, 630, 640), 12, fill=PANEL, outline=LINE, width=3)
	d.text((52, 496), "BY HOUR OF DAY", font=f_label, fill=MUTED)
	peak = max((b.vehicles for b in rep.by_hour), default=0) or 1
	base, top_y, step = 616, 524, (630 - 34 - 36) / 24
	for h, b in enumerate(rep.by_hour):
		x0 = 52 + h * step
		vh, sh = (base - top_y) * b.vehicles / peak, (base - top_y) * b.speeders / peak
		if vh:
			d.rectangle((x0 + 2, base - vh, x0 + step - 3, base), fill=(140, 143, 150))
		if sh:
			d.rectangle((x0 + 2, base - sh, x0 + step - 3, base), fill=YELLOW)
	for h, txt in ((0, "12a"), (6, "6a"), (12, "12p"), (18, "6p")):
		d.text((52 + h * step, base + 4), txt, font=f_small, fill=MUTED)

	# fastest pass
	d.rounded_rectangle((650, 196, 1166, 640), 12, fill=PANEL, outline=LINE, width=3)
	d.text((668, 206), "FASTEST PASS", font=f_label, fill=MUTED)
	pic_box = (668, 236, 1148, 506)  # 480x270
	pic = None
	if crop is not None:
		try:
			with Image.open(crop) as im:
				pic = im.convert("RGBA").resize((pic_box[2] - pic_box[0], pic_box[3] - pic_box[1]), Image.LANCZOS)
		except OSError:
			pic = None
	if pic is not None:
		img.paste(pic, pic_box[:2])
		d = ImageDraw.Draw(img)
		d.rectangle((pic_box[0], pic_box[3], pic_box[2], pic_box[3] + 4), fill=YELLOW)
	else:
		d.rectangle(pic_box, fill=(27, 29, 32))
		d.text(((pic_box[0] + pic_box[2]) / 2, (pic_box[1] + pic_box[3]) / 2), "Too dark to see" if dark else "No picture", font=f_body, fill=MUTED,
			anchor="mm")
	if rep.top is not None:
		p = rep.top
		d.rounded_rectangle((668, 522, 760, 572), 6, fill=(255, 255, 255), outline=(17, 17, 17), width=3)
		d.text((714, 548), sp(p.mps), font=f_title, fill=(17, 17, 17), anchor="mm")
		d.text((772, 528), f"{unit}, peaked at {sp(p.max_mps)}", font=f_body, fill=TEXT)
		d.text((668, 590), _when(p.time) + (f", {p.daypart}" if p.daypart else ""), font=f_small, fill=MUTED)
	else:
		d.text((668, 540), "No passes this week.", font=f_body, fill=MUTED)

	d.text((34, 650), DISCLAIMER, font=f_small, fill=MUTED)
	Path(out).parent.mkdir(parents=True, exist_ok=True)
	img.convert("RGB").save(out, "PNG", optimize=True)
