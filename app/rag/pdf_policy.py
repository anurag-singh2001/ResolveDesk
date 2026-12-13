"""Safe, in-memory extraction and chunking for text-based policy PDFs.

PDF bytes and extracted text are untrusted. This module never writes the original file to disk.
Scanned, encrypted, malformed, oversized, and textless files are rejected; OCR is intentionally
not attempted, so a failure cannot silently publish a partial policy.
"""

from __future__ import annotations

import hashlib
import io
import re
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


@dataclass(frozen=True)
class ParsedPolicyPdf:
    content_hash: str
    page_count: int
    chunks: list[PdfChunk]


def parse_policy_pdf(data: bytes) -> ParsedPolicyPdf:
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
        pages = [
            (i + 1, _clean_text(page.extract_text() or "")) for i, page in enumerate(reader.pages)
        ]
    except PdfPolicyError:
        raise
    except Exception as exc:
        raise PdfPolicyError("PDF could not be read") from exc

    if not any(text.strip() for _, text in pages):
        raise PdfPolicyError("PDF has no extractable text; scanned PDFs are not supported")
    if sum(len(text) for _, text in pages) > MAX_EXTRACTED_CHARS:
        raise PdfPolicyError("PDF contains too much extracted text")
    chunks: list[PdfChunk] = []
    for page_number, text in pages:
        if not text.strip():
            continue
        heading = _page_heading(text, page_number)
        for piece in _split_text(text):
            chunks.append(
                PdfChunk(
                    number=len(chunks) + 1,
                    page_start=page_number,
                    page_end=page_number,
                    heading=heading,
                    content=piece,
                )
            )
            if len(chunks) > MAX_PDF_CHUNKS:
                raise PdfPolicyError("PDF creates too many policy chunks")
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
    """Prefer paragraphs/sentences, then split long blocks with bounded overlap."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    out: list[str] = []
    current = ""
    for block in blocks:
        if len(block) > MAX_CHUNK_CHARS:
            if current:
                out.append(current)
                current = ""
            out.extend(_split_long_block(block))
            continue
        candidate = f"{current}\n\n{block}".strip() if current else block
        if len(candidate) <= MAX_CHUNK_CHARS:
            current = candidate
        else:
            out.append(current)
            overlap = current[-CHUNK_OVERLAP_CHARS:]
            current = f"{overlap}\n\n{block}".strip()
    if current:
        out.append(current)
    return out


def _split_long_block(block: str) -> list[str]:
    parts: list[str] = []
    start = 0
    while start < len(block):
        end = min(start + MAX_CHUNK_CHARS, len(block))
        if end < len(block):
            boundary = max(block.rfind(". ", start, end), block.rfind(" ", start, end))
            if boundary > start + MAX_CHUNK_CHARS // 2:
                end = boundary + 1
        piece = block[start:end].strip()
        if piece:
            parts.append(piece)
        if end >= len(block):
            break
        start = max(end - CHUNK_OVERLAP_CHARS, start + 1)
    return parts
