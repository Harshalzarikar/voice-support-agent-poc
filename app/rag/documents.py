"""Read every supported document into simple (text, source, location) sections.

Supported files:
  .pdf   text layer via PyMuPDF, plus embedded images through OCR
  .docx  paragraphs and tables (in document order), plus embedded images through OCR
  .xlsx  each sheet turned into readable "Header: value, Header: value" rows
  .png / .jpg  text inside the image through OCR
  .txt / .md   plain text

OCR (reading text out of pictures) uses RapidOCR and runs locally, only while the
search index is being built - never during a phone call.
"""
from __future__ import annotations

import io
import logging
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import openpyxl
import pymupdf
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from PIL import Image

logger = logging.getLogger("rag.documents")

SUPPORTED_SUFFIXES = {".pdf", ".docx", ".xlsx", ".png", ".jpg", ".jpeg", ".txt", ".md"}
MIN_IMAGE_SIDE = 80  # skip tiny logos / icons: they rarely carry useful text
ROWS_PER_CHUNK = 4   # rows of a spreadsheet grouped into one section (keeps each section under CHUNK_SIZE)


@dataclass(frozen=True)
class Section:
    """One readable piece of a document, with where it came from."""
    text: str
    source: str    # file name, e.g. "policy.pdf"
    location: str  # e.g. "page 4", "sheet 'Shipping Rates' rows 2-9", "image 1"


# --- OCR: text inside images --------------------------------------------------
_ocr_engine = None


def _get_ocr():
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr_engine = RapidOCR()
    return _ocr_engine


def _join_ocr_lines(result) -> str:
    """RapidOCR returns a box per word piece. Put the pieces back into lines."""
    items = []
    for box, text, _score in result or []:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        items.append({"yc": sum(ys) / 4, "h": max(ys) - min(ys), "x": min(xs), "text": text})

    items.sort(key=lambda i: i["yc"])
    lines: list[dict] = []
    for item in items:
        last = lines[-1] if lines else None
        if last and abs(item["yc"] - last["yc"]) <= max(18.0, last["h"] * 0.6):
            last["items"].append(item)
            last["yc"] = sum(i["yc"] for i in last["items"]) / len(last["items"])
        else:
            lines.append({"yc": item["yc"], "h": item["h"], "items": [item]})

    return "\n".join(
        " ".join(p["text"].strip() for p in sorted(line["items"], key=lambda i: i["x"]))
        for line in lines
    ).strip()


def ocr_image(image_bytes: bytes) -> str:
    """Return all readable text found inside an image, or '' if none."""
    image = Image.open(io.BytesIO(image_bytes))
    width, height = image.size
    if min(width, height) < MIN_IMAGE_SIDE:
        return ""
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    array = np.array(image)
    result, _ = _get_ocr()(array)
    return _join_ocr_lines(result)


# --- One loader per file type -------------------------------------------------
def _load_pdf(path: Path) -> list[Section]:
    sections: list[Section] = []
    with pymupdf.open(path) as doc:
        for page_no, page in enumerate(doc, start=1):
            text = page.get_text("text").strip()
            if text:
                sections.append(Section(text, path.name, f"page {page_no}"))

            # Pictures on the page (charts, tables, scanned pages): read their text too.
            for image_no, info in enumerate(page.get_images(full=True), start=1):
                try:
                    raw = doc.extract_image(info[0])["image"]
                    image_text = ocr_image(raw)
                except Exception as exc:  # a broken image must not stop the whole build
                    logger.warning("OCR failed in %s page %d: %s", path.name, page_no, exc)
                    continue
                if image_text:
                    where = f"page {page_no}, image {image_no}"
                    sections.append(Section(f"[Text in image] {image_text}", path.name, where))
    return sections


def _iter_docx_blocks(doc):
    """Yield paragraphs and tables in the order they appear in the document."""
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield Paragraph(child, doc)
        elif tag == "tbl":
            yield Table(child, doc)


