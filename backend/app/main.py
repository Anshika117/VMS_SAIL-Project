"""FastAPI backend for the Visitor Management System (SAIL Project)."""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import CORS_ORIGINS, QR_TTL_HOURS
from .database import get_db
from .deps import get_current_user, require_roles
from .security import (
    create_access_token,
    generate_qr_token,
    hash_password,
    hash_qr_token,
    make_qr_data_url,
    normalize_phone,
    utc_now_iso,
    verify_password,
)
from .seed import seed_demo_data

AvailabilityStatus = Literal["available", "busy", "on_leave", "unavailable"]
UserRole = Literal["admin", "employee", "security", "visitor"]
IdProofType = Literal["aadhaar_last4", "pan", "driving_license", "passport", "company_id"]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    seed_demo_data()
    yield


app = FastAPI(
    title="VMS SAIL API",
    description="Clean, normalized 9-table Visitor Management System API.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Pydantic Request Schemas
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    identifier: str | None = None  # Email or phone number
    email: str | None = None       # Backward-compatible alias for staff login
    password: str


class VisitorRegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=7, max_length=20)
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    organization: str | None = Field(default=None, max_length=120)
    id_proof_type: IdProofType | None = None
    id_proof_last4: str | None = Field(default=None, max_length=8)


class PublicVisitRequest(BaseModel):
    visitor_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=7, max_length=20)
    email: str | None = Field(default=None, max_length=120)
    organization: str | None = Field(default=None, max_length=120)
    id_proof_type: IdProofType | None = None
    id_proof_last4: str | None = Field(default=None, max_length=8)
    employee_id: int
    purpose: str = Field(min_length=3, max_length=300)
    visit_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    expected_time: str | None = Field(default=None, max_length=10)


class DecisionRequest(BaseModel):
    decision_note: str | None = Field(default=None, max_length=300)


class AvailabilityUpdateRequest(BaseModel):
    employee_id: int | None = None  # Admin may target another employee
    status: AvailabilityStatus
    reason: str | None = Field(default=None, max_length=250)
    effective_until: str | None = None


class ScanRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    event_type: Literal["entry", "exit"]
    gate_name: str | None = Field(default="Main Gate", max_length=80)


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    code: str = Field(min_length=2, max_length=12)
    location: str | None = Field(default=None, max_length=120)


class EmployeeCreate(BaseModel):
    email: str
    password: str = Field(min_length=6)
    full_name: str = Field(min_length=2, max_length=120)
    department_id: int
    employee_code: str = Field(min_length=2, max_length=30)
    designation: str = Field(min_length=2, max_length=100)


class UserCreate(BaseModel):
    email: str
    password: str = Field(min_length=6)
    full_name: str = Field(min_length=2, max_length=120)
    role: Literal["admin", "security"]


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------
def _notify(conn, user_id: int, visit_id: int | None, title: str, message: str) -> None:
    conn.execute(
        "INSERT INTO notifications (user_id, visit_id, title, message) VALUES (?, ?, ?, ?)",
        (user_id, visit_id, title, message),
    )


def _compute_qr_expiry(now_utc: datetime, visit_date: str) -> datetime:
    """Keep a pass valid through at least the end of visit_date (UTC) or now + QR_TTL_HOURS."""
    ttl_expiry = now_utc + timedelta(hours=QR_TTL_HOURS)
    visit_day_end = datetime.strptime(visit_date, "%Y-%m-%d").replace(
        hour=23, minute=59, second=59, tzinfo=timezone.utc
    )
    return max(ttl_expiry, visit_day_end)


