#!/usr/bin/env python3
"""
EduSim-Agent Custom MCP Server built with FastMCP.

Exposes:
  Tools:
    - search_knowledge_base(query, top_k, topic, difficulty)
    - get_document_image(image_id)
    - save_session_evaluation(session_id, evaluator_model, overall_score, rubric_scores, weak_topics, feedback_summary)
    - get_weak_topics(user_id, limit)
    - list_scenarios(topic, difficulty)
  Resources:
    - learner://profile/{user_id}
    - curriculum://rubric/{scenario_id}
  Prompts:
    - roleplay_system_prompt(scenario_id, target_level, learner_weak_topics)
    - evaluator_prompt(scenario_id, transcript)

Usage:
  Stdio (default, for MCP Inspector / Claude Desktop / Cursor):
    python -m mcp_server.server
  Streamable HTTP:
    python -m mcp_server.server --transport http --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import argparse
import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from mcp_server.db import (
    fetch_document_image,
    fetch_learner_profile,
    fetch_scenario,
    fetch_weak_topics,
    list_all_scenarios,
    upsert_session_evaluation,
)
from mcp_server.prompts import build_evaluator_prompt, build_roleplay_system_prompt
from mcp_server.rag import hybrid_search

mcp = FastMCP(
    "EduSim-Agent",
    instructions=(
        "Custom MCP Server for System Design interview simulation and adaptive learning. "
        "Provides Hybrid RAG search (pgvector + PostgreSQL FTS + RRF) over the indexed corpus, "
        "on-demand diagram image retrieval, learner profile/weak-topic tracking, and scenario rubrics."
    ),
)


# ---------------------------------------------------------------------------
# TOOLS
# ---------------------------------------------------------------------------
@mcp.tool()
def search_knowledge_base(
    query: str,
    top_k: int = 5,
    topic: str | None = None,
    difficulty: str | None = None,
) -> dict[str, Any]:
    """
    Search the System Design knowledge base using Hybrid RAG (Vector + FTS + RRF).

    Returns ranked chunks with source citations and lightweight image metadata
    (`id`, `image_key`, `alt_text`, `mime_type`, `size_bytes`).
    Use `get_document_image(image_id)` to fetch a diagram's full base64 data URI.
    """
    hits = hybrid_search(query=query, top_k=top_k, topic=topic, difficulty=difficulty)
    return {
        "query": query,
        "filters": {"topic": topic, "difficulty": difficulty},
        "count": len(hits),
        "results": hits,
    }


@mcp.tool()
def get_document_image(image_id: str) -> dict[str, Any]:
    """
    Fetch the original base64 image data URI from `document_images` by image UUID.
    """
    img = fetch_document_image(image_id)
    if not img:
        return {"found": False, "image_id": image_id, "error": "Image not found."}
    return {"found": True, **img}


@mcp.tool()
def save_session_evaluation(
    session_id: str,
    evaluator_model: str,
    overall_score: float,
    rubric_scores: dict[str, Any],
    weak_topics: list[str] | None = None,
    feedback_summary: str = "",
) -> dict[str, Any]:
    """
    Save or update an Evaluator Agent grading result for an interview session in PostgreSQL.
    Marks the session as `completed` automatically.
    """
    return upsert_session_evaluation(
        session_id=session_id,
        evaluator_model=evaluator_model,
        overall_score=overall_score,
        rubric_scores=rubric_scores,
        weak_topics=weak_topics,
        feedback_summary=feedback_summary,
        mark_completed=True,
    )


@mcp.tool()
def get_weak_topics(user_id: str, limit: int = 10) -> dict[str, Any]:
    """
    Retrieve aggregated weak topics and pending adaptive drills for a learner UUID.
    """
    return fetch_weak_topics(user_id=user_id, limit=limit)


@mcp.tool()
def list_scenarios(
    topic: str | None = None,
    difficulty: str | None = None,
) -> dict[str, Any]:
    """
    List available System Design interview scenarios from PostgreSQL.
    """
    items = list_all_scenarios(topic=topic, difficulty=difficulty)
    return {"count": len(items), "scenarios": items}


# ---------------------------------------------------------------------------
# RESOURCES
# ---------------------------------------------------------------------------
@mcp.resource("learner://profile/{user_id}")
def learner_profile_resource(user_id: str) -> str:
    """Return a learner's profile, session stats, and top weak topics as JSON."""
    profile = fetch_learner_profile(user_id)
    if not profile:
        return json.dumps({"found": False, "user_id": user_id, "error": "Learner not found."}, indent=2)
    return json.dumps({"found": True, **profile}, indent=2, ensure_ascii=False)


@mcp.resource("curriculum://rubric/{scenario_id}")
def curriculum_rubric_resource(scenario_id: str) -> str:
    """Return a scenario and its 1-5 grading rubric from data/seeds/ or PostgreSQL as JSON."""
    scenario = fetch_scenario(scenario_id)
    if not scenario:
        return json.dumps({"found": False, "scenario_id": scenario_id, "error": "Scenario not found."}, indent=2)
    return json.dumps({"found": True, **scenario}, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# PROMPTS
# ---------------------------------------------------------------------------
@mcp.prompt()
def roleplay_system_prompt(
    scenario_id: str,
    target_level: str = "Mid",
    learner_weak_topics: str = "",
) -> str:
    """Build the English System Design interviewer role-play system prompt for a scenario."""
    scenario = fetch_scenario(scenario_id)
    if not scenario:
        return f"Scenario '{scenario_id}' not found. Call list_scenarios() to inspect valid IDs."
    return build_roleplay_system_prompt(
        scenario=scenario,
        target_level=target_level,
        learner_weak_topics=learner_weak_topics,
    )


@mcp.prompt()
def evaluator_prompt(scenario_id: str, transcript: str) -> str:
    """Build the English rubric-based evaluation prompt for grading an interview transcript."""
    scenario = fetch_scenario(scenario_id)
    if not scenario:
        return f"Scenario '{scenario_id}' not found. Call list_scenarios() to inspect valid IDs."
    return build_evaluator_prompt(scenario=scenario, transcript=transcript)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run EduSim-Agent FastMCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default="stdio",
        help="MCP transport protocol (default: stdio)",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.transport == "http":
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
