import React, { useEffect, useState } from "react";
import { api } from "../api";

const todayIso = () => new Date().toISOString().slice(0, 10);

export default function RequestVisitPage({ onBackToLogin, embedded = false, onSubmitted }) {
  const [hosts, setHosts] = useState([]);
  const [form, setForm] = useState({
    visitor_name: "",
    phone: "",
    email: "",
    organization: "",
    id_proof_type: "",
    id_proof_last4: "",
    employee_id: "",
    purpose: "",
    visit_date: todayIso(),
    expected_time: "11:00",
  });
  const [msg, setMsg] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    api("/public/hosts")
      .then((list) => {
        setHosts(list);
        if (list.length > 0) {
          setForm((prev) => ({ ...prev, employee_id: String(list[0].id) }));
        }
      })
      .catch(() => {});
  }, []);

  const update = (key, value) => setForm((prev) => ({ ...prev, [key]: value }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    setMsg(null);
    setSubmitting(true);
    try {
      const created = await api("/public/visits", {
        method: "POST",
        body: {
          ...form,
          employee_id: Number(form.employee_id),
          email: form.email || null,
          organization: form.organization || null,
          id_proof_type: form.id_proof_type || null,
          id_proof_last4: form.id_proof_last4 || null,
          expected_time: form.expected_time || null,
        },
      });
      setMsg({
        type: "ok",
        text: `Visit request #${created.id} submitted for ${created.employee_name}. The host has been notified.`,
      });
      setForm((prev) => ({ ...prev, visitor_name: "", phone: "", email: "", organization: "", id_proof_last4: "", purpose: "" }));
      if (onSubmitted) onSubmitted();
    } catch (err) {
      setMsg({ type: "bad", text: err.message });
    } finally {
      setSubmitting(false);
    }
  };

  const formContent = (
    <>
      {msg && <div className={`alert alert-${msg.type}`}>{msg.text}</div>}
      <form onSubmit={handleSubmit}>
        <div className="form-grid">
          <div className="field">
            <label>Visitor Full Name *</label>
            <input value={form.visitor_name} onChange={(e) => update("visitor_name", e.target.value)} required />
          </div>
          <div className="field">
            <label>Phone Number (Unique Visitor ID) *</label>
            <input value={form.phone} onChange={(e) => update("phone", e.target.value)} placeholder="e.g. 9876543210" required />
          </div>
          <div className="field">
            <label>Email</label>
            <input type="email" value={form.email} onChange={(e) => update("email", e.target.value)} />
          </div>
          <div className="field">
            <label>Organization</label>
            <input value={form.organization} onChange={(e) => update("organization", e.target.value)} />
          </div>
          <div className="field">
            <label>ID Proof Type (Optional)</label>
            <select value={form.id_proof_type} onChange={(e) => update("id_proof_type", e.target.value)}>
              <option value="">None</option>
              <option value="aadhaar_last4">Aadhaar (last 4 digits)</option>
              <option value="company_id">Company ID</option>
              <option value="driving_license">Driving License</option>
              <option value="pan">PAN</option>
              <option value="passport">Passport</option>
            </select>
          </div>
          <div className="field">
            <label>ID Last 4 Characters</label>
            <input value={form.id_proof_last4} maxLength={8} onChange={(e) => update("id_proof_last4", e.target.value)} placeholder="e.g. 4821" />
          </div>
          <div className="field">
            <label>Host Employee *</label>
            <select value={form.employee_id} onChange={(e) => update("employee_id", e.target.value)} required>
              {hosts.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name} — {h.department_code} ({h.current_availability.replace("_", " ")})
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Visit Date *</label>
            <input type="date" value={form.visit_date} onChange={(e) => update("visit_date", e.target.value)} required />
          </div>
          <div className="field">
            <label>Expected Time</label>
            <input type="time" value={form.expected_time} onChange={(e) => update("expected_time", e.target.value)} />
          </div>
        </div>
        <div className="field">
          <label>Purpose of Visit *</label>
          <textarea rows={2} value={form.purpose} onChange={(e) => update("purpose", e.target.value)} placeholder="Brief reason for visiting" required />
        </div>
        <button className="btn" disabled={submitting}>
          {submitting ? "Submitting..." : "Submit Visit Request"}
        </button>
      </form>
    </>
  );

  if (embedded) {
    return (
      <div>
        <div className="page-header">
          <div>
            <h2>Public Visitor Request Form</h2>
            <p>Submit a visit request directly (reuses existing visitor records matched by phone number).</p>
          </div>
        </div>
        <div className="card">{formContent}</div>
      </div>
    );
  }

  return (
    <div className="public-wrap">
      <div className="public-card wide">
        <div className="public-top">
          <div>
            <h1>Visitor Registration — VMS SAIL</h1>
            <p>Request an appointment with a SAIL employee</p>
          </div>
          <button className="btn btn-outline btn-sm" onClick={onBackToLogin}>
            Staff Login
          </button>
        </div>
        {formContent}
      </div>
    </div>
  );
}
