import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { useAuth } from "./auth/AuthContext";
import { ReferenceDataSection } from "./components/ReferenceData";

interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
}

function HealthCard() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/v1/health/live")
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json() as Promise<HealthResponse>;
      })
      .then((data) => {
        if (!cancelled) setHealth(data);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section className="card">
      <h2>API health</h2>
      {health ? (
        <p>
          Status: <strong>{health.status}</strong> — {health.service} v{health.version} (
          {health.environment})
        </p>
      ) : error ? (
        <p className="error">Backend unreachable: {error}</p>
      ) : (
        <p>Checking…</p>
      )}
    </section>
  );
}

function SessionCard() {
  const { status, user, login, register, logout } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (status === "loading") {
    return (
      <section className="card">
        <h2>Session</h2>
        <p>Checking your session…</p>
      </section>
    );
  }

  if (user) {
    return (
      <section className="card">
        <h2>Signed in</h2>
        <p className="welcome">
          Welcome, <strong>{user.full_name}</strong>!
        </p>
        <dl className="profile">
          <div>
            <dt>Email</dt>
            <dd>{user.email}</dd>
          </div>
          <div>
            <dt>Role</dt>
            <dd>
              {user.role.name} ({user.role.code})
            </dd>
          </div>
          <div>
            <dt>Department</dt>
            <dd>
              {user.department
                ? `${user.department.name} (${user.department.code})`
                : "—"}
            </dd>
          </div>
        </dl>
        <button type="button" className="button" onClick={() => void logout()}>
          Log out
        </button>
      </section>
    );
  }

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const action =
      mode === "login"
        ? login(email, password)
        : register({ full_name: fullName, email, password });
    action
      .catch((err: unknown) => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => setBusy(false));
  };

  return (
    <section className="card">
      <h2>{mode === "login" ? "Sign in" : "Create account"}</h2>
      <form className="auth-form" onSubmit={submit}>
        {mode === "register" && (
          <label className="field">
            Full name
            <input
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              required
              minLength={2}
              maxLength={150}
              autoComplete="name"
            />
          </label>
        )}
        <label className="field">
          Email
          <input
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
            autoComplete="email"
          />
        </label>
        <label className="field">
          Password
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
            minLength={8}
            autoComplete={mode === "login" ? "current-password" : "new-password"}
          />
        </label>
        {mode === "register" && (
          <p className="hint-small">
            8+ characters with at least one letter and one digit. Students and
            faculty can self-register; staff roles are granted by an
            administrator.
          </p>
        )}
        {error && <p className="error">{error}</p>}
        <button type="submit" className="button" disabled={busy}>
          {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Register"}
        </button>
      </form>
      <p className="switch">
        {mode === "login" ? (
          <>
            No account yet?{" "}
            <button
              type="button"
              className="link"
              onClick={() => {
                setMode("register");
                setError(null);
              }}
            >
              Register
            </button>
          </>
        ) : (
          <>
            Already registered?{" "}
            <button
              type="button"
              className="link"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
            >
              Sign in
            </button>
          </>
        )}
      </p>
    </section>
  );
}

export default function App() {
  return (
    <main className="app">
      <h1>SmartCampus</h1>
      <p className="tagline">
        Cloud-Based Intelligent College Complaint &amp; Issue Management System
      </p>

      <SessionCard />
      <ReferenceDataSection />
      <HealthCard />

      <p className="hint">
        Phase 3 authentication foundation — role dashboards arrive in Phase 14.
      </p>
    </main>
  );
}