"""One-time helper to copy all 9 tables from local SQLite (backend/vms.db) to Supabase PostgreSQL.

Usage:
    1. Set DATABASE_URL in backend/.env (or environment).
    2. From backend/:  .venv/Scripts/python.exe migrate_sqlite_to_postgres.py
"""

import sqlite3
from pathlib import Path

from app import config, database

# Ordered parent -> child so every FOREIGN KEY is satisfied on insert.
TABLES_IN_ORDER = [
    ("users", ["id", "email", "password_hash", "full_name", "role", "is_active", "created_at"]),
    ("departments", ["id", "name", "code", "location", "created_at"]),
    (
        "employees",
        ["id", "user_id", "department_id", "employee_code", "name", "designation", "current_availability", "created_at"],
    ),
    (
        "visitors",
        ["id", "user_id", "name", "phone", "email", "organization", "id_proof_type", "id_proof_last4", "created_at"],
    ),
    (
        "visits",
        [
            "id",
            "visitor_id",
            "employee_id",
            "purpose",
            "visit_date",
            "expected_time",
            "approval_status",
            "visit_status",
            "decision_by_user_id",
            "decision_note",
            "decided_at",
            "checked_in_at",
            "checked_out_at",
            "created_at",
        ],
    ),
    (
        "availability_logs",
        ["id", "employee_id", "changed_by_user_id", "status", "reason", "effective_from", "effective_until", "created_at"],
    ),
    (
        "qr_passes",
        ["id", "visit_id", "token_hash", "pass_nonce", "generated_at", "expires_at", "revoked_at"],
    ),
    (
        "scan_events",
        ["id", "qr_pass_id", "scanned_by_user_id", "event_type", "result", "reason", "gate_name", "scanned_at"],
    ),
    (
        "notifications",
        ["id", "user_id", "visit_id", "title", "message", "is_read", "created_at"],
    ),
]


def migrate(sqlite_path: Path | None = None) -> None:
    if not database.is_postgres_configured():
        raise SystemExit(
            "ERROR: DATABASE_URL is not set. Add your Supabase PostgreSQL URI to backend/.env first."
        )

    src_path = Path(sqlite_path or config.DB_PATH)
    if not src_path.exists():
        raise SystemExit(f"ERROR: SQLite source file not found: {src_path}")

    print(f"Source SQLite : {src_path}")
    print("Target        : Supabase PostgreSQL (from DATABASE_URL)")

    database.init_db()

    src = sqlite3.connect(str(src_path))
    src.row_factory = sqlite3.Row
    try:
        with database.get_db() as pg:
            for table, cols in TABLES_IN_ORDER:
                src_cols = {r["name"] for r in src.execute(f"PRAGMA table_info({table})").fetchall()}
                select_exprs = [c if c in src_cols else f"NULL AS {c}" for c in cols]
                rows = src.execute(f"SELECT {', '.join(select_exprs)} FROM {table} ORDER BY id").fetchall()

                col_list = ", ".join(cols)
                placeholders = ", ".join(["%s"] * len(cols))
                sql = f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) ON CONFLICT (id) DO NOTHING"

                inserted = 0
                for row in rows:
                    values = tuple(row[c] for c in cols)
                    cur = pg.execute(sql, values)
                    inserted += cur.rowcount

                # Keep PostgreSQL identity sequence aligned with max(id)
                pg.execute(
                    f"""
                    SELECT setval(
                        pg_get_serial_sequence('{table}', 'id'),
                        COALESCE((SELECT MAX(id) FROM {table}), 1),
                        (SELECT COUNT(*) > 0 FROM {table})
                    )
                    """
                )
                print(f"  {table:<18} source={len(rows):<4} inserted={inserted}")
    finally:
        src.close()

    print("Migration completed cleanly.")


if __name__ == "__main__":
    migrate()
