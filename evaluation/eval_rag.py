#!/usr/bin/env python3
"""
Phase 5 RAG Evaluation over data/golden_eval/rag_eval.jsonl (30 questions).

Compares 3 retrieval modes on the live PostgreSQL + pgvector database:
  1. Vector-only (pgvector HNSW cosine)
  2. FTS-only (PostgreSQL tsvector GIN / ts_rank_cd)
  3. Hybrid (Vector + FTS + RRF)

Measures:
  - Hit@1, Hit@3, Hit@5 (by expected_source filename)
  - MRR (Mean Reciprocal Rank)
  - Average Latency (ms)
  - LLM-as-a-Judge RAGAS-style Faithfulness & Context Recall (on Hybrid top-5)
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from openai import OpenAI
from pydantic import BaseModel, Field
from sqlalchemy import text

from mcp_server.db import get_engine
from mcp_server.rag import hybrid_search

load_dotenv()


class RAGJudgeScore(BaseModel):
    faithfulness: float = Field(ge=0.0, le=1.0, description="0-1: Can the ground truth answer be supported by retrieved contexts without hallucination?")
    context_recall: float = Field(ge=0.0, le=1.0, description="0-1: What fraction of key facts from ground_truth appear in the retrieved contexts?")
    reason: str = Field(description="Brief 1-sentence justification.")


def _embed(client: OpenAI, query: str) -> str:
    model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
    vec = client.embeddings.create(model=model, input=[query]).data[0].embedding
    return "[" + ",".join(f"{x:.8f}" for x in vec) + "]"


def _vector_search(qvec: str, top_k: int = 5) -> list[dict[str, Any]]:
    engine = get_engine()
    sql = text(
        """
        SELECT c.metadata->>'filename' AS filename,
               c.metadata->>'section_title' AS section_title,
               c.content
        FROM document_chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE d.status = 'ready' AND d.visibility = 'public'
        ORDER BY c.embedding <=> CAST(:qvec AS vector)
        LIMIT :k
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(sql, {"qvec": qvec, "k": top_k}).fetchall()
    return [{"filename": r[0], "section_title": r[1], "content": r[2]} for r in rows]


