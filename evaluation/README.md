# Phase 5 — Evaluation Pipeline & Observability

This directory benchmarks both the **Hybrid RAG retrieval layer** and the **Evaluator Agent** on the unseen **Group 4 Golden Evaluation Set** (`data/golden_eval/`), with optional **Langfuse** tracing.

## Modules
- [observability.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/evaluation/observability.py): Optional **Langfuse** callback helper (safe no-op if `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` are not set).
- [eval_rag.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/evaluation/eval_rag.py): Compares **Vector-only** vs **FTS-only** vs **Hybrid (Vector + FTS + RRF)** over 30 golden questions (`Hit@1/3/5`, `MRR`, latency, plus LLM-as-a-Judge `Faithfulness` & `Context Recall`).
- [eval_evaluator.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/evaluation/eval_evaluator.py): Benchmarks Evaluator models on 60 unseen interview transcripts (`JSON valid rate`, `exact criteria match`, `MAE`, `RMSE`, `within ±0.5`, `Pearson r`, latency, and estimated cost).

## Commands
Run Hybrid RAG evaluation:
```bash
.venv/bin/python -m evaluation.eval_rag
```

Run API Evaluator benchmark (`gpt-4o-mini`):
```bash
.venv/bin/python -m evaluation.eval_evaluator --api-model gpt-4o-mini
```

Score offline GPU predictions (`Base Qwen2.5-7B` or `Fine-tuned QLoRA`):
```bash
.venv/bin/python -m evaluation.eval_evaluator \
  --score-preds evaluation/reports/qwen_ft_predictions.jsonl \
  --score-model-name qwen2.5-7b-qlora
```

## Enabling Langfuse Tracing
Add these variables to `.env`:
```env
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com
```
