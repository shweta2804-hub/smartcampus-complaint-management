// My Complaints: searchable, filterable list of the signed-in user's tickets.
// Filters query the real API; the text search filters client-side on title/ticket.

import { useEffect, useMemo, useState, type ReactNode } from "react";

import {
  listComplaints,
  type Complaint,
  type ComplaintStatus,
  type Priority,
} from "../api/complaints";
import { Alert, EmptyState, Loading, StatCard, formatDate, priorityBadge, slaDueCell, statusBadge } from "./ui";
import type { PageKey } from "./Layout";

// --- list helpers (derived only from fields the list API already returns) --------

function isClosed(complaint: Complaint): boolean {
  return (
    complaint.status === "RESOLVED" ||
    complaint.status === "CLOSED" ||
    complaint.status === "REJECTED"
  );
}

function isOverdue(complaint: Complaint): boolean {
  return (
    !isClosed(complaint) &&
    !!complaint.sla_due_at &&
    new Date(complaint.sla_due_at).getTime() < Date.now()
  );
}

/** Open tickets that are late, escalated or high/critical priority. */
function needsAttention(complaint: Complaint): boolean {
  if (isClosed(complaint)) return false;
  return (
    isOverdue(complaint) ||
    complaint.status === "ESCALATED" ||
    complaint.priority === "HIGH" ||
    complaint.priority === "CRITICAL"
  );
}

const STATUSES: ComplaintStatus[] = [
  "SUBMITTED",
  "CLASSIFIED",
  "ASSIGNED",
  "IN_PROGRESS",
  "ESCALATED",
  "RESOLVED",
  "CLOSED",
  "REJECTED",
];
const PRIORITIES: Priority[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

export function MyComplaints({
  onOpenComplaint,
  onNavigate,
}: {
  onOpenComplaint: (complaint: Complaint) => void;
  onNavigate: (page: PageKey) => void;
}): ReactNode {
  const [items, setItems] = useState<Complaint[]>([]);
  const [total, setTotal] = useState(0);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<ComplaintStatus | "">("");
  const [priority, setPriority] = useState<Priority | "">("");

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    listComplaints({ limit: 100 })
      .then((page) => {
        if (!cancelled) {
          setItems(page.items);
          setTotal(page.total);
          setState("ready");
        }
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

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return items
      .filter((c) => !status || c.status === status)
      .filter((c) => !priority || c.priority === priority)
      .filter(
        (c) =>
          !needle ||
          c.title.toLowerCase().includes(needle) ||
          c.ticket_number.toLowerCase().includes(needle),
      )
      .sort((a, b) => b.created_at.localeCompare(a.created_at));
  }, [items, search, status, priority]);

  const summary = useMemo(
    () => ({
      total: items.length,
      open: items.filter((c) => !isClosed(c)).length,
      resolved: items.filter((c) => c.status === "RESOLVED" || c.status === "CLOSED").length,
      attention: items.filter(needsAttention).length,
    }),
    [items],
  );

  const hasFilters = Boolean(search.trim() || status || priority);

  function clearFilters(): void {
    setSearch("");
    setStatus("");
    setPriority("");
  }

  return (
    <>
      <div className="page-head mc-head">
        <div>
          <h1>My Complaints</h1>
          <p className="muted">
            Track the complaints you have submitted and their current status.
          </p>
        </div>
        <button className="button" onClick={() => onNavigate("submit")}>
          Report a Complaint
        </button>
      </div>

      <section className="stats-grid">
        <StatCard label="Total" value={summary.total} />
        <StatCard label="Open" value={summary.open} variant="accent" />
        <StatCard label="Needs attention" value={summary.attention} variant="warning" />
        <StatCard label="Resolved" value={summary.resolved} variant="success" />
      </section>

      <section className="card mc-list">
        <div className="mc-filters">
          <input
            className="mc-input"
            placeholder="Search by title or ticket number…"
            aria-label="Search complaints"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <select
            className="mc-select"
            aria-label="Filter by status"
            value={status}
            onChange={(event) => setStatus(event.target.value as ComplaintStatus | "")}
          >
            <option value="">All statuses</option>
            {STATUSES.map((value) => (
              <option key={value} value={value}>
                {value.replace("_", " ")}
              </option>
            ))}
          </select>
          <select
            className="mc-select"
            aria-label="Filter by priority"
            value={priority}
            onChange={(event) => setPriority(event.target.value as Priority | "")}
          >
            <option value="">All priorities</option>
            {PRIORITIES.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          {hasFilters ? (
            <button type="button" className="link" onClick={clearFilters}>
              Clear filters
            </button>
          ) : undefined}
        </div>

        {state === "loading" ? (
          <Loading label="Loading complaints…" />
        ) : state === "error" ? (
          <Alert kind="error">{error}</Alert>
        ) : filtered.length === 0 ? (
          <>
            <EmptyState
              title={items.length === 0 ? "No complaints yet" : "No complaints match your filters"}
              hint={
                items.length === 0
                  ? "Your submitted complaints will appear here."
                  : "Try clearing the search or filters."
              }
            />
            <div className="mc-empty-actions">
              {items.length === 0 ? (
                <button className="button" onClick={() => onNavigate("submit")}>
                  Report a Complaint
                </button>
              ) : (
                <button type="button" className="button secondary" onClick={clearFilters}>
                  Clear filters
                </button>
              )}
            </div>
          </>
        ) : (
          <>
            <p className="muted mc-count">
              Showing {filtered.length} of {total || items.length} complaints
            </p>
            <div className="table-wrap">
              <table className="data mc-table">
                <thead>
                  <tr>
                    <th>Ticket</th>
                    <th>Complaint</th>
                    <th>Location</th>
                    <th>Category</th>
                    <th>Priority</th>
                    <th>Status</th>
                    <th>SLA due</th>
                    <th>Created</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((complaint) => (
                    <tr
                      key={complaint.id}
                      className="clickable"
                      onClick={() => onOpenComplaint(complaint)}
                    >
                      <td className="mono" data-label="Ticket">
                        {complaint.ticket_number}
                        {complaint.is_duplicate ? (
                          <span className="badge duplicate">duplicate</span>
                        ) : undefined}
                      </td>
                      <td className="mc-title" data-label="Complaint">
                        {complaint.title}
                      </td>
                      <td data-label="Location">{complaint.location ?? "—"}</td>
                      <td data-label="Category">{complaint.category?.name ?? "Pending"}</td>
                      <td data-label="Priority">{priorityBadge(complaint.priority)}</td>
                      <td data-label="Status">{statusBadge(complaint.status)}</td>
                      <td className="mc-cell-date" data-label="SLA due">{slaDueCell(complaint)}</td>
                      <td className="mc-cell-date" data-label="Created">{formatDate(complaint.created_at)}</td>
                      <td className="mc-action" data-label="Action">
                        <button
                          type="button"
                          className="button small"
                          onClick={(event) => {
                            event.stopPropagation();
                            onOpenComplaint(complaint);
                          }}
                        >
                          View
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </>
  );
}
