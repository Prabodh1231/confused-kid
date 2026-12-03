import io
from pathlib import Path

import pytest
from conftest import FakeBackend

from confused_kid.ingest import IngestError, extract_text
from confused_kid.syllabus import parse_syllabus_text

FIXTURES = Path(__file__).parent / "fixtures"


def _scan_pdf(text: str) -> bytes:
    """An image-only PDF, like a scanned page."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (800, 400), "white")
    ImageDraw.Draw(img).text((20, 20), text, fill="black")
    out = io.BytesIO()
    img.save(out, "PDF")
    return out.getvalue()


def test_text_pdf_is_read_offline():
    ex = extract_text("syllabus.pdf", (FIXTURES / "sample_syllabus.pdf").read_bytes())
    assert ex.method == "pdf-text"
    assert parse_syllabus_text(ex.text).counts[:3] == (2, 4, 18)


def test_docx_is_read_offline(sample_text):
    import docx

    d = docx.Document()
    for line in sample_text.splitlines():
        d.add_paragraph(line)
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Unit VI", "Graphs: BFS, DFS, shortest paths"
    buf = io.BytesIO()
    d.save(buf)
    ex = extract_text("syllabus.docx", buf.getvalue())
    assert ex.method == "docx" and "Graphs: BFS" in ex.text
    assert parse_syllabus_text(ex.text).counts[0] == 2


def test_txt_with_bom_and_latin1():
    assert extract_text("a.txt", "﻿Unit 1: Sets".encode("utf-8")).text == "Unit 1: Sets"
    assert "café" in extract_text("a.txt", "Unit 1: café".encode("latin-1")).text


def test_scanned_pdf_needs_ai_then_uses_vision_model():
    data = _scan_pdf("UNIT I: Sets and relations")
    with pytest.raises(IngestError) as e:
        extract_text("scan.pdf", data)
    assert e.value.needs_ai
    backend = FakeBackend("UNIT I: Sets, relations, functions")
    ex = extract_text("scan.pdf", data, backend)
    assert ex.method == "vision" and ex.text.startswith("UNIT I")
    call = backend.calls[0]
    assert call["role"] == "vision" and call["messages"][0].images
    assert call["messages"][0].images[0][1].startswith("image/")


def test_photo_upload_uses_vision_model():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (50, 50), "white").save(buf, "PNG")
    with pytest.raises(IngestError):
        extract_text("photo.png", buf.getvalue())
    backend = FakeBackend("SEMESTER I\nUnit 1: Logic")
    ex = extract_text("photo.png", buf.getvalue(), backend)
    assert "Unit 1" in ex.text and backend.calls[0]["messages"][0].images[0][1] == "image/png"


def test_unsupported_and_broken_files():
    with pytest.raises(IngestError, match="Unsupported"):
        extract_text("slides.pptx", b"x")
    with pytest.raises(IngestError):
        extract_text("broken.pdf", b"%PDF-1.4 garbage")


def test_shrink_handles_rgba_and_unknown_format_and_docx_dedups_cells():
    import docx
    from PIL import Image

    from confused_kid.ingest import MAX_IMAGE_BYTES, _docx_text, _shrink

    rgba = io.BytesIO()
    Image.new("RGBA", (20, 20), (0, 0, 0, 0)).save(rgba, "PNG")
    out, mime = _shrink(rgba.getvalue(), "")
    assert mime == "image/jpeg" and len(out) <= MAX_IMAGE_BYTES
    assert Image.open(io.BytesIO(out)).getpixel((10, 10))[0] > 200   # transparent -> white, not black

    d = docx.Document()
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "  Unit I ", "Unit I  "
    buf = io.BytesIO()
    d.save(buf)
    assert _docx_text(buf.getvalue()).strip() == "Unit I"
