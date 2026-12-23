"""Pluggable embedding generation (Gemini, optional sentence-transformers, hashing fallback)."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import Iterable

import requests

from config import Config

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#-]{1,}")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "in", "is", "it", "its", "of", "on", "or", "that", "the", "this", "to",
    "was", "were", "will", "with",
}


def l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm <= 1e-12:
        return vector
    return [v / norm for v in vector]


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    length = min(len(vec_a), len(vec_b))
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for i in range(length):
        a = vec_a[i]
        b = vec_b[i]
        dot += a * b
        norm_a += a * a
        norm_b += b * b
    if norm_a <= 1e-12 or norm_b <= 1e-12:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def _fit_dimension(vector: list[float], dim: int) -> list[float]:
    if len(vector) == dim:
        return l2_normalize(vector)
    if len(vector) > dim:
        return l2_normalize(vector[:dim])
    return l2_normalize(vector + [0.0] * (dim - len(vector)))


class EmbeddingService:
    """Generates fixed-dimension normalized vector embeddings for RAG indexing and queries."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.dim = config.embedding_dim
        self._st_model = None
        self._st_failed = False

    def active_provider_name(self) -> str:
        setting = self.config.embedding_provider_setting.lower()
        if setting == "gemini" and self.config.gemini_api_key:
            return f"gemini:{self.config.gemini_embedding_model}"
        if setting in {"local", "sentence_transformers", "sentence-transformers"} and not self._st_failed:
            return f"local:{self.config.local_embedding_model}"
        if setting == "auto" and self.config.gemini_api_key:
            return f"gemini:{self.config.gemini_embedding_model}"
        return "hashing-local"

    def embed_texts(
        self,
        texts: list[str],
        task_type: str = "RETRIEVAL_DOCUMENT",
    ) -> tuple[list[list[float]], str]:
        if not texts:
            return [], self.active_provider_name()

        setting = self.config.embedding_provider_setting.lower()

        if (setting == "gemini" or setting == "auto") and self.config.gemini_api_key:
            try:
                vectors = self._embed_with_gemini(texts, task_type=task_type)
                return vectors, f"gemini:{self.config.gemini_embedding_model}"
            except Exception as exc:
                logger.warning("Gemini embeddings unavailable (%s); falling back to local hashing.", exc)

        if setting in {"local", "sentence_transformers", "sentence-transformers"}:
            vectors = self._try_embed_local_transformer(texts)
            if vectors is not None:
                return vectors, f"local:{self.config.local_embedding_model}"

        return [self._embed_hashing(text) for text in texts], "hashing-local"

    def embed_query(self, query: str) -> tuple[list[float], str]:
        vectors, provider = self.embed_texts([query], task_type="RETRIEVAL_QUERY")
        return (vectors[0] if vectors else [0.0] * self.dim), provider

    def _embed_with_gemini(self, texts: list[str], task_type: str) -> list[list[float]]:
        model_name = self.config.gemini_embedding_model
        url = (
            f"{self.config.gemini_base_url}/models/{model_name}:batchEmbedContents"
            f"?key={self.config.gemini_api_key}"
        )
        all_vectors: list[list[float]] = []
        batch_size = 40
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            requests_payload = [
                {
                    "model": f"models/{model_name}",
                    "content": {"parts": [{"text": text[:6000]}]},
                    "taskType": task_type,
                    "outputDimensionality": self.dim,
                }
                for text in batch
            ]
            resp = requests.post(
                url,
                json={"requests": requests_payload},
                timeout=self.config.llm_timeout_seconds,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Gemini embedding HTTP {resp.status_code}: {resp.text[:240]}")
            data = resp.json()
            embeddings = data.get("embeddings") or []
            if len(embeddings) != len(batch):
                raise RuntimeError("Gemini embedding response length mismatch.")
            for item in embeddings:
                values = [float(v) for v in item.get("values", [])]
                all_vectors.append(_fit_dimension(values, self.dim))
        return all_vectors

    def _try_embed_local_transformer(self, texts: list[str]) -> list[list[float]] | None:
        if self._st_failed:
            return None
        try:
            if self._st_model is None:
                from sentence_transformers import SentenceTransformer  # type: ignore

                self._st_model = SentenceTransformer(self.config.local_embedding_model)
            encoded = self._st_model.encode(texts, normalize_embeddings=True)
            return [_fit_dimension([float(x) for x in row], self.dim) for row in encoded]
        except Exception as exc:
            self._st_failed = True
            logger.warning("Local sentence-transformers unavailable (%s); using hashing fallback.", exc)
            return None

    def _embed_hashing(self, text: str) -> list[float]:
        """Deterministic pure-Python signed feature-hashing vector (fallback when offline)."""
        vec = [0.0] * self.dim
        tokens = [t for t in _TOKEN_RE.findall((text or "").lower()) if t not in _STOPWORDS]
        if not tokens:
            return vec

        counts: dict[str, float] = {}
        for idx, tok in enumerate(tokens):
            counts[f"w:{tok}"] = counts.get(f"w:{tok}", 0.0) + 1.0
            # Light prefix stem for morphological recall
            if len(tok) >= 5:
                counts[f"s:{tok[:5]}"] = counts.get(f"s:{tok[:5]}", 0.0) + 0.55
            # Bigram context
            if idx + 1 < len(tokens):
                counts[f"b:{tok}_{tokens[idx + 1]}"] = counts.get(f"b:{tok}_{tokens[idx + 1]}", 0.0) + 0.65
            # Character 4-grams for technical terms
            if len(tok) >= 6:
                for pos in range(0, min(len(tok) - 3, 6)):
                    gram = tok[pos : pos + 4]
                    counts[f"c:{gram}"] = counts.get(f"c:{gram}", 0.0) + 0.2

        for feature, raw_weight in counts.items():
            weight = 1.0 + math.log(raw_weight)
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * weight

        return l2_normalize(vec)


def lexical_overlap_score(query: str, text: str) -> float:
    """Lightweight keyword overlap score used for hybrid reranking."""
    q_terms = {t for t in _TOKEN_RE.findall((query or "").lower()) if t not in _STOPWORDS}
    if not q_terms:
        return 0.0
    t_terms = {t for t in _TOKEN_RE.findall((text or "").lower()) if t not in _STOPWORDS}
    if not t_terms:
        return 0.0
    matches = len(q_terms & t_terms)
    return matches / len(q_terms)


def select_representative_chunks(chunks: list[dict], limit: int) -> list[dict]:
    """Select evenly spaced chunks across a document for broad coverage when no query is given."""
    if len(chunks) <= limit:
        return chunks
    if limit <= 1:
        return [chunks[0]]
    selected: list[dict] = []
    step = (len(chunks) - 1) / (limit - 1)
    seen: set[int] = set()
    for i in range(limit):
        idx = round(i * step)
        if idx not in seen:
            seen.add(idx)
            selected.append(chunks[idx])
    return selected


def chunk_texts_for_embedding(chunks: Iterable[dict]) -> list[str]:
    return [
        f"{c.get('heading', '')}\n{c.get('content', '')}".strip()
        for c in chunks
    ]
