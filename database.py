"""
database.py — Data Access Layer (SQLite only)
=============================================

All persistence for the Attendance & Shift Management System.

Strict rules for this layer:
    * Every SQL *value* is bound with ``?`` placeholders — never f-strings / ``%``.
      (Table/column identifiers cannot be bound by SQLite; the only place they are
      interpolated is ``_ensure_column`` and they are checked against a whitelist.)
    * NO business-logic calculations, NO tkinter, NO messagebox.
"""
from __future__ import annotations

import re
import sqlite3
import os
from typing import Any, Dict, List, Optional


SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS employees (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        name           TEXT NOT NULL,
        role           TEXT NOT NULL,
        contact        TEXT UNIQUE NOT NULL,
        department     TEXT DEFAULT 'General',
        expected_hours REAL NOT NULL DEFAULT 8.0 CHECK(expected_hours > 0),
        avatar_path    TEXT,
        is_active      INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS attendance (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        employee_id  INTEGER NOT NULL,
        date         TEXT NOT NULL,
        status       TEXT NOT NULL CHECK(status IN ('Present', 'Absent', 'Leave')),
        check_in     TEXT,
        check_out    TEXT,
        worked_hours REAL DEFAULT 0.0,
        notes        TEXT,
        UNIQUE(employee_id, date),
        FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,
        employee_id       INTEGER,
        username          TEXT UNIQUE NOT NULL,
        password_hash     TEXT NOT NULL,
        role              TEXT NOT NULL,
        biometric_enabled INTEGER NOT NULL DEFAULT 1,
        is_active         INTEGER NOT NULL DEFAULT 1,
        FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_log (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        actor_id     INTEGER,
        action       TEXT NOT NULL,
        entity_type  TEXT NOT NULL,
        entity_id    INTEGER,
        details      TEXT,
        created_at   TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS leave_balances (
        employee_id INTEGER NOT NULL,
        year        INTEGER NOT NULL,
        annual_days INTEGER NOT NULL DEFAULT 21,
        used_days   INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (employee_id, year),
        FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shifts (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        employee_id   INTEGER NOT NULL,
        name          TEXT NOT NULL,
        start_time    TEXT NOT NULL,
        end_time      TEXT NOT NULL,
        expected_hours REAL NOT NULL DEFAULT 8.0,
        is_active     INTEGER NOT NULL DEFAULT 1,
        FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_attendance_date ON attendance(date)",
    "CREATE INDEX IF NOT EXISTS idx_attendance_emp_date ON attendance(employee_id, date)",
    "CREATE INDEX IF NOT EXISTS idx_users_employee ON users(employee_id)",
)

# Columns added after the first release; migrated safely on older databases.
MIGRATIONS = (
    ("employees", "department", "TEXT DEFAULT 'General'"),
    ("employees", "expected_hours", "REAL NOT NULL DEFAULT 8.0"),
    ("employees", "avatar_path", "TEXT"),
    ("employees", "is_active", "INTEGER NOT NULL DEFAULT 1"),
    ("attendance", "check_in", "TEXT"),
    ("attendance", "check_out", "TEXT"),
    ("attendance", "worked_hours", "REAL DEFAULT 0.0"),
    ("attendance", "notes", "TEXT"),
    ("users", "biometric_enabled", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "is_active", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "failed_attempts", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "locked_until", "TEXT"),
)

_KNOWN_TABLES = frozenset({"employees", "attendance", "users", "audit_log", "leave_balances", "shifts"})
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DECL_RE = re.compile(r"^[A-Za-z0-9_ '.()\-]+$")

_EMPLOYEE_SELECT = """
    SELECT e.id, e.name, e.role, e.contact, e.department, e.expected_hours,
           e.avatar_path, e.is_active, u.username AS username
    FROM employees e
    LEFT JOIN users u ON u.employee_id = e.id
"""

_ATTENDANCE_SELECT = """
    SELECT a.id, a.employee_id, e.name AS employee_name, e.role AS role,
           a.date, a.status, a.check_in, a.check_out, a.worked_hours, a.notes
    FROM attendance a
    JOIN employees e ON e.id = a.employee_id
"""


def _like_pattern(term: str) -> str:
    """Escape LIKE wildcards in user text; the result is still bound with '?'."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class Database:
    """Thin, parameterised data-access wrapper around ``company.db``."""

    def __init__(self, path: str = "company.db") -> None:
        self.path = path
        self.conn: Optional[sqlite3.Connection] = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")

    # ------------------------------------------------------------------
    # Lifecycle & schema
    # ------------------------------------------------------------------
    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def backup(self, destination: str) -> str:
        if not destination.lower().endswith(".db"):
            raise ValueError("Backup file must have a .db extension.")
        destination = os.path.abspath(destination)
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        target = sqlite3.connect(destination)
        try:
            with target:
                self.conn.backup(target)
        finally:
            target.close()
        return destination

    def create_tables(self) -> None:
        with self.conn:
            for statement in SCHEMA_STATEMENTS:
                self.conn.execute(statement)
        for table, column, declaration in MIGRATIONS:
            self._ensure_column(table, column, declaration)

    def _ensure_column(self, table: str, column: str, declaration: str) -> bool:
        """Add a column if missing. Identifiers are whitelisted (cannot be bound)."""
        if table not in _KNOWN_TABLES:
            raise ValueError(f"Unknown table: {table}")
        if not _IDENTIFIER_RE.match(column) or not _DECL_RE.match(declaration):
            raise ValueError(f"Unsafe column definition: {column} {declaration}")
        existing = {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")}
        if column in existing:
            return False
        with self.conn:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
        return True

    # ------------------------------------------------------------------
    # Employees
    # ------------------------------------------------------------------
    def add_employee_with_user(
        self,
        name: str,
        role: str,
        contact: str,
        department: str,
        expected_hours: float,
        avatar_path: Optional[str],
        username: str,
        password_hash: str,
        user_role: str,
        biometric_enabled: int = 1,
    ) -> int:
        """Insert an employee and its login account atomically. Returns employee id."""
        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO employees (name, role, contact, department, expected_hours, avatar_path) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (name, role, contact, department, expected_hours, avatar_path),
            )
            employee_id = cursor.lastrowid
            self.conn.execute(
                "INSERT INTO users (employee_id, username, password_hash, role, biometric_enabled) "
                "VALUES (?, ?, ?, ?, ?)",
                (employee_id, username, password_hash, user_role, biometric_enabled),
            )
        return employee_id

    def update_employee(
        self,
        employee_id: int,
        name: str,
        role: str,
        contact: str,
        department: str,
        expected_hours: float,
    ) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE employees SET name = ?, role = ?, contact = ?, department = ?, expected_hours = ? "
                "WHERE id = ?",
                (name, role, contact, department, expected_hours, employee_id),
            )
            self.conn.execute("UPDATE users SET role = ? WHERE employee_id = ?", (role, employee_id))
        return cursor.rowcount

    def update_employee_avatar(self, employee_id: int, avatar_path: Optional[str]) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE employees SET avatar_path = ? WHERE id = ?", (avatar_path, employee_id)
            )
        return cursor.rowcount

    def get_employee(self, employee_id: int) -> Optional[sqlite3.Row]:
        return self.conn.execute(_EMPLOYEE_SELECT + " WHERE e.id = ?", (employee_id,)).fetchone()

    def get_employee_by_contact(self, contact: str) -> Optional[sqlite3.Row]:
        return self.conn.execute(
            "SELECT id, name FROM employees WHERE contact = ?", (contact,)
        ).fetchone()

    def list_employees(self) -> List[sqlite3.Row]:
        return self.conn.execute(_EMPLOYEE_SELECT + " ORDER BY e.name COLLATE NOCASE").fetchall()

    def search_employees(self, term: str) -> List[sqlite3.Row]:
        pattern = _like_pattern(term)
        return self.conn.execute(
            _EMPLOYEE_SELECT
            + " WHERE e.name LIKE ? ESCAPE '\\' OR e.role LIKE ? ESCAPE '\\'"
            "   OR e.contact LIKE ? ESCAPE '\\' OR e.department LIKE ? ESCAPE '\\'"
            "   OR u.username LIKE ? ESCAPE '\\'"
            " ORDER BY e.name COLLATE NOCASE",
            (pattern, pattern, pattern, pattern, pattern),
        ).fetchall()

    def count_active_admins(self) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS n FROM users u JOIN employees e ON e.id = u.employee_id "
            "WHERE u.role = ? AND u.is_active = 1 AND e.is_active = 1",
            ("admin",),
        ).fetchone()
        return int(row["n"])

    def delete_employee_permanently(self, employee_id: int) -> Dict[str, int]:
        """Delete the employee, their attendance and login rows in one transaction.

        ON DELETE CASCADE would handle children, but they are deleted explicitly too
        so revocation is guaranteed even on databases created without the FK clause.
        """
        with self.conn:
            attendance = self.conn.execute(
                "DELETE FROM attendance WHERE employee_id = ?", (employee_id,)
            ).rowcount
            users = self.conn.execute(
                "DELETE FROM users WHERE employee_id = ?", (employee_id,)
            ).rowcount
            employees = self.conn.execute(
                "DELETE FROM employees WHERE id = ?", (employee_id,)
            ).rowcount
        return {"employees": employees, "attendance": attendance, "users": users}

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    def get_user_by_username(self, username: str) -> Optional[sqlite3.Row]:
        return self.conn.execute(
            "SELECT u.id, u.employee_id, u.username, u.password_hash, u.role, "
            "       u.biometric_enabled, u.is_active, u.failed_attempts, u.locked_until, "
            "       e.is_active AS employee_active, e.name AS employee_name "
            "FROM users u LEFT JOIN employees e ON e.id = u.employee_id "
            "WHERE u.username = ?",
            (username,),
        ).fetchone()

    def get_user(self, user_id: int) -> Optional[sqlite3.Row]:
        return self.conn.execute(
            "SELECT id, employee_id, username, password_hash, role, biometric_enabled, is_active, "
            "       failed_attempts, locked_until "
            "FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

    def get_user_by_employee(self, employee_id: int) -> Optional[sqlite3.Row]:
        return self.conn.execute(
            "SELECT id, employee_id, username, password_hash, role, biometric_enabled, is_active, "
            "       failed_attempts, locked_until "
            "FROM users WHERE employee_id = ?",
            (employee_id,),
        ).fetchone()

    def username_exists(self, username: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
        return row is not None

    def update_password_hash(self, user_id: int, password_hash: str) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user_id)
            )
        return cursor.rowcount

    def set_user_active(self, user_id: int, is_active: bool) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE users SET is_active = ?, failed_attempts = 0, locked_until = NULL WHERE id = ?",
                (1 if is_active else 0, user_id),
            )
        return cursor.rowcount

    def set_employee_active(self, employee_id: int, is_active: bool) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE employees SET is_active = ? WHERE id = ?",
                (1 if is_active else 0, employee_id),
            )
        return cursor.rowcount

    def update_username(self, user_id: int, username: str) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE users SET username = ? WHERE id = ?", (username, user_id)
            )
        return cursor.rowcount

    def record_failed_login(self, user_id: int, attempts: int, locked_until: Optional[str]) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                (attempts, locked_until, user_id),
            )

    def reset_failed_logins(self, user_id: int) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE users SET failed_attempts = 0, locked_until = NULL WHERE id = ?",
                (user_id,),
            )

    def add_audit(self, actor_id: Optional[int], action: str, entity_type: str,
                  entity_id: Optional[int], details: str, created_at: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO audit_log (actor_id, action, entity_type, entity_id, details, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (actor_id, action, entity_type, entity_id, details, created_at),
            )

    def list_audit(self, limit: int = 500) -> List[sqlite3.Row]:
        return self.conn.execute(
            "SELECT id, actor_id, action, entity_type, entity_id, details, created_at "
            "FROM audit_log ORDER BY id DESC LIMIT ?",
            (max(1, min(limit, 5000)),),
        ).fetchall()

    def get_leave_balance(self, employee_id: int, year: int) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT annual_days, used_days FROM leave_balances WHERE employee_id = ? AND year = ?",
            (employee_id, year),
        ).fetchone()
        if row is None:
            with self.conn:
                self.conn.execute(
                    "INSERT INTO leave_balances (employee_id, year, annual_days, used_days) "
                    "VALUES (?, ?, 21, 0)",
                    (employee_id, year),
                )
            return self.conn.execute(
                "SELECT annual_days, used_days FROM leave_balances WHERE employee_id = ? AND year = ?",
                (employee_id, year),
            ).fetchone()
        return row

    def set_leave_balance(self, employee_id: int, year: int, annual_days: int, used_days: int) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO leave_balances (employee_id, year, annual_days, used_days) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(employee_id, year) DO UPDATE SET "
                "annual_days = excluded.annual_days, used_days = excluded.used_days",
                (employee_id, year, annual_days, used_days),
            )

    def count_leave_days(self, employee_id: int, year: int) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS n FROM attendance "
            "WHERE employee_id = ? AND status = 'Leave' AND date LIKE ?",
            (employee_id, f"{year:04d}-%"),
        ).fetchone()
        return int(row["n"])

    def assign_shift(self, employee_id: int, name: str, start_time: str,
                     end_time: str, expected_hours: float) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO shifts (employee_id, name, start_time, end_time, expected_hours) "
                "VALUES (?, ?, ?, ?, ?)",
                (employee_id, name, start_time, end_time, expected_hours),
            )
        return int(cursor.lastrowid)

    def list_shifts(self, employee_id: int) -> List[sqlite3.Row]:
        return self.conn.execute(
            "SELECT id, employee_id, name, start_time, end_time, expected_hours, is_active "
            "FROM shifts WHERE employee_id = ? AND is_active = 1 ORDER BY id",
            (employee_id,),
        ).fetchall()

    # ------------------------------------------------------------------
    # Attendance
    # ------------------------------------------------------------------
    def get_attendance(self, employee_id: int, date: str) -> Optional[sqlite3.Row]:
        return self.conn.execute(
            _ATTENDANCE_SELECT + " WHERE a.employee_id = ? AND a.date = ?", (employee_id, date)
        ).fetchone()

    def get_attendance_by_id(self, record_id: int) -> Optional[sqlite3.Row]:
        return self.conn.execute(_ATTENDANCE_SELECT + " WHERE a.id = ?", (record_id,)).fetchone()

    def insert_attendance(
        self,
        employee_id: int,
        date: str,
        status: str,
        check_in: Optional[str],
        check_out: Optional[str],
        worked_hours: float,
        notes: str,
    ) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO attendance (employee_id, date, status, check_in, check_out, worked_hours, notes) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (employee_id, date, status, check_in, check_out, worked_hours, notes),
            )
        return cursor.lastrowid

    def update_attendance(
        self,
        record_id: int,
        status: str,
        check_in: Optional[str],
        check_out: Optional[str],
        worked_hours: float,
        notes: str,
    ) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE attendance SET status = ?, check_in = ?, check_out = ?, worked_hours = ?, notes = ? "
                "WHERE id = ?",
                (status, check_in, check_out, worked_hours, notes, record_id),
            )
        return cursor.rowcount

    def delete_attendance(self, record_id: int) -> int:
        with self.conn:
            cursor = self.conn.execute("DELETE FROM attendance WHERE id = ?", (record_id,))
        return cursor.rowcount

    def list_attendance(
        self,
        date: Optional[str] = None,
        employee_id: Optional[int] = None,
        status: Optional[str] = None,
    ) -> List[sqlite3.Row]:
        clauses: List[str] = []
        params: List[Any] = []
        if date:
            clauses.append("a.date = ?")
            params.append(date)
        if employee_id:
            clauses.append("a.employee_id = ?")
            params.append(employee_id)
        if status:
            clauses.append("a.status = ?")
            params.append(status)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        query = _ATTENDANCE_SELECT + where + " ORDER BY a.date DESC, e.name COLLATE NOCASE"
        return self.conn.execute(query, params).fetchall()

    def get_month_attendance(self, employee_id: int, year_month: str) -> List[sqlite3.Row]:
        """All records of one employee whose date starts with ``YYYY-MM``."""
        return self.conn.execute(
            _ATTENDANCE_SELECT + " WHERE a.employee_id = ? AND a.date LIKE ? ORDER BY a.date",
            (employee_id, year_month + "-%"),
        ).fetchall()

    def sum_month_worked_hours(self, employee_id: int, year_month: str) -> float:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(worked_hours), 0) AS total FROM attendance "
            "WHERE employee_id = ? AND date LIKE ? AND status = ?",
            (employee_id, year_month + "-%", "Present"),
        ).fetchone()
        return float(row["total"])

    def daily_status_counts(self, date: str) -> Dict[str, int]:
        rows = self.conn.execute(
            "SELECT status, COUNT(*) AS n FROM attendance WHERE date = ? GROUP BY status", (date,)
        ).fetchall()
        return {row["status"]: int(row["n"]) for row in rows}

    def latest_activity(self, employee_id: int) -> Optional[sqlite3.Row]:
        return self.conn.execute(
            "SELECT date, check_in, check_out FROM attendance "
            "WHERE employee_id = ? AND check_in IS NOT NULL "
            "ORDER BY date DESC LIMIT 1",
            (employee_id,),
        ).fetchone()