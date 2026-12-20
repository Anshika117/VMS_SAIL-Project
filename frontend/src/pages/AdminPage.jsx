import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api";

export default function AdminPage() {
  const [departments, setDepartments] = useState([]);
  const [users, setUsers] = useState([]);
  const [visitors, setVisitors] = useState([]);
  const [tab, setTab] = useState("departments");
  const [msg, setMsg] = useState(null);

  const [deptForm, setDeptForm] = useState({ name: "", code: "", location: "" });
  const [empForm, setEmpForm] = useState({
    full_name: "",
    email: "",
    password: "",
    employee_code: "",
    designation: "",
    department_id: "",
  });

  const load = useCallback(async () => {
    const [d, u, v] = await Promise.all([
      api("/admin/departments"),
      api("/admin/users"),
      api("/admin/visitors"),
    ]);
    setDepartments(d);
    setUsers(u);
    setVisitors(v);
    if (!empForm.department_id && d.length > 0) {
      setEmpForm((prev) => ({ ...prev, department_id: String(d[0].id) }));
    }
  }, [empForm.department_id]);

  useEffect(() => {
    load().catch((err) => setMsg({ type: "bad", text: err.message }));
  }, [load]);

  const addDepartment = async (e) => {
    e.preventDefault();
    setMsg(null);
    try {
      await api("/admin/departments", { method: "POST", body: deptForm });
      setDeptForm({ name: "", code: "", location: "" });
      setMsg({ type: "ok", text: "Department added." });
      await load();
    } catch (err) {
      setMsg({ type: "bad", text: err.message });
    }
  };

  const addEmployee = async (e) => {
    e.preventDefault();
    setMsg(null);
    try {
      await api("/admin/employees", {
        method: "POST",
        body: { ...empForm, department_id: Number(empForm.department_id) },
      });
      setEmpForm((prev) => ({ ...prev, full_name: "", email: "", password: "", employee_code: "", designation: "" }));
      setMsg({ type: "ok", text: "Employee user and profile created." });
      await load();
    } catch (err) {
      setMsg({ type: "bad", text: err.message });
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Admin Directory</h2>
          <p>Manage departments, employee profiles, user accounts, and view registered visitors.</p>
        </div>
      </div>

      <div className="tabs">
        {["departments", "employees", "users", "visitors"].map((t) => (
          <button key={t} className={`tab-btn ${tab === t ? "active" : ""}`} onClick={() => setTab(t)}>
            {t.charAt(0).toUpperCase() + t.slice(1)}
          </button>
        ))}
      </div>

      {msg && <div className={`alert alert-${msg.type}`}>{msg.text}</div>}

      {tab === "departments" && (
        <div className="grid-2">
          <div className="card">
            <h3>Add Department</h3>
            <form onSubmit={addDepartment}>
              <div className="field">
                <label>Name</label>
                <input value={deptForm.name} onChange={(e) => setDeptForm({ ...deptForm, name: e.target.value })} required />
              </div>
              <div className="field">
                <label>Code</label>
                <input value={deptForm.code} onChange={(e) => setDeptForm({ ...deptForm, code: e.target.value })} placeholder="e.g. SAF" required />
              </div>
              <div className="field">
                <label>Location</label>
                <input value={deptForm.location} onChange={(e) => setDeptForm({ ...deptForm, location: e.target.value })} />
              </div>
              <button className="btn">Create Department</button>
            </form>
          </div>
          <div className="card table-wrap">
            <h3>Departments ({departments.length})</h3>
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Name</th>
                  <th>Location</th>
                  <th>Employees</th>
                </tr>
              </thead>
              <tbody>
                {departments.map((d) => (
                  <tr key={d.id}>
                    <td><span className="badge badge-info">{d.code}</span></td>
                    <td>{d.name}</td>
                    <td>{d.location || "—"}</td>
                    <td>{d.employee_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "employees" && (
        <div className="card" style={{ maxWidth: 680 }}>
          <h3>Create Employee (Login + Profile in one transaction)</h3>
          <form onSubmit={addEmployee}>
            <div className="form-grid">
              <div className="field">
                <label>Full Name</label>
                <input value={empForm.full_name} onChange={(e) => setEmpForm({ ...empForm, full_name: e.target.value })} required />
              </div>
              <div className="field">
                <label>Email</label>
                <input type="email" value={empForm.email} onChange={(e) => setEmpForm({ ...empForm, email: e.target.value })} required />
              </div>
              <div className="field">
                <label>Temporary Password</label>
                <input type="password" value={empForm.password} onChange={(e) => setEmpForm({ ...empForm, password: e.target.value })} minLength={6} required />
              </div>
              <div className="field">
                <label>Employee Code</label>
                <input value={empForm.employee_code} onChange={(e) => setEmpForm({ ...empForm, employee_code: e.target.value })} placeholder="SAIL-1004" required />
              </div>
              <div className="field">
                <label>Designation</label>
                <input value={empForm.designation} onChange={(e) => setEmpForm({ ...empForm, designation: e.target.value })} required />
              </div>
              <div className="field">
                <label>Department</label>
                <select value={empForm.department_id} onChange={(e) => setEmpForm({ ...empForm, department_id: e.target.value })} required>
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>{d.name} ({d.code})</option>
                  ))}
                </select>
              </div>
            </div>
            <button className="btn">Create Employee</button>
          </form>
        </div>
      )}

      {tab === "users" && (
        <div className="card table-wrap">
          <h3>Users ({users.length})</h3>
          <table>
            <thead>
              <tr>
                <th>ID</th>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Active</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>#{u.id}</td>
                  <td>{u.full_name}</td>
                  <td>{u.email}</td>
                  <td><span className="badge badge-info">{u.role}</span></td>
                  <td>{u.is_active ? "Yes" : "No"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "visitors" && (
        <div className="card table-wrap">
          <h3>Registered Visitors ({visitors.length})</h3>
          <table>
            <thead>
              <tr>
                <th>ID</th>
                <th>Name</th>
                <th>Phone</th>
                <th>Organization</th>
                <th>ID Proof</th>
                <th>Visits</th>
              </tr>
            </thead>
            <tbody>
              {visitors.map((v) => (
                <tr key={v.id}>
                  <td>#{v.id}</td>
                  <td><strong>{v.name}</strong></td>
                  <td>{v.phone}</td>
                  <td>{v.organization || "—"}</td>
                  <td>{v.id_proof_type ? `${v.id_proof_type} (****${v.id_proof_last4 || ""})` : "—"}</td>
                  <td>{v.visit_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
