import Link from "next/link";
import { ArrowRight, CheckCircle2, Database, Layers, ShieldCheck, Sparkles } from "lucide-react";

const VERIFIED_STATS = [
  { label: "Indexed Docs", value: "108", note: "System Design Primer, KPS, AWS, Discord, Netflix, Uber" },
  { label: "Hybrid RAG Hit@5", value: "96.7%", note: "Measured on 30 unseen golden questions" },
  { label: "Faithfulness", value: "0.993", note: "LLM-as-a-Judge RAGAS-style evaluation" },
  { label: "QLoRA Val MAE", value: "0.133", note: "Down from 0.977 base Qwen2.5-7B-Instruct" },
];

const PIPELINE = [
  {
    step: "01",
    title: "Content Agent",
    desc: "Reads the scenario rubric from FastMCP resources, pulls grounding chunks via Hybrid RAG, and checks your prior weak topics.",
  },
  {
    step: "02",
    title: "Simulator Agent",
    desc: "Conducts a multi-turn System Design interview with anti-injection guardrails while keeping strict character discipline.",
  },
  {
    step: "03",
    title: "Evaluator Agent",
    desc: "Grades your transcript strictly on 1–5 anchors, persists scores to PostgreSQL, and computes deterministic weighted totals.",
  },
  {
    step: "04",
    title: "Adaptive Drills",
    desc: "Generates targeted mini-challenges grounded in real reference diagrams for every weak topic uncovered in the session.",
  },
];

export default function HomePage() {
  return (
    <div className="bg-canvas">
      {/* Hero */}
      <section className="border-b border-line">
        <div className="mx-auto max-w-7xl px-4 py-20 sm:px-6 md:py-28 lg:px-8">
          <div className="grid grid-cols-1 items-end gap-12 lg:grid-cols-12">
            <div className="lg:col-span-8">
              <p className="inline-flex items-center gap-2 rounded-md border border-line bg-surface px-3 py-1 font-mono text-xs font-medium text-accent">
                <Sparkles className="h-3.5 w-3.5" />
                Multi-Agent · FastMCP · Hybrid RAG · QLoRA
              </p>
              <h1 className="mt-6 text-4xl font-semibold tracking-tight text-ink sm:text-5xl lg:text-6xl">
                Practice System Design interviews with rubric-grounded feedback.
              </h1>
              <p className="mt-6 max-w-2xl text-lg leading-relaxed text-muted">
                EduSim-Agent pairs a LangGraph multi-agent interviewer with a custom MCP server,
                pgvector + full-text Hybrid RAG, and a fine-tuned 7B evaluator so every session ends
                with evidence-backed scores and targeted drills.
              </p>
              <div className="mt-8 flex flex-wrap items-center gap-3">
                <Link
                  href="/studio"
                  className="inline-flex items-center gap-2 whitespace-nowrap rounded-md bg-accent px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-accent-hover"
                >
                  Launch Simulation Studio
                  <ArrowRight className="h-4 w-4" />
                </Link>
                <Link
                  href="/about"
                  className="inline-flex items-center gap-2 whitespace-nowrap rounded-md border border-line bg-surface px-5 py-2.5 text-sm font-medium text-ink transition-colors hover:border-ink/30"
                >
                  Read Architecture & Benchmarks
                </Link>
              </div>
            </div>

            <div className="lg:col-span-4">
              <div className="rounded-lg border border-line bg-surface p-5">
                <p className="font-mono text-xs font-semibold uppercase tracking-wider text-muted">
                  Access Required
                </p>
                <ul className="mt-4 space-y-3 text-sm text-ink">
                  <li className="flex items-start gap-2.5">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-pass" />
                    <span>Sign in with Google (Gmail) or create a local account</span>
                  </li>
                  <li className="flex items-start gap-2.5">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-pass" />
                    <span>18 curated scenarios across Junior, Mid, and Senior tracks</span>
                  </li>
                  <li className="flex items-start gap-2.5">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-pass" />
                    <span>Persistent interview history, diagrams, and adaptive drills</span>
                  </li>
                </ul>
                <Link
                  href="/login"
                  className="mt-5 flex w-full items-center justify-center rounded-md border border-line bg-canvas px-4 py-2 text-sm font-medium text-ink transition-colors hover:border-ink/40"
                >
                  Sign in or Register
                </Link>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Verified Metrics Strip */}
      <section className="border-b border-line bg-surface">
        <div className="mx-auto grid max-w-7xl grid-cols-1 divide-y divide-line px-4 sm:grid-cols-2 sm:divide-y-0 sm:divide-x sm:px-6 lg:grid-cols-4 lg:px-8">
          {VERIFIED_STATS.map((stat) => (
            <div key={stat.label} className="py-8 sm:px-6 first:sm:pl-0 last:sm:pr-0">
              <p className="font-mono text-3xl font-semibold tracking-tight text-ink">
                {stat.value}
              </p>
              <p className="mt-1 text-sm font-medium text-ink">{stat.label}</p>
              <p className="mt-1 text-xs leading-relaxed text-muted">{stat.note}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Pipeline Section */}
      <section className="border-b border-line">
        <div className="mx-auto max-w-7xl px-4 py-20 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <p className="font-mono text-xs font-semibold uppercase tracking-wider text-accent">
              End-to-End Loop
            </p>
            <h2 className="mt-2 text-3xl font-semibold tracking-tight text-ink">
              Four stages inside one LangGraph workflow
            </h2>
            <p className="mt-3 text-base text-muted">
              Every retrieval call, rubric read, and score write travels through the standardized
              EduSim-Agent MCP server so the data layer stays cleanly decoupled.
            </p>
          </div>

          <div className="mt-12 grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-4">
            {PIPELINE.map((item) => (
              <div
                key={item.step}
                className="flex flex-col rounded-lg border border-line bg-surface p-6"
              >
                <span className="font-mono text-xs font-semibold text-accent">
                  {item.step}
                </span>
                <h3 className="mt-3 text-lg font-semibold text-ink">{item.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted">{item.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Core Pillars */}
      <section>
        <div className="mx-auto max-w-7xl px-4 py-20 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 gap-8 md:grid-cols-3">
            <div className="rounded-lg border border-line bg-surface p-6">
              <Database className="h-5 w-5 text-accent" />
              <h3 className="mt-4 text-base font-semibold text-ink">Clean Hybrid Knowledge Base</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted">
                2,191 chunks indexed in PostgreSQL with pgvector HNSW (1536d) and GIN full-text
                search. All 344 embedded diagrams are stored separately in{" "}
                <code className="font-mono text-xs text-ink">document_images</code> so base64 never
                pollutes vector embeddings.
              </p>
            </div>
            <div className="rounded-lg border border-line bg-surface p-6">
              <Layers className="h-5 w-5 text-accent" />
              <h3 className="mt-4 text-base font-semibold text-ink">Custom FastMCP Server</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted">
                Exposes 5 tools, 2 resource URI templates, and 2 prompt templates over stdio or
                streamable HTTP — reusable by LangGraph, MCP Inspector, Claude Desktop, and Cursor.
              </p>
            </div>
            <div className="rounded-lg border border-line bg-surface p-6">
              <ShieldCheck className="h-5 w-5 text-accent" />
              <h3 className="mt-4 text-base font-semibold text-ink">Guardrails & Honest Grading</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted">
                Input guardrails deflect prompt-injection attempts and keep the interviewer in
                character. Rubric scores are verified against explicit 1–5 anchors and weighted
                deterministically.
              </p>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
