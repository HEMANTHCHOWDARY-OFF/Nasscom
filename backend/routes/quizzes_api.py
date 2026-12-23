"""AI Quiz generation, submission, grading, and attempt history REST API."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.auth.decorators import api_login_required, current_user
from backend.storage.supabase_store import SchemaNotReadyError

quizzes_api_bp = Blueprint("quizzes_api", __name__, url_prefix="/api/quizzes")


@quizzes_api_bp.get("")
@api_login_required
def list_quizzes():
    user = current_user()
    svc = current_app.extensions["cadence"]["quizzes"]
    material_id = (request.args.get("material_id") or "").strip() or None
    try:
        items = svc.list_quizzes(user["id"], access_token=user["access_token"])
        if material_id:
            items = [q for q in items if material_id in (q.get("material_ids") or [])]
        return jsonify({"quizzes": items})
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("List quizzes failed: %s", exc)
        return jsonify({"error": "Unable to load quizzes."}), 500


@quizzes_api_bp.post("/generate")
@api_login_required
def generate_quiz():
    user = current_user()
    svc = current_app.extensions["cadence"]["quizzes"]
    data = request.get_json(silent=True) or {}
    material_ids = data.get("material_ids") if isinstance(data.get("material_ids"), list) else None
    topic_focus = str(data.get("topic_focus") or "").strip()[:120]
    difficulty = str(data.get("difficulty") or "medium").strip().lower()
    question_types = data.get("question_types") if isinstance(data.get("question_types"), list) else None
    try:
        question_count = int(data.get("question_count") or 6)
    except (TypeError, ValueError):
        question_count = 6
    try:
        quiz = svc.generate_quiz(
            user_id=user["id"],
            material_ids=material_ids,
            topic_focus=topic_focus,
            question_count=question_count,
            question_types=question_types,
            difficulty=difficulty,
            access_token=user["access_token"],
        )
        return jsonify({"quiz": quiz}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Quiz generation failed: %s", exc)
        return jsonify({"error": "Unable to generate quiz right now."}), 500


@quizzes_api_bp.get("/attempts")
@api_login_required
def list_attempts():
    user = current_user()
    svc = current_app.extensions["cadence"]["quizzes"]
    material_id = (request.args.get("material_id") or "").strip() or None
    try:
        attempts = svc.list_attempts(user["id"], access_token=user["access_token"])
        if material_id:
            quizzes = svc.list_quizzes(user["id"], access_token=user["access_token"])
            allowed_qids = {q["id"] for q in quizzes if material_id in (q.get("material_ids") or [])}
            attempts = [a for a in attempts if a.get("quiz_id") in allowed_qids]
        return jsonify({"attempts": attempts})
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("List quiz attempts failed: %s", exc)
        return jsonify({"error": "Unable to load quiz history."}), 500


@quizzes_api_bp.get("/<quiz_id>")
@api_login_required
def get_quiz(quiz_id: str):
    user = current_user()
    svc = current_app.extensions["cadence"]["quizzes"]
    try:
        quiz = svc.get_quiz_for_taking(user["id"], quiz_id, access_token=user["access_token"])
        if not quiz:
            return jsonify({"error": "Quiz not found."}), 404
        return jsonify({"quiz": quiz})
    except Exception as exc:
        current_app.logger.exception("Get quiz failed: %s", exc)
        return jsonify({"error": "Unable to retrieve quiz."}), 500


@quizzes_api_bp.post("/<quiz_id>/submit")
@api_login_required
def submit_quiz(quiz_id: str):
    user = current_user()
    svc = current_app.extensions["cadence"]["quizzes"]
    data = request.get_json(silent=True) or {}
    answers = data.get("answers")
    if not isinstance(answers, dict):
        return jsonify({"error": "Answers must be provided as a question-to-response object."}), 400
    try:
        duration = int(data.get("duration_seconds") or 0)
    except (TypeError, ValueError):
        duration = 0
    try:
        attempt = svc.submit_attempt(
            user_id=user["id"],
            quiz_id=quiz_id,
            answers=answers,
            duration_seconds=duration,
            access_token=user["access_token"],
        )
        return jsonify({"attempt": attempt}), 201
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Quiz submission failed: %s", exc)
        return jsonify({"error": "Unable to evaluate quiz responses."}), 500
