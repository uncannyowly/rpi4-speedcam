import io
import re
import shutil
import subprocess
import zipfile
from datetime import datetime
from xml.etree import ElementTree as ET

import numpy as np
import pytest
from PIL import Image

from speedcam.config import Settings
from speedcam.reminder import build_docx, car_picture, file_name, message, reminder_docx, sign_png
from speedcam.report import Pass

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"

MESSAGE = ("Friendly reminder: the speed limit is 25 mph in residential neighborhoods.\n"
	"Your estimated speed was: 34 mph\n\n"
	"There are children with special needs in this area.\nPlease do the right thing. Thanks!")
FOOTER = "See our street's speed report: https://uncannyowly.com/speeders"


def passed(bbox=(500, 400, 80, 60)):
	return Pass(datetime(2026, 12, 3, 12, 0), 15.0, 14.0, 16.0, "L→R", True, "clear", 50.0, "°F", "day",
		"snaps/2026-12-03/120000_000000_1.jpg", bbox)


@pytest.fixture
def snap(tmp_path):
	path = tmp_path / "snap.jpg"
	Image.fromarray(np.full((960, 1280, 3), 90, np.uint8)).save(path, "JPEG")
	return path


def test_message_uses_the_limit():
	assert message(25, "mph", 34) == MESSAGE
	km = message(40, "km/h", 54)
	assert "40 km/h in residential" in km and "Your estimated speed was: 54 km/h\n" in km


def test_sign_is_a_portrait_png_with_the_limit():
	img = Image.open(io.BytesIO(sign_png(25)))
	assert img.format == "PNG"
	assert img.height / img.width == pytest.approx(5 / 4, rel=0.01)
	colors = {c for _, c in img.convert("RGB").getcolors(1 << 20)}
	assert (0, 0, 0) in colors and (255, 255, 255) in colors
	assert sign_png(25) != sign_png(35)


def test_car_picture_is_cropped_and_stamped(snap):
	data, size = car_picture(snap, passed(), "mph")
	img = Image.open(io.BytesIO(data))
	assert img.format == "JPEG" and size == img.size == (1280, 720)
	corner = np.asarray(img.convert("RGB").crop((0, 0, 300, 60)))
	assert (corner.min(axis=2) > 230).any()  # the stamp's white text on a gray picture


def test_car_picture_falls_back_to_whole_frame(snap):
	assert car_picture(snap, passed(bbox=None), "mph")[1] == (1280, 960)
	assert car_picture(snap, passed(bbox=(100, 300, 500, 200)), "mph")[1] == (1280, 960)  # too big to crop around


def test_car_picture_missing_snapshot_raises(tmp_path):
	with pytest.raises(OSError):
		car_picture(tmp_path / "gone.jpg", passed(), "mph")


def test_docx_parts_are_complete(snap):
	z = zipfile.ZipFile(io.BytesIO(reminder_docx(snap, passed(), Settings())))
	names = set(z.namelist())
	assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/_rels/document.xml.rels",
		"word/media/sign.png", "word/media/car.jpg"} <= names
	xml = {n: ET.fromstring(z.read(n)) for n in names if n.endswith((".xml", ".rels"))}
	types = xml["[Content_Types].xml"]
	defaults = {d.get("Extension") for d in types.iter(CT + "Default")}
	overrides = {o.get("PartName") for o in types.iter(CT + "Override")}
	assert "/word/document.xml" in overrides
	for n in names:  # Word refuses a part it has no content type for
		assert "/" + n in overrides or n.rsplit(".", 1)[-1] in defaults or n == "[Content_Types].xml", n
	root_rels = {r.get("Target") for r in xml["_rels/.rels"].iter(PKG + "Relationship")}
	assert "word/document.xml" in root_rels
	rels = {r.get("Id"): r.get("Target") for r in xml["word/_rels/document.xml.rels"].iter(PKG + "Relationship")}
	doc = xml["word/document.xml"]
	embeds = [b.get(R + "embed") for b in doc.iter(A + "blip")]
	assert len(embeds) == 2
	for rid in embeds:
		assert "word/" + rels[rid] in names
	ids = [d.get("id") for d in doc.iter(WP + "docPr")]
	assert len(ids) == len(set(ids)) == 2
	paras = []  # each paragraph's text, a line break as "\n"
	for para in doc.iter(W + "p"):
		text = "".join(e.text or "" if e.tag == W + "t" else "\n" for e in para.iter() if e.tag in (W + "t", W + "br"))
		if text:
			paras.append(text)
	assert "\n\n".join(paras[:2]) == MESSAGE  # one paragraph per block, so the blank line is real spacing
	assert paras[2:] == [FOOTER]
	last = [para for para in doc.iter(W + "p") if "".join(t.text or "" for t in para.iter(W + "t")) == FOOTER][0]
	assert {sz.get(W + "val") for sz in last.iter(W + "sz")} == {"28"}  # 14 pt: a footer line, not the message


def test_file_name():
	assert file_name(passed()) == "speed-reminder-2026-12-03-1200.docx"


@pytest.mark.skipif(shutil.which("soffice") is None, reason="needs LibreOffice")
@pytest.mark.parametrize("bbox", [(500, 400, 80, 60), None], ids=["cropped", "whole-frame"])
def test_reminder_fits_one_page(tmp_path, snap, bbox):
	doc = tmp_path / "reminder.docx"
	doc.write_bytes(reminder_docx(snap, passed(bbox), Settings()))
	subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/lo", "--headless", "--convert-to", "pdf",
		"--outdir", str(tmp_path), str(doc)], check=True, capture_output=True, timeout=120)
	pdf = (tmp_path / "reminder.pdf").read_bytes()
	assert len(re.findall(rb"/Type\s*/Page\b(?!s)", pdf)) == 1


def test_page_has_a_solid_border(snap):
	z = zipfile.ZipFile(io.BytesIO(reminder_docx(snap, passed(), Settings())))
	sect = ET.fromstring(z.read("word/document.xml")).find(f"{W}body/{W}sectPr")
	assert [c.tag for c in sect] == [W + "pgSz", W + "pgMar", W + "pgBorders"]  # the schema's order; Word is strict
	borders = sect.find(W + "pgBorders")
	assert borders.get(W + "offsetFrom") == "page"
	assert [c.tag for c in borders] == [W + "top", W + "left", W + "bottom", W + "right"]
	for side in borders:
		assert side.get(W + "val") == "single" and side.get(W + "color") == "000000"
		assert int(side.get(W + "sz")) == 24  # 3 pt (eighths of a point)
		assert int(side.get(W + "space")) == 24  # points in from the paper's edge, inside what printers can reach
