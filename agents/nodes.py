"""LangGraph node factories for Content, Simulator, Evaluator, and Adaptive Drill Agents."""
from __future__ import annotations

import json
from typing import Any, Callable

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from agents.config import DEFAULT_EVALUATOR_MODEL, get_llm
from agents.guardrails import SAFE_REDIRECT_REPLY, check_candidate_input
from agents.mcp_client import EduSimMCPBridge
from agents.schemas import AdaptiveDrillPlan, EvaluationResult
from agents.session_store import save_adaptive_drills, save_message
from agents.state import ConversationTurn, SimulationState


def _log_mcp(state: SimulationState, kind: str, name: str, summary: str) -> list[dict[str, Any]]:
    logs = list(state.get("mcp_tool_calls", []))
    logs.append({"kind": kind, "name": name, "summary": summary})
    return logs


def make_content_node(mcp: EduSimMCPBridge) -> Callable[[SimulationState], Any]:
    """
    Content Agent:
      1. Lists scenarios / fetches rubric resource from MCP Server.
      2. Retrieves grounding chunks via MCP Tool `search_knowledge_base`.
      3. Fetches learner weak topics via MCP Tool `get_weak_topics`.
      4. Loads `roleplay_system_prompt` from MCP Prompts.
    """

    async def content_node(state: SimulationState) -> dict[str, Any]:
        logs = list(state.get("mcp_tool_calls", []))
        scenario_id = state.get("scenario_id")

        if not scenario_id:
            listing = await mcp.call_tool(
                "list_scenarios",
                {
                    "topic": state.get("topic_filter"),
                    "difficulty": state.get("difficulty_filter") or state.get("target_level"),
                },
            )
            logs.append({
                "kind": "tool",
                "name": "list_scenarios",
                "summary": f"Found {listing.get('count', 0)} scenarios",
            })
            scenarios = listing.get("scenarios", [])
            if not scenarios:
                listing = await mcp.call_tool("list_scenarios", {})
                scenarios = listing.get("scenarios", [])
            scenario_id = scenarios[0]["scenario_id"]

        scenario = await mcp.read_resource(f"curriculum://rubric/{scenario_id}")
        logs.append({
            "kind": "resource",
            "name": f"curriculum://rubric/{scenario_id}",
            "summary": f"Loaded '{scenario.get('title')}'",
        })

        # Retrieve grounding snippets from Hybrid RAG
        rag_query = f"{scenario.get('title', '')} {scenario.get('topic', '')}"
        rag_res = await mcp.call_tool(
            "search_knowledge_base",
            {"query": rag_query, "top_k": 3, "topic": scenario.get("topic")},
        )
        retrieved = rag_res.get("results", [])
        logs.append({
            "kind": "tool",
            "name": "search_knowledge_base",
            "summary": f"Retrieved {len(retrieved)} chunks for topic '{scenario.get('topic')}'",
        })

        # Fetch learner weak topics history if user_id is present
        weak_summary = ""
        weak_data: dict[str, Any] = {}
        user_id = state.get("user_id")
        if user_id:
            weak_data = await mcp.call_tool("get_weak_topics", {"user_id": user_id, "limit": 5})
            topics = [w["topic"] for w in weak_data.get("weak_topics", [])]
            weak_summary = ", ".join(topics)
            logs.append({
                "kind": "tool",
                "name": "get_weak_topics",
                "summary": f"{len(topics)} weak topics found",
            })

        # Load ready-to-use system prompt from MCP Prompts
        sys_prompt = await mcp.get_prompt(
            "roleplay_system_prompt",
            {
                "scenario_id": scenario_id,
                "target_level": state.get("target_level", "Mid"),
                "learner_weak_topics": weak_summary,
            },
        )
        logs.append({
            "kind": "prompt",
            "name": "roleplay_system_prompt",
            "summary": f"Rendered {len(sys_prompt)} chars",
        })

        return {
            "scenario_id": scenario_id,
            "scenario": scenario,
            "retrieved_context": retrieved,
            "roleplay_system_prompt": sys_prompt,
            "weak_topics_history": weak_data,
            "messages": list(state.get("messages", [])),
            "turn_count": state.get("turn_count", 0),
            "max_turns": state.get("max_turns", 6),
            "end_session": False,
            "guardrail_triggered": False,
            "mcp_tool_calls": logs,
            "stage": "simulate",
        }

    return content_node


