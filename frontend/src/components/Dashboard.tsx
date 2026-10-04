// Role-aware dashboard page (Phase 14) — renders GET /dashboard/student,
// /dashboard/staff or /dashboard/admin for the signed-in role (student: own
// complaints, staff: work queue, admin & department heads: campus/department
// overview). Student view is a compact college-portal experience; staff/admin
// branches keep their existing operational layout.

import { useEffect, useState, type ReactNode } from "react";

import { useAuth } from "../auth/AuthContext";
import {
  fetchAdminDashboard,
  fetchStaffDashboard,
  fetchStudentDashboard,
  type AdminDashboard,
  type SlaRiskItem,
  type StaffDashboardData,
  type StudentDashboard,
} from "../api/dashboard";
import { listComplaints, type Complaint } from "../api/complaints";
import { Alert, EmptyState, Loading, StatCard, formatDate, priorityBadge, statusBadge } from "./ui";
import type { PageKey } from "./Layout";

/** True when a row's SLA deadline has passed and it is still open (real data only). */
function slaOverdue(row: { sla_due_at: string | null; status: string }): boolean {
  if (!row.sla_due_at) return false;
  if (["RESOLVED", "CLOSED", "REJECTED"].includes(row.status)) return false;
  return new Date(row.sla_due_at).getTime() < Date.now();
}

/** Minimal stroke icons for the student dashboard (no icon library added). */
type DashIconName = "layers" | "clock" | "check" | "alert" | "plus" | "clipboard" | "bell" | "user";

function DashIcon({ name, size = 18 }: { name: DashIconName; size?: number }): ReactNode {
  const glyph: Record<DashIconName, ReactNode> = {
    layers: (
      <>
        <rect x="3" y="3" width="6" height="6" rx="1.5" />
        <rect x="11" y="3" width="6" height="6" rx="1.5" />
        <rect x="3" y="11" width="6" height="6" rx="1.5" />
        <rect x="11" y="11" width="6" height="6" rx="1.5" />
      </>
    ),
    clock: (
      <>
        <circle cx="10" cy="10" r="7" />
        <path d="M10 6v4.3l2.7 1.7" />
      </>
    ),
    check: (
      <>
        <circle cx="10" cy="10" r="7" />
        <path d="M6.8 10.3l2.2 2.2 4.2-4.8" />
      </>
    ),
    alert: (
      <>
        <path d="M10 3.8 17.6 16.6H2.4L10 3.8Z" />
        <path d="M10 8.6v3.2" />
        <path d="M10 14.1v.3" />
      </>
    ),
    plus: <path d="M10 4.5v11M4.5 10h11" />,
    clipboard: (
      <>
        <rect x="4.5" y="4.5" width="11" height="12.5" rx="2" />
        <path d="M8 4.5V3.8A1.3 1.3 0 0 1 9.3 2.5h1.4A1.3 1.3 0 0 1 12 3.8v.7" />
        <path d="M7.6 9.5h4.8M7.6 12.5h4.8" />
      </>
    ),
    bell: (
      <>
        <path d="M10 3.2a4.7 4.7 0 0 0-4.7 4.7c0 3.3-1.2 4.6-1.8 5.2h13c-.6-.6-1.8-1.9-1.8-5.2A4.7 4.7 0 0 0 10 3.2Z" />
        <path d="M8.4 15.4a1.8 1.8 0 0 0 3.2 0" />
      </>
    ),
    user: (
      <>
        <circle cx="10" cy="7" r="3" />
        <path d="M4.6 16.6c.6-2.7 2.8-4.2 5.4-4.2s4.8 1.5 5.4 4.2" />
      </>
    ),
  };
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {glyph[name]}
    </svg>
  );
}

/**
 * SLA presentation for the dashboard cards — display-only, derived from the
 * API's own sla_due_at value plus the backend's overdue flag. The SLA
 * algorithm itself is untouched.
 */
