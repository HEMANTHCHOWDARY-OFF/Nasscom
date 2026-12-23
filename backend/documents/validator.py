"""Document validation utilities for study material uploads and pasted text."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {"pdf", "docx", "txt"}

EXTENSION_TO_MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
}

MIN_TEXT_LENGTH = 40
MAX_PASTE_LENGTH = 500_000


class DocumentValidationError(ValueError):
    """Raised when an uploaded file or pasted study text fails validation."""


@dataclass(frozen=True)
class ValidatedUpload:
    safe_filename: str
    extension: str
    mime_type: str
    size_bytes: int


def get_extension(filename: str) -> str:
    return Path(filename or "").suffix.lower().lstrip(".")


def validate_file_upload(
    filename: str,
    raw_bytes: bytes,
    max_upload_mb: int = 15,
) -> ValidatedUpload:
    """Validate filename, extension, file size, and basic binary signature."""
    if not filename or not filename.strip():
        raise DocumentValidationError("Please choose a file to upload.")

    ext = get_extension(filename)
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentValidationError(
            f"Unsupported file type '.{ext or 'unknown'}'. Upload a PDF, DOCX, or TXT file."
        )

    size_bytes = len(raw_bytes or b"")
    if size_bytes == 0:
        raise DocumentValidationError("The uploaded file is empty.")

    max_bytes = max_upload_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise DocumentValidationError(
            f"File exceeds the {max_upload_mb} MB upload limit."
        )

    if ext == "pdf" and not raw_bytes.lstrip()[:5].startswith(b"%PDF-"):
        raise DocumentValidationError(
            "Invalid PDF file header. Please verify the file is a valid PDF document."
        )

    if ext == "docx" and not raw_bytes[:4].startswith(b"PK\x03\x04"):
        raise DocumentValidationError(
            "Invalid DOCX archive. Please upload a valid Microsoft Word (.docx) document."
        )

    if ext == "txt" and b"\x00" in raw_bytes[:4096]:
        # Allow UTF-16 BOM text files while rejecting binary payloads
        if not raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
            raise DocumentValidationError(
                "The uploaded .txt file appears to contain binary data."
            )

    safe_name = secure_filename(filename) or f"study_material.{ext}"
    if get_extension(safe_name) != ext:
        safe_name = f"{Path(safe_name).stem or 'study_material'}.{ext}"

    return ValidatedUpload(
        safe_filename=safe_name,
        extension=ext,
        mime_type=EXTENSION_TO_MIME[ext],
        size_bytes=size_bytes,
    )


def validate_extracted_text(text: str, source_label: str = "content") -> str:
    """Ensure extracted or pasted text contains enough readable study material."""
    cleaned = (text or "").strip()
    if not cleaned:
        raise DocumentValidationError(
            f"No readable text was found in this {source_label}. "
            "If this is a scanned image PDF, please paste the text directly or run OCR first."
        )
    if len(cleaned) < MIN_TEXT_LENGTH:
        raise DocumentValidationError(
            f"Study {source_label} is too short ({len(cleaned)} characters). "
            f"Provide at least {MIN_TEXT_LENGTH} characters for meaningful chunking and RAG retrieval."
        )
    if len(cleaned) > MAX_PASTE_LENGTH:
        raise DocumentValidationError(
            f"Study {source_label} exceeds the {MAX_PASTE_LENGTH:,}-character limit."
        )
    return cleaned


def validate_pasted_text(title: str, text: str) -> Tuple[str, str]:
    """Validate direct text submission."""
    clean_title = (title or "").strip()
    if not clean_title:
        raise DocumentValidationError("Please provide a title for your study notes.")
    if len(clean_title) > 160:
        clean_title = clean_title[:160].strip()
    validated_text = validate_extracted_text(text, source_label="notes")
    return clean_title, validated_text
