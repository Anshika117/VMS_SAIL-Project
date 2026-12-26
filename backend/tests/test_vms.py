"""End-to-end API, RBAC, Visitor Portal, HMAC QR, and relational constraint tests for VMS SAIL."""

import importlib
import sqlite3
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import config, database, security, seed
from app import main as main_module


@pytest.fixture()
def client(tmp_path, monkeypatch):
    test_db = tmp_path / "test_vms.db"
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(database, "DATABASE_URL", "")
    monkeypatch.setattr(config, "DB_PATH", test_db)
    monkeypatch.setattr(database, "DB_PATH", test_db)
    importlib.reload(seed)
    importlib.reload(main_module)
    with TestClient(main_module.app) as c:
        yield c


def _auth_header(client: TestClient, identifier: str, password: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_full_visit_qr_scan_lifecycle(client: TestClient):
    hosts = client.get("/api/public/hosts").json()
    assert len(hosts) == 3
    rajesh_id = next(h["id"] for h in hosts if h["employee_code"] == "SAIL-1001")

    res = client.post(
        "/api/public/visits",
        json={
            "visitor_name": "Meera Das",
            "phone": "9000011111",
            "email": "meera@example.com",
            "organization": "GridWorks",
            "employee_id": rajesh_id,
            "purpose": "PLC diagnostics meeting",
            "visit_date": date.today().isoformat(),
            "expected_time": "15:00",
        },
    )
    assert res.status_code == 201, res.text
    visit_id = res.json()["id"]

    emp_hdr = _auth_header(client, "rajesh.kumar@sail.local", "Employee@123")
    approve = client.post(f"/api/visits/{visit_id}/approve", json={"decision_note": "Approved"}, headers=emp_hdr)
    assert approve.status_code == 200, approve.text
    raw_token = approve.json()["qr_pass"]["raw_token"]
    assert approve.json()["qr_pass"]["qr_data_url"].startswith("data:image/png;base64,")

    # Confirm raw token is NOT stored in DB, only SHA-256 hash + pass_nonce
    with database.get_db() as conn:
        row = conn.execute(
            "SELECT token_hash, pass_nonce FROM qr_passes WHERE visit_id = %s", (visit_id,)
        ).fetchone()
    assert row["token_hash"] != raw_token
    assert len(row["token_hash"]) == 64
    assert row["pass_nonce"] and row["pass_nonce"] != raw_token

    sec_hdr = _auth_header(client, "security@sail.local", "Security@123")
    entry = client.post("/api/scans", json={"token": raw_token, "event_type": "entry", "gate_name": "Gate 1"}, headers=sec_hdr)
    assert entry.status_code == 200
    assert entry.json()["result"] == "allowed"

    # Duplicate entry denied
    dup = client.post("/api/scans", json={"token": raw_token, "event_type": "entry", "gate_name": "Gate 1"}, headers=sec_hdr)
    assert dup.json()["result"] == "denied"

    # Exit allowed
    exit_res = client.post("/api/scans", json={"token": raw_token, "event_type": "exit", "gate_name": "Gate 1"}, headers=sec_hdr)
    assert exit_res.json()["result"] == "allowed"

    # Third scan after exit denied
    third = client.post("/api/scans", json={"token": raw_token, "event_type": "entry", "gate_name": "Gate 1"}, headers=sec_hdr)
    assert third.json()["result"] == "denied"

    # Unknown QR token denied AND logged with NULL qr_pass_id
    bad = client.post("/api/scans", json={"token": "forged-token-xyz", "event_type": "entry"}, headers=sec_hdr)
    assert bad.json()["result"] == "denied"
    events = client.get("/api/scan-events", headers=sec_hdr).json()
    assert any(e["qr_pass_id"] is None and e["result"] == "denied" for e in events)


def test_visitor_portal_full_workflow_and_rbac(client: TestClient):
    # Register visitor A
    reg_a = client.post(
        "/api/auth/register-visitor",
        json={
            "full_name": "Kavita Rao",
            "phone": "+91 98111-22222",
            "email": "kavita@vendor.in",
            "password": "Visitor@123",
            "organization": "SteelCore",
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    assert reg_a.json()["user"]["role"] == "visitor"
    assert reg_a.json()["user"]["visitor_phone"] == "9811122222"

    # Duplicate / unverified claim of existing seeded visitor phone blocked
    hijack = client.post(
        "/api/auth/register-visitor",
        json={
            "full_name": "Fake User",
            "phone": "9876543210",  # seeded Ananya Sen
            "email": "fake@vendor.in",
            "password": "Visitor@123",
        },
    )
    assert hijack.status_code == 409

    # Login by normalized phone works
    va_hdr = _auth_header(client, "9811122222", "Visitor@123")

    # Register visitor B for cross-account isolation check
    reg_b = client.post(
        "/api/auth/register-visitor",
        json={
            "full_name": "Rohan Nair",
            "phone": "9822233333",
            "email": "rohan@vendor.in",
            "password": "Visitor@123",
        },
    )
    assert reg_b.status_code == 201
    vb_hdr = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    hosts = client.get("/api/public/hosts").json()
    rajesh_id = next(h["id"] for h in hosts if h["employee_code"] == "SAIL-1001")

    # Visitor A submits visit request linked to their account
    create = client.post(
        "/api/visitor/visits",
        json={
            "employee_id": rajesh_id,
            "purpose": "Vendor contract discussion",
            "visit_date": (date.today() + timedelta(days=2)).isoformat(),
            "expected_time": "10:30",
        },
        headers=va_hdr,
    )
    assert create.status_code == 201, create.text
    visit_id = create.json()["id"]

    # QR is NOT available before approval
    assert client.get(f"/api/visitor/visits/{visit_id}/qr", headers=va_hdr).status_code == 409

    # Visitor CANNOT approve own visit or scan or access admin endpoints
    assert client.post(f"/api/visits/{visit_id}/approve", json={}, headers=va_hdr).status_code == 403
    assert client.get("/api/admin/users", headers=va_hdr).status_code == 403
    assert client.get("/api/scan-events", headers=va_hdr).status_code == 403

    # Employee approves -> visitor gets QR image without raw_token exposed
    emp_hdr = _auth_header(client, "rajesh.kumar@sail.local", "Employee@123")
    approve = client.post(f"/api/visits/{visit_id}/approve", json={"decision_note": "Confirmed"}, headers=emp_hdr)
    assert approve.status_code == 200
    old_token = approve.json()["qr_pass"]["raw_token"]

    qr_res = client.get(f"/api/visitor/visits/{visit_id}/qr", headers=va_hdr)
    assert qr_res.status_code == 200, qr_res.text
    assert qr_res.json()["qr_data_url"].startswith("data:image/png;base64,")
    assert "raw_token" not in qr_res.json()

    # Visitor B CANNOT read Visitor A's QR pass or list it
    assert client.get(f"/api/visitor/visits/{visit_id}/qr", headers=vb_hdr).status_code == 404
    assert client.get("/api/visitor/visits", headers=vb_hdr).json() == []

    # Reissue invalidates old token at gate
    reissue = client.post(f"/api/visits/{visit_id}/qr/reissue", headers=emp_hdr)
    assert reissue.status_code == 200
    new_token = reissue.json()["qr_pass"]["raw_token"]
    assert new_token != old_token

    sec_hdr = _auth_header(client, "security@sail.local", "Security@123")
    assert client.post("/api/scans", json={"token": old_token, "event_type": "entry"}, headers=sec_hdr).json()["result"] == "denied"

    # Cancel revokes pass on both visitor portal and gate scanner
    cancel = client.post(f"/api/visits/{visit_id}/cancel", json={"decision_note": "Rescheduled"}, headers=emp_hdr)
    assert cancel.status_code == 200
    assert client.get(f"/api/visitor/visits/{visit_id}/qr", headers=va_hdr).status_code == 409
    assert client.post("/api/scans", json={"token": new_token, "event_type": "entry"}, headers=sec_hdr).json()["result"] == "denied"

    # Visitor rejection flow shows decision_note and no QR
    rej_req = client.post(
        "/api/visitor/visits",
        json={"employee_id": rajesh_id, "purpose": "Unscheduled drop-in", "visit_date": date.today().isoformat()},
        headers=va_hdr,
    )
    rej_id = rej_req.json()["id"]
    rej = client.post(f"/api/visits/{rej_id}/reject", json={"decision_note": "Out of office"}, headers=emp_hdr)
    assert rej.status_code == 200
    va_list = client.get("/api/visitor/visits", headers=va_hdr).json()
    rej_item = next(v for v in va_list if v["id"] == rej_id)
    assert rej_item["approval_status"] == "rejected"
    assert rej_item["decision_note"] == "Out of office"


def test_expired_qr_and_placeholder_translator(client: TestClient):
    # Verify %s -> ? translator ignores quoted literals
    assert (
        database._pg_to_sqlite_placeholders("SELECT '%s' AS lit, id FROM users WHERE email = %s")
        == "SELECT '%s' AS lit, id FROM users WHERE email = ?"
    )

    hosts = client.get("/api/public/hosts").json()
    rajesh_id = next(h["id"] for h in hosts if h["employee_code"] == "SAIL-1001")
    res = client.post(
        "/api/public/visits",
        json={
            "visitor_name": "Expired Check",
            "phone": "9777766666",
            "employee_id": rajesh_id,
            "purpose": "Expiry test",
            "visit_date": date.today().isoformat(),
        },
    )
    visit_id = res.json()["id"]
    emp_hdr = _auth_header(client, "rajesh.kumar@sail.local", "Employee@123")
    raw_token = client.post(f"/api/visits/{visit_id}/approve", json={}, headers=emp_hdr).json()["qr_pass"]["raw_token"]

    past_gen = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
    past_exp = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    with database.get_db() as conn:
        conn.execute(
            "UPDATE qr_passes SET generated_at = %s, expires_at = %s WHERE visit_id = %s",
            (past_gen, past_exp, visit_id),
        )

    sec_hdr = _auth_header(client, "security@sail.local", "Security@123")
    scan = client.post("/api/scans", json={"token": raw_token, "event_type": "entry"}, headers=sec_hdr)
    assert scan.json()["result"] == "denied"
    assert "expired" in scan.json()["reason"].lower()


def test_visitor_deduplication_and_availability_log(client: TestClient):
    hosts = client.get("/api/public/hosts").json()
    host_id = hosts[0]["id"]
    payload = {
        "visitor_name": "Rohit Roy",
        "phone": "9999988888",
        "employee_id": host_id,
        "purpose": "Follow-up visit",
        "visit_date": date.today().isoformat(),
    }
    r1 = client.post("/api/public/visits", json=payload)
    r2 = client.post("/api/public/visits", json=payload)
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["visitor_id"] == r2.json()["visitor_id"]

    emp_hdr = _auth_header(client, "rajesh.kumar@sail.local", "Employee@123")
    upd = client.post(
        "/api/availability/logs",
        json={"status": "on_leave", "reason": "Annual leave"},
        headers=emp_hdr,
    )
    assert upd.status_code == 201
    assert upd.json()["status"] == "on_leave"

    me = client.get("/api/auth/me", headers=emp_hdr).json()
    assert me["current_availability"] == "on_leave"


def test_database_constraints_enforced(client: TestClient):
    with database.get_db() as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO visits (visitor_id, employee_id, purpose, visit_date) VALUES (9999, 1, 'bad fk', '2026-12-20')"
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (email, password_hash, full_name, role) VALUES ('x@y.com', 'h', 'X', 'superadmin')"
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO qr_passes (visit_id, token_hash, generated_at, expires_at) VALUES (1, 'abc', '2026-12-20 12:00:00', '2026-12-20 11:00:00')"
            )


def test_qr_expiry_covers_future_visit_date(client: TestClient):
    hosts = client.get("/api/public/hosts").json()
    rajesh_id = next(h["id"] for h in hosts if h["employee_code"] == "SAIL-1001")
    future_date = (date.today() + timedelta(days=5)).isoformat()

    res = client.post(
        "/api/public/visits",
        json={
            "visitor_name": "Future Visitor",
            "phone": "9888877777",
            "employee_id": rajesh_id,
            "purpose": "Scheduled maintenance inspection",
            "visit_date": future_date,
        },
    )
    assert res.status_code == 201, res.text
    visit_id = res.json()["id"]

    emp_hdr = _auth_header(client, "rajesh.kumar@sail.local", "Employee@123")
    approve = client.post(f"/api/visits/{visit_id}/approve", json={}, headers=emp_hdr)
    assert approve.status_code == 200, approve.text
    expires_at = approve.json()["qr_pass"]["expires_at"]
    assert expires_at == f"{future_date} 23:59:59"


def test_public_form_rejects_past_visit_date(client: TestClient):
    hosts = client.get("/api/public/hosts").json()
    res = client.post(
        "/api/public/visits",
        json={
            "visitor_name": "Past Visitor",
            "phone": "9666655555",
            "employee_id": hosts[0]["id"],
            "purpose": "Past date test",
            "visit_date": (date.today() - timedelta(days=1)).isoformat(),
        },
    )
    assert res.status_code == 422
