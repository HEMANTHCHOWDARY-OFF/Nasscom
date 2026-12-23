"""Aggregated learning analytics, KPIs, and Chart.js dataset builder."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from backend.services.schedule_service import ScheduleService
from backend.storage.base import BaseStorage


def _parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _compute_streak(activity_dates: set[date]) -> int:
    if not activity_dates:
        return 0
    today = date.today()
    anchor = today if today in activity_dates else (today - timedelta(days=1))
    if anchor not in activity_dates:
        return 0
    streak = 0
    cursor = anchor
    while cursor in activity_dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


class AnalyticsService:
    """Combines data from all four modules into coherent progress analytics and Chart.js payloads."""

    def __init__(self, storage: BaseStorage, schedule_service: ScheduleService) -> None:
        self.storage = storage
        self.schedule_service = schedule_service

    def get_dashboard_analytics(
        self,
        user_id: str,
        access_token: str | None = None,
        material_id: str | None = None,
    ) -> dict[str, Any]:
        materials = self.storage.list_materials(user_id, access_token=access_token)
        summaries = self.storage.list_summaries(user_id, access_token=access_token)
        flashcards = self.storage.list_flashcards(user_id, access_token=access_token)
        quizzes = self.storage.list_quizzes(user_id, access_token=access_token)
        attempts = self.storage.list_quiz_attempts(user_id, access_token=access_token)
        mastery = self.storage.list_topic_mastery(user_id, access_token=access_token)
        schedule = self.schedule_service.get_current_schedule(user_id, access_token=access_token)

        if material_id:
            materials = [m for m in materials if m.get("id") == material_id]
            summaries = [s for s in summaries if material_id in (s.get("material_ids") or [])]
            flashcards = [
                c for c in flashcards
                if c.get("material_id") == material_id or material_id in (c.get("material_ids") or [])
            ]
            quizzes = [q for q in quizzes if material_id in (q.get("material_ids") or [])]
            allowed_qids = {q["id"] for q in quizzes}
            attempts = [a for a in attempts if a.get("quiz_id") in allowed_qids]

            # Recompute topic mastery strictly from attempts linked to this material
            scoped_topics: dict[str, dict[str, float]] = defaultdict(lambda: {"earned": 0.0, "total": 0.0, "attempts": 0.0})
            for a in attempts:
                for tb in a.get("topic_breakdown") or []:
                    t_name = tb.get("topic", "General")
                    scoped_topics[t_name]["earned"] += float(tb.get("earned_points", 0))
                    scoped_topics[t_name]["total"] += float(tb.get("total_points", 0))
                    scoped_topics[t_name]["attempts"] += 1
            mastery = []
            for t_name, vals in scoped_topics.items():
                avg = round((vals["earned"] / vals["total"]) * 100.0, 2) if vals["total"] > 0 else 0.0
                status = "weak" if avg < 65.0 else ("strong" if avg >= 82.0 else "developing")
                mastery.append(
                    {
                        "topic": t_name,
                        "attempts": int(vals["attempts"]),
                        "average_score": avg,
                        "status": status,
                    }
                )
            mastery.sort(key=lambda m: (m["average_score"], -m["attempts"]))

        quiz_title_map = {q["id"]: q.get("title", "Practice Quiz") for q in quizzes}
        total_chunks = sum(int(m.get("chunk_count", 0)) for m in materials)
        mastered_cards = sum(1 for c in flashcards if c.get("mastery_status") == "mastered")
        review_cards = sum(1 for c in flashcards if c.get("mastery_status") == "review")

        avg_score = (
            round(sum(float(a.get("score_percent", 0)) for a in attempts) / len(attempts), 1)
            if attempts
            else 0.0
        )

        # Chronological score trend for Chart.js
        chronological = list(reversed(attempts[:14]))
        score_trend = []
        for idx, a in enumerate(chronological, start=1):
            d = _parse_iso_date(a.get("completed_at"))
            label = d.strftime("%b %d") if d else f"#{idx}"
            score_trend.append(
                {
                    "label": label,
                    "score_percent": round(float(a.get("score_percent", 0)), 1),
                    "quiz_title": quiz_title_map.get(a.get("quiz_id", ""), "Practice Quiz"),
                    "completed_at": a.get("completed_at"),
                }
            )

        # Question format accuracy
        type_totals: dict[str, dict[str, float]] = defaultdict(lambda: {"earned": 0.0, "total": 0.0, "count": 0.0})
        activity_dates: set[date] = set()
        daily_quiz_counts: dict[date, int] = defaultdict(int)

        for m in materials:
            d = _parse_iso_date(m.get("created_at"))
            if d:
                activity_dates.add(d)

        for a in attempts:
            d = _parse_iso_date(a.get("completed_at"))
            if d:
                activity_dates.add(d)
                daily_quiz_counts[d] += 1
            for resp in a.get("responses") or []:
                qt = resp.get("type", "mcq")
                type_totals[qt]["earned"] += float(resp.get("earned_points", 0))
                type_totals[qt]["total"] += float(resp.get("max_points", 1))
                type_totals[qt]["count"] += 1

        label_map = {"mcq": "MCQ", "true_false": "True / False", "short_answer": "Short Answer"}
        question_type_breakdown = []
        for qt in ("mcq", "true_false", "short_answer"):
            entry = type_totals.get(qt)
            if entry and entry["total"] > 0:
                acc = round((entry["earned"] / entry["total"]) * 100.0, 1)
                question_type_breakdown.append(
                    {"type": qt, "label": label_map[qt], "accuracy": acc, "count": int(entry["count"])}
                )
            else:
                question_type_breakdown.append({"type": qt, "label": label_map[qt], "accuracy": 0.0, "count": 0})

        # Weekly 7-day activity histogram
        today = date.today()
        weekly_activity = []
        for offset in range(6, -1, -1):
            day = today - timedelta(days=offset)
            scheduled_done = 0
            if schedule:
                for sd in schedule.get("days") or []:
                    if sd.get("date") == day.isoformat():
                        scheduled_done = sum(1 for t in sd.get("tasks") or [] if t.get("completed"))
                        if scheduled_done > 0:
                            activity_dates.add(day)
            weekly_activity.append(
                {
                    "label": day.strftime("%a"),
                    "date": day.isoformat(),
                    "quizzes": daily_quiz_counts.get(day, 0),
                    "tasks_done": scheduled_done,
                }
            )

        weak_topics = [m for m in mastery if m.get("status") == "weak"]
        strong_topics = [m for m in mastery if m.get("status") == "strong"]

        # Recent attempts enriched with quiz title
        recent_attempts = []
        for a in attempts[:10]:
            item = dict(a)
            item["quiz_title"] = quiz_title_map.get(a.get("quiz_id", ""), "Practice Quiz")
            recent_attempts.append(item)

        # Next recommended task & cross-module recommendations
        next_task = None
        if schedule:
            for sd in schedule.get("days") or []:
                for t in sd.get("tasks") or []:
                    if not t.get("completed"):
                        next_task = dict(t)
                        next_task["date_label"] = sd.get("date_label", "")
                        break
                if next_task:
                    break

        recommendations = []
        if not materials:
            recommendations.append(
                {"label": "Upload your first PDF, DOCX, TXT, or pasted notes to get started.", "href": "/materials", "action": "Add Material"}
            )
        elif weak_topics:
            top_weak = weak_topics[0]["topic"]
            recommendations.append(
                {"label": f"Priority weak topic: {top_weak} ({weak_topics[0]['average_score']:.0f}% avg). Generate targeted flashcards or a revision summary.", "href": f"/studio?topic={top_weak}", "action": "Revise Topic"}
            )
            recommendations.append(
                {"label": f"Retake a focused practice quiz on {top_weak} to lift your mastery above 65%.", "href": f"/quizzes?topic={top_weak}", "action": "Start Quiz"}
            )
        if schedule and schedule.get("needs_adaptation"):
            recommendations.append(
                {"label": "New quiz results are ready — re-adapt your 7-day study schedule.", "href": "/schedule", "action": "Adapt Plan"}
            )
        elif materials and not schedule:
            recommendations.append(
                {"label": "Build your personalised 7-day study schedule with an optional exam date.", "href": "/schedule", "action": "Build Schedule"}
            )

        return {
            "kpis": {
                "material_count": len(materials),
                "chunk_count": total_chunks,
                "summary_count": len(summaries),
                "flashcard_count": len(flashcards),
                "flashcards_mastered": mastered_cards,
                "flashcards_review": review_cards,
                "quiz_count": len(quizzes),
                "quiz_attempts_count": len(attempts),
                "average_score": avg_score,
                "weak_topic_count": len(weak_topics),
                "strong_topic_count": len(strong_topics),
                "study_streak_days": _compute_streak(activity_dates),
                "schedule_completion_percent": schedule["stats"]["completion_percent"] if schedule else 0.0,
                "needs_schedule_adaptation": bool(schedule and schedule.get("needs_adaptation")),
                "days_until_exam": schedule["stats"]["days_until_exam"] if schedule else None,
            },
            "charts": {
                "score_trend": score_trend,
                "topic_mastery": mastery[:12],
                "question_type_breakdown": question_type_breakdown,
                "weekly_activity": weekly_activity,
                "flashcard_status": {
                    "new": max(0, len(flashcards) - mastered_cards - review_cards),
                    "review": review_cards,
                    "mastered": mastered_cards,
                },
            },
            "weak_topics": weak_topics[:6],
            "strong_topics": strong_topics[:6],
            "recent_attempts": recent_attempts,
            "recent_materials": materials[:4],
            "next_task": next_task,
            "recommendations": recommendations[:4],
        }
