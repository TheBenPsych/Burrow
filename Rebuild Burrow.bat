@echo off
title Rebuild Burrow
cd /d "%~dp0"
echo This rebuilds Burrow from the files in this folder.
echo Only use it if Claude asks you to, or if the Update button inside Burrow isn't working.
echo Your chats and models are kept.
echo.
pause
docker compose up -d --build --remove-orphans
if errorlevel 1 (
  echo Something went wrong. Copy this window's text and paste it to Claude.
  pause
  exit /b 1
)
start "" http://localhost:7700
echo Done.
timeout /t 5 >nul
