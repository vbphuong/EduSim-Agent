"""PostgreSQL data access helpers for EduSim-Agent MCP Server."""
from __future__ import annotations

import json
import os
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

SEEDS_DIR = Path(__file__).resolve().parent.parent / "data" / "seeds"

_ENGINE: Engine | None = None


def get_engine() -> Engine:
    global _ENGINE
    if _ENGINE is None:
        load_dotenv()
        url = os.getenv("DATABASE_URL")
        if not url:
            raise ValueError("DATABASE_URL is not set in environment.")
        _ENGINE = create_engine(url, pool_pre_ping=True)
    return _ENGINE


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


def get_image_metadata_map(image_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Return lightweight metadata (without base64 payload) for image UUIDs."""
    valid_ids = [i for i in image_ids if _is_uuid(i)]
    if not valid_ids:
        return {}
    engine = get_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, image_key, alt_text, mime_type, size_bytes "
                "FROM document_images WHERE id = ANY(CAST(:ids AS uuid[]))"
            ),
            {"ids": valid_ids},
        ).fetchall()
    return {
        str(r[0]): {
            "id": str(r[0]),
            "image_key": r[1],
            "alt_text": r[2],
            "mime_type": r[3],
            "size_bytes": r[4],
        }
        for r in rows
    }


def fetch_document_image(image_id: str) -> dict[str, Any] | None:
    """Fetch full base64 data_uri and metadata for a single document image."""
    if not _is_uuid(image_id):
        return None
    engine = get_engine()
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT id, document_id, image_key, alt_text, mime_type, data_uri, size_bytes "
                "FROM document_images WHERE id = CAST(:id AS uuid)"
            ),
            {"id": image_id},
        ).fetchone()
    if not row:
        return None
    return {
        "id": str(row[0]),
        "document_id": str(row[1]),
        "image_key": row[2],
        "alt_text": row[3],
        "mime_type": row[4],
        "data_uri": row[5],
        "size_bytes": row[6],
    }


def fetch_learner_profile(user_id: str) -> dict[str, Any] | None:
    """Fetch learner profile + session stats + weak topics from PostgreSQL."""
    if not _is_uuid(user_id):
        return None
    engine = get_engine()
    with engine.connect() as conn:
        user_row = conn.execute(
            text(
                "SELECT id, username, target_level, created_at "
                "FROM users WHERE id = CAST(:uid AS uuid)"
            ),
            {"uid": user_id},
        ).fetchone()
        if not user_row:
            return None

        stats_row = conn.execute(
            text(
                "SELECT "
                "  COUNT(DISTINCT s.id) AS total_sessions, "
                "  COUNT(DISTINCT s.id) FILTER (WHERE s.status = 'completed') AS completed_sessions, "
                "  ROUND(AVG(e.overall_score)::numeric, 2) AS avg_score "
                "FROM sessions s "
                "LEFT JOIN evaluations e ON e.session_id = s.id "
                "WHERE s.user_id = CAST(:uid AS uuid)"
            ),
            {"uid": user_id},
        ).fetchone()

    weak = fetch_weak_topics(user_id, limit=5)
    return {
        "id": str(user_row[0]),
        "username": user_row[1],
        "target_level": user_row[2],
        "created_at": user_row[3].isoformat() if user_row[3] else None,
        "total_sessions": int(stats_row[0] or 0) if stats_row else 0,
        "completed_sessions": int(stats_row[1] or 0) if stats_row else 0,
        "avg_score": float(stats_row[2]) if stats_row and stats_row[2] is not None else None,
        "top_weak_topics": weak["weak_topics"],
    }


def fetch_weak_topics(user_id: str, limit: int = 10) -> dict[str, Any]:
    """Aggregate weak topics from evaluations and pending adaptive_drills."""
    if not _is_uuid(user_id):
        return {"user_id": user_id, "error": "Invalid UUID format.", "weak_topics": [], "pending_drills": []}

    engine = get_engine()
    with engine.connect() as conn:
        eval_rows = conn.execute(
            text(
                "SELECT e.weak_topics, e.overall_score, e.created_at "
                "FROM evaluations e "
                "JOIN sessions s ON s.id = e.session_id "
                "WHERE s.user_id = CAST(:uid AS uuid) "
                "ORDER BY e.created_at DESC"
            ),
            {"uid": user_id},
        ).fetchall()

        drill_rows = conn.execute(
            text(
                "SELECT id, weak_topic, status, drill_content, updated_at "
                "FROM adaptive_drills "
                "WHERE user_id = CAST(:uid AS uuid) AND status = 'pending' "
                "ORDER BY updated_at DESC "
                "LIMIT :lim"
            ),
            {"uid": user_id, "lim": limit},
        ).fetchall()

    counts: Counter[str] = Counter()
    for (topics_json, _score, _created_at) in eval_rows:
        if isinstance(topics_json, list):
            for t in topics_json:
                if isinstance(t, str) and t.strip():
                    counts[t.strip()] += 1
                elif isinstance(t, dict) and t.get("topic"):
                    counts[str(t["topic"]).strip()] += 1

    ranked = [{"topic": topic, "occurrences": cnt} for topic, cnt in counts.most_common(limit)]
    pending_drills = [
        {
            "drill_id": str(r[0]),
            "weak_topic": r[1],
            "status": r[2],
            "drill_content": r[3],
            "updated_at": r[4].isoformat() if r[4] else None,
        }
        for r in drill_rows
    ]
    return {
        "user_id": user_id,
        "weak_topics": ranked,
        "pending_drills": pending_drills,
        "evaluation_count": len(eval_rows),
    }


def upsert_session_evaluation(
    session_id: str,
    evaluator_model: str,
    overall_score: float,
    rubric_scores: dict[str, Any] | list[Any],
    weak_topics: list[str] | None = None,
    feedback_summary: str = "",
    mark_completed: bool = True,
) -> dict[str, Any]:
    """Upsert evaluation result for (session_id, evaluator_model) and optionally close session."""
    if not _is_uuid(session_id):
        raise ValueError(f"Invalid session_id UUID: {session_id}")
    if not (0.0 <= float(overall_score) <= 5.0):
        raise ValueError(f"overall_score must be between 0 and 5, got {overall_score}")

    engine = get_engine()
    weak_list = list(weak_topics or [])
    with engine.begin() as conn:
        exists = conn.execute(
            text("SELECT id FROM sessions WHERE id = CAST(:sid AS uuid)"),
            {"sid": session_id},
        ).scalar()
        if not exists:
            raise ValueError(f"Session not found: {session_id}")

        eval_id = conn.execute(
            text(
                "INSERT INTO evaluations "
                "(session_id, evaluator_model, overall_score, rubric_scores, weak_topics, feedback_summary) "
                "VALUES (CAST(:sid AS uuid), :model, :score, CAST(:rubric AS jsonb), "
                "        CAST(:weak AS jsonb), :summary) "
                "ON CONFLICT (session_id, evaluator_model) DO UPDATE SET "
                "  overall_score = EXCLUDED.overall_score, "
                "  rubric_scores = EXCLUDED.rubric_scores, "
                "  weak_topics = EXCLUDED.weak_topics, "
                "  feedback_summary = EXCLUDED.feedback_summary, "
                "  created_at = NOW() "
                "RETURNING id"
            ),
            {
                "sid": session_id,
                "model": evaluator_model,
                "score": round(float(overall_score), 2),
                "rubric": json.dumps(rubric_scores, ensure_ascii=False),
                "weak": json.dumps(weak_list, ensure_ascii=False),
                "summary": feedback_summary,
            },
        ).scalar()

        if mark_completed:
            conn.execute(
                text(
                    "UPDATE sessions SET status = 'completed', completed_at = COALESCE(completed_at, NOW()) "
                    "WHERE id = CAST(:sid AS uuid)"
                ),
                {"sid": session_id},
            )

    return {
        "evaluation_id": str(eval_id),
        "session_id": session_id,
        "evaluator_model": evaluator_model,
        "overall_score": round(float(overall_score), 2),
        "weak_topics": weak_list,
        "session_status": "completed" if mark_completed else "unchanged",
    }


def fetch_scenario(scenario_id: str) -> dict[str, Any] | None:
    """
    Resolve a scenario by:
      1. Seed JSON filename slug (data/seeds/<scenario_id>.json)
      2. PostgreSQL scenarios.id UUID
      3. PostgreSQL scenarios.rubric_schema->>'scenario_id'
    """
    # 1. Try local seed JSON first (fast & authoritative for Group 2)
    seed_path = SEEDS_DIR / f"{scenario_id}.json"
    if seed_path.exists():
        data = json.loads(seed_path.read_text(encoding="utf-8"))
        # Attach DB UUID if synced
        try:
            engine = get_engine()
            with engine.connect() as conn:
                row = conn.execute(
                    text(
                        "SELECT id, source_doc_ids FROM scenarios "
                        "WHERE rubric_schema->>'scenario_id' = :sid LIMIT 1"
                    ),
                    {"sid": scenario_id},
                ).fetchone()
            if row:
                data["db_id"] = str(row[0])
                data["source_doc_ids"] = row[1]
        except Exception:
            pass
        return data

    # 2. Try PostgreSQL lookup
    engine = get_engine()
    with engine.connect() as conn:
        if _is_uuid(scenario_id):
            row = conn.execute(
                text(
                    "SELECT id, title, topic, difficulty, prompt_context, rubric_schema, source_doc_ids "
                    "FROM scenarios WHERE id = CAST(:id AS uuid)"
                ),
                {"id": scenario_id},
            ).fetchone()
        else:
            row = conn.execute(
                text(
                    "SELECT id, title, topic, difficulty, prompt_context, rubric_schema, source_doc_ids "
                    "FROM scenarios WHERE rubric_schema->>'scenario_id' = :sid LIMIT 1"
                ),
                {"sid": scenario_id},
            ).fetchone()

    if not row:
        return None

    rubric = row[5] or {}
    return {
        "db_id": str(row[0]),
        "scenario_id": rubric.get("scenario_id") or str(row[0]),
        "title": row[1],
        "topic": row[2],
        "difficulty": row[3],
        "prompt_context": row[4],
        "persona": rubric.get("persona", {}),
        "objectives": rubric.get("objectives", []),
        "expected_key_points": rubric.get("expected_key_points", []),
        "source_docs": rubric.get("source_docs", []),
        "source_doc_ids": row[6] or [],
        "rubric_schema": {
            "scale": rubric.get("scale", "1-5"),
            "criteria": rubric.get("criteria", []),
        },
    }


def list_all_scenarios(topic: str | None = None, difficulty: str | None = None) -> list[dict[str, Any]]:
    """List available scenarios from PostgreSQL with optional topic/difficulty filter."""
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if topic:
        clauses.append("topic = :topic")
        params["topic"] = topic
    if difficulty:
        clauses.append("LOWER(difficulty) = LOWER(:difficulty)")
        params["difficulty"] = difficulty
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    engine = get_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                f"SELECT id, title, topic, difficulty, rubric_schema->>'scenario_id' AS slug "
                f"FROM scenarios {where} ORDER BY topic, difficulty, title"
            ),
            params,
        ).fetchall()

    return [
        {
            "db_id": str(r[0]),
            "scenario_id": r[4] or str(r[0]),
            "title": r[1],
            "topic": r[2],
            "difficulty": r[3],
        }
        for r in rows
    ]
