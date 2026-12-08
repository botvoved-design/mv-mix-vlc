@echo off
rem ============================================================
rem  MV Mix - uninstaller launcher (ASCII-only on purpose)
rem  The window is created by uninstall.ps1 and stays open until
rem  you close it; progress and a log are visible in it.
rem ============================================================
setlocal EnableExtensions
where powershell >nul 2>&1
if errorlevel 1 (
    echo PowerShell is not available on this computer.
    echo Run uninstall.ps1 with PowerShell manually.
    pause
    exit /b 1
)
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0uninstall.ps1"
exit /b 0
