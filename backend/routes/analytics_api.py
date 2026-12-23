"""Learning analytics & system health REST API endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.auth.decorators import api_login_required, current_user
from backend.storage.supabase_store import SchemaNotReadyError

analytics_api_bp = Blueprint("analytics_api", __name__, url_prefix="/api")


@analytics_api_bp.get("/health")
def health():
    cfg = current_app.extensions["cadence"]["config"]
    emb = current_app.extensions["cadence"]["embeddings"]
    storage = current_app.extensions["cadence"]["storage"]
    return jsonify(
        {
            "status": "ok",
            "app": "Cadence",
            "storage_backend": storage.backend_name,
            "llm_provider": cfg.active_llm_provider,
            "llm_model": cfg.active_llm_model,
            "embedding_provider": emb.active_provider_name(),
            "embedding_dim": cfg.embedding_dim,
        }
    )


@analytics_api_bp.get("/analytics/overview")
@api_login_required
def overview():
    user = current_user()
    svc = current_app.extensions["cadence"]["analytics"]
    material_id = (request.args.get("material_id") or "").strip() or None
    try:
        payload = svc.get_dashboard_analytics(
            user["id"],
            access_token=user["access_token"],
            material_id=material_id,
        )
        return jsonify(payload)
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Analytics overview failed: %s", exc)
        return jsonify({"error": "Unable to compute learning analytics."}), 500
