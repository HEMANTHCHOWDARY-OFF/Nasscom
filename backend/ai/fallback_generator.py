"""Deterministic, grounded extractive fallback used only when no LLM API key is configured.

Keeps every RAG workflow (summaries, flashcards, quizzes, short-answer grading, adaptive
7-day schedules) genuinely functional on the student's uploaded materials while transparently
flagging provider='extractive' in API responses and UI badges.
"""

from __future__ import annotations

import math
import random
import re
from collections import Counter
from typing import Any

from backend.documents.cleaner import STOPWORDS

_SENT_RE = re.compile(r"(?<=[.!?])\s+")
_DEF_RE = re.compile(
    r"^([A-Z][A-Za-z0-9\s/-]{2,42}?)\s+(?:is|are|refers to|means|represents|describes)\s+(.{20,240}?)\.$"
)
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#-]{2,}")


def _extract_sentences(chunks: list[dict], max_sentences: int = 40) -> list[tuple[str, str, int]]:
    results: list[tuple[str, str, int]] = []
    seen: set[str] = set()
    for idx, ch in enumerate(chunks, start=1):
        heading = ch.get("heading") or "General"
        body = re.sub(r"\s+", " ", (ch.get("content") or "")).strip()
        for sent in _SENT_RE.split(body):
            s = sent.strip(" -•*\t")
            if len(s) < 42 or len(s) > 320:
                continue
            key = s.lower()[:80]
            if key in seen:
                continue
            seen.add(key)
            results.append((s, heading, idx))
            if len(results) >= max_sentences:
                return results
    return results


def _key_terms(text: str, limit: int = 12) -> list[str]:
    words = [w for w in _WORD_RE.findall(text) if w.lower() not in STOPWORDS and len(w) >= 4]
    counts = Counter(w.lower() for w in words)
    terms: list[str] = []
    for word, _ in counts.most_common(limit * 2):
        label = word.upper() if len(word) <= 4 and word.upper() in text else word.capitalize()
        if label not in terms:
            terms.append(label)
        if len(terms) >= limit:
            break
    return terms


def _pick_topic(heading: str, sentence: str, fallback: str = "Core Concept") -> str:
    h = (heading or "").strip()
    if h and h.lower() not in {"overview", "general", "section"} and not re.fullmatch(r"page\s+\d+", h.lower()):
        return h[:40]
    terms = _key_terms(sentence, limit=2)
    return terms[0] if terms else fallback


def build_extractive_summary(chunks: list[dict], topic_focus: str = "") -> dict[str, Any]:
    sentences = _extract_sentences(chunks, max_sentences=36)
    combined = " ".join(s for s, _, _ in sentences)
    title_hint = topic_focus.strip() or (chunks[0].get("material_title") if chunks else "Study Notes")

    overview_parts = [s for s, _, _ in sentences[:3]]
    overview = " ".join(overview_parts) if overview_parts else "Concise extractive overview of the selected study material."

    definitions: list[dict[str, str]] = []
    for sent, _, _ in sentences:
        match = _DEF_RE.match(sent)
        if match:
            term = match.group(1).strip()
            if len(term.split()) <= 5:
                definitions.append({"term": term, "definition": sent})
        if len(definitions) >= 6:
            break

    if not definitions:
        for term in _key_terms(combined, limit=5):
            matching = next((s for s, _, _ in sentences if term.lower() in s.lower()), None)
            if matching:
                definitions.append({"term": term, "definition": matching})

    key_concepts: list[dict[str, str]] = []
    for idx, (sent, heading, src_num) in enumerate(sentences[:6]):
        name = _pick_topic(heading, sent, fallback=f"Concept {idx + 1}")
        key_concepts.append({"name": name, "explanation": sent, "source": f"Source {src_num}"})

    principles = [
        s for s, _, _ in sentences
        if any(k in s.lower() for k in ("always", "must", "principle", "law", "rule", "because", "therefore", "ensures", "requires"))
    ][:5]
    if len(principles) < 3:
        for s, _, _ in sentences[6:10]:
            if s not in principles:
                principles.append(s)

    revision_points = [s for s, _, _ in sentences[-6:]] if len(sentences) > 6 else [s for s, _, _ in sentences]

    return {
        "title": f"{title_hint} — Revision Notes",
        "overview": overview,
        "key_concepts": key_concepts[:6],
        "definitions": definitions[:6],
        "fundamental_principles": principles[:5],
        "revision_points": revision_points[:7],
    }


