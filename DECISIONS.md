# Architecture & Design Decisions — VMS (SAIL Project)

This document records every key design decision made while turning the initial 9-table Visitor Management System (VMS) database proposal into a working application, along with **why** each choice was made and what trade-offs it carries.

---

## 1. Feedback & Refinements on the Initial 9-Table Schema

Your initial 9-entity normalization (`users`, `departments`, `employees`, `visitors`, `visits`, `availability_logs`, `qr_passes`, `scan_events`, `notifications`) is well-structured and avoids duplication cleanly. We kept **all 9 tables** and added the following targeted refinements before writing code:

| # | Area | Decision | Why |
|---|------|----------|-----|
| 1.1 | `users` | Added `full_name` and `is_active` | Security personnel and admins also log in via `users` but do not have rows in `employees`. `full_name` displays them cleanly without fake employee rows. `is_active` lets admins disable accounts without breaking historical `FOREIGN KEY` references in `scan_events` or `availability_logs`. |
| 1.2 | `departments` | Added `code` (`UNIQUE`) and `location` | Short department codes (e.g., `IT`, `HR`, `OPS`, `SAF`) make reports and UI badges readable and uniquely identify departments alongside `name`. |
| 1.3 | `employees` | Enforced `UNIQUE(user_id)` and added `employee_code` + `current_availability` | `UNIQUE(user_id)` enforces a strict **1-to-1** relationship between a login account and an employee profile (without it, the DB would accidentally allow 1-to-many). `current_availability` avoids expensive `ORDER BY created_at DESC LIMIT 1` subqueries on every visit form, while `availability_logs` preserves the full immutable history (both are updated in a single SQLite transaction). |
| 1.4 | `visitors` | Made `phone` `UNIQUE`, `email` nullable, and added optional masked ID fields (`id_proof_type`, `id_proof_last4`) | Returning visitors are deduplicated automatically by phone number instead of creating duplicate visitor rows on every visit. Walk-in visitors may not always have an email. Storing only the **last 4 characters** of an ID avoids holding raw sensitive PII. |
| 1.5 | `visits` | Kept `approval_status` and `visit_status` separate; added `decision_by_user_id`, `decision_note`, `decided_at`, `checked_in_at`, `checked_out_at` | Keeping approval separate from physical presence prevents ambiguous statuses (e.g., knowing whether a cancelled visit was ever approved). Recording who approved/rejected and when check-in/out occurred gives instant auditability and dashboard metrics. |
| 1.6 | `availability_logs` | Added `changed_by_user_id`, `reason`, and optional `effective_until` | Both the employee and an admin may update availability. Tracking who changed it and why prevents disputes when a visitor request is delayed. |
| 1.7 | `qr_passes` | Stored only `token_hash` (SHA-256), never the raw token; enforced `UNIQUE(visit_id)` and `CHECK(expires_at > generated_at)` | If the database file is ever leaked, attackers cannot reconstruct usable QR passes from SHA-256 hashes. `CHECK(expires_at > generated_at)` blocks invalid passes at the DB level. |
| 1.8 | `scan_events` | Made `qr_pass_id` **nullable** and added `reason` and `gate_name` | If someone presents a forged, corrupted, or unknown QR code at the gate, there is no matching row in `qr_passes`. Allowing `qr_pass_id` to be `NULL` lets security still log that failed scan as `result = 'denied'` for a complete security audit trail. |
| 1.9 | `notifications` | Made `visit_id` **nullable** and added `title` | Allows both visit-specific alerts (new request, approved, rejected, check-in) and general system/availability notices to live in the same table. |

### Delete Policies (`ON DELETE`)
- **`RESTRICT`** on core business history (`users` ← `employees`, `departments` ← `employees`, `visitors` ← `visits`, `employees` ← `visits`, `visits` ← `qr_passes`, `qr_passes` ← `scan_events`, `users` ← `scan_events`): prevents accidentally wiping audit trails or past visits.
- **`SET NULL`** on `visits.decision_by_user_id`: preserves the visit record even if the deciding user record were ever removed.
- **`CASCADE`** on dependent log/inbox records (`employees` ← `availability_logs`, `users` ← `notifications`, `visits` ← `notifications`): keeps clean child lifecycle if a disposable record is deleted in testing.

---

## 2. Stack & Architecture Decisions

| Decision | Choice | Why |
|----------|--------|-----|
| Backend framework | **Python + FastAPI** | Very concise, readable code with automatic input validation via Pydantic and interactive API documentation out of the box at `/docs` — ideal for demos and mentor reviews. |
| Database | **SQLite** with raw SQL (`schema.sql`) | Zero external server installation required. Using plain SQL (`schema.sql`) instead of a heavy ORM lets you inspect and explain every `PRIMARY KEY`, `FOREIGN KEY`, `UNIQUE`, `CHECK`, and `INDEX` directly. The DDL is kept standard so migrating to PostgreSQL later requires only minimal type changes (`INTEGER PRIMARY KEY AUTOINCREMENT` → `SERIAL` / `GENERATED ALWAYS AS IDENTITY`). |
| Foreign key enforcement | `PRAGMA foreign_keys = ON` on **every** connection | SQLite disables foreign key enforcement by default. Enabling it on every connection guarantees real referential integrity (invalid IDs are rejected by the DB itself, not just Python code). |
| Frontend framework | **React + Vite** (`frontend/`) | Clean, modular SPA separated from the API. Vite proxies `/api` to `http://localhost:8000` in development, eliminating CORS headaches during local dev while keeping code easy to navigate. |
| Routing in React | Simple state-based tab navigation in `App.jsx` | Avoids extra routing library boilerplate and keeps the entire frontend under a handful of small, readable files. |
| Styling | Single `styles.css` with CSS custom properties | Easy to read and tweak without Tailwind/build-plugin complexity. Clean light theme with SAIL-inspired steel-blue accent (`#0b4f8a`). |

