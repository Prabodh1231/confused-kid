"""Turn an uploaded syllabus file into plain text.

* PDF with a text layer, .docx, .txt/.md: read locally, no API needed.
* Photos (.png/.jpg/.webp) and scanned PDFs (no text layer): sent to a vision-capable model.
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass, field

from .llm import LLMBackend, LLMError, Message

IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
TEXT_TYPES = ("txt", "md")
UPLOAD_TYPES = ["pdf", "docx", *TEXT_TYPES, *IMAGE_TYPES]
MAX_OCR_PAGES = 12
MAX_IMAGE_BYTES = 4_500_000

OCR_SYSTEM = (
    "You transcribe photos and scans of university syllabus documents. Output the document's text "
    "exactly as written, top to bottom, keeping line breaks, headings (semester, course code and "
    "title, unit or module numbers) and lists. Don't summarize, translate, explain or add anything."
)


class IngestError(ValueError):
    """The file couldn't be read. ``needs_ai`` is True when a vision model would help."""

    def __init__(self, message: str, needs_ai: bool = False):
        super().__init__(message)
        self.needs_ai = needs_ai


@dataclass
class Extracted:
    text: str
    method: str                       # "pdf-text", "docx", "text", "vision"
    notes: list[str] = field(default_factory=list)


def _ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _pdf_text(data: bytes) -> tuple[str, list]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as e:  # pypdf raises several error types for broken files
        raise IngestError(f"This PDF couldn't be opened ({type(e).__name__}).") from e
    texts, pages = [], list(reader.pages)
    for page in pages:
        try:
            texts.append(page.extract_text() or "")
        except Exception:
            texts.append("")
    return "\n".join(texts), pages


def _docx_text(data: bytes) -> str:
    import docx

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as e:
        raise IngestError(f"This Word file couldn't be opened ({type(e).__name__}).") from e
    lines = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells = []
            for cell in row.cells:
                cell_text = cell.text.strip()
                if cell_text and cell_text not in cells:
                    cells.append(cell_text)
            lines.append("   ".join(cells))
    return "\n".join(lines)


def _pdf_page_images(pages) -> list[tuple[bytes, str]]:
    images: list[tuple[bytes, str]] = []
    for page in pages[:MAX_OCR_PAGES]:
        try:
            page_images = list(page.images)
        except Exception:
            continue
        if page_images:
            # A scanned page is usually one big image; take the largest on the page.
            img = max(page_images, key=lambda im: len(im.data))
            mime = IMAGE_TYPES.get(_ext(img.name), "")
            images.append(_shrink(img.data, mime))
    return images


def _shrink(data: bytes, mime: str) -> tuple[bytes, str]:
    """Keep images under the API size limit and in a supported format by re-encoding as JPEG."""
    if len(data) <= MAX_IMAGE_BYTES and mime in IMAGE_TYPES.values():
        return data, mime
    try:
        from PIL import Image

        im = Image.open(io.BytesIO(data))
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
        for max_dim, quality in ((2000, 85), (1600, 75), (1200, 65)):
            im.thumbnail((max_dim, max_dim))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=quality)
            if out.tell() <= MAX_IMAGE_BYTES or quality == 65:
                return out.getvalue(), "image/jpeg"
    except Exception:
        return data, mime or "image/png"
    return data, mime or "image/png"


def ocr_images(backend: LLMBackend, images: list[tuple[bytes, str]]) -> str:
    """Transcribe page images one by one with the vision model."""
    texts = []
    for i, image in enumerate(images, start=1):
        msg = Message("user", f"Transcribe page {i} of the syllabus.", images=(image,))
        try:
            texts.append(backend.complete(role="vision", system=OCR_SYSTEM, messages=[msg]))
        except LLMError as e:
            if len(images) > 1 and e.kind == "rate_limit":
                time.sleep(1.5)
                texts.append(backend.complete(role="vision", system=OCR_SYSTEM, messages=[msg]))
            else:
                raise
    return "\n\n".join(texts)


def extract_text(filename: str, data: bytes, backend: LLMBackend | None = None) -> Extracted:
    """Read an uploaded syllabus. Raises IngestError (with needs_ai) or LLMError."""
    ext = _ext(filename)
    if ext in TEXT_TYPES:
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            return Extracted(data.decode("utf-16"), "text")
        try:
            return Extracted(data.decode("utf-8-sig"), "text")
        except UnicodeDecodeError:
            return Extracted(data.decode("cp1252", errors="replace"), "text")
    if ext == "docx":
        return Extracted(_docx_text(data), "docx")
    if ext == "pdf":
        text, pages = _pdf_text(data)
        if len(text.strip()) >= 80:
            return Extracted(text, "pdf-text")
        images = _pdf_page_images(pages)
        if not images:
            raise IngestError("This PDF has no readable text or page images.")
        if backend is None:
            raise IngestError("This looks like a scanned PDF. Reading scans needs an AI model: choose "
                              "OpenRouter or Anthropic in Settings, or paste the text instead.", needs_ai=True)
        notes = [f"Read {len(images)} scanned page(s) with the vision model."]
        if len(pages) > MAX_OCR_PAGES:
            notes.append(f"Only the first {MAX_OCR_PAGES} of {len(pages)} pages were read.")
        return Extracted(ocr_images(backend, images), "vision", notes)
    if ext in IMAGE_TYPES:
        if backend is None:
            raise IngestError("Reading a photo of a syllabus needs an AI model: choose OpenRouter or "
                              "Anthropic in Settings, or paste the text instead.", needs_ai=True)
        return Extracted(ocr_images(backend, [_shrink(data, IMAGE_TYPES[ext])]), "vision")
    raise IngestError(f"Unsupported file type '.{ext}'. Use PDF, Word (.docx), text, or a photo.")


__all__ = ["Extracted", "IngestError", "LLMError", "UPLOAD_TYPES", "extract_text", "ocr_images"]
