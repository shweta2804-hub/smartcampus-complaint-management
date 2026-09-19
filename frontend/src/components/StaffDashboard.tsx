// Staff / Admin console (Frontend Demo Upgrade).
//
// Department-wide complaint list with real filters (status, priority, category)
// plus client-side text search, live counters computed from the fetched items,
// and the Phase 9 staff-workload panel (GET /staff/workload — admin/department
// head only; other authorised roles simply don't see that panel). Every number
// comes from the backend — no mock data.

import { useEffect, useMemo, useState, type ReactNode } from "react";

import { listCategories, listDepartments } from "../api/auth";
import {
  listComplaints,
  staffWorkload,
  type Complaint,
  type ComplaintStatus,
  type Priority,
  type Ref,
  type StaffWorkloadRow,
} from "../api/complaints";
import {
  Alert,
  ComplaintTable,
  EmptyState,
  Loading,
  StatCard,
  computeStats,
  statusBadge,
} from "./ui";

const STATUS_OPTIONS: ComplaintStatus[] = [
  "SUBMITTED",
  "CLASSIFIED",
  "ASSIGNED",
  "IN_PROGRESS",
  "ESCALATED",
  "RESOLVED",
  "REJECTED",
  "CLOSED",
];
const PRIORITY_OPTIONS: Priority[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

export function StaffDashboard({
  onOpenComplaint,
}: {
  onOpenComplaint: (complaint: Complaint) => void;
}): ReactNode {
  const [items, setItems] = useState<Complaint[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [errorMessage, setErrorMessage] = useState("");

  const [categories, setCategories] = useState<Ref[]>([]);
  const [departments, setDepartments] = useState<Ref[]>([]);

  const [status, setStatus] = useState<ComplaintStatus | "">("");
  const [priority, setPriority] = useState<Priority | "">("");
  const [categoryId, setCategoryId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [search, setSearch] = useState("");

  const [workload, setWorkload] = useState<StaffWorkloadRow[] | null>(null);
  const [workloadNote, setWorkloadNote] = useState<string | null>(null);

  useEffect(() => {
    void listComplaints({ limit: 100 })
      .then((page) => {
        setItems(page.items);
        setState("ready");
      })
      .catch((error: Error) => {
        setErrorMessage(error.message);
        setState("error");
      });
    void listCategories().then(setCategories).catch(() => setCategories([]));
    void listDepartments().then(setDepartments).catch(() => setDepartments([]));
  }, []);

  // Workload panel — a 403 for plain staff roles is expected, not an error.
  useEffect(() => {
    void staffWorkload()
      .then((page) => setWorkload(page.items))
      .catch(() =>
        setWorkloadNote(
          "Workload breakdown is visible to Admin and Department Head roles.",
        ),
      );
  }, []);

  const visible = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return items.filter((complaint) => {
      if (status && complaint.status !== status) return false;
      if (priority && complaint.priority !== priority) return false;
      if (categoryId && complaint.category?.id !== categoryId) return false;
      if (departmentId && complaint.department.id !== departmentId) return false;
      if (
        needle &&
        !`${complaint.ticket_number} ${complaint.title} ${complaint.reporter.full_name}`
          .toLowerCase()
          .includes(needle)
      )
        return false;
      return true;
    });
  }, [items, status, priority, categoryId, departmentId, search]);

  const stats = computeStats(visible);

  function resetFilters() {
    setStatus("");
    setPriority("");
    setCategoryId("");
    setDepartmentId("");
    setSearch("");
  }

  if (state === "loading") return <Loading label="Loading complaints…" />;
  if (state === "error")
    return (
      <section className="page">
        <Alert kind="error">{errorMessage}</Alert>
      </section>
    );

  return (
    <section className="page">
      <div className="page-head">
        <div>
          <h1>Staff Console</h1>
          <p className="muted">Department-wide complaints and staff workload.</p>
        </div>
      </div>

      <div className="stat-grid">
        <StatCard label="Total Complaints" value={stats.total} />
        <StatCard label="Pending" value={stats.pending} variant="warning" />
        <StatCard label="In Progress" value={stats.inProgress} variant="accent" />
        <StatCard label="Resolved" value={stats.resolved} variant="success" />
        <StatCard label="High / Critical" value={stats.highCritical} variant="danger" />
      </div>

      <div className="card">
        <div className="filter-bar">
          <input
            className="input"
            placeholder="Search ticket, title or reporter…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <select
            className="input"
            value={status}
            onChange={(event) => setStatus(event.target.value as ComplaintStatus | "")}
          >
            <option value="">All statuses</option>
            {STATUS_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option.replace("_", " ")}
              </option>
            ))}
          </select>
          <select
            className="input"
            value={priority}
            onChange={(event) => setPriority(event.target.value as Priority | "")}
          >
            <option value="">All priorities</option>
            {PRIORITY_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
          <select
            className="input"
            value={categoryId}
            onChange={(event) => setCategoryId(event.target.value)}
          >
            <option value="">All categories</option>
            {categories.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </select>
          <select
            className="input"
            value={departmentId}
            onChange={(event) => setDepartmentId(event.target.value)}
          >
            <option value="">All departments</option>
            {departments.map((department) => (
              <option key={department.id} value={department.id}>
                {department.name}
              </option>
            ))}
          </select>
          <button className="button ghost" onClick={resetFilters}>
            Reset
          </button>
        </div>

        {visible.length === 0 ? (
          <EmptyState
            title="No complaints match the current filters"
            hint="Try clearing the search box or selecting a different status."
          />
        ) : (
          <ComplaintTable
            items={visible}
            onOpen={onOpenComplaint}
            showDepartment
            showAssignee
          />
        )}
        <p className="muted small">
          Showing {visible.length} of {items.length} loaded complaints.
        </p>
      </div>

      <div className="card">
        <h2>Staff Workload</h2>
        <p className="muted small">
          Open complaints per staff member — the assignment engine picks the
          least-busy eligible staff member in the routed department.
        </p>
        {workloadNote ? <Alert kind="info">{workloadNote}</Alert> : undefined}
        {workload && workload.length === 0 ? (
          <EmptyState title="No active staff found" />
        ) : undefined}
        {workload && workload.length > 0 ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Staff Member</th>
                  <th>Email</th>
                  <th>Open Complaints</th>
                </tr>
              </thead>
              <tbody>
                {workload.map((row) => (
                  <tr key={row.user_id}>
                    <td>{row.full_name}</td>
                    <td className="mono">{row.email}</td>
                    <td>
                      <span className={row.open_count > 0 ? "workload-count busy" : "workload-count"}>
                        {row.open_count}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : undefined}
      </div>

      <div className="card">
        <h2>Status legend</h2>
        <div className="legend-row">
          {STATUS_OPTIONS.map((option) => (
            <span key={option}>{statusBadge(option)}</span>
          ))}
        </div>
      </div>
    </section>
  );
}
