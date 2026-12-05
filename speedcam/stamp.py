"""The pass's numbers in the picture's corners, CCTV style: average speed top left, max and min
top right, date and time bottom left, weather bottom right. Drawn on copies (the full-picture
view and the report's crops); saved snapshots stay clean."""
from __future__ import annotations

from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .report import Pass
from .rules import display_speed
from .weather import WEATHER_LABELS

FONT = Path(__file__).parent / "static" / "fonts" / "OverpassMono.ttf"
STAMP_VERSION = "s2"  # part of crop file names, so a new layout redraws old crops
MIN_SIZE = 10
ROWS = (("tl", "tr"), ("bl", "br"))
CORNERS = (("tl", "la"), ("tr", "ra"), ("bl", "ld"), ("br", "rd"))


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


@cache
def _font(size: int) -> ImageFont.FreeTypeFont:
	f = ImageFont.truetype(str(FONT), size)
	try:
		f.set_variation_by_axes([700])
	except (OSError, ValueError):
		pass  # FreeType without variation support draws the default weight
	return f


def _metrics(size: int) -> tuple[ImageFont.FreeTypeFont, int, int]:
	return _font(size), round(size * 0.5), max(2, size // 10)  # font, margin, outline


def _fits(size: int, lines: dict[str, str], width: int) -> bool:
	"""Each row's two corners fit side by side, with a margin at both edges and between them."""
	font, pad, stroke = _metrics(size)
	wide = lambda t: font.getbbox(t, stroke_width=stroke, anchor="la")[2] if t else 0
	return all(wide(lines.get(a, "")) + wide(lines.get(b, "")) + 3 * pad <= width for a, b in ROWS)


def _placed(img_size: tuple[int, int], lines: dict[str, str], size: int | None):
	"""The font, outline and (text, anchor, xy) of each corner. The size follows the picture's width
	(4.5%), shrunk until no row's corners run into each other (a long weather on a narrow crop)."""
	w, h = img_size
	size = size or max(16, min(40, round(w * 0.045)))
	while size > MIN_SIZE and not _fits(size, lines, w):
		size -= 1
	font, pad, stroke = _metrics(size)
	spots = {"tl": (pad, pad), "tr": (w - pad, pad), "bl": (pad, h - pad), "br": (w - pad, h - pad)}
	return font, stroke, [(key, lines[key], anchor, spots[key]) for key, anchor in CORNERS if lines.get(key)]


def corner_boxes(img_size: tuple[int, int], lines: dict[str, str], size: int | None = None) -> dict[str, tuple[int, int, int, int]]:
	"""Where each corner's text lands (left, top, right, bottom), outline included."""
	font, stroke, placed = _placed(img_size, lines, size)
	d = ImageDraw.Draw(Image.new("L", (1, 1)))
	return {key: d.textbbox(xy, text, font=font, anchor=anchor, stroke_width=stroke) for key, text, anchor, xy in placed}


def draw_stamp(img: Image.Image, lines: dict[str, str], size: int | None = None) -> Image.Image:
	"""Draw the corner text in place: white with a black outline, like the live view's overlay."""
	font, stroke, placed = _placed(img.size, lines, size)
	d = ImageDraw.Draw(img)
	for _key, text, anchor, xy in placed:
		d.text(xy, text, font=font, fill=(255, 255, 255), anchor=anchor, stroke_width=stroke, stroke_fill=(0, 0, 0))
	return img
