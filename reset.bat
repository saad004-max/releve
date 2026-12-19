@echo off
rem Rebuilds the demo database (new passwords from .env), retrains the model, then starts the app.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Reset
if errorlevel 1 pause
