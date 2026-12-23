"""Abstract storage contract isolating persistence and vector search from services."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseStorage(ABC):
    """Unified interface implemented by both SupabaseStore and LocalSQLiteStore."""

    backend_name: str = "base"

    # ---- Files ----
    @abstractmethod
    def save_original_file(
        self,
        user_id: str,
        material_id: str,
        filename: str,
        content: bytes,
        mime_type: str,
        access_token: str | None = None,
    ) -> str: ...

    @abstractmethod
    def delete_original_file(
        self,
        user_id: str,
        storage_path: str,
        access_token: str | None = None,
    ) -> None: ...

    # ---- Users / Profiles ----
    @abstractmethod
    def get_profile(self, user_id: str, access_token: str | None = None) -> dict[str, Any] | None: ...

    @abstractmethod
    def update_profile(
        self,
        user_id: str,
        updates: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]: ...

    # ---- Materials & Chunks ----
    @abstractmethod
    def create_material(
        self,
        user_id: str,
        record: dict[str, Any],
        chunks: list[dict[str, Any]],
        access_token: str | None = None,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def list_materials(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]: ...

    @abstractmethod
    def get_material(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None: ...

    @abstractmethod
    def get_chunks_for_material(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def delete_material(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> bool: ...

    @abstractmethod
    def search_chunks(
        self,
        user_id: str,
        query_embedding: list[float],
        top_k: int = 6,
        material_ids: list[str] | None = None,
        min_similarity: float = 0.0,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]: ...

    # ---- Summaries ----
    @abstractmethod
    def create_summary(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def list_summaries(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]: ...

    @abstractmethod
    def delete_summary(
        self,
        user_id: str,
        summary_id: str,
        access_token: str | None = None,
    ) -> bool: ...

    # ---- Flashcards ----
    @abstractmethod
    def create_flashcards(
        self,
        user_id: str,
        cards: list[dict[str, Any]],
        access_token: str | None = None,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def list_flashcards(
        self,
        user_id: str,
        difficulty: str | None = None,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def update_flashcard(
        self,
        user_id: str,
        flashcard_id: str,
        updates: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any] | None: ...

    @abstractmethod
    def delete_flashcard(
        self,
        user_id: str,
        flashcard_id: str,
        access_token: str | None = None,
    ) -> bool: ...

    # ---- Quizzes & Attempts ----
    @abstractmethod
    def create_quiz(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def list_quizzes(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]: ...

    @abstractmethod
    def get_quiz(
        self,
        user_id: str,
        quiz_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None: ...

    @abstractmethod
    def create_quiz_attempt(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def list_quiz_attempts(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]: ...

    # ---- Topic Mastery ----
    @abstractmethod
    def list_topic_mastery(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def upsert_topic_mastery(
        self,
        user_id: str,
        topic: str,
        earned_weight: float,
        total_weight: float,
        access_token: str | None = None,
    ) -> dict[str, Any]: ...

    # ---- Study Schedules ----
    @abstractmethod
    def create_schedule(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def get_latest_schedule(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None: ...

    @abstractmethod
    def update_schedule(
        self,
        user_id: str,
        schedule_id: str,
        updates: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any] | None: ...

    @abstractmethod
    def mark_schedules_need_adaptation(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> None: ...
