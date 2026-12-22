"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Script from "next/script";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

declare global {
  interface Window {
    google?: any;
  }
}

export default function LoginPage() {
  const router = useRouter();
  const { user, loginLocal, registerLocal, loginGoogle } = useAuth();

  const [mode, setMode] = useState<"login" | "register">("login");
  const [identifier, setIdentifier] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [targetLevel, setTargetLevel] = useState<"Junior" | "Mid" | "Senior">("Mid");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [googleClientId, setGoogleClientId] = useState<string | null>(null);
  const [gsiReady, setGsiReady] = useState(false);
  const googleBtnRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (user) router.replace("/studio");
  }, [user, router]);

  useEffect(() => {
    apiFetch<{ google_client_id: string | null }>("/api/auth/config")
      .then((cfg) => setGoogleClientId(cfg.google_client_id))
      .catch(() => setGoogleClientId(null));
  }, []);

  useEffect(() => {
    if (!gsiReady || !googleClientId || !googleBtnRef.current || !window.google?.accounts?.id) {
      return;
    }
    window.google.accounts.id.initialize({
      client_id: googleClientId,
      callback: async (response: { credential: string }) => {
        setError(null);
        setBusy(true);
        try {
          await loginGoogle(response.credential);
          router.push("/studio");
        } catch (err: any) {
          setError(err.message || "Google sign-in failed.");
        } finally {
          setBusy(false);
        }
      },
    });
    googleBtnRef.current.innerHTML = "";
    window.google.accounts.id.renderButton(googleBtnRef.current, {
      theme: "outline",
      size: "large",
      width: 340,
      text: "continue_with",
    });
  }, [gsiReady, googleClientId, loginGoogle, router]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "login") {
        await loginLocal(identifier, password);
      } else {
        await registerLocal({
          username,
          email,
          password,
          display_name: displayName || username,
          target_level: targetLevel,
        });
      }
      router.push("/studio");
    } catch (err: any) {
      setError(err.message || "Authentication failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto flex max-w-md flex-col justify-center px-4 py-16 sm:px-6">
      <Script
        src="https://accounts.google.com/gsi/client"
        strategy="afterInteractive"
        onLoad={() => setGsiReady(true)}
      />

      <div className="rounded-lg border border-line bg-surface p-6 sm:p-8">
        <p className="font-mono text-xs font-semibold uppercase tracking-wider text-accent">
          Account Access
        </p>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight text-ink">
          {mode === "login" ? "Sign in to EduSim-Agent" : "Create your learner account"}
        </h1>
        <p className="mt-1 text-sm text-muted">
          Use Google (Gmail) or a local account to access the Simulation Studio.
        </p>

        {/* Google Sign-In */}
        <div className="mt-6 flex min-h-[44px] items-center justify-center">
          {googleClientId ? (
            <div ref={googleBtnRef} className="flex justify-center" />
          ) : (
            <p className="rounded-md border border-line bg-canvas px-3 py-2 text-xs text-muted">
              Google Sign-In is unavailable until GOOGLE_CLIENT_ID is set.
            </p>
          )}
        </div>

        <div className="my-6 flex items-center gap-3">
          <span className="h-px flex-1 bg-line" />
          <span className="font-mono text-[11px] uppercase text-muted">or</span>
          <span className="h-px flex-1 bg-line" />
        </div>

        {/* Mode toggle */}
        <div className="mb-5 grid grid-cols-2 rounded-md border border-line bg-canvas p-1 text-sm font-medium">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError(null);
            }}
            className={`rounded py-1.5 transition-colors ${
              mode === "login" ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink"
            }`}
          >
            Sign in
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setError(null);
            }}
            className={`rounded py-1.5 transition-colors ${
              mode === "register" ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink"
            }`}
          >
            Register
          </button>
        </div>

        {error && (
          <div className="mb-4 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === "login" ? (
            <div>
              <label className="mb-1 block text-xs font-medium text-ink">
                Email or username
              </label>
              <input
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                className="w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                placeholder="you@example.com"
              />
            </div>
          ) : (
            <>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-ink">Username</label>
                  <input
                    required
                    minLength={3}
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    className="w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                    placeholder="alex_dev"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-ink">Target Level</label>
                  <select
                    value={targetLevel}
                    onChange={(e) =>
                      setTargetLevel(e.target.value as "Junior" | "Mid" | "Senior")
                    }
                    className="w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                  >
                    <option value="Junior">Junior</option>
                    <option value="Mid">Mid</option>
                    <option value="Senior">Senior</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-ink">Display Name</label>
                <input
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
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
                  placeholder="you@example.com"
                />
              </div>
            </>
          )}

          <div>
            <label className="mb-1 block text-xs font-medium text-ink">Password</label>
            <input
              required
              type="password"
              minLength={mode === "register" ? 6 : 1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink outline-none focus:border-accent"
              placeholder="••••••••"
            />
          </div>

          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-md bg-accent px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-50"
          >
            {busy
              ? "Please wait..."
              : mode === "login"
              ? "Sign in"
              : "Create account"}
          </button>
        </form>
      </div>
    </div>
  );
}
