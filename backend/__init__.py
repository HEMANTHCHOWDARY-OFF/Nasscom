"""Flask application factory wiring all modular backend layers together."""

from __future__ import annotations

from datetime import timedelta

from flask import Flask, jsonify, request

from backend.ai.llm_client import LLMClient
from backend.auth.decorators import current_user, get_or_create_csrf_token
from backend.auth.service import AuthService
from backend.embeddings.service import EmbeddingService
from backend.rag.pipeline import RAGPipeline
from backend.rag.retriever import RAGRetriever
from backend.routes.analytics_api import analytics_api_bp
from backend.routes.auth_api import auth_api_bp
from backend.routes.materials_api import materials_api_bp
from backend.routes.pages import pages_bp
from backend.routes.quizzes_api import quizzes_api_bp
from backend.routes.schedule_api import schedule_api_bp
from backend.routes.studio_api import studio_api_bp
from backend.services.analytics_service import AnalyticsService
from backend.services.material_service import MaterialService
from backend.services.quiz_service import QuizService
from backend.services.schedule_service import ScheduleService
from backend.services.studio_service import StudioService
from backend.storage import create_storage
from config import load_config


def create_app(config_overrides: dict | None = None) -> Flask:
    cfg = load_config(config_overrides)

    app = Flask(
        __name__,
        template_folder=str(cfg.base_dir / "templates"),
        static_folder=str(cfg.base_dir / "static"),
    )
    app.secret_key = cfg.secret_key
    app.config["MAX_CONTENT_LENGTH"] = cfg.max_content_length
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = cfg.is_production
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)

    # Wire decoupled backend layers
    storage = create_storage(cfg)
    auth_service = AuthService(cfg, storage)
    embedding_service = EmbeddingService(cfg)
    llm_client = LLMClient(cfg)
    retriever = RAGRetriever(cfg, storage, embedding_service)
    rag_pipeline = RAGPipeline(retriever, llm_client)

    material_service = MaterialService(cfg, storage, embedding_service)
    studio_service = StudioService(storage, rag_pipeline)
    quiz_service = QuizService(storage, rag_pipeline)
    schedule_service = ScheduleService(storage, rag_pipeline)
    analytics_service = AnalyticsService(storage, schedule_service)

    app.extensions["cadence"] = {
        "config": cfg,
        "storage": storage,
        "auth": auth_service,
        "embeddings": embedding_service,
        "llm": llm_client,
        "retriever": retriever,
        "rag": rag_pipeline,
        "materials": material_service,
        "studio": studio_service,
        "quizzes": quiz_service,
        "schedule": schedule_service,
        "analytics": analytics_service,
    }

    # Register blueprints
    app.register_blueprint(pages_bp)
    app.register_blueprint(auth_api_bp)
    app.register_blueprint(materials_api_bp)
    app.register_blueprint(studio_api_bp)
    app.register_blueprint(quizzes_api_bp)
    app.register_blueprint(schedule_api_bp)
    app.register_blueprint(analytics_api_bp)

    @app.context_processor
    def inject_template_context():
        user = current_user()
        safe_user = {k: v for k, v in user.items() if k != "access_token"} if user else None
        return {
            "current_user": safe_user,
            "csrf_token": get_or_create_csrf_token(),
            "system_status": {
                "storage_backend": storage.backend_name,
                "llm_provider": cfg.active_llm_provider,
                "llm_model": cfg.active_llm_model,
                "embedding_provider": embedding_service.active_provider_name(),
                "demo_enabled": storage.backend_name == "local-sqlite",
                "max_upload_mb": cfg.max_upload_mb,
            },
        }

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.errorhandler(413)
    def handle_too_large(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": f"Upload exceeds the {cfg.max_upload_mb} MB file size limit."}), 413
        return "File too large", 413

    @app.errorhandler(503)
    def handle_service_unavailable(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": str(err)}), 503
        return "Service temporarily unavailable", 503

    @app.errorhandler(404)
    def handle_not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Endpoint not found."}), 404
        return "Page not found", 404

    return app
