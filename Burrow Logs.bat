@echo off
title Burrow logs
cd /d "%~dp0"
echo Showing Burrow's recent messages. Copy this window's text to Claude if something broke.
echo Press Ctrl+C to stop watching.
echo.
docker compose logs --tail 200 -f burrow
pause
