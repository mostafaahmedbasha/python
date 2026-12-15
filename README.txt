Attendance installer package
============================

Windows desktop
---------------
Run AttendanceDesktop.exe. On first run it creates its database and avatar
folder in %LOCALAPPDATA%\M5Attendance. It starts with:

  Username: admin
  Password: Admin@2026!

Change the default password after the first sign-in.

Android and iPhone
------------------
The `web` folder is an installable Progressive Web App (PWA). Host the contents
of this package on an HTTPS website, then send the website URL to employees.
Android users choose Install app in Chrome. iPhone users choose Share, then Add
to Home Screen in Safari.

The mobile app must be configured with the HTTPS URL of a deployed attendance
API. It cannot reach a server running only on this computer's private Wi-Fi IP
from outside the local network.

Android APK
-----------
An Expo account is required to build the native APK. From the mobile project,
run `npx eas-cli login`, then run `build_android.ps1`. The PWA is the mobile
install option until an APK is built.

Security
--------
The Windows executable is currently unsigned. Windows or organizational
Application Control policies may block it. Do not bypass your organization's
security policy; have the administrator review/sign the application.
