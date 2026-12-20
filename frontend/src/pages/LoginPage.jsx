import React, { useState } from "react";
import { api } from "../api";

const DEMO_ACCOUNTS = [
  { label: "Admin", email: "admin@sail.local", password: "Admin@123" },
  { label: "Employee (Rajesh)", email: "rajesh.kumar@sail.local", password: "Employee@123" },
  { label: "Security Gate", email: "security@sail.local", password: "Security@123" },
];

export default function LoginPage({ onLogin, onOpenRequest }) {
  const [email, setEmail] = useState("admin@sail.local");
  const [password, setPassword] = useState("Admin@123");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api("/auth/login", { method: "POST", body: { email, password } });
      onLogin(res.access_token, res.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="public-wrap">
      <div className="public-card">
        <div className="public-top">
          <div>
            <h1>VMS SAIL</h1>
            <p>Visitor Management System — Staff Portal</p>
          </div>
          <button className="btn btn-outline btn-sm" onClick={onOpenRequest}>
            Visitor Form
          </button>
        </div>

        {error && <div className="alert alert-bad">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="field">
            <label>Email</label>
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </div>
          <div className="field">
            <label>Password</label>
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </div>
          <button className="btn" style={{ width: "100%", marginTop: 6 }} disabled={loading}>
            {loading ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <div style={{ marginTop: 18, borderTop: "1px solid #e6ebf1", paddingTop: 14 }}>
          <div style={{ fontSize: 12, color: "#5a6b80" }}>Quick-fill demo accounts:</div>
          <div className="demo-pills">
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.email}
                type="button"
                className="btn btn-outline btn-sm"
                onClick={() => {
                  setEmail(acc.email);
                  setPassword(acc.password);
                }}
              >
                {acc.label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
