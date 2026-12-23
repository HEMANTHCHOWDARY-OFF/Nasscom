"""Study material ingestion, validation, chunking, embedding, and management service."""

from __future__ import annotations

import uuid
from typing import Any

from backend.documents.chunker import chunk_document
from backend.documents.cleaner import clean_text, extract_topic_tags, make_preview
from backend.documents.extractor import extract_text
from backend.documents.validator import (
    DocumentValidationError,
    validate_extracted_text,
    validate_file_upload,
    validate_pasted_text,
)
from backend.embeddings.service import EmbeddingService, chunk_texts_for_embedding
from backend.storage.base import BaseStorage
from config import Config


class MaterialService:
    """Orchestrates upload/paste ingestion while keeping storage, chunking, and embeddings separate."""

    def __init__(
        self,
        config: Config,
        storage: BaseStorage,
        embeddings: EmbeddingService,
    ) -> None:
        self.config = config
        self.storage = storage
        self.embeddings = embeddings

    def ingest_file(
        self,
        user_id: str,
        filename: str,
        raw_bytes: bytes,
        title: str = "",
        access_token: str | None = None,
    ) -> dict[str, Any]:
        validated = validate_file_upload(
            filename=filename,
            raw_bytes=raw_bytes,
            max_upload_mb=self.config.max_upload_mb,
        )
        extraction = extract_text(raw_bytes, validated.extension)
        cleaned = clean_text(extraction.text)
        cleaned = validate_extracted_text(cleaned, source_label=f"{validated.extension.upper()} file")

        mat_title = (title or "").strip() or validated.safe_filename.rsplit(".", 1)[0].replace("_", " ").replace("-", " ").title()
        material_id = str(uuid.uuid4())
        storage_path = self.storage.save_original_file(
            user_id=user_id,
            material_id=material_id,
            filename=validated.safe_filename,
            content=raw_bytes,
            mime_type=validated.mime_type,
            access_token=access_token,
        )

        try:
            return self._index_and_persist(
                user_id=user_id,
                material_id=material_id,
                title=mat_title[:160],
                source_type=validated.extension,
                original_filename=validated.safe_filename,
                storage_path=storage_path,
                mime_type=validated.mime_type,
                size_bytes=validated.size_bytes,
                page_count=extraction.page_count,
                cleaned_text=cleaned,
                access_token=access_token,
            )
        except Exception:
            # Clean up orphaned original file if chunking/db persistence fails
            self.storage.delete_original_file(user_id, storage_path, access_token=access_token)
            raise

    def ingest_text(
        self,
        user_id: str,
        title: str,
        raw_text: str,
        access_token: str | None = None,
    ) -> dict[str, Any]:
        clean_title, validated_raw = validate_pasted_text(title, raw_text)
        cleaned = clean_text(validated_raw)
        cleaned = validate_extracted_text(cleaned, source_label="notes")
        material_id = str(uuid.uuid4())
        encoded = cleaned.encode("utf-8")
        page_count = max(1, round(len(cleaned.split()) / 350))

        return self._index_and_persist(
            user_id=user_id,
            material_id=material_id,
            title=clean_title,
            source_type="text",
            original_filename=None,
            storage_path=None,
            mime_type="text/plain",
            size_bytes=len(encoded),
            page_count=page_count,
            cleaned_text=cleaned,
            access_token=access_token,
        )

    def _index_and_persist(
        self,
        user_id: str,
        material_id: str,
        title: str,
        source_type: str,
        original_filename: str | None,
        storage_path: str | None,
        mime_type: str,
        size_bytes: int,
        page_count: int,
        cleaned_text: str,
        access_token: str | None = None,
    ) -> dict[str, Any]:
        chunks = chunk_document(
            cleaned_text=cleaned_text,
            chunk_size_words=self.config.chunk_size_words,
            chunk_overlap_words=self.config.chunk_overlap_words,
        )
        if not chunks:
            raise DocumentValidationError("Document did not produce any usable text chunks.")

        chunk_dicts = [
            {
                "chunk_index": c.chunk_index,
                "heading": c.heading,
                "content": c.content,
                "token_count": c.token_count,
                "metadata": c.metadata,
            }
            for c in chunks
        ]
        vectors, emb_provider = self.embeddings.embed_texts(
            chunk_texts_for_embedding(chunk_dicts),
            task_type="RETRIEVAL_DOCUMENT",
        )
        for chunk_dict, vec in zip(chunk_dicts, vectors):
            chunk_dict["embedding"] = vec

        tags = extract_topic_tags(cleaned_text, title=title, max_tags=6)
        record = {
            "id": material_id,
            "title": title,
            "source_type": source_type,
            "original_filename": original_filename,
            "storage_path": storage_path,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            "char_count": len(cleaned_text),
            "word_count": len(cleaned_text.split()),
            "page_count": page_count,
            "topic_tags": tags,
            "content_preview": make_preview(cleaned_text),
            "full_text": cleaned_text,
            "embedding_provider": emb_provider,
            "embedding_dim": self.config.embedding_dim,
        }
        return self.storage.create_material(user_id, record, chunk_dicts, access_token=access_token)

    def list_materials(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        return self.storage.list_materials(user_id, access_token=access_token)

    def get_material_detail(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        mat = self.storage.get_material(user_id, material_id, access_token=access_token)
        if not mat:
            return None
        chunks = self.storage.get_chunks_for_material(user_id, material_id, access_token=access_token)
        mat["chunks"] = chunks
        return mat

    def delete_material(
        self,
        user_id: str,
        material_id: str,
        access_token: str | None = None,
    ) -> bool:
        return self.storage.delete_material(user_id, material_id, access_token=access_token)
