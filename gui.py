"""
gui.py — Presentation Layer (Tkinter / ttk / tk.Canvas)
=======================================================

Bilingual (English / Arabic) desktop UI. This module contains NO SQL and NO
business rules: it only calls the services and reports their errors to the user.
Every user action catches ValidationError, ValueError, sqlite3.IntegrityError
(and OSError for file work) and shows a messagebox — nothing is silently ignored.

Optional extras: ``pillow`` (real photo avatars) and ``opencv-python`` (live camera).
"""
from __future__ import annotations

import calendar
import math
import os
import sqlite3
import tempfile
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable, Dict, List, Optional, Tuple

from models import (
    ROLES,
    STATUSES,
    CalendarDayState,
    ValidationError,
    hours_to_hhmm,
    initials_of,
)
from service import AttendanceService, AuthService, EmployeeService, Session

try:  # optional: real avatar photos
    from PIL import Image, ImageDraw, ImageTk
    PIL_OK = True
except ImportError:  # pragma: no cover - depends on the machine
    PIL_OK = False

try:  # optional: live camera
    import cv2
    CV2_OK = True
except ImportError:  # pragma: no cover
    CV2_OK = False


# ---------------------------------------------------------------------------
# Palette & fonts
# ---------------------------------------------------------------------------
BG = "#f4f6fa"
CARD = "#ffffff"
INK = "#0f172a"
MUTED = "#64748b"
LINE = "#e2e8f0"
PRIMARY = "#0f766e"
PRIMARY_DARK = "#0b5c56"
PRIMARY_SOFT = "#ccfbf1"
DANGER = "#dc2626"
# Extra palette names (light values). `apply_theme` below rebinds them for dark mode;
# they are declared here so editors and linters can see them.
ACCENT = "#0f766e"
ON_SOFT = "#0b5c56"
GHOST_BG = "#e8edf3"
GHOST_HOVER = "#d5dde7"
HEADING_BG = "#eef2f7"
FIELD_BG = "#ffffff"
COMBO_BG = "#dcdad5"  # same grey-beige the clam theme gives read-only dropdowns

STATE_COLORS = {
    "complete": "#16a34a",
    "incomplete": "#eab308",
    "absent": "#dc2626",
    "leave": "#2563eb",
    "none": "#e5e7eb",
}
STATE_TEXT = {"complete": "#ffffff", "incomplete": "#422006", "absent": "#ffffff",
              "leave": "#ffffff", "none": "#6b7280"}

FONT = "Segoe UI"

# Light / dark palettes. `apply_theme` rewrites the module-level colour names, then the app
# rebuilds the current screen so every widget is created with the new colours.
THEMES = {
    "light": {
        "BG": "#f4f6fa", "CARD": "#ffffff", "INK": "#0f172a", "MUTED": "#64748b", "LINE": "#e2e8f0",
        "PRIMARY": "#0f766e", "PRIMARY_DARK": "#0b5c56", "PRIMARY_SOFT": "#ccfbf1", "DANGER": "#dc2626",
        "ACCENT": "#0f766e", "ON_SOFT": "#0b5c56", "GHOST_BG": "#e8edf3", "GHOST_HOVER": "#d5dde7",
        "HEADING_BG": "#eef2f7", "FIELD_BG": "#ffffff", "COMBO_BG": "#dcdad5",
        "NONE_BG": "#e5e7eb", "NONE_FG": "#6b7280",
    },
    "dark": {
        "BG": "#0f172a", "CARD": "#1e293b", "INK": "#e2e8f0", "MUTED": "#94a3b8", "LINE": "#334155",
        "PRIMARY": "#0f766e", "PRIMARY_DARK": "#0b5c56", "PRIMARY_SOFT": "#134e4a", "DANGER": "#dc2626",
        "ACCENT": "#2dd4bf", "ON_SOFT": "#99f6e4", "GHOST_BG": "#334155", "GHOST_HOVER": "#475569",
        "HEADING_BG": "#334155", "FIELD_BG": "#0f172a", "COMBO_BG": "#334155",
        "NONE_BG": "#334155", "NONE_FG": "#94a3b8",
    },
}


def apply_theme(name: str) -> None:
    """Switch the global palette to 'light' or 'dark'."""
    names = globals()
    for key, value in THEMES[name].items():
        if key == "NONE_BG":
            STATE_COLORS["none"] = value
        elif key == "NONE_FG":
            STATE_TEXT["none"] = value
        else:
            names[key] = value


apply_theme("light")


def font(size: int = 10, weight: str = "normal") -> Tuple[str, int, str]:
    return (FONT, size, weight)


# ---------------------------------------------------------------------------
# Translations
# ---------------------------------------------------------------------------
TEXT: Dict[str, Dict[str, str]] = {
    "en": {
        "app_title": "Attendance & Shift Management",
        "company": "M5",
        "language_btn": "عربي",
        "login": "Login", "role": "Role", "username": "Username", "password": "Password",
        "show": "Show", "hide": "Hide", "face_punch": "Quick Face Check-In / Out",
        "welcome": "Welcome, {name}", "last_activity": "Last activity",
        "no_activity": "No attendance activity yet",
        "last_in": "Last Check-In: {date} at {time}", "last_out": "Last Check-Out: {date} at {time}",
        "check_in_out": "Check-In / Check-Out", "check_in": "Check-In", "check_out": "Check-Out",
        "worked_hours": "Worked Hours", "expected_hours": "Expected Hours",
        "submit_leave": "Submit Leave", "leave_date": "Leave date (YYYY-MM-DD)", "leave_note": "Reason",
        "tab_home": "Home", "tab_calendar": "Calendar", "tab_account": "My Account",
        "tab_employees": "Employees", "tab_records": "Records & Reports",
        "prev": "< Prev", "next": "Next >", "month_total": "Total monthly worked hours",
        "legend_complete": "Complete attendance", "legend_incomplete": "Checked-in only / missing check-out",
        "legend_absent": "Absent", "legend_leave": "Leave", "employee": "Employee",
        "day_details": "Day details", "pick_day": "Click a day to see its details.",
        "mark_day": "Mark / Update Attendance", "status": "Status", "date": "Date", "notes": "Notes",
        "check_in_time": "Check-in (HH:MM)", "check_out_time": "Check-out (HH:MM)",
        "save": "Save", "cancel": "Cancel", "close": "Close", "delete": "Delete", "edit": "Edit",
        "present": "Present", "absent": "Absent", "leave": "Leave", "all": "All",
        "in_progress": "In progress", "missing_out": "Missing check-out", "no_record": "No record",
        "upcoming": "Upcoming", "complete": "Complete",
        "change_password": "Change Password", "old_password": "Current password",
        "new_password": "New password", "confirm_password": "Confirm new password",
        "language": "Language", "logout": "Logout", "change_photo": "Upload Photo",
        "capture_photo": "Capture Photo", "name": "Full name", "contact": "Phone / E-mail",
        "department": "Department", "hours": "Expected hours", "add_employee": "Add Employee",
        "search": "Search by name, role, or contact", "delete_revoke": "Delete & Revoke Employee",
        "confirm_delete": "PERMANENTLY delete {name}?\n\nThis removes the employee, all of their "
                          "attendance records, their login and their photo.\nThey will be blocked from "
                          "the system immediately. This cannot be undone.",
        "deleted_ok": "{name} was deleted and revoked.\nAttendance rows removed: {rows}",
        "select_row": "Please select a row first.", "avatar": "Photo", "choose": "Choose...",
        "filter": "Filter", "clear": "Clear", "export_csv": "Export to CSV",
        "exported": "Exported {n} record(s) to:\n{path}", "saved": "Saved.", "done": "Done",
        "error": "Error", "invalid": "Invalid input", "db_error": "Database error",
        "file_error": "File error", "confirm": "Confirm", "success": "Success",
        "confirm_del_rec": "Delete this attendance record?",
        "punch_in": "Checked in at {time}.", "punch_out": "Checked out at {time}.\nWorked: {hhmm}",
        "punch_done": "Today's attendance is already complete ({hhmm} worked).",
        "face_title": "Quick Face Check-In / Out",
        "face_hint": "Look at the camera, then confirm your identity.",
        "no_camera": "Camera not available (install opencv-python + pillow)",
        "verify_punch": "Verify & Punch", "capture": "Capture", "retake": "Retake",
        "camera_punch": "Camera Check-In / Out",
        "camera_bar_hint": "Check in or out with the camera",
        "camera_hint": "Place your face inside the green circle, then press the button.",
        "capture_punch": "Capture & Punch",
        "verify_location": "Verify Location",
        "location_done": "Location Verified",
        "dark_mode": "Dark Mode", "light_mode": "Light Mode",
        "verify_first": "Please verify your location first.",
        "next_check_in": "Next action: Check-In", "next_check_out": "Next action: Check-Out",
        "next_done": "Today's attendance is complete",
        "of": "of", "company_label": "Company", "role_label": "Role", "user_label": "Username",
        "password_changed": "Your password was changed.", "employee_added": "Employee added.",
        "employee_updated": "Employee updated.", "records_count": "{n} record(s)",
        "email_or_phone": "Phone / E-mail (also unique)", "record_id": "ID",
        "worked": "Worked", "in": "In", "out": "Out", "weekdays": "Mon,Tue,Wed,Thu,Fri,Sat,Sun",
    },
    "ar": {
        "app_title": "نظام الحضور وإدارة الورديات",
        "company": "M5",
        "language_btn": "English",
        "login": "تسجيل الدخول", "role": "الدور", "username": "اسم المستخدم", "password": "كلمة المرور",
        "show": "إظهار", "hide": "إخفاء", "face_punch": "تسجيل سريع بالوجه (حضور / انصراف)",
        "welcome": "مرحبًا، {name}", "last_activity": "آخر نشاط",
        "no_activity": "لا يوجد نشاط حضور بعد",
        "last_in": "آخر تسجيل حضور: {date} الساعة {time}",
        "last_out": "آخر تسجيل انصراف: {date} الساعة {time}",
        "check_in_out": "تسجيل حضور / انصراف", "check_in": "تسجيل حضور", "check_out": "تسجيل انصراف",
        "worked_hours": "ساعات العمل", "expected_hours": "ساعات العمل المتوقعة",
        "submit_leave": "تقديم إجازة", "leave_date": "تاريخ الإجازة (YYYY-MM-DD)", "leave_note": "السبب",
        "tab_home": "الرئيسية", "tab_calendar": "التقويم", "tab_account": "حسابي",
        "tab_employees": "إدارة الموظفين", "tab_records": "السجلات والتقارير",
        "prev": "< السابق", "next": "التالي >", "month_total": "إجمالي ساعات العمل الشهرية",
        "legend_complete": "حضور مكتمل", "legend_incomplete": "بصمة دخول فقط — غير مكتملة",
        "legend_absent": "غياب", "legend_leave": "إجازة", "employee": "الموظف",
        "day_details": "تفاصيل اليوم", "pick_day": "اضغط على يوم لعرض تفاصيله.",
        "mark_day": "تسجيل / تعديل الحضور", "status": "الحالة", "date": "التاريخ", "notes": "ملاحظات",
        "check_in_time": "وقت الحضور (HH:MM)", "check_out_time": "وقت الانصراف (HH:MM)",
        "save": "حفظ", "cancel": "إلغاء", "close": "إغلاق", "delete": "حذف", "edit": "تعديل",
        "present": "حاضر", "absent": "غائب", "leave": "إجازة", "all": "الكل",
        "in_progress": "جارٍ", "missing_out": "بدون انصراف", "no_record": "لا يوجد سجل",
        "upcoming": "قادم", "complete": "مكتمل",
        "change_password": "تغيير كلمة المرور", "old_password": "كلمة المرور الحالية",
        "new_password": "كلمة المرور الجديدة", "confirm_password": "تأكيد كلمة المرور الجديدة",
        "language": "اللغة", "logout": "تسجيل الخروج", "change_photo": "رفع صورة",
        "capture_photo": "التقاط صورة", "name": "الاسم الكامل", "contact": "الهاتف / البريد",
        "department": "القسم", "hours": "الساعات المتوقعة", "add_employee": "إضافة موظف",
        "search": "ابحث بالاسم أو الدور أو وسيلة التواصل", "delete_revoke": "حذف نهائي ومنع من النظام",
        "confirm_delete": "حذف {name} نهائيًا؟\n\nسيتم حذف الموظف وجميع سجلات حضوره وحساب دخوله وصورته "
                          "ومنعه من النظام فورًا.\nلا يمكن التراجع عن هذا الإجراء.",
        "deleted_ok": "تم حذف {name} ومنعه من النظام.\nسجلات الحضور المحذوفة: {rows}",
        "select_row": "اختر صفًا أولًا.", "avatar": "الصورة", "choose": "اختيار...",
        "filter": "تصفية", "clear": "مسح", "export_csv": "تصدير CSV",
        "exported": "تم تصدير {n} سجل إلى:\n{path}", "saved": "تم الحفظ.", "done": "تم",
        "error": "خطأ", "invalid": "مدخلات غير صالحة", "db_error": "خطأ في قاعدة البيانات",
        "file_error": "خطأ في الملف", "confirm": "تأكيد", "success": "نجاح",
        "confirm_del_rec": "هل تريد حذف سجل الحضور هذا؟",
        "punch_in": "تم تسجيل الحضور الساعة {time}.",
        "punch_out": "تم تسجيل الانصراف الساعة {time}.\nمدة العمل: {hhmm}",
        "punch_done": "تسجيل اليوم مكتمل بالفعل ({hhmm} ساعات عمل).",
        "face_title": "تسجيل سريع بالوجه",
        "face_hint": "انظر إلى الكاميرا ثم أكّد هويتك.",
        "no_camera": "الكاميرا غير متاحة (ثبّت opencv-python و pillow)",
        "verify_punch": "تحقق وسجّل", "capture": "التقاط", "retake": "إعادة",
        "camera_punch": "تسجيل حضور / انصراف بالكاميرا",
        "camera_bar_hint": "سجّل حضورك أو انصرافك بالكاميرا",
        "camera_hint": "ضع وجهك داخل الدائرة الخضراء ثم اضغط الزر.",
        "capture_punch": "التقاط وتسجيل",
        "verify_location": "تحقق من الموقع",
        "location_done": "تم التحقق من الموقع",
        "dark_mode": "الوضع الداكن", "light_mode": "الوضع الفاتح",
        "verify_first": "من فضلك تحقق من الموقع أولًا.",
        "next_check_in": "الإجراء القادم: تسجيل حضور", "next_check_out": "الإجراء القادم: تسجيل انصراف",
        "next_done": "تسجيل اليوم مكتمل",
        "of": "من", "company_label": "الشركة", "role_label": "الدور", "user_label": "اسم المستخدم",
        "password_changed": "تم تغيير كلمة المرور.", "employee_added": "تمت إضافة الموظف.",
        "employee_updated": "تم تحديث الموظف.", "records_count": "{n} سجل",
        "email_or_phone": "الهاتف / البريد (فريد)", "record_id": "الرقم",
        "worked": "العمل", "in": "دخول", "out": "خروج",
        "weekdays": "السبت,الأحد,الاثنين,الثلاثاء,الأربعاء,الخميس,الجمعة",
    },
}

MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس",
             "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

ROLE_LABELS_AR = {"admin": "مدير النظام", "manager": "مدير", "deputy_manager": "نائب المدير",
                  "engineer": "مهندس", "staff": "موظف"}


# ---------------------------------------------------------------------------
# Small drawing helpers & widgets
# ---------------------------------------------------------------------------
def round_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float,
               r: float = 12, **kw: Any) -> int:
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)


def _name_color(name: str) -> str:
    palette = ["#0f766e", "#2563eb", "#7c3aed", "#db2777", "#ea580c", "#4d7c0f", "#0e7490"]
    return palette[sum(ord(c) for c in (name or "?")) % len(palette)]


class AvatarCanvas(tk.Canvas):
    """Circular avatar: a cropped photo when Pillow is present, otherwise initials."""

    def __init__(self, parent: tk.Misc, size: int, name: str, path: Optional[str],
                 bg: Optional[str] = None) -> None:
        super().__init__(parent, width=size, height=size, bg=bg or CARD, highlightthickness=0)
        self._photo = None
        photo = self._load_photo(path, size)
        if photo is not None:
            self._photo = photo
            self.create_image(size // 2, size // 2, image=photo)
        else:
            self.create_oval(1, 1, size - 1, size - 1, fill=_name_color(name), outline="")
            self.create_text(size // 2, size // 2, text=initials_of(name), fill="white",
                             font=font(max(10, size // 3), "bold"))
        self.create_oval(1, 1, size - 1, size - 1, outline=LINE, width=2)

    @staticmethod
    def _load_photo(path: Optional[str], size: int):
        if not (PIL_OK and path and os.path.isfile(path)):
            return None
        try:
            img = Image.open(path).convert("RGB")
            side = min(img.size)
            left, top = (img.width - side) // 2, (img.height - side) // 2
            img = img.crop((left, top, left + side, top + side)).resize((size, size))
            mask = Image.new("L", (size, size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
            img.putalpha(mask)
            return ImageTk.PhotoImage(img)
        except (OSError, ValueError):
            return None  # unreadable image -> initials fallback


class CircularGauge(tk.Canvas):
    """Ring gauge showing worked time against the expected shift length."""

    def __init__(self, parent: tk.Misc, size: int = 230) -> None:
        super().__init__(parent, width=size, height=size, bg=CARD, highlightthickness=0)
        self.size = size

    def render(self, progress: float, worked: str, expected: str, caption: str, color: str) -> None:
        self.delete("all")
        s, pad = self.size, 18
        self.create_oval(pad, pad, s - pad, s - pad, outline=LINE, width=16)
        if progress > 0:
            self.create_arc(pad, pad, s - pad, s - pad, start=90, extent=-359.9 * min(progress, 1.0),
                            style=tk.ARC, outline=color, width=16)
        self.create_text(s / 2, s / 2 - 14, text=worked, font=font(34, "bold"), fill=INK)
        self.create_text(s / 2, s / 2 + 22, text=f"{caption} {expected}", font=font(10), fill=MUTED)


class CameraPreviewWidget(tk.Frame):
    """Live webcam preview with an optional green face-guide circle.

    Degrades to a text notice when OpenCV/Pillow/webcam is missing.
    """

    def __init__(self, parent: tk.Misc, no_camera_text: str, width: int = 320, height: int = 240,
                 guide: bool = True) -> None:
        super().__init__(parent, bg="#0b1220", width=width, height=height)
        self.pack_propagate(False)
        self._view_w, self._view_h = width, height
        self._guide = guide
        self._cap = None
        self._job: Optional[str] = None
        self._frame = None
        self._photo = None
        self._frozen = False
        self.label = tk.Label(self, bg="#0b1220", fg="#cbd5e1", text=no_camera_text,
                              wraplength=width - 30, font=font(10))
        self.label.pack(expand=True, fill="both")

    @property
    def available(self) -> bool:
        return self._cap is not None

    @property
    def has_frame(self) -> bool:
        return self._frame is not None

    @staticmethod
    def _open_capture():
        """Try the Windows DirectShow backend first (most reliable), then the default one."""
        attempts = []
        for index in (0, 1):
            if os.name == "nt" and hasattr(cv2, "CAP_DSHOW"):
                attempts.append((index, cv2.CAP_DSHOW))
            attempts.append((index, None))
        for index, backend in attempts:
            try:
                cap = cv2.VideoCapture(index, backend) if backend is not None else cv2.VideoCapture(index)
                if cap.isOpened():
                    return cap
                cap.release()
            except Exception:  # OpenCV backends raise assorted errors; the next attempt is tried
                continue
        return None

    def start(self) -> bool:
        if not (CV2_OK and PIL_OK):
            return False
        cap = self._open_capture()
        if cap is None:
            return False
        self._cap = cap
        self._frozen = False
        self._tick()
        return True

    def _tick(self) -> None:
        if self._cap is None or not self.winfo_exists():
            return
        if not self._frozen:
            ok, frame = self._cap.read()
            if ok:
                self._frame = frame
                view = cv2.flip(cv2.resize(frame, (self._view_w, self._view_h)), 1)  # mirror, like a selfie
                if self._guide:
                    cv2.circle(view, (self._view_w // 2, self._view_h // 2), min(self._view_w, self._view_h) // 3,
                               (0, 200, 0), 3)  # BGR green
                rgb = cv2.cvtColor(view, cv2.COLOR_BGR2RGB)
                self._photo = ImageTk.PhotoImage(Image.fromarray(rgb))
                self.label.config(image=self._photo, text="")
        self._job = self.after(40, self._tick)

    def freeze(self, frozen: bool = True) -> None:
        self._frozen = frozen

    def capture_to_file(self, path: str) -> bool:
        if self._frame is None:
            return False
        return bool(cv2.imwrite(path, self._frame))

    def stop(self) -> None:
        if self._job:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass  # widget already destroyed
            self._job = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None


def style_button(parent: tk.Misc, text: str, command: Callable[[], None], kind: str = "primary",
                 width: Optional[int] = None) -> tk.Button:
    palette = {"primary": (PRIMARY, "white", PRIMARY_DARK), "danger": (DANGER, "white", "#991b1b"),
               "ghost": (GHOST_BG, INK, GHOST_HOVER), "light": (CARD, ACCENT, PRIMARY_SOFT)}
    bg, fg, hover = palette[kind]
    btn = tk.Button(parent, text=text, command=command, bg=bg, fg=fg, activebackground=hover,
                    activeforeground=fg, relief="flat", bd=0, cursor="hand2", font=font(10, "bold"),
                    padx=14, pady=7, width=width)
    btn.bind("<Enter>", lambda _e: btn.config(bg=hover) if str(btn.cget("state")) != "disabled" else None)
    btn.bind("<Leave>", lambda _e: btn.config(bg=bg) if str(btn.cget("state")) != "disabled" else None)
    return btn


class Dialog(tk.Toplevel):
    """Modal dialog base that centres over its parent."""

    def __init__(self, app: "AttendanceApp", title: str, width: int = 420, height: int = 360) -> None:
        super().__init__(app)
        self.app = app
        self.title(title)
        self.configure(bg=CARD)
        self.resizable(False, False)
        self.transient(app)
        x = app.winfo_rootx() + max(0, (app.winfo_width() - width) // 2)
        y = app.winfo_rooty() + max(0, (app.winfo_height() - height) // 3)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.body = tk.Frame(self, bg=CARD, padx=22, pady=18)
        self.body.pack(fill="both", expand=True)
        self.after(50, self._grab)

    def _grab(self) -> None:
        try:
            self.grab_set()
        except tk.TclError:
            pass  # window not yet viewable; the dialog still works non-modally

    def field(self, row: int, label: str, widget: tk.Widget) -> None:
        tk.Label(self.body, text=label, bg=CARD, fg=MUTED, font=font(9)).grid(
            row=row, column=0, sticky="w", pady=6, padx=(0, 12))
        widget.grid(row=row, column=1, sticky="ew", pady=6)
        self.body.columnconfigure(1, weight=1)


# ===========================================================================
# Application
# ===========================================================================
class AttendanceApp(tk.Tk):
    def __init__(self, auth: AuthService, employees: EmployeeService, attendance: AttendanceService,
                 company_name: Optional[str] = None) -> None:
        super().__init__()
        self.auth, self.emp_svc, self.att_svc = auth, employees, attendance
        self.lang = "en"
        self.company_override = company_name
        self.session: Optional[Session] = None
        self.current_tab = "home"
        self._after_id: Optional[str] = None
        self._tmp_files: List[str] = []
        self.geometry("1120x760")
        self.minsize(980, 680)
        self.configure(bg=BG)
        self._setup_styles()
        self.container = tk.Frame(self, bg=BG)
        self.container.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        today = datetime.now()
        self.cal_year, self.cal_month = today.year, today.month
        self.cal_selected: Optional[str] = None
        self.cal_employee_id: Optional[int] = None
        self.location_verified = False  # must be True before any punch (camera or home button)
        self.dark_mode = False
        self.show_login()

    # -- infrastructure ------------------------------------------------------
    def t(self, key: str, **kw: Any) -> str:
        text = TEXT[self.lang].get(key) or TEXT["en"].get(key, key)
        return text.format(**kw) if kw else text

    @property
    def company(self) -> str:
        return self.company_override or self.t("company")

    def role_label(self, role: str) -> str:
        return ROLE_LABELS_AR.get(role, role) if self.lang == "ar" else role.replace("_", " ").title()

    def status_label(self, status: str) -> str:
        return self.t(status.lower())

    def _setup_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass  # keep the platform default theme
        style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=INK,
                        rowheight=30, borderwidth=0, font=font(10))
        style.configure("Treeview.Heading", background=HEADING_BG, foreground=INK,
                        font=font(10, "bold"), relief="flat")
        style.map("Treeview", background=[("selected", PRIMARY_SOFT)], foreground=[("selected", INK)])
        # Hovering a table heading: white background with black text (readable in both themes).
        style.map("Treeview.Heading", background=[("active", "#ffffff")], foreground=[("active", "#000000")])
        style.configure("TEntry", fieldbackground=FIELD_BG, foreground=INK, insertcolor=INK)
        style.configure("TCombobox", fieldbackground=FIELD_BG, foreground=INK, background=COMBO_BG,
                        arrowcolor=INK, padding=5)
        style.map("TCombobox", fieldbackground=[("readonly", COMBO_BG)], foreground=[("readonly", INK)],
                  selectbackground=[("readonly", COMBO_BG)], selectforeground=[("readonly", INK)])
        self.option_add("*TCombobox*Listbox.background", FIELD_BG)
        self.option_add("*TCombobox*Listbox.foreground", INK)
        self.option_add("*TCombobox*Listbox.selectBackground", PRIMARY)
        self.option_add("*TCombobox*Listbox.selectForeground", "white")

    def guard(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Tuple[bool, Any]:
        """Run a service call; show a messagebox for any expected failure."""
        try:
            return True, func(*args, **kwargs)
        except ValidationError as exc:
            messagebox.showwarning(self.t("invalid"), str(exc), parent=self)
        except ValueError as exc:
            messagebox.showwarning(self.t("invalid"), str(exc), parent=self)
        except sqlite3.IntegrityError as exc:
            messagebox.showerror(self.t("db_error"), f"{exc}", parent=self)
        except (sqlite3.Error, OSError) as exc:
            title = self.t("file_error") if isinstance(exc, OSError) else self.t("db_error")
            messagebox.showerror(title, str(exc), parent=self)
        return False, None

    def _cancel_timer(self) -> None:
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None

    def _clear(self, frame: tk.Misc) -> None:
        for child in frame.winfo_children():
            child.destroy()

    def _on_close(self) -> None:
        self._cancel_timer()
        for path in self._tmp_files:
            try:
                os.remove(path)
            except OSError:
                pass  # temp capture already gone — nothing to report
        self.destroy()

    def temp_image_path(self) -> str:
        fd, path = tempfile.mkstemp(prefix="capture_", suffix=".jpg")
        os.close(fd)
        self._tmp_files.append(path)
        return path

    def _theme_button_text(self) -> str:
        return ("☀  " + self.t("light_mode")) if self.dark_mode else ("🌙  " + self.t("dark_mode"))

    def toggle_theme(self) -> None:
        """Light <-> dark: swap the palette, restyle ttk, and rebuild the current screen."""
        self.dark_mode = not self.dark_mode
        apply_theme("dark" if self.dark_mode else "light")
        self.configure(bg=BG)
        self.container.configure(bg=BG)
        self._setup_styles()
        if self.session:
            self.show_main(self.current_tab)
        else:
            self.show_login()

    def toggle_language(self) -> None:
        self.lang = "ar" if self.lang == "en" else "en"
        if self.session:
            self.show_main(self.current_tab)
        else:
            self.show_login()

    # ======================================================================
    # Login
    # ======================================================================
    def show_login(self) -> None:
        self._cancel_timer()
        self.session = None
        self.location_verified = False
        self.title(self.t("app_title"))
        self._clear(self.container)
        top = tk.Frame(self.container, bg=BG)
        top.pack(fill="x", padx=24, pady=(16, 0))
        style_button(top, self.t("language_btn"), self.toggle_language, "ghost").pack(side="right")

        center = tk.Frame(self.container, bg=BG)
        center.pack(expand=True)
        tk.Label(center, text="🌿", bg=BG, font=(FONT, 40)).pack()
        tk.Label(center, text=self.company, bg=BG, fg=ACCENT, font=font(26, "bold")).pack()
        tk.Label(center, text=self.t("app_title"), bg=BG, fg=MUTED, font=font(11)).pack(pady=(0, 18))

        card = tk.Frame(center, bg=CARD, padx=34, pady=28, highlightbackground=LINE, highlightthickness=1)
        card.pack()
        self.login_role = tk.StringVar(value="admin")
        self.login_user = tk.StringVar(value="")
        self.login_pass = tk.StringVar(value="")

        def label(text: str) -> None:
            tk.Label(card, text=text, bg=CARD, fg=MUTED, font=font(9)).pack(anchor="w", pady=(10, 3))

        label(self.t("role"))
        ttk.Combobox(card, textvariable=self.login_role, values=list(ROLES), state="readonly",
                     width=34).pack(fill="x", ipady=3)
        label(self.t("username"))
        user_entry = ttk.Entry(card, textvariable=self.login_user, width=36)
        user_entry.pack(fill="x", ipady=4)
        label(self.t("password"))
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x")
        pass_entry = ttk.Entry(row, textvariable=self.login_pass, show="•", width=30)
        pass_entry.pack(side="left", fill="x", expand=True, ipady=4)
        eye = tk.Button(row, text="👁", relief="flat", bg=CARD, cursor="hand2", font=font(11))

        def toggle_eye() -> None:
            hidden = pass_entry.cget("show") != ""
            pass_entry.config(show="" if hidden else "•")
            eye.config(text="🙈" if hidden else "👁")
        eye.config(command=toggle_eye)
        eye.pack(side="left", padx=(6, 0))

        style_button(card, self.t("login"), self.do_login).pack(fill="x", pady=(22, 8))
        style_button(card, "📷  " + self.t("face_punch"), self.open_face_punch, "light").pack(fill="x")
        user_entry.focus_set()
        self.bind("<Return>", lambda _e: self.do_login() if self.session is None else None)

    def do_login(self) -> None:
        ok, session = self.guard(self.auth.login, self.login_user.get(), self.login_pass.get(),
                                 self.login_role.get())
        if ok:
            self.session = session
            self.location_verified = False
            self.unbind("<Return>")
            self.cal_employee_id = session.employee.id
            today = datetime.now()
            self.cal_year, self.cal_month, self.cal_selected = today.year, today.month, None
            self.show_main("home")

    def open_face_punch(self) -> None:
        FacePunchDialog(self)

    def open_camera_punch(self) -> None:
        if not self.location_verified:
            messagebox.showwarning(self.t("invalid"), self.t("verify_first"), parent=self)
            return
        CameraPunchDialog(self)

    def verify_location(self) -> None:
        """Verify coordinates supplied by the workstation against the configured office location."""
        office_lat, office_lon, allowed_m = 30.0444, 31.2357, 1000.0
        dlg = Dialog(self, "Verify Office Location", 420, 280)
        lat = tk.StringVar()
        lon = tk.StringVar()
        dlg.field(0, "Current latitude", ttk.Entry(dlg.body, textvariable=lat))
        dlg.field(1, "Current longitude", ttk.Entry(dlg.body, textvariable=lon))
        tk.Label(dlg.body, text="Office reference: 30.0444, 31.2357 (1000 m radius)",
                 bg=CARD, fg=MUTED, wraplength=330).grid(row=2, column=0, columnspan=2, pady=8)

        def submit() -> None:
            try:
                current_lat = float(lat.get())
                current_lon = float(lon.get())
            except ValueError:
                messagebox.showwarning(self.t("invalid"), "Enter valid numeric coordinates.", parent=dlg)
                return
            radius_lat = math.radians(current_lat - office_lat)
            radius_lon = math.radians(current_lon - office_lon)
            a = (math.sin(radius_lat / 2) ** 2 +
                 math.cos(math.radians(office_lat)) * math.cos(math.radians(current_lat)) *
                 math.sin(radius_lon / 2) ** 2)
            distance_m = 6371000 * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))
            if distance_m > allowed_m:
                messagebox.showwarning(self.t("invalid"),
                                       f"You are outside the office area ({distance_m:.0f} m away).",
                                       parent=dlg)
                return
            self.location_verified = True
            self._apply_lock_state()
            dlg.destroy()

        style_button(dlg.body, self.t("cancel"), dlg.destroy, "ghost").grid(
            row=3, column=0, pady=(12, 0), sticky="e")
        style_button(dlg.body, "Verify", submit).grid(
            row=3, column=1, pady=(12, 0), sticky="e")

    def reset_location(self) -> None:
        """Called after every punch and on logout: the next punch needs a new verification."""
        self.location_verified = False
        self._apply_lock_state()

    @staticmethod
    def _set_locked(btn: Optional[tk.Button], locked: bool) -> None:
        if btn is None or not btn.winfo_exists():
            return
        if locked:
            btn.config(state="disabled", bg="#9ca3af", fg="white", disabledforeground="white", cursor="arrow")
        else:
            btn.config(state="normal", bg=PRIMARY, fg="white", cursor="hand2")

    def _apply_lock_state(self) -> None:
        """Sync the location button, the camera button and the Home punch button with the verified flag."""
        loc = getattr(self, "loc_btn", None)
        if loc is not None and loc.winfo_exists():
            loc.config(text=("✔  " + self.t("location_done")) if self.location_verified
                       else ("📍  " + self.t("verify_location")))
        locked = not self.location_verified
        self._set_locked(getattr(self, "cam_btn", None), locked)
        if self.current_tab == "home":
            self._set_locked(getattr(self, "punch_btn", None), locked)

    # ======================================================================
    # Main shell & navigation
    # ======================================================================
    def show_main(self, tab: str = "home") -> None:
        self._cancel_timer()
        self.title(f"{self.company} — {self.t('app_title')}")
        self._clear(self.container)
        nav = tk.Frame(self.container, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        nav.pack(fill="x")
        tk.Label(nav, text="🌿 " + self.company, bg=CARD, fg=ACCENT, font=font(13, "bold")).pack(
            side="left", padx=18, pady=10)
        self.tab_defs: List[Tuple[str, str]] = [("home", "tab_home"), ("calendar", "tab_calendar"),
                                                ("account", "tab_account")]
        if self.session and self.session.is_admin:
            self.tab_defs += [("employees", "tab_employees"), ("records", "tab_records")]
        self.tab_buttons: Dict[str, tk.Button] = {}
        for key, label_key in self.tab_defs:
            btn = tk.Button(nav, text=self.t(label_key), relief="flat", bd=0, cursor="hand2",
                            font=font(10, "bold"), padx=16, pady=12, bg=CARD,
                            command=lambda k=key: self.switch_tab(k))
            btn.pack(side="left")
            self.tab_buttons[key] = btn

        # Bottom bar with the camera button — packed BEFORE the content so it always stays visible.
        bottom = tk.Frame(self.container, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        bottom.pack(side="bottom", fill="x")
        bar = tk.Frame(bottom, bg=CARD, padx=22, pady=10)
        bar.pack(fill="x")
        tk.Label(bar, text="📷  " + self.t("camera_bar_hint"), bg=CARD, fg=MUTED,
                 font=font(10)).pack(side="left")
        self.cam_btn = style_button(bar, "📷  " + self.t("camera_punch"), self.open_camera_punch)
        self.cam_btn.config(font=font(11, "bold"), padx=22, pady=9)
        self.cam_btn.pack(side="right")
        self.loc_btn = style_button(bar, "📍  " + self.t("verify_location"), self.verify_location)
        self.loc_btn.config(font=font(11, "bold"), padx=18, pady=9)
        self.loc_btn.pack(side="right", padx=(0, 10))
        self._apply_lock_state()

        self.content = tk.Frame(self.container, bg=BG)
        self.content.pack(fill="both", expand=True, padx=22, pady=16)
        self.switch_tab(tab)

    def switch_tab(self, tab: str) -> None:
        self._cancel_timer()
        self.current_tab = tab
        for key, btn in self.tab_buttons.items():
            active = key == tab
            btn.config(fg=ACCENT if active else MUTED, bg=PRIMARY_SOFT if active else CARD)
        self._clear(self.content)
        builder = {"home": self.build_home, "calendar": self.build_calendar,
                   "account": self.build_account, "employees": self.build_employees,
                   "records": self.build_records}[tab]
        builder()

    def card(self, parent: tk.Misc, **pack: Any) -> tk.Frame:
        frame = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        if pack:
            frame.pack(**pack)
        return frame

    # ======================================================================
    # Home
    # ======================================================================
    def build_home(self) -> None:
        emp = self.session.employee
        ok, fresh = self.guard(self.emp_svc.get_employee, emp.id)
        if ok:
            emp = self.session.employee = fresh
        header = self.card(self.content, fill="x")
        inner = tk.Frame(header, bg=CARD, padx=18, pady=14)
        inner.pack(fill="x")
        AvatarCanvas(inner, 68, emp.name, emp.avatar_path).pack(side="left")
        text = tk.Frame(inner, bg=CARD)
        text.pack(side="left", padx=16)
        tk.Label(text, text=self.t("welcome", name=emp.name), bg=CARD, fg=INK,
                 font=font(18, "bold")).pack(anchor="w")
        tk.Label(text, text=f"{self.company}  •  {self.role_label(emp.role)}", bg=CARD, fg=MUTED,
                 font=font(10)).pack(anchor="w")
        badge = "📷 ✓" if CV2_OK and PIL_OK else "👤"
        tk.Label(inner, text=badge, bg=PRIMARY_SOFT, fg=ACCENT, font=font(12, "bold"),
                 padx=10, pady=4).pack(side="right")

        self.banner = tk.Label(self.content, bg=PRIMARY_SOFT, fg=ON_SOFT, anchor="w", padx=16,
                               pady=10, font=font(10, "bold"))
        self.banner.pack(fill="x", pady=(12, 12))

        body = tk.Frame(self.content, bg=BG)
        body.pack(fill="both", expand=True)
        left = self.card(body)
        left.pack(side="left", fill="y", padx=(0, 14))
        lin = tk.Frame(left, bg=CARD, padx=26, pady=18)
        lin.pack()
        self.gauge = CircularGauge(lin)
        self.gauge.pack()
        self.punch_btn = style_button(lin, "⏱  " + self.t("check_in_out"), self.do_punch)
        self.punch_btn.config(font=font(12, "bold"), padx=24, pady=12)
        self.punch_btn.pack(fill="x", pady=(12, 0))
        self._set_locked(self.punch_btn, not self.location_verified)

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        self.worked_card = self._metric_card(right, self.t("worked_hours"), "00:00", "#16a34a")
        self.expected_card = self._metric_card(right, self.t("expected_hours"), "--:--", "#2563eb")
        leave = self.card(right, fill="x", pady=(0, 12))
        lrow = tk.Frame(leave, bg=CARD, padx=18, pady=16)
        lrow.pack(fill="x")
        tk.Label(lrow, text="🏖  " + self.t("submit_leave"), bg=CARD, fg=INK, font=font(13, "bold")).pack(
            side="left")
        style_button(lrow, self.t("submit_leave"), self.submit_leave_dialog, "light").pack(side="right")
        self.refresh_home()

    def _metric_card(self, parent: tk.Misc, title: str, value: str, color: str) -> tk.Label:
        card = self.card(parent, fill="x", pady=(0, 12))
        inner = tk.Frame(card, bg=CARD, padx=18, pady=14)
        inner.pack(fill="x")
        tk.Frame(inner, bg=color, width=5).pack(side="left", fill="y", padx=(0, 14))
        col = tk.Frame(inner, bg=CARD)
        col.pack(side="left")
        tk.Label(col, text=title, bg=CARD, fg=MUTED, font=font(10)).pack(anchor="w")
        value_label = tk.Label(col, text=value, bg=CARD, fg=INK, font=font(26, "bold"))
        value_label.pack(anchor="w")
        return value_label

    def refresh_home(self) -> None:
        if self.current_tab != "home" or self.session is None:
            return
        emp_id = self.session.employee.id
        ok, summary = self.guard(self.att_svc.today_summary, emp_id)
        if not ok:
            return
        colors = {"not_started": MUTED, "in_progress": STATE_COLORS["incomplete"],
                  "complete": STATE_COLORS["complete"], "absent": STATE_COLORS["absent"],
                  "leave": STATE_COLORS["leave"]}
        self.gauge.render(summary["progress"], summary["worked_hhmm"], summary["expected_hhmm"],
                          self.t("of"), colors[summary["state"]])
        self.worked_card.config(text=summary["worked_hhmm"])
        self.expected_card.config(text=summary["expected_hhmm"])
        ok, last = self.guard(self.att_svc.last_activity, emp_id)
        if ok:
            if last is None:
                msg = self.t("no_activity")
            else:
                key = "last_out" if last["type"] == "check_out" else "last_in"
                msg = self.t(key, date=last["date"], time=last["time"])
            self.banner.config(text="🕘  " + self.t("last_activity") + ":  " + msg)
        if summary["state"] == "in_progress":  # live ticking while a shift is open
            self._after_id = self.after(30000, self.refresh_home)

    def do_punch(self) -> None:
        if not self.location_verified:
            messagebox.showwarning(self.t("invalid"), self.t("verify_first"), parent=self)
            return
        ok, result = self.guard(self.att_svc.punch_attendance, self.session.employee.id)
        if ok:
            self._announce_punch(result)
            self._cancel_timer()
            self.reset_location()
            self.refresh_home()

    def _announce_punch(self, result: Dict[str, Any], parent: Optional[tk.Misc] = None) -> None:
        action = result["action"]
        if action == "check_in":
            msg = self.t("punch_in", time=result["time"])
        elif action == "check_out":
            msg = self.t("punch_out", time=result["time"], hhmm=result["worked_hhmm"])
        else:
            msg = self.t("punch_done", hhmm=result["worked_hhmm"])
        messagebox.showinfo(self.t("success"), msg, parent=parent or self)

    def submit_leave_dialog(self) -> None:
        dlg = Dialog(self, self.t("submit_leave"), 400, 260)
        date_var = tk.StringVar(value=self.att_svc.today())
        note_var = tk.StringVar()
        dlg.field(0, self.t("leave_date"), ttk.Entry(dlg.body, textvariable=date_var))
        dlg.field(1, self.t("leave_note"), ttk.Entry(dlg.body, textvariable=note_var))

        def submit() -> None:
            ok, _ = self.guard(self.att_svc.submit_leave, self.session.employee.id,
                               date_var.get(), note_var.get())
            if ok:
                messagebox.showinfo(self.t("success"), self.t("saved"), parent=dlg)
                dlg.destroy()
                self.switch_tab(self.current_tab)
        btns = tk.Frame(dlg.body, bg=CARD)
        btns.grid(row=2, column=0, columnspan=2, pady=(18, 0), sticky="e")
        style_button(btns, self.t("cancel"), dlg.destroy, "ghost").pack(side="left", padx=6)
        style_button(btns, self.t("submit_leave"), submit).pack(side="left")

    # ======================================================================
    # Calendar
    # ======================================================================
    def build_calendar(self) -> None:
        is_admin = self.session.is_admin
        top = tk.Frame(self.content, bg=BG)
        top.pack(fill="x")
        style_button(top, self.t("prev"), lambda: self.shift_month(-1), "ghost").pack(side="left")
        self.cal_title = tk.Label(top, bg=BG, fg=INK, font=font(17, "bold"), width=18)
        self.cal_title.pack(side="left", padx=10)
        style_button(top, self.t("next"), lambda: self.shift_month(1), "ghost").pack(side="left")
        if is_admin:
            self.emp_choices = self._employee_choices()
            self.cal_emp_var = tk.StringVar()
            combo = ttk.Combobox(top, textvariable=self.cal_emp_var, state="readonly", width=30,
                                 values=[label for label, _ in self.emp_choices])
            current = next((l for l, i in self.emp_choices if i == self.cal_employee_id), None)
            if current:
                combo.set(current)
            combo.pack(side="right")
            combo.bind("<<ComboboxSelected>>", self._on_calendar_employee)
            tk.Label(top, text=self.t("employee"), bg=BG, fg=MUTED).pack(side="right", padx=8)

        self.total_banner = tk.Label(self.content, bg=PRIMARY, fg="white", font=font(12, "bold"),
                                     pady=10, anchor="center")
        self.total_banner.pack(fill="x", pady=(12, 8))

        legend = tk.Frame(self.content, bg=BG)
        legend.pack(fill="x", pady=(0, 8))
        for state, key in (("complete", "legend_complete"), ("incomplete", "legend_incomplete"),
                           ("absent", "legend_absent"), ("leave", "legend_leave")):
            chip = tk.Frame(legend, bg=BG)
            chip.pack(side="left", padx=(0, 18))
            tk.Frame(chip, bg=STATE_COLORS[state], width=16, height=16).pack(side="left")
            tk.Label(chip, text=" " + self.t(key), bg=BG, fg=INK, font=font(9)).pack(side="left")

        area = tk.Frame(self.content, bg=BG)
        area.pack(fill="both", expand=True)
        self.grid_holder = self.card(area)
        self.grid_holder.pack(side="left", fill="both", expand=True)
        self.detail = self.card(area)
        self.detail.pack(side="left", fill="y", padx=(14, 0))
        self.detail.config(width=290)
        self.detail.pack_propagate(False)
        self.render_calendar()

    def _employee_choices(self) -> List[Tuple[str, int]]:
        ok, employees = self.guard(self.emp_svc.list_employees)
        return [(f"{e.name}  (#{e.id})", e.id) for e in employees] if ok else []

    def _on_calendar_employee(self, _event: Any) -> None:
        label = self.cal_emp_var.get()
        for text, emp_id in self.emp_choices:
            if text == label:
                self.cal_employee_id, self.cal_selected = emp_id, None
        self.render_calendar()

    def shift_month(self, delta: int) -> None:
        month = self.cal_month + delta
        self.cal_year += (month - 1) // 12
        self.cal_month = (month - 1) % 12 + 1
        self.cal_selected = None
        self.render_calendar()

    def render_calendar(self) -> None:
        self._clear(self.grid_holder)
        month_name = MONTHS_AR[self.cal_month - 1] if self.lang == "ar" else calendar.month_name[self.cal_month]
        self.cal_title.config(text=f"{month_name} {self.cal_year}")
        emp_id = self.cal_employee_id
        ok, states = self.guard(self.att_svc.get_month_calendar_states, emp_id, self.cal_year, self.cal_month)
        ok2, total = self.guard(self.att_svc.month_total_hours, emp_id, self.cal_year, self.cal_month)
        if not (ok and ok2):
            return
        self.total_banner.config(text=f"{self.t('month_total')}:  {total[1]}")
        self.day_states: Dict[int, CalendarDayState] = {s.day_num: s for s in states}

        first_weekday = 5 if self.lang == "ar" else 0  # Saturday-first for Arabic
        weeks = calendar.Calendar(firstweekday=first_weekday).monthdayscalendar(self.cal_year, self.cal_month)
        grid = tk.Frame(self.grid_holder, bg=CARD, padx=12, pady=10)
        grid.pack(fill="both", expand=True)
        for col, name in enumerate(self.t("weekdays").split(",")):
            tk.Label(grid, text=name, bg=CARD, fg=MUTED, font=font(9, "bold")).grid(row=0, column=col, pady=(0, 6))
            grid.columnconfigure(col, weight=1)
        for r, week in enumerate(weeks, start=1):
            grid.rowconfigure(r, weight=1)
            for c, day in enumerate(week):
                if day:
                    self._draw_day_cell(grid, r, c, self.day_states[day])
        self.render_detail()

    def _draw_day_cell(self, grid: tk.Frame, row: int, col: int, st: CalendarDayState) -> None:
        w, h = 104, 72
        cv = tk.Canvas(grid, width=w, height=h, bg=CARD, highlightthickness=0, cursor="hand2")
        cv.grid(row=row, column=col, padx=3, pady=3)
        selected = st.date == self.cal_selected
        round_rect(cv, 2, 2, w - 2, h - 2, 12, fill=STATE_COLORS[st.visual_state],
                   outline=INK if selected else STATE_COLORS[st.visual_state], width=3 if selected else 1)
        fg = STATE_TEXT[st.visual_state]
        cv.create_text(14, 14, text=str(st.day_num), fill=fg, font=font(11, "bold"), anchor="w")
        if st.worked_hours_str:
            cv.create_text(w / 2, h - 22, text=st.worked_hours_str, fill=fg, font=font(13, "bold"))
        cv.bind("<Button-1>", lambda _e, d=st.date: self.select_day(d))

    def select_day(self, date: str) -> None:
        self.cal_selected = date
        self.render_calendar()

    def render_detail(self) -> None:
        self._clear(self.detail)
        pad = tk.Frame(self.detail, bg=CARD, padx=16, pady=14)
        pad.pack(fill="both", expand=True)
        tk.Label(pad, text=self.t("day_details"), bg=CARD, fg=INK, font=font(13, "bold")).pack(anchor="w")
        if not self.cal_selected:
            tk.Label(pad, text=self.t("pick_day"), bg=CARD, fg=MUTED, wraplength=250,
                     justify="left").pack(anchor="w", pady=10)
            return
        st = self.day_states[int(self.cal_selected[-2:])]
        tk.Label(pad, text=st.date, bg=CARD, fg=ACCENT, font=font(12, "bold")).pack(anchor="w", pady=(8, 2))
        chip = tk.Label(pad, text=self._state_text(st), bg=STATE_COLORS[st.visual_state],
                        fg=STATE_TEXT[st.visual_state], padx=10, pady=3, font=font(9, "bold"))
        chip.pack(anchor="w", pady=4)
        rec = st.record
        lines = [(self.t("in"), rec.check_in if rec else None), (self.t("out"), rec.check_out if rec else None),
                 (self.t("worked"), rec.worked_hhmm if rec and rec.status == "Present" else None),
                 (self.t("notes"), rec.notes if rec else None)]
        for label, value in lines:
            tk.Label(pad, text=f"{label}:  {value or '—'}", bg=CARD, fg=INK, wraplength=250,
                     justify="left").pack(anchor="w", pady=2)
        style_button(pad, self.t("mark_day"), lambda: self.open_day_dialog(st)).pack(fill="x", pady=(16, 0))

    def _state_text(self, st: CalendarDayState) -> str:
        mapping = {"Complete": "complete", "In progress": "in_progress", "Missing check-out": "missing_out",
                   "Absent": "absent", "Leave": "leave", "No record": "no_record", "Upcoming": "upcoming"}
        return self.t(mapping.get(st.status_label, "no_record"))

    def open_day_dialog(self, st: CalendarDayState) -> None:
        if not self.session.is_admin and self.cal_employee_id != self.session.employee.id:
            messagebox.showwarning(self.t("invalid"), "Not allowed.", parent=self)
            return
        DayDialog(self, st)

    # ======================================================================
    # Account
    # ======================================================================
    def build_account(self) -> None:
        emp, user = self.session.employee, self.session.user
        card = self.card(self.content, fill="x")
        inner = tk.Frame(card, bg=CARD, pady=22)
        inner.pack()
        self.account_avatar_holder = tk.Frame(inner, bg=CARD)
        self.account_avatar_holder.pack()
        AvatarCanvas(self.account_avatar_holder, 120, emp.name, emp.avatar_path).pack()
        row = tk.Frame(inner, bg=CARD)
        row.pack(pady=10)
        style_button(row, "🖼  " + self.t("change_photo"), self.upload_my_photo, "ghost").pack(side="left", padx=4)
        style_button(row, "📷  " + self.t("capture_photo"), self.capture_my_photo, "ghost").pack(side="left", padx=4)
        tk.Label(inner, text=emp.name, bg=CARD, fg=INK, font=font(20, "bold")).pack()
        tk.Label(inner, text=f"{self.t('user_label')}: {user.username}   •   {self.t('role_label')}: "
                             f"{self.role_label(user.role)}", bg=CARD, fg=MUTED, font=font(10)).pack(pady=2)
        tk.Label(inner, text=f"{self.t('company_label')}: {self.company}", bg=CARD, fg=MUTED,
                 font=font(10)).pack()
        ok, summary = self.guard(self.att_svc.today_summary, emp.id)
        if ok:
            tk.Label(inner, text=f"Overtime: {summary['overtime_hhmm']}   •   Late: {summary['late_minutes']} min",
                     bg=CARD, fg=MUTED, font=font(10)).pack(pady=2)
        ok, balance = self.guard(self.att_svc.leave_balance, emp.id)
        if ok:
            tk.Label(inner, text=f"Leave: {balance['remaining']} / {balance['annual']} days remaining",
                     bg=CARD, fg=MUTED, font=font(10)).pack(pady=2)

        cards = tk.Frame(self.content, bg=BG)
        cards.pack(fill="x", pady=16)
        for text, handler, kind in (("🔒  " + self.t("change_password"), self.open_change_password, "light"),
                                    ("🌐  " + self.t("language") + ":  " + ("English" if self.lang == "ar" else "العربية"),
                                     self.toggle_language, "light"),
                                    (self._theme_button_text(), self.toggle_theme, "light"),
                                    ("⎋  " + self.t("logout"), self.show_login, "danger")):
            box = self.card(cards)
            box.pack(side="left", fill="x", expand=True, padx=6)
            btn = style_button(box, text, handler, kind)
            btn.config(pady=16, font=font(11, "bold"))
            btn.pack(fill="x", padx=14, pady=14)
        if self.session.is_admin:
            admin_cards = tk.Frame(self.content, bg=BG)
            admin_cards.pack(fill="x", pady=(0, 16))
            for text, handler in (("Backup Database", self.backup_database),
                                  ("View Audit Log", self.view_audit_log),
                                  ("Export PDF Report", self.export_pdf)):
                box = self.card(admin_cards)
                box.pack(side="left", fill="x", expand=True, padx=6)
                btn = style_button(box, text, handler, "light")
                btn.config(pady=14, font=font(10, "bold"))
                btn.pack(fill="x", padx=14, pady=14)

    def upload_my_photo(self) -> None:
        path = filedialog.askopenfilename(parent=self, filetypes=[("Images", "*.png *.jpg *.jpeg *.gif *.bmp")])
        if path:
            self._save_my_avatar(path)

    def capture_my_photo(self) -> None:
        CaptureDialog(self, self._save_my_avatar)

    def _save_my_avatar(self, path: str) -> None:
        ok, _ = self.guard(self.emp_svc.set_avatar, self.session.employee.id, path)
        if ok:
            messagebox.showinfo(self.t("success"), self.t("saved"), parent=self)
            self.session.employee = self.emp_svc.get_employee(self.session.employee.id)
            self.switch_tab("account")

    def open_change_password(self) -> None:
        dlg = Dialog(self, self.t("change_password"), 420, 300)
        vars_ = [tk.StringVar() for _ in range(3)]
        for i, (key, var) in enumerate(zip(("old_password", "new_password", "confirm_password"), vars_)):
            dlg.field(i, self.t(key), ttk.Entry(dlg.body, textvariable=var, show="•"))

        def submit() -> None:
            ok, _ = self.guard(self.auth.change_password, self.session.user.id,
                               vars_[0].get(), vars_[1].get(), vars_[2].get())
            if ok:
                messagebox.showinfo(self.t("success"), self.t("password_changed"), parent=dlg)
                dlg.destroy()
        btns = tk.Frame(dlg.body, bg=CARD)
        btns.grid(row=3, column=0, columnspan=2, pady=(18, 0), sticky="e")
        style_button(btns, self.t("cancel"), dlg.destroy, "ghost").pack(side="left", padx=6)
        style_button(btns, self.t("save"), submit).pack(side="left")

    def backup_database(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".db",
            filetypes=[("SQLite database", "*.db")],
            initialfile=f"company_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db",
        )
        if not path:
            return
        ok, saved = self.guard(self.att_svc.backup_database, path,
                               acting_employee_id=self.session.employee.id)
        if ok:
            messagebox.showinfo(self.t("success"), f"Backup saved to:\n{saved}", parent=self)

    def view_audit_log(self) -> None:
        ok, rows = self.guard(self.att_svc.list_audit, 500,
                              acting_employee_id=self.session.employee.id)
        if not ok:
            return
        dlg = Dialog(self, "Audit Log", 780, 520)
        tree = ttk.Treeview(dlg.body, columns=("time", "actor", "action", "entity", "details"),
                            show="headings", height=18)
        for col, label in (("time", "Time"), ("actor", "Actor"), ("action", "Action"),
                           ("entity", "Entity"), ("details", "Details")):
            tree.heading(col, text=label)
        tree.column("time", width=150)
        tree.column("actor", width=70)
        tree.column("action", width=120)
        tree.column("entity", width=140)
        tree.column("details", width=260)
        tree.pack(fill="both", expand=True)
        for row in rows:
            tree.insert("", "end", values=(row["created_at"], row["actor_id"] or "",
                                           row["action"], f"{row['entity_type']} #{row['entity_id'] or ''}",
                                           row["details"] or ""))

    def export_pdf(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")], initialfile="attendance_report.pdf",
        )
        if not path:
            return
        ok, count = self.guard(self.att_svc.export_attendance_pdf, path)
        if ok:
            messagebox.showinfo(self.t("success"), f"Exported {count} record(s) to:\n{path}", parent=self)

    # ======================================================================
    # Employees (admin)
    # ======================================================================
    def build_employees(self) -> None:
        self.new_avatar_path: Optional[str] = None
        form = self.card(self.content)
        form.pack(side="left", fill="y", padx=(0, 14))
        f = tk.Frame(form, bg=CARD, padx=18, pady=16)
        f.pack()
        tk.Label(f, text=self.t("add_employee"), bg=CARD, fg=INK, font=font(14, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.f_vars = {k: tk.StringVar() for k in ("name", "username", "password", "contact", "department", "hours")}
        self.f_vars["department"].set("General")
        self.f_vars["hours"].set("8")
        self.f_role = tk.StringVar(value="staff")
        rows = [("name", "name"), ("username", "username"), ("password", "password"), ("contact", "contact"),
                ("department", "department"), ("hours", "hours")]
        r = 1
        for key, label_key in rows:
            tk.Label(f, text=self.t(label_key), bg=CARD, fg=MUTED, font=font(9)).grid(row=r, column=0, sticky="w", pady=4)
            entry = ttk.Entry(f, textvariable=self.f_vars[key], width=24, show="•" if key == "password" else "")
            entry.grid(row=r, column=1, pady=4, padx=(10, 0))
            r += 1
            if key == "password":
                tk.Label(f, text=self.t("role"), bg=CARD, fg=MUTED, font=font(9)).grid(row=r, column=0, sticky="w", pady=4)
                ttk.Combobox(f, textvariable=self.f_role, values=list(ROLES), state="readonly",
                             width=22).grid(row=r, column=1, pady=4, padx=(10, 0))
                r += 1
        self.avatar_lbl = tk.Label(f, text="—", bg=CARD, fg=MUTED, font=font(9), width=24, anchor="w")
        tk.Label(f, text=self.t("avatar"), bg=CARD, fg=MUTED, font=font(9)).grid(row=r, column=0, sticky="w", pady=4)
        self.avatar_lbl.grid(row=r, column=1, padx=(10, 0))
        r += 1
        arow = tk.Frame(f, bg=CARD)
        arow.grid(row=r, column=0, columnspan=2, pady=4, sticky="w")
        style_button(arow, "🖼 " + self.t("change_photo"), self.pick_new_avatar, "ghost").pack(side="left", padx=(0, 6))
        style_button(arow, "📷 " + self.t("capture_photo"),
                     lambda: CaptureDialog(self, self._set_new_avatar), "ghost").pack(side="left")
        style_button(f, self.t("add_employee"), self.add_employee).grid(row=r + 1, column=0, columnspan=2,
                                                                       sticky="ew", pady=(14, 0))

        right = tk.Frame(self.content, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        bar = tk.Frame(right, bg=BG)
        bar.pack(fill="x", pady=(0, 8))
        self.search_var = tk.StringVar()
        search = ttk.Entry(bar, textvariable=self.search_var)
        search.pack(side="left", fill="x", expand=True, ipady=5)
        tk.Label(bar, text="🔍 " + self.t("search"), bg=BG, fg=MUTED, font=font(9)).pack(side="left", padx=10)
        self.search_var.trace_add("write", lambda *_: self.refresh_employees())

        cols = ("id", "name", "username", "role", "contact", "department", "hours")
        self.emp_tree = ttk.Treeview(right, columns=cols, show="headings", selectmode="browse")
        widths = {"id": 46, "name": 160, "username": 100, "role": 100, "contact": 150, "department": 110, "hours": 60}
        heads = {"id": "#", "name": self.t("name"), "username": self.t("username"), "role": self.t("role"),
                 "contact": self.t("contact"), "department": self.t("department"), "hours": "h"}
        for c in cols:
            self.emp_tree.heading(c, text=heads[c])
            self.emp_tree.column(c, width=widths[c], anchor="w")
        self.emp_tree.pack(fill="both", expand=True)
        actions = tk.Frame(right, bg=BG)
        actions.pack(fill="x", pady=(10, 0))
        style_button(actions, "✎ " + self.t("edit"), self.edit_employee, "ghost").pack(side="left")
        style_button(actions, "🔑 Username", self.change_employee_username, "ghost").pack(side="left", padx=6)
        style_button(actions, "◉ Activate / Deactivate", self.toggle_employee_active, "ghost").pack(side="left")
        style_button(actions, "🗑 " + self.t("delete_revoke"), self.delete_employee, "danger").pack(side="right")
        self.refresh_employees()

    def pick_new_avatar(self) -> None:
        path = filedialog.askopenfilename(parent=self, filetypes=[("Images", "*.png *.jpg *.jpeg *.gif *.bmp")])
        if path:
            self._set_new_avatar(path)

    def _set_new_avatar(self, path: str) -> None:
        self.new_avatar_path = path
        self.avatar_lbl.config(text=os.path.basename(path))

    def refresh_employees(self) -> None:
        ok, employees = self.guard(self.emp_svc.search_employees, self.search_var.get())
        if not ok:
            return
        self.emp_tree.delete(*self.emp_tree.get_children())
        for e in employees:
            self.emp_tree.insert("", "end", iid=str(e.id), values=(
                e.id, e.name, e.username or "", e.role, e.contact, e.department, f"{e.expected_hours:g}"))

    def add_employee(self) -> None:
        v = self.f_vars
        ok, emp = self.guard(self.emp_svc.add_employee, v["name"].get(), self.f_role.get(), v["contact"].get(),
                             v["username"].get(), v["password"].get(), v["department"].get(),
                             v["hours"].get(), self.new_avatar_path,
                             acting_employee_id=self.session.employee.id)
        if ok:
            messagebox.showinfo(self.t("success"), self.t("employee_added"), parent=self)
            self.switch_tab("employees")

    def _selected_employee_id(self) -> Optional[int]:
        sel = self.emp_tree.selection()
        if not sel:
            messagebox.showinfo(self.t("error"), self.t("select_row"), parent=self)
            return None
        return int(sel[0])

    def edit_employee(self) -> None:
        emp_id = self._selected_employee_id()
        if emp_id is None:
            return
        ok, emp = self.guard(self.emp_svc.get_employee, emp_id)
        if ok:
            EmployeeEditDialog(self, emp)

    def change_employee_username(self) -> None:
        emp_id = self._selected_employee_id()
        if emp_id is None:
            return
        ok, emp = self.guard(self.emp_svc.get_employee, emp_id)
        if not ok:
            return
        dlg = Dialog(self, "Change Username", 420, 220)
        var = tk.StringVar(value=emp.username or "")
        dlg.field(0, self.t("username"), ttk.Entry(dlg.body, textvariable=var))

        def save() -> None:
            ok, _ = self.guard(self.emp_svc.change_username, emp.id, var.get(),
                               acting_employee_id=self.session.employee.id)
            if ok:
                dlg.destroy()
                self.refresh_employees()

        style_button(dlg.body, self.t("cancel"), dlg.destroy, "ghost").grid(
            row=1, column=0, pady=(18, 0), sticky="e")
        style_button(dlg.body, self.t("save"), save).grid(
            row=1, column=1, pady=(18, 0), sticky="e")

    def toggle_employee_active(self) -> None:
        emp_id = self._selected_employee_id()
        if emp_id is None:
            return
        ok, emp = self.guard(self.emp_svc.get_employee, emp_id)
        if not ok:
            return
        action = "activate" if not emp.is_active else "deactivate"
        if not messagebox.askyesno(self.t("confirm"), f"{action.title()} {emp.name}?", parent=self):
            return
        ok, _ = self.guard(self.emp_svc.set_employee_active, emp.id, not emp.is_active,
                           acting_employee_id=self.session.employee.id)
        if ok:
            self.refresh_employees()

    def delete_employee(self) -> None:
        emp_id = self._selected_employee_id()
        if emp_id is None:
            return
        ok, emp = self.guard(self.emp_svc.get_employee, emp_id)
        if not ok:
            return
        if not messagebox.askyesno(self.t("confirm"), self.t("confirm_delete", name=emp.name),
                                   icon="warning", parent=self):
            return
        ok, summary = self.guard(self.emp_svc.delete_and_revoke, emp_id, self.session.employee.id)
        if ok:
            msg = self.t("deleted_ok", name=summary["name"], rows=summary["attendance_deleted"])
            if summary["file_errors"]:
                msg += "\n\n" + "\n".join(summary["file_errors"])
            messagebox.showinfo(self.t("done"), msg, parent=self)
            self.refresh_employees()

    # ======================================================================
    # Records & reports (admin)
    # ======================================================================
    def build_records(self) -> None:
        self.emp_choices = self._employee_choices()
        bar = self.card(self.content, fill="x")
        b = tk.Frame(bar, bg=CARD, padx=14, pady=12)
        b.pack(fill="x")
        self.rf_date, self.rf_emp, self.rf_status = tk.StringVar(), tk.StringVar(value=self.t("all")), tk.StringVar(value=self.t("all"))
        tk.Label(b, text=self.t("date") + " (YYYY-MM-DD)", bg=CARD, fg=MUTED, font=font(9)).pack(side="left")
        ttk.Entry(b, textvariable=self.rf_date, width=13).pack(side="left", padx=(6, 14))
        tk.Label(b, text=self.t("employee"), bg=CARD, fg=MUTED, font=font(9)).pack(side="left")
        ttk.Combobox(b, textvariable=self.rf_emp, state="readonly", width=24,
                     values=[self.t("all")] + [l for l, _ in self.emp_choices]).pack(side="left", padx=(6, 14))
        tk.Label(b, text=self.t("status"), bg=CARD, fg=MUTED, font=font(9)).pack(side="left")
        ttk.Combobox(b, textvariable=self.rf_status, state="readonly", width=10,
                     values=[self.t("all")] + [self.t(s.lower()) for s in STATUSES]).pack(side="left", padx=(6, 14))
        style_button(b, self.t("filter"), self.refresh_records).pack(side="left", padx=4)
        style_button(b, self.t("clear"), self.clear_record_filters, "ghost").pack(side="left")
        style_button(b, "⇩ " + self.t("export_csv"), self.export_csv, "light").pack(side="right")

        cols = ("id", "date", "employee", "role", "status", "in", "out", "worked", "notes")
        self.rec_tree = ttk.Treeview(self.content, columns=cols, show="headings", selectmode="browse")
        heads = {"id": "#", "date": self.t("date"), "employee": self.t("employee"), "role": self.t("role"),
                 "status": self.t("status"), "in": self.t("in"), "out": self.t("out"),
                 "worked": self.t("worked"), "notes": self.t("notes")}
        widths = {"id": 46, "date": 94, "employee": 160, "role": 100, "status": 80, "in": 80, "out": 80,
                  "worked": 70, "notes": 220}
        for c in cols:
            self.rec_tree.heading(c, text=heads[c])
            self.rec_tree.column(c, width=widths[c], anchor="w")
        self.rec_tree.pack(fill="both", expand=True, pady=10)
        foot = tk.Frame(self.content, bg=BG)
        foot.pack(fill="x")
        self.rec_count = tk.Label(foot, bg=BG, fg=MUTED)
        self.rec_count.pack(side="left")
        style_button(foot, "🗑 " + self.t("delete"), self.delete_record, "danger").pack(side="right")
        style_button(foot, "✎ " + self.t("edit"), self.edit_record, "ghost").pack(side="right", padx=8)
        self.refresh_records()

    def _record_filters(self) -> Tuple[Optional[str], Optional[int], Optional[str]]:
        date = self.rf_date.get().strip() or None
        emp_id = next((i for l, i in self.emp_choices if l == self.rf_emp.get()), None)
        status = next((s for s in STATUSES if self.t(s.lower()) == self.rf_status.get()), None)
        return date, emp_id, status

    def clear_record_filters(self) -> None:
        self.rf_date.set("")
        self.rf_emp.set(self.t("all"))
        self.rf_status.set(self.t("all"))
        self.refresh_records()

    def refresh_records(self) -> None:
        ok, records = self.guard(self.att_svc.list_records, *self._record_filters())
        if not ok:
            return
        self.rec_tree.delete(*self.rec_tree.get_children())
        for r in records:
            self.rec_tree.insert("", "end", iid=str(r.id), values=(
                r.id, r.date, r.employee_name, r.role, self.status_label(r.status),
                r.check_in or "", r.check_out or "", r.worked_hhmm if r.status == "Present" else "", r.notes))
        self.rec_count.config(text=self.t("records_count", n=len(records)))

    def _selected_record_id(self) -> Optional[int]:
        sel = self.rec_tree.selection()
        if not sel:
            messagebox.showinfo(self.t("error"), self.t("select_row"), parent=self)
            return None
        return int(sel[0])

    def edit_record(self) -> None:
        rid = self._selected_record_id()
        if rid is None:
            return
        ok, records = self.guard(self.att_svc.list_records)
        record = next((r for r in records if r.id == rid), None) if ok else None
        if record:
            RecordEditDialog(self, record)

    def delete_record(self) -> None:
        rid = self._selected_record_id()
        if rid is None:
            return
        if messagebox.askyesno(self.t("confirm"), self.t("confirm_del_rec"), parent=self):
            ok, _ = self.guard(self.att_svc.delete_attendance, rid,
                                acting_employee_id=self.session.employee.id)
            if ok:
                self.refresh_records()

    def export_csv(self) -> None:
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv",
                                            filetypes=[("CSV", "*.csv")], initialfile="attendance_report.csv")
        if not path:
            return
        ok, count = self.guard(self.att_svc.export_attendance_csv, path, *self._record_filters())
        if ok:
            messagebox.showinfo(self.t("success"), self.t("exported", n=count, path=path), parent=self)


# ===========================================================================
# Dialogs
# ===========================================================================
class DayDialog(Dialog):
    """Mark or update attendance for one calendar day."""

    def __init__(self, app: AttendanceApp, st: CalendarDayState) -> None:
        super().__init__(app, f"{app.t('mark_day')} — {st.date}", 430, 380)
        self.st = st
        rec = st.record
        self.status = tk.StringVar(value=app.status_label(rec.status) if rec else app.status_label("Present"))
        self.cin = tk.StringVar(value=(rec.check_in or "")[:5] if rec else "")
        self.cout = tk.StringVar(value=(rec.check_out or "")[:5] if rec else "")
        self.notes = tk.StringVar(value=rec.notes if rec else "")
        self.field(0, app.t("status"), ttk.Combobox(self.body, textvariable=self.status, state="readonly",
                                                    values=[app.status_label(s) for s in STATUSES]))
        self.field(1, app.t("check_in_time"), ttk.Entry(self.body, textvariable=self.cin))
        self.field(2, app.t("check_out_time"), ttk.Entry(self.body, textvariable=self.cout))
        self.field(3, app.t("notes"), ttk.Entry(self.body, textvariable=self.notes))
        btns = tk.Frame(self.body, bg=CARD)
        btns.grid(row=4, column=0, columnspan=2, pady=(18, 0), sticky="e")
        if rec:
            style_button(btns, app.t("delete"), self.remove, "danger").pack(side="left", padx=6)
        style_button(btns, app.t("cancel"), self.destroy, "ghost").pack(side="left", padx=6)
        style_button(btns, app.t("save"), self.save).pack(side="left")

    def _status_value(self) -> str:
        return next((s for s in STATUSES if self.app.status_label(s) == self.status.get()), "Present")

    def save(self) -> None:
        app = self.app
        ok, _ = app.guard(app.att_svc.save_day, app.cal_employee_id, self.st.date, self._status_value(),
                          self.cin.get(), self.cout.get(), self.notes.get(),
                          acting_employee_id=app.session.employee.id)
        if ok:
            self.destroy()
            app.render_calendar()

    def remove(self) -> None:
        app = self.app
        if messagebox.askyesno(app.t("confirm"), app.t("confirm_del_rec"), parent=self):
            ok, _ = app.guard(app.att_svc.delete_attendance, self.st.record.id,
                              acting_employee_id=app.session.employee.id)
            if ok:
                self.destroy()
                app.render_calendar()


class RecordEditDialog(Dialog):
    """Edit an existing attendance row from the Records tab."""

    def __init__(self, app: AttendanceApp, record: Any) -> None:
        super().__init__(app, f"{app.t('edit')} — {record.employee_name} {record.date}", 430, 340)
        self.record = record
        self.status = tk.StringVar(value=app.status_label(record.status))
        self.cin = tk.StringVar(value=(record.check_in or "")[:5])
        self.cout = tk.StringVar(value=(record.check_out or "")[:5])
        self.notes = tk.StringVar(value=record.notes)
        self.field(0, app.t("status"), ttk.Combobox(self.body, textvariable=self.status, state="readonly",
                                                    values=[app.status_label(s) for s in STATUSES]))
        self.field(1, app.t("check_in_time"), ttk.Entry(self.body, textvariable=self.cin))
        self.field(2, app.t("check_out_time"), ttk.Entry(self.body, textvariable=self.cout))
        self.field(3, app.t("notes"), ttk.Entry(self.body, textvariable=self.notes))
        btns = tk.Frame(self.body, bg=CARD)
        btns.grid(row=4, column=0, columnspan=2, pady=(18, 0), sticky="e")
        style_button(btns, app.t("cancel"), self.destroy, "ghost").pack(side="left", padx=6)
        style_button(btns, app.t("save"), self.save).pack(side="left")

    def save(self) -> None:
        app = self.app
        status = next((s for s in STATUSES if app.status_label(s) == self.status.get()), "Present")
        ok, _ = app.guard(app.att_svc.update_attendance, self.record.id, status, self.cin.get(),
                          self.cout.get(), self.notes.get(),
                          acting_employee_id=app.session.employee.id)
        if ok:
            self.destroy()
            app.refresh_records()


class EmployeeEditDialog(Dialog):
    def __init__(self, app: AttendanceApp, emp: Any) -> None:
        super().__init__(app, f"{app.t('edit')} — {emp.name}", 440, 440)
        self.emp = emp
        self.v = {"name": tk.StringVar(value=emp.name), "contact": tk.StringVar(value=emp.contact),
                  "department": tk.StringVar(value=emp.department), "hours": tk.StringVar(value=f"{emp.expected_hours:g}")}
        self.role = tk.StringVar(value=emp.role)
        self.field(0, app.t("name"), ttk.Entry(self.body, textvariable=self.v["name"]))
        self.field(1, app.t("role"), ttk.Combobox(self.body, textvariable=self.role, values=list(ROLES), state="readonly"))
        self.field(2, app.t("contact"), ttk.Entry(self.body, textvariable=self.v["contact"]))
        self.field(3, app.t("department"), ttk.Entry(self.body, textvariable=self.v["department"]))
        self.field(4, app.t("hours"), ttk.Entry(self.body, textvariable=self.v["hours"]))
        photo = tk.Frame(self.body, bg=CARD)
        style_button(photo, "🖼 " + app.t("change_photo"), self.pick_photo, "ghost").pack(side="left", padx=(0, 6))
        style_button(photo, "📷 " + app.t("capture_photo"),
                     lambda: CaptureDialog(app, self.apply_photo), "ghost").pack(side="left")
        self.field(5, app.t("avatar"), photo)
        btns = tk.Frame(self.body, bg=CARD)
        btns.grid(row=6, column=0, columnspan=2, pady=(18, 0), sticky="e")
        style_button(btns, app.t("cancel"), self.destroy, "ghost").pack(side="left", padx=6)
        style_button(btns, app.t("save"), self.save).pack(side="left")

    def pick_photo(self) -> None:
        path = filedialog.askopenfilename(parent=self, filetypes=[("Images", "*.png *.jpg *.jpeg *.gif *.bmp")])
        if path:
            self.apply_photo(path)

    def apply_photo(self, path: str) -> None:
        ok, _ = self.app.guard(self.app.emp_svc.set_avatar, self.emp.id, path)
        if ok:
            messagebox.showinfo(self.app.t("success"), self.app.t("saved"), parent=self)

    def save(self) -> None:
        app = self.app
        ok, _ = app.guard(app.emp_svc.update_employee, self.emp.id, self.v["name"].get(), self.role.get(),
                          self.v["contact"].get(), self.v["department"].get(), self.v["hours"].get(),
                          acting_employee_id=app.session.employee.id)
        if ok:
            self.destroy()
            messagebox.showinfo(app.t("success"), app.t("employee_updated"), parent=app)
            app.refresh_employees()


class CaptureDialog(Dialog):
    """Capture a profile photo from the webcam and hand the file path to a callback."""

    def __init__(self, app: AttendanceApp, on_done: Callable[[str], None]) -> None:
        super().__init__(app, app.t("capture_photo"), 380, 400)
        self.on_done = on_done
        self.cam = CameraPreviewWidget(self.body, app.t("no_camera"))
        self.cam.pack()
        self.cam.start()
        self.btns = tk.Frame(self.body, bg=CARD)
        self.btns.pack(pady=14)
        style_button(self.btns, app.t("cancel"), self.close, "ghost").pack(side="left", padx=6)
        if self.cam.available:
            style_button(self.btns, "📸 " + app.t("capture"), self.take).pack(side="left", padx=6)
        self.protocol("WM_DELETE_WINDOW", self.close)

    def take(self) -> None:
        path = self.app.temp_image_path()
        if self.cam.capture_to_file(path):
            self.close()
            self.on_done(path)
        else:
            messagebox.showwarning(self.app.t("error"), self.app.t("no_camera"), parent=self)

    def close(self) -> None:
        self.cam.stop()
        self.destroy()


class CameraPunchDialog(Dialog):
    """Check-in / check-out through the camera for the user who is ALREADY logged in.

    1st press = check-in, 2nd press = check-out (the service decides). No password needed,
    because the person is already authenticated by the login screen.
    """

    def __init__(self, app: AttendanceApp) -> None:
        super().__init__(app, app.t("camera_punch"), 400, 580)
        tk.Label(self.body, text=app.t("camera_hint"), bg=CARD, fg=MUTED, wraplength=350,
                 justify="center").pack(pady=(0, 8))
        self.cam = CameraPreviewWidget(self.body, app.t("no_camera"), guide=True)
        self.cam.pack()
        self.cam.start()
        self.next_lbl = tk.Label(self.body, bg=PRIMARY_SOFT, fg=ON_SOFT, font=font(11, "bold"),
                                 padx=12, pady=8)
        self.next_lbl.pack(fill="x", pady=(14, 10))
        self._refresh_next_action()
        self.punch_btn = style_button(self.body, "📸  " + app.t("capture_punch"), self.submit)
        self.punch_btn.config(font=font(12, "bold"), pady=12)
        self.punch_btn.pack(fill="x")
        style_button(self.body, app.t("close"), self.close, "ghost").pack(fill="x", pady=(8, 0))
        self.protocol("WM_DELETE_WINDOW", self.close)

    def _refresh_next_action(self) -> None:
        app = self.app
        ok, summary = app.guard(app.att_svc.today_summary, app.session.employee.id)
        if not ok:
            self.next_lbl.config(text="")
            return
        key = {"in_progress": "next_check_out", "complete": "next_done"}.get(summary["state"], "next_check_in")
        self.next_lbl.config(text=app.t(key))

    def submit(self) -> None:
        app = self.app
        if not (self.cam.available and self.cam.has_frame):
            messagebox.showwarning(app.t("error"), app.t("no_camera"), parent=self)
            return
        self.cam.freeze(True)  # the frame is "captured": freeze the preview while punching
        ok, result = app.guard(app.att_svc.punch_attendance, app.session.employee.id)
        if not ok:
            self.cam.freeze(False)
            return
        app._announce_punch(result, parent=self)
        self.close()
        app.reset_location()  # the next punch needs a new location check
        app.switch_tab(app.current_tab)  # refresh Home / Calendar with the new punch

    def close(self) -> None:
        self.cam.stop()
        self.destroy()


class FacePunchDialog(Dialog):
    """Kiosk-style quick check-in/out from the login screen: camera preview + identity confirmation.

    NOTE: this confirms identity with username/password. It does not perform face
    recognition; the preview is a visual aid for the kiosk.
    """

    def __init__(self, app: AttendanceApp) -> None:
        super().__init__(app, app.t("face_title"), 400, 560)
        tk.Label(self.body, text=app.t("face_hint"), bg=CARD, fg=MUTED).pack(pady=(0, 8))
        self.cam = CameraPreviewWidget(self.body, app.t("no_camera"))
        self.cam.pack()
        self.cam.start()
        form = tk.Frame(self.body, bg=CARD)
        form.pack(fill="x", pady=12)
        self.user, self.pw = tk.StringVar(), tk.StringVar()
        for i, (key, var, secret) in enumerate((("username", self.user, False), ("password", self.pw, True))):
            tk.Label(form, text=app.t(key), bg=CARD, fg=MUTED, font=font(9)).grid(row=i, column=0, sticky="w", pady=5)
            ttk.Entry(form, textvariable=var, show="•" if secret else "").grid(row=i, column=1, sticky="ew", padx=(10, 0))
        form.columnconfigure(1, weight=1)
        style_button(self.body, app.t("verify_punch"), self.submit).pack(fill="x")
        style_button(self.body, app.t("close"), self.close, "ghost").pack(fill="x", pady=(8, 0))
        self.protocol("WM_DELETE_WINDOW", self.close)

    def submit(self) -> None:
        app = self.app
        ok, emp = app.guard(app.auth.verify_for_punch, self.user.get(), self.pw.get())
        if not ok:
            return
        ok, result = app.guard(app.att_svc.punch_attendance, emp.id)
        if ok:
            app._announce_punch(result, parent=self)
            self.pw.set("")

    def close(self) -> None:
        self.cam.stop()
        self.destroy()
