"""Adaptive 7-day study scheduling service driven by materials, weak topics, and exam date."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from backend.ai.fallback_generator import build_adaptive_fallback_schedule
from backend.ai.validators import validate_schedule_payload
from backend.rag.pipeline import RAGPipeline
from backend.rag.prompts import schedule_prompts
from backend.storage.base import BaseStorage


def _build_week_days_meta(start_date: date | None = None) -> list[dict[str, Any]]:
    base = start_date or date.today()
    days: list[dict[str, Any]] = []
    for i in range(7):
        d = base + timedelta(days=i)
        days.append(
            {
                "day_number": i + 1,
                "date": d.isoformat(),
                "date_label": d.strftime("%a, %b %d"),
            }
        )
    return days


def _validate_exam_date(raw_date: str | None) -> str | None:
    if not raw_date or not str(raw_date).strip():
        return None
    text = str(raw_date).strip()
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
        return parsed.isoformat()
    except ValueError as exc:
        raise ValueError("Exam date must use YYYY-MM-DD format.") from exc


class ScheduleService:
    """Creates, tracks, and re-adapts personalised 7-day study schedules."""

    def __init__(self, storage: BaseStorage, rag: RAGPipeline) -> None:
        self.storage = storage
        self.rag = rag

    def get_current_schedule(self, user_id: str, access_token: str | None = None) -> dict[str, Any] | None:
        schedule = self.storage.get_latest_schedule(user_id, access_token=access_token)
        if not schedule:
            return None
        return self._attach_progress_stats(schedule)

    @staticmethod
    def _attach_progress_stats(schedule: dict[str, Any]) -> dict[str, Any]:
        days = schedule.get("days") or []
        total_tasks = 0
        completed_tasks = 0
        total_minutes = 0
        completed_minutes = 0
        for day in days:
            for task in day.get("tasks") or []:
                total_tasks += 1
                dur = int(task.get("duration_minutes", 0))
                total_minutes += dur
                if task.get("completed"):
                    completed_tasks += 1
                    completed_minutes += dur
        pct = round((completed_tasks / total_tasks) * 100.0, 1) if total_tasks else 0.0
        enriched = dict(schedule)
        enriched["stats"] = {
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "total_minutes": total_minutes,
            "completed_minutes": completed_minutes,
            "completion_percent": pct,
        }
        if schedule.get("exam_date"):
            try:
                days_left = (datetime.strptime(schedule["exam_date"], "%Y-%m-%d").date() - date.today()).days
                enriched["stats"]["days_until_exam"] = max(0, days_left)
            except ValueError:
                enriched["stats"]["days_until_exam"] = None
        else:
            enriched["stats"]["days_until_exam"] = None
        return enriched

    def generate_schedule(
        self,
        user_id: str,
        exam_date: str | None = None,
        daily_minutes: int | None = None,
        access_token: str | None = None,
    ) -> dict[str, Any]:
        profile = self.storage.get_profile(user_id, access_token=access_token) or {}
        validated_exam = _validate_exam_date(exam_date) if exam_date is not None else profile.get("exam_date")
        budget = int(daily_minutes or profile.get("daily_study_minutes") or 90)
        budget = max(20, min(budget, 480))

        # Keep user profile aligned with schedule preferences
        self.storage.update_profile(
            user_id,
            {"exam_date": validated_exam, "daily_study_minutes": budget},
            access_token=access_token,
        )

        materials = self.storage.list_materials(user_id, access_token=access_token)
        materials_summary = [
            {
                "id": m["id"],
                "title": m["title"],
                "topic_tags": (m.get("topic_tags") or [])[:4],
                "word_count": m.get("word_count", 0),
            }
            for m in materials[:12]
        ]

        mastery = self.storage.list_topic_mastery(user_id, access_token=access_token)
        weak_topics = [
            {"topic": m["topic"], "average_score": float(m["average_score"]), "attempts": int(m["attempts"])}
            for m in mastery
            if m.get("status") == "weak" or float(m.get("average_score", 0)) < 65.0
        ]
        strong_topics = [
            {"topic": m["topic"], "average_score": float(m["average_score"]), "attempts": int(m["attempts"])}
            for m in mastery
            if m.get("status") == "strong" or float(m.get("average_score", 0)) >= 82.0
        ]

        attempts = self.storage.list_quiz_attempts(user_id, access_token=access_token)
        latest_attempt_id = attempts[0]["id"] if attempts else None
        prev_schedule = self.storage.get_latest_schedule(user_id, access_token=access_token)
        next_version = (int(prev_schedule.get("version", 1)) + 1) if prev_schedule else 1

        days_meta = _build_week_days_meta()
        sys_p, usr_p = schedule_prompts(
            materials_summary=materials_summary,
            weak_topics=weak_topics,
            strong_topics=strong_topics,
            daily_minutes=budget,
            exam_date=validated_exam,
            days_meta=days_meta,
        )
        raw, provider, _, llm_err = self.rag.generate_json(sys_p, usr_p)

        validated: tuple[str, str, list[dict[str, Any]]] | None = None
        if raw is not None:
            try:
                validated = validate_schedule_payload(raw, days_meta=days_meta)
            except ValueError:
                validated = None

        if validated is None:
            provider = "extractive"
            fallback_raw = build_adaptive_fallback_schedule(
                materials_summary=materials_summary,
                weak_topics=weak_topics,
                strong_topics=strong_topics,
                daily_minutes=budget,
                exam_date=validated_exam,
                days_meta=days_meta,
            )
            validated = validate_schedule_payload(fallback_raw, days_meta=days_meta)

        title, rationale, days = validated
        focus_topics = [w["topic"] for w in weak_topics[:5]] or [
            tag for m in materials_summary for tag in (m.get("topic_tags") or [])[:1]
        ][:5]

        saved = self.storage.create_schedule(
            user_id,
            {
                "title": title,
                "exam_date": validated_exam,
                "daily_minutes": budget,
                "focus_topics": focus_topics,
                "weak_topics_snapshot": [w["topic"] for w in weak_topics],
                "rationale": rationale,
                "days": days,
                "version": next_version,
                "needs_adaptation": False,
                "adapted_from_attempt_id": latest_attempt_id,
                "llm_provider": provider,
            },
            access_token=access_token,
        )
        enriched = self._attach_progress_stats(saved)
        if llm_err and provider == "extractive":
            enriched["fallback_notice"] = "AI provider unavailable; generated an adaptive schedule using your local weak-topic analytics."
        return enriched

    def toggle_task(
        self,
        user_id: str,
        schedule_id: str,
        task_id: str,
        completed: bool,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        schedule = self.storage.get_latest_schedule(user_id, access_token=access_token)
        if not schedule or schedule["id"] != schedule_id:
            return None
        days = schedule.get("days") or []
        found = False
        for day in days:
            for task in day.get("tasks") or []:
                if task.get("id") == task_id:
                    task["completed"] = bool(completed)
                    found = True
                    break
            if found:
                break
        if not found:
            return None
        updated = self.storage.update_schedule(
            user_id,
            schedule_id,
            {"days": days},
            access_token=access_token,
        )
        return self._attach_progress_stats(updated) if updated else None
