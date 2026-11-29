@echo off
title Burrow logs
cd /d "%~dp0"
docker info >nul 2>nul
if errorlevel 1 (
  echo Docker Desktop isn't running, so Burrow isn't either. Double-click Start Burrow first.
  pause
  exit /b 1
)
echo Showing Burrow's recent messages. Copy this window's text to Claude if something broke.
echo Press Ctrl+C to stop watching.
echo.
docker logs --tail 200 -f burrow
pause
