; Per-user installation. Keep the separate planner profile when uninstalling.
[Setup]
AppId=ca.nortivation.planner
AppName=Nortivation
AppVersion={#AppVersion}
AppPublisher=Nortivation contributors
AppPublisherURL=https://github.com/Daniel-Chen-The-Creator/Nortivation
VersionInfoVersion={#AppVersion}.0
DefaultDirName={localappdata}\Programs\Nortivation
DefaultGroupName=Nortivation
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SetupIconFile={#ProjectDir}\build\desktop\Nortivation.ico
UninstallDisplayIcon={app}\Nortivation.exe
OutputDir={#ProjectDir}\release
OutputBaseFilename=Nortivation-Windows-x64-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
UsePreviousAppDir=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "{#ProjectDir}\dist\Nortivation\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Nortivation"; Filename: "{app}\Nortivation.exe"
Name: "{userdesktop}\Nortivation"; Filename: "{app}\Nortivation.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Nortivation.exe"; Description: "Open Nortivation"; Flags: nowait postinstall skipifsilent
