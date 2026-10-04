// Submit Complaint — the main demo screen. Creates the complaint via
// POST /complaints (smart engine runs server-side), optionally uploads an
// attachment, then displays the REAL backend results: category, priority,
// department, duplicate detection and assignment status.

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";

import * as api from "../api/complaints";
import type { Complaint, Priority, Severity } from "../api/complaints";
import { listDepartments, listCategories } from "../api/auth";
import type { CategoryRecord, DepartmentRecord } from "../api/auth";
import { Alert, priorityBadge, statusBadge } from "./ui";
import type { PageKey } from "./Layout";

export function SubmitComplaint({ onNavigate }: { onNavigate: (page: PageKey) => void }): ReactNode {
  const [departments, setDepartments] = useState<DepartmentRecord[]>([]);
  const [categories, setCategories] = useState<CategoryRecord[]>([]);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [location, setLocation] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [priority, setPriority] = useState<Priority | "">("");
  const [severity, setSeverity] = useState<Severity | "">("");
  const [affected, setAffected] = useState("1");
  const [file, setFile] = useState<File | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<Complaint | null>(null);

  useEffect(() => {
    // Reference data for the optional selects (real API, no mock values).
    void listDepartments().then(setDepartments).catch(() => setDepartments([]));
    void listCategories().then(setCategories).catch(() => setCategories([]));
  }, []);

  /** Clears the chosen attachment (state + the native input value). */
  function clearFile(): void {
    setFile(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (title.trim().length < 8) {
      setError("Title must be at least 8 characters.");
      return;
    }
    if (description.trim().length < 20) {
      setError("Description must be at least 20 characters.");
      return;
    }
    if (!location.trim()) {
      setError("Location is required - tell us where the problem is.");
      return;
    }
    setBusy(true);
    setCreated(null);
    try {
      // Empty optional fields are omitted — the smart engines then classify,
      // prioritise, route and assign server-side (gap-filler design).
      const complaint = await api.createComplaint({
        title: title.trim(),
        description: description.trim(),
        location: location.trim() || undefined,
        category_id: categoryId || undefined,
        department_id: departmentId || undefined,
        priority: priority || undefined,
        severity: severity || undefined,
        affected_users_count: Number(affected) > 1 ? Number(affected) : undefined,
      });
      if (file) {
        setUploading(true);
        try {
          await api.uploadAttachment(complaint.id, file);
        } finally {
          setUploading(false);
        }
      }
      // Re-fetch so the panel shows the final engine results + attachments.
      setCreated(await api.getComplaint(complaint.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Submission failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Submit a Complaint</h1>
          <p className="muted">
            Describe the problem — SmartCampus classifies the category, routes it to the right
            department and assesses the priority automatically.
          </p>
        </div>
      </div>

      {created ? (
        <div className="submit-success">
          <Alert kind="success">
            Complaint submitted — ticket <strong className="mono">{created.ticket_number}</strong>{" "}
            was created and processed by the SmartCampus engine.
          </Alert>
          <SmartResultPanel complaint={created} onNavigate={onNavigate} />
        </div>
      ) : undefined}

      <form className="card submit-form" onSubmit={handleSubmit}>
        <div className="submit-form-head">
          <h2>What is the problem?</h2>
          <span className="hint-small">
            <span className="req">*</span> Required
          </span>
        </div>
        {error ? <Alert kind="error">{error}</Alert> : undefined}

        <label className="field">
          <span className="field-label">Title <span className="req">*</span></span>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Wi-Fi is not working in Hostel Block C"
            maxLength={200}
            required
          />
          <span className="hint-small">Minimum 8 characters — a short summary of the problem.</span>
        </label>

        <label className="field">
          <span className="field-label">Description <span className="req">*</span></span>
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Describe the problem, when it started and where exactly it occurs..."
            rows={5}
            maxLength={4000}
            required
          />
          <span className="hint-small">
            Minimum 20 characters — details help the classifier and the priority engine.
          </span>
        </label>

        <div className="form-grid">
          <label className="field">
            <span className="field-label">Location <span className="req">*</span></span>
            <input
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="e.g. Hostel Block C, Room 204"
              maxLength={120}
              required
            />
          </label>

          <label className="field">
            <span className="field-label">Affected users</span>
            <input
              type="number"
              min={1}
              max={100000}
              value={affected}
              onChange={(e) => setAffected(e.target.value)}
            />
            <span className="hint-small">10+ adds scale points to the priority score.</span>
          </label>
        </div>

        <details className="advanced">
          <summary className="hint-small">Advanced - all optional</summary>
          <p className="hint-small">
            Leave these blank and the SmartCampus engine will classify the category, route to the
            right department and score the priority automatically.
          </p>
          <div className="form-grid" style={{ marginTop: "0.9rem" }}>
            <label className="field">
              <span className="field-label">Category</span>{" "}
              <span className="hint-small">(auto-classified if blank)</span>
              <select className="field-select" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
                <option value="">Let the system classify</option>
                {categories.map((category) => (
                  <option key={category.id} value={category.id}>
                    {category.name}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span className="field-label">Department</span>{" "}
              <span className="hint-small">(auto-routed if blank)</span>
              <select className="field-select" value={departmentId} onChange={(e) => setDepartmentId(e.target.value)}>
                <option value="">Let the system route</option>
                {departments.map((department) => (
                  <option key={department.id} value={department.id}>
                    {department.name}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span className="field-label">Priority</span>{" "}
              <span className="hint-small">(auto-scored if blank)</span>
              <select className="field-select" value={priority} onChange={(e) => setPriority(e.target.value as "" | Priority)}>
                <option value="">Let the engine decide</option>
                <option value="LOW">LOW</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="HIGH">HIGH</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </label>

            <label className="field">
              <span className="field-label">Severity</span>{" "}
              <span className="hint-small">(optional)</span>
              <select className="field-select" value={severity} onChange={(e) => setSeverity(e.target.value as "" | Severity)}>
                <option value="">MEDIUM (default)</option>
                <option value="LOW">LOW</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="HIGH">HIGH</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </label>
          </div>
        </details>

        <div className="field">
          <span className="field-label">
            Attachment{" "}
            <span className="optional">(optional — jpg, png, pdf, txt, csv · max 10 MB)</span>
          </span>
          <div className="file-field">
            <input
              ref={fileInputRef}
              type="file"
              aria-label="Attachment file"
              accept=".jpg,.jpeg,.png,.gif,.webp,.pdf,.txt,.csv"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
            {file ? (
              <div className="file-picked">
                <span className="file-name">{file.name}</span>
                <span className="muted">{Math.max(1, Math.round(file.size / 1024))} KB</span>
                <button type="button" className="link" onClick={clearFile}>
                  Remove
                </button>
              </div>
            ) : (
              <span className="hint-small">No file selected — attachments are optional.</span>
            )}
          </div>
        </div>

        <div className="submit-bar">
          <p className="hint-small">
            On submit the engine classifies the category, scores the priority, checks for duplicates
            and routes the ticket to the right department.
          </p>
          <button className="button submit-btn" type="submit" disabled={busy} aria-busy={busy}>
            {busy ? (
              <>
                <span className="spinner" aria-hidden="true" />
                {uploading ? "Uploading attachment…" : "Submitting…"}
              </>
            ) : (
              "Submit Complaint"
            )}
          </button>
        </div>
      </form>
    </>
  );
}

/** The demo centrepiece: every smart-engine outcome for the new complaint. */
function SmartResultPanel({
  complaint,
  onNavigate,
}: {
  complaint: Complaint;
  onNavigate: (page: PageKey) => void;
}): ReactNode {
  const steps: Array<[string, ReactNode]> = [
    [
      "Category",
      complaint.category
        ? `${complaint.category.name} (${complaint.category.code})`
        : "Not classified",
    ],
    [
      "Priority",
      <span key="p">
        {priorityBadge(complaint.priority)}
        {complaint.priority_score !== null ? ` score ${complaint.priority_score}` : ""}
      </span>,
    ],
    ["Department", complaint.department?.name ?? "—"],
    [
      "Duplicate detection",
      complaint.is_duplicate ? <span className="badge duplicate">DUPLICATE</span> : "No duplicate found",
    ],
    ["Assigned staff", complaint.assigned_to?.full_name ?? "Pending assignment"],
    ["Status", statusBadge(complaint.status)],
  ];
  return (
    <section className="card smart-result">
      <h2>Smart processing results</h2>
      <p className="muted">
        Ticket <strong className="mono">{complaint.ticket_number}</strong> — computed by the
        backend engines during submission.
      </p>
      <dl className="result-grid">
        {steps.map(([label, value]) => (
          <div className="result-row" key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <div className="form-actions">
        <button className="button secondary" onClick={() => onNavigate("my-complaints")}>
          View in My Complaints
        </button>
        <button type="button" className="link" onClick={() => onNavigate("submit")}>
          Submit another
        </button>
      </div>
    </section>
  );
}
