@echo off
setlocal
title Burrow
cd /d "%~dp0"
echo.
echo   ============================
echo     Starting Burrow...
echo   ============================
echo.

where docker >nul 2>nul
if errorlevel 1 goto nodocker

docker info >nul 2>nul
if not errorlevel 1 goto dockerok

echo Docker Desktop isn't running yet. Starting it now (this can take a minute)...
if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
set /a tries=0
:waitdocker
timeout /t 3 /nobreak >nul
docker info >nul 2>nul
if not errorlevel 1 goto dockerok
set /a tries+=1
if %tries% lss 60 goto waitdocker
echo.
echo Docker Desktop did not start. Open Docker Desktop yourself, wait until it
echo says "Engine running", then double-click Start Burrow again.
goto fail

:dockerok
echo Docker is running.

rem Already installed? Just start it. (Updates happen inside Burrow with the Update button.)
set "LAYOUT=3"
set "HAVE=0"
for /f "delims=" %%L in ('docker inspect burrow --format "{{index .Config.Labels `burrow.layout`}}" 2^>nul') do set "HAVE=%%L"
if "%HAVE:~0,1%"=="<" set "HAVE=0"
if %HAVE% LSS %LAYOUT% goto build
docker compose -p burrow start
if errorlevel 1 goto build
goto started

:build
echo Building and starting Burrow. The FIRST time this downloads about 10 GB,
echo so it can take 10 to 30 minutes. After that it starts in seconds.
echo.
docker compose up -d --build
if errorlevel 1 goto composefail

:started

echo.
echo Waiting for Burrow to be ready...
set /a tries=0
:waitapp
curl -s -f http://localhost:7700/api/health >nul 2>nul
if not errorlevel 1 goto ready
set /a tries+=1
if %tries% gtr 90 goto slow
timeout /t 2 /nobreak >nul
goto waitapp

:ready
echo.
echo   Burrow is running! Opening it in your browser...
echo   (If it doesn't open, go to http://localhost:7700)
echo.
start "" http://localhost:7700
echo You can close this window. Burrow keeps running in the background.
echo To turn it off and free your GPU, double-click "Stop Burrow".
timeout /t 8 >nul
exit /b 0

:slow
echo Burrow is taking a long time to start. Here are its last messages:
docker compose logs --tail 40 burrow
goto fail

:composefail
echo.
echo Something went wrong starting Burrow. If you see "could not select device
echo driver nvidia" or a GPU error: update your NVIDIA driver, restart your PC,
echo and make sure Docker Desktop uses the WSL 2 engine.
echo If you see "port is already allocated" or "7700": another program, or an old copy
echo of Burrow, is using Burrow's address. Restart your PC and try again.
echo If you see "no space left on device": your C: drive is full. Free some space
echo (empty the Recycle Bin, delete big files you don't need) and try again.
echo Copy everything in this window and paste it to Claude so it can fix it.
goto fail

:nodocker
echo Docker Desktop is not installed (or not on PATH).
echo Install it from https://www.docker.com/products/docker-desktop/ then try again.
goto fail

:fail
echo.
pause
exit /b 1
