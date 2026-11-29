@echo off
setlocal
title Rebuild Burrow
cd /d "%~dp0"
echo This rebuilds Burrow from the newest version on GitHub.
echo Only use it if Claude asks you to, or if the Update button inside Burrow isn't working.
echo Your chats and models are kept.
echo.
pause

docker info >nul 2>nul
if errorlevel 1 goto nodocker

rem Build from the newest version on GitHub, so an older copy of this folder can't take Burrow back in time.
set "SRC=%TEMP%\burrow-rebuild"
set "TOP="
if exist "%SRC%" rmdir /s /q "%SRC%"
mkdir "%SRC%"
echo Downloading the newest Burrow from GitHub...
curl -fsSL --retry 5 --retry-delay 3 -o "%SRC%\burrow.zip" "https://github.com/TheBenPsych/Burrow/archive/refs/heads/main.zip"
if errorlevel 1 goto localbuild
tar -xf "%SRC%\burrow.zip" -C "%SRC%"
if errorlevel 1 goto localbuild
for /d %%D in ("%SRC%\*") do set "TOP=%%D"
if not defined TOP goto localbuild
if not exist "%TOP%\docker-compose.yml" goto localbuild
cd /d "%TOP%"
goto build

:localbuild
echo.
echo Couldn't download the newest version, so Burrow is rebuilt from the files in this folder instead.
cd /d "%~dp0"

:build
docker compose -p burrow up -d --build --remove-orphans
if errorlevel 1 goto failed
cd /d "%~dp0"
if exist "%SRC%" rmdir /s /q "%SRC%"
start "" http://localhost:7700
echo Done.
timeout /t 5 >nul
exit /b 0

:nodocker
echo Docker Desktop isn't running. Open Docker Desktop, wait until it says "Engine running",
echo then double-click Rebuild Burrow again.
pause
exit /b 1

:failed
echo.
echo Something went wrong. Copy this window's text and paste it to Claude.
pause
exit /b 1
