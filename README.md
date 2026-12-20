# VMS — SAIL Visitor Management System

A clean, concise, working full-stack **Visitor Management System** built around a normalized **9-table relational database** (`users`, `departments`, `employees`, `visitors`, `visits`, `availability_logs`, `qr_passes`, `scan_events`, `notifications`).

> See [DECISIONS.md](./DECISIONS.md) for detailed feedback on the initial database design and the reasoning behind every architectural, schema, and security decision.

## Stack
- **Backend:** Python + FastAPI + SQLite (`PRAGMA foreign_keys = ON`) — interactive API docs at `/docs`
- **Frontend:** React + Vite (`frontend/`) — clean modular SPA proxying `/api` to the backend
- **Database Schema:** Plain SQL DDL in [backend/app/schema.sql](./backend/app/schema.sql) so every PK, FK, `UNIQUE`, `CHECK`, and index is easy to inspect and explain.

## Project Layout
```text
vms-sail/
├── DECISIONS.md          # Every design decision & why (plus feedback on initial 9-table schema)
├── README.md
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── schema.sql    # All 9 tables + constraints + indexes
│   │   ├── config.py     # Env-based settings
│   │   ├── database.py   # SQLite connection helper + PRAGMA foreign_keys = ON
│   │   ├── security.py   # PBKDF2 password hashing, JWT, QR token & SHA-256 hash
│   │   ├── deps.py       # Auth + role-based access control
│   │   ├── seed.py       # Idempotent demo seed data
│   │   └── main.py       # FastAPI routes
│   └── tests/
│       └── test_vms.py   # API workflow + DB constraint tests
└── frontend/
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── App.jsx
        ├── api.js
        ├── styles.css
        ├── components/   # Layout, QrModal
        └── pages/        # Login, RequestVisit, Dashboard, Visits, Scanner, Availability, Audit, Admin, Notifications
```

## Quick Start

### 1. Start the Backend (Port 8000)
```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
On first startup, the database (`backend/vms.db`) is automatically initialized from `schema.sql` and seeded with sample records.
Open `http://127.0.0.1:8000/docs` for interactive Swagger documentation.

### 2. Start the Frontend (Port 5173)
Open a second terminal:
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

## Demo Accounts
| Role | Email | Password |
|------|-------|----------|
| **Admin** | `admin@sail.local` | `Admin@123` |
| **Employee** | `rajesh.kumar@sail.local` | `Employee@123` |
| **Employee** | `priya.sharma@sail.local` | `Employee@123` |
| **Employee** | `amit.verma@sail.local` | `Employee@123` |
| **Security** | `security@sail.local` | `Security@123` |

## Running Backend Tests
```powershell
cd backend
.venv\Scripts\python.exe -m pytest -v
```
Tests verify:
- Full visit lifecycle: public request → approval → SHA-256 QR pass generation → entry scan → duplicate entry denial → exit scan → unknown/forged token denial logged with `qr_pass_id = NULL`
- Returning visitor deduplication by unique `phone`
- Atomic updates between `employees.current_availability` and `availability_logs`
- Real SQLite enforcement of `FOREIGN KEY`, `CHECK`, and `expires_at > generated_at` constraints

## End-to-End Demo Flow
1. Click **Visitor Form** on the login page and submit a visit request.
2. Sign in as **Employee (Rajesh)** → open **Visits & QR** → click **Approve & QR**. Copy the raw token from the QR pass modal.
3. Update your status under **Availability** and confirm the immutable entry appears in `availability_logs`.
4. Sign in as **Security Gate** → open **Gate Scanner** → paste the raw token and record **Entry**, then try **Entry** again (denied!), then **Exit** (allowed!), then paste a fake token (denied and audited!).
5. Check **Scan Audit** and **Notifications** to verify the full audit trail.
