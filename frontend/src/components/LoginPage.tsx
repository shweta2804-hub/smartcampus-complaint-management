// Login screen — institutional SmartCampus look (blue brand panel + form card).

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
    // Client-side validation first — instant, cheap feedback.
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      setError("Please enter a valid email address.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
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
      <aside className="login-brand">
        <div className="brand">
          <div className="brand-mark">SC</div>
          <div>
            <div className="brand-name">SmartCampus</div>
            <div className="brand-sub">Complaint Management System</div>
          </div>
        </div>
        <p className="login-tagline">
          One portal for every campus complaint — classified, prioritised and routed to
          the right department automatically.
        </p>
        <ul className="login-points">
          <li>Smart category classification</li>
          <li>Deterministic priority scoring</li>
          <li>Duplicate detection</li>
          <li>Workload-based staff assignment</li>
        </ul>
      </aside>

      <main className="login-panel">
        <form className="card auth-form" onSubmit={handleSubmit}>
          <h1>{mode === "login" ? "Sign in" : "Create account"}</h1>
          <p className="card-sub">
            {mode === "login"
              ? "Use your institute email to continue."
              : "Students can self-register with their institute email."}
          </p>

          {error ? <Alert kind="error">{error}</Alert> : undefined}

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

          <button className="button" type="submit" disabled={busy}>
            {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Register"}
          </button>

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
        </form>
      </main>
    </div>
  );
}
