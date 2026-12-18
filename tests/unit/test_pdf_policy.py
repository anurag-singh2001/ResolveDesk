from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from app.rag import embeddings, pdf_policy
from app.rag.pdf_policy import (
    CHUNK_OVERLAP_CHARS,
    MAX_CHUNK_CHARS,
    MAX_PDF_BYTES,
    PdfPolicyError,
    _split_text,
    parse_policy_pdf,
)


def _blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    from io import BytesIO

    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("protected")
    from io import BytesIO

    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _text_pdf(page_texts: list[str | None]) -> bytes:
    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    for text in page_texts:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        if text is None:
            # Draw one grey pixel on a page without a text layer.
            stream.set_data(b"q 72 0 0 72 0 0 cm BI /W 1 /H 1 /CS /G /BPC 8 ID \x80 EI Q")
        else:
            encoded = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream.set_data(f"BT /F1 12 Tf 72 720 Td ({encoded}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    from io import BytesIO

    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_rejects_non_pdf_and_oversized_input():
    with pytest.raises(PdfPolicyError, match="must be a PDF"):
        parse_policy_pdf(b"not a pdf")
    with pytest.raises(PdfPolicyError, match="10 MB"):
        parse_policy_pdf(b"%PDF-" + b"0" * MAX_PDF_BYTES)


def test_rejects_scanned_or_blank_pdf_without_creating_chunks():
    with pytest.raises(PdfPolicyError, match="no extractable text"):
        parse_policy_pdf(_blank_pdf())


def test_rejects_encrypted_and_malformed_pdfs():
    with pytest.raises(PdfPolicyError, match="Encrypted"):
        parse_policy_pdf(_encrypted_pdf())
    with pytest.raises(PdfPolicyError, match="could not be read"):
        parse_policy_pdf(b"%PDF-1.7\nthis is truncated")


def test_extracts_each_page_and_records_page_reference():
    short_page = "Keep receipt."
    long_page = "Policy words about refunds and timing. " * 100
    parsed = parse_policy_pdf(_text_pdf([short_page, long_page]))
    assert parsed.page_count == 2
    assert any(short_page in chunk.content and chunk.page_start == 1 for chunk in parsed.chunks)
    assert any(chunk.page_start == 2 and "refunds" in chunk.content for chunk in parsed.chunks)
    assert all(chunk.page_start == chunk.page_end for chunk in parsed.chunks)


def test_chunking_bounds_chunk_size_and_overlaps_adjacent_chunks():
    text = ("A policy sentence with useful business rules. " * 140).strip()
    chunks = _split_text(text)
    assert len(chunks) > 1
    assert all(0 < len(chunk) <= MAX_CHUNK_CHARS for chunk in chunks)
    assert any(chunks[i][-CHUNK_OVERLAP_CHARS:] in chunks[i + 1] for i in range(len(chunks) - 1))


def test_short_nonempty_text_is_not_discarded_by_chunker():
    assert _split_text("No refunds.") == ["No refunds."]


def test_textless_page_fails_before_any_tokenization():
    data = _text_pdf(["Refund policy", None, "Do not discard this clause."])
    with pytest.raises(PdfPolicyError, match="Page 2 has no extractable text"):
        parse_policy_pdf(data, fits_input=lambda _: pytest.fail("Partial PDF reached indexing"))


@pytest.mark.parametrize("text", ["a" * 9001, "a " * 1600 + "end", "!?" * 1234 + "tail"])
def test_token_budget_includes_metadata_and_offsets_cover_entire_page(monkeypatch, text):
    checked = set()

    def tokenize(texts):
        # A dense test tokenizer. Simulate FastEmbed's capped IDs and separate overflow.
        (candidate,) = texts
        if len(candidate) <= 510:
            checked.add(candidate)
        return [SimpleNamespace(ids=range(512), overflowing=len(candidate) > 510)]

    model = SimpleNamespace(model=SimpleNamespace(tokenize=tokenize))
    monkeypatch.setattr(embeddings, "_model", lambda name, local: model)
    title = "T" * 200
    parsed = parse_policy_pdf(
        _text_pdf([text]), title=title, fits_input=embeddings.FastEmbedder().fits_input
    )
    assert len(parsed.chunks) > 1
    covered = 0
    for chunk in parsed.chunks:
        assert chunk.embedding_text(title) in checked
        assert 0 <= covered - chunk.char_start <= CHUNK_OVERLAP_CHARS
        assert 0 < len(chunk.content) <= MAX_CHUNK_CHARS
        end = chunk.char_start + len(chunk.content)
        assert end > covered
        assert text[chunk.char_start : end] == chunk.content
        covered = end
    assert covered == len(text)


def test_chunk_and_extraction_limits_reject_the_whole_document(monkeypatch):
    data = _text_pdf(["First", "Second"])
    with pytest.raises(PdfPolicyError, match="indexing limit"):
        parse_policy_pdf(data, fits_input=lambda _: False)
    monkeypatch.setattr(pdf_policy, "MAX_PDF_CHUNKS", 1)
    with pytest.raises(PdfPolicyError, match="too many policy chunks"):
        parse_policy_pdf(data)
    monkeypatch.setattr(pdf_policy, "MAX_EXTRACTED_CHARS", 10)
    with pytest.raises(PdfPolicyError, match="too much extracted text"):
        parse_policy_pdf(data)


def test_paragraph_overlap_never_exceeds_character_budget():
    first, second = "a" * 1320, "b" * 1390
    pieces = _split_text(first + "\n\n" + second)
    assert all(len(piece) <= MAX_CHUNK_CHARS for piece in pieces)
    assert pieces[-1].endswith("b" * CHUNK_OVERLAP_CHARS)
