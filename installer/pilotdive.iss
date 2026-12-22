#define Version "0.1.1"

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
ChangesEnvironment=yes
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
  Choice: TInputOptionWizardPage;
  Claude, Other: TInputQueryWizardPage;
  Ready: Boolean;

function SetEnvironmentVariable(Name, Value: String): Boolean;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

function IsReady: Boolean;
begin
  Result := Ready;
end;

function Known(Name: String): Boolean;
var
  Value: String;
begin
  Result := RegQueryStringValue(HKCU, 'Environment', Name, Value) and (Value <> '');
end;

procedure Keep(Name, Value: String);
begin
  Value := Trim(Value);
  if Value = '' then
    Exit;
  RegWriteStringValue(HKCU, 'Environment', Name, Value);
  SetEnvironmentVariable(Name, Value);
end;

procedure InitializeWizard;
begin
  Choice := CreateInputOptionPage(wpLicense, 'Choose your AI', 'PilotDive needs an AI model to understand you.', 'You can change this later by running this setup again.', True, False);
  Choice.Add('Claude (recommended)');
  Choice.Add('Another service or a model on my PC, with an OpenAI-compatible API');
  Choice.Add('Keep my current settings, or set it up later');
  if Known('ANTHROPIC_API_KEY') or Known('PILOT_BASE_URL') then
    Choice.SelectedValueIndex := 2
  else
    Choice.SelectedValueIndex := 0;

  Claude := CreateInputQueryPage(Choice.ID, 'Claude', 'Paste your API key.', 'Create one at platform.claude.com. It is saved only in your Windows account on this PC.');
  Claude.Add('API key:', True);

  Other := CreateInputQueryPage(Claude.ID, 'Your AI service', 'The model must support tool calling.', 'Settings are saved only in your Windows account on this PC.');
  Other.Add('Address:', False);
  Other.Add('Model name:', False);
  Other.Add('API key (leave empty if it needs none):', True);
  Other.Values[0] := 'http://localhost:11434/v1';
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := ((PageID = Claude.ID) and (Choice.SelectedValueIndex <> 0)) or ((PageID = Other.ID) and (Choice.SelectedValueIndex <> 1));
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = Claude.ID) and (Trim(Claude.Values[0]) = '') then
    Result := False;
  if (CurPageID = Other.ID) and ((Trim(Other.Values[0]) = '') or (Trim(Other.Values[1]) = '')) then
    Result := False;
  if not Result then
    MsgBox('Please fill this in, or go back and choose to set it up later.', mbInformation, MB_OK);
end;

procedure SaveChoice;
begin
  if Choice.SelectedValueIndex = 0 then
  begin
    Keep('ANTHROPIC_API_KEY', Claude.Values[0]);
    Keep('PILOT_PROVIDER', 'claude');
  end
  else if Choice.SelectedValueIndex = 1 then
  begin
    Keep('PILOT_BASE_URL', Other.Values[0]);
    Keep('PILOT_OPEN_MODEL', Other.Values[1]);
    Keep('PILOT_API_KEY', Other.Values[2]);
    Keep('PILOT_PROVIDER', 'open');
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code, Show: Integer;
begin
  if CurStep <> ssPostInstall then
    Exit;
  SaveChoice;
  WizardForm.StatusLabel.Caption := 'Downloading what PilotDive needs. Progress is in the other window.';
  Show := SW_SHOW;
  if WizardSilent then
    Show := SW_HIDE;
  Ready := Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\installer\setup.ps1') + '"', ExpandConstant('{app}'), Show, ewWaitUntilTerminated, Code) and (Code = 0);
  if not Ready then
    SuppressibleMsgBox('PilotDive could not download everything it needs. Check your internet connection and run this setup again.', mbError, MB_OK, IDOK);
end;
