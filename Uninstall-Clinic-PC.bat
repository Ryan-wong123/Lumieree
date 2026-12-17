@echo off
rem Double-click to stop Lumieree starting automatically on this PC (asks for administrator permission).
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\uninstall-clinic-pc.ps1"
pause
