"""PostgreSQL + pgvector loader for documents and document_chunks."""
from __future__ import annotations

import json
import os
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def get_engine(database_url: str | None = None) -> Engine:
    url = database_url or os.getenv("DATABASE_URL")
    if not url:
        raise ValueError("DATABASE_URL is not set in environment.")
    return create_engine(url, pool_pre_ping=True)


def ensure_vector_dimension(engine: Engine, expected_dim: int = 1536) -> None:
    """
    Verify document_chunks.embedding matches expected_dim.
    If the table is empty and dimension differs (e.g. vector(768) -> vector(1536)),
    alter the column and rebuild the HNSW index automatically.
    """
    target_type = f"vector({expected_dim})"
    with engine.begin() as conn:
        current_type = conn.execute(
            text(
                "SELECT format_type(atttypid, atttypmod) "
                "FROM pg_attribute "
                "WHERE attrelid = 'document_chunks'::regclass AND attname = 'embedding';"
            )
        ).scalar()
        if current_type == target_type:
            return

        row_count = conn.execute(text("SELECT COUNT(*) FROM document_chunks")).scalar()
        if row_count and row_count > 0:
            raise RuntimeError(
                f"document_chunks.embedding is {current_type} with {row_count} existing rows; "
                f"cannot auto-alter to {target_type}. Use --reset-db first."
            )

        print(f"Updating document_chunks.embedding from {current_type} -> {target_type} (table empty)...")
        conn.execute(text("DROP INDEX IF EXISTS idx_chunks_embedding;"))
        conn.execute(text(f"ALTER TABLE document_chunks ALTER COLUMN embedding TYPE {target_type};"))
        conn.execute(
            text(
                "CREATE INDEX idx_chunks_embedding ON document_chunks "
                "USING hnsw (embedding vector_cosine_ops);"
            )
        )


def reset_public_documents(engine: Engine) -> None:
    """Delete all system/public documents (cascades to document_chunks)."""
    with engine.begin() as conn:
        deleted = conn.execute(
            text("DELETE FROM documents WHERE user_id IS NULL AND visibility = 'public'")
        ).rowcount
    print(f"Deleted {deleted} existing public documents (and their cascaded chunks).")


def ensure_images_table(engine: Engine) -> None:
    """Create document_images table if it does not exist."""
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS document_images (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    image_key VARCHAR(128) NOT NULL,
                    alt_text TEXT DEFAULT '',
                    mime_type VARCHAR(100) NOT NULL DEFAULT 'image/png',
                    data_uri TEXT NOT NULL,
                    size_bytes INT NOT NULL,
                    content_hash CHAR(64) NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    UNIQUE (document_id, image_key)
                );
                """
            )
        )
        conn.execute(
            text("CREATE INDEX IF NOT EXISTS idx_doc_images_doc_id ON document_images (document_id);")
        )


def upsert_document_images(engine: Engine, doc_id: str, images: list[Any]) -> dict[str, str]:
    """
    Replace images for a document_id and return mapping {image_key: image_uuid_str}.
    """
    key_to_id: dict[str, str] = {}
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM document_images WHERE document_id = :doc_id"),
            {"doc_id": doc_id},
        )
        for img in images:
            img_id = conn.execute(
                text(
                    "INSERT INTO document_images "
                    "(document_id, image_key, alt_text, mime_type, data_uri, size_bytes, content_hash) "
                    "VALUES (:document_id, :image_key, :alt_text, :mime_type, :data_uri, :size_bytes, :content_hash) "
                    "RETURNING id"
                ),
                {
                    "document_id": doc_id,
                    "image_key": img.image_key,
                    "alt_text": img.alt_text,
                    "mime_type": img.mime_type,
                    "data_uri": img.data_uri,
                    "size_bytes": img.size_bytes,
                    "content_hash": img.content_hash,
                },
            ).scalar()
            key_to_id[img.image_key] = str(img_id)
    return key_to_id


def get_images_by_ids(engine: Engine, image_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Fetch original base64 images from document_images by UUID list."""
    if not image_ids:
        return {}
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, image_key, alt_text, mime_type, data_uri, size_bytes "
                "FROM document_images WHERE id = ANY(CAST(:ids AS uuid[]))"
            ),
            {"ids": image_ids},
        ).fetchall()
    return {
        str(r[0]): {
            "id": str(r[0]),
            "image_key": r[1],
            "alt_text": r[2],
            "mime_type": r[3],
            "data_uri": r[4],
            "size_bytes": r[5],
        }
        for r in rows
    }


