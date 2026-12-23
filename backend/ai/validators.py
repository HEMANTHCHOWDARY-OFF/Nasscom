"""Strict schema validation and normalization for AI-generated study artifacts."""

from __future__ import annotations

from typing import Any

VALID_DIFFICULTIES = {"easy", "medium", "hard"}
VALID_QUESTION_TYPES = {"mcq", "true_false", "short_answer"}
VALID_ACTIVITY_TYPES = {"revision", "flashcards", "quiz", "summary"}
VALID_PRIORITIES = {"high", "medium", "low"}


def _clean_str(value: Any, fallback: str = "", max_len: int = 2000) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    if not text:
        return fallback
    return text[:max_len]


def _clean_str_list(value: Any, max_items: int = 12, max_len: int = 600) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = _clean_str(item, max_len=max_len)
        if text:
            out.append(text)
        if len(out) >= max_items:
            break
    return out


def validate_summary_payload(raw: dict[str, Any], default_title: str = "Study Summary") -> dict[str, Any]:
    title = _clean_str(raw.get("title"), default_title, max_len=160)
    overview = _clean_str(raw.get("overview"), "", max_len=2400)

    key_concepts: list[dict[str, str]] = []
    for item in raw.get("key_concepts") or []:
        if isinstance(item, dict):
            name = _clean_str(item.get("name"), max_len=120)
            explanation = _clean_str(item.get("explanation"), max_len=800)
            source = _clean_str(item.get("source"), "", max_len=40)
            if name and explanation:
                key_concepts.append({"name": name, "explanation": explanation, "source": source})
        elif isinstance(item, str) and item.strip():
            key_concepts.append({"name": item.strip()[:80], "explanation": item.strip(), "source": ""})

    definitions: list[dict[str, str]] = []
    for item in raw.get("definitions") or []:
        if isinstance(item, dict):
            term = _clean_str(item.get("term"), max_len=100)
            definition = _clean_str(item.get("definition"), max_len=600)
            if term and definition:
                definitions.append({"term": term, "definition": definition})

    principles = _clean_str_list(raw.get("fundamental_principles"), max_items=10, max_len=500)
    revision_points = _clean_str_list(raw.get("revision_points"), max_items=12, max_len=400)

    if not overview and not key_concepts and not revision_points:
        raise ValueError("Summary payload missing required overview/content fields.")

    return {
        "title": title,
        "overview": overview or f"Structured study notes covering {title}.",
        "key_concepts": key_concepts[:8],
        "definitions": definitions[:10],
        "fundamental_principles": principles,
        "revision_points": revision_points,
    }


def validate_flashcards_payload(
    raw: dict[str, Any],
    default_deck_title: str = "Flashcard Deck",
    default_difficulty: str = "medium",
) -> tuple[str, list[dict[str, str]]]:
    deck_title = _clean_str(raw.get("deck_title"), default_deck_title, max_len=140)
    cards_raw = raw.get("cards") or []
    if not isinstance(cards_raw, list):
        raise ValueError("Flashcards payload 'cards' must be a list.")

    fallback_diff = default_difficulty if default_difficulty in VALID_DIFFICULTIES else "medium"
    cards: list[dict[str, str]] = []
    for item in cards_raw:
        if not isinstance(item, dict):
            continue
        question = _clean_str(item.get("question"), max_len=500)
        answer = _clean_str(item.get("answer"), max_len=1000)
        if not question or not answer:
            continue
        diff = _clean_str(item.get("difficulty"), fallback_diff).lower()
        if diff not in VALID_DIFFICULTIES:
            diff = fallback_diff
        topic = _clean_str(item.get("topic"), "General", max_len=60)
        hint = _clean_str(item.get("hint"), "", max_len=240)
        cards.append(
            {
                "topic": topic,
                "difficulty": diff,
                "question": question,
                "answer": answer,
                "hint": hint,
            }
        )

    if not cards:
        raise ValueError("No valid flashcards were produced.")
    return deck_title, cards


