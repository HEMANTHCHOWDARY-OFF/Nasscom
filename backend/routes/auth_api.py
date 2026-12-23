"""Authentication REST API endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request, session

from backend.auth.decorators import current_user, get_or_create_csrf_token, verify_csrf_token
from backend.auth.service import AuthError

auth_api_bp = Blueprint("auth_api", __name__, url_prefix="/api/auth")


def _establish_session(identity: dict) -> None:
    session.clear()
    session["user_id"] = identity["user_id"]
    session["user_email"] = identity["email"]
    session["user_name"] = identity["display_name"]
    session["access_token"] = identity.get("access_token")
    session["is_demo"] = bool(identity.get("is_demo", False))
    session.permanent = True
    get_or_create_csrf_token()


@auth_api_bp.post("/register")
def register():
    if not verify_csrf_token():
        return jsonify({"error": "Invalid or missing CSRF token."}), 403
    data = request.get_json(silent=True) or {}
    auth_service = current_app.extensions["cadence"]["auth"]
    try:
        identity = auth_service.register(
            email=data.get("email", ""),
            password=data.get("password", ""),
            display_name=data.get("display_name", ""),
        )
    except AuthError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        return jsonify({"error": "Registration service is currently unavailable."}), 502

    if identity.get("needs_email_confirmation"):
        return jsonify(
            {
                "message": "Account created! Please check your email to confirm your account, then sign in.",
                "needs_email_confirmation": True,
            }
        ), 201

    _establish_session(identity)
    return jsonify({"user": current_user(), "csrf_token": get_or_create_csrf_token()}), 201


@auth_api_bp.post("/login")
def login():
    if not verify_csrf_token():
        return jsonify({"error": "Invalid or missing CSRF token."}), 403
    data = request.get_json(silent=True) or {}
    auth_service = current_app.extensions["cadence"]["auth"]
    try:
        identity = auth_service.login(
            email=data.get("email", ""),
            password=data.get("password", ""),
        )
    except AuthError as exc:
        return jsonify({"error": str(exc)}), 401
    except Exception:
        return jsonify({"error": "Authentication service is currently unavailable."}), 502

    _establish_session(identity)
    return jsonify({"user": current_user(), "csrf_token": get_or_create_csrf_token()})


@auth_api_bp.post("/demo")
def demo_login():
    if not verify_csrf_token():
        return jsonify({"error": "Invalid or missing CSRF token."}), 403
    auth_service = current_app.extensions["cadence"]["auth"]
    try:
        identity = auth_service.demo_login()
    except AuthError as exc:
        return jsonify({"error": str(exc)}), 400

    _establish_session(identity)
    return jsonify({"user": current_user(), "csrf_token": get_or_create_csrf_token()})


@auth_api_bp.post("/logout")
def logout():
    if not verify_csrf_token():
        return jsonify({"error": "Invalid or missing CSRF token."}), 403
    session.clear()
    return jsonify({"ok": True})


@auth_api_bp.get("/me")
def me():
    user = current_user()
    if not user:
        return jsonify({"authenticated": False, "user": None}), 200
    safe_user = {k: v for k, v in user.items() if k != "access_token"}
    return jsonify({"authenticated": True, "user": safe_user})
