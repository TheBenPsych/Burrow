@echo off
title Stop Burrow
cd /d "%~dp0"
echo Stopping Burrow and freeing your GPU...
docker compose -p burrow stop
if errorlevel 1 (
  echo Couldn't stop Burrow. Is Docker Desktop running?
  pause
  exit /b 1
)
echo.
echo Burrow is stopped. Your chats and models are kept safe.
timeout /t 5 >nul
