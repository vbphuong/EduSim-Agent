#!/usr/bin/env python3
"""
Run Base or Fine-tuned Qwen2.5-7B-Instruct QLoRA adapter on a GPU over
data/golden_eval/evaluator_eval.jsonl (60 unseen samples) and export
predictions JSONL for exact scoring via `evaluation/eval_evaluator.py`.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

from mcp_server.prompts import build_evaluator_prompt
from training.prepare_dataset import SYSTEM_MSG


def _load_scenarios(scenarios_dir: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for p in sorted(scenarios_dir.glob("*.json")):
        sc = json.loads(p.read_text(encoding="utf-8"))
        out[sc["scenario_id"]] = sc
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Run local GPU Qwen evaluation over Golden Eval Set.")
    p.add_argument("--mode", choices=["base", "finetuned"], required=True)
    p.add_argument("--base-model", default="unsloth/Qwen2.5-7B-Instruct-bnb-4bit")
    p.add_argument("--adapter-path", default="artifacts/edusim_evaluator_qwen2_5_7b_qlora_final")
    p.add_argument("--eval-file", default="data/golden_eval/evaluator_eval.jsonl")
    p.add_argument("--scenarios-dir", default="data/golden_eval/golden_scenarios")
    p.add_argument("--out", required=True)
    p.add_argument("--max-new-tokens", type=int, default=512)
    args = p.parse_args()

    from unsloth import FastLanguageModel

    model_name = args.adapter_path if args.mode == "finetuned" else args.base_model
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=model_name,
        max_seq_length=3072,
        dtype=None,
        load_in_4bit=True,
    )
    FastLanguageModel.for_inference(model)

    items = [json.loads(line) for line in Path(args.eval_file).read_text(encoding="utf-8").splitlines() if line.strip()]
    scenarios = _load_scenarios(Path(args.scenarios_dir))

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for idx, item in enumerate(items, 1):
            sc = scenarios[item["scenario_id"]]
            user_prompt = build_evaluator_prompt(sc, item["transcript"])
            messages = [
                {"role": "system", "content": SYSTEM_MSG},
                {"role": "user", "content": user_prompt},
            ]
            prompt_text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
            inputs = tokenizer(prompt_text, return_tensors="pt").to("cuda")

            t0 = time.perf_counter()
            out = model.generate(
                **inputs,
                max_new_tokens=args.max_new_tokens,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
            lat_ms = (time.perf_counter() - t0) * 1000
            raw = tokenizer.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()
            cleaned = re.sub(r"^```(?:json)?\s*", "", raw)
            cleaned = re.sub(r"\s*```$", "", cleaned).strip()

            try:
                pred = json.loads(cleaned)
                record = {"sample_id": item["sample_id"], "valid_json": True, "prediction": pred, "latency_ms": round(lat_ms, 1)}
            except Exception as e:
                record = {"sample_id": item["sample_id"], "valid_json": False, "error": str(e), "raw": raw[:500], "latency_ms": round(lat_ms, 1)}

            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            if idx % 10 == 0 or idx == len(items):
                print(f"Progress: {idx}/{len(items)}")

    print(f"Wrote predictions to {out_path}")


if __name__ == "__main__":
    main()
