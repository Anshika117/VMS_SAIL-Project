import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function NotificationsPage({ onChange }) {
  const [items, setItems] = useState([]);
  const [error, setError] = useState("");

  const load = () => {
    setError("");
    api("/notifications")
      .then(setItems)
      .catch((err) => setError(err.message));
  };

  useEffect(load, []);

  const markRead = async (id) => {
    await api(`/notifications/${id}/read`, { method: "POST" });
    load();
    if (onChange) onChange();
  };

  const markAll = async () => {
    await api("/notifications/read-all", { method: "POST" });
    load();
    if (onChange) onChange();
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Notifications</h2>
          <p>Visit requests, approvals, check-ins, and system notices.</p>
        </div>
        <button className="btn btn-outline btn-sm" onClick={markAll}>
          Mark all read
        </button>
      </div>

      {error && <div className="alert alert-bad">{error}</div>}

      <div className="card">
        {items.length === 0 && <p style={{ color: "#5a6b80", margin: 0 }}>No notifications yet.</p>}
        {items.map((n) => (
          <div
            key={n.id}
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 12,
              padding: "12px 0",
              borderBottom: "1px solid #edf1f5",
              opacity: n.is_read ? 0.65 : 1,
            }}
          >
            <div>
              <strong>{n.title}</strong>{" "}
              {n.visit_id && <span className="badge badge-info">Visit #{n.visit_id}</span>}
              <div style={{ fontSize: 13.5, color: "#3b4c60", marginTop: 2 }}>{n.message}</div>
              <div style={{ fontSize: 11.5, color: "#7a8b9f", marginTop: 2 }}>{n.created_at} UTC</div>
            </div>
            {!n.is_read && (
              <button className="btn btn-outline btn-sm" onClick={() => markRead(n.id)}>
                Mark read
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
