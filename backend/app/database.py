"""SQLite helpers with strict foreign key enforcement on every connection."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import DB_PATH

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    target = Path(db_path or DB_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def get_db(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a transactional SQLite connection; commit on success, rollback on error."""
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _column_names(conn: sqlite3.Connection, table_name: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}


def migrate_db(db_path: Path | None = None) -> None:
    """Safely and idempotently upgrade an existing SQLite DB for the Visitor Portal schema."""
    target = Path(db_path or DB_PATH)
    if not target.exists():
        return

    # isolation_level=None lets us toggle PRAGMA foreign_keys outside transactions.
    conn = sqlite3.connect(str(target), check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        needs_users_rebuild = False
        if _table_exists(conn, "users"):
            ddl = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'"
            ).fetchone()[0]
            needs_users_rebuild = "'visitor'" not in ddl

        needs_visitors_rebuild = (
            _table_exists(conn, "visitors") and "user_id" not in _column_names(conn, "visitors")
        )
        needs_qr_nonce = (
            _table_exists(conn, "qr_passes") and "pass_nonce" not in _column_names(conn, "qr_passes")
        )

        if not (needs_users_rebuild or needs_visitors_rebuild or needs_qr_nonce):
            return

        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.execute("BEGIN;")
        try:
            if needs_users_rebuild:
                conn.execute(
                    """
                    CREATE TABLE users_new (
                        id            INTEGER PRIMARY KEY AUTOINCREMENT,
                        email         TEXT    NOT NULL UNIQUE,
                        password_hash TEXT    NOT NULL,
                        full_name     TEXT    NOT NULL,
                        role          TEXT    NOT NULL CHECK (role IN ('admin', 'employee', 'security', 'visitor')),
                        is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                        created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO users_new (id, email, password_hash, full_name, role, is_active, created_at)
                    SELECT id, email, password_hash, full_name, role, is_active, created_at
                    FROM users
                    """
                )
                conn.execute("DROP TABLE users")
                conn.execute("ALTER TABLE users_new RENAME TO users")

            if needs_visitors_rebuild:
                conn.execute(
                    """
                    CREATE TABLE visitors_new (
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
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO visitors_new (id, user_id, name, phone, email, organization, id_proof_type, id_proof_last4, created_at)
                    SELECT id, NULL, name, phone, email, organization, id_proof_type, id_proof_last4, created_at
                    FROM visitors
                    """
                )
                conn.execute("DROP TABLE visitors")
                conn.execute("ALTER TABLE visitors_new RENAME TO visitors")

            if needs_qr_nonce:
                conn.execute("ALTER TABLE qr_passes ADD COLUMN pass_nonce TEXT")

            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON;")

        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(f"Foreign key violations after migration: {[dict(v) for v in violations]}")
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    # Run migration BEFORE schema.sql so new indexes (e.g. idx_visitors_user_id)
    # don't fail on older databases that don't yet have the column.
    migrate_db(db_path)
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_db(db_path) as conn:
        conn.executescript(schema_sql)
        conn.execute("PRAGMA foreign_keys = ON;")
