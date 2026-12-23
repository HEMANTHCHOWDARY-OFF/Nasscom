"""End-to-end 9-step RAG pipeline orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.ai.llm_client import LLMClient
from backend.rag.retriever import RAGRetriever


@dataclass(frozen=True)
class RAGContext:
    query: str
    chunks: list[dict]
    citations: list[dict]
    embedding_provider: str


def build_citations(chunks: list[dict]) -> list[dict]:
    """Build compact, UI-displayable citation cards showing source grounding."""
    citations: list[dict] = []
    for idx, ch in enumerate(chunks, start=1):
        snippet = (ch.get("content") or "").strip().replace("\n", " ")
        if len(snippet) > 190:
            snippet = snippet[:190].rsplit(" ", 1)[0] + "..."
        citations.append(
            {
                "ref": f"Source {idx}",
                "material_id": ch.get("material_id", ""),
                "material_title": ch.get("material_title", "Study Material"),
                "heading": ch.get("heading", "Section"),
                "chunk_index": ch.get("chunk_index", 0),
                "similarity": ch.get("similarity", 0.0),
                "snippet": snippet,
            }
        )
    return citations


class RAGPipeline:
    """Separates retrieval, context assembly, LLM inference, and provenance tracking."""

    def __init__(self, retriever: RAGRetriever, llm_client: LLMClient) -> None:
        self.retriever = retriever
        self.llm = llm_client

    def retrieve_context(
        self,
        user_id: str,
        query: str,
        material_ids: list[str] | None = None,
        top_k: int | None = None,
        access_token: str | None = None,
    ) -> RAGContext:
        result = self.retriever.retrieve(
            user_id=user_id,
            query=query,
            material_ids=material_ids,
            top_k=top_k,
            access_token=access_token,
        )
        chunks = result["chunks"]
        return RAGContext(
            query=result["query"],
            chunks=chunks,
            citations=build_citations(chunks),
            embedding_provider=result["embedding_provider"],
        )

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> tuple[dict[str, Any] | None, str, str, str | None]:
        """Run grounded generation through the configured LLM provider.

        Returns (parsed_json_or_none, provider_name, model_name, error_message).
        """
        return self.llm.complete_json(system_prompt=system_prompt, user_prompt=user_prompt)