def _issue_or_rotate_qr(conn, visit_id: int) -> dict:
    """Create a fresh QR token, persist ONLY its SHA-256 hash, and return the raw token + PNG data URL."""
    visit_row = conn.execute("SELECT visit_date FROM visits WHERE id = ?", (visit_id,)).fetchone()
    raw_token, token_hash = generate_qr_token()
    now_utc = datetime.now(timezone.utc)
    generated_at = now_utc.strftime("%Y-%m-%d %H:%M:%S")
    expires_at = _compute_qr_expiry(now_utc, visit_row["visit_date"]).strftime("%Y-%m-%d %H:%M:%S")

    existing = conn.execute("SELECT id FROM qr_passes WHERE visit_id = ?", (visit_id,)).fetchone()
    if existing:
        conn.execute(
            """
            UPDATE qr_passes
            SET token_hash = ?, generated_at = ?, expires_at = ?, revoked_at = NULL
            WHERE visit_id = ?
            """,
            (token_hash, generated_at, expires_at, visit_id),
        )
        pass_id = existing["id"]
    else:
        pass_id = conn.execute(
            """
            INSERT INTO qr_passes (visit_id, token_hash, generated_at, expires_at)
            VALUES (?, ?, ?, ?)
            """,
            (visit_id, token_hash, generated_at, expires_at),
        ).lastrowid

    return {
        "qr_pass_id": pass_id,
        "visit_id": visit_id,
        "raw_token": raw_token,
        "qr_data_url": make_qr_data_url(raw_token),
        "generated_at": generated_at,
        "expires_at": expires_at,
    }


def _get_visit_with_joins(conn, visit_id: int):
    return conn.execute(
        """
        SELECT v.*,
               vis.name AS visitor_name, vis.phone AS visitor_phone,
               vis.email AS visitor_email, vis.organization AS visitor_organization,
               e.name AS employee_name, e.employee_code, e.user_id AS employee_user_id,
               e.current_availability AS host_availability,
               d.name AS department_name, d.code AS department_code,
               qp.id AS qr_pass_id, qp.generated_at AS qr_generated_at,
               qp.expires_at AS qr_expires_at, qp.revoked_at AS qr_revoked_at
        FROM visits v
        JOIN visitors vis ON vis.id = v.visitor_id
        JOIN employees e ON e.id = v.employee_id
        JOIN departments d ON d.id = e.department_id
        LEFT JOIN qr_passes qp ON qp.visit_id = v.id
        WHERE v.id = ?
        """,
        (visit_id,),
    ).fetchone()


# ---------------------------------------------------------------------------
# Health & Public Endpoints (No Login Required)
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/public/hosts")
def list_public_hosts():
    """List employees and their current availability for the public visitor request form."""
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT e.id, e.name, e.designation, e.employee_code, e.current_availability,
                   d.name AS department_name, d.code AS department_code, d.location AS department_location
            FROM employees e
            JOIN departments d ON d.id = e.department_id
            JOIN users u ON u.id = e.user_id
            WHERE u.is_active = 1
            ORDER BY d.name, e.name
            """
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/public/visits", status_code=status.HTTP_201_CREATED)
def submit_public_visit(body: PublicVisitRequest):
    """Create/reuse a visitor (matched by phone) and create a pending visit request."""
    clean_phone = body.phone.strip()
    with get_db() as conn:
        host = conn.execute(
            "SELECT id, user_id, name, current_availability FROM employees WHERE id = ?",
            (body.employee_id,),
        ).fetchone()
        if not host:
            raise HTTPException(status_code=404, detail="Selected host employee not found")

        visitor = conn.execute("SELECT id FROM visitors WHERE phone = ?", (clean_phone,)).fetchone()
        if visitor:
            visitor_id = visitor["id"]
            conn.execute(
                """
                UPDATE visitors
                SET name = ?, email = COALESCE(?, email),
                    organization = COALESCE(?, organization),
                    id_proof_type = COALESCE(?, id_proof_type),
                    id_proof_last4 = COALESCE(?, id_proof_last4)
                WHERE id = ?
                """,
                (
                    body.visitor_name.strip(),
                    body.email.strip() if body.email else None,
                    body.organization.strip() if body.organization else None,
                    body.id_proof_type,
                    body.id_proof_last4.strip() if body.id_proof_last4 else None,
                    visitor_id,
                ),
            )
        else:
            visitor_id = conn.execute(
                """
                INSERT INTO visitors (name, phone, email, organization, id_proof_type, id_proof_last4)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    body.visitor_name.strip(),
                    clean_phone,
                    body.email.strip() if body.email else None,
                    body.organization.strip() if body.organization else None,
                    body.id_proof_type,
                    body.id_proof_last4.strip() if body.id_proof_last4 else None,
                ),
            ).lastrowid

        visit_id = conn.execute(
            """
            INSERT INTO visits (visitor_id, employee_id, purpose, visit_date, expected_time)
            VALUES (?, ?, ?, ?, ?)
            """,
            (visitor_id, body.employee_id, body.purpose.strip(), body.visit_date, body.expected_time),
        ).lastrowid

        _notify(
            conn,
            host["user_id"],
            visit_id,
            "New visit request",
            f"{body.visitor_name.strip()} requested a visit on {body.visit_date} ({body.purpose.strip()}).",
        )
        created = _get_visit_with_joins(conn, visit_id)
    return dict(created)


