$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$output = Join-Path (Split-Path -Parent (Split-Path -Parent $project)) "installers"
New-Item -ItemType Directory -Force -Path $output | Out-Null

Set-Location $project
py -3.13 -m PyInstaller --clean --noconfirm --onefile --windowed `
  --name AttendanceDesktop `
  --distpath $output `
  --workpath (Join-Path $project "build\pyinstaller") `
  --specpath (Join-Path $project "build\pyinstaller") `
  main.py

Write-Host "Desktop executable created at $output\AttendanceDesktop.exe"
