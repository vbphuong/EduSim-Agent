"""Hybrid RAG search: pgvector cosine similarity + PostgreSQL FTS fused via RRF."""
from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI
from sqlalchemy import text

from mcp_server.db import get_engine, get_image_metadata_map

_OPENAI_CLIENT: OpenAI | None = None
_EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")


def _get_openai() -> OpenAI:
    global _OPENAI_CLIENT
    if _OPENAI_CLIENT is None:
        load_dotenv()
        _OPENAI_CLIENT = OpenAI()
    return _OPENAI_CLIENT


def _embed_query(query: str) -> str:
    client = _get_openai()
    model = os.getenv("EMBEDDING_MODEL", _EMBEDDING_MODEL)
    vec = client.embeddings.create(model=model, input=[query]).data[0].embedding
    return "[" + ",".join(f"{x:.8f}" for x in vec) + "]"


def hybrid_search(
    query: str,
    top_k: int = 5,
    topic: str | None = None,
    difficulty: str | None = None,
    candidate_k: int = 20,
    rrf_k: int = 60,
) -> list[dict[str, Any]]:
    """
    Run Hybrid Search over PostgreSQL document_chunks:
      1. Dense vector search (pgvector HNSW cosine distance)
      2. Sparse keyword search (PostgreSQL tsvector GIN / ts_rank_cd)
      3. Reciprocal Rank Fusion (RRF)
    Returns top_k chunks with lightweight image metadata (no raw base64 bloat).
    """
    query = query.strip()
    if not query:
        return []

    top_k = max(1, min(int(top_k), 20))
    candidate_k = max(top_k * 2, candidate_k)
    qvec = _embed_query(query)

    filters: list[str] = ["d.status = 'ready'", "d.visibility = 'public'"]
    params: dict[str, Any] = {
        "qvec": qvec,
        "query": query,
        "cand_k": candidate_k,
    }
    if topic:
        filters.append("c.metadata->>'topic' = :topic")
        params["topic"] = topic
    if difficulty:
        filters.append("LOWER(c.metadata->>'difficulty') = LOWER(:difficulty)")
        params["difficulty"] = difficulty

    where_sql = " AND ".join(filters)

    sql = text(
        f"""
        WITH vec_hits AS (
            SELECT c.id,
                   ROW_NUMBER() OVER (ORDER BY c.embedding <=> CAST(:qvec AS vector)) AS rank_v,
                   (1 - (c.embedding <=> CAST(:qvec AS vector))) AS cosine_sim
            FROM document_chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE {where_sql}
            ORDER BY c.embedding <=> CAST(:qvec AS vector)
            LIMIT :cand_k
        ),
        fts_hits AS (
            SELECT c.id,
                   ROW_NUMBER() OVER (ORDER BY ts_rank_cd(c.fts, websearch_to_tsquery('english', :query)) DESC) AS rank_f,
                   ts_rank_cd(c.fts, websearch_to_tsquery('english', :query)) AS fts_score
            FROM document_chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE {where_sql}
              AND c.fts @@ websearch_to_tsquery('english', :query)
            ORDER BY fts_score DESC
            LIMIT :cand_k
        ),
        fused AS (
            SELECT COALESCE(v.id, f.id) AS id,
                   v.rank_v,
                   v.cosine_sim,
                   f.rank_f,
                   f.fts_score,
                   (COALESCE(1.0 / (:rrf_k + v.rank_v), 0.0) +
                    COALESCE(1.0 / (:rrf_k + f.rank_f), 0.0)) AS rrf_score
            FROM vec_hits v
            FULL OUTER JOIN fts_hits f ON v.id = f.id
        )
        SELECT c.id,
               c.document_id,
               c.chunk_index,
               c.content,
               c.metadata,
               fu.rrf_score,
               fu.cosine_sim,
               fu.fts_score,
               fu.rank_v,
               fu.rank_f
        FROM fused fu
        JOIN document_chunks c ON c.id = fu.id
        ORDER BY fu.rrf_score DESC
        LIMIT :top_k
        """
    )

    params["rrf_k"] = rrf_k
    params["top_k"] = top_k

    engine = get_engine()
    with engine.connect() as conn:
        rows = conn.execute(sql, params).fetchall()

    # Batch-fetch lightweight image metadata for all linked image UUIDs
    all_image_ids: list[str] = []
    for r in rows:
        meta = r[4] or {}
        for img_id in meta.get("image_ids", []):
            all_image_ids.append(str(img_id))
    img_meta_map = get_image_metadata_map(list(dict.fromkeys(all_image_ids)))

    results: list[dict[str, Any]] = []
    for r in rows:
        meta = r[4] or {}
        linked_imgs = [img_meta_map[iid] for iid in meta.get("image_ids", []) if iid in img_meta_map]
        results.append(
            {
                "chunk_id": meta.get("chunk_id") or str(r[0]),
                "db_chunk_id": int(r[0]),
                "document_id": str(r[1]),
                "chunk_index": int(r[2]),
                "topic": meta.get("topic"),
                "difficulty": meta.get("difficulty"),
                "title": meta.get("title"),
                "source": meta.get("source"),
                "section_title": meta.get("section_title"),
                "content": r[3],
                "scores": {
                    "rrf": round(float(r[5]), 6),
                    "cosine_sim": round(float(r[6]), 4) if r[6] is not None else None,
                    "fts_rank_score": round(float(r[7]), 4) if r[7] is not None else None,
                    "vector_rank": int(r[8]) if r[8] is not None else None,
                    "fts_rank": int(r[9]) if r[9] is not None else None,
                },
                "images": linked_imgs,
            }
        )
    return results