def _fts_search(query: str, top_k: int = 5) -> list[dict[str, Any]]:
    engine = get_engine()
    sql = text(
        """
        SELECT c.metadata->>'filename' AS filename,
               c.metadata->>'section_title' AS section_title,
               c.content
        FROM document_chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE d.status = 'ready' AND d.visibility = 'public'
          AND c.fts @@ websearch_to_tsquery('english', :q)
        ORDER BY ts_rank_cd(c.fts, websearch_to_tsquery('english', :q)) DESC
        LIMIT :k
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(sql, {"q": query, "k": top_k}).fetchall()
    return [{"filename": r[0], "section_title": r[1], "content": r[2]} for r in rows]


def _compute_rank(hits: list[dict[str, Any]], expected_source: str) -> int | None:
    target = expected_source.strip().lower()
    for idx, h in enumerate(hits, 1):
        fn = str(h.get("filename") or h.get("source") or "").strip().lower()
        if fn == target or target in fn:
            return idx
    return None


def _summarize_mode(ranks: list[int | None], latencies_ms: list[float]) -> dict[str, Any]:
    n = len(ranks)
    hit1 = sum(1 for r in ranks if r == 1) / n
    hit3 = sum(1 for r in ranks if r is not None and r <= 3) / n
    hit5 = sum(1 for r in ranks if r is not None and r <= 5) / n
    mrr = sum((1.0 / r) for r in ranks if r is not None) / n
    return {
        "n": n,
        "hit_at_1": round(hit1, 4),
        "hit_at_3": round(hit3, 4),
        "hit_at_5": round(hit5, 4),
        "mrr": round(mrr, 4),
        "avg_latency_ms": round(statistics.mean(latencies_ms), 1),
        "p95_latency_ms": round(sorted(latencies_ms)[int(len(latencies_ms) * 0.95) - 1], 1),
    }


def run_rag_eval(eval_path: Path, out_path: Path, top_k: int = 5, run_judge: bool = True) -> dict[str, Any]:
    items = [json.loads(line) for line in eval_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    oa = OpenAI()
    judge = (
        ChatOpenAI(model=os.getenv("EVALUATOR_LLM_MODEL", "gpt-4o-mini"), temperature=0.0).with_structured_output(
            RAGJudgeScore
        )
        if run_judge
        else None
    )

    vec_ranks: list[int | None] = []
    fts_ranks: list[int | None] = []
    hyb_ranks: list[int | None] = []
    vec_lat: list[float] = []
    fts_lat: list[float] = []
    hyb_lat: list[float] = []

    faith_scores: list[float] = []
    recall_scores: list[float] = []
    per_item: list[dict[str, Any]] = []

    print(f"Evaluating RAG on {len(items)} golden questions (top_k={top_k})...")
    for idx, item in enumerate(items, 1):
        q = item["question"]
        expected = item["expected_source"]
        gt = item["ground_truth"]

        # Vector-only
        t0 = time.perf_counter()
        qvec = _embed(oa, q)
        v_hits = _vector_search(qvec, top_k=top_k)
        vec_lat.append((time.perf_counter() - t0) * 1000)
        v_rank = _compute_rank(v_hits, expected)
        vec_ranks.append(v_rank)

        # FTS-only
        t0 = time.perf_counter()
        f_hits = _fts_search(q, top_k=top_k)
        fts_lat.append((time.perf_counter() - t0) * 1000)
        f_rank = _compute_rank(f_hits, expected)
        fts_ranks.append(f_rank)

        # Hybrid (Vector + FTS + RRF)
        t0 = time.perf_counter()
        h_hits = hybrid_search(q, top_k=top_k)
        hyb_lat.append((time.perf_counter() - t0) * 1000)
        # Convert metadata source to filename lookup using db_chunk_id or source string
        h_for_rank = [
            {
                "filename": _match_source(h, expected),
                "section_title": h.get("section_title"),
                "content": h.get("content"),
            }
            for h in h_hits
        ]
        h_rank = _compute_rank(h_for_rank, expected)
        hyb_ranks.append(h_rank)

        # LLM-as-a-Judge Faithfulness & Context Recall (on Hybrid top-k)
        judge_res: dict[str, Any] | None = None
        if judge is not None:
            ctx_text = "\n\n---\n\n".join(
                f"[{h.get('topic')} | {h.get('section_title')}]\n{h.get('content', '')[:800]}"
                for h in h_hits
            )
            prompt = (
                "Evaluate retrieval quality for this technical System Design QA item.\n\n"
                f"Question: {q}\n\n"
                f"Ground Truth Answer: {gt}\n\n"
                f"Retrieved Contexts:\n{ctx_text}\n\n"
                "Score `faithfulness` (0-1: how faithfully the contexts support the ground truth without contradiction) "
                "and `context_recall` (0-1: fraction of ground truth key facts present in the retrieved contexts)."
            )
            js: RAGJudgeScore = judge.invoke([HumanMessage(content=prompt)])
            faith_scores.append(js.faithfulness)
            recall_scores.append(js.context_recall)
            judge_res = js.model_dump()

        per_item.append(
            {
                "eval_id": item["eval_id"],
                "topic": item["topic"],
                "expected_source": expected,
                "ranks": {"vector": v_rank, "fts": f_rank, "hybrid": h_rank},
                "judge": judge_res,
            }
        )
        if idx % 10 == 0 or idx == len(items):
            print(f"  Progress: {idx}/{len(items)}")

    report = {
        "dataset": str(eval_path),
        "top_k": top_k,
        "modes": {
            "vector_only": _summarize_mode(vec_ranks, vec_lat),
            "fts_only": _summarize_mode(fts_ranks, fts_lat),
            "hybrid_rrf": _summarize_mode(hyb_ranks, hyb_lat),
        },
        "ragas_llm_judge": {
            "avg_faithfulness": round(statistics.mean(faith_scores), 4) if faith_scores else None,
            "avg_context_recall": round(statistics.mean(recall_scores), 4) if recall_scores else None,
        },
        "items": per_item,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def _match_source(hit: dict[str, Any], expected_source: str) -> str:
    """Resolve hybrid_search result filename against expected_source."""
    src = str(hit.get("source") or "")
    # Compare stem against expected filename stem
    exp_stem = Path(expected_source).stem.lower()
    if exp_stem in src.lower():
        return expected_source
    # Also check via db_chunk_id lookup for exactness
    db_cid = hit.get("db_chunk_id")
    if db_cid is not None:
        engine = get_engine()
        with engine.connect() as conn:
            fn = conn.execute(
                text("SELECT metadata->>'filename' FROM document_chunks WHERE id = :id"),
                {"id": int(db_cid)},
            ).scalar()
        if fn:
            return str(fn)
    return src


def main() -> None:
    p = argparse.ArgumentParser(description="Run Phase 5 Hybrid RAG Evaluation.")
    p.add_argument("--eval-file", default="data/golden_eval/rag_eval.jsonl")
    p.add_argument("--out", default="evaluation/reports/rag_eval_report.json")
    p.add_argument("--top-k", type=int, default=5)
    p.add_argument("--no-judge", action="store_true")
    args = p.parse_args()

    report = run_rag_eval(
        eval_path=Path(args.eval_file),
        out_path=Path(args.out),
        top_k=args.top_k,
        run_judge=not args.no_judge,
    )
    print(json.dumps({k: v for k, v in report.items() if k != "items"}, indent=2))


if __name__ == "__main__":
    main()
