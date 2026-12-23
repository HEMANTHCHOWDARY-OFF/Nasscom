"""RAG-grounded structured summary and flashcard generation service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.ai.fallback_generator import build_extractive_flashcards, build_extractive_summary
from backend.ai.validators import validate_flashcards_payload, validate_summary_payload
from backend.rag.pipeline import RAGPipeline
from backend.rag.prompts import flashcard_prompts, summary_prompts
from backend.storage.base import BaseStorage


class StudioService:
    """Generates, validates, persists, and tracks revision summaries and flashcards."""

    def __init__(self, storage: BaseStorage, rag: RAGPipeline) -> None:
        self.storage = storage
        self.rag = rag

    def generate_summary(
        self,
        user_id: str,
        material_ids: list[str] | None = None,
        topic_focus: str = "",
        access_token: str | None = None,
    ) -> dict[str, Any]:
        ctx = self.rag.retrieve_context(
            user_id=user_id,
            query=topic_focus,
            material_ids=material_ids,
            top_k=8,
            access_token=access_token,
        )
        if not ctx.chunks:
            raise ValueError("Upload at least one study material before generating a summary.")

        sys_prompt, usr_prompt = summary_prompts(ctx.chunks, topic_focus=topic_focus)
        raw, provider, model, llm_err = self.rag.generate_json(sys_prompt, usr_prompt)

        default_title = topic_focus.strip() or ctx.chunks[0].get("material_title", "Study Summary")
        parsed: dict[str, Any] | None = None
        if raw is not None:
            try:
                parsed = validate_summary_payload(raw, default_title=default_title)
            except ValueError:
                parsed = None

        if parsed is None:
            provider = "extractive"
            model = "extractive-fallback"
            parsed = validate_summary_payload(
                build_extractive_summary(ctx.chunks, topic_focus=topic_focus),
                default_title=default_title,
            )

        scoped_mats = list({c["material_id"] for c in ctx.chunks if c.get("material_id")})
        saved = self.storage.create_summary(
            user_id,
            {
                "material_ids": scoped_mats,
                "topic_focus": topic_focus.strip(),
                "title": parsed["title"],
                "overview": parsed["overview"],
                "key_concepts": parsed["key_concepts"],
                "definitions": parsed["definitions"],
                "fundamental_principles": parsed["fundamental_principles"],
                "revision_points": parsed["revision_points"],
                "source_chunks": ctx.citations,
                "llm_provider": provider,
                "llm_model": model,
            },
            access_token=access_token,
        )
        if llm_err and provider == "extractive":
            saved["fallback_notice"] = "AI provider unavailable; generated an extractive summary directly from your notes."
        return saved

    def list_summaries(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        return self.storage.list_summaries(user_id, access_token=access_token)

    def delete_summary(self, user_id: str, summary_id: str, access_token: str | None = None) -> bool:
        return self.storage.delete_summary(user_id, summary_id, access_token=access_token)

    def generate_flashcards(
        self,
        user_id: str,
        material_ids: list[str] | None = None,
        count: int = 8,
        difficulty: str = "medium",
        topic_focus: str = "",
        access_token: str | None = None,
    ) -> dict[str, Any]:
        safe_count = max(3, min(int(count or 8), 20))
        safe_diff = (difficulty or "medium").lower()
        if safe_diff not in {"easy", "medium", "hard", "mixed"}:
            safe_diff = "medium"

        ctx = self.rag.retrieve_context(
            user_id=user_id,
            query=topic_focus,
            material_ids=material_ids,
            top_k=min(10, max(5, safe_count)),
            access_token=access_token,
        )
        if not ctx.chunks:
            raise ValueError("Upload at least one study material before generating flashcards.")

        sys_prompt, usr_prompt = flashcard_prompts(
            ctx.chunks,
            count=safe_count,
            difficulty=safe_diff,
            topic_focus=topic_focus,
        )
        raw, provider, model, llm_err = self.rag.generate_json(sys_prompt, usr_prompt)

        default_deck = f"{topic_focus.strip() or ctx.chunks[0].get('material_title', 'Study')} Deck"
        validated: tuple[str, list[dict[str, str]]] | None = None
        if raw is not None:
            try:
                validated = validate_flashcards_payload(
                    raw,
                    default_deck_title=default_deck,
                    default_difficulty="medium" if safe_diff == "mixed" else safe_diff,
                )
            except ValueError:
                validated = None

        if validated is None:
            provider = "extractive"
            model = "extractive-fallback"
            validated = validate_flashcards_payload(
                build_extractive_flashcards(
                    ctx.chunks,
                    count=safe_count,
                    difficulty=safe_diff,
                    topic_focus=topic_focus,
                ),
                default_deck_title=default_deck,
                default_difficulty="medium" if safe_diff == "mixed" else safe_diff,
            )

        deck_title, cards = validated
        scoped_mats = list({c["material_id"] for c in ctx.chunks if c.get("material_id")})
        primary_mat = scoped_mats[0] if len(scoped_mats) == 1 else None
        rows_to_insert = [
            {
                "material_id": primary_mat,
                "material_ids": scoped_mats,
                "deck_title": deck_title,
                "topic": card["topic"],
                "difficulty": card["difficulty"],
                "question": card["question"],
                "answer": card["answer"],
                "hint": card["hint"],
                "source_chunks": ctx.citations[:4],
                "llm_provider": provider,
            }
            for card in cards
        ]
        saved_cards = self.storage.create_flashcards(user_id, rows_to_insert, access_token=access_token)
        result: dict[str, Any] = {
            "deck_title": deck_title,
            "cards": saved_cards,
            "llm_provider": provider,
            "llm_model": model,
            "source_chunks": ctx.citations,
        }
        if llm_err and provider == "extractive":
            result["fallback_notice"] = "AI provider unavailable; generated extractive flashcards from your uploaded text."
        return result

    def list_flashcards(
        self,
        user_id: str,
        difficulty: str | None = None,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.storage.list_flashcards(user_id, difficulty=difficulty, access_token=access_token)

    def review_flashcard(
        self,
        user_id: str,
        flashcard_id: str,
        status: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        if status not in {"new", "review", "mastered"}:
            raise ValueError("Invalid flashcard status. Choose 'new', 'review', or 'mastered'.")
        existing_list = self.storage.list_flashcards(user_id, access_token=access_token)
        existing = next((c for c in existing_list if c["id"] == flashcard_id), None)
        if not existing:
            return None
        updates = {
            "mastery_status": status,
            "review_count": int(existing.get("review_count", 0)) + 1,
            "last_reviewed_at": datetime.now(timezone.utc).isoformat(),
        }
        return self.storage.update_flashcard(user_id, flashcard_id, updates, access_token=access_token)

    def delete_flashcard(self, user_id: str, flashcard_id: str, access_token: str | None = None) -> bool:
        return self.storage.delete_flashcard(user_id, flashcard_id, access_token=access_token)
