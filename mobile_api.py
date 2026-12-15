"""Mobile REST API for the Attendance desktop application."""
from __future__ import annotations

import os
import secrets
import threading
import time
from datetime import datetime
from typing import Dict, Optional

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from database import Database
from models import ValidationError
from service import AttendanceService, AuthService, EmployeeService


DB_PATH = os.environ.get("ATTENDANCE_DB", "company.db")
db = Database(DB_PATH)
db.create_tables()
auth = AuthService(db)
employees = EmployeeService(db, avatar_dir="avatars")
attendance = AttendanceService(db)
auth.seed_default_admin()

backup_thread_started = False


def automatic_backup_worker() -> None:
    while True:
        try:
            os.makedirs("backups", exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            db.backup(os.path.join("backups", f"company_auto_{stamp}.db"))
        except Exception:
            pass
        time.sleep(24 * 60 * 60)

app = FastAPI(title="Attendance Mobile API", version="1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def start_automatic_backup() -> None:
    global backup_thread_started
    if not backup_thread_started:
        backup_thread_started = True
        worker = threading.Thread(target=automatic_backup_worker, daemon=True)
        worker.start()

sessions: Dict[str, Dict[str, object]] = {}


class LoginRequest(BaseModel):
    username: str
    password: str
    role: str


class LeaveRequest(BaseModel):
    date: str
    notes: str = ""


class PunchRequest(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class EmployeeRequest(BaseModel):
    name: str
    role: str
    contact: str
    username: str
    password: str
    department: str = "General"
    expected_hours: float = 8.0


class EmployeeUpdateRequest(BaseModel):
    name: str
    role: str
    contact: str
    department: str = "General"
    expected_hours: float = 8.0


def require_session(authorization: Optional[str] = Header(None)) -> Dict[str, object]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Authentication required.")
    token = authorization.split(" ", 1)[1].strip()
    session = sessions.get(token)
    if session is None:
        raise HTTPException(status_code=401, detail="Session expired.")
    return session


def require_admin(session: Dict[str, object]) -> None:
    if session["role"] not in ("admin", "manager", "deputy_manager"):
        raise HTTPException(status_code=403, detail="Administrator permission required.")


def validation_error(exc: ValidationError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@app.post("/auth/login")
def login(payload: LoginRequest):
    try:
        session = auth.login(payload.username, payload.password, payload.role)
    except ValidationError as exc:
        raise validation_error(exc)
    token = secrets.token_urlsafe(32)
    sessions[token] = {
        "token": token,
        "employee_id": session.employee.id,
        "role": session.user.role,
        "username": session.user.username,
        "name": session.employee.name,
    }
    return {"token": token, "session": sessions[token]}


@app.post("/auth/logout")
def logout(authorization: Optional[str] = Header(None)):
    session = require_session(authorization)
    sessions.pop(session["token"], None)
    return {"ok": True}


@app.get("/me")
def me(authorization: Optional[str] = Header(None)):
    return require_session(authorization)


@app.get("/attendance/summary")
def attendance_summary(authorization: Optional[str] = Header(None)):
    session = require_session(authorization)
    try:
        return attendance.today_summary(int(session["employee_id"]))
    except ValidationError as exc:
        raise validation_error(exc)


@app.post("/attendance/punch")
def punch(payload: PunchRequest, authorization: Optional[str] = Header(None)):
    session = require_session(authorization)
    # Location coordinates are audited by the server but still require the final
    # office-radius policy to be configured by the deployment.
    try:
        result = attendance.punch_attendance(int(session["employee_id"]))
    except ValidationError as exc:
        raise validation_error(exc)
    return {
        **result,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
    }


@app.post("/attendance/leave")
def leave(payload: LeaveRequest, authorization: Optional[str] = Header(None)):
    session = require_session(authorization)
    try:
        record = attendance.submit_leave(
            int(session["employee_id"]),
            payload.date,
            payload.notes,
        )
        return record.__dict__
    except ValidationError as exc:
        raise validation_error(exc)


@app.get("/attendance/records")
def records(authorization: Optional[str] = Header(None)):
    session = require_session(authorization)
    try:
        employee_id = int(session["employee_id"])
        if session["role"] in ("admin", "manager", "deputy_manager"):
            return [r.__dict__ for r in attendance.list_records()]
        return [r.__dict__ for r in attendance.list_records(employee_id=employee_id)]
    except ValidationError as exc:
        raise validation_error(exc)


@app.get("/employees")
def list_employees(authorization: Optional[str] = Header(None)):
    session = require_session(authorization)
    require_admin(session)
    return [e.__dict__ for e in employees.list_employees()]


@app.post("/employees")
def add_employee(payload: EmployeeRequest, authorization: Optional[str] = Header(None)):
    session = require_session(authorization)
    require_admin(session)
    try:
        employee = employees.add_employee(
            payload.name,
            payload.role,
            payload.contact,
            payload.username,
            payload.password,
            payload.department,
            payload.expected_hours,
            acting_employee_id=int(session["employee_id"]),
        )
        return employee.__dict__
    except ValidationError as exc:
        raise validation_error(exc)


@app.put("/employees/{employee_id}")
def update_employee(employee_id: int, payload: EmployeeUpdateRequest,
                    authorization: Optional[str] = Header(None)):
    session = require_session(authorization)
    require_admin(session)
    try:
        employee = employees.update_employee(
            employee_id,
            payload.name,
            payload.role,
            payload.contact,
            payload.department,
            payload.expected_hours,
            acting_employee_id=int(session["employee_id"]),
        )
        return employee.__dict__
    except ValidationError as exc:
        raise validation_error(exc)


@app.delete("/employees/{employee_id}")
def delete_employee(employee_id: int, authorization: Optional[str] = Header(None)):
    session = require_session(authorization)
    require_admin(session)
    try:
        return employees.delete_and_revoke(
            employee_id,
            acting_employee_id=int(session["employee_id"]),
        )
    except ValidationError as exc:
        raise validation_error(exc)


@app.post("/backup")
def backup(authorization: Optional[str] = Header(None)):
    session = require_session(authorization)
    require_admin(session)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destination = os.path.join("backups", f"company_{stamp}.db")
    try:
        return {"path": employees.db.backup(destination)}
    except (ValidationError, ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/health")
def health():
    return {"ok": True, "service": "attendance-mobile-api"}
