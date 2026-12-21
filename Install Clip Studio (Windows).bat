@echo off
title Installing Clip Studio
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\install.ps1"
if errorlevel 1 (
  echo.
  echo   Something went wrong. Take a screenshot of this window and send it to support.
)
pause
