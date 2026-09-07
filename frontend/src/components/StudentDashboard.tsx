// Student dashboard: welcome, real stat cards from /complaints, recent table,
// quick actions. Every number is computed from live API data — no mock stats.

import { useEffect, useState, type ReactNode } from "react";

import {
  getComplaint,
  listComplaints,
  type Complaint,
} from "../api/complaints";
import { useAuth } from "../auth/AuthContext";
import {
  Alert,
  ComplaintTable,
  EmptyState,
  Loading,
  StatCard,
  computeStats,
} from "./ui";
import type { PageKey } from "./Layout";

export function StudentDashboard({
  onNavigate,
  onOpenComplaint,
}: {
  onNavigate: (page: PageKey) => void;
  onOpenComplaint: (complaint: Complaint) => void;
}): ReactNode {
  const { user } = useAuth();
  const [items, setItems] = useState<Complaint[]>([]);
  const [total, setTotal] = useState(0);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    listComplaints({ limit: 100 })
      .then((page) => {
        if (cancelled) return;
        setItems(page.items);
        setTotal(page.total);
        setState("ready");
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load complaints.");
          setState("error");
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (state === "loading") return <Loading label="Loading your complaints…" />;
  if (state === "error") return <Alert kind="error">{error}</Alert>;

  const stats = computeStats(items);
  const recent = [...items]
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .slice(0, 8);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Welcome, {user?.full_name.split(" ")[0]}</h1>
          <p className="muted">
            Track every complaint you have submitted — from smart classification to
            resolution.
          </p>
        </div>
        <button className="button" onClick={() => onNavigate("submit")}>
          Submit Complaint
        </button>
      </div>

      <div className="stats-grid">
        <StatCard label="Total complaints" value={total} variant="accent" />
        <StatCard label="Pending" value={stats.pending} variant="warning" />
        <StatCard label="In progress" value={stats.inProgress} />
        <StatCard label="Resolved" value={stats.resolved} variant="success" />
      </div>

      <section className="card">
        <div className="page-head">
          <div>
            <h2>Recent complaints</h2>
            <p className="muted">Your latest submissions. Click a row for full details.</p>
          </div>
          <button className="button secondary" onClick={() => onNavigate("my-complaints")}>
            View all
          </button>
        </div>
        {recent.length === 0 ? (
          <EmptyState
            title="No complaints yet"
            hint="When you submit your first complaint it will appear here with its smart-engine results."
          />
        ) : (
          <ComplaintTable items={recent} onOpen={onOpenComplaint} />
        )}
      </section>

      <section className="card">
        <h2>How your complaint is processed</h2>
        <p className="muted">
          The SmartCampus engine works on every submission automatically:
        </p>
        <div className="pipeline">
          {[
            "Submitted",
            "Smart Classification",
            "Priority Engine",
            "Duplicate Detection",
            "Department Routing",
            "Staff Assignment",
            "Status Tracking",
            "Resolution",
          ].map((step, index) => (
            <span className="pipeline-item" key={step}>
              <span className="pipeline-step">{index + 1}</span> {step}
            </span>
          ))}
        </div>
      </section>
    </>
  );
}

/** Fetches one complaint (used after submit to show final smart results). */
export function useComplaintRefresh(): (id: string) => Promise<Complaint> {
  return (id: string) => getComplaint(id);
}
