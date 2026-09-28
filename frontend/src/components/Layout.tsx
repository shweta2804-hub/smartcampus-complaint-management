// Shared application shell and role-aware navigation.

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
  icon: "home" | "plus" | "list" | "staff" | "chart" | "audit" | "data" | "bell" | "user" | "help";
  roles?: string[];
}

const NAV: NavItem[] = [
  { key: "dashboard", label: "Dashboard", icon: "home" },
  { key: "submit", label: "Submit complaint", icon: "plus" },
  { key: "my-complaints", label: "My complaints", icon: "list" },
  { key: "staff", label: "Staff console", icon: "staff", roles: ["STAFF", "PBL_COORDINATOR", "ADMIN"] },
  { key: "analytics", label: "Analytics", icon: "chart" },
  { key: "audit", label: "Audit trail", icon: "audit", roles: ["STAFF", "DEPARTMENT_HEAD", "PBL_COORDINATOR", "ADMIN"] },
  { key: "reference", label: "Manage data", icon: "data", roles: ["ADMIN"] },
  { key: "notifications", label: "Notifications", icon: "bell" },
  { key: "profile", label: "Profile", icon: "user" },
  { key: "help", label: "Help & support", icon: "help" },
];

function NavIcon({ name }: { name: NavItem["icon"] }): ReactNode {
  const common = { fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  const paths: Record<NavItem["icon"], ReactNode> = {
    home: <><path d="m3.5 10 8.5-7 8.5 7" /><path d="M5.5 9v10h13V9M9 19v-6h6v6" /></>,
    plus: <><path d="M12 5v14M5 12h14" /></>,
    list: <><path d="M9 6h11M9 12h11M9 18h11" /><path d="M4 6h.01M4 12h.01M4 18h.01" /></>,
    staff: <><circle cx="9" cy="8" r="3" /><path d="M3.5 20v-1.5a5.5 5.5 0 0 1 11 0V20M16 5.5a3 3 0 0 1 0 5.8M17 14a4.5 4.5 0 0 1 3.5 4.4V20" /></>,
    chart: <><path d="M4 19V5M4 19h17" /><path d="m7 15 4-4 3 2 5-6" /></>,
    audit: <><path d="M7 3.5h7l4 4V20H7z" /><path d="M14 3.5V8h4M10 12h5M10 16h5" /></>,
    data: <><ellipse cx="12" cy="5" rx="8" ry="3" /><path d="M4 5v7c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12v7c0 1.7 3.6 3 8 3s8-1.3 8-3v-7" /></>,
    bell: <><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" /></>,
    user: <><circle cx="12" cy="8" r="3.5" /><path d="M4.5 20a7.5 7.5 0 0 1 15 0" /></>,
    help: <><circle cx="12" cy="12" r="9" /><path d="M9.5 9a2.6 2.6 0 1 1 4.4 1.9c-1.1 1-1.9 1.3-1.9 2.8M12 17h.01" /></>,
  };
  return <svg className="nav-icon" viewBox="0 0 24 24" aria-hidden="true" {...common}>{paths[name]}</svg>;
}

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
  const workspaceItems = visible.filter((item) => !["notifications", "profile", "help"].includes(item.key));
  const accountItems = visible.filter((item) => ["notifications", "profile", "help"].includes(item.key));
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

  function renderItems(items: NavItem[]) {
    return items.map((item) => {
      const active = page === item.key || (page === "complaint" && item.key === "my-complaints");
      return (
        <button
          key={item.key}
          className={`nav-item${active ? " active" : ""}`}
          onClick={() => go(item.key)}
          aria-current={active ? "page" : undefined}
        >
          <NavIcon name={item.icon} />
          <span>{item.label}</span>
        </button>
      );
    });
  }

  return (
    <div className="shell">
      <header className="topbar">
        <button
          className="burger"
          onClick={() => setMenuOpen(!menuOpen)}
          aria-label={menuOpen ? "Close navigation" : "Open navigation"}
          aria-expanded={menuOpen}
          aria-controls="primary-navigation"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d={menuOpen ? "M6 6l12 12M18 6 6 18" : "M4 7h16M4 12h16M4 17h16"} /></svg>
        </button>
        <button className="brand" onClick={() => go("dashboard")} aria-label="SmartCampus dashboard">
          <span className="brand-mark" aria-hidden="true">SC</span>
          <span className="brand-copy">
            <span className="brand-name">SmartCampus</span>
            <span className="brand-sub">Campus support</span>
          </span>
        </button>
        <div className="topbar-user">
          <button className="topbar-profile" onClick={() => go("profile")} aria-label={`Open profile for ${user?.full_name ?? "your account"}`}>
            <span className="avatar" aria-hidden="true">{initials}</span>
            <span className="topbar-identity">
              <span className="topbar-name">{user?.full_name}</span>
              <span className="topbar-role">{user?.role.name}</span>
            </span>
          </button>
          <span className="topbar-divider" aria-hidden="true" />
          <button className="button small logout-button" onClick={() => void logout()}>Log out</button>
        </div>
      </header>

      <div className="body">
        <nav id="primary-navigation" className={`sidebar${menuOpen ? " open" : ""}`} aria-label="Primary navigation">
          <div className="nav-group">
            <p className="nav-section">Workspace</p>
            {renderItems(workspaceItems)}
          </div>
          {accountItems.length > 0 ? (
            <div className="nav-group nav-account-group">
              <p className="nav-section">Account</p>
              {renderItems(accountItems)}
            </div>
          ) : undefined}
        </nav>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
