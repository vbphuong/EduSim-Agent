"""LangGraph state definition for EduSim-Agent."""
from __future__ import annotations

from typing import Any, Literal, TypedDict


class ConversationTurn(TypedDict):
    role: Literal["user", "simulator", "system"]
    content: str


class SimulationState(TypedDict, total=False):
    # Identity & session metadata
    user_id: str
    username: str
    target_level: Literal["Junior", "Mid", "Senior"]
    session_id: str
    scenario_id: str
    topic_filter: str | None
    difficulty_filter: str | None

    # Content Agent outputs
    scenario: dict[str, Any]
    roleplay_system_prompt: str
    retrieved_context: list[dict[str, Any]]

    # Simulator Agent state
    messages: list[ConversationTurn]
    latest_user_input: str | None
    turn_count: int
    max_turns: int
    end_session: bool
    guardrail_triggered: bool

    # Evaluator Agent & Adaptive Drill outputs
    evaluation: dict[str, Any] | None
    saved_evaluation_receipt: dict[str, Any] | None
    adaptive_drills: list[dict[str, Any]]
    weak_topics_history: dict[str, Any]

    # Observability / trace log
    mcp_tool_calls: list[dict[str, Any]]
    stage: Literal["content", "simulate", "evaluate", "done"]
