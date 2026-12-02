@echo off
setlocal
title CloudPilot AI
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_app.ps1" %*
set "CLOUDPILOT_EXIT=%ERRORLEVEL%"
if not "%CLOUDPILOT_EXIT%"=="0" (
    echo.
    echo CloudPilot could not start. Read the error above.
    pause
)
exit /b %CLOUDPILOT_EXIT%
