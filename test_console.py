"""
test_console.py — Automated Console Verification
================================================

Runs PASS/FAIL checks against the domain, data and service layers using a
temporary ``test_company.db`` (deleted at the end). No GUI is involved.

    python test_console.py
"""
from __future__ import annotations

import csv
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime

from database import Database
from models import ValidationError
from service import AttendanceService, AuthService, EmployeeService

TEST_DB = "test_company.db"


class FakeClock:
    """Deterministic clock so punch tests do not depend on the real time."""

    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value


class Results:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def check(self, label: str, condition: bool, detail: str = "") -> None:
        if condition:
            self.passed += 1
            print(f"  [PASS] {label}")
        else:
            self.failed += 1
            print(f"  [FAIL] {label}" + (f"  -> {detail}" if detail else ""))

    def expect_error(self, label: str, exc_type, func, *args, **kwargs) -> None:
        try:
            func(*args, **kwargs)
        except exc_type as exc:
            self.passed += 1
            print(f"  [PASS] {label}  ({exc_type.__name__}: {exc})")
        except Exception as exc:  # wrong exception type is a failure, reported
            self.failed += 1
            print(f"  [FAIL] {label}  -> unexpected {type(exc).__name__}: {exc}")
        else:
            self.failed += 1
            print(f"  [FAIL] {label}  -> no exception raised")


def section(title: str) -> None:
    print("\n" + "=" * 70 + f"\n{title}\n" + "=" * 70)


def state_of(att: AttendanceService, emp_id: int, date: str):
    year, month, day = (int(p) for p in date.split("-"))
    return att.get_month_calendar_states(emp_id, year, month)[day - 1]


