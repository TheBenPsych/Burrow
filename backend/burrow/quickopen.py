"""Quick open from anywhere on Windows (v0.26.0), like Claude's quick-entry shortcut.

Burrow runs inside Docker, which can't listen to your keyboard, so this hands you a small setup file instead:
"Burrow Quick Open.bat". Run it once and it
- saves a tiny PowerShell helper to %LOCALAPPDATA%\\Burrow\\quick-open.ps1,
- starts it now and every time Windows starts (a shortcut in your Startup folder),
- and that helper waits for Ctrl + Alt + Space: it brings the Burrow window to the front, or opens Burrow in its own
  app window (Microsoft Edge's app mode, no tabs or address bar) on a new chat.
Run the same file again to remove it. Nothing needs installing, and it uses no graphics card memory."""
from __future__ import annotations

import base64

from fastapi import APIRouter
from fastapi.responses import Response

router = APIRouter()

PS1 = r"""$ErrorActionPreference = 'SilentlyContinue'
$url = '__URL__'
$one = New-Object System.Threading.Mutex($false, 'BurrowQuickOpen')
if (-not $one.WaitOne(0)) { exit }
Add-Type -AssemblyName System.Windows.Forms
Add-Type -TypeDefinition @'
using System; using System.Text; using System.Runtime.InteropServices;
public static class BQ {
  [StructLayout(LayoutKind.Sequential)] public struct MSG { public IntPtr h; public uint m; public IntPtr w; public IntPtr l; public uint t; public int x; public int y; }
  public delegate bool EP(IntPtr h, IntPtr p);
  [DllImport("user32.dll")] public static extern bool RegisterHotKey(IntPtr h, int id, uint mod, uint vk);
  [DllImport("user32.dll")] public static extern int GetMessage(out MSG m, IntPtr h, uint a, uint b);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EP f, IntPtr p);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  public static IntPtr Find() {
    IntPtr hit = IntPtr.Zero;
    EnumWindows(delegate (IntPtr h, IntPtr p) {
      if (!IsWindowVisible(h)) return true;
      StringBuilder s = new StringBuilder(512); GetWindowText(h, s, 512); string t = s.ToString();
      if (t == "Burrow" || t.StartsWith("Burrow - ")) { hit = h; return false; }
      return true;
    }, IntPtr.Zero);
    return hit;
  }
}
'@
function Open-Burrow {
  $w = [BQ]::Find()
  if ($w -ne [IntPtr]::Zero) {
    if ([BQ]::IsIconic($w)) { [void][BQ]::ShowWindow($w, 9) }
    [void][BQ]::SetForegroundWindow($w); return
  }
  try { $null = Invoke-WebRequest "$url/api/health" -UseBasicParsing -TimeoutSec 3 }
  catch {
    [void][System.Windows.Forms.MessageBox]::Show("Burrow isn't running. Double-click 'Start Burrow' in your Burrow folder, then press Ctrl + Alt + Space again.", 'Burrow')
    return
  }
  $edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
  if ($edge) { Start-Process $edge "--app=$url/#/chat" } else { Start-Process "$url/#/chat" }
}
if (-not [BQ]::RegisterHotKey([IntPtr]::Zero, 1, 0x4003, 0x20)) {
  [void][System.Windows.Forms.MessageBox]::Show('Ctrl + Alt + Space is already used by another program, so Burrow quick open could not start.', 'Burrow')
  exit
}
$msg = New-Object BQ+MSG
while ([BQ]::GetMessage([ref]$msg, [IntPtr]::Zero, 0, 0) -gt 0) { if ($msg.m -eq 0x0312) { Open-Burrow } }
"""

BAT = r"""@echo off
setlocal
title Burrow quick open
set "DIR=%LOCALAPPDATA%\Burrow"
set "PS1=%DIR%\quick-open.ps1"
set "LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Burrow Quick Open.lnk"
echo.
echo   Burrow quick open: press Ctrl + Alt + Space anywhere to open Burrow.
echo.
call :stop
if not exist "%LNK%" goto install
choice /C YN /M "Quick open is already set up. Remove it"
if errorlevel 2 goto install
del "%LNK%" >nul 2>nul
del "%PS1%" >nul 2>nul
echo.
echo Removed. Ctrl + Alt + Space no longer opens Burrow.
goto end

:install
if not exist "%DIR%" mkdir "%DIR%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[IO.File]::WriteAllBytes($env:PS1, [Convert]::FromBase64String('__B64__'))"
if errorlevel 1 goto fail
powershell -NoProfile -ExecutionPolicy Bypass -Command "$q=[char]34; $s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK); $s.TargetPath='powershell.exe'; $s.Arguments='-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File '+$q+$env:PS1+$q; $s.WindowStyle=7; $s.Save()"
if errorlevel 1 goto fail
start "" powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%PS1%"
echo Done! Press Ctrl + Alt + Space to open Burrow. It also works after you restart your PC.
echo To remove it, run this file again.
goto end

:stop
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object { $_.CommandLine -like '*quick-open.ps1*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>nul
exit /b 0

:fail
echo Something went wrong. Copy this window and paste it to Claude.

:end
echo.
pause
"""


def make_bat(url: str = "http://localhost:7700") -> str:
    ps1 = PS1.replace("__URL__", url).replace("\r\n", "\n").replace("\n", "\r\n")
    b64 = base64.b64encode(ps1.encode("utf-8-sig")).decode()
    return BAT.replace("__B64__", b64).replace("\r\n", "\n").replace("\n", "\r\n")


@router.get("/api/quick-open.bat")
def quick_open_bat() -> Response:
    return Response(make_bat(), media_type="application/octet-stream",
                    headers={"Content-Disposition": 'attachment; filename="Burrow Quick Open.bat"'})
