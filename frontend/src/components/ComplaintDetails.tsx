// Complaint details: full information, smart-engine results, workflow timeline,
// comments and attachments. Staff see assignment/status actions (RBAC-aware).

import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

import {
  addComment,
  assignComplaint,
  downloadAttachment,
  escalateComplaint,
  getComplaint,
  getComplaintSla,
  listComments,
  listStatusHistory,
  resolveComplaint,
  staffWorkload,
  updateStatus,
  uploadAttachment,
  type Comment,
  type Complaint,
  type ComplaintStatus,
  type SlaEvaluation,
  type StaffWorkloadRow,
  type StatusHistoryEntry,
} from "../api/complaints";
import { useAuth } from "../auth/AuthContext";
import {
  Alert,
  Loading,
  formatDateTime,
  priorityBadge,
  slaStateBadgeClass,
  statusBadge,
  type SlaState,
} from "./ui";

// Roles allowed to run complaint management actions (internal comments,
// assignment, status changes, resolve). This mirrors the backend management
// set `MANAGEMENT_ROLES` / `_can_manage_complaint` in
// backend/app/api/v1/complaints.py — ADMIN, STAFF and DEPARTMENT_HEAD.
// The server still enforces it and additionally scopes STAFF/DEPARTMENT_HEAD
// to their own department. PBL_COORDINATOR is NOT a management role.
const STAFF_ROLES = ["STAFF", "DEPARTMENT_HEAD", "ADMIN"];

/**
 * One row of the activity feed. Built only from status-history rows and
 * comments already returned by the API — no event is invented client-side.
 */
type FeedEntry =
  | {
      kind: "status";
      id: string;
      at: string;
      from: ComplaintStatus | null;
      to: ComplaintStatus;
      by: string | null;
      note: string | null;
    }
  | {
      kind: "comment";
      id: string;
      at: string;
      author: string;
      body: string;
      internal: boolean;
    };

