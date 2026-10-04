// Small supporting pages for the demo: Profile (real logged-in user data),
// Notifications (live inbox backed by GET /api/v1/notifications) and
// Help/Support (static explanation of the SmartCampus workflow shown live
// elsewhere in the app). No mock data anywhere.

import { useEffect, useState, type ReactNode } from "react";

import {
  listNotifications,
  markNotificationRead,
  type NotificationItem,
} from "../api/notifications";
import { useAuth } from "../auth/AuthContext";
import { Alert, EmptyState, Loading, formatDate, formatDateTime } from "./ui";

export function ProfilePage(): ReactNode {
  const { user } = useAuth();
  if (!user) return <EmptyState title="Not signed in" />;

  const rows: Array<[string, string]> = [
    ["Full name", user.full_name],
    ["Email", user.email],
    ["Roll number", user.roll_no ?? "—"],
    ["Phone", user.phone ?? "—"],
    ["Role", user.role.name],
    ["Department", user.department?.name ?? "—"],
    ["Account status", user.is_active ? "Active" : "Inactive"],
    ["Member since", formatDate(user.created_at)],
    ["Last login", formatDateTime(user.last_login_at)],
  ];

  return (
    <section className="page">
      <div className="page-head">
        <div>
          <h1>Profile</h1>
          <p className="muted">Your SmartCampus account details.</p>
        </div>
      </div>
      <div className="card">
        <div className="profile-grid">
          {rows.map(([label, value]) => (
            <div key={label} className="profile-row">
              <span className="muted">{label}</span>
              <strong>{value}</strong>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

/** Human-readable label for a backend notification type (no invented values). */
function notificationTypeLabel(type: string): string {
  return type.replace(/_/g, " ").toLowerCase();
}

/**
 * Notification center (Phase 13 backend): the caller's own inbox, newest first.
 * Every row comes from the API — the empty state is shown only when the API
 * genuinely returns zero rows.
 */
export function NotificationsPage({
  onOpenComplaint,
}: {
  onOpenComplaint?: (complaintId: string) => void;
} = {}): ReactNode {
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [total, setTotal] = useState(0);
  const [unread, setUnread] = useState(0);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    setActionError(null);
    listNotifications({ unreadOnly, limit: 50 })
      .then((page) => {
        if (cancelled) return;
        setItems(page.items);
        setTotal(page.total);
        setUnread(page.unread);
        setState("ready");
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Failed to load notifications.");
        setState("error");
      });
    return () => {
      cancelled = true;
    };
  }, [unreadOnly]);

  function applyRead(ids: string[]): void {
    const marked = new Set(ids);
    setItems((current) =>
      unreadOnly
        ? current.filter((row) => !marked.has(row.id))
        : current.map((row) => (marked.has(row.id) ? { ...row, is_read: true } : row)),
    );
    setUnread((current) => Math.max(0, current - ids.length));
    if (unreadOnly) setTotal((current) => Math.max(0, current - ids.length));
  }

  async function markRead(notification: NotificationItem): Promise<void> {
    if (notification.is_read) return;
    setBusy(true);
    setActionError(null);
    try {
      const updated = await markNotificationRead(notification.id);
      applyRead([updated.id]);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "Failed to mark as read.");
    } finally {
      setBusy(false);
    }
  }

  async function markAllRead(): Promise<void> {
    const pending = items.filter((row) => !row.is_read);
    if (pending.length === 0) return;
    setBusy(true);
    setActionError(null);
    try {
      const updated = await Promise.all(pending.map((row) => markNotificationRead(row.id)));
      applyRead(updated.map((row) => row.id));
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "Failed to mark as read.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="page">
      <div className="page-head">
        <div>
          <h1>Notifications</h1>
          <p className="muted">In-app updates about the complaints you submitted.</p>
        </div>
      </div>
      <div className="card">
        <div className="notif-head">
          <p className="notif-count">
            {state === "ready"
              ? `${total} notification${total === 1 ? "" : "s"} · ${unread} unread`
              : state === "error"
                ? "Notifications unavailable"
                : "Loading notifications…"}
          </p>
          <div className="notif-actions">
            <button type="button" className="link" onClick={() => setUnreadOnly(!unreadOnly)}>
              {unreadOnly ? "Show all" : "Show unread only"}
            </button>
            {unread > 0 ? (
              <button
                type="button"
                className="link"
                disabled={busy}
                onClick={() => void markAllRead()}
              >
                Mark all as read
              </button>
            ) : undefined}
          </div>
        </div>

        {actionError ? <Alert kind="error">{actionError}</Alert> : undefined}

        {state === "loading" ? (
          <Loading label="Loading notifications…" />
        ) : state === "error" ? (
          <Alert kind="error">{error}</Alert>
        ) : items.length === 0 ? (
          <EmptyState
            title={unreadOnly ? "No unread notifications" : "No notifications yet"}
            hint={
              unreadOnly
                ? 'Everything is read — choose "Show all" to review earlier updates.'
                : "The backend notification service writes an in-app message when a complaint is submitted, assigned, updated or resolved."
            }
          />
        ) : (
          <ul className="notif-list">
            {items.map((item) => {
              const complaintId = item.complaint_id;
              return (
                <li key={item.id} className={`notif-item${item.is_read ? "" : " unread"}`}>
                  <div className="notif-main">
                    <span className="notif-type">{notificationTypeLabel(item.type)}</span>
                    <strong className="notif-title">{item.title}</strong>
                    <p className="notif-body">{item.body}</p>
                    <span className="notif-meta">
                      {formatDateTime(item.created_at)} · {item.channel.toLowerCase()} ·{" "}
                      {item.is_read ? "Read" : "Unread"}
                    </span>
                  </div>
                  <div className="notif-actions">
                    {item.is_read ? undefined : <span className="notif-pill">New</span>}
                    {complaintId && onOpenComplaint ? (
                      <button
                        type="button"
                        className="link"
                        onClick={() => onOpenComplaint(complaintId)}
                      >
                        View complaint
                      </button>
                    ) : undefined}
                    {item.is_read ? undefined : (
                      <button
                        type="button"
                        className="link"
                        disabled={busy}
                        onClick={() => void markRead(item)}
                      >
                        Mark as read
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}

/** The demo workflow, in the exact order the backend engines run. */
const FLOW: Array<[string, string]> = [
  ["1. Student submits complaint", "Title, description, location and optional attachment via Submit Complaint."],
  ["2. Smart Classification", "Rule-based keyword matching predicts the category with a confidence score."],
  ["3. Priority Engine", "Severity + urgency keywords + category risk + scale map to LOW…CRITICAL."],
  ["4. Duplicate Detection", "Token-Jaccard similarity (threshold 0.55) flags likely duplicates — never blocks."],
  ["5. Department Routing", "The category's configured default department is chosen (no invented departments)."],
  ["6. Workload-based Staff Assignment", "The least-busy active staff member of that department is selected; ties break on user id."],
  ["7. Status Tracking", "Every transition is appended to the complaint timeline with who and when."],
  ["8. Resolution", "Staff resolve the complaint; the reporter sees the outcome on their dashboard."],
];

export function HelpPage(): ReactNode {
  return (
    <section className="page">
      <div className="page-head">
        <div>
          <h1>Help / Support</h1>
          <p className="muted">How a complaint travels through SmartCampus.</p>
        </div>
      </div>
      <div className="card">
        <ol className="flow-list">
          {FLOW.map(([title, detail]) => (
            <li key={title}>
              <strong>{title}</strong>
              <p className="muted">{detail}</p>
            </li>
          ))}
        </ol>
        <p className="muted small">
          For anything urgent (fire, electric shock, flooding) mark the severity
          as CRITICAL — the priority engine adds the highest urgency weight.
        </p>
      </div>
    </section>
  );
}