function formatDuration(ms: number): string {
  const totalMin = Math.max(1, Math.round(ms / 60000));
  const days = Math.floor(totalMin / 1440);
  const hours = Math.floor((totalMin % 1440) / 60);
  const mins = totalMin % 60;
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${mins}m`;
  return `${mins}m`;
}

function slaDeadline(
  due: string | null,
  late: boolean,
): { state: "late" | "soon" | "on"; pill: string; remaining: string } {
  if (!due) return { state: "on", pill: "On Track", remaining: "No SLA deadline" };
  const ms = new Date(due).getTime() - Date.now();
  if (late || ms <= 0) {
    return {
      state: "late",
      pill: "Overdue",
      remaining: ms <= 0 ? `Overdue by ${formatDuration(-ms)}` : "Past deadline",
    };
  }
  if (ms <= 24 * 60 * 60 * 1000) return { state: "soon", pill: "Due Soon", remaining: `Due in ${formatDuration(ms)}` };
  return { state: "on", pill: "On Track", remaining: `Due in ${formatDuration(ms)}` };
}

function RiskTable({
  rows,
  onOpenComplaint,
}: {
  rows: SlaRiskItem[];
  onOpenComplaint: (complaintId: string) => void;
}): ReactNode {
  if (rows.length === 0) {
    return <EmptyState title="No open SLA risk" hint="Nothing is approaching or past its deadline." />;
  }
  return (
    <div className="table-wrap">
      <table className="data">
        <thead>
          <tr>
            <th>Ticket</th>
            <th>Title</th>
            <th>Priority</th>
            <th>Status</th>
            <th>SLA due</th>
            <th>Assigned to</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="row-click" onClick={() => onOpenComplaint(row.id)}>
              <td className="mono">{row.ticket_number}</td>
              <td className="cell-title">{row.title}</td>
              <td>{priorityBadge(row.priority as Parameters<typeof priorityBadge>[0])}</td>
              <td>{statusBadge(row.status as Parameters<typeof statusBadge>[0])}</td>
              <td>
                {row.sla_due_at ? formatDate(row.sla_due_at) : "—"}{" "}
                {row.overdue ? <span className="badge pr-critical">overdue</span> : undefined}
              </td>
              <td>{row.assigned_to_name ?? "Unassigned"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Dashboard({
  onOpenComplaint,
  onNavigate,
}: {
  onOpenComplaint: (complaintId: string) => void;
  onNavigate?: (page: PageKey) => void;
}): ReactNode {
  const { user } = useAuth();
  const firstName = (user?.full_name ?? "Student").split(" ")[0] || "Student";
  const role = user?.role.code ?? "STUDENT";
  const isStudentView = role === "STUDENT" || role === "FACULTY";

  const [data, setData] = useState<StudentDashboard | StaffDashboardData | AdminDashboard | null>(null);
  const [recent, setRecent] = useState<Complaint[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    // STUDENT/FACULTY see their own numbers; ADMIN the campus overview and
    // DEPARTMENT_HEAD the department-scoped overview (GET /dashboard/admin
    // narrows heads to their own department on the backend); STAFF sees its
    // work queue.
    //
    // NOTE: PBL_COORDINATOR also falls through to the work queue, which is
    // always empty because complaints can only be assigned to STAFF users. The
    // backend defines no PBL-scoped dashboard, so there is no suitable existing
    // target to route this role to — reported rather than guessed.
    const load =
      role === "ADMIN" || role === "DEPARTMENT_HEAD"
        ? fetchAdminDashboard()
        : role === "STUDENT" || role === "FACULTY"
          ? fetchStudentDashboard()
          : fetchStaffDashboard();
    load
      .then((payload) => {
        if (active) setData(payload);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    if (isStudentView) {
      listComplaints({ page: 1, limit: 5 })
        .then((payload) => {
          if (active) setRecent(payload.items);
        })
        .catch(() => {
          if (active) setRecent([]);
        });
    } else {
      setRecent(null);
    }
    return () => {
      active = false;
    };
  }, [role, isStudentView]);

  if (error) return <Alert kind="error">{error}</Alert>;
  if (!data) return <Loading label="Loading dashboard…" />;

  const admin = role === "ADMIN" ? (data as AdminDashboard) : null;

  if (isStudentView) {
    const recentItems = recent ?? data.sla_risk.slice(0, 5).map((row) => ({
      id: row.id,
      ticket_number: row.ticket_number,
      title: row.title,
      category: null as null,
      location: null as string | null,
      status: row.status,
      priority: row.priority,
      created_at: row.sla_due_at,
      sla_due_at: row.sla_due_at,
    }));
    const hour = new Date().getHours();
    const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

    return (
      <section className="portal-stack dsh">
        <header className="dsh-hero">
          <div className="dsh-hero-copy">
            <p className="dsh-eyebrow">Student portal</p>
            <h1>
              {greeting}, {firstName} 👋
            </h1>
            <p>Here's an overview of your complaints, deadlines and recent activity.</p>
          </div>
          <button className="dsh-cta" type="button" onClick={() => onNavigate?.("submit")}>
            + Report a Complaint
          </button>
        </header>

        <div className="dsh-kpis">
          <div className="dsh-kpi total">
            <span className="dsh-kpi-icon">
              <DashIcon name="layers" size={20} />
            </span>
            <span>
              <p className="dsh-kpi-label">Total Complaints</p>
              <p className="dsh-kpi-value">{data.total}</p>
            </span>
          </div>
          <div className="dsh-kpi open">
            <span className="dsh-kpi-icon">
              <DashIcon name="clock" size={20} />
            </span>
            <span>
              <p className="dsh-kpi-label">Open / In Progress</p>
              <p className="dsh-kpi-value">{data.open}</p>
            </span>
          </div>
          <div className="dsh-kpi resolved">
            <span className="dsh-kpi-icon">
              <DashIcon name="check" size={20} />
            </span>
            <span>
              <p className="dsh-kpi-label">Resolved</p>
              <p className="dsh-kpi-value">{data.resolved}</p>
            </span>
          </div>
          <div className="dsh-kpi risk">
            <span className="dsh-kpi-icon">
              <DashIcon name="alert" size={20} />
            </span>
            <span>
              <p className="dsh-kpi-label">SLA Risk / Overdue</p>
              <p className="dsh-kpi-value">{data.sla_risk.length}</p>
            </span>
          </div>
        </div>

        <div className="dsh-main">
          <div className="card dsh-card">
            <div className="card-head">
              <h3>Recent Complaints</h3>
              <button className="link" type="button" onClick={() => onNavigate?.("my-complaints")}>
                View all →
              </button>
            </div>
            {recentItems.length === 0 ? (
              <div className="dsh-body">
                <EmptyState
                  title="No complaints yet"
                  hint="Report your first complaint and it will show up here."
                />
              </div>
            ) : (
              <ul className="dsh-rows">
                {recentItems.map((item) => {
                  const sla = slaDeadline(item.sla_due_at, slaOverdue(item));
                  return (
                    <li key={item.id}>
                      <button type="button" onClick={() => onOpenComplaint(item.id)}>
                        <span className="dsh-row-main">
                          <span className="dsh-row-title">{item.title}</span>
                          <small className="dsh-row-sub">
                            {item.ticket_number}
                            {item.category ? ` · ${item.category.name}` : ""}
                            {item.location ? ` · ${item.location}` : ""}
                          </small>
                        </span>
                        <span className="dsh-row-meta">
                          {statusBadge(item.status as Parameters<typeof statusBadge>[0])}
                          {priorityBadge(item.priority as Parameters<typeof priorityBadge>[0])}
                          <small className="dsh-row-date">{formatDate(item.created_at)}</small>
                          <small className={sla.state === "late" ? "dsh-row-sla late" : "dsh-row-sla"}>
                            {item.sla_due_at
                              ? sla.state === "late"
                                ? "Overdue"
                                : `SLA ${formatDate(item.sla_due_at)}`
                              : "No SLA"}
                          </small>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <div className="card dsh-card">
            <div className="card-head">
              <h3>SLA Deadlines</h3>
              <button className="link" type="button" onClick={() => onNavigate?.("my-complaints")}>
                View all →
              </button>
            </div>
            {data.sla_risk.length === 0 ? (
              <div className="dsh-caught-up">
                <span className="dsh-caught-up-icon">
                  <DashIcon name="check" size={18} />
                </span>
                <strong>You're all caught up</strong>
                <p>No complaints are approaching or past their SLA deadline.</p>
              </div>
            ) : (
              <ul className="dsh-rows">
                {data.sla_risk.map((row) => {
                  const info = slaDeadline(row.sla_due_at, row.overdue || slaOverdue(row));
                  return (
                    <li key={row.id}>
                      <button
                        className="dsh-sla-item"
                        type="button"
                        onClick={() => onOpenComplaint(row.id)}
                      >
                        <span className={`dsh-sla-dot ${info.state}`} aria-hidden="true" />
                        <span className="dsh-row-main">
                          <span className="dsh-row-title">{row.title}</span>
                          <small className="dsh-row-sub">
                            {row.ticket_number} · {row.status.replace("_", " ")}
                          </small>
                        </span>
                        <span className="dsh-sla-state">
                          <span className={`dsh-pill ${info.state}`}>{info.pill}</span>
                          <small className="dsh-sla-remaining">{info.remaining}</small>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>

        <div className="dsh-quick">
          <h3>Quick Actions</h3>
          <div className="dsh-quick-grid">
            <button className="dsh-quick-card" type="button" onClick={() => onNavigate?.("submit")}>
              <span className="dsh-quick-icon">
                <DashIcon name="plus" size={20} />
              </span>
              <span className="dsh-quick-copy">
                <strong>Report a Complaint</strong>
                <small>Describe an issue in one minute</small>
              </span>
            </button>
            <button
              className="dsh-quick-card"
              type="button"
              onClick={() => onNavigate?.("my-complaints")}
            >
              <span className="dsh-quick-icon">
                <DashIcon name="clipboard" size={20} />
              </span>
              <span className="dsh-quick-copy">
                <strong>My Complaints</strong>
                <small>Track status and SLA</small>
              </span>
            </button>
            <button
              className="dsh-quick-card"
              type="button"
              onClick={() => onNavigate?.("notifications")}
            >
              <span className="dsh-quick-icon">
                <DashIcon name="bell" size={20} />
              </span>
              <span className="dsh-quick-copy">
                <strong>Notifications</strong>
                <small>Updates on your complaints</small>
              </span>
            </button>
            <button
              className="dsh-quick-card"
              type="button"
              onClick={() => onNavigate?.("profile")}
            >
              <span className="dsh-quick-icon">
                <DashIcon name="user" size={20} />
              </span>
              <span className="dsh-quick-copy">
                <strong>Profile</strong>
                <small>Manage your account</small>
              </span>
            </button>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="dash-page">
      <div className="page-head">
        <div>
          <h1>
            {admin
              ? "Campus overview"
              : role === "DEPARTMENT_HEAD"
                ? "Department overview"
                : role === "STUDENT" || role === "FACULTY"
                  ? "My complaints"
                  : "My work queue"}
          </h1>
          <p className="muted">
            {admin
              ? "Campus-wide complaint counts from the live backend, with the current open load per department."
              : "Live complaint counts for your scope, with the nearest SLA deadlines first."}
          </p>
        </div>
      </div>

      <div className="stat-grid">
        <StatCard label="Total" value={data.total} />
        <StatCard label="Open" value={data.open} variant="warning" />
        <StatCard label="Resolved" value={data.resolved} variant="success" />
        <StatCard label="Escalated" value={data.escalated} variant="danger" />
        {admin ? <StatCard label="Open & unassigned" value={admin.unassigned_open} variant="accent" /> : undefined}
      </div>

      {admin && admin.open_by_department.length > 0 ? (
        <>
          <h3>Open complaints by department</h3>
          <div className="table-wrap">
            <table className="data">
              <tbody>
                {admin.open_by_department.map((row) => (
                  <tr key={row.department}>
                    <td className="cell-title">{row.department}</td>
                    <td className="mono">{row.open}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : undefined}

      <h3>SLA risk — nearest deadlines first</h3>
      <RiskTable rows={data.sla_risk} onOpenComplaint={onOpenComplaint} />
    </section>
  );
}
