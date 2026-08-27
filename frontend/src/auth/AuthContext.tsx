// Authentication state (Phase 3 foundation).
//
// Holds the signed-in user, restores the session from stored tokens on mount
// (via GET /auth/me, with one transparent refresh attempt), and exposes the
// login / register / logout actions used by the UI. Passwords and tokens are
// never logged; the user object is the safe `UserOut` shape from the API.

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import * as api from "../api/auth";
import type { User } from "../api/auth";

export type AuthStatus = "loading" | "authenticated" | "anonymous";

export interface RegisterInput {
  full_name: string;
  email: string;
  password: string;
}

interface AuthState {
  status: AuthStatus;
  user: User | null;
  login: (email: string, password: string) => Promise<void>;
  register: (input: RegisterInput) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (!api.getAccessToken()) {
      setStatus("anonymous");
      return undefined;
    }
    api
      .fetchCurrentUser()
      .then((me) => {
        if (!cancelled) {
          setUser(me);
          setStatus("authenticated");
        }
      })
      .catch(() => {
        if (!cancelled) {
          api.clearTokens();
          setStatus("anonymous");
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    await api.login(email, password);
    setUser(await api.fetchCurrentUser());
    setStatus("authenticated");
  }, []);

  const register = useCallback(async (input: RegisterInput) => {
    await api.register(input);
    // Straight into the new session (the API itself does not auto-login).
    await api.login(input.email, input.password);
    setUser(await api.fetchCurrentUser());
    setStatus("authenticated");
  }, []);

  const logout = useCallback(async () => {
    await api.logout();
    setUser(null);
    setStatus("anonymous");
  }, []);

  const value = useMemo<AuthState>(
    () => ({ status, user, login, register, logout }),
    [status, user, login, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within an AuthProvider");
  return ctx;
}