"""Study materials upload, paste, inspection, deletion, and semantic RAG search API."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.auth.decorators import api_login_required, current_user
from backend.documents.validator import DocumentValidationError
from backend.storage.supabase_store import SchemaNotReadyError

materials_api_bp = Blueprint("materials_api", __name__, url_prefix="/api")


@materials_api_bp.get("/materials")
@api_login_required
def list_materials():
    user = current_user()
    svc = current_app.extensions["cadence"]["materials"]
    try:
        items = svc.list_materials(user["id"], access_token=user["access_token"])
        return jsonify({"materials": items})
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Failed listing materials: %s", exc)
        return jsonify({"error": "Unable to load study materials."}), 500


@materials_api_bp.post("/materials/upload")
@api_login_required
def upload_material():
    user = current_user()
    svc = current_app.extensions["cadence"]["materials"]
    uploaded = request.files.get("file")
    if not uploaded:
        return jsonify({"error": "Please select a PDF, DOCX, or TXT file to upload."}), 400
    title = request.form.get("title", "")
    raw_bytes = uploaded.read()
    try:
        material = svc.ingest_file(
            user_id=user["id"],
            filename=uploaded.filename or "",
            raw_bytes=raw_bytes,
            title=title,
            access_token=user["access_token"],
        )
        return jsonify({"material": material}), 201
    except DocumentValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("File ingestion failed: %s", exc)
        return jsonify({"error": "Failed to process and index the uploaded document."}), 500


@materials_api_bp.post("/materials/text")
@api_login_required
def paste_material():
    user = current_user()
    svc = current_app.extensions["cadence"]["materials"]
    data = request.get_json(silent=True) or {}
    try:
        material = svc.ingest_text(
            user_id=user["id"],
            title=data.get("title", ""),
            raw_text=data.get("text", ""),
            access_token=user["access_token"],
        )
        return jsonify({"material": material}), 201
    except DocumentValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Text ingestion failed: %s", exc)
        return jsonify({"error": "Failed to index pasted study notes."}), 500


@materials_api_bp.get("/materials/<material_id>")
@api_login_required
def get_material(material_id: str):
    user = current_user()
    svc = current_app.extensions["cadence"]["materials"]
    try:
        item = svc.get_material_detail(user["id"], material_id, access_token=user["access_token"])
        if not item:
            return jsonify({"error": "Study material not found."}), 404
        return jsonify({"material": item})
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Material fetch failed: %s", exc)
        return jsonify({"error": "Unable to retrieve material details."}), 500


@materials_api_bp.delete("/materials/<material_id>")
@api_login_required
def delete_material(material_id: str):
    user = current_user()
    svc = current_app.extensions["cadence"]["materials"]
    try:
        deleted = svc.delete_material(user["id"], material_id, access_token=user["access_token"])
        if not deleted:
            return jsonify({"error": "Study material not found."}), 404
        return jsonify({"deleted": True, "id": material_id})
    except SchemaNotReadyError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        current_app.logger.exception("Material delete failed: %s", exc)
        return jsonify({"error": "Unable to delete study material."}), 500


@materials_api_bp.post("/rag/search")
@api_login_required
def rag_search():
    """Semantic similarity search over the student's indexed document chunks."""
    user = current_user()
    rag = current_app.extensions["cadence"]["rag"]
    data = request.get_json(silent=True) or {}
    query = (data.get("query") or "").strip()
    if not query:
        return jsonify({"error": "Please enter a search query."}), 400
    material_ids = data.get("material_ids") if isinstance(data.get("material_ids"), list) else None
    top_k = max(1, min(int(data.get("top_k") or 6), 12))
    try:
        ctx = rag.retrieve_context(
            user_id=user["id"],
            query=query,
            material_ids=material_ids,
            top_k=top_k,
            access_token=user["access_token"],
        )
        return jsonify(
            {
                "query": query,
                "embedding_provider": ctx.embedding_provider,
                "results": ctx.citations,
            }
        )
    except Exception as exc:
        current_app.logger.exception("RAG search failed: %s", exc)
        return jsonify({"error": "Semantic retrieval failed."}), 500
