// Analytics API client (Phase 15) — mirrors schemas/analytics.py exactly.
// Read-only rollups; every number is scoped server-side to the caller's RBAC
// view, so this client adds no filtering of its own. Reuses the Phase 3
// token handling in `api/auth.ts` (bearer header + auto refresh).

import { requestWithAutoRefresh } from "./auth";

export interface PrioritySlice {
  priority: string;
  count: number;
}

export interface CategorySlice {
  category: string;
  count: number;
}

export interface DepartmentSlice {
  department: string;
  count: number;
}

export interface DailyPoint {
  /** ISO calendar day (UTC), e.g. "2026-09-14". */
  day: string;
  created: number;
  resolved: number;
}

export interface SlaHealth {
  resolved_on_time: number;
  resolved_late: number;
  open_overdue: number;
  open_within_sla: number;
}

export interface AnalyticsOverview {
  total: number;
  open: number;
  resolved: number;
  escalated: number;
  by_priority: PrioritySlice[];
  by_category: CategorySlice[];
  by_department: DepartmentSlice[];
  daily: DailyPoint[];
  avg_first_response_hours: number | null;
  avg_resolution_hours: number | null;
  sla: SlaHealth;
}

export function fetchAnalyticsOverview(days = 14): Promise<AnalyticsOverview> {
  return requestWithAutoRefresh(`/analytics/overview?days=${days}`);
}
