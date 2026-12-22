export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const TOKEN_KEY = "edusim_access_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_KEY);
  }
}

export async function apiFetch<T = any>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      msg = data.detail || data.message || msg;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(msg);
  }
  return res.json();
}

export interface UserProfile {
  id: string;
  username: string;
  email: string | null;
  display_name: string;
  auth_provider: "local" | "google";
  avatar_url: string | null;
  target_level: "Junior" | "Mid" | "Senior";
  created_at: string | null;
}

export interface ScenarioSummary {
  db_id: string;
  scenario_id: string;
  title: string;
  topic: string;
  difficulty: "Junior" | "Mid" | "Senior";
  prompt_context: string;
  objectives: string[];
  criteria: {
    name: string;
    weight: number;
    description: string;
    anchors: Record<string, string>;
  }[];
  source_docs: string[];
}
