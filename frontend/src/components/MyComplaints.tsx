// My Complaints: searchable, filterable list of the signed-in user's tickets.
// Filters query the real API; the text search filters client-side on title/ticket.

import { useEffect, useMemo, useState, type ReactNode } from "react";

import {
  listComplaints,
  type Complaint,
  type ComplaintStatus,
  type Priority,
} from "../api/complaints";
import { Alert, ComplaintTable, EmptyState, Loading } from "./ui";
import type { PageKey } from "./Layout";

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
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<ComplaintStatus | "">("");
  const [priority, setPriority] = useState<Priority | "">("");

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    listComplaints({ limit: 200 })
      .then((page) => {
        if (!cancelled) {
          setItems(page.items);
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

  return (
    <>
      <div className="page-head">
        <div>
          <h1>My Complaints</h1>
          <p className="muted">Every complaint you have submitted, newest first.</p>
        </div>
        <button className="button" onClick={() => onNavigate("submit")}>
          Submit Complaint
        </button>
      </div>

      <section className="card">
        <div className="filter-row">
          <input
            className="input grow"
            placeholder="Search by title or ticket number…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <select
            className="input"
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
            className="input"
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
        </div>

        {state === "loading" ? (
          <Loading label="Loading complaints…" />
        ) : state === "error" ? (
          <Alert kind="error">{error}</Alert>
        ) : filtered.length === 0 ? (
          <EmptyState
            title={items.length === 0 ? "No complaints yet" : "No complaints match your filters"}
            hint={
              items.length === 0
                ? "Submit your first complaint from the sidebar."
                : "Try clearing the search or filters."
            }
          />
        ) : (
          <>
            <p className="muted result-count">
              {filtered.length} of {items.length} complaints
            </p>
            <ComplaintTable items={filtered} onOpen={onOpenComplaint} />
          </>
        )}
      </section>
    </>
  );
}
