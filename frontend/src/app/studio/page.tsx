"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { API_BASE, apiFetch, getStoredToken, ScenarioSummary } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  AlertTriangle,
  Award,
  BookOpen,
  CheckCircle2,
  Image as ImageIcon,
  Loader2,
  Play,
  Send,
  Terminal,
} from "lucide-react";

interface ChatTurn {
  role: "user" | "simulator" | "system";
  content: string;
}

interface McpCall {
  kind: string;
  name: string;
  summary: string;
}

interface RagImageMeta {
  id: string;
  image_key: string;
  alt_text: string;
  mime_type: string;
  size_bytes: number;
}

interface RagChunk {
  chunk_id: string;
  topic?: string;
  section_title?: string;
  content: string;
  images?: RagImageMeta[];
}

export default function StudioPage() {
  const router = useRouter();
  const { user, loading } = useAuth();

  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([]);
  const [filterDiff, setFilterDiff] = useState<string>("All");
  const [selectedScenarioId, setSelectedScenarioId] = useState<string>("");

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [activeScenario, setActiveScenario] = useState<any>(null);
  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [turnCount, setTurnCount] = useState(0);
  const [maxTurns, setMaxTurns] = useState(6);
  const [guardrailNotice, setGuardrailNotice] = useState(false);

  const [mcpCalls, setMcpCalls] = useState<McpCall[]>([]);
  const [ragChunks, setRagChunks] = useState<RagChunk[]>([]);
  const [loadedImages, setLoadedImages] = useState<Record<string, string>>({});
  const [loadingImageId, setLoadingImageId] = useState<string | null>(null);

  const [evaluation, setEvaluation] = useState<any>(null);
  const [drills, setDrills] = useState<any[]>([]);

  const [rightTab, setRightTab] = useState<"rubric" | "eval" | "mcp" | "rag">("rubric");
  const [busyStart, setBusyStart] = useState(false);
  const [busySend, setBusySend] = useState(false);
  const [busyEval, setBusyEval] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const chatEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
  }, [user, loading, router]);

  useEffect(() => {
    if (!user) return;
    apiFetch<{ scenarios: ScenarioSummary[] }>("/api/scenarios")
      .then((res) => {
        setScenarios(res.scenarios);
        if (res.scenarios.length > 0 && !selectedScenarioId) {
          setSelectedScenarioId(res.scenarios[0].scenario_id);
        }
      })
      .catch((err) => setError(err.message));
  }, [user, selectedScenarioId]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busySend]);

  if (loading || !user) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <Loader2 className="h-6 w-6 animate-spin text-accent" />
      </div>
    );
  }

  const filteredScenarios =
    filterDiff === "All"
      ? scenarios
      : scenarios.filter((s) => s.difficulty === filterDiff);

  const handleStart = async () => {
    if (!selectedScenarioId) return;
    setBusyStart(true);
    setError(null);
    setEvaluation(null);
    setDrills([]);
    setGuardrailNotice(false);
    setLoadedImages({});
    try {
      const res = await apiFetch("/api/sessions", {
        method: "POST",
        body: JSON.stringify({ scenario_id: selectedScenarioId, max_turns: 6 }),
      });
      setSessionId(res.session_id);
      setActiveScenario(res.scenario);
      setMessages(res.messages || []);
      setMcpCalls(res.mcp_tool_calls || []);
      setRagChunks(res.retrieved_context || []);
      setTurnCount(res.turn_count || 0);
      setMaxTurns(res.max_turns || 6);
      setRightTab("rubric");
    } catch (err: any) {
      setError(err.message || "Failed to start session.");
    } finally {
      setBusyStart(false);
    }
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sessionId || !input.trim() || busySend) return;
    const text = input.trim();
    setInput("");
    setError(null);
    setBusySend(true);
    setGuardrailNotice(false);

    // Optimistic user turn + placeholder simulator bubble for streaming
    setMessages((prev) => [
      ...prev,
      { role: "user", content: text },
      { role: "simulator", content: "" },
    ]);

    try {
      const token = getStoredToken();
      const resp = await fetch(`${API_BASE}/api/sessions/${sessionId}/message/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ message: text }),
      });
      if (!resp.ok || !resp.body) {
        throw new Error(`Streaming request failed (${resp.status})`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop() || "";

        for (const evt of events) {
          const line = evt.trim();
          if (!line.startsWith("data: ")) continue;
          const data = JSON.parse(line.slice(6));
          if (data.type === "token") {
            setMessages((prev) => {
              const copy = [...prev];
              const last = copy[copy.length - 1];
              if (last && last.role === "simulator") {
                copy[copy.length - 1] = {
                  ...last,
                  content: last.content + data.text,
                };
              }
              return copy;
            });
          } else if (data.type === "done") {
            const p = data.payload;
            setMessages(p.messages || []);
            setMcpCalls(p.mcp_tool_calls || []);
            setTurnCount(p.turn_count || 0);
            setGuardrailNotice(Boolean(p.guardrail_triggered));
          }
        }
      }
    } catch (err: any) {
      setError(err.message || "Failed to send message.");
    } finally {
      setBusySend(false);
    }
  };

  const handleEvaluate = async () => {
    if (!sessionId || busyEval) return;
    setBusyEval(true);
    setError(null);
    try {
      const res = await apiFetch(`/api/sessions/${sessionId}/evaluate`, {
        method: "POST",
      });
      setEvaluation(res.evaluation);
      setDrills(res.adaptive_drills || []);
      setMcpCalls(res.mcp_tool_calls || []);
      setRightTab("eval");
    } catch (err: any) {
      setError(err.message || "Evaluation failed.");
    } finally {
      setBusyEval(false);
    }
  };

  const handleLoadDiagram = async (imageId: string) => {
    if (loadedImages[imageId] || loadingImageId === imageId) return;
    setLoadingImageId(imageId);
    try {
      const img = await apiFetch<{ data_uri: string }>(`/api/images/${imageId}`);
      setLoadedImages((prev) => ({ ...prev, [imageId]: img.data_uri }));
    } catch (err: any) {
      setError(err.message || "Could not load diagram.");
    } finally {
      setLoadingImageId(null);
    }
  };

  const criteria =
    activeScenario?.rubric_schema?.criteria ||
    activeScenario?.criteria ||
    [];

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
      {/* Top Scenario Bar */}
      <div className="mb-6 flex flex-col gap-3 rounded-lg border border-line bg-surface p-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-1 flex-wrap items-center gap-3">
          <select
            value={filterDiff}
            onChange={(e) => setFilterDiff(e.target.value)}
            className="rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent"
          >
            <option value="All">All levels</option>
            <option value="Junior">Junior</option>
            <option value="Mid">Mid</option>
            <option value="Senior">Senior</option>
          </select>

          <select
            value={selectedScenarioId}
            onChange={(e) => setSelectedScenarioId(e.target.value)}
            className="min-w-[260px] flex-1 rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent"
          >
            {filteredScenarios.map((sc) => (
              <option key={sc.scenario_id} value={sc.scenario_id}>
                [{sc.difficulty}] {sc.title}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={handleStart}
            disabled={busyStart || !selectedScenarioId}
            className="inline-flex items-center gap-2 whitespace-nowrap rounded-md bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-50"
          >
            {busyStart ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Play className="h-4 w-4" />
            )}
            {sessionId ? "New Session" : "Start Interview"}
          </button>

          {sessionId && (
            <button
              onClick={handleEvaluate}
              disabled={busyEval || messages.length < 2}
              className="inline-flex items-center gap-2 whitespace-nowrap rounded-md border border-pass bg-pass/10 px-4 py-2 text-sm font-medium text-pass hover:bg-pass/20 disabled:opacity-50"
            >
              {busyEval ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Award className="h-4 w-4" />
              )}
              Finish &amp; Grade
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="mb-4 rounded-md border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Main 2-Column Workspace */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: Chat Simulation */}
        <div className="flex h-[680px] flex-col rounded-lg border border-line bg-surface lg:col-span-7">
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <div>
              <h2 className="text-sm font-semibold text-ink">
                {activeScenario?.title || "Simulation Chat"}
              </h2>
              <p className="font-mono text-[11px] text-muted">
                {sessionId
                  ? `Session ${sessionId.slice(0, 8)} · Turn ${turnCount}/${maxTurns}`
                  : "Select a scenario above and start your interview"}
              </p>
            </div>
            {guardrailNotice && (
              <span className="inline-flex items-center gap-1 rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-warn">
                <AlertTriangle className="h-3 w-3" />
                Guardrail Triggered
              </span>
            )}
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto p-4">
            {!sessionId ? (
              <div className="flex h-full flex-col items-center justify-center text-center text-muted">
                <Terminal className="h-8 w-8 text-line" />
                <p className="mt-3 text-sm font-medium text-ink">Ready when you are</p>
                <p className="mt-1 max-w-sm text-xs">
                  Pick a Junior, Mid, or Senior System Design scenario and click{" "}
                  <strong>Start Interview</strong>. The Content Agent will load the rubric and
                  context through EduSim MCP Server.
                </p>
              </div>
            ) : (
              messages.map((m, idx) => (
                <div
                  key={idx}
                  className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  <div
                    className={`max-w-[85%] rounded-lg px-4 py-2.5 text-sm leading-relaxed ${
                      m.role === "user"
                        ? "bg-accent text-white"
                        : "border border-line bg-canvas text-ink"
                    }`}
                  >
                    <p className="mb-1 font-mono text-[10px] uppercase tracking-wider opacity-70">
                      {m.role === "user" ? "Candidate" : "Interviewer"}
                    </p>
                    <p className="whitespace-pre-wrap">
                      {m.content || (busySend ? "..." : "")}
                    </p>
                  </div>
                </div>
              ))
            )}
            <div ref={chatEndRef} />
          </div>

          <form onSubmit={handleSend} className="border-t border-line p-3">
            <div className="flex gap-2">
              <input
                disabled={!sessionId || busySend || Boolean(evaluation)}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder={
                  !sessionId
                    ? "Start an interview first..."
                    : evaluation
                    ? "Session completed. Start a new session to practice again."
                    : "Explain your architecture, trade-offs, and failure handling..."
                }
                className="flex-1 rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={!sessionId || busySend || !input.trim() || Boolean(evaluation)}
                className="inline-flex items-center gap-1.5 rounded-md bg-ink px-4 py-2 text-sm font-medium text-white hover:bg-ink/90 disabled:opacity-40"
              >
                {busySend ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Send className="h-4 w-4" />
                )}
                Send
              </button>
            </div>
          </form>
        </div>

        {/* Right: Rubric / Evaluation / MCP Trace / RAG Context */}
        <div className="flex h-[680px] flex-col rounded-lg border border-line bg-surface lg:col-span-5">
          <div className="grid grid-cols-4 border-b border-line text-xs font-medium">
            {[
              { id: "rubric", label: "Rubric", icon: BookOpen },
              { id: "eval", label: "Score", icon: Award },
              { id: "mcp", label: "MCP", icon: Terminal },
              { id: "rag", label: "RAG", icon: ImageIcon },
            ].map((tab) => {
              const Icon = tab.icon;
              return (
                <button
                  key={tab.id}
                  onClick={() => setRightTab(tab.id as any)}
                  className={`flex items-center justify-center gap-1.5 border-b-2 py-3 transition-colors ${
                    rightTab === tab.id
                      ? "border-accent text-accent"
                      : "border-transparent text-muted hover:text-ink"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {tab.label}
                </button>
              );
            })}
          </div>

          <div className="flex-1 overflow-y-auto p-4 text-sm">
            {rightTab === "rubric" && (
              <div className="space-y-4">
                {!activeScenario ? (
                  <p className="text-xs text-muted">
                    Start an interview to inspect its rubric criteria and learning objectives.
                  </p>
                ) : (
                  <>
                    <div>
                      <p className="font-mono text-[11px] uppercase text-muted">Context</p>
                      <p className="mt-1 text-xs leading-relaxed text-ink">
                        {activeScenario.prompt_context}
                      </p>
                    </div>
                    <div>
                      <p className="font-mono text-[11px] uppercase text-muted">
                        Grading Criteria (1–5)
                      </p>
                      <div className="mt-2 space-y-2.5">
                        {criteria.map((c: any) => (
                          <div key={c.name} className="rounded-md border border-line bg-canvas p-3">
                            <div className="flex items-center justify-between">
                              <span className="font-mono text-xs font-semibold text-ink">
                                {c.name}
                              </span>
                              <span className="font-mono text-[11px] text-accent">
                                {Math.round(c.weight * 100)}%
                              </span>
                            </div>
                            <p className="mt-1 text-xs text-muted">{c.description}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  </>
                )}
              </div>
            )}

            {rightTab === "eval" && (
              <div className="space-y-4">
                {!evaluation ? (
                  <p className="text-xs text-muted">
                    Click <strong>Finish &amp; Grade</strong> when ready to run the Evaluator Agent
                    and generate adaptive drills.
                  </p>
                ) : (
                  <>
                    <div className="rounded-lg border border-pass/30 bg-pass/5 p-4">
                      <p className="font-mono text-xs uppercase text-pass">Overall Score</p>
                      <p className="mt-1 font-mono text-3xl font-semibold text-ink">
                        {evaluation.overall_score} / 5.0
                      </p>
                      <p className="mt-2 text-xs leading-relaxed text-muted">
                        {evaluation.feedback_summary}
                      </p>
                    </div>

                    <div className="space-y-2">
                      {Object.entries(evaluation.rubric_scores || {}).map(([name, val]: any) => (
                        <div key={name} className="rounded-md border border-line bg-canvas p-3">
                          <div className="flex items-center justify-between">
                            <span className="font-mono text-xs font-semibold text-ink">{name}</span>
                            <span className="rounded bg-ink px-1.5 py-0.5 font-mono text-[11px] text-white">
                              {val.score}/5
                            </span>
                          </div>
                          <p className="mt-1 text-xs text-muted">
                            <strong className="text-ink">Evidence:</strong> {val.evidence}
                          </p>
                          <p className="mt-0.5 text-xs text-muted">
                            <strong className="text-ink">Gap:</strong> {val.gap}
                          </p>
                        </div>
                      ))}
                    </div>

                    {drills.length > 0 && (
                      <div>
                        <p className="font-mono text-[11px] uppercase text-muted">
                          Adaptive Drills Saved ({drills.length})
                        </p>
                        <div className="mt-2 space-y-2">
                          {drills.map((d, i) => (
                            <div key={i} className="rounded-md border border-line p-3">
                              <p className="flex items-center gap-1.5 text-xs font-semibold text-ink">
                                <CheckCircle2 className="h-3.5 w-3.5 text-pass" />
                                {d.drill_title}
                              </p>
                              <p className="mt-1 text-xs text-muted">{d.question_prompt}</p>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </>
                )}
              </div>
            )}

            {rightTab === "mcp" && (
              <div className="space-y-2">
                {mcpCalls.length === 0 ? (
                  <p className="text-xs text-muted">MCP tool, resource, and prompt calls appear here.</p>
                ) : (
                  mcpCalls.map((c, i) => (
                    <div key={i} className="rounded-md border border-line bg-canvas p-2.5 font-mono text-xs">
                      <span className="mr-2 rounded bg-accent/10 px-1.5 py-0.5 text-[10px] uppercase text-accent">
                        {c.kind}
                      </span>
                      <span className="font-semibold text-ink">{c.name}</span>
                      <p className="mt-1 font-sans text-xs text-muted">{c.summary}</p>
                    </div>
                  ))
                )}
              </div>
            )}

            {rightTab === "rag" && (
              <div className="space-y-3">
                {ragChunks.length === 0 ? (
                  <p className="text-xs text-muted">
                    Grounding chunks retrieved via Hybrid RAG appear here.
                  </p>
                ) : (
                  ragChunks.map((ch) => (
                    <div key={ch.chunk_id} className="rounded-md border border-line bg-canvas p-3">
                      <p className="font-mono text-[11px] font-semibold text-accent">
                        {ch.topic} · {ch.section_title}
                      </p>
                      <p className="mt-1 line-clamp-5 text-xs leading-relaxed text-muted">
                        {ch.content}
                      </p>
                      {ch.images && ch.images.length > 0 && (
                        <div className="mt-2 space-y-2">
                          {ch.images.map((img) => (
                            <div key={img.id}>
                              {loadedImages[img.id] ? (
                                // eslint-disable-next-line @next/next/no-img-element
                                <img
                                  src={loadedImages[img.id]}
                                  alt={img.alt_text || img.image_key}
                                  className="max-h-60 w-full rounded border border-line bg-white object-contain"
                                />
                              ) : (
                                <button
                                  onClick={() => handleLoadDiagram(img.id)}
                                  className="inline-flex items-center gap-1.5 rounded border border-line bg-surface px-2.5 py-1 text-xs font-medium text-ink hover:border-accent"
                                >
                                  {loadingImageId === img.id ? (
                                    <Loader2 className="h-3 w-3 animate-spin" />
                                  ) : (
                                    <ImageIcon className="h-3 w-3 text-accent" />
                                  )}
                                  Load diagram: {img.alt_text || img.image_key}
                                </button>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
