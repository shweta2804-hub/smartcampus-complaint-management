// Role-aware dashboard page — all counts and SLA risks come from the existing
// role-scoped dashboard endpoints. No client-side sample or invented data.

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
import type { PageKey } from "./Layout";
import { Alert, EmptyState, Loading, StatCard, formatDateTime, priorityBadge, statusBadge } from "./ui";

function RiskTable({
  rows,
  onOpenComplaint,
  studentView = false,
}: {
  rows: SlaRiskItem[];
  onOpenComplaint: (complaintId: string) => void;
  studentView?: boolean;
}): ReactNode {
  if (rows.length === 0) {
    return (
      <EmptyState
        title={studentView ? "You’re all caught up" : "No open SLA risk"}
        hint={studentView ? "There are no complaints approaching or past an SLA deadline." : "Nothing is approaching or past its deadline."}
      />
    );
  }

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Ticket</th>
            <th>Complaint</th>
            <th>Priority</th>
            <th>Status</th>
            <th>SLA deadline</th>
            {!studentView ? <th>Assigned to</th> : undefined}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td className="mono">{row.ticket_number}</td>
              <td className="cell-title">
                <button className="table-link" onClick={() => onOpenComplaint(row.id)}>
                  {row.title}
                </button>
              </td>
              <td>{priorityBadge(row.priority as Parameters<typeof priorityBadge>[0])}</td>
              <td>{statusBadge(row.status as Parameters<typeof statusBadge>[0])}</td>
              <td>
                <span className={row.overdue ? "deadline overdue" : "deadline"}>
                  {row.sla_due_at ? formatDateTime(row.sla_due_at) : "Not set"}
                </span>
                {row.overdue ? <span className="badge pr-critical">Overdue</span> : undefined}
              </td>
              {!studentView ? <td>{row.assigned_to_name ?? "Unassigned"}</td> : undefined}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function StudentDashboardView({
  data,
  name,
  onNavigate,
  onOpenComplaint,
}: {
  data: StudentDashboard;
  name: string;
  onNavigate: (page: PageKey) => void;
  onOpenComplaint: (complaintId: string) => void;
}): ReactNode {
  return (
    <section className="dashboard student-dashboard" aria-labelledby="dashboard-title">
      <header className="dashboard-heading">
        <div>
          <p className="eyebrow">Student portal</p>
          <h1 id="dashboard-title">Your complaint overview</h1>
          <p className="dashboard-intro">Welcome back, {name}. Follow the progress of your campus requests in one place.</p>
        </div>
        <button className="button dashboard-primary-action" onClick={() => onNavigate("submit")}>
          <span aria-hidden="true">+</span> Submit a complaint
        </button>
      </header>

      <div className="dashboard-stats" aria-label="Complaint summary">
        <StatCard label="Total complaints" value={data.total} variant="accent" />
        <StatCard label="Open" value={data.open} variant="warning" />
        <StatCard label="Resolved" value={data.resolved} variant="success" />
        <StatCard label="Escalated" value={data.escalated} variant="danger" />
      </div>

      <div className="student-dashboard-grid">
        <section className="card dashboard-panel" aria-labelledby="attention-title">
          <div className="dashboard-panel-heading">
            <div>
              <h2 id="attention-title">SLA deadlines</h2>
              <p className="muted">Complaints approaching or past their response deadline.</p>
            </div>
            <span className="record-count">{data.sla_risk.length}</span>
          </div>
          <RiskTable rows={data.sla_risk} onOpenComplaint={onOpenComplaint} studentView />
        </section>

        <aside className="card dashboard-quick-links" aria-labelledby="quick-links-title">
          <p className="eyebrow">Shortcuts</p>
          <h2 id="quick-links-title">What would you like to do?</h2>
          <button className="quick-link" onClick={() => onNavigate("my-complaints")}>
            <span className="quick-link-icon" aria-hidden="true">≡</span>
            <span><strong>View my complaints</strong><small>Check status and follow updates</small></span>
            <span className="quick-link-arrow" aria-hidden="true">›</span>
          </button>
          <button className="quick-link" onClick={() => onNavigate("notifications")}>
            <span className="quick-link-icon" aria-hidden="true">•</span>
            <span><strong>Notifications</strong><small>See recent activity on your requests</small></span>
            <span className="quick-link-arrow" aria-hidden="true">›</span>
          </button>
          <div className="dashboard-note">
            <strong>Need to report an issue?</strong>
            <p>Share the details with your campus team to get started.</p>
            <button className="text-action" onClick={() => onNavigate("submit")}>Start a submission <span aria-hidden="true">→</span></button>
          </div>
        </aside>
      </div>
    </section>
  );
}

export function Dashboard({
  onOpenComplaint,
  onNavigate,
}: {
  onOpenComplaint: (complaintId: string) => void;
  onNavigate: (page: PageKey) => void;
}): ReactNode {
  const { user } = useAuth();
  const role = user?.role.code ?? "STUDENT";
  const isStudent = role === "STUDENT" || role === "FACULTY";

  const [data, setData] = useState<StudentDashboard | StaffDashboardData | AdminDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const load =
      role === "ADMIN" || role === "DEPARTMENT_HEAD"
        ? fetchAdminDashboard()
        : isStudent
          ? fetchStudentDashboard()
          : fetchStaffDashboard();
    load
      .then((payload) => {
        if (active) setData(payload);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [isStudent, role]);

  if (error) return <div className="dashboard-state"><Alert kind="error">{error}</Alert></div>;
  if (!data) return <div className="dashboard-state"><Loading label="Loading dashboard…" /></div>;

  if (isStudent) {
    return (
      <StudentDashboardView
        data={data as StudentDashboard}
        name={user?.full_name.split(" ")[0] ?? "there"}
        onNavigate={onNavigate}
        onOpenComplaint={onOpenComplaint}
      />
    );
  }

  const admin = role === "ADMIN" ? (data as AdminDashboard) : null;
  const heading = admin
    ? "Campus overview"
    : role === "DEPARTMENT_HEAD"
      ? "Department overview"
      : "My work queue";

  return (
    <section className="dashboard staff-dashboard" aria-labelledby="dashboard-title">
      <header className="dashboard-heading">
        <div>
          <p className="eyebrow">SmartCampus</p>
          <h1 id="dashboard-title">{heading}</h1>
          <p className="dashboard-intro">A clear view of complaint activity and upcoming service deadlines.</p>
        </div>
      </header>
      <div className="dashboard-stats" aria-label="Complaint summary">
        <StatCard label="Total" value={data.total} />
        <StatCard label="Open" value={data.open} variant="warning" />
        <StatCard label="Resolved" value={data.resolved} variant="success" />
        <StatCard label="Escalated" value={data.escalated} variant="danger" />
        {admin ? <StatCard label="Open & unassigned" value={admin.unassigned_open} variant="accent" /> : undefined}
      </div>

      {admin && admin.open_by_department.length > 0 ? (
        <section className="card dashboard-panel">
          <div className="dashboard-panel-heading"><div><h2>Open complaints by department</h2><p className="muted">Current open workload by campus department.</p></div></div>
          <div className="table-wrap">
            <table>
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
        </section>
      ) : undefined}

      <section className="card dashboard-panel">
        <div className="dashboard-panel-heading"><div><h2>SLA risk</h2><p className="muted">Nearest deadlines first.</p></div></div>
        <RiskTable rows={data.sla_risk} onOpenComplaint={onOpenComplaint} />
      </section>
    </section>
  );
}
