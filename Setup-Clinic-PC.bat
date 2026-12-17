@echo off
rem Double-click to set up this PC to host Lumieree for the clinic Wi-Fi (asks for administrator permission).
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup-clinic-pc.ps1"
pause
