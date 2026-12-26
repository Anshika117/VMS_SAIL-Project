"""FastAPI backend for the Visitor Management System (SAIL Project)."""

from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import CORS_ORIGINS, QR_TTL_HOURS
from .database import get_db, is_postgres_configured, is_unique_violation
from .deps import get_current_user, require_roles
from .security import (
    create_access_token,
    derive_qr_token,
    generate_qr_pass,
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


class VisitorVisitRequest(BaseModel):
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
        "INSERT INTO notifications (user_id, visit_id, title, message) VALUES (%s, %s, %s, %s)",
        (user_id, visit_id, title, message),
    )


def _insert_id(conn, sql: str, params: tuple) -> int:
    return conn.execute(sql, params).fetchone()["id"]


def _parse_utc(value) -> datetime:
    """Normalize PostgreSQL TIMESTAMPTZ datetime or SQLite 'YYYY-MM-DD HH:MM:SS' text to UTC datetime."""
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip().replace("T", " ").replace("Z", "")
    if "+" in text[10:]:
        return datetime.fromisoformat(str(value)).astimezone(timezone.utc)
    return datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def _format_utc(value) -> str:
    if value is None:
        return ""
    return _parse_utc(value).strftime("%Y-%m-%d %H:%M:%S")


def _validate_visit_date(visit_date_str: str) -> str:
    try:
        parsed = datetime.strptime(visit_date_str, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid visit_date (expected YYYY-MM-DD)")
    if parsed < date.today():
        raise HTTPException(status_code=422, detail="visit_date cannot be in the past")
    return visit_date_str


def _compute_qr_expiry(now_utc: datetime, visit_date: str) -> datetime:
    """Keep a pass valid through at least the end of visit_date (UTC) or now + QR_TTL_HOURS."""
    ttl_expiry = now_utc + timedelta(hours=QR_TTL_HOURS)
    visit_day_end = datetime.strptime(visit_date, "%Y-%m-%d").replace(
        hour=23, minute=59, second=59, tzinfo=timezone.utc
    )
    return max(ttl_expiry, visit_day_end)


def _issue_or_rotate_qr(conn, visit_id: int) -> dict:
    """Create/rotate a QR pass using HMAC-SHA256 + random pass_nonce. Never stores the raw token in DB."""
    visit_row = conn.execute("SELECT visit_date FROM visits WHERE id = %s", (visit_id,)).fetchone()
    pass_nonce, raw_token, token_hash = generate_qr_pass(visit_id)
    now_utc = datetime.now(timezone.utc)
    generated_at = now_utc.strftime("%Y-%m-%d %H:%M:%S")
    expires_at = _compute_qr_expiry(now_utc, visit_row["visit_date"]).strftime("%Y-%m-%d %H:%M:%S")

    existing = conn.execute("SELECT id FROM qr_passes WHERE visit_id = %s", (visit_id,)).fetchone()
    if existing:
        conn.execute(
            """
            UPDATE qr_passes
            SET token_hash = %s, pass_nonce = %s, generated_at = %s, expires_at = %s, revoked_at = NULL
            WHERE visit_id = %s
            """,
            (token_hash, pass_nonce, generated_at, expires_at, visit_id),
        )
        pass_id = existing["id"]
    else:
        pass_id = _insert_id(
            conn,
            """
            INSERT INTO qr_passes (visit_id, token_hash, pass_nonce, generated_at, expires_at)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (visit_id, token_hash, pass_nonce, generated_at, expires_at),
        )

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
               vis.user_id AS visitor_user_id,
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
        WHERE v.id = %s
        """,
        (visit_id,),
    ).fetchone()


# ---------------------------------------------------------------------------
# Health & Public Endpoints (No Login Required)
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health():
    return {"status": "ok", "database": "postgres" if is_postgres_configured() else "sqlite"}


@app.get("/api/public/hosts")
def list_public_hosts():
    """List active employees and their current availability for visit request forms."""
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
    """Create/reuse a visitor (matched by normalized phone) and create a pending visit request."""
    clean_phone = normalize_phone(body.phone)
    if not (7 <= len(clean_phone) <= 15):
        raise HTTPException(status_code=422, detail="Phone number must contain 7 to 15 digits")
    _validate_visit_date(body.visit_date)

    with get_db() as conn:
        host = conn.execute(
            """
            SELECT e.id, e.user_id, e.name, e.current_availability
            FROM employees e
            JOIN users u ON u.id = e.user_id
            WHERE e.id = %s AND u.is_active = 1
            """,
            (body.employee_id,),
        ).fetchone()
        if not host:
            raise HTTPException(status_code=404, detail="Selected host employee not found or inactive")

        visitor = conn.execute("SELECT id, user_id FROM visitors WHERE phone = %s", (clean_phone,)).fetchone()
        if visitor:
            # Never let an unauthenticated request overwrite a registered visitor account's details.
            visitor_id = visitor["id"]
            if visitor["user_id"] is None:
                conn.execute(
                    """
                    UPDATE visitors
                    SET name = %s, email = COALESCE(%s, email),
                        organization = COALESCE(%s, organization),
                        id_proof_type = COALESCE(%s, id_proof_type),
                        id_proof_last4 = COALESCE(%s, id_proof_last4)
                    WHERE id = %s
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
            visitor_id = _insert_id(
                conn,
                """
                INSERT INTO visitors (name, phone, email, organization, id_proof_type, id_proof_last4)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    body.visitor_name.strip(),
                    clean_phone,
                    body.email.strip() if body.email else None,
                    body.organization.strip() if body.organization else None,
                    body.id_proof_type,
                    body.id_proof_last4.strip() if body.id_proof_last4 else None,
                ),
            )

        visit_id = _insert_id(
            conn,
            """
            INSERT INTO visits (visitor_id, employee_id, purpose, visit_date, expected_time)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (visitor_id, body.employee_id, body.purpose.strip(), body.visit_date, body.expected_time),
        )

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
        if conn.execute("SELECT 1 FROM users WHERE LOWER(email) = %s", (clean_email,)).fetchone():
            raise HTTPException(status_code=409, detail="An account with this email already exists")

        existing_visitor = conn.execute(
            "SELECT id, user_id FROM visitors WHERE phone = %s", (clean_phone,)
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

        user_id = _insert_id(
            conn,
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (%s, %s, %s, 'visitor') RETURNING id",
            (clean_email, hash_password(body.password), body.full_name.strip()),
        )
        visitor_id = _insert_id(
            conn,
            """
            INSERT INTO visitors (user_id, name, phone, email, organization, id_proof_type, id_proof_last4)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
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
        )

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
            where_sql = "LOWER(u.email) = LOWER(%s)"
            lookup_value = raw_identifier
        else:
            clean_phone = normalize_phone(raw_identifier)
            if not clean_phone:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email, phone, or password")
            where_sql = "vis.phone = %s"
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
# Authenticated Visitor Portal Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/visitor/visits")
def list_my_visitor_visits(user: dict = Depends(require_roles("visitor"))):
    """Return ONLY visits belonging to the authenticated visitor account (never raw QR tokens)."""
    if not user.get("visitor_id"):
        raise HTTPException(status_code=403, detail="No visitor profile linked to this account")

    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT v.id, v.purpose, v.visit_date, v.expected_time,
                   v.approval_status, v.visit_status, v.decision_note,
                   v.decided_at, v.checked_in_at, v.checked_out_at, v.created_at,
                   e.name AS employee_name, e.designation AS employee_designation,
                   d.name AS department_name, d.code AS department_code, d.location AS department_location,
                   qp.id AS qr_pass_id, qp.generated_at AS qr_generated_at,
                   qp.expires_at AS qr_expires_at, qp.revoked_at AS qr_revoked_at,
                   CASE WHEN qp.pass_nonce IS NOT NULL THEN 1 ELSE 0 END AS qr_retrievable
            FROM visits v
            JOIN employees e ON e.id = v.employee_id
            JOIN departments d ON d.id = e.department_id
            LEFT JOIN qr_passes qp ON qp.visit_id = v.id
            WHERE v.visitor_id = %s
            ORDER BY v.id DESC
            """,
            (user["visitor_id"],),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/visitor/visits", status_code=status.HTTP_201_CREATED)
def submit_visitor_visit(body: VisitorVisitRequest, user: dict = Depends(require_roles("visitor"))):
    """Submit a pending visit request linked directly to the authenticated visitor account."""
    if not user.get("visitor_id"):
        raise HTTPException(status_code=403, detail="No visitor profile linked to this account")
    _validate_visit_date(body.visit_date)

    with get_db() as conn:
        host = conn.execute(
            """
            SELECT e.id, e.user_id, e.name
            FROM employees e
            JOIN users u ON u.id = e.user_id
            WHERE e.id = %s AND u.is_active = 1
            """,
            (body.employee_id,),
        ).fetchone()
        if not host:
            raise HTTPException(status_code=404, detail="Selected host employee not found or inactive")

        visit_id = _insert_id(
            conn,
            """
            INSERT INTO visits (visitor_id, employee_id, purpose, visit_date, expected_time)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (user["visitor_id"], body.employee_id, body.purpose.strip(), body.visit_date, body.expected_time),
        )
        _notify(
            conn,
            host["user_id"],
            visit_id,
            "New visit request",
            f"{user['full_name']} requested a visit on {body.visit_date} ({body.purpose.strip()}).",
        )
        created = _get_visit_with_joins(conn, visit_id)
    return dict(created)