def upsert_document_with_chunks(
    engine: Engine,
    filename: str,
    chunks: list[dict[str, Any]],
    embeddings: list[list[float]],
    images: list[Any] | None = None,
) -> str:
    """
    Insert a public document, its images, and its chunks + embeddings atomically.
    Replaces existing public document with the same filename.
    """
    if len(chunks) != len(embeddings):
        raise ValueError(f"Chunk/embedding mismatch for {filename}: {len(chunks)} vs {len(embeddings)}")

    with engine.begin() as conn:
        # Remove prior version of this public document if present
        conn.execute(
            text(
                "DELETE FROM documents "
                "WHERE user_id IS NULL AND visibility = 'public' AND filename = :filename"
            ),
            {"filename": filename},
        )

        doc_id = conn.execute(
            text(
                "INSERT INTO documents (user_id, filename, visibility, status) "
                "VALUES (NULL, :filename, 'public', 'processing') "
                "RETURNING id"
            ),
            {"filename": filename},
        ).scalar()
        doc_id_str = str(doc_id)

        key_to_id: dict[str, str] = {}
        if images:
            for img in images:
                img_id = conn.execute(
                    text(
                        "INSERT INTO document_images "
                        "(document_id, image_key, alt_text, mime_type, data_uri, size_bytes, content_hash) "
                        "VALUES (:document_id, :image_key, :alt_text, :mime_type, :data_uri, :size_bytes, :content_hash) "
                        "RETURNING id"
                    ),
                    {
                        "document_id": doc_id_str,
                        "image_key": img.image_key,
                        "alt_text": img.alt_text,
                        "mime_type": img.mime_type,
                        "data_uri": img.data_uri,
                        "size_bytes": img.size_bytes,
                        "content_hash": img.content_hash,
                    },
                ).scalar()
                key_to_id[img.image_key] = str(img_id)

        if chunks:
            insert_sql = text(
                "INSERT INTO document_chunks (document_id, chunk_index, content, metadata, embedding) "
                "VALUES (:document_id, :chunk_index, :content, CAST(:metadata AS jsonb), CAST(:embedding AS vector))"
            )
            payload = []
            for c, emb in zip(chunks, embeddings):
                meta = dict(c["metadata"])
                img_keys = meta.get("image_keys", [])
                if img_keys and key_to_id:
                    meta["image_ids"] = [key_to_id[k] for k in img_keys if k in key_to_id]
                payload.append(
                    {
                        "document_id": doc_id_str,
                        "chunk_index": c["chunk_index"],
                        "content": c["content"],
                        "metadata": json.dumps(meta, ensure_ascii=False),
                        "embedding": "[" + ",".join(f"{x:.8f}" for x in emb) + "]",
                    }
                )
            conn.execute(insert_sql, payload)

        conn.execute(
            text("UPDATE documents SET status = 'ready' WHERE id = :doc_id"),
            {"doc_id": doc_id_str},
        )

    return doc_id_str


def sync_images_for_existing_document(
    engine: Engine,
    filename: str,
    chunks: list[dict[str, Any]],
    images: list[Any],
) -> tuple[int, int]:
    """
    Backfill document_images and update document_chunks.metadata.image_ids / image_keys
    for an already-embedded document WITHOUT re-calling OpenAI embeddings.
    Returns (images_inserted, chunks_updated).
    """
    with engine.begin() as conn:
        doc_id = conn.execute(
            text(
                "SELECT id FROM documents "
                "WHERE user_id IS NULL AND visibility = 'public' AND filename = :filename"
            ),
            {"filename": filename},
        ).scalar()
        if not doc_id:
            return 0, 0
        doc_id_str = str(doc_id)

        conn.execute(
            text("DELETE FROM document_images WHERE document_id = :doc_id"),
            {"doc_id": doc_id_str},
        )
        key_to_id: dict[str, str] = {}
        for img in images:
            img_id = conn.execute(
                text(
                    "INSERT INTO document_images "
                    "(document_id, image_key, alt_text, mime_type, data_uri, size_bytes, content_hash) "
                    "VALUES (:document_id, :image_key, :alt_text, :mime_type, :data_uri, :size_bytes, :content_hash) "
                    "RETURNING id"
                ),
                {
                    "document_id": doc_id_str,
                    "image_key": img.image_key,
                    "alt_text": img.alt_text,
                    "mime_type": img.mime_type,
                    "data_uri": img.data_uri,
                    "size_bytes": img.size_bytes,
                    "content_hash": img.content_hash,
                },
            ).scalar()
            key_to_id[img.image_key] = str(img_id)

        updated = 0
        for c in chunks:
            img_keys = c["metadata"].get("image_keys", [])
            img_ids = [key_to_id[k] for k in img_keys if k in key_to_id]
            if not img_ids:
                continue
            res = conn.execute(
                text(
                    "UPDATE document_chunks "
                    "SET metadata = metadata || CAST(:patch AS jsonb) "
                    "WHERE document_id = :doc_id AND chunk_index = :chunk_index"
                ),
                {
                    "patch": json.dumps({"image_keys": img_keys, "image_ids": img_ids}),
                    "doc_id": doc_id_str,
                    "chunk_index": c["chunk_index"],
                },
            )
            updated += res.rowcount or 0

    return len(key_to_id), updated
