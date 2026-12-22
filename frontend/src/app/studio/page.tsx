"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { API_BASE, apiFetch, getStoredToken, ScenarioSummary } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  AlertTriangle,
  ArrowDown,
  Award,
  BookOpen,
  Check,
  CheckCircle2,
  Copy,
  Image as ImageIcon,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  Play,
  Send,
  Sparkles,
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

function renderInlineMarkdown(text: string): React.ReactNode[] {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded bg-ink/[0.06] px-1.5 py-0.5 font-mono text-[12px] text-ink"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-ink">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function FormattedMessage({ content }: { content: string }) {
  const blocks = content.split(/(```[\s\S]*?```)/g);
  return (
    <div className="space-y-2.5 text-[14.5px] leading-relaxed">
      {blocks.map((block, bIdx) => {
        if (block.startsWith("```") && block.endsWith("```")) {
          const inner = block.slice(3, -3).replace(/^\w*\n/, "");
          return (
            <pre
              key={bIdx}
              className="overflow-x-auto rounded-lg border border-line bg-ink/[0.04] p-3 font-mono text-xs leading-relaxed text-ink"
            >
              <code>{inner}</code>
            </pre>
          );
        }
        const lines = block.split("\n");
        return (
          <div key={bIdx} className="space-y-1.5">
            {lines.map((line, lIdx) => {
              const trimmed = line.trim();
              if (!trimmed) return <div key={lIdx} className="h-1" />;
              if (/^#{1,3}\s+/.test(trimmed)) {
                return (
                  <p key={lIdx} className="pt-1 font-semibold text-ink">
                    {renderInlineMarkdown(trimmed.replace(/^#{1,3}\s+/, ""))}
                  </p>
                );
              }
              if (/^[-*•]\s+/.test(trimmed)) {
                return (
                  <div key={lIdx} className="flex gap-2 pl-1">
                    <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-accent/70" />
                    <p className="flex-1">
                      {renderInlineMarkdown(trimmed.replace(/^[-*•]\s+/, ""))}
                    </p>
                  </div>
                );
              }
              if (/^\d+\.\s+/.test(trimmed)) {
                const match = trimmed.match(/^(\d+\.)\s+(.*)$/);
                if (match) {
                  return (
                    <div key={lIdx} className="flex gap-2 pl-1">
                      <span className="shrink-0 font-mono text-xs font-semibold text-muted pt-0.5">
                        {match[1]}
                      </span>
                      <p className="flex-1">{renderInlineMarkdown(match[2])}</p>
                    </div>
                  );
                }
              }
              return (
                <p key={lIdx} className="whitespace-pre-wrap">
                  {renderInlineMarkdown(line)}
                </p>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}

function StudioContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const resumeSessionId = searchParams.get("session_id");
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
  const [showSidePanel, setShowSidePanel] = useState(true);
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [busyStart, setBusyStart] = useState(false);
  const [busyResume, setBusyResume] = useState(false);
  const [busySend, setBusySend] = useState(false);
  const [busyEval, setBusyEval] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const chatScrollRef = useRef<HTMLDivElement | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const resumedRef = useRef<string | null>(null);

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
    if (!user || !resumeSessionId || resumedRef.current === resumeSessionId) return;
    resumedRef.current = resumeSessionId;
    setBusyResume(true);
    setError(null);
    setLoadedImages({});
    apiFetch(`/api/sessions/${resumeSessionId}`)
      .then((res) => {
        setSessionId(res.session_id);
        setActiveScenario(res.scenario || null);
        if (res.scenario?.scenario_id) {
          setSelectedScenarioId(res.scenario.scenario_id);
        }
        const msgs = (res.messages || []).map((m: any) => ({
          role: m.role,
          content: m.content,
        }));
        setMessages(msgs);
        setTurnCount(msgs.filter((m: ChatTurn) => m.role === "user").length);
        setMaxTurns(6);
        setMcpCalls(res.mcp_tool_calls || []);
        setRagChunks(res.retrieved_context || []);
        setEvaluation(res.evaluation || null);
        setDrills(res.adaptive_drills || []);
        setGuardrailNotice(false);
        setRightTab(res.evaluation ? "eval" : "rubric");
      })
      .catch((err) => {
        setError(err.message || "Failed to load session.");
      })
      .finally(() => {
        setBusyResume(false);
      });
  }, [user, resumeSessionId]);

  const scrollToBottom = (behavior: ScrollBehavior = "smooth") => {
    chatEndRef.current?.scrollIntoView({ behavior });
  };

  useEffect(() => {
    const el = chatScrollRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    if (distanceFromBottom < 140) {
      scrollToBottom("smooth");
    }
  }, [messages, busySend]);

  useEffect(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 180)}px`;
  }, [input]);

  const handleChatScroll = () => {
    const el = chatScrollRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    setShowScrollBottom(distanceFromBottom > 180);
  };

  const handleCopyMessage = (idx: number, content: string) => {
    navigator.clipboard?.writeText(content);
    setCopiedIdx(idx);
    setTimeout(() => setCopiedIdx(null), 1600);
  };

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
      resumedRef.current = res.session_id;
      router.replace(`/studio?session_id=${res.session_id}`);
    } catch (err: any) {
      setError(err.message || "Failed to start session.");
    } finally {
      setBusyStart(false);
    }
  };

  const submitMessage = async () => {
    if (!sessionId || !input.trim() || busySend) return;
    const text = input.trim();
    setInput("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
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

  const handleSend = (e: React.FormEvent) => {
    e.preventDefault();
    submitMessage();
  };

  const handleComposerKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitMessage();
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
    <div className="mx-auto flex min-h-[calc(100vh-4rem)] max-w-[1600px] flex-col px-4 py-4 sm:px-6 lg:px-8">
      {/* Top Scenario Bar */}
      <div className="mb-4 flex flex-col gap-3 rounded-xl border border-line bg-surface p-3 lg:flex-row lg:items-center lg:justify-between">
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

      {/* Main Workspace */}
      <div
        className={`grid flex-1 grid-cols-1 gap-4 ${
          showSidePanel ? "lg:grid-cols-12" : "lg:grid-cols-1"
        }`}
      >
        {/* Left: Chat Simulation */}
        <div
          className={`relative flex h-[calc(100vh-11.5rem)] min-h-[540px] flex-col rounded-xl border border-line bg-surface ${
            showSidePanel ? "lg:col-span-7 xl:col-span-8" : "w-full"
          }`}
        >
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold text-ink">
                {activeScenario?.title || "Simulation Chat"}
              </h2>
              <p className="font-mono text-[11px] text-muted">
                {sessionId
                  ? `Session ${sessionId.slice(0, 8)} · Turn ${turnCount}/${maxTurns}`
                  : "Select a scenario above and start your interview"}
              </p>
            </div>
            <div className="flex items-center gap-2">
              {guardrailNotice && (
                <span className="inline-flex items-center gap-1 rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-warn">
                  <AlertTriangle className="h-3 w-3" />
                  Guardrail Triggered
                </span>
              )}
              <button
                type="button"
                onClick={() => setShowSidePanel((prev) => !prev)}
                title={showSidePanel ? "Expand chat (hide panel)" : "Show rubric & tools panel"}
                className="inline-flex items-center gap-1.5 rounded-md border border-line bg-canvas px-2.5 py-1.5 text-xs font-medium text-muted transition-colors hover:border-ink/30 hover:text-ink"
              >
                {showSidePanel ? (
                  <>
                    <PanelRightClose className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">Expand</span>
                  </>
                ) : (
                  <>
                    <PanelRightOpen className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">Panel</span>
                  </>
                )}
              </button>
            </div>
          </div>

          <div
            ref={chatScrollRef}
            onScroll={handleChatScroll}
            className="flex-1 overflow-y-auto px-4 py-6 sm:px-6"
          >
            <div className={`mx-auto space-y-6 ${showSidePanel ? "max-w-3xl" : "max-w-4xl"}`}>
              {busyResume ? (
                <div className="flex min-h-[380px] flex-col items-center justify-center text-center text-muted">
                  <Loader2 className="h-6 w-6 animate-spin text-accent" />
                  <p className="mt-2 text-xs">Loading interview session...</p>
                </div>
              ) : !sessionId ? (
                <div className="flex min-h-[380px] flex-col items-center justify-center text-center text-muted">
                  <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-line bg-canvas text-accent">
                    <Sparkles className="h-6 w-6" />
                  </div>
                  <p className="mt-4 text-base font-semibold text-ink">Ready when you are</p>
                  <p className="mt-1.5 max-w-md text-sm leading-relaxed text-muted">
                    Pick a Junior, Mid, or Senior System Design scenario and click{" "}
                    <strong className="text-ink">Start Interview</strong>. The Content Agent loads
                    the rubric and reference context via EduSim MCP Server.
                  </p>
                </div>
              ) : (
                messages.map((m, idx) => {
                  const isUser = m.role === "user";
                  const isLastEmpty =
                    !isUser && !m.content && idx === messages.length - 1 && busySend;
                  return (
                    <div
                      key={idx}
                      className={`group flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}
                    >
                      {!isUser && (
                        <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-canvas text-accent">
                          <Terminal className="h-4 w-4" />
                        </div>
                      )}

                      <div className={isUser ? "max-w-[80%]" : "min-w-0 flex-1"}>
                        <div
                          className={
                            isUser
                              ? "rounded-2xl rounded-tr-sm bg-accent px-4 py-3 text-[14.5px] leading-relaxed text-white shadow-sm"
                              : "pt-0.5 text-ink"
                          }
                        >
                          {isLastEmpty ? (
                            <div className="flex items-center gap-1.5 py-2">
                              <span className="h-2 w-2 animate-pulse rounded-full bg-accent/60" />
                              <span className="h-2 w-2 animate-pulse rounded-full bg-accent/60 [animation-delay:150ms]" />
                              <span className="h-2 w-2 animate-pulse rounded-full bg-accent/60 [animation-delay:300ms]" />
                            </div>
                          ) : isUser ? (
                            <p className="whitespace-pre-wrap">{m.content}</p>
                          ) : (
                            <FormattedMessage content={m.content} />
                          )}
                        </div>

                        {!isUser && m.content && (
                          <div className="mt-1.5 flex items-center gap-2 opacity-0 transition-opacity group-hover:opacity-100">
                            <button
                              type="button"
                              onClick={() => handleCopyMessage(idx, m.content)}
                              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] text-muted hover:bg-canvas hover:text-ink"
                            >
                              {copiedIdx === idx ? (
                                <>
                                  <Check className="h-3 w-3 text-pass" />
                                  Copied
                                </>
                              ) : (
                                <>
                                  <Copy className="h-3 w-3" />
                                  Copy
                                </>
                              )}
                            </button>
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })
              )}
              <div ref={chatEndRef} />
            </div>
          </div>

          {showScrollBottom && (
            <button
              type="button"
              onClick={() => scrollToBottom("smooth")}
              title="Scroll to latest message"
              className="absolute bottom-28 left-1/2 z-10 -translate-x-1/2 rounded-full border border-line bg-surface p-2 text-ink shadow-md transition-colors hover:bg-canvas"
            >
              <ArrowDown className="h-4 w-4" />
            </button>
          )}

          {/* Modern Composer */}
          <form onSubmit={handleSend} className="border-t border-line/60 bg-surface px-4 pb-3 pt-3 sm:px-6">
            <div className={`mx-auto ${showSidePanel ? "max-w-3xl" : "max-w-4xl"}`}>
              <div className="flex items-end gap-2 rounded-2xl border border-line bg-canvas px-3 py-2 shadow-sm transition-colors focus-within:border-accent/60 focus-within:bg-surface">
                <textarea
                  ref={textareaRef}
                  rows={1}
                  disabled={!sessionId || busySend || Boolean(evaluation)}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={handleComposerKeyDown}
                  placeholder={
                    !sessionId
                      ? "Start an interview first..."
                      : evaluation
                      ? "Session completed. Start a new session to practice again."
                      : "Explain your architecture, trade-offs, and failure handling..."
                  }
                  className="max-h-[180px] min-h-[28px] flex-1 resize-none bg-transparent py-1 text-[14.5px] leading-relaxed text-ink outline-none placeholder:text-muted/80 disabled:opacity-60"
                />
                <button
                  type="submit"
                  disabled={!sessionId || busySend || !input.trim() || Boolean(evaluation)}
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-accent text-white transition-colors hover:bg-accent-hover disabled:bg-ink/15 disabled:text-muted"
                  title="Send message"
                >
                  {busySend ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Send className="h-4 w-4" />
                  )}
                </button>
              </div>
              <p className="mt-1.5 text-center text-[11px] text-muted">
                Enter to send · Shift + Enter for new line
              </p>
            </div>
          </form>
        </div>

        {/* Right: Rubric / Evaluation / MCP Trace / RAG Context */}
        {showSidePanel && (
          <div className="flex h-[calc(100vh-11.5rem)] min-h-[540px] flex-col rounded-xl border border-line bg-surface lg:col-span-5 xl:col-span-4">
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
        )}
      </div>
    </div>
  );
}

export default function StudioPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-[60vh] items-center justify-center">
          <Loader2 className="h-6 w-6 animate-spin text-accent" />
        </div>
      }
    >
      <StudioContent />
    </Suspense>
  );
}
