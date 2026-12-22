"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { CheckCircle2, Circle, Loader2 } from "lucide-react";

interface DrillItem {
  drill_id: string;
  weak_topic: string;
  status: "pending" | "mastered";
  drill_content: {
    drill_title?: string;
    question_prompt?: string;
    key_concepts_to_cover?: string[];
    reference_hints?: string[];
    difficulty?: string;
  };
}

export default function DrillsPage() {
  const router = useRouter();
  const { user, loading } = useAuth();
  const [drills, setDrills] = useState<DrillItem[]>([]);
  const [busy, setBusy] = useState(true);

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [user, loading, router]);

  useEffect(() => {
    if (!user) return;
    apiFetch<{ drills: DrillItem[] }>("/api/drills")
      .then((res) => setDrills(res.drills))
      .finally(() => setBusy(false));
  }, [user]);

  const toggleStatus = async (drill: DrillItem) => {
    const next = drill.status === "pending" ? "mastered" : "pending";
    const updated = await apiFetch(`/api/drills/${drill.drill_id}`, {
      method: "PATCH",
      body: JSON.stringify({ status: next }),
    });
    setDrills((prev) =>
      prev.map((d) => (d.drill_id === drill.drill_id ? { ...d, status: updated.status } : d))
    );
  };

  if (loading || !user) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <Loader2 className="h-6 w-6 animate-spin text-accent" />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-12 sm:px-6 lg:px-8">
      <div className="border-b border-line pb-6">
        <p className="font-mono text-xs font-semibold uppercase tracking-wider text-accent">
          Adaptive Learning
        </p>
        <h1 className="mt-1 text-3xl font-semibold tracking-tight text-ink">
          Targeted Practice Drills
        </h1>
        <p className="mt-2 text-sm text-muted">
          Generated automatically from your weak topics after each graded interview.
        </p>
      </div>

      {busy ? (
        <div className="py-12 text-center text-muted">Loading drills...</div>
      ) : drills.length === 0 ? (
        <div className="mt-8 rounded-lg border border-line bg-surface p-10 text-center">
          <p className="text-sm font-medium text-ink">No adaptive drills yet</p>
          <p className="mt-1 text-xs text-muted">
            Finish and grade a Studio session to receive personalized remediation exercises.
          </p>
        </div>
      ) : (
        <div className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-2">
          {drills.map((d) => (
            <div
              key={d.drill_id}
              className={`flex flex-col justify-between rounded-lg border p-5 ${
                d.status === "mastered"
                  ? "border-pass/30 bg-pass/[0.03]"
                  : "border-line bg-surface"
              }`}
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] uppercase text-accent">
                    {d.weak_topic}
                  </span>
                  <span className="rounded border border-line bg-canvas px-2 py-0.5 font-mono text-[10px] text-muted">
                    {d.drill_content.difficulty || "Mid"}
                  </span>
                </div>
                <h2 className="mt-2 text-base font-semibold text-ink">
                  {d.drill_content.drill_title || d.weak_topic}
                </h2>
                <p className="mt-2 text-sm leading-relaxed text-muted">
                  {d.drill_content.question_prompt}
                </p>
                {d.drill_content.key_concepts_to_cover &&
                  d.drill_content.key_concepts_to_cover.length > 0 && (
                    <ul className="mt-3 list-disc space-y-1 pl-4 text-xs text-muted">
                      {d.drill_content.key_concepts_to_cover.map((c) => (
                        <li key={c}>{c}</li>
                      ))}
                    </ul>
                  )}
              </div>

              <button
                onClick={() => toggleStatus(d)}
                className={`mt-5 inline-flex items-center justify-center gap-1.5 rounded-md border px-3 py-2 text-xs font-medium transition-colors ${
                  d.status === "mastered"
                    ? "border-pass text-pass hover:bg-pass/10"
                    : "border-line bg-canvas text-ink hover:border-ink/40"
                }`}
              >
                {d.status === "mastered" ? (
                  <>
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Mastered
                  </>
                ) : (
                  <>
                    <Circle className="h-3.5 w-3.5" />
                    Mark as Mastered
                  </>
                )}
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
