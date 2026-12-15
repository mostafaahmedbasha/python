"""
main.py — Application entry point
=================================

Wires the three tiers together and launches the Tkinter UI:

    Database  (database.py)  ->  Services (service.py)  ->  AttendanceApp (gui.py)

Run:  python main.py        (default admin: admin / Admin@2026!)
"""
from __future__ import annotations

import os
import sys

from database import Database
from service import AttendanceService, AuthService, EmployeeService

DB_PATH = "company.db"


def main() -> int:
    if getattr(sys, "frozen", False):
        data_root = os.path.join(
            os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
            "M5Attendance",
        )
        os.makedirs(data_root, exist_ok=True)
        os.chdir(data_root)
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        os.chdir(base_dir)

    # Import the GUI lazily so a missing Tk gives a clear message instead of a traceback.
    try:
        from gui import AttendanceApp
    except ImportError as exc:
        print(f"Cannot start the GUI: {exc}\nInstall Tk support (e.g. 'sudo apt install python3-tk').",
              file=sys.stderr)
        return 1

    db = Database(DB_PATH)
    try:
        db.create_tables()
        auth = AuthService(db)
        employees = EmployeeService(db, avatar_dir="avatars")
        attendance = AttendanceService(db)
        auth.seed_default_admin("admin", "Admin@2026!")
        app = AttendanceApp(auth, employees, attendance)
        app.mainloop()
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())