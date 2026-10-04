// Complaints and staff-workload API client (Frontend Demo Upgrade).
//
// Mirrors the backend contracts exactly (schemas/complaints.py,
// schemas/assignments.py, api/v1/{complaints,staff}.py). All calls reuse the
// Phase 3 token handling in `api/auth.ts` (bearer header + auto refresh).
// Smart Engine results (category, priority, duplicate, assignment) arrive
// embedded in the complaint create/detail responses — the UI never needs the
// /smart/* preview endpoints. No mock data — every value shown in the UI
// comes from these endpoints.

import {
  ApiError,
  requestWithAutoRefresh,
} from "./auth";

// --- shared reference shapes (slim embedded refs from the backend) -----------

export interface Ref {
  id: string;
  code: string;
  name: string;
}

export interface UserRef {
  id: string;
  full_name: string;
  email: string;
}

// --- enums (values match app/models/enums.py) -------------------------------

export type ComplaintStatus =
  | "SUBMITTED"
  | "CLASSIFIED"
  | "ASSIGNED"
  | "IN_PROGRESS"
  | "ESCALATED"
  | "RESOLVED"
  | "REJECTED"
  | "CLOSED";

export type Priority = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export type Severity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

/** Statuses that mean the complaint still needs attention. */

// --- complaint read/write models ---------------------------------------------

export interface Attachment {
  id: string;
  complaint_id: string;
  uploaded_by: string;
  file_name: string;
  content_type: string;
  storage_provider: string;
  object_key: string;
  file_size_bytes: number;
  sha256_hash: string;
  created_at: string;
}

export interface Complaint {
  id: string;
  ticket_number: string;
  title: string;
  description: string;
  category: Ref | null;
  issue: string | null;
  location: string | null;
  reporter: UserRef;
  department: Ref;
  assigned_to: UserRef | null;
  priority: Priority;
  priority_score: number | string | null;
  severity: Severity;
  affected_users_count: number;
  status: ComplaintStatus;
  is_duplicate: boolean;
  master_incident_id: string | null;
  sla_due_at: string | null;
  first_response_at: string | null;
  resolved_at: string | null;
  feedback_rating: number | null;
  attachments: Attachment[];
  created_at: string;
  updated_at: string;
}

export interface ComplaintListResponse {
  items: Complaint[];
  total: number;
  page: number;
  limit: number;
  pages: number;
}

export interface CreateComplaintInput {
  title: string;
  description: string;
  location?: string;
  department_id?: string;
  category_id?: string;
  priority?: Priority;
  severity?: Severity;
  affected_users_count?: number;
}

export interface Comment {
  id: string;
  complaint_id: string;
  author: UserRef;
  body: string;
  is_internal: boolean;
  created_at: string;
}

export interface StatusHistoryEntry {
  id: string;
  complaint_id: string;
  from_status: ComplaintStatus | null;
  to_status: ComplaintStatus;
  changed_by: string | null;
  changed_by_name: string | null;
  comment: string | null;
  created_at: string;
}

// --- staff workload (api/v1/staff.py) -----------------------------------------

export interface StaffWorkloadRow {
  user_id: string;
  full_name: string;
  email: string;
  department_id: string | null;
  open_count: number;
}

export interface StaffWorkloadResponse {
  items: StaffWorkloadRow[];
  total: number;
}

// --- query helpers -------------------------------------------------------------

/** Backend page-size ceiling for complaint lists (`limit` is `le=100`). */
export const MAX_COMPLAINT_PAGE_LIMIT = 100;

export interface ComplaintFilters {
  status?: ComplaintStatus;
  priority?: Priority;
  category_id?: string;
  department_id?: string;
  reported_by?: string;
  assignee_id?: string;
  page?: number;
  limit?: number;
}

function toQuery(filters: ComplaintFilters): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}

// --- endpoints ------------------------------------------------------------------

export function listComplaints(filters: ComplaintFilters = {}): Promise<ComplaintListResponse> {
  // Never exceed the backend's page-size ceiling (it answers HTTP 422 for
  // limit > 100, which previously broke the list screens).
  const limit =
    filters.limit === undefined
      ? undefined
      : Math.min(filters.limit, MAX_COMPLAINT_PAGE_LIMIT);
  return requestWithAutoRefresh(`/complaints${toQuery({ ...filters, limit })}`);
}

export function getComplaint(id: string): Promise<Complaint> {
  return requestWithAutoRefresh(`/complaints/${id}`);
}

