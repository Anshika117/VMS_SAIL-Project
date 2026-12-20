"""End-to-end API and SQLite relational constraint tests for VMS SAIL."""

import importlib
import sqlite3
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import config, database, seed
from app import main as main_module


@pytest.fixture()
def client(tmp_path, monkeypatch):
    test_db = tmp_path / "test_vms.db"
    monkeypatch.setattr(config, "DB_PATH", test_db)
    monkeypatch.setattr(database, "DB_PATH", test_db)
    importlib.reload(seed)
    importlib.reload(main_module)
    with TestClient(main_module.app) as c:
        yield c


def _auth_header(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_full_visit_qr_scan_lifecycle(client: TestClient):
    hosts = client.get("/api/public/hosts").json()
    assert len(hosts) == 3
    rajesh_id = next(h["id"] for h in hosts if h["employee_code"] == "SAIL-1001")

    # 1. Public visitor creates visit request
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

    # 2. Employee approves -> QR pass generated (raw token returned once, only hash stored)
    emp_hdr = _auth_header(client, "rajesh.kumar@sail.local", "Employee@123")
    approve = client.post(f"/api/visits/{visit_id}/approve", json={"decision_note": "Approved"}, headers=emp_hdr)
    assert approve.status_code == 200, approve.text
    raw_token = approve.json()["qr_pass"]["raw_token"]
    assert approve.json()["qr_pass"]["qr_data_url"].startswith("data:image/png;base64,")

    # Confirm raw token is NOT stored in DB
    with database.get_db() as conn:
        stored_hash = conn.execute("SELECT token_hash FROM qr_passes WHERE visit_id = ?", (visit_id,)).fetchone()[0]
    assert stored_hash != raw_token
    assert len(stored_hash) == 64

    # 3. Security scans entry -> allowed
    sec_hdr = _auth_header(client, "security@sail.local", "Security@123")
    entry = client.post("/api/scans", json={"token": raw_token, "event_type": "entry", "gate_name": "Gate 1"}, headers=sec_hdr)
    assert entry.status_code == 200
    assert entry.json()["result"] == "allowed"

    # 4. Duplicate entry scan -> denied
    dup = client.post("/api/scans", json={"token": raw_token, "event_type": "entry", "gate_name": "Gate 1"}, headers=sec_hdr)
    assert dup.json()["result"] == "denied"

    # 5. Exit scan -> allowed
    exit_res = client.post("/api/scans", json={"token": raw_token, "event_type": "exit", "gate_name": "Gate 1"}, headers=sec_hdr)
    assert exit_res.json()["result"] == "allowed"

    # 6. Unknown QR token -> denied AND logged with NULL qr_pass_id
    bad = client.post("/api/scans", json={"token": "forged-token-xyz", "event_type": "entry"}, headers=sec_hdr)
    assert bad.json()["result"] == "denied"
    events = client.get("/api/scan-events", headers=sec_hdr).json()
    assert any(e["qr_pass_id"] is None and e["result"] == "denied" for e in events)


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
        # Foreign key violation must fail
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO visits (visitor_id, employee_id, purpose, visit_date) VALUES (9999, 1, 'bad fk', '2026-12-20')"
            )
        # Invalid CHECK constraint must fail
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (email, password_hash, full_name, role) VALUES ('x@y.com', 'h', 'X', 'superadmin')"
            )
        # Invalid QR expiry (expires_at <= generated_at) must fail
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
