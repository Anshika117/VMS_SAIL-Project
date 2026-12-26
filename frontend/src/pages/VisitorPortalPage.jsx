import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import QrModal from "../components/QrModal";

const todayIso = () => new Date().toISOString().slice(0, 10);

const badgeClass = (status) => {
  if (["approved", "checked_out"].includes(status)) return "badge-ok";
  if (["pending", "scheduled"].includes(status)) return "badge-warn";
  if (["checked_in"].includes(status)) return "badge-info";
  return "badge-bad";
};

export default function VisitorPortalPage({ user, mode = "visits", onNavigate, onChange }) {
  const [visits, setVisits] = useState([]);
  const [hosts, setHosts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState(null);
  const [activeQr, setActiveQr] = useState(null);
  const [activeVisit, setActiveVisit] = useState(null);
  const [loadingQrId, setLoadingQrId] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const [form, setForm] = useState({
    employee_id: "",
    purpose: "",
    visit_date: todayIso(),
    expected_time: "11:00",
  });

  const loadVisits = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api("/visitor/visits");
      setVisits(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (mode === "visits") {
      loadVisits();
    } else {
      api("/public/hosts")
        .then((list) => {
          setHosts(list);
          setForm((prev) => ({
            ...prev,
            employee_id: prev.employee_id || (list[0] ? String(list[0].id) : ""),
          }));
        })
        .catch((err) => setError(err.message));
    }
  }, [mode, loadVisits]);

  const handleOpenQr = async (visit) => {
    setError("");
    setLoadingQrId(visit.id);
    try {
      const qr = await api(`/visitor/visits/${visit.id}/qr`);
      setActiveVisit(visit);
      setActiveQr(qr);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingQrId(null);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setMsg(null);
    setError("");
    setSubmitting(true);
    try {
      const created = await api("/visitor/visits", {
        method: "POST",
        body: {
          employee_id: Number(form.employee_id),
          purpose: form.purpose,
          visit_date: form.visit_date,
          expected_time: form.expected_time || null,
        },
      });
      setMsg({
        type: "ok",
        text: `Visit request #${created.id} submitted to ${created.employee_name}. Status is pending approval.`,
      });
      setForm((prev) => ({ ...prev, purpose: "" }));
      if (onChange) onChange();
    } catch (err) {
      setMsg({ type: "bad", text: err.message });
    } finally {
      setSubmitting(false);
    }
  };

  if (mode === "request") {
    return (
      <div>
        <div className="page-header">
          <div>
            <h2>Request a Visit</h2>
            <p>
              Linked to your account: <strong>{user.full_name}</strong> ({user.visitor_phone || user.email})
            </p>
          </div>
          <button className="btn btn-outline btn-sm" onClick={() => onNavigate("visitor_visits")}>
            Back to My Visits
          </button>
        </div>

        <div className="card" style={{ maxWidth: 680 }}>
          {error && <div className="alert alert-bad">{error}</div>}
          {msg && <div className={`alert alert-${msg.type}`}>{msg.text}</div>}
          <form onSubmit={handleSubmit}>
            <div className="form-grid">
              <div className="field">
                <label>Host Employee *</label>
                <select
                  value={form.employee_id}
                  onChange={(e) => setForm({ ...form, employee_id: e.target.value })}
                  required
                >
                  {hosts.map((h) => (
                    <option key={h.id} value={h.id}>
                      {h.name} — {h.department_code} ({h.current_availability.replace("_", " ")})
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Visit Date *</label>
                <input
                  type="date"
                  min={todayIso()}
                  value={form.visit_date}
                  onChange={(e) => setForm({ ...form, visit_date: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Expected Time</label>
                <input
                  type="time"
                  value={form.expected_time}
                  onChange={(e) => setForm({ ...form, expected_time: e.target.value })}
                />
              </div>
            </div>
            <div className="field">
              <label>Purpose of Visit *</label>
              <textarea
                rows={3}
                value={form.purpose}
                onChange={(e) => setForm({ ...form, purpose: e.target.value })}
                placeholder="Brief reason for your visit"
                required
              />
            </div>
            <button className="btn" disabled={submitting}>
              {submitting ? "Submitting..." : "Submit Visit Request"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>My Visits & QR Passes</h2>
          <p>Track approval status and open your QR pass once your host approves a visit.</p>
        </div>
        <div className="actions">
          <button className="btn btn-sm" onClick={() => onNavigate("visitor_request")}>
            + New Request
          </button>
          <button className="btn btn-outline btn-sm" onClick={loadVisits}>
            Refresh
          </button>
        </div>
      </div>

      {error && <div className="alert alert-bad">{error}</div>}
      {loading && <div className="card" style={{ color: "#5a6b80" }}>Loading your visits...</div>}

      {!loading && visits.length === 0 && (
        <div className="card" style={{ textAlign: "center", padding: 28 }}>
          <p style={{ color: "#5a6b80", marginTop: 0 }}>You have not submitted any visit requests yet.</p>
          <button className="btn" onClick={() => onNavigate("visitor_request")}>
            Submit Your First Visit Request
          </button>
        </div>
      )}

      {!loading &&
        visits.map((v) => {
          const isPassActive =
            v.approval_status === "approved" &&
            !["cancelled", "checked_out", "expired"].includes(v.visit_status) &&
            v.qr_pass_id &&
            !v.qr_revoked_at;

          return (
            <div className="card" key={v.id}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
                <div>
                  <h3 style={{ margin: "0 0 4px" }}>
                    Visit #{v.id} — {v.employee_name} ({v.department_code})
                  </h3>
                  <div style={{ fontSize: 13.5, color: "#3b4c60" }}>
                    {v.department_name}
                    {v.department_location ? ` · ${v.department_location}` : ""}
                  </div>
                  <div style={{ fontSize: 13.5, color: "#5a6b80", marginTop: 4 }}>
                    <strong>Date:</strong> {v.visit_date} {v.expected_time ? `at ${v.expected_time}` : ""} ·{" "}
                    <strong>Purpose:</strong> {v.purpose}
                  </div>
                </div>
                <div className="actions">
                  <span className={`badge ${badgeClass(v.approval_status)}`}>{v.approval_status}</span>
                  <span className={`badge ${badgeClass(v.visit_status)}`}>
                    {v.visit_status.replace("_", " ")}
                  </span>
                </div>
              </div>

              {v.approval_status === "pending" && (
                <div className="alert alert-info" style={{ marginTop: 12, marginBottom: 0 }}>
                  Pending approval — {v.employee_name} has been notified. Your QR pass will appear here once approved.
                </div>
              )}

              {v.approval_status === "rejected" && (
                <div className="alert alert-bad" style={{ marginTop: 12, marginBottom: 0 }}>
                  <strong>Request rejected.</strong>
                  {v.decision_note ? ` Reason: ${v.decision_note}` : " No decision note provided."}
                </div>
              )}

              {v.approval_status === "cancelled" && (
                <div className="alert alert-bad" style={{ marginTop: 12, marginBottom: 0 }}>
                  <strong>Visit cancelled.</strong>
                  {v.decision_note ? ` Note: ${v.decision_note}` : ""} Any previous QR pass has been revoked.
                </div>
              )}

              {v.approval_status === "approved" && (
                <div style={{ marginTop: 12, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
                  <div style={{ fontSize: 13, color: "#3b4c60" }}>
                    {v.qr_revoked_at ? (
                      <span style={{ color: "#9e1f2d" }}>QR pass has been revoked.</span>
                    ) : v.visit_status === "checked_out" ? (
                      <span style={{ color: "#176c3a" }}>Visit completed. Thank you for visiting SAIL!</span>
                    ) : v.qr_expires_at ? (
                      <>
                        QR pass valid until: <strong>{v.qr_expires_at}</strong> (UTC)
                      </>
                    ) : (
                      "QR pass pending generation."
                    )}
                  </div>
                  {isPassActive && (
                    <button
                      className="btn btn-success btn-sm"
                      disabled={loadingQrId === v.id}
                      onClick={() => handleOpenQr(v)}
                    >
                      {loadingQrId === v.id ? "Loading QR..." : "View / Download QR Pass"}
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}

      <QrModal qrPass={activeQr} visit={activeVisit} hideToken onClose={() => setActiveQr(null)} />
    </div>
  );
}
