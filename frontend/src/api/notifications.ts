// Notification inbox API client (Phase 13 endpoints).
//
// Read-only inbox: the backend scopes every query to the authenticated user, so
// this client never sends a user id. Uses the shared authenticated request
// helper, which transparently renews an expired access token once.

import { requestWithAutoRefresh } from "./auth";

export interface NotificationItem {
  id: string;
  type: string;
  title: string;
  body: string;
  complaint_id: string | null;
  channel: string;
  is_read: boolean;
  created_at: string;
}

export interface NotificationListResponse {
  items: NotificationItem[];
  total: number;
  unread: number;
}

export interface NotificationFilters {
  unreadOnly?: boolean;
  limit?: number;
}

function toQuery(filters: NotificationFilters): string {
  const params = new URLSearchParams();
  if (filters.unreadOnly) params.set("unread_only", "true");
  if (filters.limit !== undefined) params.set("limit", String(filters.limit));
  const query = params.toString();
  return query ? `?${query}` : "";
}

export function listNotifications(
  filters: NotificationFilters = {},
): Promise<NotificationListResponse> {
  return requestWithAutoRefresh<NotificationListResponse>(`/notifications${toQuery(filters)}`);
}

/** Marks one of the caller's notifications as read (idempotent server-side). */
export function markNotificationRead(notificationId: string): Promise<NotificationItem> {
  return requestWithAutoRefresh<NotificationItem>(`/notifications/${notificationId}/read`, {
    method: "POST",
  });
}