def main() -> int:
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)
    work_dir = tempfile.mkdtemp(prefix="attendance_test_")
    avatar_dir = os.path.join(work_dir, "avatars")
    csv_path = os.path.join(work_dir, "attendance_report.csv")
    r = Results()
    db = Database(TEST_DB)
    try:
        db.create_tables()
        clock = FakeClock(datetime(2026, 12, 7, 8, 0, 0))
        auth = AuthService(db)
        emps = EmployeeService(db, avatar_dir=avatar_dir)
        att = AttendanceService(db, clock=clock)

        # ------------------------------------------------------------------
        section("1. Admin seeding & login")
        r.check("Default admin seeded on first run", auth.seed_default_admin() is True)
        r.check("Seeding is idempotent (second call creates nothing)", auth.seed_default_admin() is False)
        admin = auth.login("admin", "Admin@2026!", "admin")
        r.check("Valid admin login returns admin session", admin.is_admin and admin.user.username == "admin")
        r.expect_error("Wrong password rejected", ValidationError, auth.login, "admin", "9999", "admin")
        r.expect_error("Wrong role rejected", ValidationError, auth.login, "admin", "Admin@2026!", "staff")
        r.expect_error("Unknown username rejected", ValidationError, auth.login, "ghost", "Admin@2026!", "admin")
        r.expect_error("Invalid role value rejected", ValidationError, auth.login, "admin", "Admin@2026!", "ceo")

        # ------------------------------------------------------------------
        section("2. Add employee, Check-In (yellow) -> Check-Out (green)")
        avatar_src = os.path.join(work_dir, "omar.png")
        with open(avatar_src, "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n")  # placeholder image bytes
        omar = emps.add_employee("Omar Hassan", "engineer", "+20 100 123 4567", "omar", "Omar@123!",
                                 department="Field Ops", expected_hours=8, avatar_source=avatar_src)
        r.check("Employee created with id", omar.id is not None)
        r.check("Avatar copied into managed folder", bool(omar.avatar_path) and os.path.isfile(omar.avatar_path))
        omar_session = auth.login("omar", "Omar@123!", "engineer")
        r.check("New employee can log in", omar_session.employee.id == omar.id)
        r.check("Search finds employee by role", any(e.id == omar.id for e in emps.search_employees("engin")))

        first = att.punch_attendance(omar.id)
        r.check("1st punch is a check-in at 08:00:00", first["action"] == "check_in" and first["time"] == "08:00:00")
        st = state_of(att, omar.id, "2026-12-07")
        r.check("Calendar day is 'incomplete' (YELLOW) after check-in",
                st.visual_state == "incomplete" and st.worked_hours_str == "00:00", str(st))

        clock.value = datetime(2026, 12, 7, 16, 30, 0)
        second = att.punch_attendance(omar.id)
        r.check("2nd punch is a check-out", second["action"] == "check_out")
        r.check("Worked hours = 8.5 (08:30)", abs(second["worked_hours"] - 8.5) < 1e-6
                and second["worked_hhmm"] == "08:30", str(second["worked_hours"]))
        st = state_of(att, omar.id, "2026-12-07")
        r.check("Calendar day is 'complete' (GREEN) with 08:30",
                st.visual_state == "complete" and st.worked_hours_str == "08:30", str(st))

        clock.value = datetime(2026, 12, 7, 18, 0, 0)
        third = att.punch_attendance(omar.id)
        rec = db.get_attendance(omar.id, "2026-12-07")
        r.check("3rd punch returns 'already_complete'", third["action"] == "already_complete")
        r.check("3rd punch does not corrupt timestamps",
                rec["check_in"] == "08:00:00" and rec["check_out"] == "16:30:00")

        # ------------------------------------------------------------------
        section("3. Absent (red), Leave (blue), unrecorded (neutral)")
        clock.value = datetime(2026, 12, 10, 9, 0, 0)
        att.mark_attendance(omar.id, "2026-12-08", "Absent", notes="No show")
        r.check("Calendar day is 'absent' (RED)", state_of(att, omar.id, "2026-12-08").visual_state == "absent")
        att.submit_leave(omar.id, "2026-12-09", "Family event")
        r.check("Calendar day is 'leave' (BLUE)", state_of(att, omar.id, "2026-12-09").visual_state == "leave")
        r.check("Unrecorded day is 'none'", state_of(att, omar.id, "2026-12-01").visual_state == "none")
        total, hhmm = att.month_total_hours(omar.id, 2026, 12)
        r.check("Monthly total = 08:30", hhmm == "08:30", hhmm)
        last = att.last_activity(omar.id)
        r.check("Last activity is the 16:30 check-out",
                last == {"type": "check_out", "date": "2026-12-07", "time": "16:30:00"}, str(last))

        # ------------------------------------------------------------------
        section("4. Bad inputs raise ValidationError")
        r.expect_error("Invalid date format (2026/12/01)", ValidationError,
                       att.mark_attendance, omar.id, "2026/12/01", "Present")
        r.expect_error("Impossible date (2026-02-30)", ValidationError,
                       att.mark_attendance, omar.id, "2026-02-30", "Present")
        r.expect_error("Check-out earlier than check-in", ValidationError,
                       att.mark_attendance, omar.id, "2026-12-02", "Present", "17:00", "09:00")
        r.expect_error("Duplicate attendance for same day", ValidationError,
                       att.mark_attendance, omar.id, "2026-12-08", "Present")
        r.expect_error("Present on a future date", ValidationError,
                       att.mark_attendance, omar.id, "2026-12-25", "Present")
        r.expect_error("Invalid status", ValidationError,
                       att.mark_attendance, omar.id, "2026-12-03", "Holiday")
        r.expect_error("Missing employee name", ValidationError,
                       emps.add_employee, "  ", "staff", "01011112222", "x_user", "Pass1234!")
        r.expect_error("Missing contact", ValidationError,
                       emps.add_employee, "Mona", "staff", "", "mona", "Pass1234!")
        r.expect_error("Expected hours = 0", ValidationError,
                       emps.add_employee, "Mona", "staff", "01011112222", "mona", "Pass1234!", "General", 0)
        r.expect_error("Duplicate username", ValidationError,
                       emps.add_employee, "Other", "staff", "01099998888", "omar", "Pass1234!")
        r.expect_error("Duplicate contact", ValidationError,
                       emps.add_employee, "Other", "staff", "+20 100 123 4567", "other", "Pass1234!")
        r.expect_error("DB UNIQUE(employee_id, date) constraint enforced", sqlite3.IntegrityError,
                       db.insert_attendance, omar.id, "2026-12-07", "Present", None, None, 0.0, "")

        # ------------------------------------------------------------------
        section("5. Permanent deletion & revocation")
        sara = emps.add_employee("Sara Adel", "staff", "sara@nvl.com", "sara", "Sara@123!", "Design", 7.5)
        r.expect_error("Admin cannot delete own account", ValidationError,
                       emps.delete_and_revoke, admin.employee.id, admin.employee.id)
        omar_avatar = omar.avatar_path
        summary = emps.delete_and_revoke(omar.id, acting_employee_id=admin.employee.id)
        r.check("Deletion summary reports 3 attendance rows and 1 account",
                summary["attendance_deleted"] == 3 and summary["accounts_revoked"] == 1, str(summary))
        r.check("Employee row removed", db.get_employee(omar.id) is None)
        r.check("Attendance rows removed", db.list_attendance(employee_id=omar.id) == [])
        r.check("Login credentials removed", db.get_user_by_username("omar") is None)
        r.check("Avatar file removed from disk", not os.path.exists(omar_avatar))
        r.expect_error("Revoked employee can no longer log in", ValidationError,
                       auth.login, "omar", "Omar@123!", "engineer")
        r.expect_error("Revoked employee cannot punch", ValidationError, att.punch_attendance, omar.id)

        # ------------------------------------------------------------------
        section("6. CSV export")
        clock.value = datetime(2026, 12, 10, 9, 0, 0)
        att.punch_attendance(sara.id)
        clock.value = datetime(2026, 12, 10, 16, 45, 0)
        att.punch_attendance(sara.id)
        att.mark_attendance(sara.id, "2026-12-09", "Present", "09:00", "17:00", "Manual entry")
        count = att.export_attendance_csv(csv_path)
        r.check("CSV file created", os.path.isfile(csv_path))
        with open(csv_path, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.reader(fh))
        header_idx = next((i for i, row in enumerate(rows) if row and row[0] == "Record ID"), -1)
        data = rows[header_idx + 1:] if header_idx >= 0 else []
        r.check("Summary header present", rows[0] == ["Attendance Report"])
        r.check("Two data rows exported", count == 2 and len(data) == 2, f"count={count}, rows={len(data)}")
        r.check("Rows contain Sara with correct hours",
                {row[4]: row[9] for row in data} == {"2026-12-10": "07:45", "2026-12-09": "08:00"}, str(data))
        r.check("Deleted employee absent from export", not any("Omar" in ",".join(row) for row in rows))
        filtered = att.export_attendance_csv(csv_path, date="2026-12-09", status="Present")
        r.check("Filtered export (date + status) returns 1 row", filtered == 1)
        r.expect_error("Export requires .csv extension", ValidationError,
                       att.export_attendance_csv, os.path.join(work_dir, "report.txt"))

        # ------------------------------------------------------------------
        section("7. Password change")
        sara_session = auth.login("sara", "Sara@123!", "staff")
        r.expect_error("Wrong current password rejected", ValidationError,
                       auth.change_password, sara_session.user.id, "nope", "NewPass123!", "NewPass123!")
        r.expect_error("Mismatched confirmation rejected", ValidationError,
                       auth.change_password, sara_session.user.id, "Sara@123!", "NewPass123!", "other")
        auth.change_password(sara_session.user.id, "Sara@123!", "NewPass123!", "NewPass123!")
        r.check("Login works with new password", auth.login("sara", "NewPass123!", "staff") is not None)
    finally:
        db.close()
        if os.path.exists(TEST_DB):
            os.remove(TEST_DB)
        shutil.rmtree(work_dir, ignore_errors=True)

    print("\n" + "=" * 70)
    print(f"RESULT: {r.passed} passed, {r.failed} failed")
    print("Temporary test database and files cleaned up.")
    return 0 if r.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())