def build_extractive_flashcards(
    chunks: list[dict],
    count: int = 8,
    difficulty: str = "medium",
    topic_focus: str = "",
) -> dict[str, Any]:
    sentences = _extract_sentences(chunks, max_sentences=36)
    title_hint = topic_focus.strip() or (chunks[0].get("material_title") if chunks else "Study Deck")
    diffs = ["easy", "medium", "hard"] if difficulty == "mixed" else [difficulty]

    cards: list[dict[str, str]] = []
    used_questions: set[str] = set()

    for idx, (sent, heading, _) in enumerate(sentences):
        if len(cards) >= count:
            break
        diff = diffs[idx % len(diffs)]
        topic = _pick_topic(heading, sent, fallback=title_hint[:24])
        def_match = _DEF_RE.match(sent)

        if def_match:
            term = def_match.group(1).strip()
            question = f"What is {term}, and how is it defined in your notes?"
            hint = f"Starts with '{def_match.group(2).split()[0]}...'"
        else:
            terms = _key_terms(sent, limit=2)
            focus = terms[0] if terms else topic
            if diff == "easy":
                question = f"Briefly explain the core idea of {focus}."
            elif diff == "hard":
                question = f"How does {focus} operate within {topic}, and why does it matter?"
            else:
                question = f"What key fact about {focus} is highlighted under {topic}?"
            hint = f"Related topic: {topic}"

        if question.lower() in used_questions:
            continue
        used_questions.add(question.lower())
        cards.append(
            {
                "topic": topic,
                "difficulty": diff,
                "question": question,
                "answer": sent,
                "hint": hint,
            }
        )

    return {"deck_title": f"{title_hint} Flashcards", "cards": cards}


def build_extractive_quiz(
    chunks: list[dict],
    question_count: int = 6,
    question_types: list[str] | None = None,
    difficulty: str = "medium",
    topic_focus: str = "",
) -> dict[str, Any]:
    types = [t for t in (question_types or ["mcq", "true_false", "short_answer"]) if t in {"mcq", "true_false", "short_answer"}]
    if not types:
        types = ["mcq"]
    sentences = _extract_sentences(chunks, max_sentences=40)
    combined = " ".join(s for s, _, _ in sentences)
    vocab_pool = _key_terms(combined, limit=24) or ["Entropy", "Gradient", "Latency", "Topology"]
    title_hint = topic_focus.strip() or (chunks[0].get("material_title") if chunks else "Study Material")
    diffs = ["easy", "medium", "hard"] if difficulty == "mixed" else [difficulty]

    rng = random.Random(42 + len(sentences) + question_count)
    questions: list[dict[str, Any]] = []

    for i in range(question_count):
        if not sentences:
            break
        sent, heading, src_num = sentences[i % len(sentences)]
        q_type = types[i % len(types)]
        diff = diffs[i % len(diffs)]
        topic = _pick_topic(heading, sent, fallback=title_hint[:28])

        sent_terms = [t for t in _key_terms(sent, limit=4) if t.lower() in sent.lower()]
        target_term = sent_terms[0] if sent_terms else vocab_pool[i % len(vocab_pool)]

        if q_type == "mcq":
            masked = re.sub(re.escape(target_term), "________", sent, count=1, flags=re.IGNORECASE)
            if masked == sent:
                masked = f"Which concept best matches this excerpt: \"{sent[:180]}\""
            else:
                masked = f"Fill in the blank based on your study notes: {masked}"
            distractors = [w for w in vocab_pool if w.lower() != target_term.lower()]
            rng.shuffle(distractors)
            options = [target_term] + distractors[:3]
            while len(options) < 4:
                options.append(f"Alternative {len(options)}")
            rng.shuffle(options)
            questions.append(
                {
                    "type": "mcq",
                    "topic": topic,
                    "difficulty": diff,
                    "question": masked,
                    "options": options,
                    "correct_answer": target_term,
                    "explanation": f"From Source {src_num}: {sent}",
                    "key_points": [target_term],
                }
            )
        elif q_type == "true_false":
            make_false = (i % 2 == 1) and len(vocab_pool) > 1
            if make_false:
                wrong = next((w for w in vocab_pool if w.lower() != target_term.lower() and w.lower() not in sent.lower()), "Unrelated Concept")
                statement = re.sub(re.escape(target_term), wrong, sent, count=1, flags=re.IGNORECASE)
                if statement == sent:
                    statement = f"Your notes state that {target_term} has no relationship with {topic}."
                correct_ans = "False"
                expl = f"False — the material actually states (Source {src_num}): {sent}"
            else:
                statement = sent
                correct_ans = "True"
                expl = f"True — directly stated in Source {src_num}."
            questions.append(
                {
                    "type": "true_false",
                    "topic": topic,
                    "difficulty": diff,
                    "question": f"True or False: {statement}",
                    "options": ["True", "False"],
                    "correct_answer": correct_ans,
                    "explanation": expl,
                    "key_points": [target_term],
                }
            )
        else:
            key_pts = _key_terms(sent, limit=4) or [topic]
            questions.append(
                {
                    "type": "short_answer",
                    "topic": topic,
                    "difficulty": diff,
                    "question": f"In your own words, explain the role of {target_term} in the context of {topic}.",
                    "options": [],
                    "correct_answer": sent,
                    "explanation": f"A strong answer covers {', '.join(key_pts[:3])}. Reference (Source {src_num}): {sent}",
                    "key_points": key_pts[:4],
                }
            )

    return {"title": f"{title_hint} — Practice Quiz", "questions": questions}


