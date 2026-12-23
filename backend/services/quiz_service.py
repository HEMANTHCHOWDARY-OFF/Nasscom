"""AI quiz generation, automated evaluation, and weak/strong topic detection service."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from backend.ai.fallback_generator import build_extractive_quiz, grade_short_answer_heuristic
from backend.ai.validators import validate_quiz_payload, validate_short_answer_grade
from backend.rag.pipeline import RAGPipeline
from backend.rag.prompts import quiz_prompts, short_answer_grade_prompts
from backend.storage.base import BaseStorage


def sanitize_quiz_for_student(quiz: dict[str, Any]) -> dict[str, Any]:
    """Strip answer keys before sending an active quiz to the client."""
    clean = dict(quiz)
    safe_questions = []
    for q in quiz.get("questions") or []:
        safe_questions.append(
            {
                "id": q["id"],
                "type": q["type"],
                "topic": q["topic"],
                "difficulty": q["difficulty"],
                "question": q["question"],
                "options": q.get("options", []),
                "points": q.get("points", 1),
            }
        )
    clean["questions"] = safe_questions
    return clean


class QuizService:
    """Connects RAG quiz generation, grading, persistent attempts, and topic mastery."""

    def __init__(self, storage: BaseStorage, rag: RAGPipeline) -> None:
        self.storage = storage
        self.rag = rag

    def generate_quiz(
        self,
        user_id: str,
        material_ids: list[str] | None = None,
        topic_focus: str = "",
        question_count: int = 6,
        question_types: list[str] | None = None,
        difficulty: str = "medium",
        access_token: str | None = None,
    ) -> dict[str, Any]:
        safe_count = max(2, min(int(question_count or 6), 20))
        valid_types = [t for t in (question_types or ["mcq", "true_false", "short_answer"]) if t in {"mcq", "true_false", "short_answer"}]
        if not valid_types:
            valid_types = ["mcq"]
        safe_diff = (difficulty or "medium").lower()
        if safe_diff not in {"easy", "medium", "hard", "mixed"}:
            safe_diff = "medium"

        ctx = self.rag.retrieve_context(
            user_id=user_id,
            query=topic_focus,
            material_ids=material_ids,
            top_k=min(12, max(6, safe_count)),
            access_token=access_token,
        )
        if not ctx.chunks:
            raise ValueError("Upload at least one study material before generating a quiz.")

        sys_prompt, usr_prompt = quiz_prompts(
            ctx.chunks,
            question_count=safe_count,
            question_types=valid_types,
            difficulty=safe_diff,
            topic_focus=topic_focus,
        )
        raw, provider, model, llm_err = self.rag.generate_json(sys_prompt, usr_prompt)

        default_title = f"{topic_focus.strip() or ctx.chunks[0].get('material_title', 'Study')} Quiz"
        validated: tuple[str, list[dict[str, Any]]] | None = None
        if raw is not None:
            try:
                validated = validate_quiz_payload(
                    raw,
                    default_title=default_title,
                    allowed_types=valid_types,
                    default_difficulty="medium" if safe_diff == "mixed" else safe_diff,
                )
            except ValueError:
                validated = None

        if validated is None:
            provider = "extractive"
            model = "extractive-fallback"
            validated = validate_quiz_payload(
                build_extractive_quiz(
                    ctx.chunks,
                    question_count=safe_count,
                    question_types=valid_types,
                    difficulty=safe_diff,
                    topic_focus=topic_focus,
                ),
                default_title=default_title,
                allowed_types=valid_types,
                default_difficulty="medium" if safe_diff == "mixed" else safe_diff,
            )

        title, questions = validated
        scoped_mats = list({c["material_id"] for c in ctx.chunks if c.get("material_id")})
        saved = self.storage.create_quiz(
            user_id,
            {
                "material_ids": scoped_mats,
                "title": title,
                "topic_focus": topic_focus.strip(),
                "difficulty": safe_diff,
                "question_types": valid_types,
                "questions": questions,
                "source_chunks": ctx.citations,
                "llm_provider": provider,
                "llm_model": model,
            },
            access_token=access_token,
        )
        sanitized = sanitize_quiz_for_student(saved)
        if llm_err and provider == "extractive":
            sanitized["fallback_notice"] = "AI provider unavailable; generated questions directly from your uploaded text."
        return sanitized

    def list_quizzes(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        quizzes = self.storage.list_quizzes(user_id, access_token=access_token)
        return [sanitize_quiz_for_student(q) for q in quizzes]

    def get_quiz_for_taking(
        self,
        user_id: str,
        quiz_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        quiz = self.storage.get_quiz(user_id, quiz_id, access_token=access_token)
        return sanitize_quiz_for_student(quiz) if quiz else None

    def submit_attempt(
        self,
        user_id: str,
        quiz_id: str,
        answers: dict[str, str],
        duration_seconds: int = 0,
        access_token: str | None = None,
    ) -> dict[str, Any]:
        quiz = self.storage.get_quiz(user_id, quiz_id, access_token=access_token)
        if not quiz:
            raise LookupError("Quiz not found.")

        questions = quiz.get("questions") or []
        if not questions:
            raise ValueError("This quiz has no questions to grade.")

        responses: list[dict[str, Any]] = []
        topic_stats: dict[str, dict[str, Any]] = defaultdict(lambda: {"earned": 0.0, "total": 0.0, "correct": 0, "count": 0})
        total_points = 0.0
        earned_points = 0.0

        for q in questions:
            qid = q["id"]
            q_type = q["type"]
            q_points = float(q.get("points", 2 if q_type == "short_answer" else 1))
            student_answer = str(answers.get(qid, "") or "").strip()
            correct_answer = str(q.get("correct_answer", "")).strip()
            explanation = q.get("explanation", "")
            topic = q.get("topic") or "General"

            key_points_covered: list[str] = []
            missing_points: list[str] = []
            grading_method = "exact"

            if q_type in {"mcq", "true_false"}:
                is_correct = student_answer.lower() == correct_answer.lower() and bool(student_answer)
                ratio = 1.0 if is_correct else 0.0
                feedback = (
                    "Correct!" if is_correct else (
                        "No answer selected." if not student_answer else f"Expected: {correct_answer}."
                    )
                )
            else:
                if not student_answer:
                    graded = {
                        "score_ratio": 0.0,
                        "is_correct": False,
                        "feedback": "No answer was submitted.",
                        "key_points_covered": [],
                        "missing_points": q.get("key_points", [])[:4],
                    }
                    grading_method = "empty"
                else:
                    sys_p, usr_p = short_answer_grade_prompts(
                        question=q["question"],
                        model_answer=correct_answer,
                        student_answer=student_answer,
                        key_points=q.get("key_points", []),
                        explanation=explanation,
                    )
                    raw_grade, provider, _, _ = self.rag.generate_json(sys_p, usr_p)
                    if raw_grade is not None:
                        try:
                            graded = validate_short_answer_grade(raw_grade)
                            grading_method = provider
                        except Exception:
                            graded = grade_short_answer_heuristic(student_answer, correct_answer, q.get("key_points", []))
                            grading_method = "rubric"
                    else:
                        graded = grade_short_answer_heuristic(student_answer, correct_answer, q.get("key_points", []))
                        grading_method = "rubric"

                ratio = float(graded["score_ratio"])
                is_correct = bool(graded["is_correct"])
                feedback = graded["feedback"]
                key_points_covered = graded["key_points_covered"]
                missing_points = graded["missing_points"]

            q_earned = round(q_points * ratio, 2)
            earned_points += q_earned
            total_points += q_points

            topic_stats[topic]["earned"] += q_earned
            topic_stats[topic]["total"] += q_points
            topic_stats[topic]["count"] += 1
            if is_correct:
                topic_stats[topic]["correct"] += 1

            responses.append(
                {
                    "question_id": qid,
                    "type": q_type,
                    "topic": topic,
                    "difficulty": q.get("difficulty", "medium"),
                    "question": q["question"],
                    "student_answer": student_answer,
                    "correct_answer": correct_answer,
                    "is_correct": is_correct,
                    "score_ratio": ratio,
                    "earned_points": q_earned,
                    "max_points": q_points,
                    "feedback": feedback,
                    "explanation": explanation,
                    "key_points_covered": key_points_covered,
                    "missing_points": missing_points,
                    "grading_method": grading_method,
                }
            )

        score_percent = round((earned_points / total_points) * 100.0, 2) if total_points > 0 else 0.0
        topic_breakdown: list[dict[str, Any]] = []
        weak_topics: list[str] = []
        strong_topics: list[str] = []

        for topic, stats in sorted(topic_stats.items(), key=lambda kv: (kv[1]["earned"] / kv[1]["total"] if kv[1]["total"] else 0)):
            pct = round((stats["earned"] / stats["total"]) * 100.0, 2) if stats["total"] > 0 else 0.0
            status = "weak" if pct < 65.0 else ("strong" if pct >= 82.0 else "developing")
            if status == "weak":
                weak_topics.append(topic)
            elif status == "strong":
                strong_topics.append(topic)
            topic_breakdown.append(
                {
                    "topic": topic,
                    "score_percent": pct,
                    "earned_points": round(stats["earned"], 2),
                    "total_points": round(stats["total"], 2),
                    "correct": stats["correct"],
                    "count": stats["count"],
                    "status": status,
                }
            )
            # Persist cumulative topic mastery across attempts
            self.storage.upsert_topic_mastery(
                user_id=user_id,
                topic=topic,
                earned_weight=stats["earned"],
                total_weight=stats["total"],
                access_token=access_token,
            )

        attempt = self.storage.create_quiz_attempt(
            user_id,
            {
                "quiz_id": quiz_id,
                "score_percent": score_percent,
                "earned_points": round(earned_points, 2),
                "total_points": round(total_points, 2),
                "responses": responses,
                "topic_breakdown": topic_breakdown,
                "weak_topics": weak_topics,
                "strong_topics": strong_topics,
                "duration_seconds": max(0, int(duration_seconds or 0)),
            },
            access_token=access_token,
        )
        # Signal Module 4 that assessment results changed and schedule can be re-adapted
        self.storage.mark_schedules_need_adaptation(user_id, access_token=access_token)
        attempt["quiz_title"] = quiz.get("title", "Practice Quiz")
        return attempt

    def list_attempts(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        attempts = self.storage.list_quiz_attempts(user_id, access_token=access_token)
        quiz_map = {q["id"]: q.get("title", "Practice Quiz") for q in self.storage.list_quizzes(user_id, access_token=access_token)}
        for a in attempts:
            a["quiz_title"] = quiz_map.get(a.get("quiz_id", ""), "Practice Quiz")
        return attempts
