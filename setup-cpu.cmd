@echo off
setlocal
cd /d "%~dp0" || exit /b 1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup-windows.ps1" -Cpu
set "result=%ERRORLEVEL%"
if "%result%"=="0" (
    echo Setup finished. Check any warnings above, then open start-app.cmd.
) else (
    echo Setup failed. See the error above and docs\setup.md.
)
pause
exit /b %result%
