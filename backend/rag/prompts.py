"""Context-aware, citation-grounded prompt templates for all AI study workflows."""

from __future__ import annotations

import json


def format_context_block(chunks: list[dict], max_chars: int = 14000) -> str:
    """Format retrieved chunks as numbered sources for grounded RAG prompts."""
    blocks: list[str] = []
    total = 0
    for idx, chunk in enumerate(chunks, start=1):
        title = chunk.get("material_title", "Study Material")
        heading = chunk.get("heading", "Section")
        chunk_idx = chunk.get("chunk_index", 0) + 1
        body = (chunk.get("content") or "").strip()
        piece = f"[Source {idx} | {title} — {heading} (chunk #{chunk_idx})]\n{body}"
        if total + len(piece) > max_chars and blocks:
            break
        blocks.append(piece)
        total += len(piece)
    return "\n\n---\n\n".join(blocks)


def summary_prompts(chunks: list[dict], topic_focus: str = "") -> tuple[str, str]:
    context = format_context_block(chunks)
    focus_line = f"Focus especially on: {topic_focus}." if topic_focus else "Cover the full breadth of the provided excerpts."
    system = (
        "You are an academic study assistant. Generate accurate, structured revision notes strictly "
        "grounded in the provided student study material excerpts. Never fabricate facts outside the "
        "context. Return ONLY valid JSON matching the requested schema."
    )
    user = f"""Analyze the following retrieved study material excerpts and produce structured academic revision notes.
{focus_line}

RETRIEVED CONTEXT:
{context}

Return ONLY a JSON object with this exact shape:
{{
  "title": "Concise descriptive title",
  "overview": "2-4 sentence academic overview synthesizing the topic",
  "key_concepts": [
    {{"name": "Concept name", "explanation": "Clear explanation grounded in the material", "source": "Source 1"}}
  ],
  "definitions": [
    {{"term": "Key term", "definition": "Exact concise definition from the text"}}
  ],
  "fundamental_principles": [
    "Core principle, law, rule, or mechanism explained clearly"
  ],
  "revision_points": [
    "High-yield exam revision bullet point"
  ]
}}

Aim for 4-6 key_concepts, 3-6 definitions, 3-5 fundamental_principles, and 5-8 revision_points."""
    return system, user


def flashcard_prompts(
    chunks: list[dict],
    count: int = 8,
    difficulty: str = "medium",
    topic_focus: str = "",
) -> tuple[str, str]:
    context = format_context_block(chunks)
    focus_line = f"Prioritise topic: {topic_focus}." if topic_focus else "Spread cards across distinct concepts."
    diff_guidance = {
        "easy": "recall, definitions, and core terminology",
        "medium": "conceptual understanding, comparisons, and causes/effects",
        "hard": "application, analysis, multi-step reasoning, and edge cases",
        "mixed": "a balanced mix of easy, medium, and hard cards",
    }.get(difficulty, "conceptual understanding")

    system = (
        "You create high-yield academic flashcards grounded strictly in the student's uploaded excerpts. "
        "Each answer must be accurate, concise, and self-contained. Return ONLY valid JSON."
    )
    user = f"""Create exactly {count} question-and-answer flashcards from the retrieved study material below.
{focus_line}
Target difficulty: {difficulty} (emphasising {diff_guidance}).

RETRIEVED CONTEXT:
{context}

Return ONLY a JSON object with this exact shape:
{{
  "deck_title": "Short deck title",
  "cards": [
    {{
      "topic": "Short topic label (1-4 words)",
      "difficulty": "easy | medium | hard",
      "question": "Focused question testing understanding",
      "answer": "Clear, concise, accurate answer grounded in the context",
      "hint": "Optional subtle hint (empty string if unnecessary)"
    }}
  ]
}}"""
    return system, user


