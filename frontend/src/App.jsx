import React, { useCallback, useEffect, useState } from "react";
import { api, getToken, setToken } from "./api";
import Layout from "./components/Layout";
import AdminPage from "./pages/AdminPage";
import AuditPage from "./pages/AuditPage";
import AvailabilityPage from "./pages/AvailabilityPage";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import NotificationsPage from "./pages/NotificationsPage";
import RequestVisitPage from "./pages/RequestVisitPage";
import ScannerPage from "./pages/ScannerPage";
import VisitorPortalPage from "./pages/VisitorPortalPage";
import VisitsPage from "./pages/VisitsPage";

export default function App() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(true);
  const [authView, setAuthView] = useState("login"); // 'login' | 'request'
  const [page, setPage] = useState("dashboard");
  const [unreadCount, setUnreadCount] = useState(0);

  const defaultPageForRole = (role) => (role === "visitor" ? "visitor_visits" : "dashboard");

  const refreshUnread = useCallback(async () => {
    try {
      const stats = await api("/dashboard");
      setUnreadCount(stats.unread_notifications || 0);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setBooting(false);
      return;
    }
    api("/auth/me")
      .then((me) => {
        setUser(me);
        setPage(defaultPageForRole(me.role));
        refreshUnread();
      })
      .catch(() => setToken(null))
      .finally(() => setBooting(false));
  }, [refreshUnread]);

  const handleLogin = (accessToken, profile) => {
    setToken(accessToken);
    setUser(profile);
    setPage(defaultPageForRole(profile.role));
    refreshUnread();
  };

  const handleLogout = () => {
    setToken(null);
    setUser(null);
    setAuthView("login");
    setUnreadCount(0);
  };

  if (booting) {
    return <div style={{ padding: 40, textAlign: "center", color: "#5a6b80" }}>Loading VMS SAIL...</div>;
  }

  if (!user) {
    if (authView === "request") {
      return <RequestVisitPage onBackToLogin={() => setAuthView("login")} />;
    }
    return <LoginPage onLogin={handleLogin} onOpenRequest={() => setAuthView("request")} />;
  }

  if (user.role === "visitor") {
    return (
      <Layout user={user} page={page} onNavigate={setPage} onLogout={handleLogout} unreadCount={unreadCount}>
        {page === "notifications" ? (
          <NotificationsPage onChange={refreshUnread} />
        ) : page === "visitor_request" ? (
          <VisitorPortalPage user={user} mode="request" onNavigate={setPage} onChange={refreshUnread} />
        ) : (
          <VisitorPortalPage user={user} mode="visits" onNavigate={setPage} onChange={refreshUnread} />
        )}
      </Layout>
    );
  }

  if (page === "request") {
    return (
      <Layout user={user} page={page} onNavigate={setPage} onLogout={handleLogout} unreadCount={unreadCount}>
        <RequestVisitPage embedded onSubmitted={refreshUnread} />
      </Layout>
    );
  }

  return (
    <Layout user={user} page={page} onNavigate={setPage} onLogout={handleLogout} unreadCount={unreadCount}>
      {page === "dashboard" && <DashboardPage user={user} onNavigate={setPage} />}
      {page === "visits" && <VisitsPage user={user} onChange={refreshUnread} />}
      {page === "scanner" && <ScannerPage onScan={refreshUnread} />}
      {page === "availability" && <AvailabilityPage user={user} />}
      {page === "audit" && <AuditPage />}
      {page === "admin" && <AdminPage />}
      {page === "notifications" && <NotificationsPage onChange={refreshUnread} />}
    </Layout>
  );
}
