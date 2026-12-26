import React from "react";

const NAV_ITEMS = [
  { id: "dashboard", label: "Dashboard", roles: ["admin", "employee", "security"] },
  { id: "visits", label: "Visits & QR", roles: ["admin", "employee", "security"] },
  { id: "scanner", label: "Gate Scanner", roles: ["admin", "security"] },
  { id: "availability", label: "Availability", roles: ["admin", "employee", "security"] },
  { id: "audit", label: "Scan Audit", roles: ["admin", "security"] },
  { id: "admin", label: "Directory", roles: ["admin"] },
  { id: "visitor_visits", label: "My Visits & QR", roles: ["visitor"] },
  { id: "visitor_request", label: "Request Visit", roles: ["visitor"] },
  { id: "notifications", label: "Notifications", roles: ["admin", "employee", "security", "visitor"] },
  { id: "request", label: "Public Request Form", roles: ["admin", "employee", "security"] },
];

export default function Layout({ user, page, onNavigate, onLogout, unreadCount, children }) {
  const visible = NAV_ITEMS.filter((item) => item.roles.includes(user.role));

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">VS</div>
          <div>
            <h1>VMS SAIL</h1>
            <span>{user.role === "visitor" ? "Visitor Portal" : "Visitor Management"}</span>
          </div>
        </div>

        <nav className="nav-list">
          {visible.map((item) => (
            <button
              key={item.id}
              className={`nav-btn ${page === item.id ? "active" : ""}`}
              onClick={() => onNavigate(item.id)}
            >
              <span>{item.label}</span>
              {item.id === "notifications" && unreadCount > 0 && (
                <span className="nav-badge">{unreadCount}</span>
              )}
            </button>
          ))}
        </nav>

        <div className="user-box">
          <strong>{user.full_name}</strong>
          <div style={{ color: "#9fc0de", fontSize: 12 }}>{user.email}</div>
          <span className="role-pill">{user.role}</span>
          <button className="btn btn-ghost btn-sm" onClick={onLogout}>
            Sign out
          </button>
        </div>
      </aside>

      <main className="main">{children}</main>
    </div>
  );
}
