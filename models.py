"""
models.py — Domain & Validation Layer
=====================================

Pure-Python domain objects and validation rules for the
Employee Attendance & Shift Management System.

Strict architectural rule for this layer:
    * NO tkinter
    * NO sqlite3
    * NO UI popups
Every violated business/input rule raises ``ValidationError``.
"""
from __future__ import annotations

import re
from datetime import date as _date, datetime
from typing import Any, Mapping, Optional


# ---------------------------------------------------------------------------
# Exception
# ---------------------------------------------------------------------------
class ValidationError(Exception):
    """Raised whenever a business or input rule is violated."""


# ---------------------------------------------------------------------------
# Domain constants
# ---------------------------------------------------------------------------
ROLES = ("admin", "manager", "deputy_manager", "engineer", "staff")
STATUSES = ("Present", "Absent", "Leave")
VISUAL_STATES = ("complete", "incomplete", "absent", "leave", "none")
AVATAR_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".bmp")

DATE_FMT = "%Y-%m-%d"
TIME_FMT = "%H:%M:%S"

MAX_NAME_LEN = 80
MAX_NOTES_LEN = 500

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,30}$")
_PHONE_RE = re.compile(r"^\+?[0-9\s\-()]{6,20}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------------------
# Reusable validators / helpers
# ---------------------------------------------------------------------------
def require_text(value: Any, field: str, max_len: int = 100) -> str:
    """Return a stripped, non-empty string or raise ValidationError."""
    if value is None:
        raise ValidationError(f"{field} is required.")
    text = str(value).strip()
    if not text:
        raise ValidationError(f"{field} is required.")
    if len(text) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters.")
    return text


def validate_date(value: Any) -> str:
    """Validate a date and normalise it to ``YYYY-MM-DD``."""
    if isinstance(value, datetime):
        return value.strftime(DATE_FMT)
    if isinstance(value, _date):
        return value.strftime(DATE_FMT)
    text = require_text(value, "Date", 10)
    if not _DATE_RE.match(text):
        raise ValidationError("Date must be in YYYY-MM-DD format.")
    try:
        datetime.strptime(text, DATE_FMT)
    except ValueError:
        raise ValidationError(f"'{text}' is not a valid calendar date.") from None
    return text


def validate_time(value: Any, field: str = "Time") -> Optional[str]:
    """Validate an optional time; accepts HH:MM or HH:MM:SS, returns HH:MM:SS."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    for fmt in (TIME_FMT, "%H:%M"):
        try:
            return datetime.strptime(text, fmt).strftime(TIME_FMT)
        except ValueError:
            continue
    raise ValidationError(f"{field} must be in HH:MM or HH:MM:SS format (24-hour).")


def time_to_seconds(value: str) -> int:
    """Convert a normalised HH:MM:SS string to seconds since midnight."""
    hours, minutes, seconds = (int(part) for part in value.split(":"))
    return hours * 3600 + minutes * 60 + seconds


def compute_worked_hours(check_in: Any, check_out: Any) -> float:
    """Exact decimal hours between check-in and check-out (same day)."""
    ci = validate_time(check_in, "Check-in")
    co = validate_time(check_out, "Check-out")
    if ci is None or co is None:
        raise ValidationError("Both check-in and check-out are required to compute hours.")
    diff = time_to_seconds(co) - time_to_seconds(ci)
    if diff < 0:
        raise ValidationError("Check-out time cannot be earlier than check-in time.")
    return round(diff / 3600.0, 4)


def hours_to_hhmm(hours: Any) -> str:
    """Format decimal hours as HH:MM (e.g. 8.5 -> '08:30')."""
    try:
        value = max(0.0, float(hours or 0.0))
    except (TypeError, ValueError):
        value = 0.0
    total_minutes = int(round(value * 60))
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def validate_role(role: Any) -> str:
    text = require_text(role, "Role", 30).lower()
    if text not in ROLES:
        raise ValidationError(f"Role must be one of: {', '.join(ROLES)}.")
    return text


def validate_status(status: Any) -> str:
    text = require_text(status, "Status", 20).capitalize()
    if text not in STATUSES:
        raise ValidationError(f"Status must be one of: {', '.join(STATUSES)}.")
    return text


def validate_username(username: Any) -> str:
    text = require_text(username, "Username", 30)
    if not _USERNAME_RE.match(text):
        raise ValidationError(
            "Username must be 3-30 characters: letters, digits, '.', '_' or '-' only."
        )
    return text


def validate_password(password: Any, field: str = "Password") -> str:
    if password is None or str(password) == "":
        raise ValidationError(f"{field} is required.")
    text = str(password)
    if len(text) < 8:
        raise ValidationError(f"{field} must be at least 8 characters.")
    if len(text) > 128:
        raise ValidationError(f"{field} must be at most 128 characters.")
    if text != text.strip():
        raise ValidationError(f"{field} must not start or end with spaces.")
    return text


def validate_contact(contact: Any) -> str:
    text = require_text(contact, "Contact", 100)
    if not (_PHONE_RE.match(text) or _EMAIL_RE.match(text)):
        raise ValidationError("Contact must be a valid phone number (6-20 digits) or e-mail address.")
    return text


def validate_expected_hours(value: Any) -> float:
    try:
        hours = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValidationError("Expected hours must be a number.") from None
    if not 0 < hours <= 24:
        raise ValidationError("Expected hours must be greater than 0 and at most 24.")
    return round(hours, 2)


def validate_id(value: Any, field: str = "ID") -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{field} must be a whole number.") from None
    if number <= 0:
        raise ValidationError(f"{field} must be positive.")
    return number


def initials_of(name: str) -> str:
    parts = [p for p in str(name or "").split() if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def _row_get(row: Mapping[str, Any], key: str, default: Any = None) -> Any:
    """Read a key from any mapping-like row (dict or DB row) safely."""
    try:
        keys = row.keys()
    except AttributeError:
        return default
    return row[key] if key in keys else default


# ---------------------------------------------------------------------------
# Domain classes
# ---------------------------------------------------------------------------
class Employee:
    """A company employee. All attributes are validated on assignment."""

    def __init__(
        self,
        name: str,
        role: str,
        contact: str,
        department: str = "General",
        expected_hours: float = 8.0,
        avatar_path: Optional[str] = None,
        is_active: bool = True,
        id: Optional[int] = None,
        username: Optional[str] = None,
    ) -> None:
        self.id = id
        self.name = name
        self.role = role
        self.contact = contact
        self.department = department
        self.expected_hours = expected_hours
        self.avatar_path = avatar_path
        self.is_active = is_active
        self.username = username  # convenience (from linked account), not validated here

    # -- properties --------------------------------------------------------
    @property
    def name(self) -> str:
        return self._name

    @name.setter
    def name(self, value: str) -> None:
        self._name = require_text(value, "Name", MAX_NAME_LEN)

    @property
    def role(self) -> str:
        return self._role

    @role.setter
    def role(self, value: str) -> None:
        self._role = validate_role(value)

    @property
    def contact(self) -> str:
        return self._contact

    @contact.setter
    def contact(self, value: str) -> None:
        self._contact = validate_contact(value)

    @property
    def department(self) -> str:
        return self._department

    @department.setter
    def department(self, value: str) -> None:
        text = str(value).strip() if value is not None else ""
        self._department = require_text(text or "General", "Department", 60)

    @property
    def expected_hours(self) -> float:
        return self._expected_hours

    @expected_hours.setter
    def expected_hours(self, value: float) -> None:
        self._expected_hours = validate_expected_hours(value)

    @property
    def avatar_path(self) -> Optional[str]:
        return self._avatar_path

    @avatar_path.setter
    def avatar_path(self, value: Optional[str]) -> None:
        text = str(value).strip() if value else ""
        self._avatar_path = text or None

    @property
    def is_active(self) -> bool:
        return self._is_active

    @is_active.setter
    def is_active(self, value: Any) -> None:
        self._is_active = bool(value)

    @property
    def initials(self) -> str:
        return initials_of(self.name)

    @property
    def expected_hhmm(self) -> str:
        return hours_to_hhmm(self.expected_hours)

    # -- factories ---------------------------------------------------------
    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> "Employee":
        return cls(
            id=row["id"],
            name=row["name"],
            role=row["role"],
            contact=row["contact"],
            department=_row_get(row, "department", "General") or "General",
            expected_hours=_row_get(row, "expected_hours", 8.0) or 8.0,
            avatar_path=_row_get(row, "avatar_path"),
            is_active=_row_get(row, "is_active", 1),
            username=_row_get(row, "username"),
        )

    def __str__(self) -> str:
        return f"Employee #{self.id}: {self.name} ({self.role}, {self.department})"

    def __repr__(self) -> str:
        return f"<Employee id={self.id} name={self.name!r} role={self.role!r}>"


class UserAccount:
    """A login account linked to an employee. Never stores plaintext passwords."""

    def __init__(
        self,
        username: str,
        role: str,
        employee_id: Optional[int] = None,
        biometric_enabled: bool = True,
        is_active: bool = True,
        id: Optional[int] = None,
    ) -> None:
        self.id = id
        self.employee_id = employee_id
        self.username = username
        self.role = role
        self.biometric_enabled = biometric_enabled
        self.is_active = is_active

    @property
    def username(self) -> str:
        return self._username

    @username.setter
    def username(self, value: str) -> None:
        self._username = validate_username(value)

    @property
    def role(self) -> str:
        return self._role

    @role.setter
    def role(self, value: str) -> None:
        self._role = validate_role(value)

    @property
    def biometric_enabled(self) -> bool:
        return self._biometric_enabled

    @biometric_enabled.setter
    def biometric_enabled(self, value: Any) -> None:
        self._biometric_enabled = bool(value)

    @property
    def is_active(self) -> bool:
        return self._is_active

    @is_active.setter
    def is_active(self, value: Any) -> None:
        self._is_active = bool(value)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def can_manage_attendance(self) -> bool:
        return self.role in ("admin", "manager")

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> "UserAccount":
        return cls(
            id=row["id"],
            employee_id=row["employee_id"],
            username=row["username"],
            role=row["role"],
            biometric_enabled=_row_get(row, "biometric_enabled", 1),
            is_active=_row_get(row, "is_active", 1),
        )

    def __str__(self) -> str:
        state = "active" if self.is_active else "revoked"
        return f"User '{self.username}' [{self.role}] ({state})"


class AttendanceRecord:
    """One employee's attendance for one date."""

    def __init__(
        self,
        employee_id: int,
        date: str,
        status: str,
        check_in: Optional[str] = None,
        check_out: Optional[str] = None,
        worked_hours: float = 0.0,
        notes: Optional[str] = "",
        id: Optional[int] = None,
        employee_name: str = "",
        role: str = "",
    ) -> None:
        self.id = id
        self.employee_id = validate_id(employee_id, "Employee ID")
        self.employee_name = employee_name or ""
        self.role = role or ""
        self.date = validate_date(date)
        self.status = validate_status(status)
        self.check_in = validate_time(check_in, "Check-in")
        self.check_out = validate_time(check_out, "Check-out")
        self.notes = notes
        self._validate_shift(worked_hours)

    # -- validation --------------------------------------------------------
    def _validate_shift(self, worked_hours: Any) -> None:
        if self.status != "Present" and (self.check_in or self.check_out):
            raise ValidationError("Check-in/check-out times are only allowed for 'Present' records.")
        if self.check_out and not self.check_in:
            raise ValidationError("Check-out cannot be recorded without a check-in.")
        if self.check_in and self.check_out:
            self.worked_hours = compute_worked_hours(self.check_in, self.check_out)
        elif self.check_in:
            self.worked_hours = 0.0
        elif self.status == "Present":
            try:
                hours = float(worked_hours or 0.0)
            except (TypeError, ValueError):
                raise ValidationError("Worked hours must be a number.") from None
            if not 0 <= hours <= 24:
                raise ValidationError("Worked hours must be between 0 and 24.")
            self.worked_hours = round(hours, 4)
        else:
            self.worked_hours = 0.0

    @property
    def notes(self) -> str:
        return self._notes

    @notes.setter
    def notes(self, value: Optional[str]) -> None:
        text = str(value).strip() if value else ""
        if len(text) > MAX_NOTES_LEN:
            raise ValidationError(f"Notes must be at most {MAX_NOTES_LEN} characters.")
        self._notes = text

    # -- derived state -----------------------------------------------------
    @property
    def is_complete(self) -> bool:
        if self.status != "Present":
            return False
        if self.check_in:
            return self.check_out is not None
        return self.worked_hours > 0

    @property
    def is_incomplete(self) -> bool:
        return self.status == "Present" and self.check_in is not None and self.check_out is None

    @property
    def worked_hhmm(self) -> str:
        return hours_to_hhmm(self.worked_hours)

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> "AttendanceRecord":
        return cls(
            id=row["id"],
            employee_id=row["employee_id"],
            employee_name=_row_get(row, "employee_name", "") or "",
            role=_row_get(row, "role", "") or "",
            date=row["date"],
            status=row["status"],
            check_in=row["check_in"],
            check_out=row["check_out"],
            worked_hours=row["worked_hours"] or 0.0,
            notes=row["notes"],
        )

    def __str__(self) -> str:
        times = f"{self.check_in or '--'} → {self.check_out or '--'}"
        who = self.employee_name or f"#{self.employee_id}"
        return f"{self.date} | {who} | {self.status} | {times} | {self.worked_hhmm}"


class CalendarDayState:
    """Visual state of one day in the monthly attendance calendar."""

    def __init__(
        self,
        date: str,
        day_num: int,
        visual_state: str,
        worked_hours_str: str = "",
        status_label: str = "",
        record: Optional[AttendanceRecord] = None,
    ) -> None:
        self.date = validate_date(date)
        if not 1 <= int(day_num) <= 31:
            raise ValidationError("Day number must be between 1 and 31.")
        self.day_num = int(day_num)
        if visual_state not in VISUAL_STATES:
            raise ValidationError(f"Visual state must be one of: {', '.join(VISUAL_STATES)}.")
        self.visual_state = visual_state
        self.worked_hours_str = worked_hours_str
        self.status_label = status_label
        self.record = record

    def __str__(self) -> str:
        return f"{self.date} [{self.visual_state}] {self.worked_hours_str} {self.status_label}".strip()

    def __repr__(self) -> str:
        return f"<CalendarDayState {self.date} {self.visual_state}>"