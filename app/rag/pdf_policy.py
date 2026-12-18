"""Safe, in-memory extraction and chunking for text-based policy PDFs.

PDF bytes and extracted text are untrusted. This module never writes the original file to disk.
Scanned, encrypted, malformed, oversized, and textless files are rejected; OCR is intentionally
not attempted, so a failure cannot silently publish a partial policy.
"""

from __future__ import annotations

import hashlib
import io
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from pypdf import PdfReader

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_EXTRACTED_CHARS = 2_000_000
MAX_PDF_CHUNKS = 2000
MAX_CHUNK_CHARS = 1400
CHUNK_OVERLAP_CHARS = 180


class PdfPolicyError(ValueError):
    """Safe validation failure for an uploaded policy PDF."""


@dataclass(frozen=True)
class PdfChunk:
    number: int
    page_start: int
    page_end: int
    heading: str
    content: str
    char_start: int

    def embedding_text(self, title: str) -> str:
        return _embedding_prefix(title, self.heading) + self.content


def _embedding_prefix(title: str, heading: str) -> str:
    return f"{title}. {heading}. "


@dataclass(frozen=True)
class ParsedPolicyPdf:
    content_hash: str
    page_count: int
    chunks: list[PdfChunk]


def parse_policy_pdf(
    data: bytes, *, title: str = "", fits_input: Callable[[str], bool] | None = None
) -> ParsedPolicyPdf:
    if not data:
        raise PdfPolicyError("PDF is empty")
    if len(data) > MAX_PDF_BYTES:
        raise PdfPolicyError("PDF exceeds the 10 MB limit")
    if not data.startswith(b"%PDF-"):
        raise PdfPolicyError("Upload must be a PDF file")
    try:
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise PdfPolicyError("Encrypted PDFs are not supported")
        page_count = len(reader.pages)
        if page_count == 0:
            raise PdfPolicyError("PDF has no pages")
        if page_count > MAX_PDF_PAGES:
            raise PdfPolicyError("PDF exceeds the 100 page limit")
        pages = []
        total = 0
        for number, page in enumerate(reader.pages, start=1):
            try:
                text = _clean_text(page.extract_text() or "")
            except Exception:
                raise PdfPolicyError(
                    f"Page {number} could not be read. Upload a text PDF."
                ) from None
            if not text:
                raise PdfPolicyError(
                    f"Page {number} has no extractable text. Upload a text PDF without blank "
                    "or scanned pages."
                )
            total += len(text)
            if total > MAX_EXTRACTED_CHARS:
                raise PdfPolicyError("PDF contains too much extracted text")
            pages.append(text)
    except PdfPolicyError:
        raise
    except Exception as exc:
        raise PdfPolicyError("PDF could not be read") from exc

    chunks: list[PdfChunk] = []
    for page_number, text in enumerate(pages, start=1):
        heading = _page_heading(text, page_number)
        prefix = _embedding_prefix(title, heading)
        for start, piece in _windows(text, prefix, fits_input):
            if len(chunks) >= MAX_PDF_CHUNKS:
                raise PdfPolicyError("PDF creates too many policy chunks")
            chunks.append(
                PdfChunk(len(chunks) + 1, page_number, page_number, heading, piece, start)
            )
    if not chunks:
        raise PdfPolicyError("PDF has no usable text")
    return ParsedPolicyPdf(hashlib.sha256(data).hexdigest(), page_count, chunks)


def _clean_text(value: str) -> str:
    value = value.replace("\x00", " ").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in value.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line for line in lines if line)).strip()


def _page_heading(text: str, page_number: int) -> str:
    for line in text.splitlines():
        candidate = line.strip()
        if 3 <= len(candidate) <= 160:
            return candidate
    return f"Policy page {page_number}"


def _split_text(text: str) -> list[str]:
    return [piece for _, piece in _windows(text, "", None)]


def _windows(
    text: str, prefix: str, fits_input: Callable[[str], bool] | None
) -> Iterator[tuple[int, str]]:
    """Slice the cleaned page without dropping characters, even at dense token boundaries."""
    start = covered = 0
    while covered < len(text):
        end = min(start + MAX_CHUNK_CHARS, len(text))
        while True:
            if end < len(text):
                boundary = max(text.rfind("\n", start, end), text.rfind(" ", start, end))
                if boundary > max(covered, (start + end) // 2):
                    end = boundary + 1
            piece = text[start:end]
            if fits_input is None or fits_input(prefix + piece):
                break
            # Dense text can overflow the tokenizer well below the character cap.
            # Sacrifice overlap before rejecting a page that cannot make progress.
            end = (start + end) // 2
            if end <= covered:
                if start == covered:
                    raise PdfPolicyError(
                        "PDF text exceeds the indexing limit. Try a shorter title."
                    )
                start, end = covered, min(covered + MAX_CHUNK_CHARS, len(text))
        yield start, piece
        covered = end
        start = end - min(CHUNK_OVERLAP_CHARS, len(piece) // 3)