def _load_docx(path: Path) -> list[Section]:
    doc = Document(str(path))
    blocks: list[str] = []
    for block in _iter_docx_blocks(doc):
        if isinstance(block, Paragraph):
            if block.text.strip():
                blocks.append(block.text.strip())
        else:  # Table: one line per row, cells separated by " | "
            for row in block.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    blocks.append(" | ".join(cells))

    sections: list[Section] = []
    if blocks:
        sections.append(Section("\n\n".join(blocks), path.name, "document"))

    # Pictures inside the .docx are stored in the zip as word/media/*
    with zipfile.ZipFile(path) as archive:
        media = [n for n in archive.namelist() if n.startswith("word/media/")]
        for image_no, name in enumerate(sorted(media), start=1):
            try:
                image_text = ocr_image(archive.read(name))
            except Exception as exc:
                logger.warning("OCR failed in %s (%s): %s", path.name, name, exc)
                continue
            if image_text:
                sections.append(
                    Section(f"[Text in image] {image_text}", path.name, f"image {image_no}")
                )
    return sections


def _load_xlsx(path: Path) -> list[Section]:
    """Turn each sheet into lines like 'Region: North, Express cost: 99'."""
    workbook = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    sections: list[Section] = []
    try:
        for sheet in workbook.worksheets:
            rows = [
                ["" if cell is None else str(cell).strip() for cell in row]
                for row in sheet.iter_rows(values_only=True)
            ]
            rows = [row for row in rows if any(row)]
            if not rows:
                continue

            header = rows[0]
            data_rows = rows[1:] if len(rows) > 1 else []
            lines: list[str] = []
            if data_rows:
                for row in data_rows:
                    pairs = [
                        f"{header[i]}: {value}"
                        for i, value in enumerate(row)
                        if value and i < len(header) and header[i]
                    ]
                    if pairs:
                        lines.append(", ".join(pairs))
            else:
                lines = [", ".join(c for c in rows[0] if c)]

            # Repeat the sheet title in every section so chunks stay self-contained.
            for start in range(0, len(lines), ROWS_PER_CHUNK):
                group = lines[start:start + ROWS_PER_CHUNK]
                text = f"Sheet: {sheet.title}\n" + "\n".join(group)
                first_row = start + 2  # +1 for header, +1 because Excel counts from 1
                last_row = start + len(group) + 1
                sections.append(
                    Section(text, path.name, f"sheet '{sheet.title}', rows {first_row}-{last_row}")
                )
    finally:
        workbook.close()
    return sections


def _load_image(path: Path) -> list[Section]:
    text = ocr_image(path.read_bytes())
    return [Section(f"[Text in image] {text}", path.name, "image")] if text else []


def _load_text(path: Path) -> list[Section]:
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    return [Section(text, path.name, "document")] if text else []


_LOADERS = {
    ".pdf": _load_pdf,
    ".docx": _load_docx,
    ".xlsx": _load_xlsx,
    ".png": _load_image,
    ".jpg": _load_image,
    ".jpeg": _load_image,
    ".txt": _load_text,
    ".md": _load_text,
}


def _split_faq(section: Section) -> list[Section]:
    """If a section is a list of 'Q: ... A: ...' pairs, make one section per question.

    Several unrelated questions in one long chunk blur the meaning of that chunk,
    so retrieval gets worse. One chunk per question keeps the match sharp.
    """
    matches = list(re.finditer(r"(?m)^Q\s*[:.]", section.text))
    if len(matches) < 2:
        return [section]

    parts: list[Section] = []
    preamble = section.text[: matches[0].start()].strip()
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(section.text)
        body = section.text[match.start():end].strip()
        if i == 0 and preamble:
            body = f"{preamble}\n{body}"
        parts.append(Section(body, section.source, section.location))
    return parts


def is_document_file(path: Path) -> bool:
    """True for real documents; ignores hidden files and Office lock files (~$name.docx)."""
    if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
        return False
    return not path.name.startswith(("~$", "."))


def load_documents(docs_dir: Path) -> list[Section]:
    """Read every supported file in docs_dir, sorted by file name."""
    if not docs_dir.is_dir():
        raise FileNotFoundError(f"Documents folder not found: {docs_dir}")

    files = sorted(p for p in docs_dir.iterdir() if is_document_file(p))
    if not files:
        raise ValueError(f"No supported documents in {docs_dir}")

    sections: list[Section] = []
    for path in files:
        raw_sections = _LOADERS[path.suffix.lower()](path)
        for section in raw_sections:
            sections.extend(_split_faq(section))
        logger.info("Loaded %s", path.name)
    return sections
