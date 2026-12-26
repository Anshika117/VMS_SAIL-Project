"""Idempotent seed script so the app starts with realistic SAIL demo records."""

from datetime import date, datetime, timedelta, timezone

from .database import get_db, init_db
from .security import generate_qr_pass, hash_password


def _insert_returning_id(conn, sql: str, params: tuple) -> int:
    return conn.execute(sql, params).fetchone()["id"]


def seed_demo_data() -> None:
    """Insert initial demo rows only if the users table is empty."""
    init_db()
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
        if count > 0:
            return

        # 1. Users (admin, security, and 3 employees)
        admin_id = _insert_returning_id(
            conn,
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (%s, %s, %s, %s) RETURNING id",
            ("admin@sail.local", hash_password("Admin@123"), "System Administrator", "admin"),
        )

        security_id = _insert_returning_id(
            conn,
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (%s, %s, %s, %s) RETURNING id",
            ("security@sail.local", hash_password("Security@123"), "Main Gate Security", "security"),
        )

        emp_user_1 = _insert_returning_id(
            conn,
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (%s, %s, %s, %s) RETURNING id",
            ("rajesh.kumar@sail.local", hash_password("Employee@123"), "Rajesh Kumar", "employee"),
        )
        emp_user_2 = _insert_returning_id(
            conn,
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (%s, %s, %s, %s) RETURNING id",
            ("priya.sharma@sail.local", hash_password("Employee@123"), "Priya Sharma", "employee"),
        )
        emp_user_3 = _insert_returning_id(
            conn,
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (%s, %s, %s, %s) RETURNING id",
            ("amit.verma@sail.local", hash_password("Employee@123"), "Amit Verma", "employee"),
        )

        # 2. Departments
        it_id = _insert_returning_id(
            conn,
            "INSERT INTO departments (name, code, location) VALUES (%s, %s, %s) RETURNING id",
            ("Information Technology", "IT", "Admin Block, Floor 2"),
        )
        ops_id = _insert_returning_id(
            conn,
            "INSERT INTO departments (name, code, location) VALUES (%s, %s, %s) RETURNING id",
            ("Plant Operations", "OPS", "Unit B, Control Wing"),
        )
        hr_id = _insert_returning_id(
            conn,
            "INSERT INTO departments (name, code, location) VALUES (%s, %s, %s) RETURNING id",
            ("Human Resources", "HR", "Admin Block, Floor 1"),
        )

        # 3. Employees
        emp_1 = _insert_returning_id(
            conn,
            """
            INSERT INTO employees (user_id, department_id, employee_code, name, designation, current_availability)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (emp_user_1, it_id, "SAIL-1001", "Rajesh Kumar", "Senior Systems Engineer", "available"),
        )
        emp_2 = _insert_returning_id(
            conn,
            """
            INSERT INTO employees (user_id, department_id, employee_code, name, designation, current_availability)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (emp_user_2, ops_id, "SAIL-1002", "Priya Sharma", "Operations Manager", "busy"),
        )
        emp_3 = _insert_returning_id(
            conn,
            """
            INSERT INTO employees (user_id, department_id, employee_code, name, designation, current_availability)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (emp_user_3, hr_id, "SAIL-1003", "Amit Verma", "HR Lead", "available"),
        )

        # 4. Availability Logs
        for params in [
            (emp_1, emp_user_1, "available", "Initial shift status"),
            (emp_2, emp_user_2, "busy", "Morning plant safety review"),
            (emp_3, emp_user_3, "available", "Open for scheduled interviews"),
        ]:
            conn.execute(
                """
                INSERT INTO availability_logs (employee_id, changed_by_user_id, status, reason)
                VALUES (%s, %s, %s, %s)
                """,
                params,
            )

        # 5. Visitors
        vis_1 = _insert_returning_id(
            conn,
            """
            INSERT INTO visitors (name, phone, email, organization, id_proof_type, id_proof_last4)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            ("Ananya Sen", "9876543210", "ananya.sen@vendor.in", "Apex Automation", "aadhaar_last4", "4821"),
        )
        vis_2 = _insert_returning_id(
            conn,
            """
            INSERT INTO visitors (name, phone, email, organization, id_proof_type, id_proof_last4)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            ("Vikram Patel", "9123456780", "vikram@steeltech.in", "SteelTech Logistics", "company_id", "9034"),
        )

        today = date.today().isoformat()
        now_utc = datetime.now(timezone.utc)
        gen_ts = now_utc.strftime("%Y-%m-%d %H:%M:%S")
        exp_ts = (now_utc + timedelta(hours=12)).strftime("%Y-%m-%d %H:%M:%S")

        # 6. Visits (one pending, one approved with QR pass)
        pending_visit_id = _insert_returning_id(
            conn,
            """
            INSERT INTO visits (visitor_id, employee_id, purpose, visit_date, expected_time, approval_status, visit_status)
            VALUES (%s, %s, %s, %s, %s, 'pending', 'scheduled')
            RETURNING id
            """,
            (vis_1, emp_1, "Network switch maintenance review", today, "11:00"),
        )

        approved_visit_id = _insert_returning_id(
            conn,
            """
            INSERT INTO visits (
                visitor_id, employee_id, purpose, visit_date, expected_time,
                approval_status, visit_status, decision_by_user_id, decision_note, decided_at
            )
            VALUES (%s, %s, %s, %s, %s, 'approved', 'scheduled', %s, 'Cleared for Gate 1 entry', %s)
            RETURNING id
            """,
            (vis_2, emp_3, "Vendor onboarding documentation", today, "14:30", emp_user_3, gen_ts),
        )

        # 7. QR Pass for the approved visit (SHA-256 hash + HMAC pass_nonce; never raw token)
        pass_nonce, _, token_hash = generate_qr_pass(approved_visit_id)
        conn.execute(
            """
            INSERT INTO qr_passes (visit_id, token_hash, pass_nonce, generated_at, expires_at)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (approved_visit_id, token_hash, pass_nonce, gen_ts, exp_ts),
        )

        # 8. Notifications
        for params in [
            (emp_user_1, pending_visit_id, "New visit request", "Ananya Sen (Apex Automation) requested a meeting."),
            (admin_id, pending_visit_id, "Visit awaiting approval", f"Visit #{pending_visit_id} for Rajesh Kumar is pending."),
            (security_id, approved_visit_id, "Approved visitor expected", "Vikram Patel is approved for Gate 1 today at 14:30."),
        ]:
            conn.execute(
                """
                INSERT INTO notifications (user_id, visit_id, title, message)
                VALUES (%s, %s, %s, %s)
                """,
                params,
            )


if __name__ == "__main__":
    seed_demo_data()
    print("Seed completed.")
