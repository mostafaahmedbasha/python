"""
service.py — Business Logic Layer
=================================

Coordinates the domain model (``models.py``) and data access (``database.py``).

Strict rules for this layer:
    * Every invalid operation raises ``ValidationError``.
    * NO tkinter, NO messagebox.
"""
from __future__ import annotations

import calendar
import csv
import hashlib
import hmac
import os
import secrets
import shutil
import sqlite3
from datetime import datetime
from typing import Callable, Dict, List, Optional, Tuple

from database import Database
from models import (
    AVATAR_EXTENSIONS,
    DATE_FMT,
    STATUSES,
    TIME_FMT,
    AttendanceRecord,
    CalendarDayState,
    Employee,
    UserAccount,
    ValidationError,
    compute_worked_hours,
    hours_to_hhmm,
    require_text,
    time_to_seconds,
    validate_date,
    validate_id,
    validate_password,
    validate_role,
    validate_status,
    validate_username,
)


def require_permission(db: Database, actor_employee_id: Optional[int],
                      allowed_roles: Tuple[str, ...] = ("admin",)) -> Optional[sqlite3.Row]:
    """Enforce role permissions in the service layer."""
    if actor_employee_id is None:
        return None
    employee_id = validate_id(actor_employee_id, "Actor employee ID")
    employee = db.get_employee(employee_id)
    if employee is None or not employee["is_active"]:
        raise ValidationError("The acting account is inactive.")
    account = db.get_user_by_employee(employee_id)
    if account is None or not account["is_active"]:
        raise ValidationError("The acting account is inactive.")
    if account["role"] not in allowed_roles:
        raise ValidationError("You do not have permission to perform this action.")
    return employee