export function ComplaintDetails({
  complaintId,
  onBack,
}: {
  complaintId: string;
  onBack: () => void;
}): ReactNode {
  const { user } = useAuth();
  const [complaint, setComplaint] = useState<Complaint | null>(null);
  const [sla, setSla] = useState<SlaEvaluation | null>(null);
  const [history, setHistory] = useState<StatusHistoryEntry[]>([]);
  const [comments, setComments] = useState<Comment[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionInfo, setActionInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const isStaff = STAFF_ROLES.includes(user?.role.code ?? "");

  const reload = useCallback(async () => {
    const [fresh, entries, notes, slaEvaluation] = await Promise.all([
      getComplaint(complaintId),
      listStatusHistory(complaintId),
      listComments(complaintId),
      // SLA state is informational; a failed evaluation must not hide the
      // complaint itself, so it is fetched non-fatally.
      getComplaintSla(complaintId).catch(() => null),
    ]);
    setComplaint(fresh);
    setSla(slaEvaluation);
    setHistory(entries);
    setComments(notes);
  }, [complaintId]);

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    reload()
      .then(() => {
        if (!cancelled) setState("ready");
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load complaint.");
          setState("error");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [reload]);

  /** Runs a staff action against the API then refreshes everything shown. */
  async function run(action: () => Promise<unknown>, success: string) {
    setBusy(true);
    setActionError(null);
    setActionInfo(null);
    try {
      await action();
      await reload();
      setActionInfo(success);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "Action failed.");
    } finally {
      setBusy(false);
    }
  }

  /** Merged, reverse-chronological activity feed (status events + comments). */
  const feed = useMemo<FeedEntry[]>(() => {
    const merged: FeedEntry[] = [
      ...comments.map((note) => ({
        kind: "comment" as const,
        id: note.id,
        at: note.created_at,
        author: note.author.full_name,
        body: note.body,
        internal: note.is_internal,
      })),
      ...history.map((entry) => ({
        kind: "status" as const,
        id: entry.id,
        at: entry.created_at,
        from: entry.from_status,
        to: entry.to_status,
        by: entry.changed_by_name,
        note: entry.comment,
      })),
    ];
    return merged.sort((a, b) => b.at.localeCompare(a.at));
  }, [comments, history]);

  if (state === "loading") return <Loading label="Loading complaint…" />;
  if (state === "error" || !complaint) return <Alert kind="error">{error}</Alert>;

  return (
    <>
      <header className="page-head cd-head">
        <button className="link" onClick={onBack}>
          ← Back to My Complaints
        </button>
        <div className="cd-head-row">
          <span className="mono cd-ticket">{complaint.ticket_number}</span>
          {statusBadge(complaint.status)}
          {priorityBadge(complaint.priority)}
          {complaint.is_duplicate ? <span className="badge duplicate">DUPLICATE</span> : undefined}
          {sla ? (
            <span className={`badge ${slaStateBadgeClass(sla.state as SlaState)}`}>
              SLA {sla.state.replace("_", " ").toLowerCase()}
            </span>
          ) : undefined}
        </div>
        <h1 className="cd-title">{complaint.title}</h1>
        <p className="cd-sub">
          Submitted by {complaint.reporter.full_name} on{" "}
          {formatDateTime(complaint.created_at)} · {complaint.category?.name ?? "Not yet classified"} ·{" "}
          {complaint.department.name}
        </p>
      </header>

      {actionError ? <Alert kind="error">{actionError}</Alert> : undefined}
      {actionInfo ? <Alert kind="success">{actionInfo}</Alert> : undefined}

      <div className="cd-grid">
        <div className="cd-col">
          <section className="card">
            <h2>Complaint details</h2>
            <p className="cd-description">{complaint.description}</p>
            <dl className="info-list cd-meta">
              <div>
                <dt>Category</dt>
                <dd>{complaint.category?.name ?? "Not yet classified"}</dd>
              </div>
              <div>
                <dt>Department</dt>
                <dd>{complaint.department.name}</dd>
              </div>
              <div>
                <dt>Issue</dt>
                <dd>{complaint.issue ?? "—"}</dd>
              </div>
              <div>
                <dt>Location</dt>
                <dd>{complaint.location ?? "—"}</dd>
              </div>
              <div>
                <dt>Affected users</dt>
                <dd>{complaint.affected_users_count}</dd>
              </div>
              <div>
                <dt>Reported by</dt>
                <dd>{complaint.reporter.full_name}</dd>
              </div>
              <div>
                <dt>Created</dt>
                <dd>{formatDateTime(complaint.created_at)}</dd>
              </div>
              {complaint.resolved_at ? (
                <div>
                  <dt>Resolved</dt>
                  <dd>{formatDateTime(complaint.resolved_at)}</dd>
                </div>
              ) : undefined}
              <div>
                <dt>Complaint ID</dt>
                <dd className="mono cd-id">{complaint.id}</dd>
              </div>
            </dl>
          </section>

          <section className="card">
            <h2>Attachments</h2>
            {complaint.attachments.length === 0 ? (
              <p className="cd-empty">No files attached to this complaint yet.</p>
            ) : (
              <ul className="attachment-list">
                {complaint.attachments.map((file) => (
                  <li key={file.id}>
                    <div className="cd-attach-main">
                      <span className="cd-attach-name">{file.file_name}</span>
                      <span className="muted">
                        {Math.max(1, Math.round(file.file_size_bytes / 1024))} KB ·{" "}
                        {file.content_type}
                      </span>
                    </div>
                    <button
                      className="button small secondary"
                      onClick={() => void downloadAttachment(file.id, file.file_name)}
                    >
                      Download
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <AttachmentUploader
              busy={busy}
              onSubmit={(file) =>
                run(async () => {
                  await uploadAttachment(complaint.id, file);
                }, "Attachment uploaded.")
              }
            />
          </section>

          <section className="card">
            <h2>Activity</h2>
            <p className="muted cd-hint">
              Status changes and comments, newest first — taken from the complaint's own
              audit trail.
            </p>
            {feed.length === 0 ? (
              <p className="cd-empty">No activity recorded yet.</p>
            ) : (
              <ol className="timeline cd-feed">
                {feed.map((entry) => (
                  <li
                    key={`${entry.kind}-${entry.id}`}
                    className={entry.kind === "comment" ? "cd-feed-comment" : "cd-feed-status"}
                  >
                    <div className="cd-feed-head">
                      <span className="cd-feed-kind">
                        {entry.kind === "comment" ? "Comment" : "Status"}
                      </span>
                      {entry.kind === "status" ? (
                        <>
                          {entry.from ? (
                            <span className="muted cd-feed-from">
                              {entry.from.replace("_", " ")} →
                            </span>
                          ) : undefined}
                          {statusBadge(entry.to)}
                        </>
                      ) : (
                        <strong className="cd-feed-author">{entry.author}</strong>
                      )}
                      {entry.kind === "comment" && entry.internal ? (
                        <span className="badge pr-low">internal</span>
                      ) : undefined}
                      <span className="when">{formatDateTime(entry.at)}</span>
                      {entry.kind === "status" && entry.by ? (
                        <span className="muted cd-feed-by">· by {entry.by}</span>
                      ) : undefined}
                    </div>
                    {entry.kind === "comment" ? (
                      <p className="cd-feed-body">{entry.body}</p>
                    ) : entry.note ? (
                      <p className="muted cd-feed-note">“{entry.note}”</p>
                    ) : undefined}
                  </li>
                ))}
              </ol>
            )}
            <CommentForm
              busy={busy}
              isStaff={isStaff}
              onSubmit={(body, internal) =>
                run(async () => {
                  await addComment(complaint.id, body, internal);
                }, "Comment added.")
              }
            />
          </section>
        </div>

        <div className="cd-col cd-side">
          <section className="card">
            <h2>Case status</h2>
            <dl className="cd-facts">
              <div>
                <dt>Status</dt>
                <dd>{statusBadge(complaint.status)}</dd>
              </div>
              <div>
                <dt>Priority</dt>
                <dd>
                  {priorityBadge(complaint.priority)}
                  {complaint.priority_score !== null ? (
                    <span className="muted"> · {complaint.priority_score}</span>
                  ) : undefined}
                </dd>
              </div>
              <div>
                <dt>Severity</dt>
                <dd>{complaint.severity}</dd>
              </div>
              <div>
                <dt>Assigned staff</dt>
                <dd>{complaint.assigned_to?.full_name ?? "Unassigned"}</dd>
              </div>
              <div className="cd-fact-wide">
                <dt>SLA due</dt>
                <dd>
                  {sla
                    ? sla.sla_due_at
                      ? formatDateTime(sla.sla_due_at)
                      : "No SLA rule"
                    : complaint.sla_due_at
                      ? formatDateTime(complaint.sla_due_at)
                      : "No SLA information"}
                  {sla?.rule_name ? <span className="muted"> · {sla.rule_name}</span> : undefined}
                </dd>
              </div>
            </dl>
            {sla ? (
              <div className="cd-sla">
                <span className={`badge ${slaStateBadgeClass(sla.state as SlaState)}`}>
                  SLA {sla.state.replace("_", " ").toLowerCase()}
                </span>
                {sla.warning_at ? (
                  <span className="muted">warn {formatDateTime(sla.warning_at)}</span>
                ) : undefined}
                {sla.escalate_at ? (
                  <span className="muted">escalate {formatDateTime(sla.escalate_at)}</span>
                ) : undefined}
                {sla.escalated_count > 0 ? (
                  <span className="badge st-escalated">escalated ×{sla.escalated_count}</span>
                ) : undefined}
              </div>
            ) : undefined}
            {sla?.reason ? <p className="muted cd-reason">{sla.reason}</p> : undefined}
          </section>

          <section className="card">
            <h2>Smart engine results</h2>
            <dl className="cd-facts">
              <div className="cd-fact-wide">
                <dt>Classification</dt>
                <dd>
                  {complaint.category?.name ?? "Not yet classified"}
                  <span className="muted"> · rule-based keywords</span>
                </dd>
              </div>
              <div className="cd-fact-wide">
                <dt>Duplicate detection</dt>
                <dd>
                  {complaint.is_duplicate
                    ? `Duplicate of ticket ${complaint.master_incident_id?.slice(0, 8) ?? "—"}`
                    : "No duplicate found"}
                </dd>
              </div>
              <div className="cd-fact-wide">
                <dt>Department routing</dt>
                <dd>{complaint.department.name}</dd>
              </div>
              <div className="cd-fact-wide">
                <dt>Workload assignment</dt>
                <dd>{complaint.assigned_to?.full_name ?? "Pending assignment"}</dd>
              </div>
            </dl>
          </section>
          <StaffActions complaint={complaint} run={run} busy={busy} />
        </div>
      </div>
    </>
  );
}

/** Staff-only workflow actions: assignment (auto/manual) and status changes. */
function StaffActions({
  busy,
  complaint,
  run,
}: {
  busy: boolean;
  complaint: Complaint;
  run: (action: () => Promise<unknown>, success: string) => Promise<void>;
}): ReactNode {
  const { user } = useAuth();
  const isStaff = STAFF_ROLES.includes(user?.role.code ?? "");
  const [staff, setStaff] = useState<StaffWorkloadRow[]>([]);
  const [assignee, setAssignee] = useState("");
  const [notes, setNotes] = useState("");
  const [resolveNote, setResolveNote] = useState("");

  // Load the routed department's staff (with live workload) once, for the
  // manual-assign dropdown. The backend already scopes this list by RBAC.
  useEffect(() => {
    if (!isStaff) return;
    let cancelled = false;
    staffWorkload()
      .then((page) => {
        if (cancelled) return;
        setStaff(
          page.items.filter((row) => row.department_id === complaint.department?.id),
        );
      })
      .catch(() => setStaff([])); // dropdown simply stays empty on failure
    return () => {
      cancelled = true;
    };
  }, [isStaff, complaint.department?.id]);

  if (!isStaff) return undefined;

  const canStartWork = complaint.status === "ASSIGNED";
  const canResolve = ["ASSIGNED", "IN_PROGRESS", "ESCALATED"].includes(complaint.status);
  // Escalation only makes sense while the ticket is active and has not already
  // been escalated; terminal states and ESCALATED itself are excluded.
  const canEscalate = ["SUBMITTED", "CLASSIFIED", "ASSIGNED", "IN_PROGRESS"].includes(complaint.status);

  return (
    <section className="card cd-staff">
      <h2>Staff actions</h2>
      <div className="action-row">
        {complaint.assigned_to ? (
          <p className="muted">
            Assigned to <strong>{complaint.assigned_to.full_name}</strong>
          </p>
        ) : (
          <>
            <button
              className="button"
              disabled={false}
              onClick={() => void run(() => assignComplaint(complaint.id), "Staff assigned automatically (lowest workload).")}
            >
              Assign automatically
            </button>
            <select value={assignee} onChange={(e) => setAssignee(e.target.value)}>
              <option value="">Assign manually — choose staff…</option>
              {staff.map((row) => (
                <option key={row.user_id} value={row.user_id}>
                  {row.full_name} ({row.open_count} open)
                </option>
              ))}
            </select>
            <button
              className="button secondary"
              disabled={!assignee}
              onClick={() =>
                void run(
                  () => assignComplaint(complaint.id, assignee, notes || undefined),
                  "Staff assigned.",
                ).then(() => {
                  setAssignee("");
                  setNotes("");
                })
              }
            >
              Assign
            </button>
            {staff.length === 0 ? (
              <span className="muted">No staff found for this department.</span>
            ) : undefined}
          </>
        )}
        <input
          placeholder="Assignment notes (optional)"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          disabled={!!complaint.assigned_to}
        />
      </div>
      <div className="action-row">
        <button
          className="button secondary"
          disabled={!canStartWork}
          onClick={() => void run(() => updateStatus(complaint.id, "IN_PROGRESS"), "Work started.")}
        >
          Start work
        </button>
        <input
          placeholder="Resolution summary (optional)"
          value={resolveNote}
          onChange={(e) => setResolveNote(e.target.value)}
        />
        <button
          className="button primary"
          disabled={!canResolve}
          onClick={() =>
            void run(() => resolveComplaint(complaint.id, resolveNote || undefined), "Complaint resolved.").then(
              () => setResolveNote(""),
            )
          }
        >
          Mark resolved
        </button>
        <button
          className="button secondary"
          disabled={busy || !canEscalate}
          onClick={() => {
            if (
              !window.confirm(
                "Escalate this complaint? The SLA engine moves it to the next role in the escalation chain.",
              )
            ) {
              return;
            }
            void run(
              async () => {
                const result = await escalateComplaint(complaint.id);
                if (!result.escalated) {
                  throw new Error(result.reason || "The SLA engine did not escalate this complaint.");
                }
              },
              "Complaint escalated.",
            );
          }}
        >
          Escalate
        </button>
      </div>
    </section>
  );
}

/** Comment composer — staff may mark a note as internal (hidden from students). */
function CommentForm({
  busy,
  isStaff,
  onSubmit,
}: {
  busy: boolean;
  isStaff: boolean;
  onSubmit: (body: string, isInternal: boolean) => void;
}): ReactNode {
  const [body, setBody] = useState("");
  const [internal, setInternal] = useState(false);

  return (
    <form
      className="comment-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (!body.trim()) return;
        onSubmit(body.trim(), internal);
        setBody("");
        setInternal(false);
      }}
    >
      <textarea
        placeholder="Write a comment…"
        value={body}
        onChange={(e) => setBody(e.target.value)}
        required
      />
      <div className="action-row">
        {isStaff ? (
          <label className="checkbox">
            <input
              type="checkbox"
              checked={internal}
              onChange={(e) => setInternal(e.target.checked)}
            />
            Internal note (not visible to the reporter)
          </label>
        ) : undefined}
        <button className="button primary" disabled={busy}>
          Post comment
        </button>
      </div>
    </form>
  );
}

/** Simple file picker that forwards the selected file to the upload API. */
function AttachmentUploader({
  busy,
  onSubmit,
}: {
  busy: boolean;
  onSubmit: (file: File) => void;
}): ReactNode {
  const [file, setFile] = useState<File | null>(null);

  return (
    <form
      className="comment-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (!file) return;
        onSubmit(file);
        setFile(null);
      }}
    >
      {/* The real file input stays in the DOM (visually hidden, still focusable and
          keyboard operable); the label below is the visible "Choose file" control. */}
      <input
        className="cd-file-input"
        id="cd-attachment-file"
        type="file"
        onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        accept=".jpg,.jpeg,.png,.gif,.webp,.pdf,.txt,.csv"
      />
      <div className="cd-picker">
        <svg
          className="cd-picker-icon"
          width="20"
          height="20"
          viewBox="0 0 20 20"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M13.5 8.2V15a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6.6a2 2 0 0 1 2-2h4.4" />
          <path d="M12.2 2.6h5.2v5.2" />
          <path d="M17.4 2.6 9.6 10.4" />
        </svg>
        <label className="cd-picker-btn" htmlFor="cd-attachment-file">
          Choose file
        </label>
        {file ? (
          <span className="cd-picked">
            <span className="cd-picked-name">{file.name}</span>
            <span className="cd-picked-size">{Math.max(1, Math.round(file.size / 1024))} KB</span>
            <button
              type="button"
              className="button small cd-picker-clear"
              onClick={(event) => {
                event.preventDefault();
                setFile(null);
              }}
            >
              Remove
            </button>
          </span>
        ) : (
          <span className="cd-picker-hint">No file selected</span>
        )}
      </div>
      <p className="muted">Allowed: images, PDF, TXT, CSV — up to 10 MB.</p>
      <div className="action-row">
        <button className="button secondary" disabled={busy || !file}>
          {busy ? "Uploading…" : "Upload attachment"}
        </button>
      </div>
    </form>
  );
}

