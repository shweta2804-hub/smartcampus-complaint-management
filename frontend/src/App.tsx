import { useEffect, useState } from "react";

interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
}

function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/v1/health/live")
      .then((response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        return response.json() as Promise<HealthResponse>;
      })
      .then(setHealth)
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : String(err));
      });
  }, []);

  return (
    <main className="app">
      <h1>SmartCampus</h1>
      <p className="tagline">
        Cloud-Based Intelligent College Complaint &amp; Issue Management System
      </p>

      <section className="card">
        <h2>API health</h2>
        {health ? (
          <p>
            Status: <strong>{health.status}</strong> — {health.service} v
            {health.version} ({health.environment})
          </p>
        ) : error ? (
          <p className="error">Backend unreachable: {error}</p>
        ) : (
          <p>Checking…</p>
        )}
      </section>

      <p className="hint">Phase 1 skeleton — role-based dashboards arrive in Phase 14.</p>
    </main>
  );
}

export default App;