def hash_password(password: str) -> str:
    """Create a salted PBKDF2-SHA256 password hash."""
    salt = secrets.token_hex(16)
    iterations = 310_000
    digest = hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"),
                                 salt.encode("ascii"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


def _password_matches(password: str, stored_hash: str) -> bool:
    if stored_hash.startswith("pbkdf2_sha256$"):
        try:
            _name, iterations, salt, expected = stored_hash.split("$", 3)
            actual = hashlib.pbkdf2_hmac(
                "sha256",
                str(password).encode("utf-8"),
                salt.encode("ascii"),
                int(iterations),
            ).hex()
            return hmac.compare_digest(actual, expected)
        except (ValueError, UnicodeEncodeError):
            return False
    # Upgrade legacy SHA-256 records after a successful login.
    legacy = hashlib.sha256(str(password).encode("utf-8")).hexdigest()
    return hmac.compare_digest(legacy, stored_hash or "")


class Session:
    """The authenticated user and their linked employee profile."""

    def __init__(self, user: UserAccount, employee: Employee) -> None:
        self.user = user
        self.employee = employee

    @property
    def is_admin(self) -> bool:
        return self.user.is_admin

    def __str__(self) -> str:
        return f"Session<{self.user.username} / {self.employee.name}>"


# ===========================================================================
# Authentication
# ===========================================================================
class AuthService:
    DEFAULT_ADMIN_USERNAME = "admin"
    DEFAULT_ADMIN_PASSWORD = "Admin@2026!"

    def __init__(self, db: Database) -> None:
        self.db = db

    def seed_default_admin(
        self,
        username: str = DEFAULT_ADMIN_USERNAME,
        password: str = DEFAULT_ADMIN_PASSWORD,
    ) -> bool:
        """Create the default admin (employee + account) if missing. Returns True if created."""
        if self.db.get_user_by_username(username):
            return False
        contact = "admin@company.local"
        if self.db.get_employee_by_contact(contact):
            contact = f"{username}@company.local"
        self.db.add_employee_with_user(
            "System Administrator", "admin", contact, "Administration", 8.0, None,
            username, hash_password(password), "admin", 1,
        )
        return True

    def _active_user_row(self, username: str, password: str):
        username = require_text(username, "Username", 30)
        if password is None or str(password) == "":
            raise ValidationError("Password is required.")
        row = self.db.get_user_by_username(username)
        if row is None:
            raise ValidationError("Invalid username or password.")
        locked_until = row["locked_until"] if "locked_until" in row.keys() else None
        if locked_until:
            try:
                locked = datetime.strptime(locked_until, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                locked = None
            if locked and locked > datetime.now():
                raise ValidationError("This account is temporarily locked. Try again later.")
        if not _password_matches(str(password), row["password_hash"]):
            attempts = int(row["failed_attempts"] or 0) + 1
            lock_until = None
            if attempts >= 5:
                lock_until = (datetime.now().replace(second=0, microsecond=0)
                              .replace(minute=(datetime.now().minute // 15 + 1) * 15 % 60))
            self.db.record_failed_login(row["id"], attempts,
                                        lock_until.strftime("%Y-%m-%d %H:%M:%S") if lock_until else None)
            raise ValidationError("Invalid username or password.")
        self.db.reset_failed_logins(row["id"])
        if not str(row["password_hash"]).startswith("pbkdf2_sha256$"):
            self.db.update_password_hash(row["id"], hash_password(str(password)))
        if not row["is_active"] or row["employee_id"] is None or not row["employee_active"]:
            raise ValidationError("This account has been revoked or deactivated. Contact your administrator.")
        return row

    def login(self, username: str, password: str, role: str) -> Session:
        role = validate_role(role)
        row = self._active_user_row(username, password)
        if row["role"] != role:
            raise ValidationError("The selected role does not match this account.")
        emp_row = self.db.get_employee(row["employee_id"])
        if emp_row is None:
            raise ValidationError("This account has been revoked or deactivated. Contact your administrator.")
        return Session(UserAccount.from_row(row), Employee.from_row(emp_row))

    def verify_for_punch(self, username: str, password: str) -> Employee:
        """Identity check for the quick face/biometric punch kiosk."""
        row = self._active_user_row(username, password)
        if not row["biometric_enabled"]:
            raise ValidationError("Quick check-in is disabled for this account.")
        emp_row = self.db.get_employee(row["employee_id"])
        if emp_row is None:
            raise ValidationError("Employee profile not found.")
        return Employee.from_row(emp_row)

    def change_password(self, user_id: int, old_password: str, new_password: str, confirm_password: str) -> None:
        user_id = validate_id(user_id, "User ID")
        row = self.db.get_user(user_id)
        if row is None or not row["is_active"]:
            raise ValidationError("Account not found or revoked.")
        if not _password_matches(str(old_password or ""), row["password_hash"]):
            raise ValidationError("Current password is incorrect.")
        new_password = validate_password(new_password, "New password")
        if new_password != confirm_password:
            raise ValidationError("New password and confirmation do not match.")
        if new_password == old_password:
            raise ValidationError("New password must be different from the current password.")
        self.db.update_password_hash(user_id, hash_password(new_password))

    def get_session_employee(self, employee_id: int) -> Employee:
        row = self.db.get_employee(employee_id)
        if row is None:
            raise ValidationError("Your employee profile no longer exists.")
        return Employee.from_row(row)


# ===========================================================================
# Employees
# ===========================================================================
class EmployeeService:
    def __init__(self, db: Database, avatar_dir: str = "avatars") -> None:
        self.db = db
        self.avatar_dir = avatar_dir

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _check_avatar_source(source: Optional[str]) -> Optional[str]:
        if not source:
            return None
        if not os.path.isfile(source):
            raise ValidationError(f"Avatar image not found: {source}")
        ext = os.path.splitext(source)[1].lower()
        if ext not in AVATAR_EXTENSIONS:
            raise ValidationError(f"Avatar must be an image ({', '.join(AVATAR_EXTENSIONS)}).")
        return source

    def _is_managed_file(self, path: Optional[str]) -> bool:
        if not path:
            return False
        managed = os.path.abspath(self.avatar_dir)
        return os.path.abspath(path).startswith(managed + os.sep)

    def _employee_files(self, emp: Employee) -> List[str]:
        files = set()
        if self._is_managed_file(emp.avatar_path) and os.path.isfile(emp.avatar_path):
            files.add(os.path.abspath(emp.avatar_path))
        if os.path.isdir(self.avatar_dir):
            prefix = f"emp_{emp.id}_"
            for name in os.listdir(self.avatar_dir):
                if name.startswith(prefix):
                    files.add(os.path.abspath(os.path.join(self.avatar_dir, name)))
        return sorted(files)

    # -- queries -----------------------------------------------------------
    def get_employee(self, employee_id: int) -> Employee:
        row = self.db.get_employee(validate_id(employee_id, "Employee ID"))
        if row is None:
            raise ValidationError("Employee not found.")
        return Employee.from_row(row)

    def list_employees(self) -> List[Employee]:
        return [Employee.from_row(r) for r in self.db.list_employees()]

    def search_employees(self, term: str) -> List[Employee]:
        term = (term or "").strip()
        if not term:
            return self.list_employees()
        if len(term) > 100:
            raise ValidationError("Search text is too long.")
        return [Employee.from_row(r) for r in self.db.search_employees(term)]

    # -- commands ----------------------------------------------------------
    def add_employee(
        self,
        name: str,
        role: str,
        contact: str,
        username: str,
        password: str,
        department: str = "General",
        expected_hours: float = 8.0,
        avatar_source: Optional[str] = None,
        acting_employee_id: Optional[int] = None,
    ) -> Employee:
        require_permission(self.db, acting_employee_id, ("admin",))
        emp = Employee(name=name, role=role, contact=contact,
                       department=department, expected_hours=expected_hours)
        username = validate_username(username)
        password = validate_password(password)
        avatar_source = self._check_avatar_source(avatar_source)
        if self.db.username_exists(username):
            raise ValidationError(f"Username '{username}' is already taken.")
        if self.db.get_employee_by_contact(emp.contact):
            raise ValidationError(f"Contact '{emp.contact}' is already registered to another employee.")
        emp.id = self.db.add_employee_with_user(
            emp.name, emp.role, emp.contact, emp.department, emp.expected_hours, None,
            username, hash_password(password), emp.role, 1,
        )
        emp.username = username
        if avatar_source:
            emp.avatar_path = self.set_avatar(emp.id, avatar_source)
        self.db.add_audit(acting_employee_id, "create", "employee", emp.id,
                          f"name={emp.name}; role={emp.role}; username={username}",
                          datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        return emp

    def update_employee(
        self,
        employee_id: int,
        name: str,
        role: str,
        contact: str,
        department: str,
        expected_hours: float,
        acting_employee_id: Optional[int] = None,
    ) -> Employee:
        require_permission(self.db, acting_employee_id, ("admin",))
        current = self.get_employee(employee_id)
        updated = Employee(id=current.id, name=name, role=role, contact=contact,
                           department=department, expected_hours=expected_hours,
                           avatar_path=current.avatar_path, username=current.username)
        clash = self.db.get_employee_by_contact(updated.contact)
        if clash is not None and clash["id"] != current.id:
            raise ValidationError(f"Contact '{updated.contact}' is already registered to another employee.")
        if current.role == "admin" and updated.role != "admin" and self.db.count_active_admins() <= 1:
            raise ValidationError("Cannot change the role of the last administrator.")
        self.db.update_employee(updated.id, updated.name, updated.role, updated.contact,
                                updated.department, updated.expected_hours)
        self.db.add_audit(acting_employee_id, "update", "employee", updated.id,
                          f"name={updated.name}; role={updated.role}; department={updated.department}",
                          datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        return updated

    def set_avatar(self, employee_id: int, source_path: str) -> str:
        """Copy an image into the managed avatar folder and link it to the employee."""
        emp = self.get_employee(employee_id)
        source = self._check_avatar_source(source_path)
        if source is None:
            raise ValidationError("Please choose an image file.")
        os.makedirs(self.avatar_dir, exist_ok=True)
        ext = os.path.splitext(source)[1].lower()
        stamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
        dest = os.path.join(self.avatar_dir, f"emp_{emp.id}_{stamp}{ext}")
        shutil.copy2(source, dest)
        old = emp.avatar_path
        self.db.update_employee_avatar(emp.id, dest)
        if old and self._is_managed_file(old) and os.path.isfile(old) \
                and os.path.abspath(old) != os.path.abspath(dest):
            os.remove(old)
        return dest

    def delete_and_revoke(self, employee_id: int, acting_employee_id: Optional[int] = None) -> Dict[str, object]:
        """Permanently delete an employee, their attendance, login access and avatar files."""
        require_permission(self.db, acting_employee_id, ("admin",))
        emp = self.get_employee(employee_id)
        if acting_employee_id is not None and int(acting_employee_id) == emp.id:
            raise ValidationError("You cannot delete your own account while logged in.")
        if emp.role == "admin" and self.db.count_active_admins() <= 1:
            raise ValidationError("Cannot delete the last administrator account.")
        files = self._employee_files(emp)
        counts = self.db.delete_employee_permanently(emp.id)
        if counts["employees"] != 1:
            raise ValidationError("Employee could not be deleted (already removed?).")
        removed, failed = [], []
        for path in files:
            try:
                os.remove(path)
                removed.append(path)
            except OSError as exc:  # reported back to the caller, never swallowed
                failed.append(f"{path}: {exc}")
        return {
            "name": emp.name,
            "attendance_deleted": counts["attendance"],
            "accounts_revoked": counts["users"],
            "files_removed": removed,
            "file_errors": failed,
        }

    def set_employee_active(self, employee_id: int, is_active: bool,
                            acting_employee_id: Optional[int] = None) -> None:
        require_permission(self.db, acting_employee_id, ("admin",))
        emp = self.get_employee(employee_id)
        if not is_active and emp.role == "admin" and self.db.count_active_admins() <= 1:
            raise ValidationError("Cannot deactivate the last administrator.")
        account = self.db.get_user_by_employee(emp.id)
        if account is None:
            raise ValidationError("This employee has no login account.")
        self.db.set_employee_active(emp.id, is_active)
        self.db.set_user_active(account["id"], is_active)
        self.db.add_audit(acting_employee_id, "deactivate" if not is_active else "activate",
                          "employee", emp.id, f"username={account['username']}",
                          datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def change_username(self, employee_id: int, username: str,
                        acting_employee_id: Optional[int] = None) -> str:
        require_permission(self.db, acting_employee_id, ("admin",))
        username = validate_username(username)
        account = self.db.get_user_by_employee(validate_id(employee_id, "Employee ID"))
        if account is None:
            raise ValidationError("This employee has no login account.")
        clash = self.db.get_user_by_username(username)
        if clash is not None and clash["id"] != account["id"]:
            raise ValidationError(f"Username '{username}' is already taken.")
        self.db.update_username(account["id"], username)
        self.db.add_audit(acting_employee_id, "update_username", "employee", employee_id,
                          f"username={username}", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        return username

    def leave_balance(self, employee_id: int, year: Optional[int] = None) -> Dict[str, int]:
        if year is None:
            year = datetime.now().year
        year = int(year)
        row = self.db.get_leave_balance(employee_id, year)
        used = self.db.count_leave_days(employee_id, year)
        return {"annual": int(row["annual_days"]), "used": used,
                "remaining": max(0, int(row["annual_days"]) - used)}


# ===========================================================================
# Attendance
# ===========================================================================
class AttendanceService:
    def __init__(self, db: Database, clock: Optional[Callable[[], datetime]] = None) -> None:
        self.db = db
        self._clock = clock or datetime.now

    # -- helpers -----------------------------------------------------------
    def now(self) -> datetime:
        return self._clock()

    def today(self) -> str:
        return self.now().strftime(DATE_FMT)

    def _require_employee(self, employee_id: int):
        employee_id = validate_id(employee_id, "Employee ID")
        row = self.db.get_employee(employee_id)
        if row is None:
            raise ValidationError("Employee not found.")
        if not row["is_active"]:
            raise ValidationError("This employee has been deactivated.")
        return row

    def _require_record(self, record_id: int) -> AttendanceRecord:
        row = self.db.get_attendance_by_id(validate_id(record_id, "Record ID"))
        if row is None:
            raise ValidationError("Attendance record not found.")
        return AttendanceRecord.from_row(row)

    def _check_not_future(self, date: str, status: str) -> None:
        if status != "Leave" and date > self.today():
            raise ValidationError(f"Cannot mark '{status}' for a future date ({date}). Only leave can be planned ahead.")

    def _persist(self, record: AttendanceRecord, existing_id: Optional[int]) -> AttendanceRecord:
        if existing_id is None:
            record.id = self.db.insert_attendance(record.employee_id, record.date, record.status,
                                                  record.check_in, record.check_out,
                                                  record.worked_hours, record.notes)
        else:
            self.db.update_attendance(existing_id, record.status, record.check_in, record.check_out,
                                      record.worked_hours, record.notes)
            record.id = existing_id
        return record

    # -- manual marking ----------------------------------------------------
    def mark_attendance(self, employee_id: int, date: str, status: str,
                        check_in: Optional[str] = None, check_out: Optional[str] = None,
                        notes: str = "", acting_employee_id: Optional[int] = None) -> AttendanceRecord:
        require_permission(self.db, acting_employee_id, ("admin", "manager", "deputy_manager"))
        emp = self._require_employee(employee_id)
        date = validate_date(date)
        status = validate_status(status)
        self._check_not_future(date, status)
        if self.db.get_attendance(emp["id"], date) is not None:
            raise ValidationError(f"Attendance for {emp['name']} on {date} already exists. Edit it instead.")
        if status != "Present":
            check_in = check_out = None
        record = AttendanceRecord(employee_id=emp["id"], employee_name=emp["name"], role=emp["role"],
                                  date=date, status=status, check_in=check_in,
                                  check_out=check_out, notes=notes,
                                  worked_hours=0.0 if check_in else emp["expected_hours"])
        record = self._persist(record, None)
        self.db.add_audit(acting_employee_id, "create", "attendance", record.id,
                          f"employee_id={employee_id}; date={date}; status={status}",
                          datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        return record

    def update_attendance(self, record_id: int, status: str, check_in: Optional[str] = None,
                          check_out: Optional[str] = None, notes: str = "",
                          acting_employee_id: Optional[int] = None) -> AttendanceRecord:
        require_permission(self.db, acting_employee_id, ("admin", "manager", "deputy_manager"))
        current = self._require_record(record_id)
        status = validate_status(status)
        self._check_not_future(current.date, status)
        if status != "Present":
            check_in = check_out = None
        emp = self._require_employee(current.employee_id)
        record = AttendanceRecord(employee_id=current.employee_id, employee_name=current.employee_name,
                                  role=current.role, date=current.date, status=status,
                                  check_in=check_in, check_out=check_out, notes=notes,
                                  worked_hours=0.0 if check_in else emp["expected_hours"])
        record = self._persist(record, current.id)
        self.db.add_audit(acting_employee_id, "update", "attendance", record.id,
                          f"status={status}; check_in={check_in or ''}; check_out={check_out or ''}",
                          datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        return record

    def save_day(self, employee_id: int, date: str, status: str, check_in: Optional[str] = None,
                 check_out: Optional[str] = None, notes: str = "",
                 acting_employee_id: Optional[int] = None) -> AttendanceRecord:
        """Insert or update one employee's record for a day (used by the calendar)."""
        require_permission(self.db, acting_employee_id, ("admin", "manager", "deputy_manager"))
        self._require_employee(employee_id)
        existing = self.db.get_attendance(validate_id(employee_id, "Employee ID"), validate_date(date))
        if existing is None:
            return self.mark_attendance(employee_id, date, status, check_in, check_out, notes, acting_employee_id)
        return self.update_attendance(existing["id"], status, check_in, check_out, notes, acting_employee_id)

    def delete_attendance(self, record_id: int, acting_employee_id: Optional[int] = None) -> None:
        require_permission(self.db, acting_employee_id, ("admin", "manager", "deputy_manager"))
        record = self._require_record(record_id)
        self.db.delete_attendance(record.id)
        self.db.add_audit(acting_employee_id, "delete", "attendance", record.id,
                          f"employee_id={record.employee_id}; date={record.date}",
                          datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def leave_balance(self, employee_id: int, year: Optional[int] = None) -> Dict[str, int]:
        employee_id = validate_id(employee_id, "Employee ID")
        self._require_employee(employee_id)
        if year is None:
            year = datetime.now().year
        year = int(year)
        row = self.db.get_leave_balance(employee_id, year)
        used = self.db.count_leave_days(employee_id, year)
        return {"annual": int(row["annual_days"]), "used": used,
                "remaining": max(0, int(row["annual_days"]) - used)}

    def assign_shift(self, employee_id: int, name: str, start_time: str, end_time: str,
                     expected_hours: Optional[float] = None,
                     acting_employee_id: Optional[int] = None) -> Dict[str, object]:
        require_permission(self.db, acting_employee_id, ("admin", "manager"))
        employee_id = validate_id(employee_id, "Employee ID")
        self._require_employee(employee_id)
        name = require_text(name, "Shift name", 60)
        start_time = validate_time(start_time, "Shift start")
        end_time = validate_time(end_time, "Shift end")
        if start_time is None or end_time is None:
            raise ValidationError("Both shift start and end are required.")
        start_seconds, end_seconds = time_to_seconds(start_time), time_to_seconds(end_time)
        if end_seconds <= start_seconds:
            raise ValidationError("Shift end must be after shift start.")
        if expected_hours is None:
            expected_hours = round((end_seconds - start_seconds) / 3600.0, 2)
        shift_id = self.db.assign_shift(employee_id, name, start_time, end_time, float(expected_hours))
        self.db.add_audit(acting_employee_id, "assign_shift", "shift", shift_id,
                          f"employee_id={employee_id}; name={name}; start={start_time}; end={end_time}",
                          datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        return {"id": shift_id, "name": name, "start_time": start_time,
                "end_time": end_time, "expected_hours": float(expected_hours)}

    def submit_leave(self, employee_id: int, date: str, notes: str = "") -> AttendanceRecord:
        emp = self._require_employee(employee_id)
        date = validate_date(date)
        notes = (notes or "").strip() or "Leave request"
        balance = self.leave_balance(employee_id, int(date[:4]))
        existing = self.db.get_attendance(emp["id"], date)
        if existing is None and balance["remaining"] <= 0:
            raise ValidationError("No annual leave days remain for this year.")
        if existing is not None:
            if existing["check_in"]:
                raise ValidationError(f"You already punched in on {date}; leave cannot replace a worked day.")
            if existing["status"] == "Leave":
                raise ValidationError(f"Leave is already registered for {date}.")
            return self.update_attendance(existing["id"], "Leave", notes=notes)
        return self.mark_attendance(emp["id"], date, "Leave", notes=notes)

    # -- smart punch -------------------------------------------------------
    def punch_attendance(self, employee_id: int) -> Dict[str, object]:
        """1st punch = check-in, 2nd = check-out, 3rd+ = 'already_complete'."""
        emp = self._require_employee(employee_id)
        now = self.now()
        today = now.strftime(DATE_FMT)
        stamp = now.strftime(TIME_FMT)
        row = self.db.get_attendance(emp["id"], today)
        base = dict(employee_id=emp["id"], employee_name=emp["name"], role=emp["role"], date=today)

        if row is not None:
            current = AttendanceRecord.from_row(row)
            if current.check_in and current.check_out or (current.status == "Present"
                                                          and not current.check_in
                                                          and current.worked_hours > 0):
                self.db.add_audit(employee_id, "punch_complete", "attendance", current.id,
                                  f"date={today}; time={stamp}",
                                  datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                return {"action": "already_complete", "time": stamp, "date": today,
                        "worked_hours": current.worked_hours, "worked_hhmm": current.worked_hhmm,
                        "record": current}
            if current.check_in and not current.check_out:
                worked = compute_worked_hours(current.check_in, stamp)  # validates out >= in
                record = AttendanceRecord(status="Present", check_in=current.check_in,
                                          check_out=stamp, notes=current.notes, **base)
                self._persist(record, current.id)
                self.db.add_audit(employee_id, "check_out", "attendance", record.id,
                                  f"date={today}; time={stamp}",
                                  datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                return {"action": "check_out", "time": stamp, "date": today,
                        "worked_hours": worked, "worked_hhmm": hours_to_hhmm(worked), "record": record}
            # Existing Absent / Leave / empty Present record: the punch turns it into a shift.
            record = AttendanceRecord(status="Present", check_in=stamp, notes=current.notes, **base)
            self._persist(record, current.id)
        else:
            record = AttendanceRecord(status="Present", check_in=stamp, **base)
            self._persist(record, None)
        self.db.add_audit(employee_id, "check_in", "attendance", record.id,
                          f"date={today}; time={stamp}",
                          datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        return {"action": "check_in", "time": stamp, "date": today,
                "worked_hours": 0.0, "worked_hhmm": "00:00", "record": record}

    # -- dashboards --------------------------------------------------------
    def today_summary(self, employee_id: int) -> Dict[str, object]:
        emp = self._require_employee(employee_id)
        now = self.now()
        row = self.db.get_attendance(emp["id"], now.strftime(DATE_FMT))
        record = AttendanceRecord.from_row(row) if row else None
        worked, state = 0.0, "not_started"
        if record is not None:
            if record.is_incomplete:
                state = "in_progress"
                elapsed = time_to_seconds(now.strftime(TIME_FMT)) - time_to_seconds(record.check_in)
                worked = max(0.0, elapsed / 3600.0)
            elif record.is_complete:
                state, worked = "complete", record.worked_hours
            elif record.status == "Absent":
                state = "absent"
            elif record.status == "Leave":
                state = "leave"
        expected = float(emp["expected_hours"])
        overtime = max(0.0, worked - expected) if state == "complete" else 0.0
        late_minutes = 0
        shifts = self.db.list_shifts(emp["id"])
        if record is not None and record.check_in and shifts:
            shift = shifts[0]
            scheduled = time_to_seconds(shift["start_time"])
            actual = time_to_seconds(record.check_in)
            late_minutes = max(0, (actual - scheduled) // 60)
        return {"record": record, "state": state, "worked_hours": worked,
                "worked_hhmm": hours_to_hhmm(worked), "expected_hours": expected,
                "expected_hhmm": hours_to_hhmm(expected),
                "progress": min(1.0, worked / expected) if expected else 0.0,
                "overtime_hours": overtime, "overtime_hhmm": hours_to_hhmm(overtime),
                "late_minutes": late_minutes}

    def last_activity(self, employee_id: int) -> Optional[Dict[str, str]]:
        self._require_employee(employee_id)
        row = self.db.latest_activity(employee_id)
        if row is None:
            return None
        if row["check_out"]:
            return {"type": "check_out", "date": row["date"], "time": row["check_out"]}
        return {"type": "check_in", "date": row["date"], "time": row["check_in"]}

    # -- calendar colour state engine -----------------------------------------
    def get_month_calendar_states(self, employee_id: int, year: int, month: int) -> List[CalendarDayState]:
        emp = self._require_employee(employee_id)
        year, month = self._validate_year_month(year, month)
        ym = f"{year:04d}-{month:02d}"
        records = {r["date"]: AttendanceRecord.from_row(r)
                   for r in self.db.get_month_attendance(emp["id"], ym)}
        today = self.today()
        states: List[CalendarDayState] = []
        for day in range(1, calendar.monthrange(year, month)[1] + 1):
            date = f"{ym}-{day:02d}"
            rec = records.get(date)
            if rec is None:
                states.append(CalendarDayState(date, day, "none", "", "Upcoming" if date > today else "No record"))
            elif rec.status == "Absent":
                states.append(CalendarDayState(date, day, "absent", "-", "Absent", rec))
            elif rec.status == "Leave":
                states.append(CalendarDayState(date, day, "leave", "-", "Leave", rec))
            elif rec.is_incomplete:
                label = "In progress" if date == today else "Missing check-out"
                states.append(CalendarDayState(date, day, "incomplete", "00:00", label, rec))
            else:  # Present with a complete shift (punched or manually recorded)
                states.append(CalendarDayState(date, day, "complete", rec.worked_hhmm, "Complete", rec))
        return states

    def month_total_hours(self, employee_id: int, year: int, month: int) -> Tuple[float, str]:
        self._require_employee(employee_id)
        year, month = self._validate_year_month(year, month)
        total = self.db.sum_month_worked_hours(int(employee_id), f"{year:04d}-{month:02d}")
        return total, hours_to_hhmm(total)

    @staticmethod
    def _validate_year_month(year: int, month: int) -> Tuple[int, int]:
        try:
            year, month = int(year), int(month)
        except (TypeError, ValueError):
            raise ValidationError("Year and month must be numbers.") from None
        if not 1 <= month <= 12:
            raise ValidationError("Month must be between 1 and 12.")
        if not 1900 <= year <= 9999:
            raise ValidationError("Year is out of range.")
        return year, month

    # -- reports -------------------------------------------------------------
    @staticmethod
    def _normalise_filters(date: Optional[str], employee_id: Optional[int], status: Optional[str]):
        date = validate_date(date) if date and str(date).strip() else None
        employee_id = validate_id(employee_id, "Employee ID") if employee_id else None
        status = None if not status or str(status).strip().lower() == "all" else validate_status(status)
        return date, employee_id, status

    def list_records(self, date: Optional[str] = None, employee_id: Optional[int] = None,
                     status: Optional[str] = None) -> List[AttendanceRecord]:
        date, employee_id, status = self._normalise_filters(date, employee_id, status)
        return [AttendanceRecord.from_row(r) for r in self.db.list_attendance(date, employee_id, status)]

    def daily_counts(self, date: Optional[str] = None) -> Dict[str, int]:
        counts = self.db.daily_status_counts(validate_date(date) if date else self.today())
        return {s: counts.get(s, 0) for s in STATUSES}

    def list_audit(self, limit: int = 500, acting_employee_id: Optional[int] = None) -> List[Dict[str, object]]:
        require_permission(self.db, acting_employee_id, ("admin",))
        return [dict(row) for row in self.db.list_audit(limit)]

    def backup_database(self, destination: str, acting_employee_id: Optional[int] = None) -> str:
        require_permission(self.db, acting_employee_id, ("admin",))
        destination = require_text(destination, "Backup path", 1000)
        saved = self.db.backup(destination)
        self.db.add_audit(acting_employee_id, "backup", "database", None, saved,
                          datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        return saved

    def export_attendance_csv(self, path: str, date: Optional[str] = None,
                              employee_id: Optional[int] = None, status: Optional[str] = None) -> int:
        """Write a filtered (or full) attendance report to CSV. Returns data-row count."""
        path = require_text(path, "File path", 1000)
        if not path.lower().endswith(".csv"):
            raise ValidationError("Export file must have a .csv extension.")
        records = self.list_records(date, employee_id, status)
        totals = {s: sum(1 for r in records if r.status == s) for s in STATUSES}
        total_hours = sum(r.worked_hours for r in records if r.status == "Present")
        filters = (f"date={date or 'All'}; employee_id={employee_id or 'All'}; "
                   f"status={status or 'All'}")
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(["Attendance Report"])
            writer.writerow(["Generated At", self.now().strftime("%Y-%m-%d %H:%M:%S")])
            writer.writerow(["Filters", filters])
            writer.writerow(["Total Records", len(records)])
            for s in STATUSES:
                writer.writerow([s, totals[s]])
            writer.writerow(["Total Worked Hours", hours_to_hhmm(total_hours)])
            writer.writerow([])
            writer.writerow(["Record ID", "Employee ID", "Employee Name", "Role", "Date", "Status",
                             "Check In", "Check Out", "Worked Hours", "Worked (HH:MM)", "Notes"])
            for r in records:
                writer.writerow([r.id, r.employee_id, r.employee_name, r.role, r.date, r.status,
                                 r.check_in or "", r.check_out or "", f"{r.worked_hours:.2f}",
                                 r.worked_hhmm, r.notes])
        return len(records)

    def export_attendance_pdf(self, path: str, date: Optional[str] = None,
                              employee_id: Optional[int] = None,
                              status: Optional[str] = None) -> int:
        path = require_text(path, "File path", 1000)
        if not path.lower().endswith(".pdf"):
            raise ValidationError("Export file must have a .pdf extension.")
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas
        except ImportError:
            raise ValidationError("PDF export requires the optional 'reportlab' package.") from None
        records = self.list_records(date, employee_id, status)
        pdf = canvas.Canvas(path, pagesize=A4)
        width, height = A4
        pdf.setTitle("Attendance Report")
        pdf.drawString(40, height - 40, "Attendance Report")
        pdf.drawString(40, height - 60, f"Generated: {self.now().strftime('%Y-%m-%d %H:%M:%S')}")
        y = height - 90
        for record in records:
            line = (f"{record.date} | {record.employee_name} | {record.status} | "
                    f"{record.check_in or '-'}-{record.check_out or '-'} | "
                    f"{record.worked_hhmm}")
            pdf.drawString(40, y, line[:110])
            y -= 18
            if y < 40:
                pdf.showPage()
                y = height - 40
        pdf.save()
        return len(records)