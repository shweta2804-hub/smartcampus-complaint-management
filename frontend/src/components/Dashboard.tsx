// Role-aware dashboard page (Phase 14) — renders GET /dashboard/student,
// /dashboard/staff or /dashboard/admin for the signed-in role (student: own
// complaints, staff: work queue, admin & department heads: campus/department
// overview). Plain stat cards and tables only — no chart library, no mock data.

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
import { Alert, EmptyState, Loading, StatCard, formatDate, priorityBadge, statusBadge } from "./ui";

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
      <table>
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
}: {
  onOpenComplaint: (complaintId: string) => void;
}): ReactNode {
  const { user } = useAuth();
  const role = user?.role.code ?? "STUDENT";

  const [data, setData] = useState<StudentDashboard | StaffDashboardData | AdminDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    // STUDENT/FACULTY see their own numbers; ADMIN the campus overview and
    // DEPARTMENT_HEAD the department-scoped overview (GET /dashboard/admin
    // narrows heads to their own department on the backend); STAFF sees its
    // work queue.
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
    return () => {
      active = false;
    };
  }, [role]);

  if (error) return <Alert kind="error">{error}</Alert>;
  if (!data) return <Loading label="Loading dashboard…" />;

  const admin = role === "ADMIN" ? (data as AdminDashboard) : null;

  return (
    <section>
      <h2>{admin ? "Campus overview" : role === "DEPARTMENT_HEAD" ? "Department overview" : role === "STUDENT" || role === "FACULTY" ? "My complaints" : "My work queue"}</h2>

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
        </>
      ) : undefined}

      <h3>SLA risk — nearest deadlines first</h3>
      <RiskTable rows={data.sla_risk} onOpenComplaint={onOpenComplaint} />
    </section>
  );
}
