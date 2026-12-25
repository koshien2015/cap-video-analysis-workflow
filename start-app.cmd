@echo off
rem Start the local web app and open it in the browser.
cd /d "%~dp0app"
where yarn >nul 2>nul || (echo Run scripts\setup-windows.ps1 first. & pause & exit /b 1)
call yarn install --frozen-lockfile --silent
if errorlevel 1 (pause & exit /b 1)
call yarn --silent start
if errorlevel 1 pause