def make_simulator_node(mcp: EduSimMCPBridge) -> Callable[[SimulationState], Any]:
    """
    Simulator Agent:
      - Runs guardrail check on latest candidate input.
      - Uses MCP `roleplay_system_prompt` + retrieved RAG context for grounded multi-turn role-play.
      - Persists turns into PostgreSQL `messages`.
    """
    llm = get_llm(temperature=0.4)

    async def simulator_node(state: SimulationState) -> dict[str, Any]:
        logs = list(state.get("mcp_tool_calls", []))
        messages: list[ConversationTurn] = list(state.get("messages", []))
        turn_count = int(state.get("turn_count", 0))
        session_id = state.get("session_id")
        latest_input = state.get("latest_user_input")

        # Validate candidate input with guardrails (skip on opening turn)
        guardrail_triggered = False
        if latest_input is not None:
            check = check_candidate_input(latest_input)
            if not check.allowed:
                guardrail_triggered = True
                user_turn_idx = len(messages)
                messages.append({"role": "user", "content": latest_input})
                messages.append({"role": "simulator", "content": SAFE_REDIRECT_REPLY})
                if session_id:
                    save_message(session_id, "user", latest_input, user_turn_idx)
                    save_message(session_id, "simulator", SAFE_REDIRECT_REPLY, user_turn_idx + 1)
                return {
                    "messages": messages,
                    "latest_user_input": None,
                    "turn_count": turn_count + 1,
                    "guardrail_triggered": True,
                    "mcp_tool_calls": logs,
                    "stage": "simulate",
                }
            user_turn_idx = len(messages)
            messages.append({"role": "user", "content": check.sanitized_text})
            if session_id:
                save_message(session_id, "user", check.sanitized_text, user_turn_idx)
            turn_count += 1

        # Grounded RAG lookup on candidate's latest technical answer
        rag_note = ""
        if latest_input:
            rag_res = await mcp.call_tool(
                "search_knowledge_base",
                {"query": latest_input, "top_k": 2, "topic": state.get("scenario", {}).get("topic")},
            )
            hits = rag_res.get("results", [])
            logs.append({
                "kind": "tool",
                "name": "search_knowledge_base",
                "summary": f"Turn {turn_count}: {len(hits)} grounding chunks",
            })
            if hits:
                snippets = "\n".join(
                    f"- ({h.get('section_title')}): {h.get('content', '')[:350]}"
                    for h in hits
                )
                rag_note = f"\n\n[Internal Grounding Context — do not quote verbatim]\n{snippets}"

        lc_messages: list[Any] = [
            SystemMessage(content=state.get("roleplay_system_prompt", "") + rag_note)
        ]
        if not messages:
            lc_messages.append(
                HumanMessage(content="Please begin the interview by framing the scenario and asking the candidate how they would start.")
            )
        else:
            for turn in messages:
                if turn["role"] == "user":
                    lc_messages.append(HumanMessage(content=turn["content"]))
                elif turn["role"] == "simulator":
                    lc_messages.append(AIMessage(content=turn["content"]))

        resp = await llm.ainvoke(lc_messages)
        reply = resp.content if isinstance(resp.content, str) else str(resp.content)

        sim_turn_idx = len(messages)
        messages.append({"role": "simulator", "content": reply})
        if session_id:
            save_message(session_id, "simulator", reply, sim_turn_idx)

        max_turns = int(state.get("max_turns", 6))
        reached_limit = turn_count >= max_turns
        return {
            "messages": messages,
            "latest_user_input": None,
            "turn_count": turn_count,
            "guardrail_triggered": guardrail_triggered,
            "end_session": bool(state.get("end_session") or reached_limit),
            "mcp_tool_calls": logs,
            "stage": "evaluate" if reached_limit else "simulate",
        }

    return simulator_node


