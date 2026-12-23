"""Authentication service supporting Supabase Auth and isolated local accounts."""

from __future__ import annotations

import sqlite3
from typing import Any

import requests

from backend.storage.base import BaseStorage
from backend.storage.local_store import LocalSQLiteStore
from config import Config


class AuthError(ValueError):
    """Raised on authentication or registration failure."""


class AuthService:
    """Delegates auth to Supabase GoTrue or salted-hash local SQLite accounts."""

    def __init__(self, config: Config, storage: BaseStorage) -> None:
        self.config = config
        self.storage = storage

    @property
    def mode(self) -> str:
        return "supabase" if self.storage.backend_name == "supabase" else "local"

    def register(self, email: str, password: str, display_name: str = "") -> dict[str, Any]:
        clean_email = (email or "").strip().lower()
        if not clean_email or "@" not in clean_email:
            raise AuthError("Please enter a valid email address.")
        if not password or len(password) < 6:
            raise AuthError("Password must be at least 6 characters long.")
        clean_name = (display_name or "").strip()[:80] or clean_email.split("@")[0]

        if self.mode == "supabase":
            resp = requests.post(
                f"{self.config.supabase_url}/auth/v1/signup",
                headers={
                    "apikey": self.config.supabase_anon_key,
                    "Content-Type": "application/json",
                },
                json={
                    "email": clean_email,
                    "password": password,
                    "data": {"display_name": clean_name},
                },
                timeout=20,
            )
            data = resp.json() if resp.text else {}
            if resp.status_code >= 400:
                msg = data.get("msg") or data.get("error_description") or data.get("message") or "Could not create account."
                lower_msg = msg.lower()
                if resp.status_code == 429 or "rate limit" in lower_msg:
                    raise AuthError(
                        "Supabase's default email rate limit was reached (free tier allows only a few confirmation emails per hour). "
                        "Disable 'Confirm email' in Supabase Dashboard -> Authentication -> Sign In / Providers -> Email, "
                        "then try creating your account again."
                    )
                if "already registered" in lower_msg or "already exists" in lower_msg:
                    raise AuthError("An account with this email already exists. Please sign in instead.")
                raise AuthError(msg)
            user = data.get("user") or {}
            token = data.get("access_token")
            if not user.get("id"):
                raise AuthError("Account created; please verify your email before signing in.")
            return {
                "user_id": user["id"],
                "email": user.get("email", clean_email),
                "display_name": clean_name,
                "access_token": token,
                "needs_email_confirmation": not bool(token),
            }

        assert isinstance(self.storage, LocalSQLiteStore)
        try:
            user = self.storage.create_local_user(clean_email, password, clean_name)
        except sqlite3.IntegrityError as exc:
            raise AuthError("An account with this email already exists.") from exc
        return {
            "user_id": user["id"],
            "email": user["email"],
            "display_name": user["display_name"],
            "access_token": None,
            "needs_email_confirmation": False,
        }

    def login(self, email: str, password: str) -> dict[str, Any]:
        clean_email = (email or "").strip().lower()
        if not clean_email or not password:
            raise AuthError("Email and password are required.")

        if self.mode == "supabase":
            resp = requests.post(
                f"{self.config.supabase_url}/auth/v1/token?grant_type=password",
                headers={
                    "apikey": self.config.supabase_anon_key,
                    "Content-Type": "application/json",
                },
                json={"email": clean_email, "password": password},
                timeout=20,
            )
            data = resp.json() if resp.text else {}
            if resp.status_code >= 400:
                raise AuthError(data.get("error_description") or data.get("msg") or "Invalid email or password.")
            user = data.get("user") or {}
            meta = user.get("user_metadata") or {}
            return {
                "user_id": user["id"],
                "email": user.get("email", clean_email),
                "display_name": meta.get("display_name") or clean_email.split("@")[0],
                "access_token": data.get("access_token"),
            }

        assert isinstance(self.storage, LocalSQLiteStore)
        user = self.storage.authenticate_local_user(clean_email, password)
        if not user:
            raise AuthError("Invalid email or password.")
        return {
            "user_id": user["id"],
            "email": user["email"],
            "display_name": user["display_name"],
            "access_token": None,
        }

    def demo_login(self) -> dict[str, Any]:
        if self.mode != "local":
            raise AuthError("Demo guest login is only available in local fallback mode.")
        assert isinstance(self.storage, LocalSQLiteStore)
        user = self.storage.ensure_demo_user()
        return {
            "user_id": user["id"],
            "email": user["email"],
            "display_name": user["display_name"],
            "access_token": None,
            "is_demo": True,
        }
