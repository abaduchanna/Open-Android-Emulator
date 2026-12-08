@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-apk.ps1" %*
pause
