import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api";

const statusBadge = (s) => {
  if (s === "available") return "badge-ok";
  if (s === "busy") return "badge-warn";
  return "badge-bad";
};

export default function AvailabilityPage({ user }) {
  const [employees, setEmployees] = useState([]);
  const [logs, setLogs] = useState([]);
  const [selectedEmp, setSelectedEmp] = useState("");
  const [status, setStatus] = useState("available");
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState(null);

  const load = useCallback(async () => {
    const [emps, history] = await Promise.all([
      api("/availability/employees"),
      api("/availability/logs"),
    ]);
    setEmployees(emps);
    setLogs(history);
    if (user.role === "admin" && !selectedEmp && emps.length > 0) {
      setSelectedEmp(String(emps[0].id));
    }
  }, [user.role, selectedEmp]);

  useEffect(() => {
    load().catch((err) => setMsg({ type: "bad", text: err.message }));
  }, [load]);

  const canUpdate = user.role === "admin" || user.role === "employee";

  const handleSubmit = async (e) => {
    e.preventDefault();
    setMsg(null);
    try {
      await api("/availability/logs", {
        method: "POST",
        body: {
          employee_id: user.role === "admin" ? Number(selectedEmp) : null,
          status,
          reason: reason || null,
        },
      });
      setReason("");
      setMsg({ type: "ok", text: "Availability updated and recorded in availability_logs." });
      await load();
    } catch (err) {
      setMsg({ type: "bad", text: err.message });
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Employee Availability & Logs</h2>
          <p>Current state lives on <code>employees</code>; every change appends an immutable row to <code>availability_logs</code>.</p>
        </div>
      </div>

      {msg && <div className={`alert alert-${msg.type}`}>{msg.text}</div>}

      <div className="grid-2">
        {canUpdate && (
          <div className="card">
            <h3>Update Availability</h3>
            <form onSubmit={handleSubmit}>
              {user.role === "admin" && (
                <div className="field">
                  <label>Employee</label>
                  <select value={selectedEmp} onChange={(e) => setSelectedEmp(e.target.value)} required>
                    {employees.map((emp) => (
                      <option key={emp.id} value={emp.id}>
                        {emp.name} ({emp.employee_code})
                      </option>
                    ))}
                  </select>
                </div>
              )}
              <div className="field">
                <label>New Status</label>
                <select value={status} onChange={(e) => setStatus(e.target.value)}>
                  <option value="available">Available</option>
                  <option value="busy">Busy</option>
                  <option value="on_leave">On Leave</option>
                  <option value="unavailable">Unavailable</option>
                </select>
              </div>
              <div className="field">
                <label>Reason (optional)</label>
                <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Plant inspection until 3 PM" />
              </div>
              <button className="btn">Save Status</button>
            </form>
          </div>
        )}

        <div className="card table-wrap">
          <h3>Current Host Status</h3>
          <table>
            <thead>
              <tr>
                <th>Employee</th>
                <th>Dept</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {employees.map((emp) => (
                <tr key={emp.id}>
                  <td>
                    <strong>{emp.name}</strong>
                    <div style={{ fontSize: 12, color: "#5a6b80" }}>{emp.designation}</div>
                  </td>
                  <td>{emp.department_code}</td>
                  <td>
                    <span className={`badge ${statusBadge(emp.current_availability)}`}>
                      {emp.current_availability.replace("_", " ")}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card table-wrap">
        <h3>Availability History (<code>availability_logs</code>)</h3>
        <table>
          <thead>
            <tr>
              <th>Time (UTC)</th>
              <th>Employee</th>
              <th>Status</th>
              <th>Reason</th>
              <th>Changed By</th>
            </tr>
          </thead>
          <tbody>
            {logs.map((l) => (
              <tr key={l.id}>
                <td style={{ fontSize: 12 }}>{l.created_at}</td>
                <td>{l.employee_name}</td>
                <td>
                  <span className={`badge ${statusBadge(l.status)}`}>{l.status.replace("_", " ")}</span>
                </td>
                <td>{l.reason || "—"}</td>
                <td>{l.changed_by_name}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
