"""End-to-end Flask API, auth isolation, CSRF, and 4-module integration tests."""

from __future__ import annotations

import io
from datetime import date, timedelta
from pathlib import Path

import pytest

from backend import create_app


@pytest.fixture
def app(tmp_path: Path):
    return create_app(
        {
            "storage_backend_setting": "local",
            "local_data_dir": tmp_path,
            "local_db_path": tmp_path / "test.db",
            "local_upload_dir": tmp_path / "uploads",
            "llm_provider_setting": "extractive",
            "groq_api_key": "",
            "gemini_api_key": "",
            "embedding_provider_setting": "hashing",
            "secret_key": "test-secret-key",
        }
    )


def _get_csrf(client) -> str:
    resp = client.get("/login")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    marker = 'name="csrf-token" content="'
    start = html.index(marker) + len(marker)
    end = html.index('"', start)
    return html[start:end]


def _register_and_login(client, email: str, password: str = "securepass123", name: str = "Student") -> str:
    csrf = _get_csrf(client)
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": name},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["csrf_token"]


def test_health_and_unauth_redirects(app):
    client = app.test_client()
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.get_json()
    assert body["status"] == "ok"
    assert body["storage_backend"] == "local-sqlite"

    assert client.get("/").status_code == 200
    assert client.get("/dashboard").status_code == 302
    assert client.get("/api/materials").status_code == 401


