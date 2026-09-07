// Submit Complaint — the main demo screen. Creates the complaint via
// POST /complaints (smart engine runs server-side), optionally uploads an
// attachment, then displays the REAL backend results: category, priority,
// department, duplicate detection and assignment status.

import { useEffect, useState, type FormEvent, type ReactNode } from "react";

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

  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<Complaint | null>(null);

  useEffect(() => {
    // Reference data for the optional selects (real API, no mock values).
    void listDepartments().then(setDepartments).catch(() => setDepartments([]));
    void listCategories().then(setCategories).catch(() => setCategories([]));
  }, []);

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
          <h1>Submit a complaint</h1>
          <p className="muted">
            Optional fields can be left blank — the SmartCampus engine fills them in
            automatically.
          </p>
        </div>
      </div>

      {created ? <SmartResultPanel complaint={created} onNavigate={onNavigate} /> : undefined}

      <form className="card" onSubmit={handleSubmit}>
        <h2>Complaint details</h2>
        {error ? <Alert kind="error">{error}</Alert> : undefined}

        <label className="field">
          Title
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Wi-Fi is not working in Hostel Block C"
            maxLength={200}
            required
          />
        </label>

        <label className="field">
          Description
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Describe the problem, when it started and where exactly it occurs…"
            rows={5}
            maxLength={4000}
            required
          />
          <span className="hint">Minimum 20 characters — details help the classifier.</span>
        </label>

        <div className="form-grid">
          <label className="field">
            Category <span className="hint-small">(optional — auto-classified if blank)</span>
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
            Department <span className="hint-small">(optional — auto-routed)</span>
            <select className="field-select" value={departmentId} onChange={(e) => setDepartmentId(e.target.value)}>
              <option value="">Let the system route</option>
              {departments.map((department) => (
                <option key={department.id} value={department.id}>
                  {department.name}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="form-grid">
          <label className="field">
            Location
            <input
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="e.g. Hostel Block C, Room 204"
              maxLength={120}
            />
          </label>

          <label className="field">
            Affected users
            <input
              type="number"
              min={1}
              max={100000}
              value={affected}
              onChange={(e) => setAffected(e.target.value)}
            />
            <span className="hint">10+ adds scale points to the priority score.</span>
          </label>

          <label className="field">
            Priority <span className="hint-small">(optional — auto-scored)</span>
            <select className="field-select" value={priority} onChange={(e) => setPriority(e.target.value as "" | Priority)}>
              <option value="">Let the engine decide</option>
              <option value="LOW">LOW</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="HIGH">HIGH</option>
              <option value="CRITICAL">CRITICAL</option>
            </select>
          </label>

          <label className="field">
            Severity <span className="hint-small">(optional)</span>
            <select className="field-select" value={severity} onChange={(e) => setSeverity(e.target.value as "" | Severity)}>
              <option value="">MEDIUM (default)</option>
              <option value="LOW">LOW</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="HIGH">HIGH</option>
              <option value="CRITICAL">CRITICAL</option>
            </select>
          </label>
        </div>

        <label className="field">
          Attachment <span className="hint-small">(optional — jpg/png/pdf/txt/csv, max 10 MB)</span>
          <input type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>

        <div className="form-actions">
          <button className="button" type="submit" disabled={busy}>
            {busy ? (uploading ? "Uploading attachment…" : "Submitting…") : "Submit complaint"}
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