@app.get("/api/visitor/visits/{visit_id}/qr")
def get_my_visit_qr(visit_id: int, user: dict = Depends(require_roles("visitor"))):
    """Return the active QR pass PNG for an approved visit owned by the logged-in visitor."""
    if not user.get("visitor_id"):
        raise HTTPException(status_code=403, detail="No visitor profile linked to this account")

    with get_db() as conn:
        row = conn.execute(
            """
            SELECT v.id AS visit_id, v.visitor_id, v.purpose, v.visit_date, v.expected_time,
                   v.approval_status, v.visit_status,
                   vis.name AS visitor_name, vis.organization AS visitor_organization,
                   e.name AS employee_name, d.name AS department_name, d.code AS department_code,
                   qp.id AS qr_pass_id, qp.token_hash, qp.pass_nonce,
                   qp.generated_at, qp.expires_at, qp.revoked_at
            FROM visits v
            JOIN visitors vis ON vis.id = v.visitor_id
            JOIN employees e ON e.id = v.employee_id
            JOIN departments d ON d.id = e.department_id
            LEFT JOIN qr_passes qp ON qp.visit_id = v.id
            WHERE v.id = %s
            """,
            (visit_id,),
        ).fetchone()

    if not row or row["visitor_id"] != user["visitor_id"]:
        raise HTTPException(status_code=404, detail="Visit not found")
    if row["approval_status"] != "approved":
        raise HTTPException(status_code=409, detail="QR pass is only available after approval")
    if row["visit_status"] in ("cancelled", "checked_out", "expired"):
        raise HTTPException(status_code=409, detail=f"QR pass is no longer active (visit is {row['visit_status']})")
    if not row["qr_pass_id"]:
        raise HTTPException(status_code=404, detail="No QR pass has been issued for this visit")
    if row["revoked_at"] is not None:
        raise HTTPException(status_code=409, detail="QR pass has been revoked")
    if _parse_utc(row["expires_at"]) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="QR pass has expired")
    if not row["pass_nonce"]:
        raise HTTPException(
            status_code=409,
            detail="This legacy pass cannot be reconstructed. Ask the host employee to reissue the QR pass.",
        )

    raw_token = derive_qr_token(row["visit_id"], row["pass_nonce"])
    if hash_qr_token(raw_token) != row["token_hash"]:
        raise HTTPException(
            status_code=409,
            detail="Pass key mismatch (QR secret may have changed). Ask the host employee to reissue the QR pass.",
        )

    return {
        "qr_pass_id": row["qr_pass_id"],
        "visit_id": row["visit_id"],
        "qr_data_url": make_qr_data_url(raw_token),
        "generated_at": _format_utc(row["generated_at"]),
        "expires_at": _format_utc(row["expires_at"]),
        "visit": {
            "visitor_name": row["visitor_name"],
            "visitor_organization": row["visitor_organization"],
            "employee_name": row["employee_name"],
            "department_name": row["department_name"],
            "department_code": row["department_code"],
            "visit_date": row["visit_date"],
            "expected_time": row["expected_time"],
            "purpose": row["purpose"],
            "visit_status": row["visit_status"],
        },
    }


