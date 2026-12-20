"""Idempotent seed script so the app starts with realistic SAIL demo records."""

from datetime import date, datetime, timedelta, timezone

from .database import get_db, init_db
from .security import generate_qr_token, hash_password


def seed_demo_data() -> None:
    """Insert initial demo rows only if the users table is empty."""
    init_db()
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if count > 0:
            return

        # 1. Users (admin, security, and 3 employees)
        admin_id = conn.execute(
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
            ("admin@sail.local", hash_password("Admin@123"), "System Administrator", "admin"),
        ).lastrowid

        security_id = conn.execute(
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
            ("security@sail.local", hash_password("Security@123"), "Main Gate Security", "security"),
        ).lastrowid

        emp_user_1 = conn.execute(
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
            ("rajesh.kumar@sail.local", hash_password("Employee@123"), "Rajesh Kumar", "employee"),
        ).lastrowid
        emp_user_2 = conn.execute(
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
            ("priya.sharma@sail.local", hash_password("Employee@123"), "Priya Sharma", "employee"),
        ).lastrowid
        emp_user_3 = conn.execute(
            "INSERT INTO users (email, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
            ("amit.verma@sail.local", hash_password("Employee@123"), "Amit Verma", "employee"),
        ).lastrowid

        # 2. Departments
        it_id = conn.execute(
            "INSERT INTO departments (name, code, location) VALUES (?, ?, ?)",
            ("Information Technology", "IT", "Admin Block, Floor 2"),
        ).lastrowid
        ops_id = conn.execute(
            "INSERT INTO departments (name, code, location) VALUES (?, ?, ?)",
            ("Plant Operations", "OPS", "Unit B, Control Wing"),
        ).lastrowid
        hr_id = conn.execute(
            "INSERT INTO departments (name, code, location) VALUES (?, ?, ?)",
            ("Human Resources", "HR", "Admin Block, Floor 1"),
        ).lastrowid

        # 3. Employees
        emp_1 = conn.execute(
            """
            INSERT INTO employees (user_id, department_id, employee_code, name, designation, current_availability)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (emp_user_1, it_id, "SAIL-1001", "Rajesh Kumar", "Senior Systems Engineer", "available"),
        ).lastrowid
        emp_2 = conn.execute(
            """
            INSERT INTO employees (user_id, department_id, employee_code, name, designation, current_availability)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (emp_user_2, ops_id, "SAIL-1002", "Priya Sharma", "Operations Manager", "busy"),
        ).lastrowid
        emp_3 = conn.execute(
            """
            INSERT INTO employees (user_id, department_id, employee_code, name, designation, current_availability)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (emp_user_3, hr_id, "SAIL-1003", "Amit Verma", "HR Lead", "available"),
        ).lastrowid

        # 4. Availability Logs
        conn.executemany(
            """
            INSERT INTO availability_logs (employee_id, changed_by_user_id, status, reason)
            VALUES (?, ?, ?, ?)
            """,
            [
                (emp_1, emp_user_1, "available", "Initial shift status"),
                (emp_2, emp_user_2, "busy", "Morning plant safety review"),
                (emp_3, emp_user_3, "available", "Open for scheduled interviews"),
            ],
        )

        # 5. Visitors
        vis_1 = conn.execute(
            """
            INSERT INTO visitors (name, phone, email, organization, id_proof_type, id_proof_last4)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Ananya Sen", "9876543210", "ananya.sen@vendor.in", "Apex Automation", "aadhaar_last4", "4821"),
        ).lastrowid
        vis_2 = conn.execute(
            """
            INSERT INTO visitors (name, phone, email, organization, id_proof_type, id_proof_last4)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Vikram Patel", "9123456780", "vikram@steeltech.in", "SteelTech Logistics", "company_id", "9034"),
        ).lastrowid

        today = date.today().isoformat()
        now_utc = datetime.now(timezone.utc)
        gen_ts = now_utc.strftime("%Y-%m-%d %H:%M:%S")
        exp_ts = (now_utc + timedelta(hours=12)).strftime("%Y-%m-%d %H:%M:%S")

        # 6. Visits (one pending, one approved with QR pass)
        pending_visit_id = conn.execute(
            """
            INSERT INTO visits (visitor_id, employee_id, purpose, visit_date, expected_time, approval_status, visit_status)
            VALUES (?, ?, ?, ?, ?, 'pending', 'scheduled')
            """,
            (vis_1, emp_1, "Network switch maintenance review", today, "11:00"),
        ).lastrowid

        approved_visit_id = conn.execute(
            """
            INSERT INTO visits (
                visitor_id, employee_id, purpose, visit_date, expected_time,
                approval_status, visit_status, decision_by_user_id, decision_note, decided_at
            )
            VALUES (?, ?, ?, ?, ?, 'approved', 'scheduled', ?, 'Cleared for Gate 1 entry', ?)
            """,
            (vis_2, emp_3, "Vendor onboarding documentation", today, "14:30", emp_user_3, gen_ts),
        ).lastrowid

        # 7. QR Pass for the approved visit (only hash stored)
        _, token_hash = generate_qr_token()
        conn.execute(
            """
            INSERT INTO qr_passes (visit_id, token_hash, generated_at, expires_at)
            VALUES (?, ?, ?, ?)
            """,
            (approved_visit_id, token_hash, gen_ts, exp_ts),
        )

        # 8. Notifications
        conn.executemany(
            """
            INSERT INTO notifications (user_id, visit_id, title, message)
            VALUES (?, ?, ?, ?)
            """,
            [
                (emp_user_1, pending_visit_id, "New visit request", "Ananya Sen (Apex Automation) requested a meeting."),
                (admin_id, pending_visit_id, "Visit awaiting approval", f"Visit #{pending_visit_id} for Rajesh Kumar is pending."),
                (security_id, approved_visit_id, "Approved visitor expected", "Vikram Patel is approved for Gate 1 today at 14:30."),
            ],
        )


if __name__ == "__main__":
    seed_demo_data()
    print("Seed completed.")
