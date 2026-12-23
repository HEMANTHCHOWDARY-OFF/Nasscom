"""Text extraction from PDF, DOCX, and TXT study materials."""

from __future__ import annotations

import io
from dataclasses import dataclass

from backend.documents.validator import DocumentValidationError

try:
    from pypdf import PdfReader  # type: ignore
except ImportError:  # pragma: no cover - fallback for PyPDF2 environments
    try:
        from PyPDF2 import PdfReader  # type: ignore
    except ImportError:
        PdfReader = None  # type: ignore

try:
    import docx  # type: ignore
except ImportError:  # pragma: no cover
    docx = None  # type: ignore


@dataclass(frozen=True)
class ExtractionResult:
    text: str
    page_count: int


def extract_text(raw_bytes: bytes, extension: str) -> ExtractionResult:
    """Dispatch text extraction based on validated file extension."""
    ext = extension.lower().lstrip(".")
    if ext == "pdf":
        return _extract_pdf(raw_bytes)
    if ext == "docx":
        return _extract_docx(raw_bytes)
    if ext == "txt":
        return _extract_txt(raw_bytes)
    raise DocumentValidationError(f"Unsupported extension for extraction: .{ext}")


def _extract_pdf(raw_bytes: bytes) -> ExtractionResult:
    if PdfReader is None:
        raise DocumentValidationError(
            "PDF extraction library (pypdf/PyPDF2) is not installed on the server."
        )
    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
        if getattr(reader, "is_encrypted", False):
            try:
                decrypted = reader.decrypt("")
                if not decrypted:
                    raise DocumentValidationError(
                        "This PDF is password-protected. Please unlock it before uploading."
                    )
            except DocumentValidationError:
                raise
            except Exception as exc:
                raise DocumentValidationError(
                    "Unable to decrypt this password-protected PDF."
                ) from exc

        pages: list[str] = []
        for idx, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            if page_text.strip():
                pages.append(f"## Page {idx}\n{page_text.strip()}")

        return ExtractionResult(text="\n\n".join(pages), page_count=max(1, len(reader.pages)))
    except DocumentValidationError:
        raise
    except Exception as exc:
        raise DocumentValidationError(f"Failed to read PDF content: {exc}") from exc


def _extract_docx(raw_bytes: bytes) -> ExtractionResult:
    if docx is None:
        raise DocumentValidationError(
            "DOCX extraction library (python-docx) is not installed on the server."
        )
    try:
        document = docx.Document(io.BytesIO(raw_bytes))
        blocks: list[str] = []

        for para in document.paragraphs:
            text = (para.text or "").strip()
            if not text:
                continue
            style_name = (para.style.name or "").lower() if para.style else ""
            if "heading 1" in style_name or style_name == "title":
                blocks.append(f"# {text}")
            elif "heading 2" in style_name:
                blocks.append(f"## {text}")
            elif "heading" in style_name:
                blocks.append(f"### {text}")
            else:
                blocks.append(text)

        for table in document.tables:
            table_rows: list[str] = []
            for row in table.rows:
                cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if any(cells):
                    table_rows.append(" | ".join(cells))
            if table_rows:
                blocks.append("\n".join(table_rows))

        combined = "\n\n".join(blocks)
        estimated_pages = max(1, round(len(combined.split()) / 350)) if combined else 1
        return ExtractionResult(text=combined, page_count=estimated_pages)
    except DocumentValidationError:
        raise
    except Exception as exc:
        raise DocumentValidationError(f"Failed to read DOCX content: {exc}") from exc


def _extract_txt(raw_bytes: bytes) -> ExtractionResult:
    # Only attempt UTF-16 when a BOM is present; otherwise even-length Latin-1 bytes decode to CJK mojibake.
    if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ("utf-16", "utf-8-sig", "utf-8", "cp1252", "latin-1")
    else:
        encodings = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
    for encoding in encodings:
        try:
            decoded = raw_bytes.decode(encoding)
            estimated_pages = max(1, round(len(decoded.split()) / 350)) if decoded.strip() else 1
            return ExtractionResult(text=decoded, page_count=estimated_pages)
        except UnicodeDecodeError:
            continue
    raise DocumentValidationError("Unable to decode TXT file encoding.")
