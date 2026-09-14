// App shell: blue top navigation + responsive sidebar + content area.

import { useState, type ReactNode } from "react";

import { useAuth } from "../auth/AuthContext";

export type PageKey =
  | "dashboard"
  | "submit"
  | "my-complaints"
  | "complaint"
  | "staff"
  | "analytics"
  | "audit"
  | "reference"
  | "notifications"
  | "profile"
  | "help";

interface NavItem {
  key: PageKey;
  label: string;
  /** Roles allowed to see the entry; undefined = everyone. */
  roles?: string[];
}

const NAV: NavItem[] = [
  { key: "dashboard", label: "Dashboard" },
  { key: "submit", label: "Submit Complaint" },
  { key: "my-complaints", label: "My Complaints" },
  { key: "staff", label: "Staff Console", roles: ["STAFF", "PBL_COORDINATOR", "ADMIN"] },
  { key: "analytics", label: "Analytics" },
  { key: "audit", label: "Audit Trail", roles: ["STAFF", "DEPARTMENT_HEAD", "PBL_COORDINATOR", "ADMIN"] },
  { key: "reference", label: "Manage Data", roles: ["ADMIN"] },
  { key: "notifications", label: "Notifications" },
  { key: "profile", label: "Profile" },
  { key: "help", label: "Help / Support" },
];

export function Layout({
  page,
  onNavigate,
  children,
}: {
  page: PageKey;
  onNavigate: (page: PageKey) => void;
  children: ReactNode;
}): ReactNode {
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const visible = NAV.filter((item) => !item.roles || item.roles.includes(user?.role.code ?? ""));

  const initials = (user?.full_name ?? "?")
    .split(" ")
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  function go(key: PageKey) {
    onNavigate(key);
    setMenuOpen(false);
  }

  return (
    <div className="shell">
      <header className="topbar">
        <button className="burger" onClick={() => setMenuOpen(!menuOpen)} aria-label="Menu">
          ☰
        </button>
        <div className="brand" onClick={() => go("dashboard")}>
          <div className="brand-mark">SC</div>
          <div>
            <div className="brand-name">SmartCampus</div>
            <div className="brand-sub">Complaint Management System</div>
          </div>
        </div>
        <div className="topbar-user">
          <div className="avatar">{initials}</div>
          <div>
            <div className="topbar-name">{user?.full_name}</div>
            <div className="topbar-role">{user?.role.name}</div>
          </div>
          <button className="button small ghost" onClick={() => void logout()}>
            Logout
          </button>
        </div>
      </header>

      <div className="body">
        <nav className={`sidebar${menuOpen ? " open" : ""}`}>
          {visible.map((item) => (
            <button
              key={item.key}
              className={`nav-item${page === item.key || (page === "complaint" && item.key === "my-complaints") ? " active" : ""}`}
              onClick={() => go(item.key)}
            >
              {item.label}
            </button>
          ))}
        </nav>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
