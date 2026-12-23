"""Tests for document validation, extraction (TXT/DOCX/PDF), cleaning, and chunking."""

from __future__ import annotations

import io
import zipfile

import docx
import pytest

from backend.documents.chunker import chunk_document
from backend.documents.cleaner import clean_text, extract_topic_tags
from backend.documents.extractor import extract_text
from backend.documents.validator import (
    DocumentValidationError,
    validate_file_upload,
    validate_pasted_text,
)


def _make_sample_docx() -> bytes:
    document = docx.Document()
    document.add_heading("Neural Networks Overview", level=1)
    document.add_paragraph(
        "Neural networks consist of interconnected layers of artificial neurons that learn "
        "representations from labeled examples. Backpropagation computes exact gradients "
        "using the chain rule so stochastic gradient descent can minimize the loss function."
    )
    document.add_heading("Regularization Techniques", level=2)
    document.add_paragraph(
        "Dropout randomly disables neurons during training to reduce co-adaptation and prevent "
        "overfitting. L2 weight decay penalizes large weights to promote smoother decision boundaries."
    )
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Technique"
    table.cell(0, 1).text = "Purpose"
    table.cell(1, 0).text = "Batch Normalization"
    table.cell(1, 1).text = "Stabilizes layer input distributions"
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def _make_minimal_pdf(text: str) -> bytes:
    """Create a valid minimal single-page PDF with embedded Helvetica text."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    header = b"%PDF-1.4\n"
    body = b""
    offsets = [0]
    pos = len(header)
    for obj in objs:
        offsets.append(pos)
        body += obj
        pos += len(obj)
    xref = f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii")
    for off in offsets[1:]:
        xref += f"{off:010d} 00000 n \n".encode("ascii")
    trailer = f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{pos}\n%%EOF\n".encode("ascii")
    return header + body + xref + trailer


def test_validate_rejects_bad_extension_and_fake_pdf():
    with pytest.raises(DocumentValidationError):
        validate_file_upload("notes.exe", b"hello world")
    with pytest.raises(DocumentValidationError):
        validate_file_upload("fake.pdf", b"not a real pdf header")


def test_validate_pasted_text_length():
    with pytest.raises(DocumentValidationError):
        validate_pasted_text("Short", "Too short")
    title, text = validate_pasted_text("Valid Notes", "Machine learning uses statistical models to learn patterns from data over time.")
    assert title == "Valid Notes"
    assert len(text) >= 40


def test_extract_docx_and_tables():
    raw = _make_sample_docx()
    validated = validate_file_upload("unit1.docx", raw)
    assert validated.extension == "docx"
    extracted = extract_text(raw, "docx")
    assert "# Neural Networks Overview" in extracted.text
    assert "Backpropagation" in extracted.text
    assert "Batch Normalization" in extracted.text


def test_extract_pdf_text():
    raw = _make_minimal_pdf("Operating systems manage CPU scheduling virtual memory and file systems efficiently.")
    validated = validate_file_upload("os_intro.pdf", raw)
    assert validated.extension == "pdf"
    extracted = extract_text(raw, "pdf")
    assert "CPU scheduling" in extracted.text
    assert extracted.page_count == 1


def test_extract_txt_latin1():
    raw = "Thermodynamics: entropy measures disorder in an isolated café system with heat flow.".encode("latin-1")
    extracted = extract_text(raw, "txt")
    assert "entropy measures disorder" in extracted.text


def test_clean_dehyphenate_and_chunk():
    noisy = "12\n\n# Algorithms\n\nDynamic pro-\ngramming solves overlapping subproblems cleanly.\n\n\n\n" + (
        "Memoization caches intermediate results to avoid redundant recursive computation across states. " * 25
    )
    cleaned = clean_text(noisy)
    assert "programming" in cleaned
    tags = extract_topic_tags(cleaned, title="Algorithms Notes")
    assert "Algorithms" in tags
    chunks = chunk_document(cleaned, chunk_size_words=90, chunk_overlap_words=20)
    assert len(chunks) >= 2
    assert chunks[0].heading == "Algorithms"
    assert all(c.token_count > 0 for c in chunks)
