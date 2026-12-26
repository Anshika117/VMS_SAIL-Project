import React, { useState } from "react";
import { api } from "../api";

const DEMO_ACCOUNTS = [
  { label: "Admin", email: "admin@sail.local", password: "Admin@123" },
  { label: "Employee (Rajesh)", email: "rajesh.kumar@sail.local", password: "Employee@123" },
  { label: "Security Gate", email: "security@sail.local", password: "Security@123" },
];

export default function LoginPage({ onLogin, onOpenRequest }) {
  const [mode, setMode] = useState("staff"); // 'staff' | 'visitor_login' | 'visitor_register'
  const [identifier, setIdentifier] = useState("admin@sail.local");
  const [password, setPassword] = useState("Admin@123");
  const [reg, setReg] = useState({
    full_name: "",
    phone: "",
    email: "",
    organization: "",
    id_proof_type: "",
    id_proof_last4: "",
    password: "",
  });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const switchMode = (next) => {
    setMode(next);
    setError("");
    if (next === "visitor_login") {
      setIdentifier("");
      setPassword("");
    } else if (next === "staff") {
      setIdentifier("admin@sail.local");
      setPassword("Admin@123");
    }
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api("/auth/login", {
        method: "POST",
        body: { identifier, password },
      });
      onLogin(res.access_token, res.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api("/auth/register-visitor", {
        method: "POST",
        body: {
          ...reg,
          organization: reg.organization || null,
          id_proof_type: reg.id_proof_type || null,
          id_proof_last4: reg.id_proof_last4 || null,
        },
      });
      onLogin(res.access_token, res.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="public-wrap">
      <div className={`public-card ${mode === "visitor_register" ? "wide" : ""}`}>
        <div className="public-top">
          <div>
            <h1>VMS SAIL</h1>
            <p>Visitor Management System</p>
          </div>
          <button className="btn btn-outline btn-sm" onClick={onOpenRequest}>
            Quick Form
          </button>
        </div>

        <div className="tabs" style={{ marginBottom: 16 }}>
          <button
            type="button"
            className={`tab-btn ${mode === "staff" ? "active" : ""}`}
            onClick={() => switchMode("staff")}
          >
            Staff Login
          </button>
          <button
            type="button"
            className={`tab-btn ${mode === "visitor_login" ? "active" : ""}`}
            onClick={() => switchMode("visitor_login")}
          >
            Visitor Login
          </button>
          <button
            type="button"
            className={`tab-btn ${mode === "visitor_register" ? "active" : ""}`}
            onClick={() => switchMode("visitor_register")}
          >
            Visitor Register
          </button>
        </div>

        {error && <div className="alert alert-bad">{error}</div>}

        {mode !== "visitor_register" ? (
          <form onSubmit={handleLogin}>
            <div className="field">
              <label>{mode === "visitor_login" ? "Email or Phone Number" : "Email"}</label>
              <input
                type={mode === "visitor_login" ? "text" : "email"}
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder={mode === "visitor_login" ? "you@example.com or 9876543210" : "name@sail.local"}
                required
              />
            </div>
            <div className="field">
              <label>Password</label>
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </div>
            <button className="btn" style={{ width: "100%", marginTop: 6 }} disabled={loading}>
              {loading ? "Signing in..." : "Sign in"}
            </button>
          </form>
        ) : (
          <form onSubmit={handleRegister}>
            <div className="alert alert-info" style={{ fontSize: 12.5 }}>
              Email/SMS OTP verification is not configured in local mode. Accounts link securely to a new visitor profile.
            </div>
            <div className="form-grid">
              <div className="field">
                <label>Full Name *</label>
                <input value={reg.full_name} onChange={(e) => setReg({ ...reg, full_name: e.target.value })} required />
              </div>
              <div className="field">
                <label>Phone Number *</label>
                <input value={reg.phone} onChange={(e) => setReg({ ...reg, phone: e.target.value })} placeholder="9876543210" required />
              </div>
              <div className="field">
                <label>Email *</label>
                <input type="email" value={reg.email} onChange={(e) => setReg({ ...reg, email: e.target.value })} required />
              </div>
              <div className="field">
                <label>Password *</label>
                <input type="password" minLength={6} value={reg.password} onChange={(e) => setReg({ ...reg, password: e.target.value })} required />
              </div>
              <div className="field">
                <label>Organization</label>
                <input value={reg.organization} onChange={(e) => setReg({ ...reg, organization: e.target.value })} />
              </div>
              <div className="field">
                <label>ID Proof Type (Optional)</label>
                <select value={reg.id_proof_type} onChange={(e) => setReg({ ...reg, id_proof_type: e.target.value })}>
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
                <input maxLength={8} value={reg.id_proof_last4} onChange={(e) => setReg({ ...reg, id_proof_last4: e.target.value })} placeholder="e.g. 4821" />
              </div>
            </div>
            <button className="btn" style={{ width: "100%", marginTop: 6 }} disabled={loading}>
              {loading ? "Creating account..." : "Create Visitor Account"}
            </button>
          </form>
        )}

        {mode === "staff" && (
          <div style={{ marginTop: 18, borderTop: "1px solid #e6ebf1", paddingTop: 14 }}>
            <div style={{ fontSize: 12, color: "#5a6b80" }}>Quick-fill demo accounts:</div>
            <div className="demo-pills">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  className="btn btn-outline btn-sm"
                  onClick={() => {
                    setIdentifier(acc.email);
                    setPassword(acc.password);
                  }}
                >
                  {acc.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
