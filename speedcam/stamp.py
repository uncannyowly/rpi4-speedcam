"""The pass's numbers in the picture's corners, CCTV style: average speed top left, max and min
top right, date and time bottom left, weather bottom right. Drawn on copies (the full-picture
view and the report's crops); saved snapshots stay clean."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .report import Pass
from .rules import display_speed
from .weather import WEATHER_LABELS

FONT = Path(__file__).parent / "static" / "fonts" / "OverpassMono.ttf"
STAMP_VERSION = "s1"  # part of crop file names, so a new layout redraws old crops


def stamp_lines(p: Pass, unit: str) -> dict[str, str]:
	sp = lambda mps: display_speed(mps, unit)
	weather = []
	if p.temp is not None:
		weather.append(f"{round(p.temp)}{p.temp_unit}")
	if WEATHER_LABELS.get(p.weather):
		weather.append(WEATHER_LABELS[p.weather].upper())
	return {
		"tl": f"AVG {sp(p.mps)} {unit.upper()}",
		"tr": f"MAX {sp(p.max_mps)} · MIN {sp(p.min_mps)}",
		"bl": f"{p.time:%m-%d-%Y %H:%M:%S}",
		"br": " ".join(weather),
	}


def _font(size: int) -> ImageFont.FreeTypeFont:
	f = ImageFont.truetype(str(FONT), size)
	try:
		f.set_variation_by_axes([700])
	except (OSError, ValueError):
		pass  # FreeType without variation support draws the default weight
	return f


def draw_stamp(img: Image.Image, lines: dict[str, str], size: int | None = None) -> Image.Image:
	"""Draw the corner text in place: white with a black outline, like the live view's overlay."""
	size = size or max(16, min(40, round(img.width * 0.045)))
	font = _font(size)
	d = ImageDraw.Draw(img)
	pad = round(size * 0.5)
	stroke = max(2, size // 10)
	w, h = img.size
	for key, anchor, xy in (("tl", "la", (pad, pad)), ("tr", "ra", (w - pad, pad)),
			("bl", "ld", (pad, h - pad)), ("br", "rd", (w - pad, h - pad))):
		text = lines.get(key, "")
		if text:
			d.text(xy, text, font=font, fill=(255, 255, 255), anchor=anchor, stroke_width=stroke, stroke_fill=(0, 0, 0))
	return img
