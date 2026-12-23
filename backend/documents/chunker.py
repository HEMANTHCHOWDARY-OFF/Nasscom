"""Structure-aware overlapping document chunker for RAG indexing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_HEADING_MD_RE = re.compile(r"^\s{0,3}#{1,4}\s+(.+?)\s*$")
_HEADING_NUM_RE = re.compile(r"^\d+(?:\.\d+){0,3}[\).:]?\s+[A-Z][^\n]{2,70}$")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[#])")


@dataclass(frozen=True)
class TextChunk:
    chunk_index: int
    heading: str
    content: str
    token_count: int
    metadata: dict = field(default_factory=dict)


def _is_heading_line(line: str) -> tuple[bool, str]:
    stripped = line.strip()
    if not stripped:
        return False, ""
    md = _HEADING_MD_RE.match(stripped)
    if md:
        return True, md.group(1).strip()
    if _HEADING_NUM_RE.match(stripped) and not stripped.endswith("."):
        return True, stripped
    # Short ALL-CAPS standalone headings (e.g., "KEY DEFINITIONS")
    if (
        3 <= len(stripped) <= 64
        and stripped.isupper()
        and any(ch.isalpha() for ch in stripped)
        and len(stripped.split()) <= 8
    ):
        return True, stripped.title()
    return False, ""


def _estimate_tokens(text: str) -> int:
    return max(1, round(len(text.split()) * 1.33))


def _split_long_paragraph(paragraph: str, max_words: int) -> list[str]:
    words = paragraph.split()
    if len(words) <= max_words:
        return [paragraph]

    sentences = _SENTENCE_SPLIT_RE.split(paragraph)
    if len(sentences) == 1:
        # Hard word wrap fallback for giant unbroken text blocks
        return [
            " ".join(words[i : i + max_words])
            for i in range(0, len(words), max_words)
        ]

    parts: list[str] = []
    current: list[str] = []
    current_words = 0
    for sentence in sentences:
        s_words = len(sentence.split())
        if current and current_words + s_words > max_words:
            parts.append(" ".join(current))
            current = [sentence]
            current_words = s_words
        else:
            current.append(sentence)
            current_words += s_words
    if current:
        parts.append(" ".join(current))
    return parts


def chunk_document(
    cleaned_text: str,
    chunk_size_words: int = 220,
    chunk_overlap_words: int = 45,
) -> list[TextChunk]:
    """Divide cleaned study material into coherent overlapping chunks."""
    if not cleaned_text or not cleaned_text.strip():
        return []

    chunk_size_words = max(60, chunk_size_words)
    chunk_overlap_words = min(chunk_size_words // 2, max(10, chunk_overlap_words))

    # Build atomic units preserving section headings and page hints
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned_text) if p.strip()]
    units: list[tuple[str, str, int | None]] = []
    current_heading = "Overview"
    current_page: int | None = None

    for para in paragraphs:
        lines = para.split("\n")
        first_line = lines[0].strip()
        is_heading, heading_text = _is_heading_line(first_line)
        if is_heading:
            page_match = re.fullmatch(r"Page\s+(\d+)", heading_text, flags=re.IGNORECASE)
            if page_match:
                current_page = int(page_match.group(1))
            else:
                current_heading = heading_text
            remainder = "\n".join(lines[1:]).strip()
            if remainder:
                for piece in _split_long_paragraph(remainder, chunk_size_words):
                    units.append((current_heading, piece, current_page))
            continue

        for piece in _split_long_paragraph(para, chunk_size_words):
            units.append((current_heading, piece, current_page))

    if not units:
        units = [("Overview", cleaned_text.strip(), 1)]

    chunks: list[TextChunk] = []
    buffer: list[tuple[str, str, int | None]] = []
    buffer_words = 0

    def _flush_buffer() -> None:
        nonlocal buffer
        if not buffer:
            return
        content = "\n\n".join(item[1] for item in buffer).strip()
        if not content:
            return
        headings = []
        for h, _, _ in buffer:
            if h and h not in headings:
                headings.append(h)
        pages = [p for _, _, p in buffer if p is not None]
        meta = {"word_count": len(content.split()), "headings": headings}
        if pages:
            meta["page_start"] = min(pages)
            meta["page_end"] = max(pages)
        chunks.append(
            TextChunk(
                chunk_index=len(chunks),
                heading=headings[0] if headings else "Overview",
                content=content,
                token_count=_estimate_tokens(content),
                metadata=meta,
            )
        )

    for heading, piece, page in units:
        piece_words = len(piece.split())
        if buffer and buffer_words + piece_words > chunk_size_words:
            _flush_buffer()
            # Carry tail overlap words into next chunk for boundary continuity
            overlap_items: list[tuple[str, str, int | None]] = []
            overlap_words = 0
            for prev_item in reversed(buffer):
                prev_len = len(prev_item[1].split())
                if overlap_words + prev_len <= chunk_overlap_words:
                    overlap_items.insert(0, prev_item)
                    overlap_words += prev_len
                else:
                    tail_words = prev_item[1].split()[-chunk_overlap_words:]
                    if tail_words and not overlap_items:
                        overlap_items.append((prev_item[0], " ".join(tail_words), prev_item[2]))
                        overlap_words = len(tail_words)
                    break
            buffer = overlap_items
            buffer_words = overlap_words

        buffer.append((heading, piece, page))
        buffer_words += piece_words

    _flush_buffer()
    return chunks
