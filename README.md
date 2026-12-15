# Attendance & Shift Management

Desktop attendance management application built with Python, Tkinter, and SQLite.

## Run

```powershell
python main.py
```

Default administrator:

- Username: `admin`
- Password: `Admin@2026!`

## Architecture

- `main.py` initializes the database and services, then starts the Tkinter application.
- `models.py` contains domain objects and input validation.
- `database.py` contains SQLite schema, migrations, queries, audit records, backups, and leave/shift tables.
- `service.py` contains authentication, employee, attendance, role, leave, shift, export, and audit logic.
- `gui.py` contains the bilingual Tkinter interface.
- `test_console.py` verifies the domain, database, service, export, and password flows.

## Main Features

- Bilingual English and Arabic interface.
- Employee accounts, employee photos, role management, account activation, and permanent deletion.
- Check-in, check-out, absence, leave, monthly totals, and calendar states.
- Annual leave balances, overtime and lateness calculations, and shift assignment.
- CSV and PDF report exports.
- SQLite database backups.
- Audit log for employee, attendance, account, shift, and backup operations.
- PBKDF2-SHA256 salted password hashing and temporary login lockout.
- Service-layer role enforcement for administrative operations.

## Verification Notes

The camera preview is a real webcam preview, but it is not face recognition. The face/kiosk
flow uses username and password verification. Location verification compares workstation-entered
coordinates with a configured office coordinate and radius; it is not automatic GPS acquisition.
Production deployment should replace these with trusted GPS/device APIs and a face-recognition
provider or offline model.