# ---------------------------------------------------------------------------
# Dashboard Summary
# ---------------------------------------------------------------------------
@app.get("/api/dashboard")
def dashboard(user: dict = Depends(get_current_user)):
    with get_db() as conn:
        params: tuple = ()
        scope_sql = ""
        if user["role"] == "employee" and user["employee_id"]:
            scope_sql = "WHERE employee_id = %s"
            params = (user["employee_id"],)
        elif user["role"] == "visitor" and user.get("visitor_id"):
            scope_sql = "WHERE visitor_id = %s"
            params = (user["visitor_id"],)

        total_visits = conn.execute(f"SELECT COUNT(*) AS cnt FROM visits {scope_sql}", params).fetchone()["cnt"]
        pending_visits = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM visits {'WHERE employee_id = %s AND' if user['role'] == 'employee' and user['employee_id'] else ('WHERE visitor_id = %s AND' if user['role'] == 'visitor' and user.get('visitor_id') else 'WHERE')} approval_status = 'pending'",
            params,
        ).fetchone()["cnt"]
        approved_visits = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM visits {'WHERE employee_id = %s AND' if user['role'] == 'employee' and user['employee_id'] else ('WHERE visitor_id = %s AND' if user['role'] == 'visitor' and user.get('visitor_id') else 'WHERE')} approval_status = 'approved'",
            params,
        ).fetchone()["cnt"]
        checked_in_now = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM visits {'WHERE employee_id = %s AND' if user['role'] == 'employee' and user['employee_id'] else ('WHERE visitor_id = %s AND' if user['role'] == 'visitor' and user.get('visitor_id') else 'WHERE')} visit_status = 'checked_in'",
            params,
        ).fetchone()["cnt"]

        unread_notifications = conn.execute(
            "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = %s AND is_read = 0",
            (user["id"],),
        ).fetchone()["cnt"]
        if user["role"] == "visitor":
            total_scans = 0
            denied_scans = 0
            total_visitors = 1 if user.get("visitor_id") else 0
        else:
            total_scans = conn.execute("SELECT COUNT(*) AS cnt FROM scan_events").fetchone()["cnt"]
            denied_scans = conn.execute(
                "SELECT COUNT(*) AS cnt FROM scan_events WHERE result = 'denied'"
            ).fetchone()["cnt"]
            total_visitors = conn.execute("SELECT COUNT(*) AS cnt FROM visitors").fetchone()["cnt"]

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
        clauses.append("v.employee_id = %s")
        params.append(user["employee_id"])
    elif user["role"] == "visitor":
        clauses.append("v.visitor_id = %s")
        params.append(user["visitor_id"])
    if approval_status:
        clauses.append("v.approval_status = %s")
        params.append(approval_status)
    if visit_status:
        clauses.append("v.visit_status = %s")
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
                decision_by_user_id = %s, decision_note = %s, decided_at = %s
            WHERE id = %s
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
        if visit["visitor_user_id"]:
            _notify(
                conn,
                visit["visitor_user_id"],
                visit_id,
                "Visit approved — QR pass available",
                f"Your visit with {visit['employee_name']} on {visit['visit_date']} is approved. Open My Visits to view your QR pass.",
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
                decision_by_user_id = %s, decision_note = %s, decided_at = %s
            WHERE id = %s
            """,
            (user["id"], body.decision_note, utc_now_iso(), visit_id),
        )
        if visit["visitor_user_id"]:
            note_suffix = f" Note: {body.decision_note}" if body.decision_note else ""
            _notify(
                conn,
                visit["visitor_user_id"],
                visit_id,
                "Visit request rejected",
                f"Your request to meet {visit['employee_name']} on {visit['visit_date']} was rejected.{note_suffix}",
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
                decision_by_user_id = %s, decision_note = %s, decided_at = %s
            WHERE id = %s
            """,
            (user["id"], body.decision_note, now, visit_id),
        )
        conn.execute(
            "UPDATE qr_passes SET revoked_at = %s WHERE visit_id = %s AND revoked_at IS NULL",
            (now, visit_id),
        )
        if visit["visitor_user_id"]:
            _notify(
                conn,
                visit["visitor_user_id"],
                visit_id,
                "Visit cancelled",
                f"Your visit with {visit['employee_name']} on {visit['visit_date']} has been cancelled and the QR pass revoked.",
            )
        updated = _get_visit_with_joins(conn, visit_id)
    return dict(updated)


