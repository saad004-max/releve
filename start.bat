@echo off
rem Double-click to start the project. Pass --Reset-style args through, e.g.: start.bat -Reset
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
if errorlevel 1 pause