def validate_quiz_payload(
    raw: dict[str, Any],
    default_title: str = "Practice Quiz",
    allowed_types: list[str] | None = None,
    default_difficulty: str = "medium",
) -> tuple[str, list[dict[str, Any]]]:
    title = _clean_str(raw.get("title"), default_title, max_len=150)
    items = raw.get("questions") or []
    if not isinstance(items, list):
        raise ValueError("Quiz payload 'questions' must be a list.")

    allowed = set(allowed_types or VALID_QUESTION_TYPES) & VALID_QUESTION_TYPES
    if not allowed:
        allowed = set(VALID_QUESTION_TYPES)
    fallback_diff = default_difficulty if default_difficulty in VALID_DIFFICULTIES else "medium"

    questions: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        q_type = _clean_str(item.get("type"), "mcq").lower().replace("-", "_").replace(" ", "_")
        if q_type in {"tf", "truefalse", "boolean"}:
            q_type = "true_false"
        elif q_type in {"short", "saq", "shortanswer"}:
            q_type = "short_answer"
        if q_type not in VALID_QUESTION_TYPES:
            continue
        if q_type not in allowed and len(allowed) == 1:
            q_type = next(iter(allowed))

        stem = _clean_str(item.get("question"), max_len=600)
        correct = _clean_str(item.get("correct_answer"), max_len=600)
        explanation = _clean_str(item.get("explanation"), "Review the referenced study excerpt.", max_len=700)
        topic = _clean_str(item.get("topic"), "General", max_len=60)
        diff = _clean_str(item.get("difficulty"), fallback_diff).lower()
        if diff not in VALID_DIFFICULTIES:
            diff = fallback_diff

        if not stem or not correct:
            continue

        options: list[str] = []
        key_points = _clean_str_list(item.get("key_points"), max_items=6, max_len=160)

        if q_type == "mcq":
            raw_opts = _clean_str_list(item.get("options"), max_items=6, max_len=280)
            dedup: list[str] = []
            seen: set[str] = set()
            for opt in raw_opts:
                key = opt.lower()
                if key not in seen:
                    seen.add(key)
                    dedup.append(opt)
            if len(dedup) < 4:
                continue
            options = dedup[:4]
            # Ensure correct_answer matches one option exactly
            matched = next((o for o in options if o.lower() == correct.lower()), None)
            if not matched:
                options[-1] = correct
                matched = correct
            correct = matched

        elif q_type == "true_false":
            options = ["True", "False"]
            norm = correct.lower()
            if norm.startswith("t"):
                correct = "True"
            elif norm.startswith("f"):
                correct = "False"
            else:
                continue

        else:  # short_answer
            options = []
            if not key_points:
                key_points = [tok for tok in correct.split() if len(tok) > 5][:4]

        questions.append(
            {
                "id": f"q{len(questions) + 1}",
                "type": q_type,
                "topic": topic,
                "difficulty": diff,
                "question": stem,
                "options": options,
                "correct_answer": correct,
                "explanation": explanation,
                "key_points": key_points,
                "points": 2 if q_type == "short_answer" else 1,
            }
        )

    if not questions:
        raise ValueError("No valid quiz questions were generated.")
    return title, questions


def validate_short_answer_grade(raw: dict[str, Any]) -> dict[str, Any]:
    try:
        ratio = float(raw.get("score_ratio", 0.0))
    except (TypeError, ValueError):
        ratio = 0.0
    ratio = max(0.0, min(1.0, round(ratio, 2)))
    is_correct = bool(raw.get("is_correct")) if "is_correct" in raw else ratio >= 0.7
    if ratio >= 0.7:
        is_correct = True
    elif ratio < 0.5:
        is_correct = False

    return {
        "score_ratio": ratio,
        "is_correct": is_correct,
        "feedback": _clean_str(raw.get("feedback"), "Evaluated against the reference answer.", max_len=500),
        "key_points_covered": _clean_str_list(raw.get("key_points_covered"), max_items=6, max_len=160),
        "missing_points": _clean_str_list(raw.get("missing_points"), max_items=6, max_len=160),
    }


def validate_schedule_payload(
    raw: dict[str, Any],
    days_meta: list[dict[str, Any]],
    default_title: str = "7-Day Adaptive Study Plan",
) -> tuple[str, str, list[dict[str, Any]]]:
    title = _clean_str(raw.get("title"), default_title, max_len=150)
    rationale = _clean_str(
        raw.get("rationale"),
        "Prioritises weaker topics early in the week with spaced revision and active recall.",
        max_len=800,
    )
    raw_days = raw.get("days") or []
    if not isinstance(raw_days, list) or len(raw_days) == 0:
        raise ValueError("Schedule payload missing 'days' list.")

    days: list[dict[str, Any]] = []
    for idx, meta in enumerate(days_meta):
        source_day = raw_days[idx] if idx < len(raw_days) and isinstance(raw_days[idx], dict) else {}
        theme = _clean_str(source_day.get("theme"), f"Day {idx + 1} Focus", max_len=100)
        tasks_raw = source_day.get("tasks") or []
        tasks: list[dict[str, Any]] = []
        if isinstance(tasks_raw, list):
            for t_idx, task in enumerate(tasks_raw[:5], start=1):
                if not isinstance(task, dict):
                    continue
                t_title = _clean_str(task.get("title"), max_len=140)
                if not t_title:
                    continue
                a_type = _clean_str(task.get("activity_type"), "revision").lower()
                if a_type not in VALID_ACTIVITY_TYPES:
                    a_type = "revision"
                prio = _clean_str(task.get("priority"), "medium").lower()
                if prio not in VALID_PRIORITIES:
                    prio = "medium"
                try:
                    dur = max(10, min(180, int(task.get("duration_minutes", 30))))
                except (TypeError, ValueError):
                    dur = 30
                tasks.append(
                    {
                        "id": f"d{idx + 1}_t{t_idx}",
                        "title": t_title,
                        "activity_type": a_type,
                        "topic": _clean_str(task.get("topic"), "General", max_len=60),
                        "duration_minutes": dur,
                        "priority": prio,
                        "instructions": _clean_str(task.get("instructions"), "", max_len=400),
                        "material_id": _clean_str(task.get("material_id"), "", max_len=80),
                        "completed": False,
                    }
                )
        total_minutes = sum(t["duration_minutes"] for t in tasks)
        days.append(
            {
                "day_number": meta["day_number"],
                "date": meta["date"],
                "date_label": meta["date_label"],
                "theme": theme,
                "total_minutes": total_minutes,
                "tasks": tasks,
            }
        )

    return title, rationale, days
