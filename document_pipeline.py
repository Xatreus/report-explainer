"""Shared input limits and page-aware extraction for the UI and worker."""

from __future__ import annotations

import re
from io import BytesIO
from typing import Any

from report_utils import normalize_text

MAX_BYTES = 12 * 1024**2
MAX_CHARS = 2_000_000
MAX_PAGES = 300


class InputError(ValueError):
    """Safe to show the reader."""


def extract_pdf_pages(
    data: bytes, *, ocr_if_empty=True, language="eng", min_text_characters=24
):
    from pypdf import PdfReader

    if len(data) > MAX_BYTES or not data.startswith(b"%PDF-"):
        raise InputError("Choose a valid PDF up to 12 MB.")
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise InputError("Unlock the PDF before adding it.")
        if len(reader.pages) > MAX_PAGES:
            raise InputError("Split this PDF into files of up to 300 pages.")
        pages, total, attempts = [], 0, 0
        for number, page in enumerate(reader.pages, 1):
            text = normalize_text(page.extract_text() or "")
            source = "text"
            if ocr_if_empty and len(text) < min_text_characters and attempts < 20:
                attempts += 1
                try:
                    import pytesseract
                    from pdf2image import convert_from_bytes

                    image = convert_from_bytes(
                        data, first_page=number, last_page=number, size=2000, timeout=10
                    )[0]
                    with image:
                        ocr = normalize_text(
                            pytesseract.image_to_string(
                                image, lang=language, timeout=10
                            )
                        )
                    if len(ocr) > len(text):
                        text, source = ocr, "ocr"
                except Exception:
                    # Optional binaries or language packs may be missing. Keep selectable text.
                    ocr_if_empty = False
            total += len(text)
            if total > MAX_CHARS:
                raise InputError(
                    "Split this report into sections under two million characters."
                )
            pages.append({"page": number, "text": text, "extraction": source})
        return pages
    except InputError:
        raise
    except Exception:
        raise InputError(
            "Could not read this PDF. Try exporting it again or paste its text."
        ) from None


def read_report(name: str, data: bytes):
    if len(data) > MAX_BYTES:
        raise InputError("Each report must be 12 MB or smaller.")
    if name.lower().endswith(".pdf"):
        pages = extract_pdf_pages(data)
        text = "\n\n".join(p["text"] for p in pages)
    elif name.lower().endswith(".txt"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise InputError("Save the text file as UTF-8 and try again.") from None
        if "\0" in text or text.startswith("%PDF-"):
            raise InputError("Choose a plain UTF-8 text file or a PDF.")
        pages = None
    else:
        raise InputError("Choose a PDF or TXT file.")
    text = normalize_text(text)
    if not text:
        raise InputError("No readable text found. Paste text or enable OCR for scans.")
    if len(text) > MAX_CHARS:
        raise InputError("Split the report into sections under two million characters.")
    return text, pages


def chunk_page_records(pages: list[dict[str, Any]], *, max_words=220, overlap=40):
    """Keep line breaks for tables, page numbers for citations and bound long tokens."""
    if max_words < 1 or not 0 <= overlap < max_words:
        raise ValueError("Require max_words >= 1 and 0 <= overlap < max_words.")
    chunks = []
    for page in pages:
        text = normalize_text(page["text"])
        for block in re.split(r"\n\n(?=[A-Z][A-Z &/-]{2,60}\n)", text):
            words = re.findall(r"\S{1,500}\s*", block)
            start = 0
            while start < len(words):
                end = start
                size = 0
                while (
                    end < min(start + max_words, len(words))
                    and size + len(words[end]) <= 4000
                ):
                    size += len(words[end])
                    end += 1
                body = "".join(words[start:end]).strip()
                chunks.append(
                    {
                        "id": f"S{len(chunks) + 1}",
                        "text": body,
                        "page_start": page["page"],
                        "page_end": page["page"],
                        "extraction": page.get("extraction", "text"),
                    }
                )
                if end == len(words):
                    break
                start = end - min(overlap, (end - start) // 2)
    return chunks
