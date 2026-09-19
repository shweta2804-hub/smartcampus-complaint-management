// Complaint details: full information, smart-engine results, workflow timeline,
// comments and attachments. Staff see assignment/status actions (RBAC-aware).

import { useCallback, useEffect, useState, type ReactNode } from "react";

import {
  addComment,
  assignComplaint,
  downloadAttachment,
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

  if (state === "loading") return <Loading label="Loading complaint…" />;
  if (state === "error" || !complaint) return <Alert kind="error">{error}</Alert>;

  return (
    <>
      <div className="page-head">
        <div>
          <button className="link-back" onClick={onBack}>
            ← Back to list
          </button>
          <h1>
            <span className="mono">{complaint.ticket_number}</span> — {complaint.title}
          </h1>
          <p className="muted">
            Submitted by {complaint.reporter.full_name} on {formatDateTime(complaint.created_at)}
          </p>
        </div>
        <div className="badge-stack">
          {statusBadge(complaint.status)}
          {priorityBadge(complaint.priority)}
          {complaint.is_duplicate ? <span className="badge st-escalated">DUPLICATE</span> : undefined}
          {sla ? (
            <span className={`badge ${slaStateBadgeClass(sla.state as SlaState)}`}>
              SLA {sla.state.replace("_", " ").toLowerCase()}
            </span>
          ) : undefined}
        </div>
      </div>

      {actionError ? <Alert kind="error">{actionError}</Alert> : undefined}
      {actionInfo ? <Alert kind="success">{actionInfo}</Alert> : undefined}

      <div className="detail-grid">
        <section className="card">
          <h2>Complaint information</h2>
          <dl className="info-list">
            <div>
              <dt>Complaint ID</dt>
              <dd className="mono">{complaint.id}</dd>
            </div>
            <div>
              <dt>Description</dt>
              <dd>{complaint.description}</dd>
            </div>
            <div>
              <dt>Category</dt>
              <dd>{complaint.category?.name ?? "Not yet classified"}</dd>
            </div>
            <div>
              <dt>Issue / Location</dt>
              <dd>
                {complaint.issue ?? "—"}
                {complaint.location ? ` · ${complaint.location}` : ""}
              </dd>
            </div>
            <div>
              <dt>Department</dt>
              <dd>{complaint.department.name}</dd>
            </div>
            <div>
              <dt>Assigned staff</dt>
              <dd>{complaint.assigned_to?.full_name ?? "Unassigned"}</dd>
            </div>
            <div>
              <dt>Affected users</dt>
              <dd>{complaint.affected_users_count}</dd>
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
            {sla ? (
              <div>
                <dt>SLA</dt>
                <dd>
                  {sla.sla_due_at ? formatDateTime(sla.sla_due_at) : "No SLA rule"}
                  {sla.escalated_count > 0 ? (
                    <span className="badge st-escalated">escalated ×{sla.escalated_count}</span>
                  ) : undefined}
                </dd>
              </div>
            ) : undefined}
          </dl>
        </section>

        <section className="card">
          <h2>Smart processing results</h2>
          <p className="muted">Computed automatically by the SmartCampus engine on submission.</p>
          <dl className="info-list">
            <div>
              <dt>Classification</dt>
              <dd>{complaint.category?.name ?? "—"} (rule-based keywords)</dd>
            </div>
            <div>
              <dt>Priority</dt>
              <dd>
                {priorityBadge(complaint.priority)}
                {complaint.priority_score !== null ? (
                  <span className="muted"> · score {complaint.priority_score}</span>
                ) : undefined}
              </dd>
            </div>
            <div>
              <dt>Duplicate detection</dt>
              <dd>
                {complaint.is_duplicate
                  ? `Duplicate of ticket ${complaint.master_incident_id?.slice(0, 8) ?? "—"}`
                  : "No duplicate found"}
              </dd>
            </div>
            <div>
              <dt>Department routing</dt>
              <dd>{complaint.department.name}</dd>
            </div>
            <div>
              <dt>Workload assignment</dt>
              <dd>{complaint.assigned_to?.full_name ?? "Pending assignment"}</dd>
            </div>
          </dl>
        </section>
      </div>

      <div className="detail-grid">
        <section className="card">
          <h2>Workflow timeline</h2>
          {history.length === 0 ? (
            <p className="muted">No status changes recorded yet.</p>
          ) : (
            <ol className="timeline">
              {history.map((entry) => (
                <li key={entry.id}>
                  <span className="timeline-dot" />
                  <div>
                    <strong>
                      {entry.from_status ? `${entry.from_status} → ` : ""}
                      {entry.to_status.replace("_", " ")}
                    </strong>
                    <div className="muted">
                      {formatDateTime(entry.created_at)}
                      {entry.changed_by_name ? ` · by ${entry.changed_by_name}` : ""}
                    </div>
                    {entry.comment ? <div className="muted">“{entry.comment}”</div> : undefined}
                  </div>
                </li>
              ))}
            </ol>
          )}
        </section>

        <section className="card">
          <h2>Comments</h2>
          {comments.length === 0 ? (
            <p className="muted">No comments yet.</p>
          ) : (
            <ul className="comment-list">
              {comments.map((note) => (
                <li key={note.id} className={note.is_internal ? "comment internal" : "comment"}>
                  <div className="comment-head">
                    <strong>{note.author.full_name}</strong>
                    {note.is_internal ? <span className="badge pr-low">internal</span> : undefined}
                    <span className="muted">{formatDateTime(note.created_at)}</span>
                  </div>
                  <p>{note.body}</p>
                </li>
              ))}
            </ul>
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

      <StaffActions complaint={complaint} run={run} />

      <section className="card">
        <h2>Attachments</h2>
        {complaint.attachments.length === 0 ? (
          <p className="muted">No files attached to this complaint.</p>
        ) : (
          <ul className="attachment-list">
            {complaint.attachments.map((file) => (
              <li key={file.id}>
                <span>{file.file_name}</span>
                <span className="muted">
                  {Math.max(1, Math.round(file.file_size_bytes / 1024))} KB · {file.content_type}
                </span>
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
    </>
  );
}

/** Staff-only workflow actions: assignment (auto/manual) and status changes. */
function StaffActions({
  complaint,
  run,
}: {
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

  return (
    <section className="card">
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
      <div className="action-row">
        <input
          type="file"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          accept=".jpg,.jpeg,.png,.gif,.webp,.pdf,.txt,.csv"
        />
        <button className="button secondary" disabled={busy || !file}>
          Upload attachment
        </button>
      </div>
      <p className="muted">Allowed: images, PDF, TXT, CSV — up to 10 MB.</p>
    </form>
  );
}

