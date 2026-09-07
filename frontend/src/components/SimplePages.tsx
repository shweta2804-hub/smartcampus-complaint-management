// Small supporting pages for the demo: Profile (real logged-in user data),
// Notifications (honest empty state — the feature ships in Phase 13) and
// Help/Support (static explanation of the SmartCampus workflow shown live
// elsewhere in the app). No mock data anywhere.

import { type ReactNode } from "react";

import { useAuth } from "../auth/AuthContext";
import { EmptyState, formatDate, formatDateTime } from "./ui";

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

export function NotificationsPage(): ReactNode {
  return (
    <section className="page">
      <div className="page-head">
        <div>
          <h1>Notifications</h1>
          <p className="muted">Updates about your complaints will appear here.</p>
        </div>
      </div>
      <div className="card">
        <EmptyState
          title="No notifications yet"
          hint="Email and in-app notifications are delivered by the Phase 13 notification service. Status changes are already visible on each complaint's timeline."
        />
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
