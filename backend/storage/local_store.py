"""Local SQLite + filesystem fallback storage mirroring the Supabase schema."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from werkzeug.security import check_password_hash, generate_password_hash

from backend.embeddings.service import cosine_similarity
from backend.storage.base import BaseStorage
from config import Config


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _topic_status(avg_score: float) -> str:
    if avg_score < 65.0:
        return "weak"
    if avg_score >= 82.0:
        return "strong"
    return "developing"


class LocalSQLiteStore(BaseStorage):
    """ACID-safe local fallback store with per-user isolation and cosine vector search."""

    backend_name = "local-sqlite"

    def __init__(self, config: Config) -> None:
        self.db_path: Path = config.local_db_path
        self.upload_dir: Path = config.local_upload_dir
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    display_name TEXT NOT NULL DEFAULT '',
                    exam_date TEXT,
                    daily_study_minutes INTEGER NOT NULL DEFAULT 90,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS materials (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    original_filename TEXT,
                    storage_path TEXT,
                    mime_type TEXT,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    char_count INTEGER NOT NULL DEFAULT 0,
                    word_count INTEGER NOT NULL DEFAULT 0,
                    page_count INTEGER NOT NULL DEFAULT 1,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    topic_tags TEXT NOT NULL DEFAULT '[]',
                    content_preview TEXT NOT NULL DEFAULT '',
                    full_text TEXT NOT NULL DEFAULT '',
                    embedding_provider TEXT NOT NULL DEFAULT 'hashing-local',
                    embedding_dim INTEGER NOT NULL DEFAULT 768,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS document_chunks (
                    id TEXT PRIMARY KEY,
                    material_id TEXT NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL,
                    heading TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    token_count INTEGER NOT NULL DEFAULT 0,
                    embedding TEXT NOT NULL DEFAULT '[]',
                    metadata TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    UNIQUE(material_id, chunk_index)
                );

                CREATE TABLE IF NOT EXISTS summaries (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    material_ids TEXT NOT NULL DEFAULT '[]',
                    topic_focus TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    overview TEXT NOT NULL DEFAULT '',
                    key_concepts TEXT NOT NULL DEFAULT '[]',
                    definitions TEXT NOT NULL DEFAULT '[]',
                    fundamental_principles TEXT NOT NULL DEFAULT '[]',
                    revision_points TEXT NOT NULL DEFAULT '[]',
                    source_chunks TEXT NOT NULL DEFAULT '[]',
                    llm_provider TEXT NOT NULL DEFAULT '',
                    llm_model TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS flashcards (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    material_id TEXT REFERENCES materials(id) ON DELETE SET NULL,
                    material_ids TEXT NOT NULL DEFAULT '[]',
                    deck_title TEXT NOT NULL,
                    topic TEXT NOT NULL DEFAULT 'General',
                    difficulty TEXT NOT NULL DEFAULT 'medium',
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    hint TEXT NOT NULL DEFAULT '',
                    mastery_status TEXT NOT NULL DEFAULT 'new',
                    review_count INTEGER NOT NULL DEFAULT 0,
                    last_reviewed_at TEXT,
                    source_chunks TEXT NOT NULL DEFAULT '[]',
                    llm_provider TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quizzes (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    material_ids TEXT NOT NULL DEFAULT '[]',
                    title TEXT NOT NULL,
                    topic_focus TEXT NOT NULL DEFAULT '',
                    difficulty TEXT NOT NULL DEFAULT 'medium',
                    question_types TEXT NOT NULL DEFAULT '[]',
                    questions TEXT NOT NULL DEFAULT '[]',
                    question_count INTEGER NOT NULL DEFAULT 0,
                    source_chunks TEXT NOT NULL DEFAULT '[]',
                    llm_provider TEXT NOT NULL DEFAULT '',
                    llm_model TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quiz_attempts (
                    id TEXT PRIMARY KEY,
                    quiz_id TEXT NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    score_percent REAL NOT NULL DEFAULT 0,
                    earned_points REAL NOT NULL DEFAULT 0,
                    total_points REAL NOT NULL DEFAULT 0,
                    responses TEXT NOT NULL DEFAULT '[]',
                    topic_breakdown TEXT NOT NULL DEFAULT '[]',
                    weak_topics TEXT NOT NULL DEFAULT '[]',
                    strong_topics TEXT NOT NULL DEFAULT '[]',
                    duration_seconds INTEGER NOT NULL DEFAULT 0,
                    completed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS topic_mastery (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    topic TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    correct_weighted REAL NOT NULL DEFAULT 0,
                    total_weighted REAL NOT NULL DEFAULT 0,
                    average_score REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'developing',
                    last_assessed_at TEXT NOT NULL,
                    UNIQUE(user_id, topic)
                );

                CREATE TABLE IF NOT EXISTS study_schedules (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    exam_date TEXT,
                    daily_minutes INTEGER NOT NULL DEFAULT 90,
                    focus_topics TEXT NOT NULL DEFAULT '[]',
                    weak_topics_snapshot TEXT NOT NULL DEFAULT '[]',
                    rationale TEXT NOT NULL DEFAULT '',
                    days TEXT NOT NULL DEFAULT '[]',
                    version INTEGER NOT NULL DEFAULT 1,
                    needs_adaptation INTEGER NOT NULL DEFAULT 0,
                    adapted_from_attempt_id TEXT,
                    llm_provider TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    # ---- Local auth helpers ----
    def create_local_user(self, email: str, password: str, display_name: str = "") -> dict[str, Any]:
        norm_email = email.strip().lower()
        now = _now_iso()
        user_id = str(uuid.uuid4())
        name = display_name.strip() or norm_email.split("@")[0]
        pw_hash = generate_password_hash(password)
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO users (id, email, password_hash, display_name, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, norm_email, pw_hash, name, now, now),
            )
        return {"id": user_id, "email": norm_email, "display_name": name, "exam_date": None, "daily_study_minutes": 90}

    def authenticate_local_user(self, email: str, password: str) -> dict[str, Any] | None:
        norm_email = email.strip().lower()
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (norm_email,)).fetchone()
        if not row or not check_password_hash(row["password_hash"], password):
            return None
        return {
            "id": row["id"],
            "email": row["email"],
            "display_name": row["display_name"],
            "exam_date": row["exam_date"],
            "daily_study_minutes": row["daily_study_minutes"],
        }

    def ensure_demo_user(self) -> dict[str, Any]:
        demo_email = "demo@cadence.local"
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (demo_email,)).fetchone()
        if row:
            return {
                "id": row["id"],
                "email": row["email"],
                "display_name": row["display_name"],
                "exam_date": row["exam_date"],
                "daily_study_minutes": row["daily_study_minutes"],
            }
        return self.create_local_user(demo_email, "demo-local-only-" + str(uuid.uuid4()), "Alex Student")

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
        user_dir = (self.upload_dir / user_id).resolve()
        if not str(user_dir).startswith(str(self.upload_dir.resolve())):
            raise ValueError("Invalid storage user path.")
        user_dir.mkdir(parents=True, exist_ok=True)
        rel_path = f"{user_id}/{material_id}_{filename}"
        target = (self.upload_dir / rel_path).resolve()
        if not str(target).startswith(str(user_dir)):
            raise ValueError("Invalid storage file path.")
        target.write_bytes(content)
        return rel_path

    def delete_original_file(
        self,
        user_id: str,
        storage_path: str,
        access_token: str | None = None,
    ) -> None:
        if not storage_path or not storage_path.startswith(f"{user_id}/"):
            return
        target = (self.upload_dir / storage_path).resolve()
        base = self.upload_dir.resolve()
        if str(target).startswith(str(base)) and target.is_file():
            target.unlink(missing_ok=True)

    # ---- Profiles ----
    def get_profile(self, user_id: str, access_token: str | None = None) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, email, display_name, exam_date, daily_study_minutes, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return dict(row) if row else None

    def update_profile(
        self,
        user_id: str,
        updates: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        allowed = {"display_name", "exam_date", "daily_study_minutes"}
        filtered = {k: v for k, v in updates.items() if k in allowed}
        if filtered:
            filtered["updated_at"] = _now_iso()
            cols = ", ".join(f"{k} = ?" for k in filtered)
            vals = list(filtered.values()) + [user_id]
            with self._conn() as conn:
                conn.execute(f"UPDATE users SET {cols} WHERE id = ?", vals)
        return self.get_profile(user_id) or {}

    # ---- Materials ----
    @staticmethod
    def _deserialize_material(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["topic_tags"] = json.loads(d.get("topic_tags") or "[]")
        return d

    def create_material(
        self,
        user_id: str,
        record: dict[str, Any],
        chunks: list[dict[str, Any]],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        now = _now_iso()
        mat_id = record.get("id") or str(uuid.uuid4())
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO materials (
                    id, user_id, title, source_type, original_filename, storage_path, mime_type,
                    size_bytes, char_count, word_count, page_count, chunk_count, topic_tags,
                    content_preview, full_text, embedding_provider, embedding_dim, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mat_id,
                    user_id,
                    record["title"],
                    record["source_type"],
                    record.get("original_filename"),
                    record.get("storage_path"),
                    record.get("mime_type"),
                    int(record.get("size_bytes", 0)),
                    int(record.get("char_count", 0)),
                    int(record.get("word_count", 0)),
                    int(record.get("page_count", 1)),
                    len(chunks),
                    json.dumps(record.get("topic_tags", [])),
                    record.get("content_preview", ""),
                    record.get("full_text", ""),
                    record.get("embedding_provider", "hashing-local"),
                    int(record.get("embedding_dim", 768)),
                    now,
                    now,
                ),
            )
            for chunk in chunks:
                conn.execute(
                    """
                    INSERT INTO document_chunks (
                        id, material_id, user_id, chunk_index, heading, content,
                        token_count, embedding, metadata, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        mat_id,
                        user_id,
                        int(chunk["chunk_index"]),
                        chunk.get("heading", ""),
                        chunk["content"],
                        int(chunk.get("token_count", 0)),
                        json.dumps(chunk.get("embedding", [])),
                        json.dumps(chunk.get("metadata", {})),
                        now,
                    ),
                )
        return self.get_material(user_id, mat_id) or {}

    def list_materials(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT id, user_id, title, source_type, original_filename, storage_path, mime_type,
                       size_bytes, char_count, word_count, page_count, chunk_count, topic_tags,
                       content_preview, embedding_provider, embedding_dim, created_at, updated_at
                FROM materials
                WHERE user_id = ?
                ORDER BY created_at DESC
                """,
                (user_id,),
            ).fetchall()
        return [self._deserialize_material(r) for r in rows]

    def get_material(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM materials WHERE id = ? AND user_id = ?",
                (material_id, user_id),
            ).fetchone()
        return self._deserialize_material(row) if row else None

    def get_chunks_for_material(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT id, material_id, user_id, chunk_index, heading, content, token_count, metadata, created_at
                FROM document_chunks
                WHERE user_id = ? AND material_id = ?
                ORDER BY chunk_index ASC
                """,
                (user_id, material_id),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["metadata"] = json.loads(d.get("metadata") or "{}")
            out.append(d)
        return out

    def delete_material(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> bool:
        mat = self.get_material(user_id, material_id)
        if not mat:
            return False
        with self._conn() as conn:
            cur = conn.execute(
                "DELETE FROM materials WHERE id = ? AND user_id = ?",
                (material_id, user_id),
            )
        if cur.rowcount > 0 and mat.get("storage_path"):
            self.delete_original_file(user_id, mat["storage_path"])
        return cur.rowcount > 0

    def search_chunks(
        self,
        user_id: str,
        query_embedding: list[float],
        top_k: int = 6,
        material_ids: list[str] | None = None,
        min_similarity: float = 0.0,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        params: list[Any] = [user_id]
        sql = "SELECT id, material_id, chunk_index, heading, content, token_count, embedding, metadata FROM document_chunks WHERE user_id = ?"
        if material_ids:
            placeholders = ", ".join("?" for _ in material_ids)
            sql += f" AND material_id IN ({placeholders})"
            params.extend(material_ids)

        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()

        scored: list[dict[str, Any]] = []
        for r in rows:
            vec = json.loads(r["embedding"] or "[]")
            sim = cosine_similarity(query_embedding, vec)
            if sim >= min_similarity:
                scored.append(
                    {
                        "id": r["id"],
                        "material_id": r["material_id"],
                        "chunk_index": r["chunk_index"],
                        "heading": r["heading"],
                        "content": r["content"],
                        "token_count": r["token_count"],
                        "metadata": json.loads(r["metadata"] or "{}"),
                        "similarity": sim,
                    }
                )
        scored.sort(key=lambda item: item["similarity"], reverse=True)
        return scored[: max(1, top_k)]

    # ---- Summaries ----
    @staticmethod
    def _deserialize_summary(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        for field in ("material_ids", "key_concepts", "definitions", "fundamental_principles", "revision_points", "source_chunks"):
            d[field] = json.loads(d.get(field) or "[]")
        return d

    def create_summary(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        sid = record.get("id") or str(uuid.uuid4())
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO summaries (
                    id, user_id, material_ids, topic_focus, title, overview, key_concepts,
                    definitions, fundamental_principles, revision_points, source_chunks,
                    llm_provider, llm_model, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sid,
                    user_id,
                    json.dumps(record.get("material_ids", [])),
                    record.get("topic_focus", ""),
                    record["title"],
                    record["overview"],
                    json.dumps(record.get("key_concepts", [])),
                    json.dumps(record.get("definitions", [])),
                    json.dumps(record.get("fundamental_principles", [])),
                    json.dumps(record.get("revision_points", [])),
                    json.dumps(record.get("source_chunks", [])),
                    record.get("llm_provider", ""),
                    record.get("llm_model", ""),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM summaries WHERE id = ? AND user_id = ?", (sid, user_id)).fetchone()
        return self._deserialize_summary(row)

    def list_summaries(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM summaries WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
        return [self._deserialize_summary(r) for r in rows]

    def delete_summary(
        self,
        user_id: str,
        summary_id: str,
        access_token: str | None = None,
    ) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM summaries WHERE id = ? AND user_id = ?", (summary_id, user_id))
        return cur.rowcount > 0

    # ---- Flashcards ----
    @staticmethod
    def _deserialize_card(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["material_ids"] = json.loads(d.get("material_ids") or "[]")
        d["source_chunks"] = json.loads(d.get("source_chunks") or "[]")
        return d

    def create_flashcards(
        self,
        user_id: str,
        cards: list[dict[str, Any]],
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        now = _now_iso()
        ids: list[str] = []
        with self._conn() as conn:
            for c in cards:
                cid = str(uuid.uuid4())
                ids.append(cid)
                conn.execute(
                    """
                    INSERT INTO flashcards (
                        id, user_id, material_id, material_ids, deck_title, topic, difficulty,
                        question, answer, hint, mastery_status, review_count, source_chunks,
                        llm_provider, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', 0, ?, ?, ?)
                    """,
                    (
                        cid,
                        user_id,
                        c.get("material_id"),
                        json.dumps(c.get("material_ids", [])),
                        c.get("deck_title", "Study Deck"),
                        c.get("topic", "General"),
                        c.get("difficulty", "medium"),
                        c["question"],
                        c["answer"],
                        c.get("hint", ""),
                        json.dumps(c.get("source_chunks", [])),
                        c.get("llm_provider", ""),
                        now,
                    ),
                )
            placeholders = ", ".join("?" for _ in ids)
            rows = conn.execute(
                f"SELECT * FROM flashcards WHERE user_id = ? AND id IN ({placeholders}) ORDER BY created_at DESC",
                [user_id] + ids,
            ).fetchall()
        return [self._deserialize_card(r) for r in rows]

    def list_flashcards(
        self,
        user_id: str,
        difficulty: str | None = None,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        params: list[Any] = [user_id]
        sql = "SELECT * FROM flashcards WHERE user_id = ?"
        if difficulty and difficulty in {"easy", "medium", "hard"}:
            sql += " AND difficulty = ?"
            params.append(difficulty)
        sql += " ORDER BY created_at DESC"
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._deserialize_card(r) for r in rows]

    def update_flashcard(
        self,
        user_id: str,
        flashcard_id: str,
        updates: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        allowed = {"mastery_status", "review_count", "last_reviewed_at"}
        filtered = {k: v for k, v in updates.items() if k in allowed}
        if not filtered:
            return None
        cols = ", ".join(f"{k} = ?" for k in filtered)
        vals = list(filtered.values()) + [flashcard_id, user_id]
        with self._conn() as conn:
            conn.execute(f"UPDATE flashcards SET {cols} WHERE id = ? AND user_id = ?", vals)
            row = conn.execute(
                "SELECT * FROM flashcards WHERE id = ? AND user_id = ?",
                (flashcard_id, user_id),
            ).fetchone()
        return self._deserialize_card(row) if row else None

    def delete_flashcard(
        self,
        user_id: str,
        flashcard_id: str,
        access_token: str | None = None,
    ) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM flashcards WHERE id = ? AND user_id = ?", (flashcard_id, user_id))
        return cur.rowcount > 0

    # ---- Quizzes & Attempts ----
    @staticmethod
    def _deserialize_quiz(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        for field in ("material_ids", "question_types", "questions", "source_chunks"):
            d[field] = json.loads(d.get(field) or "[]")
        return d

    def create_quiz(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        qid = record.get("id") or str(uuid.uuid4())
        now = _now_iso()
        questions = record.get("questions", [])
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO quizzes (
                    id, user_id, material_ids, title, topic_focus, difficulty, question_types,
                    questions, question_count, source_chunks, llm_provider, llm_model, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    qid,
                    user_id,
                    json.dumps(record.get("material_ids", [])),
                    record["title"],
                    record.get("topic_focus", ""),
                    record.get("difficulty", "medium"),
                    json.dumps(record.get("question_types", [])),
                    json.dumps(questions),
                    len(questions),
                    json.dumps(record.get("source_chunks", [])),
                    record.get("llm_provider", ""),
                    record.get("llm_model", ""),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM quizzes WHERE id = ? AND user_id = ?", (qid, user_id)).fetchone()
        return self._deserialize_quiz(row)

    def list_quizzes(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM quizzes WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
        return [self._deserialize_quiz(r) for r in rows]

    def get_quiz(
        self,
        user_id: str,
        quiz_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM quizzes WHERE id = ? AND user_id = ?",
                (quiz_id, user_id),
            ).fetchone()
        return self._deserialize_quiz(row) if row else None

    @staticmethod
    def _deserialize_attempt(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        for field in ("responses", "topic_breakdown", "weak_topics", "strong_topics"):
            d[field] = json.loads(d.get(field) or "[]")
        return d

    def create_quiz_attempt(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        aid = str(uuid.uuid4())
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO quiz_attempts (
                    id, quiz_id, user_id, score_percent, earned_points, total_points,
                    responses, topic_breakdown, weak_topics, strong_topics, duration_seconds, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    aid,
                    record["quiz_id"],
                    user_id,
                    float(record["score_percent"]),
                    float(record["earned_points"]),
                    float(record["total_points"]),
                    json.dumps(record.get("responses", [])),
                    json.dumps(record.get("topic_breakdown", [])),
                    json.dumps(record.get("weak_topics", [])),
                    json.dumps(record.get("strong_topics", [])),
                    int(record.get("duration_seconds", 0)),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM quiz_attempts WHERE id = ? AND user_id = ?",
                (aid, user_id),
            ).fetchone()
        return self._deserialize_attempt(row)

    def list_quiz_attempts(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM quiz_attempts WHERE user_id = ? ORDER BY completed_at DESC",
                (user_id,),
            ).fetchall()
        return [self._deserialize_attempt(r) for r in rows]

    # ---- Topic Mastery ----
    def list_topic_mastery(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM topic_mastery WHERE user_id = ? ORDER BY average_score ASC, attempts DESC",
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def upsert_topic_mastery(
        self,
        user_id: str,
        topic: str,
        earned_weight: float,
        total_weight: float,
        access_token: str | None = None,
    ) -> dict[str, Any]:
        clean_topic = (topic or "General").strip()[:60]
        now = _now_iso()
        with self._conn() as conn:
            existing = conn.execute(
                "SELECT * FROM topic_mastery WHERE user_id = ? AND lower(topic) = lower(?)",
                (user_id, clean_topic),
            ).fetchone()
            if existing:
                attempts = int(existing["attempts"]) + 1
                cw = float(existing["correct_weighted"]) + float(earned_weight)
                tw = float(existing["total_weighted"]) + float(total_weight)
                avg = round((cw / tw) * 100.0, 2) if tw > 0 else 0.0
                status = _topic_status(avg)
                conn.execute(
                    """
                    UPDATE topic_mastery
                    SET attempts = ?, correct_weighted = ?, total_weighted = ?,
                        average_score = ?, status = ?, last_assessed_at = ?
                    WHERE id = ? AND user_id = ?
                    """,
                    (attempts, cw, tw, avg, status, now, existing["id"], user_id),
                )
                row = conn.execute("SELECT * FROM topic_mastery WHERE id = ?", (existing["id"],)).fetchone()
            else:
                tid = str(uuid.uuid4())
                cw = float(earned_weight)
                tw = float(total_weight)
                avg = round((cw / tw) * 100.0, 2) if tw > 0 else 0.0
                status = _topic_status(avg)
                conn.execute(
                    """
                    INSERT INTO topic_mastery (
                        id, user_id, topic, attempts, correct_weighted, total_weighted,
                        average_score, status, last_assessed_at
                    ) VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?)
                    """,
                    (tid, user_id, clean_topic, cw, tw, avg, status, now),
                )
                row = conn.execute("SELECT * FROM topic_mastery WHERE id = ?", (tid,)).fetchone()
        return dict(row)

    # ---- Study Schedules ----
    @staticmethod
    def _deserialize_schedule(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["focus_topics"] = json.loads(d.get("focus_topics") or "[]")
        d["weak_topics_snapshot"] = json.loads(d.get("weak_topics_snapshot") or "[]")
        d["days"] = json.loads(d.get("days") or "[]")
        d["needs_adaptation"] = bool(d.get("needs_adaptation"))
        return d

    def create_schedule(
        self,
        user_id: str,
        record: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any]:
        sid = str(uuid.uuid4())
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO study_schedules (
                    id, user_id, title, exam_date, daily_minutes, focus_topics,
                    weak_topics_snapshot, rationale, days, version, needs_adaptation,
                    adapted_from_attempt_id, llm_provider, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sid,
                    user_id,
                    record["title"],
                    record.get("exam_date"),
                    int(record.get("daily_minutes", 90)),
                    json.dumps(record.get("focus_topics", [])),
                    json.dumps(record.get("weak_topics_snapshot", [])),
                    record.get("rationale", ""),
                    json.dumps(record.get("days", [])),
                    int(record.get("version", 1)),
                    1 if record.get("needs_adaptation") else 0,
                    record.get("adapted_from_attempt_id"),
                    record.get("llm_provider", ""),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM study_schedules WHERE id = ? AND user_id = ?",
                (sid, user_id),
            ).fetchone()
        return self._deserialize_schedule(row)

    def get_latest_schedule(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM study_schedules WHERE user_id = ? ORDER BY updated_at DESC LIMIT 1",
                (user_id,),
            ).fetchone()
        return self._deserialize_schedule(row) if row else None

    def update_schedule(
        self,
        user_id: str,
        schedule_id: str,
        updates: dict[str, Any],
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        allowed = {"days", "exam_date", "daily_minutes", "needs_adaptation", "rationale", "title"}
        cols: list[str] = []
        vals: list[Any] = []
        for k, v in updates.items():
            if k not in allowed:
                continue
            if k == "days":
                v = json.dumps(v)
            elif k == "needs_adaptation":
                v = 1 if v else 0
            cols.append(f"{k} = ?")
            vals.append(v)
        if not cols:
            return None
        cols.append("updated_at = ?")
        vals.extend([_now_iso(), schedule_id, user_id])
        with self._conn() as conn:
            conn.execute(f"UPDATE study_schedules SET {', '.join(cols)} WHERE id = ? AND user_id = ?", vals)
            row = conn.execute(
                "SELECT * FROM study_schedules WHERE id = ? AND user_id = ?",
                (schedule_id, user_id),
            ).fetchone()
        return self._deserialize_schedule(row) if row else None

    def mark_schedules_need_adaptation(
        self,
        user_id: str,
        access_token: str | None = None,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE study_schedules SET needs_adaptation = 1 WHERE user_id = ?",
                (user_id,),
            )
