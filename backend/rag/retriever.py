"""Semantic RAG retriever with optional hybrid lexical reranking."""

from __future__ import annotations

from typing import Any

from backend.embeddings.service import (
    EmbeddingService,
    lexical_overlap_score,
    select_representative_chunks,
)
from backend.storage.base import BaseStorage
from config import Config


class RAGRetriever:
    """Retrieves relevant document chunks scoped strictly to the authenticated student."""

    def __init__(
        self,
        config: Config,
        storage: BaseStorage,
        embeddings: EmbeddingService,
    ) -> None:
        self.config = config
        self.storage = storage
        self.embeddings = embeddings

    def retrieve(
        self,
        user_id: str,
        query: str,
        material_ids: list[str] | None = None,
        top_k: int | None = None,
        access_token: str | None = None,
        min_similarity: float | None = None,
    ) -> dict[str, Any]:
        limit = max(1, min(int(top_k or self.config.rag_top_k), 18))
        threshold = (
            self.config.rag_min_similarity if min_similarity is None else float(min_similarity)
        )
        clean_query = (query or "").strip()

        # Fetch material titles map for readable citations
        materials = self.storage.list_materials(user_id, access_token=access_token)
        if material_ids:
            allowed_set = set(material_ids)
            materials = [m for m in materials if m["id"] in allowed_set]
        title_map = {m["id"]: m["title"] for m in materials}

        if not materials:
            return {"chunks": [], "embedding_provider": self.embeddings.active_provider_name(), "query": clean_query}

        scoped_ids = [m["id"] for m in materials]

        if clean_query:
            query_vec, emb_provider = self.embeddings.embed_query(clean_query)
            # Over-fetch slightly for hybrid reranking
            candidates = self.storage.search_chunks(
                user_id=user_id,
                query_embedding=query_vec,
                top_k=min(limit * 3, 28),
                material_ids=scoped_ids,
                min_similarity=threshold,
                access_token=access_token,
            )

            # If threshold filtered everything out on a small corpus, relax threshold once
            if not candidates and threshold > 0.0:
                candidates = self.storage.search_chunks(
                    user_id=user_id,
                    query_embedding=query_vec,
                    top_k=limit,
                    material_ids=scoped_ids,
                    min_similarity=-1.0,
                    access_token=access_token,
                )

            reranked: list[dict] = []
            for item in candidates:
                sim = float(item.get("similarity") or 0.0)
                lex = lexical_overlap_score(clean_query, f"{item.get('heading', '')} {item.get('content', '')}")
                combined = 0.78 * max(0.0, sim) + 0.22 * lex
                enriched = dict(item)
                enriched["material_title"] = title_map.get(item.get("material_id", ""), "Study Material")
                enriched["similarity"] = round(max(0.0, min(1.0, sim)), 4)
                enriched["relevance_score"] = round(max(0.0, min(1.0, combined)), 4)
                reranked.append(enriched)

            reranked.sort(key=lambda c: c["relevance_score"], reverse=True)
            selected = reranked[:limit]
            return {
                "chunks": selected,
                "embedding_provider": emb_provider,
                "query": clean_query,
            }

        # Broad material coverage when no specific topic query is entered
        all_chunks: list[dict] = []
        for mat_id in scoped_ids:
            mat_chunks = self.storage.get_chunks_for_material(
                user_id=user_id,
                material_id=mat_id,
                access_token=access_token,
            )
            for ch in mat_chunks:
                enriched = dict(ch)
                enriched["material_title"] = title_map.get(mat_id, "Study Material")
                enriched["similarity"] = 1.0
                enriched["relevance_score"] = 1.0
                all_chunks.append(enriched)

        selected = select_representative_chunks(all_chunks, limit)
        return {
            "chunks": selected,
            "embedding_provider": self.embeddings.active_provider_name(),
            "query": "",
        }
