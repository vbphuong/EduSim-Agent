"""Pydantic schemas for structured outputs across Content, Simulator, and Evaluator Agents."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class CriterionEvaluation(BaseModel):
    criterion_name: str = Field(description="Exact rubric criterion name.")
    score: int = Field(ge=1, le=5, description="Score on the 1-5 rubric scale.")
    evidence: str = Field(description="Direct evidence quoted or summarized from the transcript.")
    gap: str = Field(description="Specific missing concept or weakness, or 'None'.")


class EvaluationResult(BaseModel):
    overall_score: float = Field(ge=0.0, le=5.0, description="Weighted average score (0-5).")
    rubric_scores: list[CriterionEvaluation] = Field(
        description="Per-criterion grading entries matching every rubric criterion."
    )
    weak_topics: list[str] = Field(
        default_factory=list,
        description="Concise list of weak System Design topics to target with drills.",
    )
    feedback_summary: str = Field(
        description="Actionable summary citing strengths, gaps, and concrete next steps."
    )


class AdaptiveDrillItem(BaseModel):
    weak_topic: str = Field(description="Targeted weak topic from the evaluation.")
    drill_title: str = Field(description="Short title for the remediation exercise.")
    question_prompt: str = Field(description="Focused follow-up System Design mini-challenge.")
    key_concepts_to_cover: list[str] = Field(default_factory=list)
    reference_hints: list[str] = Field(default_factory=list)
    difficulty: Literal["Junior", "Mid", "Senior"] = "Mid"


class AdaptiveDrillPlan(BaseModel):
    drills: list[AdaptiveDrillItem] = Field(default_factory=list)
