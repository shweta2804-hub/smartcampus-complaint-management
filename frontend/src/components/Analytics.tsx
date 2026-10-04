// Analytics page (Phase 15) — renders GET /analytics/overview for DEPARTMENT_HEAD
// (department-scoped) and ADMIN (campus/system-wide). STUDENT/FACULTY/STAFF/
// PBL_COORDINATOR are denied by the backend (403). Plain tables and CSS-width
// bars only — no chart library, no mock data.

import { useEffect, useState } from "react";

import {
  fetchAnalyticsOverview,
  type AnalyticsOverview,
} from "../api/analytics";
import { Alert, Loading, StatCard } from "./ui";

const WINDOWS = [7, 14, 30, 90];

function BarList({ rows }: { rows: { label: string; count: number }[] }): React.ReactNode {
  const max = Math.max(1, ...rows.map((row) => row.count));
  return (
    <div className="table-wrap">
      <table>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <td className="cell-title">{row.label}</td>
              <td style={{ width: "55%" }}>
                <div
                  style={{
                    background: "#1d4ed8",
                    height: 10,
                    borderRadius: 6,
                    width: `${Math.max(row.count === 0 ? 0 : 3, (row.count / max) * 100)}%`,
                  }}
                />
              </td>
              <td className="mono">{row.count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TrendTable({ daily }: { daily: AnalyticsOverview["daily"] }): React.ReactNode {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Day (UTC)</th>
            <th>Created</th>
            <th>Resolved</th>
          </tr>
        </thead>
        <tbody>
          {[...daily].reverse().map((point) => (
            <tr key={point.day}>
              <td className="mono">{point.day}</td>
              <td>{point.created}</td>
              <td>{point.resolved}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Analytics(): React.ReactNode {
  const [days, setDays] = useState(14);
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchAnalyticsOverview(days)
      .then((data) => {
        if (active) setOverview(data);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [days]);

  if (error) return <Alert kind="error">{error}</Alert>;
  if (!overview) return <Loading label="Loading analytics…" />;

  const hours = (value: number | null) => (value === null ? "—" : `${value} h`);

  return (
    <section>
      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <h2 style={{ marginRight: "auto" }}>Analytics</h2>
        {WINDOWS.map((window) => (
          <button
            key={window}
            className={`button small${days === window ? "" : " ghost"}`}
            onClick={() => setDays(window)}
          >
            {window}d
          </button>
        ))}
      </div>

      <div className="stat-grid">
        <StatCard label="Total" value={overview.total} />
        <StatCard label="Open" value={overview.open} variant="warning" />
        <StatCard label="Resolved" value={overview.resolved} variant="success" />
        <StatCard label="Escalated" value={overview.escalated} variant="danger" />
      </div>

      <h3>SLA health</h3>
      <div className="stat-grid">
        <StatCard label="Resolved on time" value={overview.sla.resolved_on_time} variant="success" />
        <StatCard label="Resolved late" value={overview.sla.resolved_late} variant="warning" />
        <StatCard label="Open overdue" value={overview.sla.open_overdue} variant="danger" />
        <StatCard label="Open within SLA" value={overview.sla.open_within_sla} />
      </div>
      <p className="muted">
        Avg first response: {hours(overview.avg_first_response_hours)} · Avg resolution:{" "}
        {hours(overview.avg_resolution_hours)}
      </p>

      <h3>By priority</h3>
      <BarList rows={overview.by_priority.map((slice) => ({ label: slice.priority, count: slice.count }))} />

      <h3>By category</h3>
      <BarList rows={overview.by_category.map((slice) => ({ label: slice.category, count: slice.count }))} />

      <h3>By department</h3>
      <BarList rows={overview.by_department.map((slice) => ({ label: slice.department, count: slice.count }))} />

      <h3>Daily trend ({days} days)</h3>
      <TrendTable daily={overview.daily} />
    </section>
  );
}
