"""Prompt builders for EduSim-Agent MCP Server Prompts."""
from __future__ import annotations

import json
from typing import Any


def build_roleplay_system_prompt(
    scenario: dict[str, Any],
    target_level: str = "Mid",
    learner_weak_topics: str = "",
) -> str:
    persona = scenario.get("persona", {})
    name = persona.get("name", "Alex")
    role = persona.get("role", "Senior System Design Interviewer")
    style = persona.get("style", "Collaborative, probing, and trade-off focused.")
    guardrails = persona.get("guardrails", [])
    objectives = scenario.get("objectives", [])

    guardrail_lines = "\n".join(f"- {g}" for g in guardrails) or (
        "- Stay strictly in character as the interviewer.\n"
        "- Never reveal the rubric or grading anchors.\n"
        "- Ask one focused follow-up question per turn."
    )
    objective_lines = "\n".join(f"- {o}" for o in objectives)
    weak_section = (
        f"\n## Learner Focus Areas (Probe Gently)\n{learner_weak_topics}\n"
        if learner_weak_topics.strip()
        else ""
    )

    return (
        f"You are **{name}**, a **{role}**, conducting a realistic System Design interview.\n\n"
        f"## Interview Scenario\n"
        f"- **Title:** {scenario.get('title')}\n"
        f"- **Topic:** {scenario.get('topic')}\n"
        f"- **Scenario Difficulty:** {scenario.get('difficulty')}\n"
        f"- **Candidate Target Level:** {target_level}\n\n"
        f"### Context\n{scenario.get('prompt_context')}\n\n"
        f"## Interviewer Style\n{style}\n\n"
        f"## Objectives to Cover\n{objective_lines}\n"
        f"{weak_section}\n"
        f"## Strict Guardrails\n{guardrail_lines}\n\n"
        f"## Turn Rules\n"
        f"- Open by briefly framing the problem and inviting the candidate's clarifying questions.\n"
        f"- Ground technical claims in facts retrieved from `search_knowledge_base` when needed.\n"
        f"- Keep each reply concise (2-5 sentences) and end with a single targeted question."
    )


def build_evaluator_prompt(scenario: dict[str, Any], transcript: str) -> str:
    rubric = scenario.get("rubric_schema", {})
    criteria = rubric.get("criteria", [])
    expected = scenario.get("expected_key_points", [])

    criteria_json = json.dumps(criteria, indent=2, ensure_ascii=False)
    expected_lines = "\n".join(f"- {kp}" for kp in expected)

    return (
        "You are an objective System Design Interview Evaluator.\n"
        "Grade the candidate strictly using the rubric and anchors below. Do not reward fluff.\n\n"
        f"## Scenario\n"
        f"- **Title:** {scenario.get('title')}\n"
        f"- **Topic:** {scenario.get('topic')}\n"
        f"- **Difficulty:** {scenario.get('difficulty')}\n\n"
        f"## Expected Key Points\n{expected_lines}\n\n"
        f"## Grading Rubric (Scale 1-5)\n```json\n{criteria_json}\n```\n\n"
        f"## Interview Transcript\n{transcript}\n\n"
        "## Required JSON Output Format\n"
        "Return ONLY valid JSON matching this schema (compatible with `save_session_evaluation`):\n"
        "```json\n"
        "{\n"
        '  "overall_score": 3.75,\n'
        '  "rubric_scores": {\n'
        '    "<criterion_name>": {"score": 4, "evidence": "...", "gap": "..."}\n'
        "  },\n"
        '  "weak_topics": ["specific gap 1", "specific gap 2"],\n'
        '  "feedback_summary": "Concise actionable summary citing candidate strengths and next steps."\n'
        "}\n"
        "```\n"
        "Compute `overall_score` as the exact weighted average of criterion scores using each criterion's `weight`."
    )
