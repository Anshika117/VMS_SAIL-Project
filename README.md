# SAIL Visitor Management System (VMS)

A full-stack, role-based **Visitor Management System** developed for the SAIL internship using **React + Vite**, **Python + FastAPI**, **Supabase PostgreSQL**, **JWT authentication**, and **HMAC-SHA256 QR pass security**, built around a normalized **9-table relational database**.

> Detailed architectural and database design rationale is recorded in [DECISIONS.md](./DECISIONS.md).

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Problem Statement & Objectives](#2-problem-statement--objectives)
3. [Features & User Roles](#3-features--user-roles)
4. [Technology Stack](#4-technology-stack)
5. [Overall System Architecture](#5-overall-system-architecture)
6. [Five-Layer Architecture](#6-five-layer-architecture)
7. [Entity-Relationship (ER) Diagram](#7-entity-relationship-er-diagram)
8. [Primary Keys, Foreign Keys & Relationships](#8-primary-keys-foreign-keys--relationships)
9. [Database Table Explanations](#9-database-table-explanations)
10. [Workflow Diagrams (Visitor, Employee, Security, Admin)](#10-workflow-diagrams)
11. [QR Generation & Verification Sequence Diagram](#11-qr-generation--verification-sequence-diagram)
12. [Authentication & Role-Based Access Control (RBAC)](#12-authentication--role-based-access-control-rbac)
13. [API Overview](#13-api-overview)
14. [Supabase PostgreSQL Integration](#14-supabase-postgresql-integration)
15. [Project Folder Structure](#15-project-folder-structure)
16. [Prerequisites & Installation](#16-prerequisites--installation)
17. [Local Setup (Backend & Frontend)](#17-local-setup)
18. [Environment Variables](#18-environment-variables)
19. [Testing Instructions & Results](#19-testing-instructions--results)
20. [Deployment (Render + Vercel + Supabase)](#20-deployment-render--vercel--supabase)
21. [Security Considerations](#21-security-considerations)
22. [Future Scope & Conclusion](#22-future-scope--conclusion)

---

## 1. Project Overview

The **SAIL Visitor Management System (VMS)** digitises the complete visitor lifecycle across four distinct roles — **Visitor**, **Employee (Host)**, **Security**, and **Admin**. Visitors register or submit visit requests online, host employees receive notifications and approve/reject requests, approved visits automatically unlock a secure, time-limited QR pass in the visitor's own portal, and security personnel scan the QR code at the gate to record entry and exit with a complete audit trail.

---

## 2. Problem Statement & Objectives

### Problem Statement
Traditional paper-based visitor registers at industrial plants suffer from:
- Slow, manual entry and verification at security gates.
- No real-time visibility into host employee availability or approval status.
- Risk of forged, reused, or unrevoked paper passes.
- Duplicate visitor records and difficulty auditing historical entries/exits.

### Objectives
- Design a **normalized 9-table relational database** enforcing real referential integrity (`PRIMARY KEY`, `FOREIGN KEY`, `UNIQUE`, `CHECK`, indexes).
- Provide dedicated portals for **Visitor**, **Employee**, **Security**, and **Admin** with strict backend RBAC.
- Issue **cryptographically protected QR passes** without storing raw QR tokens in plaintext in the database.
- Maintain an immutable **gate scan audit trail** (`scan_events`), including denied and unknown/forged attempts.
- Host the database on **Supabase PostgreSQL** with clean, environment-driven configuration.

---

## 3. Features & User Roles

| Role | Key Capabilities |
|------|------------------|
| **Visitor** | Self-register & log in (via email or phone); submit visit requests linked to their account; track `pending` / `approved` / `rejected` (with `decision_note`) / `cancelled` requests; automatically view, download PNG, or print approved QR passes; receive in-app notifications. |
| **Employee (Host)** | View visit requests assigned to them; update availability (`available`, `busy`, `on_leave`, `unavailable`) with history logged in `availability_logs`; approve (generates QR pass) or reject requests; view/copy/print/download QR pass; reissue passes (invalidating prior QR); cancel visits (revoking pass); receive notifications. |
| **Security** | Verify QR passes via webcam (`jsQR`), uploaded QR PNG image (`jsQR`), or manual/USB token reader; record **Entry** and **Exit**; reject invalid, revoked, expired, cancelled, duplicate-entry, or post-exit tokens; view full `scan_events` audit trail; view registered visitors & host availability. |
| **Admin** | Create and view departments; create employees (user login + employee profile + initial availability log atomically); create and view staff accounts; view visitors (with visit counts) and cross-department visits; override visit approvals/cancellations; view scan audit trail and availability logs. |

A **public quick-request form** (`POST /api/public/visits`) is also available for unauthenticated submissions (never returning QR tokens and never overwriting registered visitor accounts).

---

## 4. Technology Stack

| Layer | Technology |
|-------|------------|
| **Frontend** | React 18, Vite 6, plain CSS (`styles.css`), `jsQR` (webcam & image QR decoding) |
| **Backend** | Python 3.13, FastAPI, Pydantic v2, Uvicorn |
| **Database** | Supabase PostgreSQL (`psycopg` v3 binary driver) — with local SQLite fallback when `DATABASE_URL` is unset and `VMS_REQUIRE_POSTGRES` is not enabled |
| **Authentication** | Stateless JWT (`PyJWT`, HS256) + stdlib `PBKDF2-HMAC-SHA256` salted password hashing |
| **QR Security** | `qrcode[pil]` PNG rendering + `HMAC-SHA256` derivation (`VMS_QR_SECRET_KEY` + `pass_nonce`) + `SHA-256` `token_hash` |
| **Config & Testing** | `python-dotenv`, `pytest`, FastAPI `TestClient` (`httpx`) |

---

## 5. Overall System Architecture

```mermaid
flowchart LR
    Visitor["Visitor Browser (React SPA)"]
    Staff["Employee / Security / Admin Browser"]
    Vercel["Vercel Hosting (frontend/dist)"]
    Render["Render Web Service (FastAPI + Uvicorn)"]
    Supabase["Supabase PostgreSQL (9 Tables)"]

    Visitor --> Vercel
    Staff --> Vercel
    Vercel -->|"HTTPS / REST JSON + Bearer JWT"| Render
    Render -->|"psycopg v3 (TLS / sslmode)"| Supabase
```

In local development, Vite proxies `/api/*` requests directly to `http://127.0.0.1:8000`. In production, `VITE_API_BASE_URL` points the built frontend at the deployed Render backend, and `VMS_CORS_ORIGINS` restricts cross-origin access to the deployed Vercel domain.

---

## 6. Five-Layer Architecture

```mermaid
flowchart TB
    L1["1. Presentation Layer — React + Vite SPA (Pages, Layout, QrModal, jsQR Scanner)"]
    L2["2. API Gateway & Routing Layer — FastAPI Endpoints & Pydantic Validation (main.py)"]
    L3["3. Security & RBAC Layer — JWT Bearer Auth, require_roles, PBKDF2, HMAC-SHA256 (deps.py, security.py)"]
    L4["4. Business Logic & Data Access Layer — Transactional SQL, QR Lifecycle, State Rules (main.py, database.py)"]
    L5["5. Persistence Layer — Supabase PostgreSQL (schema_postgres.sql, 9 Normalized Tables)"]

    L1 --> L2 --> L3 --> L4 --> L5
```

---

## 7. Entity-Relationship (ER) Diagram

Generated directly from [backend/app/schema_postgres.sql](./backend/app/schema_postgres.sql):

```mermaid
erDiagram
    users ||--o| employees : "1-to-1 (optional)"
    users ||--o| visitors : "1-to-1 (optional)"
    departments ||--o{ employees : "1-to-many"
    visitors ||--o{ visits : "1-to-many"
    employees ||--o{ visits : "1-to-many"
    users ||--o{ visits : "decides (SET NULL)"
    employees ||--o{ availability_logs : "1-to-many (CASCADE)"
    users ||--o{ availability_logs : "changes (RESTRICT)"
    visits ||--o| qr_passes : "1-to-1"
    qr_passes ||--o{ scan_events : "1-to-many (nullable FK)"
    users ||--o{ scan_events : "scans (RESTRICT)"
    users ||--o{ notifications : "receives (CASCADE)"
    visits ||--o{ notifications : "relates to (nullable FK)"

    users {
        INTEGER id PK
        TEXT email UK
        TEXT password_hash
        TEXT full_name
        TEXT role
        INTEGER is_active
        TIMESTAMPTZ created_at
    }

    departments {
        INTEGER id PK
        TEXT name UK
        TEXT code UK
        TEXT location
        TIMESTAMPTZ created_at
    }

    employees {
        INTEGER id PK
        INTEGER user_id FK, UK
        INTEGER department_id FK
        TEXT employee_code UK
        TEXT name
        TEXT designation
        TEXT current_availability
        TIMESTAMPTZ created_at
    }

    visitors {
        INTEGER id PK
        INTEGER user_id FK, UK
        TEXT name
        TEXT phone UK
        TEXT email
        TEXT organization
        TEXT id_proof_type
        TEXT id_proof_last4
        TIMESTAMPTZ created_at
    }

    visits {
        INTEGER id PK
        INTEGER visitor_id FK
        INTEGER employee_id FK
        TEXT purpose
        TEXT visit_date
        TEXT expected_time
        TEXT approval_status
        TEXT visit_status
        INTEGER decision_by_user_id FK
        TEXT decision_note
        TIMESTAMPTZ decided_at
        TIMESTAMPTZ checked_in_at
        TIMESTAMPTZ checked_out_at
        TIMESTAMPTZ created_at
    }

    availability_logs {
        INTEGER id PK
        INTEGER employee_id FK
        INTEGER changed_by_user_id FK
        TEXT status
        TEXT reason
        TIMESTAMPTZ effective_from
        TEXT effective_until
        TIMESTAMPTZ created_at
    }

    qr_passes {
        INTEGER id PK
        INTEGER visit_id FK, UK
        TEXT token_hash UK
        TEXT pass_nonce
        TIMESTAMPTZ generated_at
        TIMESTAMPTZ expires_at
        TIMESTAMPTZ revoked_at
    }

    scan_events {
        INTEGER id PK
        INTEGER qr_pass_id FK
        INTEGER scanned_by_user_id FK
        TEXT event_type
        TEXT result
        TEXT reason
        TEXT gate_name
        TIMESTAMPTZ scanned_at
    }

    notifications {
        INTEGER id PK
        INTEGER user_id FK
        INTEGER visit_id FK
        TEXT title
        TEXT message
        INTEGER is_read
        TIMESTAMPTZ created_at
    }
```

---

## 8. Primary Keys, Foreign Keys & Relationships

Every table uses `INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY` (`id`).

| Child Table | Foreign Key Column | References | Cardinality | `ON DELETE` | Constraint Purpose |
|-------------|-------------------|------------|-------------|-------------|--------------------|
| `employees` | `user_id` | `users(id)` | 1-to-1 (`UNIQUE`) | `RESTRICT` | One login account maps to at most one employee profile. |
| `employees` | `department_id` | `departments(id)` | N-to-1 | `RESTRICT` | Prevents deleting a department that still has employees. |
| `visitors` | `user_id` | `users(id)` | 1-to-1 (`UNIQUE`, nullable) | `RESTRICT` | Optionally links a visitor account without forcing walk-ins to register. |
| `visits` | `visitor_id` | `visitors(id)` | N-to-1 | `RESTRICT` | Preserves visit history for each visitor. |
| `visits` | `employee_id` | `employees(id)` | N-to-1 | `RESTRICT` | Connects every visit to its host employee. |
| `visits` | `decision_by_user_id` | `users(id)` | N-to-1 (nullable) | `SET NULL` | Tracks who approved/rejected/cancelled while surviving user removal. |
| `availability_logs` | `employee_id` | `employees(id)` | N-to-1 | `CASCADE` | Stores full history of availability changes for an employee. |
| `availability_logs` | `changed_by_user_id` | `users(id)` | N-to-1 | `RESTRICT` | Records whether the employee or an admin changed status. |
| `qr_passes` | `visit_id` | `visits(id)` | 1-to-1 (`UNIQUE`) | `RESTRICT` | One pass record per visit; rotated in place on reissue. |
| `scan_events` | `qr_pass_id` | `qr_passes(id)` | N-to-1 (nullable) | `RESTRICT` | Nullable so unknown/forged QR scans are still audited as `denied`. |
| `scan_events` | `scanned_by_user_id` | `users(id)` | N-to-1 | `RESTRICT` | Records which security/admin user performed the scan. |
| `notifications` | `user_id` | `users(id)` | N-to-1 | `CASCADE` | Delivers in-app alerts to the target user. |
| `notifications` | `visit_id` | `visits(id)` | N-to-1 (nullable) | `CASCADE` | Optional link allowing both visit alerts and general notices. |

### Key `CHECK` Constraints & Indexes
- **Domain `CHECK`s:** `users.role IN ('admin','employee','security','visitor')`, `is_active IN (0,1)`, `current_availability` / `availability_logs.status IN ('available','busy','on_leave','unavailable')`, `id_proof_type`, `approval_status IN ('pending','approved','rejected','cancelled')`, `visit_status IN ('scheduled','checked_in','checked_out','expired','cancelled')`, `qr_passes.expires_at > generated_at`, `scan_events.event_type IN ('entry','exit')`, `scan_events.result IN ('allowed','denied')`, `notifications.is_read IN (0,1)`.
- **Explicit Indexes (10):** `employees(department_id)`, `visitors(user_id)`, `visits(visitor_id)`, `visits(employee_id)`, `visits(visit_date)`, `visits(approval_status)`, `availability_logs(employee_id)`, `scan_events(qr_pass_id)`, `scan_events(scanned_at)`, `notifications(user_id, is_read)`.

---

## 9. Database Table Explanations

1. **`users`** — Centralized login credentials (`email`, salted `password_hash`), display name (`full_name`), `role` (`admin`, `employee`, `security`, `visitor`), and soft-deactivation flag (`is_active`).
2. **`departments`** — Organizational units with unique `name` and short `code` (e.g., `IT`, `OPS`, `HR`) plus physical `location`.
3. **`employees`** — Staff host profiles linked 1-to-1 to `users` and N-to-1 to `departments`, with `employee_code`, `designation`, and cached `current_availability`.
4. **`visitors`** — Visitor identity profiles deduplicated by normalized unique `phone`, optional masked ID (`id_proof_type`, `id_proof_last4`), and nullable 1-to-1 `user_id` for portal accounts.
5. **`visits`** — Core transaction table connecting `visitors` and `employees`, separating `approval_status` from physical `visit_status`, plus decision and check-in/check-out audit timestamps.
6. **`availability_logs`** — Immutable append-only history of every employee availability change, tracking who made the change and why.
7. **`qr_passes`** — Holds one pass per approved visit with SHA-256 `token_hash`, random `pass_nonce` (for server-side HMAC reconstruction), `generated_at`, `expires_at`, and `revoked_at`.
8. **`scan_events`** — Immutable gate scan log recording both `allowed` and `denied` attempts, event type (`entry`/`exit`), `reason`, `gate_name`, and `scanned_by_user_id`.
9. **`notifications`** — Per-user in-app notifications (new requests, approvals, rejections, cancellations, reissues, check-ins, check-outs) with `is_read` status.

---

## 10. Workflow Diagrams

### Visitor Workflow
```mermaid
flowchart TD
    A["Open Visitor Register / Login"] --> B["Register or Sign in (Email or Phone)"]
    B --> C["Submit Visit Request (Host, Date, Purpose)"]
    C --> D["Visit Saved as Pending + Host Notified"]
    D --> E{"Host Decision"}
    E -->|Pending| F["Shows Pending Approval Message"]
    E -->|Rejected| G["Shows Rejected Status + Decision Note"]
    E -->|Cancelled| H["Shows Cancelled (QR Revoked)"]
    E -->|Approved| I["View / Download / Print QR Pass in Portal"]
```

### Employee Workflow
```mermaid
flowchart TD
    A["Staff Login (Employee)"] --> B["View Assigned Visits & Availability"]
    B --> C{"Action"}
    C --> D["Update Availability (Atomic Log)"]
    C --> E["Approve Request -> Issue QR Pass & Notify Visitor/Security"]
    C --> F["Reject Request (with Decision Note)"]
    C --> G["View / Copy / Print / Reissue QR Pass"]
    C --> H["Cancel Visit -> Revoke Active QR Pass"]
```

### Security Workflow
```mermaid
flowchart TD
    A["Staff Login (Security)"] --> B["Open Gate Scanner"]
    B --> C["Scan QR (Webcam / Upload PNG / USB Reader)"]
    C --> D["POST /api/scans (SHA-256 Hash Lookup)"]
    D --> E{"Valid, Active, Correct State?"}
    E -->|Yes + Entry| F["Set checked_in + Notify Host & Visitor"]
    E -->|Yes + Exit| G["Set checked_out + Notify Host & Visitor"]
    E -->|No| H["Return Denied + Reason"]
    F --> I["Insert Row in scan_events"]
    G --> I
    H --> I
```

### Admin Workflow
```mermaid
flowchart TD
    A["Staff Login (Admin)"] --> B["Admin Dashboard & Cross-Dept Monitoring"]
    B --> C["Create / List Departments"]
    B --> D["Create Employee (User + Profile + Initial Log)"]
    B --> E["Create / List Staff Users"]
    B --> F["View Registered Visitors & Visit Counts"]
    B --> G["Review Scan Audit Trail & Availability Logs"]
    B --> H["Authorized Override on Visits & QR Passes"]
```

---

## 11. QR Generation & Verification Sequence Diagram

```mermaid
sequenceDiagram
    actor V as Visitor
    actor E as Employee
    actor S as Security
    participant API as FastAPI Backend
    participant DB as Supabase PostgreSQL

    E->>API: POST /api/visits/{id}/approve
    API->>API: generate_qr_pass(visit_id)<br/>pass_nonce + HMAC-SHA256(QR_SECRET_KEY) + SHA-256 hash
    API->>DB: UPDATE visits (approved) + INSERT qr_passes (token_hash, pass_nonce)
    API->>DB: INSERT notifications (Security, Host, Visitor)
    API-->>E: Return visit + QR PNG + raw_token

    V->>API: GET /api/visitor/visits/{id}/qr (Bearer JWT)
    API->>DB: Verify visitor_id ownership, approved, not revoked/expired
    API->>API: Recompute raw_token via HMAC-SHA256(QR_SECRET_KEY)<br/>Verify sha256(raw_token) == token_hash
    API-->>V: Return QR PNG + expiry (no raw_token exposed)

    S->>API: POST /api/scans (scanned token, entry/exit)
    API->>API: hash_qr_token(token) (SHA-256)
    API->>DB: Lookup qr_passes by token_hash
    API->>DB: Conditional UPDATE visits (WHERE visit_status = expected)
    API->>DB: INSERT scan_events (allowed or denied)
    API-->>S: Scan result + reason + visit summary
```

---

## 12. Authentication & Role-Based Access Control (RBAC)

- **Password hashing:** `hashlib.pbkdf2_hmac("sha256", ..., 100_000 iterations)` with a unique 16-byte random salt per user; verified with `hmac.compare_digest()`.
- **JWT authentication:** Signed `HS256` tokens (`VMS_SECRET_KEY`) carrying `sub` (user ID), `role`, `iat`, and `exp`.
- **Login identifier:** `POST /api/auth/login` accepts either email (`admin@sail.local`) or normalized phone number (for registered visitors).
- **Server-side verification:** Every protected endpoint uses `get_current_user()` (checks signature, expiry, and `users.is_active = 1`) plus `require_roles(...)` to enforce access rules:
  - Visitors **cannot** approve/reject/cancel visits, scan QR passes, view other visitors' records, or access staff/admin APIs.
  - Employees can only list and manage visits where `visits.employee_id == user["employee_id"]`.
  - Security can scan passes, view visits/visitors, and inspect `scan_events`.
  - Admin has full directory management and authorized cross-department oversight.

---

## 13. API Overview

| Group | Method | Endpoint | Auth / Role | Purpose |
|-------|--------|----------|-------------|---------|
| **Health** | `GET` | `/api/health` | Public | Returns `{ status, database }` |
| **Public** | `GET` | `/api/public/hosts` | Public | Active employees & current availability |
| | `POST` | `/api/public/visits` | Public | Submit request (deduplicates by phone; never overwrites registered accounts) |
| **Auth** | `POST` | `/api/auth/register-visitor` | Public | Create visitor `users` + `visitors` 1-to-1 account (blocks hijacking existing phones) |
| | `POST` | `/api/auth/login` | Public | Authenticate via email or normalized phone; returns Bearer JWT |
| | `GET` | `/api/auth/me` | Any logged-in | Current user profile (`employee_id` or `visitor_id`) |
| **Visitor** | `GET` | `/api/visitor/visits` | `visitor` | List only the authenticated visitor's own requests |
| | `POST` | `/api/visitor/visits` | `visitor` | Submit a pending request linked to the visitor's account |
| | `GET` | `/api/visitor/visits/{id}/qr` | `visitor` | Retrieve active QR PNG for an approved owned visit (no `raw_token`) |
| **Dashboard** | `GET` | `/api/dashboard` | Any logged-in | Role-scoped summary counters & unread notifications |
| **Visits** | `GET` | `/api/visits` | Any logged-in | Role-scoped visit list with optional status filters |
| | `POST` | `/api/visits/{id}/approve` | `admin`, `employee` | Approve pending visit, generate/rotate QR pass, notify |
| | `POST` | `/api/visits/{id}/reject` | `admin`, `employee` | Reject pending visit with note, notify visitor |
| | `POST` | `/api/visits/{id}/cancel` | `admin`, `employee` | Cancel visit & revoke active QR pass, notify visitor |
| | `POST` | `/api/visits/{id}/qr/reissue` | `admin`, `employee` | Rotate `pass_nonce` + `token_hash` (invalidates old pass) |
| **Gate Scan** | `POST` | `/api/scans` | `security`, `admin` | Validate SHA-256 token hash, enforce entry/exit rules, log audit event |
| | `GET` | `/api/scan-events` | `security`, `admin` | Latest 200 gate scan audit records |
| **Availability** | `GET` | `/api/availability/employees` | `admin`, `employee`, `security` | List employee availability |
| | `POST` | `/api/availability/logs` | `admin`, `employee` | Atomically update status + append immutable log |
| | `GET` | `/api/availability/logs` | `admin`, `employee`, `security` | Availability change history |
| **Notifications** | `GET` | `/api/notifications` | Any logged-in | Current user's notifications |
| | `POST` | `/api/notifications/{id}/read` | Any logged-in | Mark single notification read |
| | `POST` | `/api/notifications/read-all` | Any logged-in | Mark all notifications read |
| **Admin** | `GET`/`POST` | `/api/admin/departments` | `admin` | List / create departments |
| | `POST` | `/api/admin/employees` | `admin` | Atomically create employee login + profile + initial log |
| | `GET`/`POST` | `/api/admin/users` | `admin` | List / create `admin` or `security` accounts |
| | `GET` | `/api/admin/visitors` | `admin`, `security` | List visitors with visit counts |

Interactive OpenAPI/Swagger documentation is available at `/docs`.

---

## 14. Supabase PostgreSQL Integration

- Schema file: [backend/app/schema_postgres.sql](./backend/app/schema_postgres.sql)
- Connection layer: [backend/app/database.py](./backend/app/database.py) uses `psycopg` v3 with `dict_row`, normalizes `postgres://` to `postgresql://`, wraps every request in a commit/rollback transaction, and supports `VMS_REQUIRE_POSTGRES=1` so production deployments fail fast instead of falling back to SQLite.
- All queries in `main.py`, `deps.py`, and `seed.py` use PostgreSQL-compatible `%s` placeholders, `LOWER(...)`, `RETURNING id`, and timezone-aware UTC parsing (`_parse_utc`).
- One-time data migration helper: [backend/migrate_sqlite_to_postgres.py](./backend/migrate_sqlite_to_postgres.py) copies all 9 tables from `backend/vms.db` in foreign-key-safe order preserving exact `id`s (`ON CONFLICT (id) DO NOTHING`) and resets PostgreSQL identity sequences via `setval(...)`.

> **Tip:** If your database password contains special characters like `@`, `#`, `:`, or `/`, URL-encode them in `DATABASE_URL` (e.g., `@` → `%40`).

---

## 15. Project Folder Structure

```text
vms-sail/
├── README.md
├── DECISIONS.md
├── render.yaml                     # Render Blueprint config (zero secrets)
├── .gitignore
├── backend/
│   ├── .env.example                # Safe placeholder env template
│   ├── requirements.txt
│   ├── migrate_sqlite_to_postgres.py
│   ├── app/
│   │   ├── __init__.py
│   │   ├── config.py               # Loads .env & env vars
│   │   ├── database.py             # Supabase psycopg layer + local SQLite fallback
│   │   ├── deps.py                 # JWT auth & require_roles()
│   │   ├── main.py                 # FastAPI endpoints & business rules
│   │   ├── schema.sql              # SQLite DDL (local dev/tests)
│   │   ├── schema_postgres.sql     # Supabase PostgreSQL DDL (9 tables)
│   │   ├── security.py             # PBKDF2, JWT, HMAC QR derivation, SHA-256
│   │   └── seed.py                 # Idempotent demo seed
│   └── tests/
│       └── test_vms.py             # End-to-end API, RBAC, QR & DB tests
└── frontend/
    ├── .env.example                # VITE_API_BASE_URL placeholder
    ├── index.html
    ├── package.json
    ├── vercel.json                 # SPA rewrite for refreshes
    ├── vite.config.js              # Local /api -> 127.0.0.1:8000 proxy
    └── src/
        ├── App.jsx
        ├── api.js                  # Fetch wrapper supporting VITE_API_BASE_URL
        ├── main.jsx
        ├── styles.css
        ├── components/
        │   ├── Layout.jsx
        │   └── QrModal.jsx
        └── pages/
            ├── AdminPage.jsx
            ├── AuditPage.jsx
            ├── AvailabilityPage.jsx
            ├── DashboardPage.jsx
            ├── LoginPage.jsx
            ├── NotificationsPage.jsx
            ├── RequestVisitPage.jsx
            ├── ScannerPage.jsx
            ├── VisitorPortalPage.jsx
            └── VisitsPage.jsx
```

---

## 16. Prerequisites & Installation

- **Python** 3.11+ (tested on 3.13.7)
- **Node.js** 18+ and `npm` (tested on Node 22.19.0)
- A **Supabase** project (for PostgreSQL)

```powershell
git clone https://github.com/Anshika117/VMS_SAIL-Project.git
cd VMS_SAIL-Project
```

---

## 17. Local Setup

### Backend (Port 8000)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit backend/.env with your Supabase DATABASE_URL and two unique random secrets
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
Health check: `http://127.0.0.1:8000/api/health` · Swagger UI: `http://127.0.0.1:8000/docs`

### Frontend (Port 5173)
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Leave `VITE_API_BASE_URL` unset locally so Vite proxies `/api` to `http://127.0.0.1:8000`.

### Demo Staff Accounts (Seeded Automatically on an Empty DB)
| Role | Email | Password |
|------|-------|----------|
| Admin | `admin@sail.local` | `Admin@123` |
| Employee | `rajesh.kumar@sail.local` | `Employee@123` |
| Employee | `priya.sharma@sail.local` | `Employee@123` |
| Employee | `amit.verma@sail.local` | `Employee@123` |
| Security | `security@sail.local` | `Security@123` |

*(Visitors register themselves via the **Visitor Register** tab on the login page.)*

---

## 18. Environment Variables

### Backend (`backend/.env` / Render Environment)
| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | Yes (prod) | Supabase PostgreSQL URI (`postgresql://...sslmode=require`) |
| `VMS_REQUIRE_POSTGRES` | Prod: `1` | Refuses SQLite fallback when set to `1` |
| `VMS_SECRET_KEY` | Yes | Strong random secret used to sign JWTs |
| `VMS_QR_SECRET_KEY` | Yes | **Separate** strong random secret used for HMAC-SHA256 QR tokens |
| `VMS_JWT_EXPIRE_HOURS` | No (`12`) | JWT expiration lifetime in hours |
| `VMS_QR_TTL_HOURS` | No (`12`) | Minimum QR pass TTL in hours (passes also stay valid through end of `visit_date` UTC) |
| `VMS_CORS_ORIGINS` | Yes (prod) | Comma-separated allowed frontend origins (e.g., `https://your-app.vercel.app`) |
| `VMS_DB_PATH` | No (`vms.db`) | Local SQLite path used only when `DATABASE_URL` is unset or during migration |

### Frontend (`frontend/.env` / Vercel Environment)
| Variable | Required | Description |
|----------|----------|-------------|
| `VITE_API_BASE_URL` | Yes (prod) | Deployed Render backend URL with no trailing slash (e.g., `https://vms-sail-backend.onrender.com`) |

Generate two distinct strong secrets locally with:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

---

## 19. Testing Instructions & Results

### Backend Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
Tests run against an isolated temporary SQLite database (via PostgreSQL-style `%s` queries translated by `_SqliteCompatConn`) and cover:
- Full visit → approve → SHA-256 QR check (raw token absent from DB) → entry allowed → duplicate entry denied → exit allowed → third scan denied → forged token logged with `qr_pass_id = NULL`
- Visitor registration, phone normalization, phone login, hijack prevention (`409`), cross-visitor isolation (`404`/`[]`), RBAC (`403`), QR unavailable before approval, HMAC QR retrieval without `raw_token`, reissue invalidation, cancel revocation, rejection `decision_note`
- Expired QR denial, `%s` → `?` translator correctness, visitor deduplication, availability logging, future-date QR expiry, past-date rejection, and real DB constraints

**Latest verified run:** `7 passed, 1 warning in 5.70s` *(warning: `StarletteDeprecationWarning` on `httpx` inside `TestClient`)*

### Frontend Production Build
```powershell
cd frontend
npm run build
```
**Latest verified run:** `dist/` built cleanly (`43 modules transformed`).

---

## 20. Deployment (Render + Vercel + Supabase)

### A. Backend on Render
1. In Render, create a new **Web Service** from `https://github.com/Anshika117/VMS_SAIL-Project` (or use the included [render.yaml](./render.yaml) Blueprint).
2. Configure:
   - **Root Directory:** `backend`
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/api/health`
3. Set Environment Variables (never commit secrets):
   - `DATABASE_URL` = your Supabase PostgreSQL URI (**Session Pooler URI recommended** if Render connects over IPv4, with `?sslmode=require` and URL-encoded password)
   - `VMS_REQUIRE_POSTGRES` = `1`
   - `VMS_SECRET_KEY` = generated strong random secret #1
   - `VMS_QR_SECRET_KEY` = generated strong random secret #2
   - `VMS_CORS_ORIGINS` = `https://<your-vercel-app>.vercel.app`
4. Deploy and confirm `https://<your-render-service>.onrender.com/api/health` returns `{"status":"ok","database":"postgres"}`.

### B. Frontend on Vercel
1. In Vercel, import `https://github.com/Anshika117/VMS_SAIL-Project`.
2. Configure:
   - **Root Directory:** `frontend`
   - **Framework Preset:** Vite
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
3. Add Environment Variable:
   - `VITE_API_BASE_URL` = `https://<your-render-service>.onrender.com`
4. Deploy (`frontend/vercel.json` handles SPA refresh rewrites).
5. Copy the live Vercel URL back into Render's `VMS_CORS_ORIGINS` variable and redeploy the Render backend if needed.

---

## 21. Security Considerations

- **No plaintext passwords:** Salted `PBKDF2-HMAC-SHA256` with constant-time comparison (`hmac.compare_digest`).
- **No plaintext QR tokens in DB:** Only SHA-256 `token_hash` and random `pass_nonce` are stored; raw tokens are derived in memory with a **separate** `VMS_QR_SECRET_KEY`.
- **Key separation:** Rotating `VMS_SECRET_KEY` (JWT) does not invalidate active QR passes derived with `VMS_QR_SECRET_KEY`.
- **Concurrency-safe scanning:** `UPDATE visits ... WHERE id = %s AND visit_status = %s` with `rowcount == 1` prevents double check-ins under simultaneous scans.
- **No unverified account hijacking:** Self-registration rejects existing visitor phone numbers with `409 Conflict` when OTP is not configured.
- **Masked ID proofs:** Only optional `id_proof_type` and `id_proof_last4` are stored.
- **Environment isolation:** `.env`, `*.db`, `*.db.bak`, `.venv`, and `node_modules` are gitignored; `VMS_REQUIRE_POSTGRES=1` disables SQLite fallback in production.
- **Parameterized SQL everywhere:** Prevents SQL injection across all endpoints.

---

## 22. Future Scope & Conclusion

### Future Scope
- Real email/SMS OTP verification and automated pass delivery notifications.
- Search, date-range filters, pagination, and CSV/PDF reporting for Admin and Security.
- Automatic scheduled job marking overdue unvisited `scheduled` visits as `expired`.
- Rate limiting on `/api/auth/login`, `/api/auth/register-visitor`, and `/api/public/visits`.
- Self-service password change and Admin UI controls to create/deactivate staff accounts and edit departments.
- Full revocation history table/partial unique index for `qr_passes`.

### Conclusion
The **SAIL Visitor Management System** delivers a complete, secure, and easily understandable end-to-end solution — from visitor self-registration and host approval to HMAC-secured QR passes and audited gate entry/exit — backed by **Supabase PostgreSQL** with real relational constraints across all nine tables.
