// App shell — modern college portal: navy header, navy sidebar, compact nav.

import { useEffect, useState, type ReactNode } from "react";

import { listNotifications } from "../api/notifications";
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
  icon: ReactNode;
  roles?: string[];
}

const NAV: NavItem[] = [
  { key: "dashboard", label: "Dashboard", icon: <HomeIcon /> },
  // My Complaints / Submit Complaint are reporter features (STUDENT, FACULTY).
  // Hidden from STAFF, DEPARTMENT_HEAD and ADMIN by design.
  { key: "my-complaints", label: "My Complaints", icon: <ClipboardIcon />, roles: ["STUDENT", "FACULTY"] },
  { key: "submit", label: "Submit Complaint", icon: <FileIcon />, roles: ["STUDENT", "FACULTY"] },
  { key: "notifications", label: "Notifications", icon: <BellIcon /> },
  { key: "staff", label: "Staff Console", icon: <ClipboardListIcon />, roles: ["STAFF", "DEPARTMENT_HEAD", "PBL_COORDINATOR", "ADMIN"] },
  // Analytics is a management/oversight feature — DEPARTMENT_HEAD and ADMIN only.
  { key: "analytics", label: "Analytics", icon: <ChartIcon />, roles: ["DEPARTMENT_HEAD", "ADMIN"] },
  // Audit Trail is an oversight/accountability feature — DEPARTMENT_HEAD and ADMIN only.
  { key: "audit", label: "Audit Trail", icon: <ClockIcon />, roles: ["DEPARTMENT_HEAD", "ADMIN"] },
  { key: "reference", label: "Manage Data", icon: <SettingsIcon />, roles: ["ADMIN"] },
  { key: "profile", label: "Profile", icon: <UserIcon /> },
  { key: "help", label: "Help / Support", icon: <HelpIcon /> },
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
  const [unreadCount, setUnreadCount] = useState(0);
  const visible = NAV.filter((item) => !item.roles || item.roles.includes(user?.role.code ?? ""));
  // Support sits at the bottom of the sidebar, separated from main navigation.
  const mainItems = visible.filter((item) => item.key !== "help");
  const supportItems = visible.filter((item) => item.key === "help");

  const navButton = (item: NavItem): ReactNode => (
    <button
      key={item.key}
      className={`nav-item${page === item.key || (page === "complaint" && item.key === "my-complaints") ? " active" : ""}`}
      onClick={() => go(item.key)}
    >
      {item.icon}
      <span>{item.label}</span>
    </button>
  );

  // Real unread count for the header bell (server-computed, never guessed).
  // Re-fetched whenever the page changes so the inbox stays in sync after
  // notifications are read.
  useEffect(() => {
    let cancelled = false;
    listNotifications({ limit: 1 })
      .then((page) => {
        if (!cancelled) setUnreadCount(page.unread);
      })
      .catch(() => {
        if (!cancelled) setUnreadCount(0);
      });
    return () => {
      cancelled = true;
    };
  }, [page]);

  // Mobile drawer: Escape closes it — reuses the existing menuOpen state.
  useEffect(() => {
    if (!menuOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [menuOpen]);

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
        <div className="topbar-left">
          <button className="burger" onClick={() => setMenuOpen(!menuOpen)} aria-label="Menu">
            <MenuIcon />
          </button>
          <button type="button" className="brand" onClick={() => go("dashboard")}>
            <span className="brand-mark">SC</span>
            <span className="brand-copy">
              <span className="brand-name">SmartCampus</span>
              <span className="brand-sub">Complaint Management System</span>
            </span>
          </button>
        </div>
        <div className="topbar-actions">
          <button
            className="icon-btn"
            aria-label={
              unreadCount > 0 ? `Notifications (${unreadCount} unread)` : "Notifications"
            }
            onClick={() => go("notifications")}
          >
            <BellIcon />
            {unreadCount > 0 ? <span className="dot" /> : undefined}
          </button>
          <div className="topbar-user">
            <div className="avatar">{initials}</div>
            <div className="who">
              <strong>{user?.full_name}</strong>
              <span>{user?.role.name}</span>
            </div>
          </div>
          <button className="button small ghost" onClick={() => void logout()}>
            Logout
          </button>
        </div>
      </header>

      <div className="body">
        <div
          className={`sidebar-overlay${menuOpen ? " open" : ""}`}
          onClick={() => setMenuOpen(false)}
          aria-hidden="true"
        />
        <nav className={`sidebar${menuOpen ? " open" : ""}`}>
          <div className="nav-section">Main</div>
          {mainItems.map(navButton)}
          <div className="nav-footer">{supportItems.map(navButton)}</div>
        </nav>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}

function MenuIcon(): ReactNode {
  return (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M3 5h14M3 10h14M3 15h14" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

function HomeIcon(): ReactNode {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M3 10.5 10 3.5l7 7V17a1 1 0 0 1-1 1h-4.5v-5h-3v5H4a1 1 0 0 1-1-1v-6.5Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function FileIcon(): ReactNode {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M5 2.5h6l4 4V17.5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-14a1 1 0 0 1 1-1Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <path d="M11 2.5V7h4" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
    </svg>
  );
}

function ClipboardIcon(): ReactNode {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="4" y="4" width="12" height="13" rx="1.5" stroke="currentColor" strokeWidth="1.6" />
      <path d="M7 4V2.8h6V4M7.5 9.5h5M7.5 12.8h5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

function ClipboardListIcon(): ReactNode {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="4" y="3.5" width="12" height="13.5" rx="1.5" stroke="currentColor" strokeWidth="1.6" />
      <path d="M7 3.5V2.5h6v1M7 8.5l1.2 1.2L10.5 7M7 12.5h6" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function BellIcon(): ReactNode {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M10 2.8a4.5 4.5 0 0 1 4.5 4.5c0 3 .9 3.9 1.5 4.7H4c.6-.8 1.5-1.7 1.5-4.7A4.5 4.5 0 0 1 10 2.8Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <path d="M8.3 15a1.8 1.8 0 0 0 3.4 0" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

function ChartIcon(): ReactNode {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M3.5 16.5v-13M3.5 16.5h13" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      <path d="M7 13.5v-4M10.5 13.5V7M14 13.5V9.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

function ClockIcon(): ReactNode {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="10" cy="10" r="6.5" stroke="currentColor" strokeWidth="1.6" />
      <path d="M10 6.8V10l2.2 1.4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

function SettingsIcon(): ReactNode {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="10" cy="10" r="2.4" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M10 2.8v2M10 15.2v2M2.8 10h2M15.2 10h2M5 5l1.4 1.4M13.6 13.6 15 15M15 5l-1.4 1.4M6.4 13.6 5 15"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

function UserIcon(): ReactNode {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="10" cy="7" r="3" stroke="currentColor" strokeWidth="1.6" />
      <path d="M4.5 17a5.5 5.5 0 0 1 11 0" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

function HelpIcon(): ReactNode {
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="10" cy="10" r="6.8" stroke="currentColor" strokeWidth="1.6" />
      <path d="M7.8 8.2A2.2 2.2 0 0 1 10 6.5c1.2 0 2.2.9 2.2 2 0 1.4-1.5 1.6-2.1 2.7" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      <circle cx="10.1" cy="13.5" r="1" fill="currentColor" />
    </svg>
  );
}