def quiz_prompts(
    chunks: list[dict],
    question_count: int,
    question_types: list[str],
    difficulty: str,
    topic_focus: str = "",
) -> tuple[str, str]:
    context = format_context_block(chunks)
    types_str = ", ".join(question_types)
    focus_line = f"Focus topic: {topic_focus}." if topic_focus else "Test concepts across the excerpts."
    system = (
        "You are an expert university examiner. Build rigorous, unambiguous quiz questions strictly "
        "grounded in the provided study excerpts. Every question must have a verifiable answer and a "
        "clear explanation. Return ONLY valid JSON."
    )
    user = f"""Generate exactly {question_count} quiz questions from the retrieved study material below.
Allowed question types (distribute fairly across them): {types_str}
Difficulty level: {difficulty}
{focus_line}

RETRIEVED CONTEXT:
{context}

Rules by type:
- "mcq": Provide exactly 4 distinct options (strings without letter prefixes like 'A.'). "correct_answer" must exactly match one option string.
- "true_false": Provide options ["True", "False"]. "correct_answer" must be exactly "True" or "False".
- "short_answer": Provide options []. "correct_answer" must be a concise model answer (1-2 sentences). Include 2-4 "key_points" phrases needed for full marks.

Return ONLY a JSON object with this exact shape:
{{
  "title": "Concise quiz title",
  "questions": [
    {{
      "type": "mcq | true_false | short_answer",
      "topic": "Short topic label (1-4 words)",
      "difficulty": "easy | medium | hard",
      "question": "Clear question stem",
      "options": ["Option 1", "Option 2", "Option 3", "Option 4"],
      "correct_answer": "Exact answer text",
      "explanation": "Concise explanation grounded in the context",
      "key_points": ["concept 1", "concept 2"]
    }}
  ]
}}"""
    return system, user


def short_answer_grade_prompts(
    question: str,
    model_answer: str,
    student_answer: str,
    key_points: list[str],
    explanation: str = "",
) -> tuple[str, str]:
    system = (
        "You are a fair, constructive academic grader evaluating a student's short-answer response "
        "against a rubric. Focus on conceptual accuracy rather than exact wording. Return ONLY valid JSON."
    )
    user = f"""Grade the student's short answer.

Question: {question}
Model Answer: {model_answer}
Key Rubric Points: {json.dumps(key_points)}
Reference Explanation: {explanation}
Student Answer: {student_answer}

Return ONLY a JSON object:
{{
  "score_ratio": 0.0,
  "is_correct": false,
  "feedback": "1-2 sentence constructive feedback referencing what was right or missing",
  "key_points_covered": ["point covered"],
  "missing_points": ["point missed"]
}}
Where score_ratio is between 0.0 and 1.0, and is_correct is true when score_ratio >= 0.7."""
    return system, user


def schedule_prompts(
    materials_summary: list[dict],
    weak_topics: list[dict],
    strong_topics: list[dict],
    daily_minutes: int,
    exam_date: str | None,
    days_meta: list[dict],
) -> tuple[str, str]:
    exam_note = (
        f"Upcoming examination date: {exam_date}. Ramp up active recall and mock quizzes as the exam nears."
        if exam_date
        else "No fixed examination date provided; pace for durable long-term mastery and spaced repetition."
    )
    system = (
        "You are an adaptive academic study coach. Build a realistic, high-impact 7-day study schedule "
        "that prioritises weak topics, integrates spaced repetition, and recommends concrete tasks "
        "(revision, flashcards, quiz, summary). Return ONLY valid JSON."
    )
    user = f"""Create a personalised 7-day study schedule.

Daily study budget: {daily_minutes} minutes/day.
{exam_note}

Calendar Days to Plan:
{json.dumps(days_meta)}

Student's Uploaded Materials:
{json.dumps(materials_summary)}

Weak Topics Requiring Priority (score < 65%):
{json.dumps(weak_topics)}

Strong Topics (maintenance review):
{json.dumps(strong_topics)}

Return ONLY a JSON object with this exact shape:
{{
  "title": "Concise plan title",
  "rationale": "2-3 sentence explanation of how weak topics and timing shaped this schedule",
  "days": [
    {{
      "day_number": 1,
      "date": "YYYY-MM-DD",
      "date_label": "Mon, Dec 22",
      "theme": "Focus theme for the day",
      "tasks": [
        {{
          "title": "Specific actionable study task",
          "activity_type": "revision | flashcards | quiz | summary",
          "topic": "Topic label",
          "duration_minutes": 30,
          "priority": "high | medium | low",
          "instructions": "Concise step-by-step guidance",
          "material_id": "id or empty string"
        }}
      ]
    }}
  ]
}}
Generate exactly 7 days with 2-4 tasks per day whose durations roughly sum to {daily_minutes} minutes."""
    return system, user
