"""Document intake: validation, chunking that keeps source locators, page rendering and phrase location.
Uploaded files are untrusted: only the type and size are trusted, never their name."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Any

import pymupdf

ALLOWED_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".bmp": "image/bmp",
}
MAGIC = {
    ".pdf": b"%PDF",
    ".docx": b"PK\x03\x04",
    ".xlsx": b"PK\x03\x04",
    ".png": b"\x89PNG",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".bmp": b"BM",
}
OFFICE_MARKER = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml"}


class UploadError(ValueError):
    """Message is written to be shown to the person who uploaded the file."""


def accepted_types(allow_images: bool = False) -> dict[str, str]:
    return {**ALLOWED_TYPES, **(IMAGE_TYPES if allow_images else {})}


def validate_upload(filename: str, data: bytes, max_bytes: int, allow_images: bool = False) -> tuple[str, str]:
    """Check size, extension and real content. Returns (extension, mime type)."""
    if not data:
        raise UploadError("The file is empty.")
    if len(data) > max_bytes:
        raise UploadError(f"The file is larger than the {max_bytes // (1024 * 1024)} MB limit.")
    types = accepted_types(allow_images)
    ext = Path(filename or "").suffix.lower()
    if ext not in types:
        if ext in IMAGE_TYPES:
            raise UploadError(
                "Photos and scans in this format can only be read by Azure AI Document Intelligence, which is not "
                "connected. Upload the document as a PDF, Word or Excel file."
            )
        raise UploadError("Only PDF, DOCX and XLSX files can be analysed.")
    magic = MAGIC[ext]
    head = data.lstrip()[:8]
    if not head.startswith(magic) and not data[:1024].lstrip().startswith(magic):
        raise UploadError(f"The file content does not match its type. Save it again as a {ext.lstrip('.').upper()} file.")
    marker = OFFICE_MARKER.get(ext)
    if marker:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = set(zf.namelist())
        except zipfile.BadZipFile as e:
            raise UploadError(f"The file is not a valid {ext.lstrip('.').upper()} file. Save it again.") from e
        if marker not in names:
            raise UploadError(f"The file content does not match its type. Save it again as a {ext.lstrip('.').upper()} file.")
    return ext, types[ext]


def safe_name(filename: str) -> str:
    name = Path(filename or "document").name
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name).strip(" ._") or "document"
    return name[-180:]


HEADING = re.compile(r"^(?P<num>\d+(?:\.\d+){0,3}|[A-Z](?:\.\d+)?)\s+(?P<title>[A-Z][^\n.]{2,90})$")


def chunk_document(extracted: dict[str, Any], target_words: int = 160, max_words: int = 300) -> list[dict[str, Any]]:
    """Chunks that never cross a page or worksheet. Each chunk carries its page, the section it sits in, and a
    locator naming the paragraphs, table row or worksheet row it was taken from."""
    chunks: list[dict[str, Any]] = []
    for pg in extracted["pages"]:
        blocks = pg.get("blocks")
        if blocks:
            chunks.extend(_chunk_blocks(pg, blocks, target_words, max_words))
        else:
            chunks.extend(_chunk_plain_page(pg, extracted.get("kind") == "pdf", target_words, max_words))
    for i, c in enumerate(chunks):
        c["index"] = i
    return chunks


def _emit(out: list, pg: dict, text: str, parts: list, section: str | None, **extra: Any) -> None:
    first = parts[0][0]
    loc = dict(first["locator"])
    if len(parts) > 1 and "paragraph" in loc:
        loc["paragraphs"] = [b["locator"]["paragraph"] for b, _t in parts if "paragraph" in b["locator"]]
        loc.pop("paragraph", None)
    polygons = [p for b, _t in parts for p in b["locator"].get("polygons", [])]
    if polygons:
        loc["polygons"] = polygons
    out.append(
        {
            "page": pg["page"],
            "text": text,
            "section": section,
            "paragraph": first.get("paragraph"),
            "row": first.get("row"),
            "locator": loc,
            "sheet": pg.get("sheet"),
            "context": None,
            "kind": "paragraph",
            **extra,
        }
    )


def _chunk_blocks(pg: dict, blocks: list[dict[str, Any]], target_words: int, max_words: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    buf: list[tuple[dict[str, Any], str]] = []
    buf_words = 0
    section: str | None = None
    header_text: str | None = None

    def flush() -> None:
        nonlocal buf, buf_words
        if buf:
            text = " ".join(t for _b, t in buf).strip()
            if text:
                _emit(out, pg, text, buf, section)
        buf, buf_words = [], 0

    for b in blocks:
        text = (b.get("text") or "").strip()
        if not text:
            continue
        btype = b.get("type", "paragraph")
        if b.get("section"):
            section = b["section"]  # the reader already knows which heading this block sits under
        if btype == "sheet_header":
            header_text = text
            continue
        if btype == "paragraph" and b.get("role") in ("title", "sectionHeading") and len(text.split()) <= 18:
            flush()
            section = text[:120]
            continue
        if btype in ("table_row", "sheet_row", "sheet_text"):
            flush()  # a row is kept whole and on its own, so a hit points at one row
            _emit(
                out,
                pg,
                text,
                [(b, text)],
                b.get("section") or section or pg.get("sheet"),
                context=header_text if btype == "sheet_row" else None,
                kind=btype,
            )
            continue
        words = text.split()
        if len(words) > max_words:  # split an over-long paragraph by sentences
            for part in _split_long(text, max_words):
                n = len(part.split())
                if buf_words + n > target_words and buf:
                    flush()
                buf.append((b, part))
                buf_words += n
            continue
        n = len(words)
        if buf_words + n > target_words and buf:
            flush()
        buf.append((b, text))
        buf_words += n
    flush()
    return out


def _chunk_plain_page(pg: dict, is_pdf: bool, target_words: int, max_words: int) -> list[dict[str, Any]]:
    """For extracted text that arrived without block information: split the page text itself."""
    section = None
    located: list[dict[str, Any]] = []
    for j, text in enumerate(_paragraphs(pg["text"]) if is_pdf else [pg["text"]]):
        text = text.strip()
        if not text:
            continue
        m = HEADING.match(text)
        if m and len(text.split()) <= 16:
            section = text[:120]
        located.append({"type": "paragraph", "text": text, "paragraph": j, "row": None, "section": section, "locator": {"kind": "page_only", "page": pg["page"], "paragraph": j}})
    return _chunk_blocks(pg, located, target_words, max_words)


def _paragraphs(text: str) -> list[str]:
    out, buf = [], []
    for line in text.split("\n"):
        if line.strip() == "":
            if buf:
                out.append(" ".join(buf))
                buf = []
            continue
        buf.append(line.strip())
    if buf:
        out.append(" ".join(buf))
    return out


def _split_long(text: str, max_words: int) -> list[str]:
    sentences = re.split(r"(?<=[.;:])\s+(?=[A-Z0-9(\"“])", text)
    parts, buf, n = [], [], 0
    for s in sentences:
        w = len(s.split())
        if n + w > max_words and buf:
            parts.append(" ".join(buf))
            buf, n = [], 0
        buf.append(s)
        n += w
    if buf:
        parts.append(" ".join(buf))
    return parts


def render_page(path: str | Path, page_no: int, dpi: int = 110) -> tuple[bytes, list[float]]:
    """A PDF page as PNG, or the image file itself (photos and scans are their own page)."""
    p = Path(path)
    if p.suffix.lower() in IMAGE_TYPES:
        if page_no != 1:
            raise UploadError(f"Page {page_no} does not exist in this document.")
        from .di.local import image_size

        return p.read_bytes(), (image_size(p) or [0, 0])  # type: ignore[return-value]
    if p.suffix.lower() != ".pdf":
        raise UploadError("Page images are available for PDF files only.")
    doc = pymupdf.open(str(p))
    if not 1 <= page_no <= doc.page_count:
        raise UploadError(f"Page {page_no} does not exist in this document.")
    page = doc[page_no - 1]
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    size = [round(page.rect.width, 2), round(page.rect.height, 2)]
    doc.close()
    return pix.tobytes("png"), size


def locate_phrase(path: str | Path, page_no: int, phrase: str) -> dict[str, Any]:
    """Rectangles (in PDF points) of a phrase on a page. Long phrases are located by their first, middle and last
    few words, so a line break or hyphenation inside the phrase does not defeat the search."""
    doc = pymupdf.open(str(Path(path)))
    if not 1 <= page_no <= doc.page_count:
        return {"rects": [], "page_size": None}
    page = doc[page_no - 1]
    size = [round(page.rect.width, 2), round(page.rect.height, 2)]
    phrase = " ".join(phrase.split())
    rects: list[list[float]] = []
    found = page.search_for(phrase) if phrase else []
    if found:
        rects = [[round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2)] for r in found]
    else:
        words = phrase.split()
        if words:
            segs = []
            if len(words) <= 14:
                segs = [" ".join(words)]
            else:
                segs = [" ".join(words[:8]), " ".join(words[len(words) // 2 - 4: len(words) // 2 + 4]), " ".join(words[-8:])]
            for seg in segs:
                for r in page.search_for(seg):
                    rects.append([round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2)])
    doc.close()
    return {"rects": rects, "page_size": size}
