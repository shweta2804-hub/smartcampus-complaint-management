// Dashboard API client (Phase 14) — mirrors schemas/dashboard.py and
// api/v1/dashboard.py. The backend scopes every number to the caller's RBAC
// view (student: own, staff: work queue, admin/heads: campus or department),
// so this client adds no filtering of its own.

import { requestWithAutoRefresh } from "./auth";

export interface SlaRiskItem {
  id: string;
  ticket_number: string;
  title: string;
  status: string;
  priority: string;
  sla_due_at: string | null;
  overdue: boolean;
  assigned_to_name: string | null;
}

export interface StudentDashboard {
  total: number;
  open: number;
  resolved: number;
  escalated: number;
  sla_risk: SlaRiskItem[];
}

export interface StaffDashboardData {
  total: number;
  open: number;
  resolved: number;
  escalated: number;
  sla_risk: SlaRiskItem[];
}

export interface AdminDashboard {
  total: number;
  open: number;
  resolved: number;
  escalated: number;
  unassigned_open: number;
  sla_risk: SlaRiskItem[];
  open_by_department: { department: string; open: number }[];
}

export function fetchStudentDashboard(): Promise<StudentDashboard> {
  return requestWithAutoRefresh("/dashboard/student");
}

export function fetchStaffDashboard(): Promise<StaffDashboardData> {
  return requestWithAutoRefresh("/dashboard/staff");
}

export function fetchAdminDashboard(departmentId?: string): Promise<AdminDashboard> {
  const query = departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : "";
  return requestWithAutoRefresh(`/dashboard/admin${query}`);
}