def grade_short_answer_heuristic(
    student_answer: str,
    model_answer: str,
    key_points: list[str],
) -> dict[str, Any]:
    """Rubric-based lexical overlap grader used when no LLM grading key is available."""
    student_clean = (student_answer or "").strip()
    if not student_clean:
        return {
            "score_ratio": 0.0,
            "is_correct": False,
            "feedback": "No answer was submitted for this question.",
            "key_points_covered": [],
            "missing_points": key_points[:4],
        }

    student_lower = student_clean.lower()
    student_tokens = {w.lower() for w in _WORD_RE.findall(student_lower) if w.lower() not in STOPWORDS}
    model_tokens = {w.lower() for w in _WORD_RE.findall(model_answer.lower()) if w.lower() not in STOPWORDS}

    covered: list[str] = []
    missing: list[str] = []
    for kp in key_points:
        kp_tokens = {w.lower() for w in _WORD_RE.findall(kp.lower()) if w.lower() not in STOPWORDS}
        if kp.lower() in student_lower or (kp_tokens and len(kp_tokens & student_tokens) >= max(1, math.ceil(len(kp_tokens) * 0.5))):
            covered.append(kp)
        else:
            missing.append(kp)

    kp_score = (len(covered) / len(key_points)) if key_points else 0.0
    token_overlap = (len(student_tokens & model_tokens) / max(1, min(len(model_tokens), 12))) if model_tokens else 0.0
    # Blend rubric hits and conceptual overlap
    ratio = round(min(1.0, 0.62 * kp_score + 0.38 * token_overlap), 2)
    is_correct = ratio >= 0.7

    if is_correct:
        feedback = "Strong response covering the core concepts from your study material."
    elif ratio >= 0.4:
        feedback = f"Partially correct. Add more detail on: {', '.join(missing[:3]) or 'the key mechanism'}."
    else:
        feedback = f"Needs review. Revisit the model answer focusing on: {', '.join(missing[:3]) or 'core definitions'}."

    return {
        "score_ratio": ratio,
        "is_correct": is_correct,
        "feedback": feedback,
        "key_points_covered": covered[:5],
        "missing_points": missing[:5],
    }


