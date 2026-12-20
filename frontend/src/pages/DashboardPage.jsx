import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function DashboardPage({ user, onNavigate }) {
  const [stats, setStats] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/dashboard")
      .then(setStats)
      .catch((err) => setError(err.message));
  }, []);

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Welcome, {user.full_name}</h2>
          <p>
            Role: <strong>{user.role}</strong>
            {user.employee_code ? ` · ${user.employee_code} · Availability: ${user.current_availability.replace("_", " ")}` : ""}
          </p>
        </div>
        <div className="actions">
          <button className="btn" onClick={() => onNavigate("visits")}>
            View Visits
          </button>
          {(user.role === "security" || user.role === "admin") && (
            <button className="btn btn-outline" onClick={() => onNavigate("scanner")}>
              Open Gate Scanner
            </button>
          )}
        </div>
      </div>

      {error && <div className="alert alert-bad">{error}</div>}

      {stats && (
        <div className="stats-grid">
          <div className="stat-card">
            <div className="label">Total Visits</div>
            <div className="value">{stats.total_visits}</div>
          </div>
          <div className="stat-card">
            <div className="label">Pending Approval</div>
            <div className="value">{stats.pending_visits}</div>
          </div>
          <div className="stat-card">
            <div className="label">Approved Visits</div>
            <div className="value">{stats.approved_visits}</div>
          </div>
          <div className="stat-card">
            <div className="label">Checked In Now</div>
            <div className="value">{stats.checked_in_now}</div>
          </div>
          <div className="stat-card">
            <div className="label">Total Visitors</div>
            <div className="value">{stats.total_visitors}</div>
          </div>
          <div className="stat-card">
            <div className="label">Scan Events (Denied)</div>
            <div className="value">
              {stats.total_scans} <span style={{ fontSize: 15, color: "#9e1f2d" }}>({stats.denied_scans})</span>
            </div>
          </div>
        </div>
      )}

      <div className="card">
        <h3>End-to-End VMS Workflow (9 Normalized Tables)</h3>
        <div className="grid-2" style={{ fontSize: 13.5, color: "#3b4c60" }}>
          <div>
            <strong>1. Request:</strong> A visitor fills the public form → creates/reuses <code>visitors</code> row (unique phone) → inserts <code>visits</code> row + <code>notifications</code> alert for the host.
          </div>
          <div>
            <strong>2. Availability:</strong> Host updates status in <code>employees.current_availability</code> and appends an immutable record to <code>availability_logs</code>.
          </div>
          <div>
            <strong>3. Approve & QR Pass:</strong> Host or Admin approves the visit → generates a random token, stores only its SHA-256 <code>token_hash</code> in <code>qr_passes</code>, and notifies Security.
          </div>
          <div>
            <strong>4. Gate Entry/Exit Audit:</strong> Security scans the token at the gate → validates hash, expiry, revocation, and state → logs every allowed or denied attempt in <code>scan_events</code>.
          </div>
        </div>
      </div>
    </div>
  );
}
