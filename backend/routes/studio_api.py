"""AI Summaries & Flashcards REST API endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.auth.decorators import api_login_required, current_user
from backend.storage.supabase_store import SchemaNotReadyError

studio_api_bp = Blueprint("studio_api", __name__, url_prefix="/api")


@studio_api_bp.get("/summaries")
@api_login_required
def list_summaries():
    user = current_user()
    svc = current_app.extensions["cadence"]["studio"]
    material_id = (request.args.get("material_id") or "").strip() or None
    try:
        items = svc.list_summaries(user["id"], access_token=user["access_token"])
        if material_id:
            items = [s for s in items if material_id in (s.get("material_ids") or [])]
        return jsonify({"summaries": items})
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("List summaries failed: %s", exc)
        return jsonify({"error": "Unable to load summaries."}), 500


@studio_api_bp.post("/summaries/generate")
@api_login_required
def generate_summary():
    user = current_user()
    svc = current_app.extensions["cadence"]["studio"]
    data = request.get_json(silent=True) or {}
    material_ids = data.get("material_ids") if isinstance(data.get("material_ids"), list) else None
    topic_focus = str(data.get("topic_focus") or "").strip()[:120]
    try:
        summary = svc.generate_summary(
            user_id=user["id"],
            material_ids=material_ids,
            topic_focus=topic_focus,
            access_token=user["access_token"],
        )
        return jsonify({"summary": summary}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Summary generation failed: %s", exc)
        return jsonify({"error": "Unable to generate summary right now."}), 500


@studio_api_bp.delete("/summaries/<summary_id>")
@api_login_required
def delete_summary(summary_id: str):
    user = current_user()
    svc = current_app.extensions["cadence"]["studio"]
    try:
        deleted = svc.delete_summary(user["id"], summary_id, access_token=user["access_token"])
        if not deleted:
            return jsonify({"error": "Summary not found."}), 404
        return jsonify({"deleted": True, "id": summary_id})
    except Exception as exc:
        current_app.logger.exception("Delete summary failed: %s", exc)
        return jsonify({"error": "Unable to delete summary."}), 500


@studio_api_bp.get("/flashcards")
@api_login_required
def list_flashcards():
    user = current_user()
    svc = current_app.extensions["cadence"]["studio"]
    difficulty = (request.args.get("difficulty") or "").strip().lower() or None
    material_id = (request.args.get("material_id") or "").strip() or None
    try:
        cards = svc.list_flashcards(user["id"], difficulty=difficulty, access_token=user["access_token"])
        if material_id:
            cards = [
                c for c in cards
                if c.get("material_id") == material_id or material_id in (c.get("material_ids") or [])
            ]
        return jsonify({"flashcards": cards})
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("List flashcards failed: %s", exc)
        return jsonify({"error": "Unable to load flashcards."}), 500


@studio_api_bp.post("/flashcards/generate")
@api_login_required
def generate_flashcards():
    user = current_user()
    svc = current_app.extensions["cadence"]["studio"]
    data = request.get_json(silent=True) or {}
    material_ids = data.get("material_ids") if isinstance(data.get("material_ids"), list) else None
    topic_focus = str(data.get("topic_focus") or "").strip()[:120]
    difficulty = str(data.get("difficulty") or "medium").strip().lower()
    try:
        count = int(data.get("count") or 8)
    except (TypeError, ValueError):
        count = 8
    try:
        deck = svc.generate_flashcards(
            user_id=user["id"],
            material_ids=material_ids,
            count=count,
            difficulty=difficulty,
            topic_focus=topic_focus,
            access_token=user["access_token"],
        )
        return jsonify(deck), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Flashcard generation failed: %s", exc)
        return jsonify({"error": "Unable to generate flashcards right now."}), 500


@studio_api_bp.patch("/flashcards/<flashcard_id>/review")
@api_login_required
def review_flashcard(flashcard_id: str):
    user = current_user()
    svc = current_app.extensions["cadence"]["studio"]
    data = request.get_json(silent=True) or {}
    status = str(data.get("status") or "").strip().lower()
    try:
        card = svc.review_flashcard(user["id"], flashcard_id, status, access_token=user["access_token"])
        if not card:
            return jsonify({"error": "Flashcard not found."}), 404
        return jsonify({"flashcard": card})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        current_app.logger.exception("Flashcard review update failed: %s", exc)
        return jsonify({"error": "Unable to update flashcard mastery."}), 500


@studio_api_bp.delete("/flashcards/<flashcard_id>")
@api_login_required
def delete_flashcard(flashcard_id: str):
    user = current_user()
    svc = current_app.extensions["cadence"]["studio"]
    try:
        deleted = svc.delete_flashcard(user["id"], flashcard_id, access_token=user["access_token"])
        if not deleted:
            return jsonify({"error": "Flashcard not found."}), 404
        return jsonify({"deleted": True, "id": flashcard_id})
    except Exception as exc:
        current_app.logger.exception("Flashcard delete failed: %s", exc)
        return jsonify({"error": "Unable to delete flashcard."}), 500
