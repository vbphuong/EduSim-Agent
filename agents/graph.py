"""Compiled LangGraph StateGraph wiring Content, Simulator, Evaluator, and Drill nodes."""
from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agents.mcp_client import EduSimMCPBridge
from agents.nodes import (
    make_content_node,
    make_drill_node,
    make_evaluator_node,
    make_simulator_node,
)
from agents.state import SimulationState


def _route_after_start(state: SimulationState) -> str:
    """Resume directly at the active stage for multi-turn human-in-the-loop loops."""
    stage = state.get("stage", "content")
    if stage == "evaluate" or state.get("end_session"):
        return "evaluator"
    if stage == "simulate" and state.get("roleplay_system_prompt"):
        return "simulator"
    return "content"


def build_edusim_graph(mcp: EduSimMCPBridge):
    """
    Build the EduSim-Agent Multi-Agent LangGraph StateGraph:
      START -> (content | simulator | evaluator)
      content -> simulator -> END (paused for human turn)
      evaluator -> drill -> END
    """
    builder = StateGraph(SimulationState)
    builder.add_node("content", make_content_node(mcp))
    builder.add_node("simulator", make_simulator_node(mcp))
    builder.add_node("evaluator", make_evaluator_node(mcp))
    builder.add_node("drill", make_drill_node(mcp))

    builder.add_conditional_edges(
        START,
        _route_after_start,
        {
            "content": "content",
            "simulator": "simulator",
            "evaluator": "evaluator",
        },
    )
    builder.add_edge("content", "simulator")
    builder.add_edge("simulator", END)
    builder.add_edge("evaluator", "drill")
    builder.add_edge("drill", END)

    return builder.compile(checkpointer=MemorySaver())
