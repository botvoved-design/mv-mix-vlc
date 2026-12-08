@echo off
rem ============================================================
rem  MV Mix - installer launcher (ASCII-only on purpose)
rem  The installer window is created by install.ps1 and stays open
rem  until you close it; progress and a log are visible in it.
rem ============================================================
setlocal EnableExtensions
where powershell >nul 2>&1
if errorlevel 1 (
    echo PowerShell is not available on this computer.
    echo Run install.ps1 with PowerShell manually.
    pause
    exit /b 1
)
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0install.ps1"
exit /b 0