def make_evaluator_node(mcp: EduSimMCPBridge) -> Callable[[SimulationState], Any]:
    """
    Evaluator Agent (v1 API LLM):
      1. Loads `evaluator_prompt` from MCP Prompts.
      2. Grades transcript into strict Pydantic `EvaluationResult`.
      3. Persists score & weak topics via MCP Tool `save_session_evaluation`.
    """
    structured_llm = get_llm(model=DEFAULT_EVALUATOR_MODEL, temperature=0.0).with_structured_output(
        EvaluationResult
    )

    async def evaluator_node(state: SimulationState) -> dict[str, Any]:
        logs = list(state.get("mcp_tool_calls", []))
        scenario_id = state["scenario_id"]
        transcript_lines = [
            f"{'Candidate' if m['role'] == 'user' else 'Interviewer'}: {m['content']}"
            for m in state.get("messages", [])
        ]
        transcript = "\n".join(transcript_lines)

        ev_prompt = await mcp.get_prompt(
            "evaluator_prompt",
            {"scenario_id": scenario_id, "transcript": transcript},
        )
        logs.append({
            "kind": "prompt",
            "name": "evaluator_prompt",
            "summary": f"Rendered {len(ev_prompt)} chars",
        })

        result: EvaluationResult = await structured_llm.ainvoke([HumanMessage(content=ev_prompt)])

        # Convert list to keyed dict for storage & deterministic weighted score calculation
        scores_by_name = {
            item.criterion_name: {
                "score": item.score,
                "evidence": item.evidence,
                "gap": item.gap,
            }
            for item in result.rubric_scores
        }
        criteria = state.get("scenario", {}).get("rubric_schema", {}).get("criteria", [])
        if criteria:
            weighted = 0.0
            for c in criteria:
                name = c["name"]
                w = float(c["weight"])
                crit_eval = scores_by_name.get(name)
                if crit_eval:
                    weighted += crit_eval["score"] * w
            result.overall_score = round(weighted, 2)

        eval_dict = {
            "overall_score": result.overall_score,
            "rubric_scores": scores_by_name,
            "weak_topics": result.weak_topics,
            "feedback_summary": result.feedback_summary,
        }
        receipt = None
        session_id = state.get("session_id")
        if session_id:
            receipt = await mcp.call_tool(
                "save_session_evaluation",
                {
                    "session_id": session_id,
                    "evaluator_model": DEFAULT_EVALUATOR_MODEL,
                    "overall_score": eval_dict["overall_score"],
                    "rubric_scores": eval_dict["rubric_scores"],
                    "weak_topics": eval_dict["weak_topics"],
                    "feedback_summary": eval_dict["feedback_summary"],
                },
            )
            logs.append({
                "kind": "tool",
                "name": "save_session_evaluation",
                "summary": f"Saved score {eval_dict['overall_score']}/5.0",
            })

        return {
            "evaluation": eval_dict,
            "saved_evaluation_receipt": receipt,
            "mcp_tool_calls": logs,
            "stage": "evaluate",
        }

    return evaluator_node


def make_drill_node(mcp: EduSimMCPBridge) -> Callable[[SimulationState], Any]:
    """
    Adaptive Drill Generator:
      Turns weak topics from the Evaluator Agent into targeted practice drills
      grounded in Hybrid RAG and saves them to PostgreSQL `adaptive_drills`.
    """
    structured_llm = get_llm(temperature=0.3).with_structured_output(AdaptiveDrillPlan)

    async def drill_node(state: SimulationState) -> dict[str, Any]:
        logs = list(state.get("mcp_tool_calls", []))
        evaluation = state.get("evaluation") or {}
        weak_topics = evaluation.get("weak_topics", [])
        if not weak_topics:
            return {"adaptive_drills": [], "mcp_tool_calls": logs, "stage": "done"}

        topic = state.get("scenario", {}).get("topic")
        rag_res = await mcp.call_tool(
            "search_knowledge_base",
            {"query": ", ".join(weak_topics), "top_k": 3, "topic": topic},
        )
        hits = rag_res.get("results", [])
        logs.append({
            "kind": "tool",
            "name": "search_knowledge_base",
            "summary": f"Retrieved {len(hits)} remediation chunks",
        })
        context = "\n".join(
            f"- [{h.get('section_title')}]: {h.get('content', '')[:300]}"
            for h in hits
        )

        prompt = (
            "Create 1 concise adaptive System Design practice drill per weak topic below "
            "(maximum 3 drills). Target difficulty: "
            f"{state.get('target_level', 'Mid')}.\n\n"
            f"Weak topics: {json.dumps(weak_topics)}\n"
            f"Feedback summary: {evaluation.get('feedback_summary', '')}\n\n"
            f"Reference excerpts:\n{context}\n"
        )
        plan: AdaptiveDrillPlan = await structured_llm.ainvoke([HumanMessage(content=prompt)])
        drills = [d.model_dump() for d in plan.drills]

        user_id = state.get("user_id")
        session_id = state.get("session_id")
        if user_id and session_id and drills:
            save_adaptive_drills(user_id, session_id, drills)

        return {
            "adaptive_drills": drills,
            "mcp_tool_calls": logs,
            "stage": "done",
        }

    return drill_node
