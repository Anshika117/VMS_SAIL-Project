import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function AuditPage() {
  const [events, setEvents] = useState([]);
  const [error, setError] = useState("");

  const load = () => {
    setError("");
    api("/scan-events")
      .then(setEvents)
      .catch((err) => setError(err.message));
  };

  useEffect(load, []);

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Scan Events Audit Trail</h2>
          <p>Every QR entry/exit attempt (including unknown/forged tokens with <code>qr_pass_id = NULL</code>).</p>
        </div>
        <button className="btn btn-outline btn-sm" onClick={load}>
          Refresh
        </button>
      </div>

      {error && <div className="alert alert-bad">{error}</div>}

      <div className="card table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Time (UTC)</th>
              <th>Gate</th>
              <th>Type</th>
              <th>Result</th>
              <th>Visitor / Visit</th>
              <th>Reason</th>
              <th>Scanned By</th>
            </tr>
          </thead>
          <tbody>
            {events.length === 0 && (
              <tr>
                <td colSpan={8} style={{ textAlign: "center", color: "#5a6b80", padding: 20 }}>
                  No scan events recorded yet.
                </td>
              </tr>
            )}
            {events.map((e) => (
              <tr key={e.id}>
                <td>#{e.id}</td>
                <td style={{ fontSize: 12 }}>{e.scanned_at}</td>
                <td>{e.gate_name || "—"}</td>
                <td style={{ textTransform: "capitalize" }}>{e.event_type}</td>
                <td>
                  <span className={`badge ${e.result === "allowed" ? "badge-ok" : "badge-bad"}`}>
                    {e.result}
                  </span>
                </td>
                <td>
                  {e.visit_id ? (
                    <>
                      <strong>{e.visitor_name}</strong>
                      <div style={{ fontSize: 12, color: "#5a6b80" }}>Visit #{e.visit_id} · Host: {e.employee_name}</div>
                    </>
                  ) : (
                    <span style={{ color: "#9e1f2d", fontSize: 12 }}>Unknown pass (NULL)</span>
                  )}
                </td>
                <td>{e.reason || "—"}</td>
                <td>{e.scanned_by_name}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
