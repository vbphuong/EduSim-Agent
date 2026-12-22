"use client";

import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { apiFetch, getStoredToken, setStoredToken, UserProfile } from "./api";

interface AuthContextValue {
  user: UserProfile | null;
  loading: boolean;
  loginLocal: (identifier: string, password: string) => Promise<void>;
  registerLocal: (payload: {
    username: string;
    email: string;
    password: string;
    display_name?: string;
    target_level: "Junior" | "Mid" | "Senior";
  }) => Promise<void>;
  loginGoogle: (credential: string) => Promise<void>;
  updateLevel: (level: "Junior" | "Mid" | "Senior") => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshMe = useCallback(async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await apiFetch<UserProfile>("/api/auth/me");
      setUser(me);
    } catch {
      setStoredToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshMe();
  }, [refreshMe]);

  const loginLocal = async (identifier: string, password: string) => {
    const data = await apiFetch<{ access_token: string; user: UserProfile }>(
      "/api/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ identifier, password }),
      }
    );
    setStoredToken(data.access_token);
    setUser(data.user);
  };

  const registerLocal = async (payload: {
    username: string;
    email: string;
    password: string;
    display_name?: string;
    target_level: "Junior" | "Mid" | "Senior";
  }) => {
    const data = await apiFetch<{ access_token: string; user: UserProfile }>(
      "/api/auth/register",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
    setStoredToken(data.access_token);
    setUser(data.user);
  };

  const loginGoogle = async (credential: string) => {
    const data = await apiFetch<{ access_token: string; user: UserProfile }>(
      "/api/auth/google",
      {
        method: "POST",
        body: JSON.stringify({ credential }),
      }
    );
    setStoredToken(data.access_token);
    setUser(data.user);
  };

  const updateLevel = async (level: "Junior" | "Mid" | "Senior") => {
    const updated = await apiFetch<UserProfile>("/api/auth/me", {
      method: "PATCH",
      body: JSON.stringify({ target_level: level }),
    });
    setUser(updated);
  };

  const logout = () => {
    setStoredToken(null);
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{ user, loading, loginLocal, registerLocal, loginGoogle, updateLevel, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
