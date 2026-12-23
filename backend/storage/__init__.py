"""Storage backend factory selecting Supabase or local SQLite fallback."""

from __future__ import annotations

from backend.storage.base import BaseStorage
from backend.storage.local_store import LocalSQLiteStore
from backend.storage.supabase_store import SupabaseStore
from config import Config


def create_storage(config: Config) -> BaseStorage:
    if config.active_storage_backend == "supabase":
        return SupabaseStore(config)
    return LocalSQLiteStore(config)