export function createComplaint(input: CreateComplaintInput): Promise<Complaint> {
  return requestWithAutoRefresh("/complaints", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function listComments(complaintId: string): Promise<Comment[]> {
  return requestWithAutoRefresh(`/complaints/${complaintId}/comments`);
}

export function addComment(
  complaintId: string,
  body: string,
  isInternal = false,
): Promise<Comment> {
  return requestWithAutoRefresh(`/complaints/${complaintId}/comments`, {
    method: "POST",
    body: JSON.stringify({ body, is_internal: isInternal }),
  });
}

export function listStatusHistory(complaintId: string): Promise<StatusHistoryEntry[]> {
  return requestWithAutoRefresh(`/complaints/${complaintId}/status-history`);
}

export function updateStatus(
  complaintId: string,
  status: ComplaintStatus,
  comment?: string,
): Promise<Complaint> {
  return requestWithAutoRefresh(`/complaints/${complaintId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ status, comment: comment || null }),
  });
}

export function resolveComplaint(complaintId: string, comment?: string): Promise<Complaint> {
  return requestWithAutoRefresh(`/complaints/${complaintId}/resolve`, {
    method: "POST",
    body: JSON.stringify({ comment: comment || null }),
  });
}

/** Manual escalation for the management roles — `POST /complaints/{id}/escalate`.
 *  No request body. The SLA engine decides whether the ticket actually moves
 *  (it refuses terminal states and tickets already escalated), so callers must
 *  inspect `escalated` / `reason` in the response. */
export interface EscalationResult {
  complaint_id: string;
  escalated: boolean;
  reason: string;
  target_role_code: string | null;
  target_user_id: string | null;
}

export function escalateComplaint(complaintId: string): Promise<EscalationResult> {
  return requestWithAutoRefresh(`/complaints/${complaintId}/escalate`, {
    method: "POST",
  });
}


/** Auto (empty body) or manual assignment (assignee_id set). */
export function assignComplaint(
  complaintId: string,
  assigneeId?: string,
  notes?: string,
): Promise<unknown> {
  const body: Record<string, unknown> = {};
  if (assigneeId) body.assignee_id = assigneeId;
  if (notes) body.notes = notes;
  return requestWithAutoRefresh(`/complaints/${complaintId}/assign`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function staffWorkload(departmentId?: string): Promise<StaffWorkloadResponse> {
  const query = departmentId ? `?department_id=${departmentId}` : "";
  return requestWithAutoRefresh(`/staff/workload${query}`);
}

// --- SLA evaluation (api/v1/slas.py GET /complaints/{id}/sla) ------------------

export type SlaState =
  | "NO_SLA"
  | "ON_TRACK"
  | "WARNING"
  | "BREACHED"
  | "RESOLVED_OK"
  | "RESOLVED_LATE";

/** Mirrors schemas/sla.py SlaEvaluationOut. */
export interface SlaEvaluation {
  complaint_id: string;
  state: SlaState;
  rule_name: string | null;
  sla_due_at: string | null;
  warning_at: string | null;
  escalate_at: string | null;
  resolved_at: string | null;
  escalated_count: number;
  evaluated_at: string | null;
  reason: string;
}

/** Point-in-time SLA evaluation for one complaint (view permission). */
export function getComplaintSla(complaintId: string): Promise<SlaEvaluation> {
  return requestWithAutoRefresh(`/complaints/${complaintId}/sla`);
}

const ACCESS_KEY = "smartcampus.access_token";

/** Uploads one attachment for a complaint (multipart, Phase 6 contract). */
export async function uploadAttachment(
  complaintId: string,
  file: File,
): Promise<Attachment> {
  const form = new FormData();
  form.append("file", file);
  const response = await fetch(`/api/v1/complaints/${complaintId}/attachments`, {
    method: "POST",
    headers: { Authorization: `Bearer ${localStorage.getItem(ACCESS_KEY) ?? ""}` },
    body: form,
  });
  if (!response.ok) {
    let detail = `Upload failed (HTTP ${response.status})`;
    try {
      const parsed = (await response.json()) as { detail?: unknown };
      if (typeof parsed.detail === "string") detail = parsed.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as Attachment;
}

/** Downloads an attachment through the authenticated endpoint as a blob. */
export async function downloadAttachment(attachmentId: string, fileName: string): Promise<void> {
  const response = await fetch(`/api/v1/attachments/${attachmentId}/download`, {
    headers: { Authorization: `Bearer ${localStorage.getItem(ACCESS_KEY) ?? ""}` },
  });
  if (!response.ok) throw new ApiError(response.status, `Download failed (HTTP ${response.status})`);
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(url);
}

