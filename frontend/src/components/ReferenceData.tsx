// Reference-data management components (Phase 4).
//
// Role-aware: ADMIN sees management lists; DEPARTMENT_HEAD sees their own
// department's users; students/faculty/staff/PBL see reference data. Mutations
// are intentionally NOT offered -- Phase 4 ships the backend + read-only views;
// full admin CRUD forms arrive with the Phase 4/5 admin consoles.

import { useEffect, useState } from "react";
import type { ReactNode } from "react";

import * as api from "../api/auth";
import { useAuth } from "../auth/AuthContext";

export function ReferenceDataSection() {
  const { user } = useAuth();
  if (!user) return null;
  const role = user.role.code;
  return (
    <section className="card">
      <h2>Reference data</h2>
      <p className="hint-small">
        Departments and complaint categories.{" "}
        {role === "ADMIN"
          ? "Administrators manage these; this list is read-only."
          : role === "DEPARTMENT_HEAD"
            ? "Department heads see their department's members."
            : "Reference views for all authenticated users."}
      </p>
      <div className="ref-grid">
        <DepartmentsCard />
        <CategoriesCard />
        {role === "ADMIN" ? <RolesCard /> : null}
        {role === "ADMIN" || role === "DEPARTMENT_HEAD" ? <DeptUsersCard /> : null}
      </div>
    </section>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="ref-card">
      <h3>{title}</h3>
      {children}
    </div>
  );
}

function useLoad<T>(loader: () => Promise<T>, enabled: boolean = true) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    loader()
      .then((value) => {
        if (!cancelled) setData(value);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled]);
  return { data, error };
}

function DepartmentsCard() {
  const { data, error } = useLoad(() => api.listDepartments());
  if (error) {
    return (
      <Card title="Departments">
        <p className="error">{error}</p>
      </Card>
    );
  }
  if (!data) {
    return (
      <Card title="Departments">
        <p>Loading...</p>
      </Card>
    );
  }
  return (
    <Card title="Departments">
      <ul className="ref-list">
        {data.map((d) => (
          <li key={d.id}>
            <strong>{d.name}</strong> <span className="muted">{d.code}</span>
            {!d.is_active ? <span className="ref-badge">inactive</span> : null}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function CategoriesCard() {
  const { data, error } = useLoad(() => api.listCategories());
  if (error) {
    return (
      <Card title="Categories">
        <p className="error">{error}</p>
      </Card>
    );
  }
  if (!data) {
    return (
      <Card title="Categories">
        <p>Loading...</p>
      </Card>
    );
  }
  return (
    <Card title="Complaint categories">
      <ul className="ref-list">
        {data.map((c) => (
          <li key={c.id}>
            <strong>{c.name}</strong>{" "}
            <span className="muted">
              (dept: {c.default_department.name} / {c.default_department.code})
            </span>
            {!c.is_active ? <span className="ref-badge">inactive</span> : null}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function RolesCard() {
  const { data, error } = useLoad(() => api.listRoles());
  if (error) {
    return (
      <Card title="Roles">
        <p className="error">{error}</p>
      </Card>
    );
  }
  if (!data) {
    return (
      <Card title="Roles">
        <p>Loading...</p>
      </Card>
    );
  }
    return (
    <Card title="System roles">
      <ul className="ref-list">
        {data.map((r) => (
          <li key={r.code}>
            <strong>{r.name}</strong> <span className="muted">{r.code}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function DeptUsersCard() {
  const { user } = useAuth();
  const deptId = user?.department?.id;
  const { data, error } = useLoad(
    () => api.listDepartmentUsers(deptId!),
    !!deptId,
  );
  if (error) {
    return (
      <Card title="Department users">
        <p className="error">{error}</p>
      </Card>
    );
  }
  if (!data) {
    return (
      <Card title="Department users">
        <p>Loading...</p>
      </Card>
    );
  }
  return (
    <Card title="Department users">
      <ul className="ref-list">
        {data.map((u) => (
          <li key={u.id}>
            <strong>{u.full_name}</strong>{" "}
            <span className="muted">{u.email}</span>
            <span className="muted">{u.role.name}</span>
            {!u.is_active ? <span className="ref-badge">inactive</span> : null}
          </li>
        ))}
      </ul>
    </Card>
  );
}