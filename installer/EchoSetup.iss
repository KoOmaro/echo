; Echo Windows Installer (Inno Setup 6)
; Per-user install (no administrator rights required), Start Menu & Desktop shortcuts,
; clean uninstaller, and First-Run Setup Wizard (DPAPI API keys + Echo Vision 1 & Kokoro download).

#define MyAppName "Echo"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Echo"
#define MyAppExeName "Echo.exe"

[Setup]
AppId={{8D6B2A1E-5B17-4C9C-9D5E-EC4010002026}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..
OutputBaseFilename=EchoSetup
SetupIconFile=stage\bridge\echo.ico
UninstallDisplayIcon={app}\app\{#MyAppExeName}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
LicenseFile=stage\LICENSE
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "stage\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\app\{#MyAppExeName}"; IconFilename: "{app}\bridge\echo.ico"
Name: "{group}\Echo Setup (API Keys & Models)"; Filename: "{app}\brain\python\pythonw.exe"; Parameters: """{app}\installer\echo_setup_wizard.py"""; WorkingDir: "{app}"; IconFilename: "{app}\bridge\echo.ico"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\app\{#MyAppExeName}"; IconFilename: "{app}\bridge\echo.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\brain\python\pythonw.exe"; Parameters: """{app}\installer\echo_setup_wizard.py"""; WorkingDir: "{app}"; Description: "Run Echo First-Run Setup (API keys & local models)"; Flags: nowait postinstall skipifsilent
Filename: "{app}\app\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent unchecked
