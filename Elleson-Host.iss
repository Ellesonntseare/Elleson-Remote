; Inno Setup source for the permanent, user-consented host installation.
#define MyAppName "Elleson Remote"
#define MyAppVersion "0.4.2"
#define MyExeName "Elleson-Host.exe"
[Setup]
AppId={{4C0B806E-6A7C-4FBE-B832-4E6785FD0A22}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Elleson Remote
DefaultDirName={localappdata}\Programs\Elleson Remote
DefaultGroupName=Elleson Remote
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=Elleson-Host-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Elleson Remote
ArchitecturesAllowed=x64compatible
[Tasks]
Name: "autostart"; Description: "Keep Elleson Remote running when I sign in to Windows (can be disabled from the tray)"
[Files]
Source: "dist\Elleson-Host.exe"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\Elleson Remote"; Filename: "{app}\Elleson-Host.exe"
[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Elleson Remote"; ValueData: """{app}\Elleson-Host.exe"""; Tasks: autostart; Flags: uninsdeletevalue
[Run]
Filename: "{app}\Elleson-Host.exe"; Description: "Start Elleson Remote"; Flags: nowait postinstall skipifsilent
