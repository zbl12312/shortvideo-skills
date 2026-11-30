@echo off
rem Windows: double-click this file to install. It runs install.ps1 with PowerShell.
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause
