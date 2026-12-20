import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import QrModal from "../components/QrModal";

const badgeClass = (status) => {
  if (["approved", "checked_out"].includes(status)) return "badge-ok";
  if (["pending", "scheduled"].includes(status)) return "badge-warn";
  if (["checked_in"].includes(status)) return "badge-info";
  return "badge-bad";
};

export default function VisitsPage({ user, onChange }) {
  const [visits, setVisits] = useState([]);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const [activeQr, setActiveQr] = useState(null);
  const [activeVisit, setActiveVisit] = useState(null);

  const load = useCallback(async () => {
    setError("");
    try {
      const q = filter ? `?approval_status=${filter}` : "";
      setVisits(await api(`/visits${q}`));
    } catch (err) {
      setError(err.message);
    }
  }, [filter]);

  useEffect(() => {
    load();
  }, [load]);

  const canManage = user.role === "admin" || user.role === "employee";

  const handleApprove = async (visit) => {
    setError("");
    try {
      const res = await api(`/visits/${visit.id}/approve`, {
        method: "POST",
        body: { decision_note: "Approved via VMS dashboard" },
      });
      setActiveVisit(res.visit);
      setActiveQr(res.qr_pass);
      await load();
      if (onChange) onChange();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleReissue = async (visit) => {
    setError("");
    try {
      const res = await api(`/visits/${visit.id}/qr/reissue`, { method: "POST" });
      setActiveVisit(visit);
      setActiveQr(res.qr_pass);
      await load();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleAction = async (visitId, action) => {
    setError("");
    try {
      await api(`/visits/${visitId}/${action}`, {
        method: "POST",
        body: { decision_note: `${action} by ${user.full_name}` },
      });
      await load();
      if (onChange) onChange();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Visits & QR Passes</h2>
          <p>
            {user.role === "employee"
              ? "Showing visits assigned to you."
              : "Showing all visit records across departments."}
          </p>
        </div>
        <button className="btn btn-outline btn-sm" onClick={load}>
          Refresh
        </button>
      </div>

      <div className="tabs">
        {["", "pending", "approved", "rejected", "cancelled"].map((s) => (
          <button
            key={s || "all"}
            className={`tab-btn ${filter === s ? "active" : ""}`}
            onClick={() => setFilter(s)}
          >
            {s || "All"}
          </button>
        ))}
      </div>

      {error && <div className="alert alert-bad">{error}</div>}

      <div className="card table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Visitor</th>
              <th>Host & Dept</th>
              <th>Date / Purpose</th>
              <th>Approval</th>
              <th>Visit Status</th>
              <th>QR Pass</th>
              {canManage && <th>Actions</th>}
            </tr>
          </thead>
          <tbody>
            {visits.length === 0 && (
              <tr>
                <td colSpan={8} style={{ textAlign: "center", color: "#5a6b80", padding: 20 }}>
                  No visits match this filter.
                </td>
              </tr>
            )}
            {visits.map((v) => (
              <tr key={v.id}>
                <td>#{v.id}</td>
                <td>
                  <strong>{v.visitor_name}</strong>
                  <div style={{ fontSize: 12, color: "#5a6b80" }}>
                    {v.visitor_phone} {v.visitor_organization ? `· ${v.visitor_organization}` : ""}
                  </div>
                </td>
                <td>
                  {v.employee_name}
                  <div style={{ fontSize: 12, color: "#5a6b80" }}>
                    {v.department_code} ({v.host_availability.replace("_", " ")})
                  </div>
                </td>
                <td>
                  {v.visit_date} {v.expected_time || ""}
                  <div style={{ fontSize: 12, color: "#5a6b80" }}>{v.purpose}</div>
                </td>
                <td>
                  <span className={`badge ${badgeClass(v.approval_status)}`}>{v.approval_status}</span>
                </td>
                <td>
                  <span className={`badge ${badgeClass(v.visit_status)}`}>{v.visit_status.replace("_", " ")}</span>
                </td>
                <td style={{ fontSize: 12 }}>
                  {v.qr_pass_id ? (
                    v.qr_revoked_at ? (
                      <span className="badge badge-bad">Revoked</span>
                    ) : (
                      <span style={{ color: "#176c3a" }}>Active until<br />{v.qr_expires_at}</span>
                    )
                  ) : (
                    <span style={{ color: "#5a6b80" }}>—</span>
                  )}
                </td>
                {canManage && (
                  <td>
                    <div className="actions">
                      {v.approval_status === "pending" && (
                        <>
                          <button className="btn btn-success btn-sm" onClick={() => handleApprove(v)}>
                            Approve & QR
                          </button>
                          <button className="btn btn-danger btn-sm" onClick={() => handleAction(v.id, "reject")}>
                            Reject
                          </button>
                        </>
                      )}
                      {v.approval_status === "approved" && v.visit_status !== "checked_out" && v.visit_status !== "cancelled" && (
                        <>
                          <button className="btn btn-outline btn-sm" onClick={() => handleReissue(v)}>
                            Reissue QR
                          </button>
                          <button className="btn btn-danger btn-sm" onClick={() => handleAction(v.id, "cancel")}>
                            Cancel
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <QrModal qrPass={activeQr} visit={activeVisit} onClose={() => setActiveQr(null)} />
    </div>
  );
}
