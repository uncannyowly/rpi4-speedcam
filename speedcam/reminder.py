"""A printable, friendly speed reminder for one pass: a one-page Word file with a speed limit sign,
the car's picture with its numbers in the corners, and a short message. Built in memory per
request with the standard library (a .docx is a zip of XML parts); nothing is saved."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

from .config import Settings
from .render import crop_box
from .report import Pass
from .rules import display_speed, limit
from .stamp import draw_stamp, stamp_lines

SIGN_FONT = Path(__file__).parent / "static" / "fonts" / "Overpass.ttf"  # modeled on road-sign lettering
EMU = 914400  # per inch
PHOTO_WIDTH = 1280
SIGN_IN = (2.0, 2.5)
PHOTO_BOX_IN = (7.0, 4.3)
REPORT_URL = "https://uncannyowly.com/speeders"  # the public speed report

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
	'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
	'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
	'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
	'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

CONTENT_TYPES = (HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
	'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
	'<Default Extension="xml" ContentType="application/xml"/>'
	'<Default Extension="png" ContentType="image/png"/>'
	'<Default Extension="jpg" ContentType="image/jpeg"/>'
	'<Default Extension="jpeg" ContentType="image/jpeg"/>'
	'<Override PartName="/word/document.xml" '
	'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
ROOT_RELS = (HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
	f'<Relationship Id="rId1" Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>')
DOC_RELS = (HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
	f'<Relationship Id="rIdSign" Type="{REL}/image" Target="media/sign.png"/>'
	f'<Relationship Id="rIdCar" Type="{REL}/image" Target="media/car.jpg"/></Relationships>')


def message(limit: int, unit: str, speed: int) -> str:
	"""Blocks split by a blank line become paragraphs; a single line break stays inside one.
	`speed` is the pass's average, as the picture's AVG corner shows it."""
	return (f"Friendly reminder: the speed limit is {limit} {unit} in residential neighborhoods.\n"
		f"Your estimated speed was: {speed} {unit}\n\n"
		"There are children with special needs in this area.\nPlease do the right thing. Thanks!")


def file_name(p: Pass) -> str:
	return f"speed-reminder-{p.time:%Y-%m-%d-%H%M}.docx"


def _font(size: int, weight: int) -> ImageFont.FreeTypeFont:
	f = ImageFont.truetype(str(SIGN_FONT), size)
	try:
		f.set_variation_by_axes([weight])
	except (OSError, ValueError):
		pass  # FreeType without variation support draws the default weight
	return f


def sign_png(limit: int) -> bytes:
	"""A US-style SPEED LIMIT sign (4:5), black on white, drawn at 300 dpi for a 2 x 2.5 in print."""
	w, h = 600, 750
	img = Image.new("RGB", (w, h), (255, 255, 255))
	d = ImageDraw.Draw(img)
	d.rounded_rectangle((1, 1, w - 2, h - 2), 40, outline=(170, 170, 170), width=3)  # the sign's edge on white paper
	d.rounded_rectangle((16, 16, w - 17, h - 17), 30, outline=(0, 0, 0), width=16)
	words = _font(132, 700)
	d.text((w / 2, 150), "SPEED", font=words, fill=(0, 0, 0), anchor="mm")
	d.text((w / 2, 290), "LIMIT", font=words, fill=(0, 0, 0), anchor="mm")
	size = 360
	num = _font(size, 800)
	while d.textlength(str(limit), font=num) > w - 110 and size > 120:  # three digits (km/h) still fit
		size -= 10
		num = _font(size, 800)
	d.text((w / 2, 525), str(limit), font=num, fill=(0, 0, 0), anchor="mm")
	buf = io.BytesIO()
	img.save(buf, "PNG", dpi=(300, 300))
	return buf.getvalue()


def car_picture(snapshot: Path, p: Pass, unit: str) -> tuple[bytes, tuple[int, int]]:
	"""The car, cropped as the report crops it (the whole picture when it can't be), with the
	pass's numbers in the corners. Raises OSError when the snapshot can't be read."""
	with Image.open(snapshot) as im:
		img = im.convert("RGB")
	box = crop_box(p.bbox, img.size) if p.bbox else None
	if box is not None:
		x, y, w, h = box
		img = img.crop((x, y, x + w, y + h))
	img = img.resize((PHOTO_WIDTH, round(PHOTO_WIDTH * img.height / img.width)), Image.LANCZOS)
	draw_stamp(img, stamp_lines(p, unit))
	buf = io.BytesIO()
	img.save(buf, "JPEG", quality=90)
	return buf.getvalue(), img.size


def _picture(rid: str, pid: int, name: str, w_in: float, h_in: float) -> str:
	cx, cy = round(w_in * EMU), round(h_in * EMU)
	return ('<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
		f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
		f'<wp:docPr id="{pid}" name="{name}"/>'
		'<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
		'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
		f'<pic:nvPicPr><pic:cNvPr id="0" name="{name}"/><pic:cNvPicPr/></pic:nvPicPr>'
		f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
		f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
		'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
		'</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')


def _run(text: str, bold: bool = False, pt: int = 20) -> str:
	"""Arial; a line break in the text becomes a Word line break."""
	props = '<w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>' + ("<w:b/>" if bold else "") + f'<w:sz w:val="{pt * 2}"/></w:rPr>'
	return "<w:br/>".join(f'<w:r>{props}<w:t xml:space="preserve">{escape(line)}</w:t></w:r>' for line in text.split("\n"))


def _para(body: str, after_twips: int, before_twips: int = 0) -> str:
	return (f'<w:p><w:pPr><w:spacing w:before="{before_twips}" w:after="{after_twips}"/><w:jc w:val="center"/></w:pPr>'
		f"{body}</w:p>")


def build_docx(sign: bytes, photo: bytes, photo_size: tuple[int, int], text: str, footer: str = "") -> bytes:
	"""One US Letter page: the sign, the car's picture fitted in 7 x 4.3 in, the message in 20 pt
	Arial with its "Friendly reminder:" lead in bold, one paragraph per blank-line block, then
	the footer line in 14 pt."""
	pw, ph = photo_size
	scale = min(PHOTO_BOX_IN[0] / pw, PHOTO_BOX_IN[1] / ph)
	blocks = text.split("\n\n")
	lead, sep, rest = blocks[0].partition(":")
	paras = [_run(lead + sep, bold=True) + _run(rest) if sep else _run(blocks[0])] + [_run(b) for b in blocks[1:]]
	body = (_para(_picture("rIdSign", 1, "Speed limit sign", *SIGN_IN), 280)
		+ _para(_picture("rIdCar", 2, "The car as the camera saw it", pw * scale, ph * scale), 360)
		+ "".join(_para(words, 0 if i == len(paras) - 1 else 400) for i, words in enumerate(paras))
		+ (_para(_run(footer, pt=14), 0, before_twips=320) if footer else ""))
	document = (HEAD + f"<w:document {NS}><w:body>{body}"
		'<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
		'<w:pgMar w:top="864" w:right="1080" w:bottom="864" w:left="1080" w:header="720" w:footer="720" w:gutter="0"/>'
		'<w:pgBorders w:offsetFrom="page">' + "".join(  # a solid 3 pt line, 1/3 in in from the paper's edge
			f'<w:{side} w:val="single" w:sz="24" w:space="24" w:color="000000"/>' for side in ("top", "left", "bottom", "right"))
		+ "</w:pgBorders>"
		"</w:sectPr></w:body></w:document>")
	buf = io.BytesIO()
	with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
		z.writestr("[Content_Types].xml", CONTENT_TYPES)
		z.writestr("_rels/.rels", ROOT_RELS)
		z.writestr("word/document.xml", document)
		z.writestr("word/_rels/document.xml.rels", DOC_RELS)
		z.writestr("word/media/sign.png", sign)
		z.writestr("word/media/car.jpg", photo)
	return buf.getvalue()


def reminder_docx(snapshot: Path, p: Pass, settings: Settings) -> bytes:
	lim = limit(settings)
	photo, size = car_picture(snapshot, p, settings.unit)
	return build_docx(sign_png(lim), photo, size, message(lim, settings.unit, display_speed(p.mps, settings.unit)),
		f"See our street's speed report: {REPORT_URL}")
