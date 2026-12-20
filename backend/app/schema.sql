-- Visitor Management System (SAIL Project)
-- Relational Schema: 9 normalized tables with PK, FK, UNIQUE, CHECK, and indexes.
-- Note: SQLite requires `PRAGMA foreign_keys = ON;` per connection.

-- 1. Users: login accounts and roles for staff and visitors accessing the app
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    full_name     TEXT    NOT NULL,
    role          TEXT    NOT NULL CHECK (role IN ('admin', 'employee', 'security', 'visitor')),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 2. Departments: organizational units (1 department -> many employees)
CREATE TABLE IF NOT EXISTS departments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    code       TEXT NOT NULL UNIQUE,
    location   TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 3. Employees: profile linked 1-to-1 with users, and N-to-1 with departments
CREATE TABLE IF NOT EXISTS employees (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id              INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE RESTRICT,
    department_id        INTEGER NOT NULL REFERENCES departments(id) ON DELETE RESTRICT,
    employee_code        TEXT    NOT NULL UNIQUE,
    name                 TEXT    NOT NULL,
    designation          TEXT    NOT NULL,
    current_availability TEXT    NOT NULL DEFAULT 'available'
                                 CHECK (current_availability IN ('available', 'busy', 'on_leave', 'unavailable')),
    created_at           TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 4. Visitors: deduplicated by unique phone number; optionally linked 1-to-1 with a visitor user account
CREATE TABLE IF NOT EXISTS visitors (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER UNIQUE REFERENCES users(id) ON DELETE RESTRICT,
    name           TEXT    NOT NULL,
    phone          TEXT    NOT NULL UNIQUE,
    email          TEXT,
    organization   TEXT,
    id_proof_type  TEXT CHECK (
        id_proof_type IS NULL OR
        id_proof_type IN ('aadhaar_last4', 'pan', 'driving_license', 'passport', 'company_id')
    ),
    id_proof_last4 TEXT,
    created_at     TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 5. Visits: central table linking a visitor and the host employee
CREATE TABLE IF NOT EXISTS visits (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    visitor_id          INTEGER NOT NULL REFERENCES visitors(id) ON DELETE RESTRICT,
    employee_id         INTEGER NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    purpose             TEXT    NOT NULL,
    visit_date          TEXT    NOT NULL, -- ISO date YYYY-MM-DD
    expected_time       TEXT,             -- HH:MM
    approval_status     TEXT    NOT NULL DEFAULT 'pending'
                                CHECK (approval_status IN ('pending', 'approved', 'rejected', 'cancelled')),
    visit_status        TEXT    NOT NULL DEFAULT 'scheduled'
                                CHECK (visit_status IN ('scheduled', 'checked_in', 'checked_out', 'expired', 'cancelled')),
    decision_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    decision_note       TEXT,
    decided_at          TEXT,
    checked_in_at       TEXT,
    checked_out_at      TEXT,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 6. Availability Logs: immutable history of employee availability changes
CREATE TABLE IF NOT EXISTS availability_logs (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id        INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    changed_by_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    status             TEXT    NOT NULL CHECK (status IN ('available', 'busy', 'on_leave', 'unavailable')),
    reason             TEXT,
    effective_from     TEXT    NOT NULL DEFAULT (datetime('now')),
    effective_until    TEXT,
    created_at         TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 7. QR Passes: issued for approved visits; stores SHA-256 token hash + HMAC pass_nonce (never raw token)
CREATE TABLE IF NOT EXISTS qr_passes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_id     INTEGER NOT NULL UNIQUE REFERENCES visits(id) ON DELETE RESTRICT,
    token_hash   TEXT    NOT NULL UNIQUE,
    pass_nonce   TEXT,
    generated_at TEXT    NOT NULL DEFAULT (datetime('now')),
    expires_at   TEXT    NOT NULL,
    revoked_at   TEXT,
    CHECK (expires_at > generated_at)
);

-- 8. Scan Events: gate audit trail (qr_pass_id nullable to log unknown/forged scans)
CREATE TABLE IF NOT EXISTS scan_events (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    qr_pass_id         INTEGER REFERENCES qr_passes(id) ON DELETE RESTRICT,
    scanned_by_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    event_type         TEXT    NOT NULL CHECK (event_type IN ('entry', 'exit')),
    result             TEXT    NOT NULL CHECK (result IN ('allowed', 'denied')),
    reason             TEXT,
    gate_name          TEXT,
    scanned_at         TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 9. Notifications: user alerts optionally linked to a specific visit
CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    visit_id   INTEGER REFERENCES visits(id) ON DELETE CASCADE,
    title      TEXT    NOT NULL,
    message    TEXT    NOT NULL,
    is_read    INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- Indexes for foreign keys and frequent filters
CREATE INDEX IF NOT EXISTS idx_employees_department_id ON employees(department_id);
CREATE INDEX IF NOT EXISTS idx_visitors_user_id ON visitors(user_id);
CREATE INDEX IF NOT EXISTS idx_visits_visitor_id ON visits(visitor_id);
CREATE INDEX IF NOT EXISTS idx_visits_employee_id ON visits(employee_id);
CREATE INDEX IF NOT EXISTS idx_visits_visit_date ON visits(visit_date);
CREATE INDEX IF NOT EXISTS idx_visits_approval_status ON visits(approval_status);
CREATE INDEX IF NOT EXISTS idx_availability_logs_employee_id ON availability_logs(employee_id);
CREATE INDEX IF NOT EXISTS idx_scan_events_qr_pass_id ON scan_events(qr_pass_id);
CREATE INDEX IF NOT EXISTS idx_scan_events_scanned_at ON scan_events(scanned_at);
CREATE INDEX IF NOT EXISTS idx_notifications_user_id_is_read ON notifications(user_id, is_read);