def test_full_adaptive_learning_workflow_and_user_isolation(app):
    alice = app.test_client()
    csrf_a = _register_and_login(alice, "alice@example.edu", name="Alice")

    # 1. Paste study notes
    paste_resp = alice.post(
        "/api/materials/text",
        json={
            "title": "Operating Systems Unit 1",
            "text": (
                "# CPU Scheduling\n"
                "Round Robin scheduling assigns a fixed time quantum to each ready process in cyclic order. "
                "Shortest Job First minimizes average waiting time when burst times are known beforehand.\n\n"
                "# Virtual Memory\n"
                "Demand paging loads memory pages into physical frames only when referenced by a process. "
                "Thrashing occurs when a system spends excessive time swapping pages rather than executing instructions."
            ),
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    assert paste_resp.status_code == 201, paste_resp.get_json()
    mat_id = paste_resp.get_json()["material"]["id"]
    assert paste_resp.get_json()["material"]["chunk_count"] >= 1

    # Also test TXT file upload
    txt_content = (
        b"Deadlock occurs when four Coffman conditions hold simultaneously: mutual exclusion, "
        b"hold and wait, no preemption, and circular wait across competing processes."
    )
    upload_resp = alice.post(
        "/api/materials/upload",
        data={"file": (io.BytesIO(txt_content), "deadlocks.txt"), "title": "Deadlock Notes"},
        headers={"X-CSRF-Token": csrf_a},
        content_type="multipart/form-data",
    )
    assert upload_resp.status_code == 201

    # Semantic RAG search
    rag_resp = alice.post(
        "/api/rag/search",
        json={"query": "What causes thrashing in virtual memory?", "top_k": 3},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert rag_resp.status_code == 200
    assert len(rag_resp.get_json()["results"]) >= 1

    # 2. Summary & Flashcards
    sum_resp = alice.post(
        "/api/summaries/generate",
        json={"material_ids": [mat_id], "topic_focus": "Virtual Memory"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert sum_resp.status_code == 201
    assert sum_resp.get_json()["summary"]["overview"]

    fc_resp = alice.post(
        "/api/flashcards/generate",
        json={"material_ids": [mat_id], "difficulty": "hard", "count": 4},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert fc_resp.status_code == 201
    cards = fc_resp.get_json()["cards"]
    assert len(cards) >= 3
    review_resp = alice.patch(
        f"/api/flashcards/{cards[0]['id']}/review",
        json={"status": "mastered"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert review_resp.status_code == 200
    assert review_resp.get_json()["flashcard"]["mastery_status"] == "mastered"

    # 3. Quiz generate & submit
    q_resp = alice.post(
        "/api/quizzes/generate",
        json={
            "material_ids": [mat_id],
            "question_count": 4,
            "question_types": ["mcq", "true_false", "short_answer"],
            "difficulty": "medium",
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    assert q_resp.status_code == 201
    quiz = q_resp.get_json()["quiz"]
    # Answer keys must never be leaked to client before submission
    assert all("correct_answer" not in q for q in quiz["questions"])

    answers = {}
    for q in quiz["questions"]:
        if q["type"] == "short_answer":
            answers[q["id"]] = "Processes and pages swapped frequently"
        else:
            answers[q["id"]] = q["options"][0]

    sub_resp = alice.post(
        f"/api/quizzes/{quiz['id']}/submit",
        json={"answers": answers, "duration_seconds": 65},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert sub_resp.status_code == 201
    attempt = sub_resp.get_json()["attempt"]
    assert "score_percent" in attempt
    assert len(attempt["responses"]) == len(quiz["questions"])

    # 4. Adaptive 7-day schedule & task completion
    exam = (date.today() + timedelta(days=12)).isoformat()
    sched_resp = alice.post(
        "/api/schedule/generate",
        json={"exam_date": exam, "daily_minutes": 90},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert sched_resp.status_code == 201
    sched = sched_resp.get_json()["schedule"]
    assert len(sched["days"]) == 7
    first_task = sched["days"][0]["tasks"][0]
    toggle_resp = alice.patch(
        f"/api/schedule/{sched['id']}/tasks/{first_task['id']}",
        json={"completed": True},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert toggle_resp.status_code == 200
    assert toggle_resp.get_json()["schedule"]["stats"]["completed_tasks"] == 1

    # Analytics endpoint
    an_resp = alice.get("/api/analytics/overview")
    assert an_resp.status_code == 200
    an = an_resp.get_json()
    assert an["kpis"]["material_count"] == 2
    assert an["kpis"]["flashcards_mastered"] == 1
    assert an["kpis"]["quiz_attempts_count"] == 1

    # Library hub and document-scoped workspace render cleanly
    assert alice.get("/dashboard").status_code == 200
    assert alice.get(f"/study/{mat_id}").status_code == 200
    assert alice.get(f"/study/{mat_id}?tab=quizzes").status_code == 200

    # Document-scoped history filters return Alice's items for that document
    assert len(alice.get(f"/api/summaries?material_id={mat_id}").get_json()["summaries"]) == 1
    assert len(alice.get(f"/api/flashcards?material_id={mat_id}").get_json()["flashcards"]) >= 3
    assert len(alice.get(f"/api/quizzes?material_id={mat_id}").get_json()["quizzes"]) == 1
    assert len(alice.get(f"/api/quizzes/attempts?material_id={mat_id}").get_json()["attempts"]) == 1

    # Legacy module paths redirect cleanly back to the single Library hub
    for path in ("/materials", "/studio", "/quizzes", "/schedule", "/analytics"):
        assert alice.get(path).status_code == 302

    # User isolation: Bob cannot see or delete Alice's material
    bob = app.test_client()
    csrf_b = _register_and_login(bob, "bob@example.edu", name="Bob")
    assert bob.get("/api/materials").get_json()["materials"] == []
    assert bob.get(f"/api/materials/{mat_id}").status_code == 404
    assert bob.get(f"/study/{mat_id}").status_code == 302
    assert bob.delete(f"/api/materials/{mat_id}", headers={"X-CSRF-Token": csrf_b}).status_code == 404
    assert bob.get(f"/api/quizzes/{quiz['id']}").status_code == 404

    # CSRF check rejects mutating call without token
    assert alice.post("/api/materials/text", json={"title": "No CSRF", "text": "x" * 60}).status_code == 403
