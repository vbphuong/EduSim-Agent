"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { ArrowRight, Loader2 } from "lucide-react";

interface SessionItem {
  session_id: string;
  status: string;
  started_at: string | null;
  scenario_title: string;
  topic: string;
  difficulty: string;
  overall_score: number | null;
  weak_topics: string[];
  feedback_summary: string | null;
}

export default function HistoryPage() {
  const router = useRouter();
  const { user, loading } = useAuth();
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [busy, setBusy] = useState(true);

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [user, loading, router]);

  useEffect(() => {
    if (!user) return;
    apiFetch<{ sessions: SessionItem[] }>("/api/sessions")
      .then((res) => setSessions(res.sessions))
      .finally(() => setBusy(false));
  }, [user]);

  if (loading || !user) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <Loader2 className="h-6 w-6 animate-spin text-accent" />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-12 sm:px-6 lg:px-8">
      <div className="flex items-end justify-between border-b border-line pb-6">
        <div>
          <p className="font-mono text-xs font-semibold uppercase tracking-wider text-accent">
            History
          </p>
          <h1 className="mt-1 text-3xl font-semibold tracking-tight text-ink">
            Past Interview Sessions
          </h1>
        </div>
        <Link
          href="/studio"
          className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover"
        >
          New Interview
        </Link>
      </div>

      {busy ? (
        <div className="py-12 text-center text-muted">Loading sessions...</div>
      ) : sessions.length === 0 ? (
        <div className="mt-8 rounded-lg border border-line bg-surface p-10 text-center">
          <p className="text-sm font-medium text-ink">No sessions yet</p>
          <p className="mt-1 text-xs text-muted">
            Complete your first System Design interview in the Studio to see scores here.
          </p>
        </div>
      ) : (
        <div className="mt-6 space-y-4">
          {sessions.map((s) => (
            <Link
              key={s.session_id}
              href={`/studio?session_id=${s.session_id}`}
              className="block rounded-lg border border-line bg-surface p-5 transition-colors hover:border-accent/50 hover:bg-canvas/50"
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="rounded border border-line bg-canvas px-2 py-0.5 font-mono text-[11px] text-muted">
                      {s.difficulty}
                    </span>
                    <span className="font-mono text-[11px] text-muted">{s.topic}</span>
                    <span
                      className={`rounded px-2 py-0.5 font-mono text-[10px] uppercase ${
                        s.status === "completed"
                          ? "bg-pass/10 text-pass"
                          : "bg-amber-50 text-warn"
                      }`}
                    >
                      {s.status}
                    </span>
                  </div>
                  <h2 className="mt-2 text-base font-semibold text-ink">{s.scenario_title}</h2>
                  {s.feedback_summary && (
                    <p className="mt-1 text-sm text-muted">{s.feedback_summary}</p>
                  )}
                  {s.weak_topics?.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {s.weak_topics.map((wt) => (
                        <span
                          key={wt}
                          className="rounded border border-line bg-canvas px-2 py-0.5 text-xs text-ink"
                        >
                          {wt}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
                <div className="flex flex-col items-end text-right">
                  <p className="font-mono text-2xl font-semibold text-ink">
                    {s.overall_score !== null ? `${s.overall_score.toFixed(2)} / 5` : "—"}
                  </p>
                  {s.started_at && (
                    <p className="mt-1 font-mono text-[11px] text-muted">
                      {new Date(s.started_at).toLocaleDateString()}
                    </p>
                  )}
                  <span className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-accent">
                    {s.status === "completed" ? "View report" : "Continue interview"}
                    <ArrowRight className="h-3.5 w-3.5" />
                  </span>
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
