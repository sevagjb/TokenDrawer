; Inno Setup. Installs for the current user, without administrator rights.
; Build: ISCC /DVersion=1.2.3 packaging\setup.iss, after PyInstaller has filled dist\TokenDrawer
[Setup]
AppId={{7B0B6B4E-3C0E-4B7B-9C55-2F6E1D7A4C31}
AppName=TokenDrawer
AppVersion={#Version}
AppPublisher=Sevag
DefaultDirName={localappdata}\Programs\TokenDrawer
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.22000
OutputDir=..\dist
OutputBaseFilename=TokenDrawer-Setup
SetupIconFile=..\tokendrawer\web\app.ico
UninstallDisplayIcon={app}\TokenDrawer.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: desktop; Description: "Desktop shortcut"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\TokenDrawer\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\TokenDrawer"; Filename: "{app}\TokenDrawer.exe"
Name: "{userdesktop}\TokenDrawer"; Filename: "{app}\TokenDrawer.exe"; Tasks: desktop

[Registry]
; The app itself adds this when "Start with Windows" is turned on
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "TokenDrawer"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\TokenDrawer.exe"; Description: "Open TokenDrawer"; Flags: nowait postinstall skipifsilent
; The history in %LOCALAPPDATA%\TokenDrawer stays after uninstalling
