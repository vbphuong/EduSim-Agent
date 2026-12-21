"""PostgreSQL session/message/adaptive_drill persistence helper for Phase 3 CLI & Graph."""
from __future__ import annotations

import json
import os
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


def get_or_create_user(username: str, target_level: str = "Mid") -> dict[str, Any]:
    engine = get_engine()
    with engine.begin() as conn:
        row = conn.execute(
            text("SELECT id, username, target_level FROM users WHERE username = :u"),
            {"u": username},
        ).fetchone()
        if row:
            return {"id": str(row[0]), "username": row[1], "target_level": row[2]}

        row = conn.execute(
            text(
                "INSERT INTO users (username, target_level) "
                "VALUES (:u, :lvl) RETURNING id, username, target_level"
            ),
            {"u": username, "lvl": target_level},
        ).fetchone()
        return {"id": str(row[0]), "username": row[1], "target_level": row[2]}


def create_session(user_id: str, scenario_slug: str) -> str:
    engine = get_engine()
    with engine.begin() as conn:
        scenario_uuid = conn.execute(
            text("SELECT id FROM scenarios WHERE rubric_schema->>'scenario_id' = :slug LIMIT 1"),
            {"slug": scenario_slug},
        ).scalar()
        if not scenario_uuid:
            raise ValueError(f"Scenario not found in DB for slug: {scenario_slug}")

        session_id = conn.execute(
            text(
                "INSERT INTO sessions (user_id, scenario_id, status) "
                "VALUES (CAST(:uid AS uuid), CAST(:sid AS uuid), 'in_progress') "
                "RETURNING id"
            ),
            {"uid": user_id, "sid": str(scenario_uuid)},
        ).scalar()
        return str(session_id)


def save_message(session_id: str, role: str, content: str, turn_index: int) -> None:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO messages (session_id, role, content, turn_index) "
                "VALUES (CAST(:sid AS uuid), :role, :content, :idx)"
            ),
            {"sid": session_id, "role": role, "content": content, "idx": turn_index},
        )


def save_adaptive_drills(
    user_id: str,
    session_id: str,
    drills: list[dict[str, Any]],
) -> list[str]:
    if not drills:
        return []
    engine = get_engine()
    ids: list[str] = []
    with engine.begin() as conn:
        for d in drills:
            did = conn.execute(
                text(
                    "INSERT INTO adaptive_drills (user_id, session_id, weak_topic, drill_content, status) "
                    "VALUES (CAST(:uid AS uuid), CAST(:sid AS uuid), :topic, CAST(:content AS jsonb), 'pending') "
                    "RETURNING id"
                ),
                {
                    "uid": user_id,
                    "sid": session_id,
                    "topic": d.get("weak_topic", "general")[:150],
                    "content": json.dumps(d, ensure_ascii=False),
                },
            ).scalar()
            ids.append(str(did))
    return ids
