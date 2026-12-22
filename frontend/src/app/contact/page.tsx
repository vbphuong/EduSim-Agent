"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { CheckCircle2, Mail, MessageSquare } from "lucide-react";

export default function ContactPage() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await apiFetch("/api/contact", {
        method: "POST",
        body: JSON.stringify({ name, email, subject, message }),
      });
      setSent(true);
      setName("");
      setEmail("");
      setSubject("");
      setMessage("");
    } catch (err: any) {
      setError(err.message || "Could not send message.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl px-4 py-16 sm:px-6 lg:px-8">
      <div className="grid grid-cols-1 gap-10 md:grid-cols-12">
        <div className="md:col-span-5">
          <p className="font-mono text-xs font-semibold uppercase tracking-wider text-accent">
            Contact
          </p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-ink">
            Questions, feedback, or collaboration
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-muted">
            Send a note about EduSim-Agent, custom System Design rubrics, MCP integration, or
            benchmarking results. Messages are stored directly via the FastAPI backend.
          </p>

          <div className="mt-8 space-y-4 text-sm text-muted">
            <div className="flex items-start gap-3">
              <Mail className="mt-0.5 h-4 w-4 text-accent" />
              <div>
                <p className="font-medium text-ink">Project Repository</p>
                <p className="font-mono text-xs">github.com/vbphuong/EduSim-Agent</p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <MessageSquare className="mt-0.5 h-4 w-4 text-accent" />
              <div>
                <p className="font-medium text-ink">Response Scope</p>
                <p className="text-xs">Bug reports, new scenario suggestions, and architecture notes.</p>
              </div>
            </div>
          </div>
        </div>

        <div className="md:col-span-7">
          <div className="rounded-lg border border-line bg-surface p-6 sm:p-8">
            {sent ? (
              <div className="py-8 text-center">
                <CheckCircle2 className="mx-auto h-10 w-10 text-pass" />
                <h2 className="mt-3 text-lg font-semibold text-ink">Message received</h2>
                <p className="mt-1 text-sm text-muted">
                  Thanks for reaching out. Your note has been recorded.
                </p>
                <button
                  onClick={() => setSent(false)}
                  className="mt-6 rounded-md border border-line px-4 py-2 text-sm font-medium text-ink hover:bg-canvas"
                >
                  Send another message
                </button>
              </div>
            ) : (
              <form onSubmit={handleSubmit} className="space-y-4">
                {error && (
                  <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                    {error}
                  </div>
                )}
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-ink">Name</label>
                    <input
                      required
                      minLength={2}
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      className="w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                      placeholder="Alex Rivera"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-ink">Email</label>
                    <input
                      required
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      className="w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                      placeholder="alex@example.com"
                    />
                  </div>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-ink">Subject</label>
                  <input
                    required
                    minLength={2}
                    value={subject}
                    onChange={(e) => setSubject(e.target.value)}
                    className="w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                    placeholder="Feedback on Caching rubric"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-ink">Message</label>
                  <textarea
                    required
                    minLength={10}
                    rows={5}
                    value={message}
                    onChange={(e) => setMessage(e.target.value)}
                    className="w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                    placeholder="Share your message..."
                  />
                </div>
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full rounded-md bg-accent px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-50"
                >
                  {submitting ? "Sending..." : "Send message"}
                </button>
              </form>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