---

## 3. Security & Correctness Decisions

| Decision | Choice | Why |
|----------|--------|-----|
| Password hashing | Python stdlib `hashlib.pbkdf2_hmac` (SHA-256, 100k iterations, random 16-byte salt) | Zero fragile native dependencies (no C++ compiler or `bcrypt` wheel issues on Windows) while still using salted, slow cryptographic password hashing and `hmac.compare_digest` to prevent timing attacks. |
| Session authentication | Signed JWT (`HS256`, `PyJWT`) with `sub`, `role`, and `exp` | Stateless and standard. Every protected endpoint validates the token signature, checks `users.is_active = 1` in SQLite, and enforces role access via a reusable `require_roles(...)` dependency. |
| Secret configuration | Environment variables (`VMS_SECRET_KEY`, `VMS_DB_PATH`, `VMS_QR_TTL_HOURS`) with safe local-dev defaults | Lets developers run immediately with zero `.env` setup while allowing production deployments to override secrets securely. |
| QR pass token lifecycle | Random 24-byte URL-safe token (`secrets.token_urlsafe(24)`), stored only as SHA-256 hex digest (`token_hash`) | The raw token is returned once when a pass is issued (or reissued by the host/admin). Reissuing a pass generates a new random token and updates `token_hash`, immediately invalidating the previous QR code. |
| Entry/exit scan state rules | Strict server-side state machine inside `POST /api/scans` | Prevents double check-ins (`already checked in`), exits before entry (`visitor has not checked in`), expired/revoked passes, and unapproved/cancelled visits. Every scan attempt — allowed **or** denied — writes an immutable row to `scan_events`. |
| Transaction atomicity | Single SQLite `with get_db() as conn:` block for multi-table updates | Updating `employees.current_availability` + inserting `availability_logs`, or approving a visit + issuing `qr_passes` + inserting `notifications`, either **all succeed together** or **all roll back**. |
| Role-based access control | `admin`, `employee`, `security` + public visitor request form | Matches the real workflow: visitors don't need accounts just to request a visit; employees manage their *own* visits and availability; security scans QR passes and views the gate audit trail; admins manage departments, employees, users, and oversee all records. |

---

## 4. Database Constraints & Indexes Summary

- **Foreign key enforcement:** `PRAGMA foreign_keys = ON` on every connection.
- **Uniqueness:** `users.email`, `departments.name`, `departments.code`, `employees.user_id`, `employees.employee_code`, `visitors.phone`, `qr_passes.visit_id`, `qr_passes.token_hash`.
- **Domain `CHECK` constraints:**
  - `users.role IN ('admin', 'employee', 'security')`
  - `users.is_active IN (0, 1)`
  - `employees.current_availability IN ('available', 'busy', 'on_leave', 'unavailable')`
  - `availability_logs.status IN ('available', 'busy', 'on_leave', 'unavailable')`
  - `visits.approval_status IN ('pending', 'approved', 'rejected', 'cancelled')`
  - `visits.visit_status IN ('scheduled', 'checked_in', 'checked_out', 'expired', 'cancelled')`
  - `qr_passes.expires_at > generated_at`
  - `scan_events.event_type IN ('entry', 'exit')`
  - `scan_events.result IN ('allowed', 'denied')`
  - `notifications.is_read IN (0, 1)`
- **Indexes:** Added on frequently joined/filtered foreign keys and dates (`employees.department_id`, `visits.visitor_id`, `visits.employee_id`, `visits.visit_date`, `visits.approval_status`, `availability_logs.employee_id`, `scan_events.qr_pass_id`, `scan_events.scanned_at`, `notifications(user_id, is_read)`).

---

## 5. Known Simplifications & Future Production Upgrades

1. **One `qr_passes` row per visit (`UNIQUE(visit_id)`):** Reissuing a pass rotates `token_hash` and resets `revoked_at` in place. For full cryptographic history of every previously issued pass per visit, drop `UNIQUE(visit_id)` and use a partial unique index `WHERE revoked_at IS NULL` (supported in SQLite and PostgreSQL).
2. **Email/SMS delivery:** Notifications are currently stored in-app in the `notifications` table. An async worker can hook into the same rows to send SMS/email alerts or deliver the visitor's QR pass externally.
3. **Database engine:** Moving to PostgreSQL for multi-instance deployment requires replacing `sqlite3` with `psycopg` / SQLAlchemy, changing `INTEGER PRIMARY KEY AUTOINCREMENT` to `BIGSERIAL`, and setting proper connection pooling.
4. **QR camera scanning:** The Scanner page supports instant token paste/typing (great for handheld USB QR scanners that act like keyboards and for easy demos) plus optional browser `BarcodeDetector` camera scanning when supported by the browser. For older browsers, a library like `html5-qrcode` can be plugged in directly.
5. **Rate limiting & HTTPS:** Public visitor request submission (`POST /api/public/visits`) and login (`POST /api/auth/login`) should sit behind TLS and rate limiting (e.g., nginx or `slowapi`) in production.