@app.post("/api/visits/{visit_id}/qr/reissue")
def reissue_qr(visit_id: int, user: dict = Depends(require_roles("admin", "employee"))):
    """Rotate pass_nonce + token_hash for an approved visit (immediately invalidating any previous QR code)."""
    with get_db() as conn:
        visit = _get_visit_with_joins(conn, visit_id)
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        _check_visit_decision_access(visit, user)
        if visit["approval_status"] != "approved" or visit["visit_status"] in ("cancelled", "checked_out"):
            raise HTTPException(status_code=409, detail="QR pass can only be issued for active approved visits")

        qr_info = _issue_or_rotate_qr(conn, visit_id)
        if visit["visitor_user_id"]:
            _notify(
                conn,
                visit["visitor_user_id"],
                visit_id,
                "QR pass reissued",
                f"A new QR pass was issued for your visit on {visit['visit_date']}. Your previous pass is no longer valid.",
            )
    return {"qr_pass": qr_info}


# ---------------------------------------------------------------------------
# Gate QR Scanning & Audit Trail
# ---------------------------------------------------------------------------
@app.post("/api/scans")
def scan_qr_pass(body: ScanRequest, user: dict = Depends(require_roles("security", "admin"))):
    """Validate a raw QR token by SHA-256 hash and record every allowed OR denied attempt."""
    token_hash = hash_qr_token(body.token)
    now_utc = datetime.now(timezone.utc)
    now_str = now_utc.strftime("%Y-%m-%d %H:%M:%S")

    with get_db() as conn:
        row = conn.execute(
            """
            SELECT qp.id AS qr_pass_id, qp.expires_at, qp.revoked_at,
                   v.id AS visit_id, v.approval_status, v.visit_status, v.visit_date,
                   vis.name AS visitor_name, vis.organization AS visitor_organization,
                   vis.user_id AS visitor_user_id,
                   e.name AS employee_name, e.user_id AS employee_user_id,
                   d.name AS department_name
            FROM qr_passes qp
            JOIN visits v ON v.id = qp.visit_id
            JOIN visitors vis ON vis.id = v.visitor_id
            JOIN employees e ON e.id = v.employee_id
            JOIN departments d ON d.id = e.department_id
            WHERE qp.token_hash = %s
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
            elif _parse_utc(row["expires_at"]) <= now_utc:
                reason = "QR pass has expired"
            elif row["approval_status"] != "approved" or row["visit_status"] == "cancelled":
                reason = "Visit is not approved or has been cancelled"
            elif body.event_type == "entry" and row["visit_status"] == "scheduled":
                cur = conn.execute(
                    """
                    UPDATE visits
                    SET visit_status = 'checked_in', checked_in_at = %s
                    WHERE id = %s AND visit_status = 'scheduled'
                    """,
                    (now_str, row["visit_id"]),
                )
                if cur.rowcount == 1:
                    result = "allowed"
                    reason = "Entry permitted"
                    _notify(
                        conn,
                        row["employee_user_id"],
                        row["visit_id"],
                        "Visitor checked in",
                        f"{row['visitor_name']} entered via {body.gate_name or 'Main Gate'}.",
                    )
                    if row["visitor_user_id"]:
                        _notify(
                            conn,
                            row["visitor_user_id"],
                            row["visit_id"],
                            "Checked in",
                            f"Entry recorded at {body.gate_name or 'Main Gate'}.",
                        )
                else:
                    reason = "Visitor status changed concurrently — scan denied"
            elif body.event_type == "entry" and row["visit_status"] == "checked_in":
                reason = "Visitor is already checked in"
            elif body.event_type == "entry" and row["visit_status"] == "checked_out":
                reason = "Visit already completed (checked out)"
            elif body.event_type == "exit" and row["visit_status"] == "checked_in":
                cur = conn.execute(
                    """
                    UPDATE visits
                    SET visit_status = 'checked_out', checked_out_at = %s
                    WHERE id = %s AND visit_status = 'checked_in'
                    """,
                    (now_str, row["visit_id"]),
                )
                if cur.rowcount == 1:
                    result = "allowed"
                    reason = "Exit recorded"
                    _notify(
                        conn,
                        row["employee_user_id"],
                        row["visit_id"],
                        "Visitor checked out",
                        f"{row['visitor_name']} exited via {body.gate_name or 'Main Gate'}.",
                    )
                    if row["visitor_user_id"]:
                        _notify(
                            conn,
                            row["visitor_user_id"],
                            row["visit_id"],
                            "Checked out",
                            f"Exit recorded at {body.gate_name or 'Main Gate'}.",
                        )
                else:
                    reason = "Visitor status changed concurrently — scan denied"
            elif body.event_type == "exit" and row["visit_status"] != "checked_in":
                reason = f"Cannot exit when visit status is '{row['visit_status']}'"

        scan_id = _insert_id(
            conn,
            """
            INSERT INTO scan_events (qr_pass_id, scanned_by_user_id, event_type, result, reason, gate_name, scanned_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (qr_pass_id, user["id"], body.event_type, result, reason, body.gate_name, now_str),
        )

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
def list_employees_availability(user: dict = Depends(require_roles("admin", "employee", "security"))):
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
        emp = conn.execute("SELECT id, name FROM employees WHERE id = %s", (target_employee_id,)).fetchone()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found")

        conn.execute(
            "UPDATE employees SET current_availability = %s WHERE id = %s",
            (body.status, target_employee_id),
        )
        log_id = _insert_id(
            conn,
            """
            INSERT INTO availability_logs (employee_id, changed_by_user_id, status, reason, effective_until)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (target_employee_id, user["id"], body.status, body.reason, body.effective_until),
        )
        created = conn.execute(
            """
            SELECT al.*, e.name AS employee_name, e.employee_code, u.full_name AS changed_by_name
            FROM availability_logs al
            JOIN employees e ON e.id = al.employee_id
            JOIN users u ON u.id = al.changed_by_user_id
            WHERE al.id = %s
            """,
            (log_id,),
        ).fetchone()
    return dict(created)


@app.get("/api/availability/logs")
def list_availability_logs(user: dict = Depends(require_roles("admin", "employee", "security"))):
    with get_db() as conn:
        if user["role"] == "employee":
            rows = conn.execute(
                """
                SELECT al.*, e.name AS employee_name, e.employee_code, u.full_name AS changed_by_name
                FROM availability_logs al
                JOIN employees e ON e.id = al.employee_id
                JOIN users u ON u.id = al.changed_by_user_id
                WHERE al.employee_id = %s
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
            "SELECT * FROM notifications WHERE user_id = %s ORDER BY id DESC LIMIT 100",
            (user["id"],),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/notifications/{notification_id}/read")
def mark_notification_read(notification_id: int, user: dict = Depends(get_current_user)):
    with get_db() as conn:
        row = conn.execute(
            "UPDATE notifications SET is_read = 1 WHERE id = %s AND user_id = %s RETURNING id",
            (notification_id, user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Notification not found")
    return {"id": notification_id, "is_read": 1}


@app.post("/api/notifications/read-all")
def mark_all_notifications_read(user: dict = Depends(get_current_user)):
    with get_db() as conn:
        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = %s AND is_read = 0", (user["id"],))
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
            dept_id = _insert_id(
                conn,
                "INSERT INTO departments (name, code, location) VALUES (%s, %s, %s) RETURNING id",
                (body.name.strip(), body.code.strip().upper(), body.location),
            )
            row = conn.execute("SELECT * FROM departments WHERE id = %s", (dept_id,)).fetchone()
        return dict(row)
    except Exception as exc:
        if is_unique_violation(exc):
            raise HTTPException(status_code=409, detail="Department name or code already exists")
        raise


@app.post("/api/admin/employees", status_code=status.HTTP_201_CREATED)
def create_employee(body: EmployeeCreate, user: dict = Depends(require_roles("admin"))):
    try:
        with get_db() as conn:
            dept = conn.execute("SELECT id FROM departments WHERE id = %s", (body.department_id,)).fetchone()
            if not dept:
                raise HTTPException(status_code=404, detail="Department not found")

            new_user_id = _insert_id(
                conn,
                "INSERT INTO users (email, password_hash, full_name, role) VALUES (%s, %s, %s, 'employee') RETURNING id",
                (body.email.strip().lower(), hash_password(body.password), body.full_name.strip()),
            )
            emp_id = _insert_id(
                conn,
                """
                INSERT INTO employees (user_id, department_id, employee_code, name, designation)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (new_user_id, body.department_id, body.employee_code.strip().upper(), body.full_name.strip(), body.designation.strip()),
            )
            conn.execute(
                "INSERT INTO availability_logs (employee_id, changed_by_user_id, status, reason) VALUES (%s, %s, 'available', 'Account created')",
                (emp_id, user["id"]),
            )
            row = conn.execute(
                """
                SELECT e.*, u.email, d.name AS department_name, d.code AS department_code
                FROM employees e
                JOIN users u ON u.id = e.user_id
                JOIN departments d ON d.id = e.department_id
                WHERE e.id = %s
                """,
                (emp_id,),
            ).fetchone()
        return dict(row)
    except HTTPException:
        raise
    except Exception as exc:
        if is_unique_violation(exc):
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
            new_id = _insert_id(
                conn,
                "INSERT INTO users (email, password_hash, full_name, role) VALUES (%s, %s, %s, %s) RETURNING id",
                (body.email.strip().lower(), hash_password(body.password), body.full_name.strip(), body.role),
            )
            row = conn.execute(
                "SELECT id, email, full_name, role, is_active, created_at FROM users WHERE id = %s",
                (new_id,),
            ).fetchone()
        return dict(row)
    except Exception as exc:
        if is_unique_violation(exc):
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
