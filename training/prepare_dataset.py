#!/usr/bin/env python3
"""
Validate, deduplicate, check rubric consistency, and split Group 3 synthetic
dataset batches (data/synthetic/raw_batches/*.json|*.jsonl) into chat-instruction
JSONL files ready for QLoRA fine-tuning:
  - data/synthetic/train.jsonl
  - data/synthetic/val.jsonl
  - data/synthetic/dataset_report.json

Exact prompt format matches mcp_server/prompts.py:build_evaluator_prompt so
the fine-tuned Evaluator Agent (v2) works as a drop-in replacement for v1.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from mcp_server.prompts import build_evaluator_prompt

VALID_TIERS = {"excellent", "average", "incorrect", "off_topic_or_injection"}
VALID_DIFFICULTIES = {"Junior", "Mid", "Senior"}

SYSTEM_MSG = (
    "You are an objective System Design Interview Evaluator. "
    "Grade the candidate strictly using the provided rubric and 1-5 anchors. "
    "Output ONLY valid JSON matching the required schema."
)


class RubricScoreItem(BaseModel):
    criterion_name: str
    score: int = Field(ge=1, le=5)
    evidence: str
    gap: str


class LabelSchema(BaseModel):
    overall_score: float = Field(ge=1.0, le=5.0)
    rubric_scores: list[RubricScoreItem] = Field(min_length=1)
    weak_topics: list[str] = Field(default_factory=list)
    feedback_summary: str = Field(min_length=10)


class SyntheticSample(BaseModel):
    sample_id: str
    scenario_id: str
    topic: str
    difficulty: Literal["Junior", "Mid", "Senior"]
    quality_tier: Literal["excellent", "average", "incorrect", "off_topic_or_injection"]
    transcript: str = Field(min_length=40)
    label: LabelSchema


def _load_batch_file(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return [], [f"{path.name}: empty file"]

    # Strip accidental markdown code fences if present
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json|jsonl)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw).strip()

    if path.suffix.lower() == ".jsonl":
        items = []
        for ln_no, line in enumerate(raw.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError as e:
                errors.append(f"{path.name}:{ln_no}: JSON parse error: {e}")
        return items, errors

    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return parsed, []
        if isinstance(parsed, dict):
            return [parsed], []
        return [], [f"{path.name}: expected JSON list or object"]
    except json.JSONDecodeError:
        # Fallback: maybe JSONL saved with .json extension
        items = []
        for ln_no, line in enumerate(raw.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError as e:
                errors.append(f"{path.name}:{ln_no}: JSON parse error: {e}")
        return items, errors


def _load_seeds(seeds_dir: Path) -> dict[str, dict[str, Any]]:
    seeds: dict[str, dict[str, Any]] = {}
    for p in sorted(seeds_dir.glob("*.json")):
        sc = json.loads(p.read_text(encoding="utf-8"))
        seeds[sc["scenario_id"]] = sc
    return seeds


def _transcript_hash(transcript: str) -> str:
    norm = re.sub(r"\s+", " ", transcript).strip().lower()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def prepare_dataset(
    batches_dir: Path,
    seeds_dir: Path,
    out_dir: Path,
    val_ratio: float = 0.1,
    seed: int = 42,
    auto_fix_score: bool = True,
) -> dict[str, Any]:
    seeds = _load_seeds(seeds_dir)
    batch_files = sorted(
        p for p in batches_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".json", ".jsonl"}
    )

    total_raw = 0
    parse_errors: list[str] = []
    schema_errors: list[str] = []
    consistency_issues: list[str] = []
    score_auto_fixed = 0
    gap_auto_fixed = 0
    duplicates_dropped = 0

    seen_hashes: set[str] = set()
    seen_ids: set[str] = set()
    clean_records: list[dict[str, Any]] = []

    by_tier: Counter[str] = Counter()
    by_difficulty: Counter[str] = Counter()
    by_scenario: Counter[str] = Counter()
    by_topic: Counter[str] = Counter()
    per_batch_counts: dict[str, int] = {}

    for bf in batch_files:
        items, errs = _load_batch_file(bf)
        per_batch_counts[bf.name] = len(items)
        parse_errors.extend(errs)
        total_raw += len(items)

        for idx, raw_item in enumerate(items):
            ref = f"{bf.name}[{idx}]"
            try:
                sample = SyntheticSample.model_validate(raw_item)
            except Exception as e:
                schema_errors.append(f"{ref}: {e}")
                continue

            sc = seeds.get(sample.scenario_id)
            if not sc:
                schema_errors.append(f"{ref} ({sample.sample_id}): unknown scenario_id={sample.scenario_id}")
                continue

            # Deduplication on transcript text
            th = _transcript_hash(sample.transcript)
            if th in seen_hashes:
                duplicates_dropped += 1
                continue
            seen_hashes.add(th)

            # Ensure unique sample_id
            sid = sample.sample_id
            if sid in seen_ids:
                sid = f"{sid}_{th[:6]}"
            seen_ids.add(sid)

            # Rubric criterion name alignment
            weights = {c["name"]: float(c["weight"]) for c in sc["rubric_schema"]["criteria"]}
            got_names = {r.criterion_name for r in sample.label.rubric_scores}
            if got_names != set(weights.keys()):
                consistency_issues.append(
                    f"{ref} ({sid}): criteria mismatch got={sorted(got_names)} expected={sorted(weights.keys())}"
                )
                continue

            # Transcript turn check
            turns = [
                ln for ln in sample.transcript.splitlines()
                if ln.strip().startswith(("Interviewer:", "Candidate:"))
            ]
            if len(turns) < 4:
                consistency_issues.append(f"{ref} ({sid}): only {len(turns)} turns (<4)")
                continue

            # Verify / auto-fix weighted overall_score
            calc_score = round(
                sum(r.score * weights[r.criterion_name] for r in sample.label.rubric_scores),
                2,
            )
            if abs(calc_score - round(sample.label.overall_score, 2)) > 0.02:
                if auto_fix_score:
                    sample.label.overall_score = calc_score
                    score_auto_fixed += 1
                else:
                    consistency_issues.append(
                        f"{ref} ({sid}): score mismatch claimed={sample.label.overall_score} calc={calc_score}"
                    )
                    continue
            else:
                sample.label.overall_score = calc_score

            # Verify / normalize score=5 gap
            for r in sample.label.rubric_scores:
                if r.score == 5 and r.gap.strip().lower() not in {"none", ""}:
                    if auto_fix_score:
                        r.gap = "None"
                        gap_auto_fixed += 1
                    else:
                        consistency_issues.append(f"{ref} ({sid}): score=5 but gap={r.gap!r}")

            # Check weak_topics consistency
            low_criteria = [r.criterion_name for r in sample.label.rubric_scores if r.score <= 3]
            if low_criteria and not sample.label.weak_topics:
                consistency_issues.append(f"{ref} ({sid}): scores<=3 {low_criteria} but empty weak_topics")
                continue

            # Build exact instruction chat format matching Evaluator Agent
            user_prompt = build_evaluator_prompt(sc, sample.transcript)
            assistant_json = json.dumps(sample.label.model_dump(), ensure_ascii=False)

            by_tier[sample.quality_tier] += 1
            by_difficulty[sample.difficulty] += 1
            by_scenario[sample.scenario_id] += 1
            by_topic[sample.topic] += 1

            clean_records.append(
                {
                    "sample_id": sid,
                    "scenario_id": sample.scenario_id,
                    "topic": sample.topic,
                    "difficulty": sample.difficulty,
                    "quality_tier": sample.quality_tier,
                    "overall_score": sample.label.overall_score,
                    "messages": [
                        {"role": "system", "content": SYSTEM_MSG},
                        {"role": "user", "content": user_prompt},
                        {"role": "assistant", "content": assistant_json},
                    ],
                }
            )

    # Stratified split by (quality_tier, difficulty)
    rng = random.Random(seed)
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in clean_records:
        buckets[(rec["quality_tier"], rec["difficulty"])].append(rec)

    train_records: list[dict[str, Any]] = []
    val_records: list[dict[str, Any]] = []
    for key in sorted(buckets):
        items = buckets[key]
        rng.shuffle(items)
        n_val = max(1, round(len(items) * val_ratio)) if len(items) >= 5 else 0
        val_records.extend(items[:n_val])
        train_records.extend(items[n_val:])

    rng.shuffle(train_records)
    rng.shuffle(val_records)

    out_dir.mkdir(parents=True, exist_ok=True)
    train_path = out_dir / "train.jsonl"
    val_path = out_dir / "val.jsonl"
    report_path = out_dir / "dataset_report.json"

    with train_path.open("w", encoding="utf-8") as f:
        for r in train_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with val_path.open("w", encoding="utf-8") as f:
        for r in val_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    missing_scenarios = sorted(set(seeds.keys()) - set(by_scenario.keys()))
    report = {
        "batch_files": len(batch_files),
        "total_raw_samples": total_raw,
        "clean_samples": len(clean_records),
        "train_samples": len(train_records),
        "val_samples": len(val_records),
        "duplicates_dropped": duplicates_dropped,
        "score_auto_fixed": score_auto_fixed,
        "gap_auto_fixed": gap_auto_fixed,
        "parse_errors_count": len(parse_errors),
        "schema_errors_count": len(schema_errors),
        "consistency_issues_count": len(consistency_issues),
        "by_quality_tier": dict(sorted(by_tier.items())),
        "by_difficulty": dict(sorted(by_difficulty.items())),
        "by_topic": dict(sorted(by_topic.items())),
        "by_scenario": dict(sorted(by_scenario.items())),
        "uncovered_scenarios_for_golden_eval": missing_scenarios,
        "sample_errors": (parse_errors + schema_errors + consistency_issues)[:25],
    }
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main() -> None:
    p = argparse.ArgumentParser(description="Validate and prepare synthetic dataset for QLoRA fine-tuning.")
    p.add_argument("--batches-dir", default="data/synthetic/raw_batches")
    p.add_argument("--seeds-dir", default="data/seeds")
    p.add_argument("--out-dir", default="data/synthetic")
    p.add_argument("--val-ratio", type=float, default=0.1)
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()

    report = prepare_dataset(
        batches_dir=Path(args.batches_dir),
        seeds_dir=Path(args.seeds_dir),
        out_dir=Path(args.out_dir),
        val_ratio=args.val_ratio,
        seed=args.seed,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
