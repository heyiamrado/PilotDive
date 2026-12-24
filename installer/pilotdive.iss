#define Version "0.1.6"

[Setup]
AppId={{6E1B7C52-3B0E-4C2B-9C0B-7B1D5A2F9E44}
AppName=PilotDive
AppVersion={#Version}
AppPublisher=heyiamrado
AppPublisherURL=https://github.com/heyiamrado/PilotDive
DefaultDirName={localappdata}\Programs\PilotDive
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\LICENSE
SetupIconFile=..\assets\logo.ico
UninstallDisplayIcon={app}\assets\logo.ico
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
OutputDir=..\dist
OutputBaseFilename=PilotDive-Setup
ExtraDiskSpaceRequired=6000000000

[Files]
Source: "..\pilot\*"; DestDir: "{app}\pilot"; Excludes: "__pycache__"; Flags: recursesubdirs ignoreversion
Source: "..\pyproject.toml"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\uv.lock"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\assets\logo.ico"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "setup.ps1"; DestDir: "{app}\installer"; Flags: ignoreversion
Source: "uv.exe"; DestDir: "{app}\installer"; Flags: ignoreversion

[Tasks]
Name: desktop; Description: "Add a desktop shortcut"
Name: startup; Description: "Start PilotDive with Windows"; Flags: unchecked

[Icons]
Name: "{userprograms}\PilotDive"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m pilot"; WorkingDir: "{app}"; IconFilename: "{app}\assets\logo.ico"
Name: "{userdesktop}\PilotDive"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m pilot"; WorkingDir: "{app}"; IconFilename: "{app}\assets\logo.ico"; Tasks: desktop
Name: "{userstartup}\PilotDive"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m pilot"; WorkingDir: "{app}"; IconFilename: "{app}\assets\logo.ico"; Tasks: startup

[Run]
Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m pilot"; WorkingDir: "{app}"; Description: "Start PilotDive"; Flags: postinstall nowait skipifsilent; Check: IsReady

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
var
  Ready: Boolean;

function IsReady: Boolean;
begin
  Result := Ready;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code, Show: Integer;
begin
  if CurStep <> ssPostInstall then
    Exit;
  WizardForm.StatusLabel.Caption := 'Downloading what PilotDive needs. Progress is in the other window.';
  Show := SW_SHOW;
  if WizardSilent then
    Show := SW_HIDE;
  Ready := Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\installer\setup.ps1') + '"', ExpandConstant('{app}'), Show, ewWaitUntilTerminated, Code) and (Code = 0);
  if not Ready then
    SuppressibleMsgBox('PilotDive could not download everything it needs. Check your internet connection and run this setup again.', mbError, MB_OK, IDOK);
end;
