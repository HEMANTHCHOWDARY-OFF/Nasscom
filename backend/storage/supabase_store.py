"""Supabase PostgreSQL + pgvector + Storage REST adapter enforcing per-user RLS via JWT."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import requests

from backend.storage.base import BaseStorage
from config import Config

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _topic_status(avg_score: float) -> str:
    if avg_score < 65.0:
        return "weak"
    if avg_score >= 82.0:
        return "strong"
    return "developing"


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{float(v):.6f}" for v in vec) + "]"


class SchemaNotReadyError(RuntimeError):
    """Raised when required Supabase tables/RPCs have not been created yet."""


class SupabaseStore(BaseStorage):
    """Uses Supabase PostgREST, pgvector RPC, and private Storage under user JWT RLS."""

    backend_name = "supabase"

    def __init__(self, config: Config) -> None:
        self.url = config.supabase_url.rstrip("/")
        self.anon_key = config.supabase_anon_key
        self.bucket = config.supabase_storage_bucket
        self.timeout = 25

    def _headers(self, access_token: str | None = None, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.anon_key,
            "Content-Type": "application/json",
        }
        # Only send Authorization Bearer when we have a real user JWT (or legacy eyJ anon JWT).
        # Newer sb_publishable_* keys must be sent only via the apikey header when unauthenticated.
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        elif self.anon_key.startswith("eyJ"):
            headers["Authorization"] = f"Bearer {self.anon_key}"
        if extra:
            headers.update(extra)
        return headers

    def _rest(
        self,
        method: str,
        path: str,
        access_token: str | None = None,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        prefer: str | None = None,
    ) -> Any:
        extra = {"Prefer": prefer} if prefer else None
        resp = requests.request(
            method,
            f"{self.url}/rest/v1/{path.lstrip('/')}",
            headers=self._headers(access_token, extra),
            params=params,
            json=json_body,
            timeout=self.timeout,
        )
        if resp.status_code >= 400:
            body_text = resp.text[:350]
            if "42501" in body_text or "permission denied" in body_text.lower():
                raise SchemaNotReadyError(
                    "Supabase table permissions are missing for signed-in users (error 42501). "
                    "Run the GRANT statements at the bottom of supabase/schema.sql in your Supabase SQL Editor, then refresh."
                )
            if "PGRST205" in body_text or "PGRST202" in body_text or "does not exist" in body_text.lower():
                raise SchemaNotReadyError(
                    "Supabase database tables are not set up yet. Run supabase/schema.sql in your Supabase SQL Editor, then refresh."
                )
            raise RuntimeError(f"Supabase REST {method} {path} HTTP {resp.status_code}: {body_text}")
        if not resp.text.strip():
            return None
        return resp.json()

    # ---- Files ----
    def save_original_file(
        self,
        user_id: str,
        material_id: str,
        filename: str,
        content: bytes,
        mime_type: str,
        access_token: str | None = None,
    ) -> str:
        storage_path = f"{user_id}/{material_id}_{filename}"
        headers = {
            "apikey": self.anon_key,
            "Content-Type": mime_type,
            "x-upsert": "true",
        }
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        elif self.anon_key.startswith("eyJ"):
            headers["Authorization"] = f"Bearer {self.anon_key}"
        resp = requests.post(
            f"{self.url}/storage/v1/object/{self.bucket}/{storage_path}",
            headers=headers,
            data=content,
            timeout=45,
        )
        if resp.status_code >= 400:
            body = resp.text[:300]
            if "bucket not found" in body.lower():
                raise SchemaNotReadyError(
                    "Supabase Storage bucket 'study-materials' does not exist yet. Run supabase/schema.sql in your Supabase SQL Editor."
                )
            raise RuntimeError(f"Supabase Storage upload HTTP {resp.status_code}: {body}")
        return storage_path

    def delete_original_file(
        self,
        user_id: str,
        storage_path: str,
        access_token: str | None = None,
    ) -> None:
        if not storage_path or not storage_path.startswith(f"{user_id}/"):
            return
        resp = requests.delete(
            f"{self.url}/storage/v1/object/{self.bucket}",
            headers=self._headers(access_token),
            json={"prefixes": [storage_path]},
            timeout=20,
        )
        if resp.status_code >= 400:
            logger.warning("Supabase Storage delete warning (%s): %s", resp.status_code, resp.text[:200])

    # ---- Profiles ----
    def get_profile(self, user_id: str, access_token: str | None = None) -> dict[str, Any] | None:
        rows = self._rest(
            "GET",
            "profiles",
            access_token=access_token,
            params={"id": f"eq.{user_id}", "select": "*"},
        )
        return rows[0] if rows else None

    def update_profile(
        self,
        user_id: str,
        updates: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        allowed = {"display_name", "exam_date", "daily_study_minutes", "email"}
        payload = {k: v for k, v in updates.items() if k in allowed}
        payload["updated_at"] = _now_iso()
        # Try PATCH first; if profile row doesn't exist (e.g., user signed up before trigger), insert it.
        rows = self._rest(
            "PATCH",
            "profiles",
            access_token=access_token,
            params={"id": f"eq.{user_id}"},
            json_body=payload,
            prefer="return=representation",
        )
        if rows:
            return rows[0]
        insert_payload = {"id": user_id, "email": payload.get("email", ""), **payload}
        created = self._rest(
            "POST",
            "profiles",
            access_token=access_token,
            json_body=insert_payload,
            prefer="resolution=merge-duplicates,return=representation",
        )
        return created[0] if created else (self.get_profile(user_id, access_token=access_token) or {})

    # ---- Materials ----
    def create_material(
        self,
        user_id: str,
        record: dict[str, Any],
        chunks: list[dict[str, Any]],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        mat_id = record.get("id") or str(uuid.uuid4())
        mat_payload = {
            "id": mat_id,
            "user_id": user_id,
            "title": record["title"],
            "source_type": record["source_type"],
            "original_filename": record.get("original_filename"),
            "storage_path": record.get("storage_path"),
            "mime_type": record.get("mime_type"),
            "size_bytes": int(record.get("size_bytes", 0)),
            "char_count": int(record.get("char_count", 0)),
            "word_count": int(record.get("word_count", 0)),
            "page_count": int(record.get("page_count", 1)),
            "chunk_count": len(chunks),
            "topic_tags": record.get("topic_tags", []),
            "content_preview": record.get("content_preview", ""),
            "full_text": record.get("full_text", ""),
            "embedding_provider": record.get("embedding_provider", "gemini"),
            "embedding_dim": int(record.get("embedding_dim", 768)),
        }
        rows = self._rest(
            "POST",
            "materials",
            access_token=access_token,
            json_body=mat_payload,
            prefer="return=representation",
        )
        if chunks:
            chunk_rows = [
                {
                    "material_id": mat_id,
                    "user_id": user_id,
                    "chunk_index": int(c["chunk_index"]),
                    "heading": c.get("heading", ""),
                    "content": c["content"],
                    "token_count": int(c.get("token_count", 0)),
                    "embedding": _vector_literal(c.get("embedding", [])),
                    "metadata": c.get("metadata", {}),
                }
                for c in chunks
            ]
            for start in range(0, len(chunk_rows), 50):
                self._rest(
                    "POST",
                    "document_chunks",
                    access_token=access_token,
                    json_body=chunk_rows[start : start + 50],
                    prefer="return=minimal",
                )
        return rows[0] if rows else mat_payload

    def list_materials(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        return (
            self._rest(
                "GET",
                "materials",
                access_token=access_token,
                params={
                    "user_id": f"eq.{user_id}",
                    "select": "id,user_id,title,source_type,original_filename,storage_path,mime_type,size_bytes,char_count,word_count,page_count,chunk_count,topic_tags,content_preview,embedding_provider,embedding_dim,created_at,updated_at",
                    "order": "created_at.desc",
                },
            )
            or []
        )

    def get_material(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        rows = self._rest(
            "GET",
            "materials",
            access_token=access_token,
            params={"id": f"eq.{material_id}", "user_id": f"eq.{user_id}", "select": "*"},
        )
        return rows[0] if rows else None

    def get_chunks_for_material(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        return (
            self._rest(
                "GET",
                "document_chunks",
                access_token=access_token,
                params={
                    "user_id": f"eq.{user_id}",
                    "material_id": f"eq.{material_id}",
                    "select": "id,material_id,user_id,chunk_index,heading,content,token_count,metadata,created_at",
                    "order": "chunk_index.asc",
                },
            )
            or []
        )

    def delete_material(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> bool:
        mat = self.get_material(user_id, material_id, access_token=access_token)
        if not mat:
            return False
        self._rest(
            "DELETE",
            "materials",
            access_token=access_token,
            params={"id": f"eq.{material_id}", "user_id": f"eq.{user_id}"},
        )
        if mat.get("storage_path"):
            self.delete_original_file(user_id, mat["storage_path"], access_token=access_token)
        return True

    def search_chunks(
        self,
        user_id: str,
        query_embedding: list[float],
        top_k: int = 6,
        material_ids: list[str] | None = None,
        min_similarity: float = 0.0,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        payload = {
            "query_embedding": _vector_literal(query_embedding),
            "match_count": max(1, min(top_k, 30)),
            "filter_material_ids": material_ids or None,
            "match_threshold": float(min_similarity),
        }
        return (
            self._rest(
                "POST",
                "rpc/match_document_chunks",
                access_token=access_token,
                json_body=payload,
            )
            or []
        )

    # ---- Summaries ----
    def create_summary(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        payload = dict(record)
        payload["user_id"] = user_id
        rows = self._rest(
            "POST",
            "summaries",
            access_token=access_token,
            json_body=payload,
            prefer="return=representation",
        )
        return rows[0] if rows else payload

    def list_summaries(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        return (
            self._rest(
                "GET",
                "summaries",
                access_token=access_token,
                params={"user_id": f"eq.{user_id}", "order": "created_at.desc"},
            )
            or []
        )

    def delete_summary(
        self,
        user_id: str,
        summary_id: str,
        access_token: str | None = None,
    ) -> bool:
        self._rest(
            "DELETE",
            "summaries",
            access_token=access_token,
            params={"id": f"eq.{summary_id}", "user_id": f"eq.{user_id}"},
        )
        return True

    # ---- Flashcards ----
    def create_flashcards(
        self,
        user_id: str,
        cards: list[dict[str, Any]],
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        payload = []
        for c in cards:
            row = dict(c)
            row["user_id"] = user_id
            payload.append(row)
        return (
            self._rest(
                "POST",
                "flashcards",
                access_token=access_token,
                json_body=payload,
                prefer="return=representation",
            )
            or []
        )

    def list_flashcards(
        self,
        user_id: str,
        difficulty: str | None = None,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"user_id": f"eq.{user_id}", "order": "created_at.desc"}
        if difficulty and difficulty in {"easy", "medium", "hard"}:
            params["difficulty"] = f"eq.{difficulty}"
        return self._rest("GET", "flashcards", access_token=access_token, params=params) or []

    def update_flashcard(
        self,
        user_id: str,
        flashcard_id: str,
        updates: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        allowed = {"mastery_status", "review_count", "last_reviewed_at"}
        payload = {k: v for k, v in updates.items() if k in allowed}
        if not payload:
            return None
        rows = self._rest(
            "PATCH",
            "flashcards",
            access_token=access_token,
            params={"id": f"eq.{flashcard_id}", "user_id": f"eq.{user_id}"},
            json_body=payload,
            prefer="return=representation",
        )
        return rows[0] if rows else None

    def delete_flashcard(
        self,
        user_id: str,
        flashcard_id: str,
        access_token: str | None = None,
    ) -> bool:
        self._rest(
            "DELETE",
            "flashcards",
            access_token=access_token,
            params={"id": f"eq.{flashcard_id}", "user_id": f"eq.{user_id}"},
        )
        return True

    # ---- Quizzes & Attempts ----
    def create_quiz(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        payload = dict(record)
        payload["user_id"] = user_id
        payload["question_count"] = len(payload.get("questions", []))
        rows = self._rest(
            "POST",
            "quizzes",
            access_token=access_token,
            json_body=payload,
            prefer="return=representation",
        )
        return rows[0] if rows else payload

    def list_quizzes(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        return (
            self._rest(
                "GET",
                "quizzes",
                access_token=access_token,
                params={"user_id": f"eq.{user_id}", "order": "created_at.desc"},
            )
            or []
        )

    def get_quiz(
        self,
        user_id: str,
        quiz_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        rows = self._rest(
            "GET",
            "quizzes",
            access_token=access_token,
            params={"id": f"eq.{quiz_id}", "user_id": f"eq.{user_id}", "select": "*"},
        )
        return rows[0] if rows else None

    def create_quiz_attempt(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        payload = dict(record)
        payload["user_id"] = user_id
        rows = self._rest(
            "POST",
            "quiz_attempts",
            access_token=access_token,
            json_body=payload,
            prefer="return=representation",
        )
        return rows[0] if rows else payload

    def list_quiz_attempts(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        return (
            self._rest(
                "GET",
                "quiz_attempts",
                access_token=access_token,
                params={"user_id": f"eq.{user_id}", "order": "completed_at.desc"},
            )
            or []
        )

    # ---- Topic Mastery ----
    def list_topic_mastery(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        return (
            self._rest(
                "GET",
                "topic_mastery",
                access_token=access_token,
                params={"user_id": f"eq.{user_id}", "order": "average_score.asc,attempts.desc"},
            )
            or []
        )

    def upsert_topic_mastery(
        self,
        user_id: str,
        topic: str,
        earned_weight: float,
        total_weight: float,
        access_token: str | None = None,
    ) -> dict[str, Any]:
        clean_topic = (topic or "General").strip()[:60]
        rows = self._rest(
            "GET",
            "topic_mastery",
            access_token=access_token,
            params={"user_id": f"eq.{user_id}", "topic": f"ilike.{clean_topic}", "select": "*"},
        )
        now = _now_iso()
        if rows:
            ex = rows[0]
            cw = float(ex["correct_weighted"]) + float(earned_weight)
            tw = float(ex["total_weighted"]) + float(total_weight)
            avg = round((cw / tw) * 100.0, 2) if tw > 0 else 0.0
            payload = {
                "attempts": int(ex["attempts"]) + 1,
                "correct_weighted": cw,
                "total_weighted": tw,
                "average_score": avg,
                "status": _topic_status(avg),
                "last_assessed_at": now,
            }
            updated = self._rest(
                "PATCH",
                "topic_mastery",
                access_token=access_token,
                params={"id": f"eq.{ex['id']}", "user_id": f"eq.{user_id}"},
                json_body=payload,
                prefer="return=representation",
            )
            return updated[0] if updated else payload

        cw = float(earned_weight)
        tw = float(total_weight)
        avg = round((cw / tw) * 100.0, 2) if tw > 0 else 0.0
        payload = {
            "user_id": user_id,
            "topic": clean_topic,
            "attempts": 1,
            "correct_weighted": cw,
            "total_weighted": tw,
            "average_score": avg,
            "status": _topic_status(avg),
            "last_assessed_at": now,
        }
        created = self._rest(
            "POST",
            "topic_mastery",
            access_token=access_token,
            json_body=payload,
            prefer="return=representation",
        )
        return created[0] if created else payload

    # ---- Study Schedules ----
    def create_schedule(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        payload = dict(record)
        payload["user_id"] = user_id
        rows = self._rest(
            "POST",
            "study_schedules",
            access_token=access_token,
            json_body=payload,
            prefer="return=representation",
        )
        return rows[0] if rows else payload

    def get_latest_schedule(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        rows = self._rest(
            "GET",
            "study_schedules",
            access_token=access_token,
            params={"user_id": f"eq.{user_id}", "order": "updated_at.desc", "limit": 1},
        )
        return rows[0] if rows else None

    def update_schedule(
        self,
        user_id: str,
        schedule_id: str,
        updates: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        allowed = {"days", "exam_date", "daily_minutes", "needs_adaptation", "rationale", "title"}
        payload = {k: v for k, v in updates.items() if k in allowed}
        if not payload:
            return None
        payload["updated_at"] = _now_iso()
        rows = self._rest(
            "PATCH",
            "study_schedules",
            access_token=access_token,
            params={"id": f"eq.{schedule_id}", "user_id": f"eq.{user_id}"},
            json_body=payload,
            prefer="return=representation",
        )
        return rows[0] if rows else None

    def mark_schedules_need_adaptation(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> None:
        self._rest(
            "PATCH",
            "study_schedules",
            access_token=access_token,
            params={"user_id": f"eq.{user_id}"},
            json_body={"needs_adaptation": True},
            prefer="return=minimal",
        )
