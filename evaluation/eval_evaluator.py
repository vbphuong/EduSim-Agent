#!/usr/bin/env python3
"""
Phase 5 Evaluator Agent Benchmark over data/golden_eval/evaluator_eval.jsonl (60 unseen samples).

Measures:
  - JSON Validity Rate
  - Criterion Name Exact Match Rate
  - Overall Score MAE & RMSE
  - Within ±0.5 point accuracy
  - Pearson Correlation (r)
  - Per-tier MAE (excellent, average, incorrect, off_topic_or_injection)
  - Average Latency (ms) & estimated cost

Supports:
  - Live OpenAI API model (default: gpt-4o-mini)
  - Scoring offline predictions JSONL from Base/Fine-tuned Qwen2.5-7B GPU runs
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from agents.schemas import EvaluationResult
from mcp_server.prompts import build_evaluator_prompt

load_dotenv()

# Approximate pricing USD per 1M tokens for gpt-4o-mini (for benchmark reporting)
_MODEL_PRICE_PER_1M_INPUT = {"gpt-4o-mini": 0.15, "gpt-4o": 2.50}
_MODEL_PRICE_PER_1M_OUTPUT = {"gpt-4o-mini": 0.60, "gpt-4o": 10.00}


def _load_golden_scenarios(scenarios_dir: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for p in sorted(scenarios_dir.glob("*.json")):
        sc = json.loads(p.read_text(encoding="utf-8"))
        out[sc["scenario_id"]] = sc
    return out


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 2:
        return None
    mx, my = statistics.mean(xs), statistics.mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return None
    return round(num / (dx * dy), 4)


def compute_metrics(
    model_name: str,
    gt_items: list[dict[str, Any]],
    preds_by_id: dict[str, dict[str, Any]],
    latencies_ms: list[float] | None = None,
    est_cost_usd: float | None = None,
) -> dict[str, Any]:
    n = len(gt_items)
    valid_json = 0
    exact_criteria = 0
    within_half = 0
    abs_errors: list[float] = []
    sq_errors: list[float] = []
    y_true: list[float] = []
    y_pred: list[float] = []
    tier_errors: dict[str, list[float]] = defaultdict(list)

    for item in gt_items:
        sid = item["sample_id"]
        gt_label = item["label"]
        gt_score = float(gt_label["overall_score"])
        gt_criteria = {c["criterion_name"] for c in gt_label["rubric_scores"]}

        pred = preds_by_id.get(sid)
        if not pred or not pred.get("valid_json"):
            continue
        valid_json += 1

        pred_data = pred["prediction"]
        pred_score = float(pred_data["overall_score"])
        pred_criteria = {c["criterion_name"] for c in pred_data.get("rubric_scores", [])}
        if pred_criteria == gt_criteria:
            exact_criteria += 1

        err = abs(pred_score - gt_score)
        abs_errors.append(err)
        sq_errors.append(err ** 2)
        if err <= 0.5:
            within_half += 1
        y_true.append(gt_score)
        y_pred.append(pred_score)
        tier_errors[item["quality_tier"]].append(err)

    mae = statistics.mean(abs_errors) if abs_errors else None
    rmse = math.sqrt(statistics.mean(sq_errors)) if sq_errors else None
    return {
        "model": model_name,
        "n_total": n,
        "n_valid_json": valid_json,
        "json_valid_rate": round(valid_json / n, 4) if n else 0.0,
        "exact_criteria_rate": round(exact_criteria / n, 4) if n else 0.0,
        "mae": round(mae, 4) if mae is not None else None,
        "rmse": round(rmse, 4) if rmse is not None else None,
        "within_0_5_rate": round(within_half / n, 4) if n else 0.0,
        "pearson_r": _pearson(y_true, y_pred),
        "mae_by_tier": {k: round(statistics.mean(v), 4) for k, v in sorted(tier_errors.items())},
        "avg_latency_ms": round(statistics.mean(latencies_ms), 1) if latencies_ms else None,
        "est_cost_usd": round(est_cost_usd, 4) if est_cost_usd is not None else None,
    }


def run_api_evaluator(
    eval_path: Path,
    scenarios_dir: Path,
    model_name: str,
    max_samples: int | None = None,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    items = [json.loads(line) for line in eval_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if max_samples:
        items = items[:max_samples]
    scenarios = _load_golden_scenarios(scenarios_dir)

    llm = ChatOpenAI(model=model_name, temperature=0.0).with_structured_output(EvaluationResult)
    preds_by_id: dict[str, dict[str, Any]] = {}
    latencies: list[float] = []
    est_in_tokens = 0
    est_out_tokens = 0

    print(f"Benchmarking API model '{model_name}' on {len(items)} unseen golden samples...")
    for idx, item in enumerate(items, 1):
        sc = scenarios[item["scenario_id"]]
        prompt = build_evaluator_prompt(sc, item["transcript"])
        est_in_tokens += len(prompt) // 4

        t0 = time.perf_counter()
        try:
            res: EvaluationResult = llm.invoke([HumanMessage(content=prompt)])
            # Recompute exact weighted overall_score from criterion weights
            weights = {c["name"]: float(c["weight"]) for c in sc["rubric_schema"]["criteria"]}
            weighted = round(
                sum(c.score * weights.get(c.criterion_name, 0.0) for c in res.rubric_scores),
                2,
            )
            res.overall_score = weighted
            pred_dict = res.model_dump()
            est_out_tokens += len(json.dumps(pred_dict)) // 4
            preds_by_id[item["sample_id"]] = {"valid_json": True, "prediction": pred_dict}
        except Exception as e:
            preds_by_id[item["sample_id"]] = {"valid_json": False, "error": str(e)}

        latencies.append((time.perf_counter() - t0) * 1000)
        if idx % 15 == 0 or idx == len(items):
            print(f"  Progress: {idx}/{len(items)}")

    in_rate = _MODEL_PRICE_PER_1M_INPUT.get(model_name, 0.15)
    out_rate = _MODEL_PRICE_PER_1M_OUTPUT.get(model_name, 0.60)
    est_cost = (est_in_tokens / 1e6) * in_rate + (est_out_tokens / 1e6) * out_rate

    metrics = compute_metrics(model_name, items, preds_by_id, latencies_ms=latencies, est_cost_usd=est_cost)
    return metrics, preds_by_id


def score_predictions_file(eval_path: Path, pred_path: Path, model_name: str) -> dict[str, Any]:
    gt_items = [json.loads(line) for line in eval_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    preds_by_id: dict[str, dict[str, Any]] = {}
    latencies: list[float] = []
    for line in pred_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        preds_by_id[row["sample_id"]] = row
        if row.get("latency_ms") is not None:
            latencies.append(float(row["latency_ms"]))
    return compute_metrics(model_name, gt_items, preds_by_id, latencies_ms=latencies or None)


def main() -> None:
    p = argparse.ArgumentParser(description="Benchmark Evaluator models on Group 4 Golden Eval Set.")
    p.add_argument("--eval-file", default="data/golden_eval/evaluator_eval.jsonl")
    p.add_argument("--scenarios-dir", default="data/golden_eval/golden_scenarios")
    p.add_argument("--api-model", default=os.getenv("EVALUATOR_LLM_MODEL", "gpt-4o-mini"))
    p.add_argument("--max-samples", type=int, default=None)
    p.add_argument("--out", default="evaluation/reports/evaluator_benchmark_report.json")
    p.add_argument("--preds-out", default="evaluation/reports/api_predictions.jsonl")
    p.add_argument("--score-preds", default=None, help="Optional offline predictions JSONL from local/GPU model")
    p.add_argument("--score-model-name", default="qwen2.5-7b-qlora")
    args = p.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    if args.score_preds:
        results.append(score_predictions_file(Path(args.eval_file), Path(args.score_preds), args.score_model_name))
    else:
        metrics, preds = run_api_evaluator(
            Path(args.eval_file),
            Path(args.scenarios_dir),
            args.api_model,
            max_samples=args.max_samples,
        )
        results.append(metrics)
        preds_path = Path(args.preds_out)
        with preds_path.open("w", encoding="utf-8") as f:
            for sid, payload in preds.items():
                f.write(json.dumps({"sample_id": sid, **payload}, ensure_ascii=False) + "\n")

    # Save report
    report = {"dataset": args.eval_file, "benchmarks": results}
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
