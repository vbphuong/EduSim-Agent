"""PostgreSQL data access layer for EduSim-Agent FastAPI Backend."""
from __future__ import annotations

import json
import os
import re
import uuid
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

_ENGINE: Engine | None = None


def get_engine() -> Engine:
    global _ENGINE
    if _ENGINE is None:
        load_dotenv()
        url = os.getenv("DATABASE_URL")
        if not url:
            raise ValueError("DATABASE_URL is not set.")
        _ENGINE = create_engine(url, pool_pre_ping=True)
    return _ENGINE


def _row_to_user(row: Any) -> dict[str, Any]:
    return {
        "id": str(row[0]),
        "username": row[1],
        "email": row[2],
        "display_name": row[3] or row[1],
        "auth_provider": row[4],
        "avatar_url": row[5],
        "target_level": row[6],
        "created_at": row[7].isoformat() if row[7] else None,
    }


def get_user_by_id(user_id: str) -> dict[str, Any] | None:
    try:
        uuid.UUID(str(user_id))
    except (ValueError, TypeError):
        return None
    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                "SELECT id, username, email, display_name, auth_provider, avatar_url, target_level, created_at "
                "FROM users WHERE id = CAST(:uid AS uuid)"
            ),
            {"uid": user_id},
        ).fetchone()
    return _row_to_user(row) if row else None


def get_user_auth_by_identifier(identifier: str) -> tuple[dict[str, Any], str | None] | None:
    ident = identifier.strip().lower()
    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                "SELECT id, username, email, display_name, auth_provider, avatar_url, target_level, created_at, password_hash "
                "FROM users WHERE LOWER(email) = :ident OR LOWER(username) = :ident LIMIT 1"
            ),
            {"ident": ident},
        ).fetchone()
    if not row:
        return None
    return _row_to_user(row), row[8]


def create_local_user(
    username: str,
    email: str,
    password_hash: str,
    display_name: str | None = None,
    target_level: str = "Mid",
) -> dict[str, Any]:
    clean_email = email.strip().lower()
    clean_user = re.sub(r"[^a-zA-Z0-9_.-]+", "_", username.strip())[:80]
    with get_engine().begin() as conn:
        exists = conn.execute(
            text("SELECT id FROM users WHERE LOWER(email) = :e OR LOWER(username) = :u LIMIT 1"),
            {"e": clean_email, "u": clean_user.lower()},
        ).scalar()
        if exists:
            raise ValueError("An account with that email or username already exists.")
        row = conn.execute(
            text(
                "INSERT INTO users (username, email, display_name, password_hash, auth_provider, target_level) "
                "VALUES (:u, :e, :dn, :ph, 'local', :lvl) "
                "RETURNING id, username, email, display_name, auth_provider, avatar_url, target_level, created_at"
            ),
            {
                "u": clean_user,
                "e": clean_email,
                "dn": (display_name or clean_user).strip()[:150],
                "ph": password_hash,
                "lvl": target_level,
            },
        ).fetchone()
    return _row_to_user(row)


