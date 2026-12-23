"""Text preprocessing, normalization, and lightweight topic tag extraction."""

from __future__ import annotations

import re
from collections import Counter

STOPWORDS = {
    "about", "above", "across", "after", "again", "against", "almost", "along",
    "already", "also", "although", "always", "among", "another", "answer", "around",
    "because", "become", "becomes", "before", "behind", "below", "between", "beyond",
    "both", "cannot", "chapter", "could", "different", "does", "doing", "done",
    "during", "each", "either", "enough", "even", "every", "example", "examples",
    "first", "following", "found", "from", "further", "general", "given", "gives",
    "going", "great", "have", "having", "hence", "here", "however", "important",
    "include", "included", "includes", "including", "into", "itself", "just",
    "known", "large", "larger", "later", "least", "less", "like", "likely",
    "made", "main", "make", "makes", "many", "means", "might", "more", "most",
    "much", "must", "near", "need", "needs", "never", "next", "note", "notes",
    "number", "often", "once", "only", "other", "others", "otherwise", "over",
    "page", "part", "particular", "people", "possible", "provides", "rather",
    "same", "second", "section", "seen", "several", "should", "show", "shown",
    "shows", "similar", "since", "small", "some", "something", "state", "still",
    "study", "such", "system", "take", "taken", "term", "than", "that", "their",
    "them", "then", "there", "therefore", "these", "they", "thing", "things",
    "think", "this", "those", "though", "through", "thus", "time", "today",
    "together", "toward", "under", "understanding", "until", "upon", "used",
    "useful", "uses", "using", "usually", "value", "values", "very", "well",
    "were", "what", "when", "where", "whether", "which", "while", "whose",
    "will", "with", "within", "without", "word", "work", "works", "would", "your",
}

_HEADING_RE = re.compile(r"^\s{0,3}#{1,4}\s+(.+?)\s*$")
_HYPHEN_BREAK_RE = re.compile(r"([A-Za-z])-\s*\n\s*([a-z])")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(raw_text: str) -> str:
    """Normalize whitespace, fix hyphenated PDF wraps, and keep paragraph structure."""
    if not raw_text:
        return ""

    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\ufeff", "")
    text = _CTRL_CHARS_RE.sub("", text)
    text = _HYPHEN_BREAK_RE.sub(r"\1\2", text)

    cleaned_lines: list[str] = []
    for line in text.split("\n"):
        stripped = re.sub(r"[ \t]+", " ", line).strip()
        # Drop isolated page numbers like "12" or "- 12 -"
        if re.fullmatch(r"[-–—\s]*\d{1,4}[-–—\s]*", stripped):
            continue
        cleaned_lines.append(stripped)

    normalized = "\n".join(cleaned_lines)
    # Collapse 3+ consecutive newlines into a single paragraph break
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def extract_topic_tags(text: str, title: str = "", max_tags: int = 6) -> list[str]:
    """Extract readable topic tags from headings and high-frequency domain terms."""
    tags: list[str] = []
    seen_lower: set[str] = set()

    def _add_tag(candidate: str) -> None:
        cleaned = re.sub(r"[^A-Za-z0-9\s/+&-]", "", candidate).strip(" -_")
        if not cleaned or len(cleaned) < 3 or len(cleaned) > 38:
            return
        if re.fullmatch(r"page\s+\d+", cleaned.lower()):
            return
        key = cleaned.lower()
        if key not in seen_lower and key not in STOPWORDS:
            seen_lower.add(key)
            tags.append(cleaned)

    # Prefer section headings first (skip generic Page N markers)
    for line in text.split("\n"):
        match = _HEADING_RE.match(line)
        if match:
            heading = re.sub(r"^\d+(\.\d+)*\s*[-.:)]?\s*", "", match.group(1)).strip()
            _add_tag(heading)
            if len(tags) >= max_tags:
                return tags

    # Supplement with salient unigrams from title and body
    words = re.findall(r"[A-Za-z][A-Za-z0-9+-]{3,}", f"{title} {title} {text}")
    counts = Counter(w.lower() for w in words if w.lower() not in STOPWORDS)
    for word, freq in counts.most_common(24):
        if freq < 2 and len(tags) >= 3:
            break
        label = word.upper() if len(word) <= 4 and word in text.upper() else word.capitalize()
        _add_tag(label)
        if len(tags) >= max_tags:
            break

    return tags or ["General Study"]


def make_preview(text: str, max_chars: int = 240) -> str:
    """Create a concise plain-text preview snippet without markdown heading markers."""
    plain = re.sub(r"(?m)^#{1,4}\s*(?:Page\s+\d+\s*)?", "", text)
    plain = re.sub(r"\s+", " ", plain).strip()
    if len(plain) <= max_chars:
        return plain
    cut = plain[:max_chars].rsplit(" ", 1)[0]
    return f"{cut}..."
