; Burrow desktop app installer (v0.33.0). Built by .github/workflows/desktop.yml with Inno Setup.
; v0.54.0: two ways to install (the first screen asks; updates pass /ALLUSERS or /CURRENTUSER):
;  - for everyone on this PC (recommended, Windows asks to allow changes): Program Files, plus a shared folder
;    C:\ProgramData\Burrow that every Windows account may save into, for the engines and models (downloaded once).
;    burrow-install.ini next to Burrow.exe names that folder; Burrow reads it (host.shared_home).
;  - for you only (no administrator needed): %LOCALAPPDATA%\Programs\Burrow, everything in %LOCALAPPDATA%\Burrow.
; Chats, projects, characters and settings always stay in each account's own %LOCALAPPDATA%\Burrow, and are kept on
; uninstall (so are the shared engines and models).
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6B7E1A52-3C0B-4E7C-9C3E-8F1D2B5A9B11}
AppName=Burrow
AppVersion={#AppVersion}
AppPublisher=Burrow
; {autopf} = Program Files for everyone, %LOCALAPPDATA%\Programs for you only (where it always was)
DefaultDirName={autopf}\Burrow
DefaultGroupName=Burrow
DisableProgramGroupPage=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=commandline dialog
; v0.54.1: always ask when run by hand (it used to reuse "for me only" silently). Updates pass /ALLUSERS or /CURRENTUSER.
UsePreviousPrivileges=no
OutputDir=..\dist
OutputBaseFilename=Burrow-Setup
SetupIconFile=burrow.ico
UninstallDisplayIcon={app}\Burrow.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
; Burrow reopens itself after an update: the installer must never start a second copy
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Put a Burrow icon on the desktop"; GroupDescription: "Shortcuts:"

[InstallDelete]
; v0.51.2: remove the old page files first, so an update never leaves an old page behind
Type: filesandordirs; Name: "{app}\_internal\burrow\static"
Type: filesandordirs; Name: "{app}\burrow\static"
; v0.54.0: written again below only when installing for everyone
Type: files; Name: "{app}\burrow-install.ini"

[Dirs]
; the shared folder: every Windows account may add and change files in it (engines, models, who has Burrow open)
Name: "{commonappdata}\Burrow"; Permissions: users-modify; Check: IsAdminInstallMode; Flags: uninsneveruninstall
Name: "{commonappdata}\Burrow\engines"; Permissions: users-modify; Check: IsAdminInstallMode; Flags: uninsneveruninstall
Name: "{commonappdata}\Burrow\models"; Permissions: users-modify; Check: IsAdminInstallMode; Flags: uninsneveruninstall

[INI]
Filename: "{app}\burrow-install.ini"; Section: "install"; Key: "shared"; String: "{commonappdata}\Burrow"; Check: IsAdminInstallMode; Flags: uninsdeletesection

[Files]
Source: "..\dist\Burrow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Burrow"; Filename: "{app}\Burrow.exe"
Name: "{autodesktop}\Burrow"; Filename: "{app}\Burrow.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Burrow.exe"; Description: "Open Burrow now"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
// v0.55.1: an update run while Burrow was still open in another Windows account couldn't replace Burrow.exe and
// stopped halfway, after [InstallDelete] had already removed the page files: every copy then showed only "Not Found".
// Now Setup first checks that nobody has Burrow.exe open, and stops before changing anything if someone does.
const
  GENERIC_WRITE = $40000000;
  OPEN_EXISTING = 3;

function CreateFileW(lpFileName: String; dwDesiredAccess, dwShareMode, lpSecurityAttributes,
  dwCreationDisposition, dwFlagsAndAttributes, hTemplateFile: Integer): Integer;
  external 'CreateFileW@kernel32.dll stdcall';
function CloseHandle(hObject: Integer): Integer;
  external 'CloseHandle@kernel32.dll stdcall';

function FileInUse(const Path: String): Boolean;
var
  H: Integer;
begin
  Result := False;
  if not FileExists(Path) then
    Exit;
  H := CreateFileW(Path, GENERIC_WRITE, 0, 0, OPEN_EXISTING, 0, 0);
  if H = -1 then
    Result := True
  else
    CloseHandle(H);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Exe: String;
  I: Integer;
begin
  Result := '';
  Exe := ExpandConstant('{app}\Burrow.exe');
  for I := 1 to 40 do  // a copy that is still closing gets 20 seconds
  begin
    if not FileInUse(Exe) then
      Exit;
    Sleep(500);
  end;
  Result := 'Burrow is still open, maybe in another Windows account on this PC. Close it there (or sign that ' +
    'account out), then run the update again. Nothing was changed.';
end;