def upsert_google_user(
    google_sub: str,
    email: str,
    display_name: str | None = None,
    avatar_url: str | None = None,
) -> dict[str, Any]:
    clean_email = email.strip().lower()
    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                "SELECT id, username, email, display_name, auth_provider, avatar_url, target_level, created_at "
                "FROM users WHERE google_sub = :sub OR LOWER(email) = :e LIMIT 1"
            ),
            {"sub": google_sub, "e": clean_email},
        ).fetchone()
        if row:
            updated = conn.execute(
                text(
                    "UPDATE users SET "
                    "  google_sub = COALESCE(google_sub, :sub), "
                    "  email = COALESCE(email, :e), "
                    "  display_name = COALESCE(:dn, display_name), "
                    "  avatar_url = COALESCE(:av, avatar_url) "
                    "WHERE id = :id "
                    "RETURNING id, username, email, display_name, auth_provider, avatar_url, target_level, created_at"
                ),
                {"id": row[0], "sub": google_sub, "e": clean_email, "dn": display_name, "av": avatar_url},
            ).fetchone()
            return _row_to_user(updated)

        base_username = re.sub(r"[^a-zA-Z0-9_.-]+", "_", clean_email.split("@")[0])[:60] or "learner"
        candidate = base_username
        suffix = 1
        while conn.execute(
            text("SELECT 1 FROM users WHERE LOWER(username) = :u"),
            {"u": candidate.lower()},
        ).scalar():
            suffix += 1
            candidate = f"{base_username}_{suffix}"

        created = conn.execute(
            text(
                "INSERT INTO users (username, email, display_name, auth_provider, google_sub, avatar_url, target_level) "
                "VALUES (:u, :e, :dn, 'google', :sub, :av, 'Mid') "
                "RETURNING id, username, email, display_name, auth_provider, avatar_url, target_level, created_at"
            ),
            {
                "u": candidate,
                "e": clean_email,
                "dn": (display_name or candidate)[:150],
                "sub": google_sub,
                "av": avatar_url,
            },
        ).fetchone()
    return _row_to_user(created)


def update_user_level(user_id: str, target_level: str) -> dict[str, Any] | None:
    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                "UPDATE users SET target_level = :lvl "
                "WHERE id = CAST(:uid AS uuid) "
                "RETURNING id, username, email, display_name, auth_provider, avatar_url, target_level, created_at"
            ),
            {"uid": user_id, "lvl": target_level},
        ).fetchone()
    return _row_to_user(row) if row else None


def get_scenarios_list(topic: str | None = None, difficulty: str | None = None) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if topic:
        clauses.append("topic = :topic")
        params["topic"] = topic
    if difficulty:
        clauses.append("LOWER(difficulty) = LOWER(:difficulty)")
        params["difficulty"] = difficulty
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                f"SELECT id, title, topic, difficulty, prompt_context, rubric_schema, source_doc_ids "
                f"FROM scenarios {where} ORDER BY topic, difficulty, title"
            ),
            params,
        ).fetchall()
    return [
        {
            "db_id": str(r[0]),
            "scenario_id": (r[5] or {}).get("scenario_id") or str(r[0]),
            "title": r[1],
            "topic": r[2],
            "difficulty": r[3],
            "prompt_context": r[4],
            "criteria": (r[5] or {}).get("criteria", []),
            "objectives": (r[5] or {}).get("objectives", []),
            "source_docs": (r[5] or {}).get("source_docs", []),
            "source_doc_ids": r[6] or [],
        }
        for r in rows
    ]


def get_user_sessions(user_id: str) -> list[dict[str, Any]]:
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                "SELECT s.id, s.status, s.started_at, s.completed_at, "
                "       sc.title, sc.topic, sc.difficulty, sc.rubric_schema->>'scenario_id' AS slug, "
                "       e.overall_score, e.evaluator_model, e.weak_topics, e.feedback_summary "
                "FROM sessions s "
                "JOIN scenarios sc ON sc.id = s.scenario_id "
                "LEFT JOIN LATERAL ("
                "  SELECT overall_score, evaluator_model, weak_topics, feedback_summary "
                "  FROM evaluations WHERE session_id = s.id ORDER BY created_at DESC LIMIT 1"
                ") e ON TRUE "
                "WHERE s.user_id = CAST(:uid AS uuid) "
                "ORDER BY s.started_at DESC"
            ),
            {"uid": user_id},
        ).fetchall()
    return [
        {
            "session_id": str(r[0]),
            "status": r[1],
            "started_at": r[2].isoformat() if r[2] else None,
            "completed_at": r[3].isoformat() if r[3] else None,
            "scenario_title": r[4],
            "topic": r[5],
            "difficulty": r[6],
            "scenario_id": r[7],
            "overall_score": float(r[8]) if r[8] is not None else None,
            "evaluator_model": r[9],
            "weak_topics": r[10] or [],
            "feedback_summary": r[11],
        }
        for r in rows
    ]


