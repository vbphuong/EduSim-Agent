import Link from "next/link";
import { ArrowRight } from "lucide-react";

const RAG_ROWS = [
  { mode: "vector_only (pgvector HNSW)", hit1: "0.8333", hit3: "0.9333", hit5: "0.9667", mrr: "0.8861", lat: "491.1 ms" },
  { mode: "fts_only (PostgreSQL tsvector)", hit1: "0.2333", hit3: "0.2333", hit5: "0.2333", mrr: "0.2333", lat: "15.3 ms" },
  { mode: "hybrid_rrf (Vector + FTS + RRF)", hit1: "0.8333", hit3: "0.9333", hit5: "0.9667", mrr: "0.8861", lat: "419.1 ms" },
];

const EVAL_ROWS = [
  { model: "gpt-4o-mini (Prompted API v1)", dataset: "Golden Eval (n=60, unseen)", valid: "100.0%", mae: "0.5892", note: "Pearson r = 0.8831, ~4.08s/sample" },
  { model: "Qwen2.5-7B-Instruct (Base)", dataset: "Synthetic Val (n=15)", valid: "86.7%", mae: "0.9770", note: "Zero-shot baseline on RTX 5070 Ti" },
  { model: "Qwen2.5-7B-Instruct (QLoRA v2)", dataset: "Synthetic Val (n=25)", valid: "92.0%", mae: "0.1330", note: "3 epochs on 919 validated samples" },
];

const STACK = [
  { layer: "Data & Retrieval", tech: "Python ETL, OpenAI text-embedding-3-small, PostgreSQL 19, pgvector (HNSW), GIN FTS" },
  { layer: "Protocol Layer", tech: "Custom FastMCP Server (5 tools, 2 resources, 2 prompts) over stdio & HTTP" },
  { layer: "Agent Orchestration", tech: "LangGraph StateGraph, MemorySaver, Pydantic structured outputs, input guardrails" },
  { layer: "Fine-tuning & Eval", tech: "Unsloth QLoRA (Qwen2.5-7B-Instruct), RAGAS-style LLM-as-a-Judge, Langfuse tracing" },
  { layer: "Full-Stack Web", tech: "FastAPI (JWT + Google OAuth2 + SSE streaming), Next.js App Router, React, Tailwind" },
];

export default function AboutPage() {
  return (
    <div className="mx-auto max-w-5xl px-4 py-16 sm:px-6 lg:px-8">
      <div className="border-b border-line pb-10">
        <p className="font-mono text-xs font-semibold uppercase tracking-wider text-accent">
          About EduSim-Agent
        </p>
        <h1 className="mt-2 text-4xl font-semibold tracking-tight text-ink">
          Engineering behind the simulation platform
        </h1>
        <p className="mt-4 max-w-3xl text-base leading-relaxed text-muted">
          EduSim-Agent was built to go beyond generic Q&amp;A chatbots. It models a full adaptive
          learning loop: ingesting real System Design literature, decoupling data behind a custom
          MCP server, orchestrating specialized agents in LangGraph, fine-tuning a compact evaluator
          model with QLoRA, and measuring quality on an unseen Golden Evaluation Set.
        </p>
      </div>

      {/* Tech Stack Table */}
      <section className="mt-12">
        <h2 className="text-2xl font-semibold tracking-tight text-ink">Architecture Stack</h2>
        <div className="mt-4 overflow-x-auto rounded-lg border border-line bg-surface">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-line bg-canvas font-mono text-xs uppercase text-muted">
              <tr>
                <th className="px-4 py-3">Layer</th>
                <th className="px-4 py-3">Technologies</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {STACK.map((row) => (
                <tr key={row.layer}>
                  <td className="whitespace-nowrap px-4 py-3 font-medium text-ink">{row.layer}</td>
                  <td className="px-4 py-3 text-muted">{row.tech}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* RAG Benchmark Table */}
      <section className="mt-12">
        <h2 className="text-2xl font-semibold tracking-tight text-ink">
          Hybrid RAG Benchmark (30 Golden Questions)
        </h2>
        <p className="mt-2 text-sm text-muted">
          RAGAS-style LLM-as-a-Judge on <code className="font-mono text-xs text-ink">hybrid_rrf</code>{" "}
          top-5 achieved <strong className="text-ink">0.9933 Faithfulness</strong> and{" "}
          <strong className="text-ink">0.9867 Context Recall</strong>.
        </p>
        <div className="mt-4 overflow-x-auto rounded-lg border border-line bg-surface">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-line bg-canvas font-mono text-xs uppercase text-muted">
              <tr>
                <th className="px-4 py-3">Mode</th>
                <th className="px-4 py-3">Hit@1</th>
                <th className="px-4 py-3">Hit@3</th>
                <th className="px-4 py-3">Hit@5</th>
                <th className="px-4 py-3">MRR</th>
                <th className="px-4 py-3">Avg Latency</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line font-mono text-xs">
              {RAG_ROWS.map((r) => (
                <tr key={r.mode} className={r.mode.startsWith("hybrid") ? "bg-accent/[0.04]" : ""}>
                  <td className="px-4 py-3 font-sans text-sm font-medium text-ink">{r.mode}</td>
                  <td className="px-4 py-3">{r.hit1}</td>
                  <td className="px-4 py-3">{r.hit3}</td>
                  <td className="px-4 py-3">{r.hit5}</td>
                  <td className="px-4 py-3">{r.mrr}</td>
                  <td className="px-4 py-3">{r.lat}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Evaluator Benchmark Table */}
      <section className="mt-12">
        <h2 className="text-2xl font-semibold tracking-tight text-ink">Evaluator Benchmark</h2>
        <div className="mt-4 overflow-x-auto rounded-lg border border-line bg-surface">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-line bg-canvas font-mono text-xs uppercase text-muted">
              <tr>
                <th className="px-4 py-3">Model</th>
                <th className="px-4 py-3">Dataset</th>
                <th className="px-4 py-3">Valid JSON</th>
                <th className="px-4 py-3">MAE</th>
                <th className="px-4 py-3">Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {EVAL_ROWS.map((r) => (
                <tr key={r.model} className={r.model.includes("QLoRA") ? "bg-pass/[0.05]" : ""}>
                  <td className="px-4 py-3 font-medium text-ink">{r.model}</td>
                  <td className="px-4 py-3 text-muted">{r.dataset}</td>
                  <td className="px-4 py-3 font-mono text-xs">{r.valid}</td>
                  <td className="px-4 py-3 font-mono text-xs font-semibold text-ink">{r.mae}</td>
                  <td className="px-4 py-3 text-muted">{r.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="mt-12 flex flex-wrap gap-3">
        <Link
          href="/studio"
          className="inline-flex items-center gap-2 rounded-md bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-hover"
        >
          Try the Studio
          <ArrowRight className="h-4 w-4" />
        </Link>
        <Link
          href="/contact"
          className="inline-flex items-center gap-2 rounded-md border border-line bg-surface px-5 py-2.5 text-sm font-medium text-ink hover:border-ink/30"
        >
          Get in touch
        </Link>
      </div>
    </div>
  );
}
