@echo off
rem Start the local web app and open it in the browser.
if not exist "%~dp0.venv\Scripts\python.exe" (echo Run setup-gpu.cmd or setup-cpu.cmd first. & pause & exit /b 1)
cd /d "%~dp0app" || exit /b 1
where yarn >nul 2>nul || (echo Run setup-gpu.cmd or setup-cpu.cmd first. & pause & exit /b 1)
call yarn install --frozen-lockfile --silent
if errorlevel 1 (pause & exit /b 1)
call yarn --silent start
if errorlevel 1 pause
