"""Tests for embeddings, JSON parsing, response validators, and extractive fallback."""

from __future__ import annotations

from datetime import date, timedelta

from backend.ai.fallback_generator import (
    build_adaptive_fallback_schedule,
    build_extractive_flashcards,
    build_extractive_quiz,
    build_extractive_summary,
    grade_short_answer_heuristic,
)
from backend.ai.llm_client import extract_json_object
from backend.ai.validators import (
    validate_flashcards_payload,
    validate_quiz_payload,
    validate_schedule_payload,
    validate_short_answer_grade,
    validate_summary_payload,
)
from backend.embeddings.service import EmbeddingService, cosine_similarity
from config import load_config


def test_hashing_embedding_similarity_ranks_relevant_chunk_higher():
    cfg = load_config({"embedding_provider_setting": "hashing", "gemini_api_key": ""})
    emb = EmbeddingService(cfg)
    docs = [
        "TCP congestion control uses slow start, congestion avoidance, and fast retransmit windows.",
        "Photosynthesis converts solar energy into glucose inside chloroplasts via light reactions.",
    ]
    vecs, provider = emb.embed_texts(docs)
    assert provider == "hashing-local"
    assert len(vecs[0]) == cfg.embedding_dim
    q_vec, _ = emb.embed_query("How does TCP congestion control avoid packet loss?")
    assert cosine_similarity(q_vec, vecs[0]) > cosine_similarity(q_vec, vecs[1])


def test_extract_json_object_handles_fences_and_prose():
    raw = "Here is the output:\n```json\n{\"title\": \"Summary\", \"overview\": \"OK\"}\n```\nHope it helps."
    parsed = extract_json_object(raw)
    assert parsed["title"] == "Summary"


def test_validators_and_extractive_generators():
    chunks = [
        {
            "material_id": "m1",
            "material_title": "Databases Unit 3",
            "heading": "ACID Transactions",
            "chunk_index": 0,
            "content": (
                "Atomicity guarantees that every operation inside a database transaction succeeds together or rolls back completely. "
                "Consistency ensures each committed transaction preserves all schema constraints and integrity rules. "
                "Isolation separates concurrent transactions so intermediate states remain invisible to other sessions. "
                "Durability guarantees committed updates survive power failures using write-ahead logging."
            ),
        }
    ]

    summary = validate_summary_payload(build_extractive_summary(chunks, topic_focus="ACID"))
    assert summary["overview"]
    assert len(summary["key_concepts"]) >= 1
    assert len(summary["revision_points"]) >= 1

    deck_title, cards = validate_flashcards_payload(
        build_extractive_flashcards(chunks, count=4, difficulty="mixed")
    )
    assert deck_title
    assert len(cards) >= 3
    assert {c["difficulty"] for c in cards}.issubset({"easy", "medium", "hard"})

    q_title, questions = validate_quiz_payload(
        build_extractive_quiz(chunks, question_count=6, question_types=["mcq", "true_false", "short_answer"])
    )
    assert q_title
    assert len(questions) == 6
    for q in questions:
        if q["type"] == "mcq":
            assert len(q["options"]) == 4
            assert q["correct_answer"] in q["options"]
        elif q["type"] == "true_false":
            assert q["correct_answer"] in {"True", "False"}

    grade = validate_short_answer_grade(
        grade_short_answer_heuristic(
            "Atomicity ensures all transaction operations succeed or roll back together using consistency.",
            chunks[0]["content"],
            ["Atomicity", "transaction", "rolls back"],
        )
    )
    assert grade["score_ratio"] >= 0.7
    assert grade["is_correct"] is True

    days_meta = [
        {"day_number": i + 1, "date": (date.today() + timedelta(days=i)).isoformat(), "date_label": f"Day {i + 1}"}
        for i in range(7)
    ]
    title, rationale, days = validate_schedule_payload(
        build_adaptive_fallback_schedule(
            materials_summary=[{"id": "m1", "title": "Databases", "topic_tags": ["ACID"]}],
            weak_topics=[{"topic": "Isolation", "average_score": 45.0, "attempts": 2}],
            strong_topics=[{"topic": "Durability", "average_score": 92.0, "attempts": 2}],
            daily_minutes=90,
            exam_date=(date.today() + timedelta(days=10)).isoformat(),
            days_meta=days_meta,
        ),
        days_meta=days_meta,
    )
    assert title
    assert "Isolation" in rationale
    assert len(days) == 7
    assert all(len(d["tasks"]) >= 2 for d in days)
