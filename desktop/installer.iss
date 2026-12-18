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
; v0.78.1: an update run by hand goes over the copy you already have (for everyone, or for you only) without asking.
; v0.54.1 had set this to "no": then the question came back every time, its default "for all users" put a SECOND
; copy in Program Files next to a "for me only" one, and people had to delete Burrow before each update.
; Switching a "for me only" copy to everyone is Settings -> Storage -> Share Burrow with every Windows account.
; Inno only asks when there is no copy yet, or one of each (then [Code] below steers "for me only" to the shared one).
UsePreviousPrivileges=yes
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
; v1.0.2: tell Windows the icons changed, so the taskbar and Start menu show the new logo after an update
ChangesAssociations=yes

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
; v0.81.1: only when the folder is new. Setting it again on every update made Windows walk every engine and model
; file (over a minute on Ben's PC), and the update looked stuck.
Name: "{commonappdata}\Burrow"; Permissions: users-modify; Check: NewSharedDir('Burrow'); Flags: uninsneveruninstall
Name: "{commonappdata}\Burrow\engines"; Permissions: users-modify; Check: NewSharedDir('Burrow\engines'); Flags: uninsneveruninstall
Name: "{commonappdata}\Burrow\models"; Permissions: users-modify; Check: NewSharedDir('Burrow\models'); Flags: uninsneveruninstall

[INI]
Filename: "{app}\burrow-install.ini"; Section: "install"; Key: "shared"; String: "{commonappdata}\Burrow"; Check: IsAdminInstallMode; Flags: uninsdeletesection

[Files]
Source: "..\dist\Burrow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Burrow"; Filename: "{app}\Burrow.exe"
Name: "{group}\Reset Burrow PIN"; Filename: "{app}\Burrow.exe"; Parameters: "--reset-pin"
Name: "{autodesktop}\Burrow"; Filename: "{app}\Burrow.exe"; Tasks: desktopicon

[Run]
; v1.0.2: clear Windows' saved copy of the old icon (a pinned taskbar icon otherwise keeps the old logo)
Filename: "{sys}\ie4uinit.exe"; Parameters: "-show"; Flags: runhidden nowait skipifdoesntexist runasoriginaluser
Filename: "{app}\Burrow.exe"; Description: "Open Burrow now"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
function NewSharedDir(const Sub: String): Boolean;
begin
  Result := IsAdminInstallMode and not DirExists(ExpandConstant('{commonappdata}\') + Sub);
end;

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

// v0.78.1: Burrow is installed for everyone but this run is "for me only" (picked in the question, or an old
// update passing /CURRENTUSER): that made a second copy, and opening it just went back to the old shared one.
// Update the shared copy instead: Setup starts again for everyone (Windows asks to allow changes).
const
  UNINSTALL_KEY = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6B7E1A52-3C0B-4E7C-9C3E-8F1D2B5A9B11}_is1';

function SharedInstallDir(): String;
begin
  Result := '';
  if not RegQueryStringValue(HKLM64, UNINSTALL_KEY, 'InstallLocation', Result) then
    Result := '';
  if (Result <> '') and not FileExists(AddBackslash(Result) + 'Burrow.exe') then
    Result := '';
end;

function InitializeSetup(): Boolean;
var
  Dir, Params: String;
  Code: Integer;
begin
  Result := True;
  if IsAdminInstallMode then
    Exit;
  Dir := SharedInstallDir();
  if Dir = '' then
    Exit;
  Log('Burrow is already installed for everyone in ' + Dir + ': updating that copy instead of adding a second one');
  if not WizardSilent then
    if MsgBox('Burrow is already installed for everyone on this PC (' + Dir + ').' + #13#10#13#10 +
        'Click OK to update that copy (Windows asks to allow changes: click Yes). ' +
        'Installing a second copy "for me only" would leave two Burrows.', mbInformation, MB_OKCANCEL) <> IDOK then
    begin
      Result := False;
      Exit;
    end;
  Params := '/ALLUSERS';
  if WizardSilent then
    Params := Params + ' /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /NORESTARTAPPLICATIONS';
  if not ShellExec('runas', ExpandConstant('{srcexe}'), Params, '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code) then
    Log('could not start Setup for everyone: ' + SysErrorMessage(Code));
  Result := False;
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
