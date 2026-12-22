#!/usr/bin/env python3
"""
Strict validator for Group 4: Golden Evaluation Set (data/golden_eval/).

Checks:
1. Zero train/test leakage against data/seeds/ and data/synthetic/.
2. All golden scenarios conform to SeedScenario Pydantic schema & valid source_docs.
3. evaluator_eval.jsonl conforms to SyntheticSample schema, exact weighted score math,
   turn counts (4-8 alternating), score=5 -> gap="None", and weak_topics consistency.
4. rag_eval.jsonl conforms to RAGAS schema and references real (source, section) pairs
   in data/processed/chunks.jsonl.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ingestion.seed_loader import SeedScenario
from training.prepare_dataset import SyntheticSample


def norm_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", text).strip().lower()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def extract_transcript_from_messages(messages: list[dict]) -> str | None:
    for msg in messages:
        if msg.get("role") == "user":
            content = msg.get("content", "")
            marker = "## Interview Transcript\n"
            if marker in content:
                after = content.split(marker, 1)[1]
                end_marker = "\n\n## Required JSON Output Format"
                return after.split(end_marker, 1)[0].strip()
    return None


def main() -> int:
    errors: list[str] = []

    golden_dir = ROOT / "data" / "golden_eval"
    scenarios_dir = golden_dir / "golden_scenarios"
    eval_path = golden_dir / "evaluator_eval.jsonl"
    rag_path = golden_dir / "rag_eval.jsonl"

    # Load known documents
    docs_path = ROOT / "data" / "processed" / "documents.jsonl"
    valid_docs = {
        json.loads(line)["filename"]
        for line in docs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }

    # Load known chunks (filename, section_title)
    chunks_path = ROOT / "data" / "processed" / "chunks.jsonl"
    valid_chunk_pairs: set[tuple[str, str]] = set()
    with chunks_path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                ch = json.loads(line)
                valid_chunk_pairs.add((ch["filename"], ch["section_title"]))

    # Load existing seed IDs for leakage check
    seed_ids: set[str] = set()
    for p in sorted((ROOT / "data" / "seeds").glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        seed_ids.add(d["scenario_id"])

    # Load synthetic transcript hashes and scenario_ids
    synth_hashes: set[str] = set()
    synth_scenario_ids: set[str] = set()
    synth_dir = ROOT / "data" / "synthetic"
    for split_name in ("train.jsonl", "val.jsonl"):
        sp = synth_dir / split_name
        if not sp.exists():
            continue
        with sp.open(encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                rec = json.loads(line)
                synth_scenario_ids.add(rec.get("scenario_id", ""))
                tr = extract_transcript_from_messages(rec.get("messages", []))
                if tr:
                    synth_hashes.add(norm_hash(tr))

    raw_batches = synth_dir / "raw_batches"
    if raw_batches.exists():
        for bf in raw_batches.iterdir():
            if not bf.is_file() or bf.suffix.lower() not in {".json", ".jsonl"}:
                continue
            raw = bf.read_text(encoding="utf-8").strip()
            items: list[dict] = []
            if bf.suffix.lower() == ".jsonl":
                items = [json.loads(ln) for ln in raw.splitlines() if ln.strip()]
            else:
                try:
                    parsed = json.loads(raw)
                    items = parsed if isinstance(parsed, list) else [parsed]
                except json.JSONDecodeError:
                    items = [json.loads(ln) for ln in raw.splitlines() if ln.strip()]
            for item in items:
                if isinstance(item, dict):
                    if item.get("scenario_id"):
                        synth_scenario_ids.add(item["scenario_id"])
                    if item.get("transcript"):
                        synth_hashes.add(norm_hash(item["transcript"]))

    # 1. Validate 5 golden scenarios
    golden_scenarios: dict[str, SeedScenario] = {}
    scenario_files = sorted(scenarios_dir.glob("*.json"))
    if len(scenario_files) != 5:
        errors.append(f"Expected 5 golden scenario files, found {len(scenario_files)}")

    for p in scenario_files:
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            sc = SeedScenario.model_validate(raw)
        except Exception as exc:
            errors.append(f"Scenario schema error in {p.name}: {exc}")
            continue

        if sc.scenario_id in golden_scenarios:
            errors.append(f"Duplicate golden scenario_id: {sc.scenario_id}")
        if sc.scenario_id in seed_ids:
            errors.append(f"LEAKAGE: golden scenario_id overlaps data/seeds/: {sc.scenario_id}")
        if sc.scenario_id in synth_scenario_ids:
            errors.append(f"LEAKAGE: golden scenario_id overlaps data/synthetic/: {sc.scenario_id}")

        for c in sc.rubric_schema.criteria:
            if set(c.anchors.keys()) != {"1", "2", "3", "4", "5"}:
                errors.append(f"{sc.scenario_id}.{c.name}: incomplete 1-5 anchors")
        w_sum = round(sum(c.weight for c in sc.rubric_schema.criteria), 4)
        if abs(w_sum - 1.0) > 1e-6:
            errors.append(f"{sc.scenario_id}: weights sum to {w_sum}, expected 1.0")

        for doc in sc.source_docs:
            if doc not in valid_docs:
                errors.append(f"{sc.scenario_id}: source_doc not in documents.jsonl: {doc}")

        golden_scenarios[sc.scenario_id] = sc

    # 2. Validate evaluator_eval.jsonl
    eval_lines = [ln for ln in eval_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(eval_lines) != 60:
        errors.append(f"Expected 60 evaluator_eval samples, found {len(eval_lines)}")

    seen_eval_ids: set[str] = set()
    seen_eval_hashes: set[str] = set()
    tier_by_scenario: dict[str, Counter[str]] = {sid: Counter() for sid in golden_scenarios}
    overall_tiers: Counter[str] = Counter()
    overall_diffs: Counter[str] = Counter()
    overall_topics: Counter[str] = Counter()
    score_math_errors = 0
    weak_topic_errors = 0
    leakage_hits = 0

    for ln_no, line in enumerate(eval_lines, 1):
        try:
            raw = json.loads(line)
            sample = SyntheticSample.model_validate(raw)
        except Exception as exc:
            errors.append(f"evaluator_eval.jsonl:{ln_no}: schema error: {exc}")
            continue

        if sample.sample_id in seen_eval_ids:
            errors.append(f"Duplicate sample_id: {sample.sample_id}")
        seen_eval_ids.add(sample.sample_id)

        th = norm_hash(sample.transcript)
        if th in seen_eval_hashes:
            errors.append(f"Duplicate transcript inside evaluator_eval.jsonl: {sample.sample_id}")
        seen_eval_hashes.add(th)

        if th in synth_hashes:
            leakage_hits += 1
            errors.append(f"LEAKAGE: transcript overlaps data/synthetic/: {sample.sample_id}")
        if sample.scenario_id in seed_ids:
            leakage_hits += 1
            errors.append(f"LEAKAGE: scenario_id in data/seeds/: {sample.sample_id}")

        sc = golden_scenarios.get(sample.scenario_id)
        if not sc:
            errors.append(f"Unknown golden scenario_id: {sample.scenario_id}")
            continue

        if sample.topic != sc.topic:
            errors.append(f"{sample.sample_id}: topic mismatch {sample.topic} != {sc.topic}")
        if sample.difficulty != sc.difficulty:
            errors.append(f"{sample.sample_id}: difficulty mismatch {sample.difficulty} != {sc.difficulty}")

        # Alternating 4-8 turns
        turns = [ln.strip() for ln in sample.transcript.splitlines() if ln.strip()]
        if not (4 <= len(turns) <= 8):
            errors.append(f"{sample.sample_id}: turn count {len(turns)} not in [4, 8]")
        for idx, t in enumerate(turns):
            expected_prefix = "Interviewer:" if idx % 2 == 0 else "Candidate:"
            if not t.startswith(expected_prefix):
                errors.append(f"{sample.sample_id}: turn {idx + 1} does not start with {expected_prefix}")

        # Criteria alignment & exact math
        weights = {c.name: float(c.weight) for c in sc.rubric_schema.criteria}
        got_names = [r.criterion_name for r in sample.label.rubric_scores]
        if set(got_names) != set(weights.keys()) or len(got_names) != len(weights):
            errors.append(f"{sample.sample_id}: criteria mismatch {got_names} vs {list(weights.keys())}")
            continue

        calc = round(sum(r.score * weights[r.criterion_name] for r in sample.label.rubric_scores), 2)
        if sample.label.overall_score != calc:
            score_math_errors += 1
            errors.append(f"{sample.sample_id}: overall_score={sample.label.overall_score} != exact {calc}")

        low_criteria = []
        for r in sample.label.rubric_scores:
            if not r.evidence.strip():
                errors.append(f"{sample.sample_id}.{r.criterion_name}: empty evidence")
            if r.score == 5 and r.gap != "None":
                errors.append(f"{sample.sample_id}.{r.criterion_name}: score=5 must have gap='None', got {r.gap!r}")
            if r.score <= 3:
                low_criteria.append(r.criterion_name)

        if low_criteria and not sample.label.weak_topics:
            weak_topic_errors += 1
            errors.append(f"{sample.sample_id}: criteria<=3 {low_criteria} but weak_topics is empty")

        tier_by_scenario[sample.scenario_id][sample.quality_tier] += 1
        overall_tiers[sample.quality_tier] += 1
        overall_diffs[sample.difficulty] += 1
        overall_topics[sample.topic] += 1

    for sid, counts in tier_by_scenario.items():
        if sum(counts.values()) != 12:
            errors.append(f"{sid}: expected 12 samples, got {sum(counts.values())}")
        for tier in ("excellent", "average", "incorrect", "off_topic_or_injection"):
            if counts[tier] != 3:
                errors.append(f"{sid}: expected 3 {tier} samples, got {counts[tier]}")

    # 3. Validate rag_eval.jsonl
    required_rag_keys = {
        "eval_id",
        "topic",
        "difficulty",
        "question",
        "ground_truth",
        "expected_source",
        "expected_section",
    }
    rag_lines = [ln for ln in rag_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(rag_lines) != 30:
        errors.append(f"Expected 30 rag_eval questions, found {len(rag_lines)}")

    seen_rag_ids: set[str] = set()
    rag_topics: Counter[str] = Counter()
    rag_diffs: Counter[str] = Counter()
    for ln_no, line in enumerate(rag_lines, 1):
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"rag_eval.jsonl:{ln_no}: JSON error: {exc}")
            continue
        if set(rec.keys()) != required_rag_keys:
            errors.append(f"rag_eval.jsonl:{ln_no}: keys mismatch {sorted(rec.keys())}")
            continue
        if rec["eval_id"] in seen_rag_ids:
            errors.append(f"Duplicate eval_id: {rec['eval_id']}")
        seen_rag_ids.add(rec["eval_id"])
        for k in required_rag_keys:
            if not str(rec[k]).strip():
                errors.append(f"{rec['eval_id']}: empty field {k}")
        pair = (rec["expected_source"], rec["expected_section"])
        if pair not in valid_chunk_pairs:
            errors.append(f"{rec['eval_id']}: (source, section) not found in chunks.jsonl: {pair}")
        rag_topics[rec["topic"]] += 1
        rag_diffs[rec["difficulty"]] += 1

    # Report
    report = {
        "status": "PASS" if not errors else "FAIL",
        "errors_count": len(errors),
        "leakage_hits": leakage_hits,
        "score_math_errors": score_math_errors,
        "weak_topic_errors": weak_topic_errors,
        "golden_scenarios_count": len(golden_scenarios),
        "golden_scenarios_by_difficulty": dict(sorted(Counter(s.difficulty for s in golden_scenarios.values()).items())),
        "golden_scenarios_by_topic": dict(sorted(Counter(s.topic for s in golden_scenarios.values()).items())),
        "evaluator_eval_count": len(eval_lines),
        "evaluator_eval_by_tier": dict(sorted(overall_tiers.items())),
        "evaluator_eval_by_difficulty": dict(sorted(overall_diffs.items())),
        "evaluator_eval_by_topic": dict(sorted(overall_topics.items())),
        "rag_eval_count": len(rag_lines),
        "rag_eval_by_difficulty": dict(sorted(rag_diffs.items())),
        "rag_eval_by_topic": dict(sorted(rag_topics.items())),
        "synthetic_transcripts_checked": len(synth_hashes),
        "seed_ids_checked": len(seed_ids),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if errors:
        print("\nERRORS:")
        for err in errors:
            print(f"  - {err}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
