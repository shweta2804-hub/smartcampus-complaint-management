// Shared UI primitives for the demo screens (design system in index.css).
// Small, presentational, dependency-free building blocks reused by every page.

import type { ReactNode } from "react";

import type { Complaint, ComplaintStatus, Priority } from "../api/complaints";

// --- formatting ----------------------------------------------------------------

export function formatDate(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString(undefined, {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatDateTime(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// --- badges ----------------------------------------------------------------------

/** CSS class per status: `.badge.st-submitted`, `.badge.st-resolved`, … */
export function statusBadge(status: ComplaintStatus): ReactNode {
  return <span className={`badge st-${status.toLowerCase()}`}>{status.replace("_", " ")}</span>;
}

/** CSS class per priority: `.badge.pr-low`, … `.badge.pr-critical`. */
export function priorityBadge(priority: Priority): ReactNode {
  return <span className={`badge pr-${priority.toLowerCase()}`}>{priority}</span>;
}

/** Backend SLA states (schemas/sla.py SlaState) → existing badge classes. */
export type SlaState =
  | "NO_SLA"
  | "ON_TRACK"
  | "WARNING"
  | "BREACHED"
  | "RESOLVED_OK"
  | "RESOLVED_LATE";

const SLA_STATE_BADGE: Record<SlaState, string> = {
  NO_SLA: "st-closed",
  ON_TRACK: "st-assigned",
  WARNING: "pr-high",
  BREACHED: "pr-critical",
  RESOLVED_OK: "st-resolved",
  RESOLVED_LATE: "st-escalated",
};

/** CSS class per SLA state, reusing the existing status/priority badge palette. */
export function slaStateBadgeClass(state: SlaState): string {
  return SLA_STATE_BADGE[state] ?? "st-closed";
}

/**
 * SLA cell for complaint lists — derived only from fields the list API already
 * returns (sla_due_at + status). No extra requests, no invented values.
 */
export function slaDueCell(complaint: Pick<Complaint, "sla_due_at" | "status">): ReactNode {
  if (!complaint.sla_due_at) return "—";
  const terminal = complaint.status === "RESOLVED" || complaint.status === "CLOSED" || complaint.status === "REJECTED";
  const overdue = !terminal && new Date(complaint.sla_due_at).getTime() < Date.now();
  return (
    <>
      {formatDate(complaint.sla_due_at)}{" "}
      {overdue ? <span className="badge pr-critical">overdue</span> : undefined}
    </>
  );
}

// --- small layout helpers ----------------------------------------------------------

export function StatCard(props: {
  label: string;
  value: number;
  variant?: "default" | "accent" | "success" | "warning" | "danger";
}): ReactNode {
  return (
    <div className={`stat-card${props.variant ? ` ${props.variant}` : ""}`}>
      <div className="stat-value">{props.value}</div>
      <div className="stat-label">{props.label}</div>
    </div>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }): ReactNode {
  return <div className="loading">{label}</div>;
}

export function EmptyState({ title, hint }: { title: string; hint?: string }): ReactNode {
  return (
    <div className="empty-state">
      <strong>{title}</strong>
      {hint ? <p className="muted">{hint}</p> : undefined}
    </div>
  );
}

export type AlertKind = "success" | "error" | "info" | "warning";

export function Alert({ kind, children }: { kind: AlertKind; children: ReactNode }): ReactNode {
  return <div className={`alert ${kind}`}>{children}</div>;
}

// --- real statistics computed from fetched complaints (no fake numbers) ------------

export interface ComplaintStats {
  total: number;
  pending: number;
  inProgress: number;
  resolved: number;
  highCritical: number;
}

const OPEN = new Set(["SUBMITTED", "CLASSIFIED", "ASSIGNED", "ESCALATED"]);

export function computeStats(items: Complaint[]): ComplaintStats {
  return {
    total: items.length,
    pending: items.filter((c) => OPEN.has(c.status)).length,
    inProgress: items.filter((c) => c.status === "IN_PROGRESS").length,
    resolved: items.filter((c) => c.status === "RESOLVED" || c.status === "CLOSED").length,
    highCritical: items.filter((c) => c.priority === "HIGH" || c.priority === "CRITICAL").length,
  };
}

// --- shared complaint table ----------------------------------------------------------

export function ComplaintTable({
  items,
  onOpen,
  showDepartment,
  showAssignee,
}: {
  items: Complaint[];
  onOpen: (complaint: Complaint) => void;
  showDepartment?: boolean;
  showAssignee?: boolean;
}): ReactNode {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Ticket</th>
            <th>Title</th>
            <th>Category</th>
            <th>Priority</th>
            {showDepartment ? <th>Department</th> : undefined}
            {showAssignee ? <th>Assigned Staff</th> : undefined}
            <th>Status</th>
            <th>SLA due</th>
            <th>Date</th>
          </tr>
        </thead>
        <tbody>
          {items.map((complaint) => (
            <tr key={complaint.id} className="row-click" onClick={() => onOpen(complaint)}>
              <td className="mono">{complaint.ticket_number}</td>
              <td className="cell-title">{complaint.title}</td>
              <td>{complaint.category?.name ?? "—"}</td>
              <td>{priorityBadge(complaint.priority)}</td>
              {showDepartment ? <td>{complaint.department?.name ?? "—"}</td> : undefined}
              {showAssignee ? <td>{complaint.assigned_to?.full_name ?? "Unassigned"}</td> : undefined}
              <td>{statusBadge(complaint.status)}</td>
              <td>{slaDueCell(complaint)}</td>
              <td>{formatDate(complaint.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
