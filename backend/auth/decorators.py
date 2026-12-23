"""Flask auth decorators, CSRF token helpers, and session identity utilities."""

from __future__ import annotations

import secrets
from functools import wraps
from typing import Any, Callable

from flask import jsonify, redirect, request, session, url_for


def get_or_create_csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def verify_csrf_token() -> bool:
    expected = session.get("csrf_token")
    provided = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    return bool(expected and provided and secrets.compare_digest(expected, provided))


def current_user() -> dict[str, Any] | None:
    user_id = session.get("user_id")
    if not user_id:
        return None
    return {
        "id": user_id,
        "email": session.get("user_email", ""),
        "display_name": session.get("user_name", "Student"),
        "access_token": session.get("access_token"),
        "is_demo": bool(session.get("is_demo", False)),
    }


def login_required(fn: Callable) -> Callable:
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("pages.login_page", next=request.path))
        return fn(*args, **kwargs)

    return wrapper


def api_login_required(fn: Callable) -> Callable:
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return jsonify({"error": "Authentication required."}), 401
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if not verify_csrf_token():
                return jsonify({"error": "Invalid or missing CSRF token. Refresh the page and retry."}), 403
        return fn(*args, **kwargs)

    return wrapper
