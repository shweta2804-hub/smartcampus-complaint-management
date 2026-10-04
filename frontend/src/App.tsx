// SmartCampus application shell (Frontend Demo Upgrade).
//
// State-based navigation (no router dependency): the auth context decides
// between the loading / login / app states, and the page key renders the
// matching screen inside the shared Layout. Role-based navigation filtering
// lives in Layout; role-based page guarding mirrors it here.

import { useState } from "react";

import { useAuth } from "./auth/AuthContext";
import { Analytics } from "./components/Analytics";
import { AuditHistory } from "./components/AuditHistory";
import { ComplaintDetails } from "./components/ComplaintDetails";
import { Dashboard } from "./components/Dashboard";
import { Layout, type PageKey } from "./components/Layout";
import { LoginPage } from "./components/LoginPage";
import { MyComplaints } from "./components/MyComplaints";
import { ReferenceDataSection } from "./components/ReferenceData";
import { HelpPage, NotificationsPage, ProfilePage } from "./components/SimplePages";
import { StaffDashboard } from "./components/StaffDashboard";
import { StudentDashboard } from "./components/StudentDashboard";
import { SubmitComplaint } from "./components/SubmitComplaint";
import { Loading } from "./components/ui";

function LoadingScreen() {
  return (
    <div className="boot-screen">
      <div className="brand">
        <div className="brand-mark">SC</div>
        <div>
          <div className="brand-name">SmartCampus</div>
          <div className="brand-sub">Complaint Management System</div>
        </div>
      </div>
      <Loading label="Checking your session…" />
    </div>
  );
}

function AppShell() {
  const [page, setPage] = useState<PageKey>("dashboard");
  const [selectedComplaintId, setSelectedComplaintId] = useState<string | null>(null);

  function navigate(next: PageKey) {
    if (next !== "complaint") setSelectedComplaintId(null);
    setPage(next);
  }

  function openComplaint(id: string) {
    setSelectedComplaintId(id);
    setPage("complaint");
  }

  let content: React.ReactNode;
  switch (page) {
    case "dashboard":
      // Phase 14: one role-aware dashboard — the component selects
      // /dashboard/student, /dashboard/staff or /dashboard/admin by role.
      content = <Dashboard onOpenComplaint={openComplaint} onNavigate={navigate} />;
      break;
    case "submit":
      content = <SubmitComplaint onNavigate={navigate} />;
      break;
    case "my-complaints":
      content = (
        <MyComplaints onOpenComplaint={(c) => openComplaint(c.id)} onNavigate={navigate} />
      );
      break;
    case "complaint":
      content = selectedComplaintId ? (
        <ComplaintDetails complaintId={selectedComplaintId} onBack={() => navigate("dashboard")} />
      ) : (
        <MyComplaints onOpenComplaint={(c) => openComplaint(c.id)} onNavigate={navigate} />
      );
      break;
    case "staff":
      content = <StaffDashboard onOpenComplaint={(c) => openComplaint(c.id)} />;
      break;
    case "analytics":
      content = <Analytics />;
      break;
    case "audit":
      content = <AuditHistory />;
      break;
    case "reference":
      content = <ReferenceDataSection />;
      break;
    case "notifications":
      content = <NotificationsPage onOpenComplaint={openComplaint} />;
      break;
    case "profile":
      content = <ProfilePage />;
      break;
    case "help":
      content = <HelpPage />;
      break;
    default:
      content = (
        <StudentDashboard onNavigate={navigate} onOpenComplaint={(c) => openComplaint(c.id)} />
      );
  }

  return (
    <Layout page={page} onNavigate={navigate}>
      {content}
    </Layout>
  );
}

export default function App() {
  const { status } = useAuth();

  if (status === "loading") return <LoadingScreen />;
  if (status === "anonymous") return <LoginPage />;
  return <AppShell />;
}
