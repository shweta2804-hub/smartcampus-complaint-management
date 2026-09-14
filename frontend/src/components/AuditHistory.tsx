// Audit trail page (Phase 15) — renders the role-scoped GET /audit page
// (newest first). Filters are optional and map 1:1 to the backend query
// parameters; the backend still enforces visibility per role.

import { useCallback, useEffect, useState } from "react";

import { fetchAudit, type AuditEntry, type AuditPage } from "../api/audit";
import { Alert, EmptyState, Loading, formatDateTime } from "./ui";

function entityTitle(entry: AuditEntry): string {
  const values = entry.new_values ?? entry.old_values;
  const title = values?.title ?? values?.name;
  return typeof title === "string" ? title : "";
}

export function AuditHistory(): React.ReactNode {
  const [page, setPage] = useState<AuditPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [action, setAction] = useState("");
  const [entityType, setEntityType] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback((actionFilter: string, typeFilter: string) => {
    setLoading(true);
    fetchAudit({
      action: actionFilter || undefined,
      entity_type: typeFilter || undefined,
      limit: 50,
    })
      .then((data) => {
        setPage(data);
        setError(null);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load("", "");
  }, [load]);

  const filtersActive = action !== "" || entityType !== "";

  return (
    <section>
      <h2>Audit Trail</h2>
      <p className="muted">
        Append-only history scoped to your role: students see their own complaints,
        staff their department, admins everything.
      </p>

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
        <input
          className="input"
          placeholder="Action (e.g. COMPLAINT.CREATE)"
          value={action}
          onChange={(event) => setAction(event.target.value)}
        />
        <input
          className="input"
          placeholder="Entity type (e.g. complaint)"
          value={entityType}
          onChange={(event) => setEntityType(event.target.value)}
        />
        <button className="button small" onClick={() => load(action, entityType)}>
          Apply
        </button>
        {filtersActive ? (
          <button
            className="button small ghost"
            onClick={() => {
              setAction("");
              setEntityType("");
              load("", "");
            }}
          >
            Reset
          </button>
        ) : undefined}
      </div>

      {error ? <Alert kind="error">{error}</Alert> : undefined}
      {loading ? <Loading label="Loading audit trail…" /> : undefined}
      {!loading && !error && page && page.items.length === 0 ? (
        <EmptyState
          title="No audit entries"
          hint={filtersActive ? "No entries match the current filters." : "Actions will appear here as they happen."}
        />
      ) : undefined}

      {!loading && !error && page && page.items.length > 0 ? (
        <>
          <p className="muted">
            Showing {page.items.length} of {page.total} entries
          </p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>When</th>
                  <th>Actor</th>
                  <th>Action</th>
                  <th>Entity</th>
                  <th>Ref</th>
                  <th>Title</th>
                </tr>
              </thead>
              <tbody>
                {page.items.map((entry) => (
                  <tr key={entry.id}>
                    <td>{formatDateTime(entry.created_at)}</td>
                    <td>{entry.actor_name ?? "system"}</td>
                    <td className="mono">{entry.action}</td>
                    <td>{entry.entity_type}</td>
                    <td className="mono">{entry.entity_id.slice(0, 8)}</td>
                    <td className="cell-title">{entityTitle(entry)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : undefined}
    </section>
  );
}