def build_adaptive_fallback_schedule(
    materials_summary: list[dict],
    weak_topics: list[dict],
    strong_topics: list[dict],
    daily_minutes: int,
    exam_date: str | None,
    days_meta: list[dict],
) -> dict[str, Any]:
    """Deterministic adaptive 7-day planner prioritizing weak topics and spaced repetition."""
    weak_names = [w["topic"] for w in weak_topics]
    mat_topics: list[tuple[str, str]] = []
    for mat in materials_summary:
        for tag in (mat.get("topic_tags") or [mat.get("title", "General")])[:3]:
            mat_topics.append((tag, mat.get("id", "")))

    topic_pool: list[tuple[str, str, str]] = []
    for w in weak_topics:
        mat_id = next((mid for t, mid in mat_topics if t.lower() in w["topic"].lower() or w["topic"].lower() in t.lower()), materials_summary[0]["id"] if materials_summary else "")
        topic_pool.append((w["topic"], mat_id, "high"))
    for tag, mid in mat_topics:
        if tag.lower() not in {t[0].lower() for t in topic_pool}:
            topic_pool.append((tag, mid, "medium"))
    for s in strong_topics:
        if s["topic"].lower() not in {t[0].lower() for t in topic_pool}:
            topic_pool.append((s["topic"], materials_summary[0]["id"] if materials_summary else "", "low"))

    if not topic_pool:
        topic_pool = [("Upload Study Material", "", "high"), ("Review Core Concepts", "", "medium")]

    activities_by_day = [
        [("summary", 0.35), ("flashcards", 0.35), ("quiz", 0.30)],
        [("revision", 0.40), ("flashcards", 0.30), ("quiz", 0.30)],
        [("revision", 0.35), ("summary", 0.30), ("quiz", 0.35)],
        [("flashcards", 0.40), ("revision", 0.30), ("quiz", 0.30)],
        [("summary", 0.30), ("quiz", 0.40), ("flashcards", 0.30)],
        [("revision", 0.35), ("quiz", 0.45), ("flashcards", 0.20)],
        [("quiz", 0.50), ("flashcards", 0.25), ("revision", 0.25)],
    ]

    verb_map = {
        "summary": "Review structured summary notes for",
        "flashcards": "Active recall flashcard drill on",
        "quiz": "Timed practice quiz covering",
        "revision": "Deep-dive concept revision on",
    }

    days: list[dict[str, Any]] = []
    for idx, meta in enumerate(days_meta):
        pattern = activities_by_day[idx % len(activities_by_day)]
        tasks: list[dict[str, Any]] = []
        for t_i, (a_type, ratio) in enumerate(pattern):
            # Weight weak topics heavily across days 1, 2, 4, 6
            if weak_names and t_i == 0:
                pick = topic_pool[idx % len(weak_names)]
            else:
                pick = topic_pool[(idx * 2 + t_i) % len(topic_pool)]
            topic, mat_id, prio = pick
            if idx == 6 and a_type == "quiz":
                prio = "high"
                title = f"Day 7 synthesis quiz: {topic}"
            else:
                title = f"{verb_map[a_type]} {topic}"
            dur = max(15, int(round(daily_minutes * ratio / 5) * 5))
            tasks.append(
                {
                    "title": title,
                    "activity_type": a_type,
                    "topic": topic,
                    "duration_minutes": dur,
                    "priority": prio,
                    "instructions": (
                        f"Focus on {topic} using your uploaded notes. "
                        + ("Re-attempt missed questions and explain concepts aloud." if prio == "high" else "Consolidate recall with spaced repetition.")
                    ),
                    "material_id": mat_id,
                }
            )
        theme = (
            f"Priority Repair: {weak_names[idx % len(weak_names)]}"
            if weak_names and idx in {0, 1, 3}
            else ("Final Mock Check & Consolidation" if idx == 6 else f"Core Mastery: {tasks[0]['topic']}")
        )
        days.append(
            {
                "day_number": meta["day_number"],
                "date": meta["date"],
                "date_label": meta["date_label"],
                "theme": theme,
                "tasks": tasks,
            }
        )

    rationale = (
        f"Front-loads {len(weak_names)} weak topic(s) ({', '.join(weak_names[:3])}) with active recall, "
        f"flashcard drills, and targeted quizzes within {daily_minutes} min/day"
        + (f" leading up to your exam on {exam_date}." if exam_date else ".")
        if weak_names
        else f"Balances revision notes, flashcards, and spaced quizzes across your uploaded materials at {daily_minutes} min/day"
        + (f" targeting your exam on {exam_date}." if exam_date else ".")
    )

    return {
        "title": "7-Day Adaptive Study Plan",
        "rationale": rationale,
        "days": days,
    }
