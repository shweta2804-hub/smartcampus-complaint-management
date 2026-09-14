// Audit-trail read client (Phase 15) — mirrors schemas/audit.py and
// api/v1/audit.py. Visibility is enforced server-side (admin: all rows,
// staff: department complaints + own actions, students: own rows), so the UI
// simply renders whatever the scoped endpoint returns.

import { requestWithAutoRefresh } from "./auth";

export interface AuditEntry {
  id: number;
  action: string;
  entity_type: string;
  entity_id: string;
  actor_name: string | null;
  old_values: Record<string, unknown> | null;
  new_values: Record<string, unknown> | null;
  ip_address: string | null;
  user_agent: string | null;
  created_at: string;
}

export interface AuditPage {
  items: AuditEntry[];
  total: number;
  limit: number;
  offset: number;
}

export interface AuditFilters {
  entity_type?: string;
  entity_id?: string;
  action?: string;
  limit?: number;
  offset?: number;
}

function toQuery(filters: AuditFilters): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}

export function fetchAudit(filters: AuditFilters = {}): Promise<AuditPage> {
  return requestWithAutoRefresh(`/audit${toQuery(filters)}`);
}
