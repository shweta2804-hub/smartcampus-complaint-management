// Authentication API client (Phase 3 foundation).
//
// Uses only the browser `fetch` API — no extra dependencies. Access/refresh
// tokens are kept in localStorage; a 401 triggers one transparent refresh
// attempt before the request is retried, mirroring the backend's rotation
// contract (POST /api/v1/auth/refresh burns the presented refresh token and
// returns a fresh pair).

export interface Role {
  code: string;
  name: string;
}

export interface Department {
  id: string;
  name: string;
  code: string;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  roll_no: string | null;
  phone: string | null;
  role: Role;
  department: Department | null;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

const API_BASE = "/api/v1";
const ACCESS_KEY = "smartcampus.access_token";
const REFRESH_KEY = "smartcampus.refresh_token";

/** Error carrying the HTTP status and the API's safe `detail` message. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
  }
}

export function getAccessToken(): string | null {
  return localStorage.getItem(ACCESS_KEY);
}

export function getRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_KEY);
}

export function storeTokens(tokens: TokenPair): void {
  localStorage.setItem(ACCESS_KEY, tokens.access_token);
  localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
}

export function clearTokens(): void {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

async function parseError(response: Response): Promise<ApiError> {
  let detail = `Request failed (HTTP ${response.status})`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") {
      detail = body.detail;
    } else if (Array.isArray(body.detail)) {
      // Pydantic validation errors — surface the first human-readable message.
      const first = body.detail[0] as { msg?: string } | undefined;
      if (first?.msg) detail = first.msg;
    }
  } catch {
    // Body was not JSON — keep the generic message.
  }
  return new ApiError(response.status, detail);
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  accessToken: string | null = getAccessToken(),
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as T;
}

/** Runs a request; on 401 attempts one refresh + retry (session renewal). */
export async function requestWithAutoRefresh<T>(path: string, init: RequestInit = {}): Promise<T> {
  try {
    return await request<T>(path, init);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      const refreshed = await refreshTokens();
      if (refreshed) return request<T>(path, init);
    }
    throw error;
  }
}

export async function register(input: {
  full_name: string;
  email: string;
  password: string;
}): Promise<User> {
  return request<User>("/auth/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function login(email: string, password: string): Promise<TokenPair> {
  const tokens = await request<TokenPair>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  storeTokens(tokens);
  return tokens;
}

export async function fetchCurrentUser(): Promise<User> {
  return requestWithAutoRefresh<User>("/auth/me");
}

export async function refreshTokens(): Promise<TokenPair | null> {
  const refreshToken = getRefreshToken();
  if (!refreshToken) return null;
  try {
    const tokens = await request<TokenPair>(
      "/auth/refresh",
      { method: "POST", body: JSON.stringify({ refresh_token: refreshToken }) },
      null, // never send the (rejected) access token
    );
    storeTokens(tokens);
    return tokens;
  } catch {
    clearTokens();
    return null;
  }
}

/** Revokes all sessions for the signed-in user, then always drops local tokens. */
export async function logout(): Promise<void> {
  try {
    await requestWithAutoRefresh<{ detail: string }>("/auth/logout", {
      method: "POST",
      body: "{}",
    });
  } finally {
    clearTokens();
  }
}

// --- Phase 4: reference-data (management) endpoints --------------------------

export interface RoleRef {
  code: string;
  name: string;
}

export interface DepartmentRecord {
  id: string;
  name: string;
  code: string;
  description: string | null;
  is_active: boolean;
  head_user_id: string | null;
  head_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface CategoryRecord {
  id: string;
  code: string;
  name: string;
  description: string | null;
  is_active: boolean;
  default_department: { id: string; name: string; code: string };
  created_at: string;
  updated_at: string;
}

export function listRoles(): Promise<RoleRef[]> {
  return requestWithAutoRefresh<RoleRef[]>("/roles");
}

export function listDepartments(): Promise<DepartmentRecord[]> {
  return requestWithAutoRefresh<DepartmentRecord[]>("/departments");
}

export function listCategories(): Promise<CategoryRecord[]> {
  return requestWithAutoRefresh<CategoryRecord[]>("/categories");
}

export function listDepartmentUsers(departmentId: string): Promise<User[]> {
  return requestWithAutoRefresh<User[]>(`/departments/${departmentId}/users`);
}