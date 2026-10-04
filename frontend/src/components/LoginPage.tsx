// Login screen — compact modern college portal card.

import { useState, type FormEvent, type ReactNode } from "react";

import { useAuth } from "../auth/AuthContext";
import { Alert } from "./ui";

export function LoginPage(): ReactNode {
  const { login, register } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      setError("Please enter a valid email address.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (mode === "register" && fullName.trim().length < 2) {
      setError("Please enter your full name.");
      return;
    }
    setBusy(true);
    try {
      if (mode === "login") {
        await login(email.trim(), password);
      } else {
        await register({ full_name: fullName.trim(), email: email.trim(), password });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-shell">
      <main className="login-panel">
        <form className="card auth-form" onSubmit={handleSubmit}>
          <div className="auth-brand-small">
            <div className="brand-mark">SC</div>
            <div>
              <div className="brand-name">SmartCampus</div>
              <div className="brand-sub">Complaint Management System</div>
            </div>
          </div>

          <p className="auth-welcome">Welcome back</p>
          <p className="card-sub">Sign in to continue to your campus portal.</p>

          {error ? <Alert kind="error">{error}</Alert> : undefined}

          <label className="field">
            Email
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="student@campus.edu"
              autoComplete="username"
              required
            />
          </label>

          <label className="field">
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              required
            />
          </label>

          <button className="button auth-submit" type="submit" disabled={busy}>
            {busy ? "Please wait…" : mode === "login" ? "Sign In" : "Create Account"}
          </button>

          <div className="auth-switch">
            <button
              type="button"
              className="link"
              onClick={() => {
                setMode(mode === "login" ? "register" : "login");
                setError(null);
              }}
            >
              {mode === "login"
                ? "New student? Create an account"
                : "Already registered? Sign in"}
            </button>
          </div>

          {mode === "register" ? (
            <label className="field">
              Full name
              <input
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="e.g. Aditi Sharma"
                required
              />
            </label>
          ) : undefined}
        </form>
      </main>
    </div>
  );
}
