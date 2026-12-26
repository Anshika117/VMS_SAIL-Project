# VMS — SAIL Visitor Management System

A clean, concise full-stack **Visitor Management System** built around a normalized **9-table relational database** (`users`, `departments`, `employees`, `visitors`, `visits`, `availability_logs`, `qr_passes`, `scan_events`, `notifications`).

> See [DECISIONS.md](./DECISIONS.md) for detailed feedback on the database design and the reasoning behind every architectural, schema, and security decision.

## Stack
- **Backend:** Python + FastAPI (`backend/app/main.py`) — interactive API docs at `/docs`
- **Database:** **Supabase PostgreSQL** (`psycopg` + `backend/app/schema_postgres.sql`) via `DATABASE_URL`, with automatic local SQLite fallback (`backend/vms.db`) when `DATABASE_URL` is unset for offline dev/tests
- **Frontend:** React + Vite (`frontend/`) — role-based SPA for **Visitor**, **Employee**, **Security**, and **Admin**
- **QR Security:** Dedicated `VMS_QR_SECRET_KEY`, HMAC-SHA256 derivation with per-pass random `pass_nonce`, and SHA-256 `token_hash` stored in `qr_passes` (raw QR tokens are never stored in plaintext)

## Quick Start (Supabase PostgreSQL)

### 1. Configure Environment Variables
Copy `backend/.env.example` to `backend/.env` and fill in your Supabase connection string and two **different** random secrets:
```env
DATABASE_URL=postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require
VMS_SECRET_KEY=<long-random-jwt-secret>
VMS_QR_SECRET_KEY=<different-long-random-qr-secret>
```
> **Never commit `backend/.env` or hardcode secrets.**

### 2. Install Backend Dependencies & Migrate Existing Data
```powershell
cd backend
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe migrate_sqlite_to_postgres.py
```
`migrate_sqlite_to_postgres.py` creates all 9 tables in Supabase from `schema_postgres.sql`, copies existing records from `backend/vms.db` preserving exact IDs (idempotent via `ON CONFLICT (id) DO NOTHING`), and resets every PostgreSQL identity sequence.

*(You can also paste `backend/app/schema_postgres.sql` directly into the Supabase SQL Editor if you prefer creating tables manually.)*

### 3. Start the Backend (Port 8000)
```powershell
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
Check `http://127.0.0.1:8000/api/health` — it reports `"database": "postgres"` when `DATABASE_URL` is active (or `"sqlite"` in local fallback mode). Swagger docs are at `http://127.0.0.1:8000/docs`.

### 4. Start the Frontend (Port 5173)
Open a second terminal:
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

## Demo Staff Accounts
| Role | Email | Password |
|------|-------|----------|
| **Admin** | `admin@sail.local` | `Admin@123` |
| **Employee** | `rajesh.kumar@sail.local` | `Employee@123` |
| **Employee** | `priya.sharma@sail.local` | `Employee@123` |
| **Employee** | `amit.verma@sail.local` | `Employee@123` |
| **Security** | `security@sail.local` | `Security@123` |

Visitors can self-register directly from the **Visitor Register** tab on the login page and sign in using either their **email or phone number** (note: email/SMS OTP verification is not configured in local mode).

## End-to-End Demo Flow
1. **Visitor:** Open `http://localhost:5173` → **Visitor Register** → create an account → **Request Visit** → submit a request (shows **Pending** in **My Visits & QR**).
2. **Employee:** Sign in as the selected host → **Visits & QR** → click **Approve & QR** (employee modal still shows QR, copyable token, Download PNG, Print Pass, Reissue QR, Cancel).
3. **Visitor:** Refresh **My Visits & QR** → the approved visit automatically shows **View / Download QR Pass** (with expiry, Download PNG, Print Pass — raw token text hidden).
4. **Security:** Sign in as **Security Gate** → **Gate Scanner** → upload the downloaded QR PNG, scan via webcam, or paste token:
   - First **Entry** scan → `ALLOWED`
   - Duplicate **Entry** scan → `DENIED`
   - **Exit** scan → `ALLOWED`
   - Re-scan after exit / revoked / expired / forged token → `DENIED` (all logged in **Scan Audit**).

## Running Automated Tests
```powershell
cd backend
.venv\Scripts\python.exe -m pytest -v
```
Tests run against an isolated temporary SQLite DB using PostgreSQL-style `%s` queries and verify:
- Full visit/QR/scan lifecycle (entry, duplicate denial, exit, post-exit denial, forged token logged with `qr_pass_id = NULL`)
- Visitor registration, phone normalization, login by phone, account-hijack prevention (`409`), cross-visitor isolation (`404`/`[]`), RBAC (`403`), QR-only-after-approval, HMAC QR retrieval without exposing `raw_token`, reissue invalidation, cancel revocation, rejection `decision_note`
- Expired QR denial, `%s` → `?` translator correctness, returning visitor deduplication, availability logs, future-date QR expiry, past-date rejection, and real DB constraints.
