#!/usr/bin/env python3
"""
Validate and sync Group 2 Seed Scenarios & Rubrics (data/seeds/*.json)
into the PostgreSQL `scenarios` table.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text

from ingestion.db_loader import get_engine


class Persona(BaseModel):
    name: str
    role: str
    style: str
    guardrails: list[str] = Field(default_factory=list)


class RubricCriterion(BaseModel):
    name: str
    weight: float = Field(gt=0, le=1)
    description: str
    anchors: dict[Literal["1", "2", "3", "4", "5"], str]


class RubricSchema(BaseModel):
    scale: Literal["1-5"] = "1-5"
    criteria: list[RubricCriterion] = Field(min_length=2)

    @field_validator("criteria")
    @classmethod
    def check_weights_sum_to_one(cls, v: list[RubricCriterion]) -> list[RubricCriterion]:
        total = round(sum(c.weight for c in v), 4)
        if abs(total - 1.0) > 0.01:
            raise ValueError(f"Rubric criterion weights must sum to 1.0, got {total}")
        return v


class SeedScenario(BaseModel):
    scenario_id: str
    title: str
    topic: str
    difficulty: Literal["Junior", "Mid", "Senior"]
    prompt_context: str
    persona: Persona
    objectives: list[str] = Field(min_length=2)
    expected_key_points: list[str] = Field(min_length=2)
    rubric_schema: RubricSchema
    source_docs: list[str] = Field(min_length=1)


def load_and_validate_seeds(seeds_dir: Path = Path("data/seeds")) -> list[SeedScenario]:
    scenarios: list[SeedScenario] = []
    seen_ids: set[str] = set()
    for p in sorted(seeds_dir.glob("*.json")):
        raw = json.loads(p.read_text(encoding="utf-8"))
        sc = SeedScenario.model_validate(raw)
        if sc.scenario_id in seen_ids:
            raise ValueError(f"Duplicate scenario_id: {sc.scenario_id}")
        seen_ids.add(sc.scenario_id)
        scenarios.append(sc)
    return scenarios


def sync_seeds_to_db(seeds_dir: Path = Path("data/seeds")) -> tuple[int, int]:
    load_dotenv()
    scenarios = load_and_validate_seeds(seeds_dir)
    engine = get_engine()

    with engine.begin() as conn:
        # Build filename -> UUID map from documents table
        rows = conn.execute(text("SELECT id, filename FROM documents")).fetchall()
        doc_map = {fn: str(did) for did, fn in rows}

        missing_docs: list[tuple[str, str]] = []
        upserted = 0
        for sc in scenarios:
            source_doc_ids = []
            for fn in sc.source_docs:
                if fn in doc_map:
                    source_doc_ids.append(doc_map[fn])
                else:
                    missing_docs.append((sc.scenario_id, fn))

            rubric_payload = {
                "scenario_id": sc.scenario_id,
                "persona": sc.persona.model_dump(),
                "objectives": sc.objectives,
                "expected_key_points": sc.expected_key_points,
                "source_docs": sc.source_docs,
                **sc.rubric_schema.model_dump(),
            }

            # Idempotent upsert keyed by title + topic
            existing = conn.execute(
                text("SELECT id FROM scenarios WHERE title = :title AND topic = :topic"),
                {"title": sc.title, "topic": sc.topic},
            ).scalar()

            if existing:
                conn.execute(
                    text(
                        "UPDATE scenarios SET "
                        "difficulty = :difficulty, "
                        "prompt_context = :prompt_context, "
                        "rubric_schema = CAST(:rubric_schema AS jsonb), "
                        "source_doc_ids = CAST(:source_doc_ids AS jsonb) "
                        "WHERE id = :id"
                    ),
                    {
                        "id": str(existing),
                        "difficulty": sc.difficulty,
                        "prompt_context": sc.prompt_context,
                        "rubric_schema": json.dumps(rubric_payload, ensure_ascii=False),
                        "source_doc_ids": json.dumps(source_doc_ids),
                    },
                )
            else:
                conn.execute(
                    text(
                        "INSERT INTO scenarios "
                        "(title, topic, difficulty, prompt_context, rubric_schema, source_doc_ids) "
                        "VALUES (:title, :topic, :difficulty, :prompt_context, "
                        "CAST(:rubric_schema AS jsonb), CAST(:source_doc_ids AS jsonb))"
                    ),
                    {
                        "title": sc.title,
                        "topic": sc.topic,
                        "difficulty": sc.difficulty,
                        "prompt_context": sc.prompt_context,
                        "rubric_schema": json.dumps(rubric_payload, ensure_ascii=False),
                        "source_doc_ids": json.dumps(source_doc_ids),
                    },
                )
            upserted += 1

    if missing_docs:
        print("WARNING: Unmatched source_docs:")
        for sid, fn in missing_docs:
            print(f"  {sid}: {fn}")

    return upserted, len(missing_docs)


if __name__ == "__main__":
    n, miss = sync_seeds_to_db()
    print(f"Validated and synced {n} seed scenarios to PostgreSQL (unmatched source docs: {miss}).")
