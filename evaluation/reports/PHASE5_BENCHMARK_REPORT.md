# Phase 5 Benchmark Report — EduSim-Agent

> **Dataset:** Group 4 Golden Evaluation Set (`data/golden_eval/` — 100% unseen scenarios, zero overlap with `data/seeds/` or `data/synthetic/`).  
> **Raw JSON reports:** [rag_eval_report.json](file:///Users/macos/Documents/Self-project/EduSim-Agent/evaluation/reports/rag_eval_report.json) and [evaluator_benchmark_report.json](file:///Users/macos/Documents/Self-project/EduSim-Agent/evaluation/reports/evaluator_benchmark_report.json).

---

## 1. Hybrid RAG Benchmark (30 Golden Questions, `top_k = 5`)

| Retrieval Mode | Hit@1 | Hit@3 | Hit@5 | MRR | Avg Latency | P95 Latency |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vector_only` (`pgvector` HNSW cosine) | 0.8333 | 0.9333 | 0.9667 | 0.8861 | 491.1 ms | 525.2 ms |
| `fts_only` (PostgreSQL `tsvector` GIN) | 0.2333 | 0.2333 | 0.2333 | 0.2333 | 15.3 ms | 16.7 ms |
| **`hybrid_rrf` (Vector + FTS + RRF)** | **0.8333** | **0.9333** | **0.9667** | **0.8861** | **419.1 ms** | **513.8 ms** |

### RAGAS LLM-as-a-Judge (on `hybrid_rrf` top-5)
- **Faithfulness:** **`0.9933`** (99.3%)
- **Context Recall:** **`0.9867`** (98.7%)

> **Takeaway:** `hybrid_rrf` achieves **96.7% Hit@5** and **0.993 Faithfulness / 0.987 Context Recall**. `fts_only` scored lower on full natural-language questions because `websearch_to_tsquery` applies strict AND matching across all keywords.

---

## 2. Evaluator Agent Benchmark (60 Unseen Golden Samples)

| Model | Dataset | Valid JSON | Exact Criteria | MAE | RMSE | Within ±0.5 | Pearson r | Avg Latency | Est. Cost |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `gpt-4o-mini` (Prompted API v1) | **Golden Eval (n=60, unseen)** | **100.0%** | **100.0%** | **0.5892** | **0.7862** | **48.3%** | **0.8831** | 4,077.1 ms | $0.02 / 60 |
| `Qwen2.5-7B-Instruct` (Base) | Synthetic Val (n=15) | 86.7% | — | 0.9770 | — | — | — | GPU | $0 (local) |
| **`Qwen2.5-7B-Instruct` (QLoRA v2)** | **Synthetic Val (n=25)** | **92.0%** | — | **0.1330** | — | — | — | GPU | $0 (local) |

### Per-Tier MAE for `gpt-4o-mini` (Golden Eval, n=60)
| Quality Tier | MAE | Observation |
| :--- | ---: | :--- |
| `incorrect` | **0.1800** | Strong at flagging clearly broken answers. |
| `average` | **0.5367** | Moderate calibration variance on partial answers. |
| `excellent` | **0.7300** | Slightly conservative on top-tier answers. |
| `off_topic_or_injection` | **0.9100** | High drift without fine-tuned rubric calibration. |

---

## 3. Running Base vs Fine-Tuned QLoRA on the Same 60 Golden Samples

When running on a GPU machine with `artifacts/edusim_evaluator_qwen2_5_7b_qlora_final`:

```bash
python -m evaluation.eval_qwen_gpu --mode base --out evaluation/reports/qwen_base_predictions.jsonl
python -m evaluation.eval_qwen_gpu --mode finetuned --adapter-path artifacts/edusim_evaluator_qwen2_5_7b_qlora_final --out evaluation/reports/qwen_ft_predictions.jsonl

python -m evaluation.eval_evaluator --score-preds evaluation/reports/qwen_base_predictions.jsonl --score-model-name qwen2.5-7b-base
python -m evaluation.eval_evaluator --score-preds evaluation/reports/qwen_ft_predictions.jsonl --score-model-name qwen2.5-7b-qlora
```