# ---------------------------------------------------------------------------
# Auth Endpoints
# ---------------------------------------------------------------------------
@app.post("/api/auth/register-visitor", status_code=status.HTTP_201_CREATED)
def register_visitor(body: VisitorRegisterRequest):
    """Create a visitor login account linked 1-to-1 with a new visitors row."""
    clean_email = body.email.strip().lower()
    if "@" not in clean_email or "." not in clean_email.split("@", 1)[-1]:
        raise HTTPException(status_code=422, detail="Please enter a valid email address")

    clean_phone = normalize_phone(body.phone)
    if not (7 <= len(clean_phone) <= 15):
        raise HTTPException(status_code=422, detail="Phone number must contain 7 to 15 digits")

    with get_db() as conn:
        if conn.execute("SELECT 1 FROM users WHERE lower(email) = ?", (clean_email,)).fetchone():
            raise HTTPException(status_code=409, detail="An account with this email already exists")

        existing_visitor = conn.execute(
            "SELECT id, user_id FROM visitors WHERE phone = ?", (clean_phone,)
        ).fetchone()
        if existing_visitor:
            if existing_visitor["user_id"] is not None:
                raise HTTPException(status_code=409, detail="An account with this phone number already exists")
            raise HTTPException(
                status_code=409,
                detail=(
                    "This phone number is already registered in the visitor log. "
                    "Because email/SMS OTP is not configured in local mode, please ask an Admin to link your account."
                ),
            )

        user_id = conn.execute(
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (?, ?, ?, 'visitor')",
            (clean_email, hash_password(body.password), body.full_name.strip()),
        ).lastrowid
        visitor_id = conn.execute(
            """
            INSERT INTO visitors (user_id, name, phone, email, organization, id_proof_type, id_proof_last4)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                body.full_name.strip(),
                clean_phone,
                clean_email,
                body.organization.strip() if body.organization else None,
                body.id_proof_type,
                body.id_proof_last4.strip() if body.id_proof_last4 else None,
            ),
        ).lastrowid

    token = create_access_token(user_id, "visitor")
    return {
        "access_token": token,
        "token_type": "bearer",
        "verification_note": "Email/SMS verification is not configured in local mode.",
        "user": {
            "id": user_id,
            "email": clean_email,
            "full_name": body.full_name.strip(),
            "role": "visitor",
            "is_active": 1,
            "employee_id": None,
            "visitor_id": visitor_id,
            "visitor_phone": clean_phone,
            "visitor_organization": body.organization.strip() if body.organization else None,
        },
    }


@app.post("/api/auth/login")
def login(body: LoginRequest):
    raw_identifier = (body.identifier or body.email or "").strip()
    if not raw_identifier:
        raise HTTPException(status_code=422, detail="Email or phone number is required")

    with get_db() as conn:
        if "@" in raw_identifier:
            where_sql = "lower(u.email) = lower(?)"
            lookup_value = raw_identifier
        else:
            clean_phone = normalize_phone(raw_identifier)
            if not clean_phone:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email, phone, or password")
            where_sql = "vis.phone = ?"
            lookup_value = clean_phone

        user = conn.execute(
            f"""
            SELECT u.id, u.email, u.password_hash, u.full_name, u.role, u.is_active,
                   e.id AS employee_id, e.department_id, e.employee_code,
                   e.designation, e.current_availability,
                   vis.id AS visitor_id, vis.phone AS visitor_phone,
                   vis.organization AS visitor_organization
            FROM users u
            LEFT JOIN employees e ON e.user_id = u.id
            LEFT JOIN visitors vis ON vis.user_id = u.id
            WHERE {where_sql}
            """,
            (lookup_value,),
        ).fetchone()

    if not user or not user["is_active"] or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email, phone, or password")

    token = create_access_token(user["id"], user["role"])
    profile = dict(user)
    profile.pop("password_hash", None)
    return {"access_token": token, "token_type": "bearer", "user": profile}


@app.get("/api/auth/me")
def me(user: dict = Depends(get_current_user)):
    return user


# ---------------------------------------------------------------------------
# Dashboard Summary
# ---------------------------------------------------------------------------
@app.get("/api/dashboard")
def dashboard(user: dict = Depends(get_current_user)):
    with get_db() as conn:
        params: tuple = ()
        scope_sql = ""
        if user["role"] == "employee" and user["employee_id"]:
            scope_sql = "WHERE employee_id = ?"
            params = (user["employee_id"],)

        total_visits = conn.execute(f"SELECT COUNT(*) FROM visits {scope_sql}", params).fetchone()[0]
        pending_visits = conn.execute(
            f"SELECT COUNT(*) FROM visits {'WHERE employee_id = ? AND' if scope_sql else 'WHERE'} approval_status = 'pending'",
            params,
        ).fetchone()[0]
        approved_visits = conn.execute(
            f"SELECT COUNT(*) FROM visits {'WHERE employee_id = ? AND' if scope_sql else 'WHERE'} approval_status = 'approved'",
            params,
        ).fetchone()[0]
        checked_in_now = conn.execute(
            f"SELECT COUNT(*) FROM visits {'WHERE employee_id = ? AND' if scope_sql else 'WHERE'} visit_status = 'checked_in'",
            params,
        ).fetchone()[0]

        unread_notifications = conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
            (user["id"],),
        ).fetchone()[0]
        total_scans = conn.execute("SELECT COUNT(*) FROM scan_events").fetchone()[0]
        denied_scans = conn.execute("SELECT COUNT(*) FROM scan_events WHERE result = 'denied'").fetchone()[0]
        total_visitors = conn.execute("SELECT COUNT(*) FROM visitors").fetchone()[0]

    return {
        "total_visits": total_visits,
        "pending_visits": pending_visits,
        "approved_visits": approved_visits,
        "checked_in_now": checked_in_now,
        "unread_notifications": unread_notifications,
        "total_scans": total_scans,
        "denied_scans": denied_scans,
        "total_visitors": total_visitors,
    }


# ---------------------------------------------------------------------------
# Visits & QR Pass Lifecycle
# ---------------------------------------------------------------------------
@app.get("/api/visits")
def list_visits(
    approval_status: str | None = Query(default=None),
    visit_status: str | None = Query(default=None),
    user: dict = Depends(get_current_user),
):
    clauses: list[str] = []
    params: list = []

    if user["role"] == "employee":
        clauses.append("v.employee_id = ?")
        params.append(user["employee_id"])
    if approval_status:
        clauses.append("v.approval_status = ?")
        params.append(approval_status)
    if visit_status:
        clauses.append("v.visit_status = ?")
        params.append(visit_status)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_db() as conn:
        rows = conn.execute(
            f"""
            SELECT v.*,
                   vis.name AS visitor_name, vis.phone AS visitor_phone,
                   vis.email AS visitor_email, vis.organization AS visitor_organization,
                   e.name AS employee_name, e.employee_code, e.current_availability AS host_availability,
                   d.name AS department_name, d.code AS department_code,
                   qp.id AS qr_pass_id, qp.generated_at AS qr_generated_at,
                   qp.expires_at AS qr_expires_at, qp.revoked_at AS qr_revoked_at
            FROM visits v
            JOIN visitors vis ON vis.id = v.visitor_id
            JOIN employees e ON e.id = v.employee_id
            JOIN departments d ON d.id = e.department_id
            LEFT JOIN qr_passes qp ON qp.visit_id = v.id
            {where_sql}
            ORDER BY v.id DESC
            """,
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def _check_visit_decision_access(visit, user: dict) -> None:
    if user["role"] == "admin":
        return
    if user["role"] == "employee" and visit["employee_id"] == user["employee_id"]:
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to manage this visit")


@app.post("/api/visits/{visit_id}/approve")
def approve_visit(visit_id: int, body: DecisionRequest, user: dict = Depends(require_roles("admin", "employee"))):
    with get_db() as conn:
        visit = _get_visit_with_joins(conn, visit_id)
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        _check_visit_decision_access(visit, user)
        if visit["approval_status"] != "pending":
            raise HTTPException(status_code=409, detail=f"Visit is already {visit['approval_status']}")

        conn.execute(
            """
            UPDATE visits
            SET approval_status = 'approved', visit_status = 'scheduled',
                decision_by_user_id = ?, decision_note = ?, decided_at = ?
            WHERE id = ?
            """,
            (user["id"], body.decision_note, utc_now_iso(), visit_id),
        )
        qr_info = _issue_or_rotate_qr(conn, visit_id)

        # Notify all active security accounts
        for sec in conn.execute("SELECT id FROM users WHERE role = 'security' AND is_active = 1").fetchall():
            _notify(
                conn,
                sec["id"],
                visit_id,
                "Visit approved — QR pass issued",
                f"{visit['visitor_name']} is approved to meet {visit['employee_name']} on {visit['visit_date']}.",
            )
        _notify(
            conn,
            visit["employee_user_id"],
            visit_id,
            "QR pass ready",
            f"Pass generated for {visit['visitor_name']} (expires {qr_info['expires_at']} UTC).",
        )
        updated = _get_visit_with_joins(conn, visit_id)
    return {"visit": dict(updated), "qr_pass": qr_info}


@app.post("/api/visits/{visit_id}/reject")
def reject_visit(visit_id: int, body: DecisionRequest, user: dict = Depends(require_roles("admin", "employee"))):
    with get_db() as conn:
        visit = _get_visit_with_joins(conn, visit_id)
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        _check_visit_decision_access(visit, user)
        if visit["approval_status"] != "pending":
            raise HTTPException(status_code=409, detail=f"Visit is already {visit['approval_status']}")

        conn.execute(
            """
            UPDATE visits
            SET approval_status = 'rejected', visit_status = 'cancelled',
                decision_by_user_id = ?, decision_note = ?, decided_at = ?
            WHERE id = ?
            """,
            (user["id"], body.decision_note, utc_now_iso(), visit_id),
        )
        updated = _get_visit_with_joins(conn, visit_id)
    return dict(updated)


@app.post("/api/visits/{visit_id}/cancel")
def cancel_visit(visit_id: int, body: DecisionRequest, user: dict = Depends(require_roles("admin", "employee"))):
    with get_db() as conn:
        visit = _get_visit_with_joins(conn, visit_id)
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        _check_visit_decision_access(visit, user)
        if visit["visit_status"] == "checked_out":
            raise HTTPException(status_code=409, detail="Cannot cancel a completed visit")

        now = utc_now_iso()
        conn.execute(
            """
            UPDATE visits
            SET approval_status = 'cancelled', visit_status = 'cancelled',
                decision_by_user_id = ?, decision_note = ?, decided_at = ?
            WHERE id = ?
            """,
            (user["id"], body.decision_note, now, visit_id),
        )
        conn.execute(
            "UPDATE qr_passes SET revoked_at = ? WHERE visit_id = ? AND revoked_at IS NULL",
            (now, visit_id),
        )
        updated = _get_visit_with_joins(conn, visit_id)
    return dict(updated)


@app.post("/api/visits/{visit_id}/qr/reissue")
def reissue_qr(visit_id: int, user: dict = Depends(require_roles("admin", "employee"))):
    """Rotate token_hash for an approved visit (immediately invalidating any previous QR code)."""
    with get_db() as conn:
        visit = _get_visit_with_joins(conn, visit_id)
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        _check_visit_decision_access(visit, user)
        if visit["approval_status"] != "approved" or visit["visit_status"] in ("cancelled", "checked_out"):
            raise HTTPException(status_code=409, detail="QR pass can only be issued for active approved visits")

        qr_info = _issue_or_rotate_qr(conn, visit_id)
    return {"qr_pass": qr_info}


# ---------------------------------------------------------------------------
# Gate QR Scanning & Audit Trail
# ---------------------------------------------------------------------------
@app.post("/api/scans")
def scan_qr_pass(body: ScanRequest, user: dict = Depends(require_roles("security", "admin"))):
    """Validate a raw QR token by SHA-256 hash and record every allowed OR denied attempt."""
    token_hash = hash_qr_token(body.token)
    now_str = utc_now_iso()

    with get_db() as conn:
        row = conn.execute(
            """
            SELECT qp.id AS qr_pass_id, qp.expires_at, qp.revoked_at,
                   v.id AS visit_id, v.approval_status, v.visit_status, v.visit_date,
                   vis.name AS visitor_name, vis.organization AS visitor_organization,
                   e.name AS employee_name, e.user_id AS employee_user_id,
                   d.name AS department_name
            FROM qr_passes qp
            JOIN visits v ON v.id = qp.visit_id
            JOIN visitors vis ON vis.id = v.visitor_id
            JOIN employees e ON e.id = v.employee_id
            JOIN departments d ON d.id = e.department_id
            WHERE qp.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()

        result = "denied"
        reason = "Unknown or invalid QR token"
        qr_pass_id = None
        visit_summary = None

        if row:
            qr_pass_id = row["qr_pass_id"]
            visit_summary = {
                "visit_id": row["visit_id"],
                "visitor_name": row["visitor_name"],
                "visitor_organization": row["visitor_organization"],
                "employee_name": row["employee_name"],
                "department_name": row["department_name"],
                "visit_date": row["visit_date"],
            }
            if row["revoked_at"] is not None:
                reason = "QR pass has been revoked"
            elif row["expires_at"] <= now_str:
                reason = "QR pass has expired"
            elif row["approval_status"] != "approved" or row["visit_status"] == "cancelled":
                reason = "Visit is not approved or has been cancelled"
            elif body.event_type == "entry" and row["visit_status"] == "scheduled":
                result = "allowed"
                reason = "Entry permitted"
                conn.execute(
                    "UPDATE visits SET visit_status = 'checked_in', checked_in_at = ? WHERE id = ?",
                    (now_str, row["visit_id"]),
                )
                _notify(
                    conn,
                    row["employee_user_id"],
                    row["visit_id"],
                    "Visitor checked in",
                    f"{row['visitor_name']} entered via {body.gate_name or 'Main Gate'}.",
                )
            elif body.event_type == "entry" and row["visit_status"] == "checked_in":
                reason = "Visitor is already checked in"
            elif body.event_type == "entry" and row["visit_status"] == "checked_out":
                reason = "Visit already completed (checked out)"
            elif body.event_type == "exit" and row["visit_status"] == "checked_in":
                result = "allowed"
                reason = "Exit recorded"
                conn.execute(
                    "UPDATE visits SET visit_status = 'checked_out', checked_out_at = ? WHERE id = ?",
                    (now_str, row["visit_id"]),
                )
                _notify(
                    conn,
                    row["employee_user_id"],
                    row["visit_id"],
                    "Visitor checked out",
                    f"{row['visitor_name']} exited via {body.gate_name or 'Main Gate'}.",
                )
            elif body.event_type == "exit" and row["visit_status"] != "checked_in":
                reason = f"Cannot exit when visit status is '{row['visit_status']}'"

        scan_id = conn.execute(
            """
            INSERT INTO scan_events (qr_pass_id, scanned_by_user_id, event_type, result, reason, gate_name, scanned_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (qr_pass_id, user["id"], body.event_type, result, reason, body.gate_name, now_str),
        ).lastrowid

    return {
        "scan_id": scan_id,
        "result": result,
        "event_type": body.event_type,
        "reason": reason,
        "gate_name": body.gate_name,
        "scanned_at": now_str,
        "visit": visit_summary,
    }


@app.get("/api/scan-events")
def list_scan_events(user: dict = Depends(require_roles("security", "admin"))):
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT se.*,
                   u.full_name AS scanned_by_name, u.email AS scanned_by_email,
                   v.id AS visit_id, vis.name AS visitor_name, e.name AS employee_name
            FROM scan_events se
            JOIN users u ON u.id = se.scanned_by_user_id
            LEFT JOIN qr_passes qp ON qp.id = se.qr_pass_id
            LEFT JOIN visits v ON v.id = qp.visit_id
            LEFT JOIN visitors vis ON vis.id = v.visitor_id
            LEFT JOIN employees e ON e.id = v.employee_id
            ORDER BY se.id DESC
            LIMIT 200
            """
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Employee Availability & History Logs
# ---------------------------------------------------------------------------
@app.get("/api/availability/employees")
def list_employees_availability(user: dict = Depends(get_current_user)):
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT e.id, e.user_id, e.employee_code, e.name, e.designation,
                   e.current_availability, d.name AS department_name, d.code AS department_code
            FROM employees e
            JOIN departments d ON d.id = e.department_id
            ORDER BY d.name, e.name
            """
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/availability/logs", status_code=status.HTTP_201_CREATED)
def update_availability(body: AvailabilityUpdateRequest, user: dict = Depends(require_roles("admin", "employee"))):
    if user["role"] == "employee":
        target_employee_id = user["employee_id"]
    else:
        target_employee_id = body.employee_id
    if not target_employee_id:
        raise HTTPException(status_code=400, detail="employee_id is required")

    with get_db() as conn:
        emp = conn.execute("SELECT id, name FROM employees WHERE id = ?", (target_employee_id,)).fetchone()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found")

        conn.execute(
            "UPDATE employees SET current_availability = ? WHERE id = ?",
            (body.status, target_employee_id),
        )
        log_id = conn.execute(
            """
            INSERT INTO availability_logs (employee_id, changed_by_user_id, status, reason, effective_until)
            VALUES (?, ?, ?, ?, ?)
            """,
            (target_employee_id, user["id"], body.status, body.reason, body.effective_until),
        ).lastrowid
        created = conn.execute(
            """
            SELECT al.*, e.name AS employee_name, e.employee_code, u.full_name AS changed_by_name
            FROM availability_logs al
            JOIN employees e ON e.id = al.employee_id
            JOIN users u ON u.id = al.changed_by_user_id
            WHERE al.id = ?
            """,
            (log_id,),
        ).fetchone()
    return dict(created)


@app.get("/api/availability/logs")
def list_availability_logs(user: dict = Depends(get_current_user)):
    with get_db() as conn:
        if user["role"] == "employee":
            rows = conn.execute(
                """
                SELECT al.*, e.name AS employee_name, e.employee_code, u.full_name AS changed_by_name
                FROM availability_logs al
                JOIN employees e ON e.id = al.employee_id
                JOIN users u ON u.id = al.changed_by_user_id
                WHERE al.employee_id = ?
                ORDER BY al.id DESC
                """,
                (user["employee_id"],),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT al.*, e.name AS employee_name, e.employee_code, u.full_name AS changed_by_name
                FROM availability_logs al
                JOIN employees e ON e.id = al.employee_id
                JOIN users u ON u.id = al.changed_by_user_id
                ORDER BY al.id DESC
                LIMIT 200
                """
            ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
@app.get("/api/notifications")
def list_notifications(user: dict = Depends(get_current_user)):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 100",
            (user["id"],),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/notifications/{notification_id}/read")
def mark_notification_read(notification_id: int, user: dict = Depends(get_current_user)):
    with get_db() as conn:
        row = conn.execute(
            "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ? RETURNING id",
            (notification_id, user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Notification not found")
    return {"id": notification_id, "is_read": 1}


@app.post("/api/notifications/read-all")
def mark_all_notifications_read(user: dict = Depends(get_current_user)):
    with get_db() as conn:
        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0", (user["id"],))
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Admin Management (Departments, Employees, Users, Visitors)
# ---------------------------------------------------------------------------
@app.get("/api/admin/departments")
def list_departments(user: dict = Depends(require_roles("admin"))):
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT d.*, COUNT(e.id) AS employee_count
            FROM departments d
            LEFT JOIN employees e ON e.department_id = d.id
            GROUP BY d.id
            ORDER BY d.name
            """
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/admin/departments", status_code=status.HTTP_201_CREATED)
def create_department(body: DepartmentCreate, user: dict = Depends(require_roles("admin"))):
    try:
        with get_db() as conn:
            dept_id = conn.execute(
                "INSERT INTO departments (name, code, location) VALUES (?, ?, ?)",
                (body.name.strip(), body.code.strip().upper(), body.location),
            ).lastrowid
            row = conn.execute("SELECT * FROM departments WHERE id = ?", (dept_id,)).fetchone()
        return dict(row)
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="Department name or code already exists")
        raise


@app.post("/api/admin/employees", status_code=status.HTTP_201_CREATED)
def create_employee(body: EmployeeCreate, user: dict = Depends(require_roles("admin"))):
    try:
        with get_db() as conn:
            dept = conn.execute("SELECT id FROM departments WHERE id = ?", (body.department_id,)).fetchone()
            if not dept:
                raise HTTPException(status_code=404, detail="Department not found")

            new_user_id = conn.execute(
                "INSERT INTO users (email, password_hash, full_name, role) VALUES (?, ?, ?, 'employee')",
                (body.email.strip().lower(), hash_password(body.password), body.full_name.strip()),
            ).lastrowid
            emp_id = conn.execute(
                """
                INSERT INTO employees (user_id, department_id, employee_code, name, designation)
                VALUES (?, ?, ?, ?, ?)
                """,
                (new_user_id, body.department_id, body.employee_code.strip().upper(), body.full_name.strip(), body.designation.strip()),
            ).lastrowid
            conn.execute(
                "INSERT INTO availability_logs (employee_id, changed_by_user_id, status, reason) VALUES (?, ?, 'available', 'Account created')",
                (emp_id, user["id"]),
            )
            row = conn.execute(
                """
                SELECT e.*, u.email, d.name AS department_name, d.code AS department_code
                FROM employees e
                JOIN users u ON u.id = e.user_id
                JOIN departments d ON d.id = e.department_id
                WHERE e.id = ?
                """,
                (emp_id,),
            ).fetchone()
        return dict(row)
    except HTTPException:
        raise
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="Email or employee code already exists")
        raise


@app.get("/api/admin/users")
def list_users(user: dict = Depends(require_roles("admin"))):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, email, full_name, role, is_active, created_at FROM users ORDER BY id"
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/admin/users", status_code=status.HTTP_201_CREATED)
def create_staff_user(body: UserCreate, user: dict = Depends(require_roles("admin"))):
    try:
        with get_db() as conn:
            new_id = conn.execute(
                "INSERT INTO users (email, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
                (body.email.strip().lower(), hash_password(body.password), body.full_name.strip(), body.role),
            ).lastrowid
            row = conn.execute(
                "SELECT id, email, full_name, role, is_active, created_at FROM users WHERE id = ?",
                (new_id,),
            ).fetchone()
        return dict(row)
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="Email already exists")
        raise


@app.get("/api/admin/visitors")
def list_visitors(user: dict = Depends(require_roles("admin", "security"))):
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT vis.*, COUNT(v.id) AS visit_count
            FROM visitors vis
            LEFT JOIN visits v ON v.visitor_id = vis.id
            GROUP BY vis.id
            ORDER BY vis.id DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]
