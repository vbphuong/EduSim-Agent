# Phase 4 — QLoRA Fine-tuning (Evaluator Agent)

This directory prepares the validated **Group 3 Synthetic Dataset** and provides a ready-to-run **QLoRA** fine-tuning notebook for **`Qwen/Qwen2.5-7B-Instruct`**.

## Files
- [prepare_dataset.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/training/prepare_dataset.py): Validates all raw batches (`data/synthetic/raw_batches/`), deduplicates transcripts, verifies rubric criterion names and weighted `overall_score`, and writes stratified `train.jsonl` / `val.jsonl`.
- [finetune_evaluator_qlora.ipynb](file:///Users/macos/Documents/Self-project/EduSim-Agent/training/finetune_evaluator_qlora.ipynb): Ready-to-run Google Colab / Kaggle GPU notebook using **Unsloth** + **TRL (`SFTTrainer`)**.

## Quick Start
1. Re-run dataset prep locally (whenever new batches are added):
   ```bash
   .venv/bin/python -m training.prepare_dataset
   ```
2. Push `data/synthetic/train.jsonl` and `data/synthetic/val.jsonl` to GitHub (or upload them directly into Colab).
3. Open [finetune_evaluator_qlora.ipynb](file:///Users/macos/Documents/Self-project/EduSim-Agent/training/finetune_evaluator_qlora.ipynb) in Google Colab / Kaggle, select **GPU (T4 16 GB or better)**, and run all cells (~20–35 minutes on T4).
4. Record the printed `Base model metrics` vs `Fine-tuned model metrics` (`json_valid_rate` and `mae`) for Phase 5 benchmarking.
5. Optionally set `PUSH_TO_HF = True` in the last cell to save the LoRA adapter to HuggingFace Hub.

## Dataset Summary (`dataset_report.json`)
- Raw batches: **54 files** (`1,080` samples)
- Clean samples: **`1,022`** (`919` train / `103` val)
- Duplicates dropped: **`57`** | Invalid turn count dropped: **`1`** | `gap` normalized: **`4`**
- Parse errors: **`0`** | Schema errors: **`0`** | Weighted score math errors: **`0`**

> **Important for Phase 5 (Golden Eval Set):** Because all 18 seed scenarios appear in Group 3 training data, create **new unseen scenarios** (with new transcripts) for **Group 4 (`data/golden_eval/`)** to prevent train/test leakage.