def get_session_detail(session_id: str, user_id: str) -> dict[str, Any] | None:
    try:
        uuid.UUID(session_id)
    except (ValueError, TypeError):
        return None
    with get_engine().connect() as conn:
        srow = conn.execute(
            text(
                "SELECT s.id, s.status, s.started_at, s.completed_at, "
                "       sc.title, sc.topic, sc.difficulty, sc.prompt_context, sc.rubric_schema "
                "FROM sessions s "
                "JOIN scenarios sc ON sc.id = s.scenario_id "
                "WHERE s.id = CAST(:sid AS uuid) AND s.user_id = CAST(:uid AS uuid)"
            ),
            {"sid": session_id, "uid": user_id},
        ).fetchone()
        if not srow:
            return None
        msgs = conn.execute(
            text(
                "SELECT role, content, turn_index, created_at "
                "FROM messages WHERE session_id = CAST(:sid AS uuid) ORDER BY turn_index"
            ),
            {"sid": session_id},
        ).fetchall()
        ev = conn.execute(
            text(
                "SELECT overall_score, rubric_scores, weak_topics, feedback_summary, evaluator_model, created_at "
                "FROM evaluations WHERE session_id = CAST(:sid AS uuid) ORDER BY created_at DESC LIMIT 1"
            ),
            {"sid": session_id},
        ).fetchone()

    rubric = srow[8] or {}
    return {
        "session_id": str(srow[0]),
        "status": srow[1],
        "started_at": srow[2].isoformat() if srow[2] else None,
        "completed_at": srow[3].isoformat() if srow[3] else None,
        "scenario": {
            "scenario_id": rubric.get("scenario_id"),
            "title": srow[4],
            "topic": srow[5],
            "difficulty": srow[6],
            "prompt_context": srow[7],
            "objectives": rubric.get("objectives", []),
            "criteria": rubric.get("criteria", []),
        },
        "messages": [
            {
                "role": m[0],
                "content": m[1],
                "turn_index": m[2],
                "created_at": m[3].isoformat() if m[3] else None,
            }
            for m in msgs
        ],
        "evaluation": (
            {
                "overall_score": float(ev[0]),
                "rubric_scores": ev[1],
                "weak_topics": ev[2] or [],
                "feedback_summary": ev[3],
                "evaluator_model": ev[4],
                "created_at": ev[5].isoformat() if ev[5] else None,
            }
            if ev
            else None
        ),
    }


def get_user_drills(user_id: str) -> list[dict[str, Any]]:
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, session_id, weak_topic, drill_content, status, updated_at "
                "FROM adaptive_drills "
                "WHERE user_id = CAST(:uid AS uuid) "
                "ORDER BY status ASC, updated_at DESC"
            ),
            {"uid": user_id},
        ).fetchall()
    return [
        {
            "drill_id": str(r[0]),
            "session_id": str(r[1]) if r[1] else None,
            "weak_topic": r[2],
            "drill_content": r[3] or {},
            "status": r[4],
            "updated_at": r[5].isoformat() if r[5] else None,
        }
        for r in rows
    ]


def toggle_drill_status(drill_id: str, user_id: str, status_val: str) -> dict[str, Any] | None:
    try:
        uuid.UUID(drill_id)
    except (ValueError, TypeError):
        return None
    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                "UPDATE adaptive_drills SET status = :st, updated_at = NOW() "
                "WHERE id = CAST(:did AS uuid) AND user_id = CAST(:uid AS uuid) "
                "RETURNING id, status, updated_at"
            ),
            {"did": drill_id, "uid": user_id, "st": status_val},
        ).fetchone()
    if not row:
        return None
    return {"drill_id": str(row[0]), "status": row[1], "updated_at": row[2].isoformat() if row[2] else None}
