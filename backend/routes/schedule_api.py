"""Adaptive 7-day study schedule REST API endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.auth.decorators import api_login_required, current_user
from backend.storage.supabase_store import SchemaNotReadyError

schedule_api_bp = Blueprint("schedule_api", __name__, url_prefix="/api/schedule")


@schedule_api_bp.get("")
@api_login_required
def get_schedule():
    user = current_user()
    svc = current_app.extensions["cadence"]["schedule"]
    try:
        schedule = svc.get_current_schedule(user["id"], access_token=user["access_token"])
        return jsonify({"schedule": schedule})
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Get schedule failed: %s", exc)
        return jsonify({"error": "Unable to load study schedule."}), 500


@schedule_api_bp.post("/generate")
@api_login_required
def generate_schedule():
    user = current_user()
    svc = current_app.extensions["cadence"]["schedule"]
    data = request.get_json(silent=True) or {}
    exam_date = data.get("exam_date")
    daily_minutes = data.get("daily_minutes")
    try:
        parsed_minutes = int(daily_minutes) if daily_minutes not in (None, "") else None
    except (TypeError, ValueError):
        return jsonify({"error": "Daily study minutes must be a number."}), 400
    try:
        schedule = svc.generate_schedule(
            user_id=user["id"],
            exam_date=exam_date,
            daily_minutes=parsed_minutes,
            access_token=user["access_token"],
        )
        return jsonify({"schedule": schedule}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Schedule generation failed: %s", exc)
        return jsonify({"error": "Unable to generate study schedule right now."}), 500


@schedule_api_bp.patch("/<schedule_id>/tasks/<task_id>")
@api_login_required
def toggle_task(schedule_id: str, task_id: str):
    user = current_user()
    svc = current_app.extensions["cadence"]["schedule"]
    data = request.get_json(silent=True) or {}
    completed = bool(data.get("completed", False))
    try:
        schedule = svc.toggle_task(
            user_id=user["id"],
            schedule_id=schedule_id,
            task_id=task_id,
            completed=completed,
            access_token=user["access_token"],
        )
        if not schedule:
            return jsonify({"error": "Schedule or task not found."}), 404
        return jsonify({"schedule": schedule})
    except Exception as exc:
        current_app.logger.exception("Toggle task failed: %s", exc)
        return jsonify({"error": "Unable to update task completion."}), 500
