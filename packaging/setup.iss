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
; After an update, start it the way it was: with its window, or only next to the clock
Filename: "{app}\TokenDrawer.exe"; Flags: nowait; Check: HadWindow
Filename: "{app}\TokenDrawer.exe"; Parameters: "--tray"; Flags: nowait; Check: WasInBackground
Filename: "{app}\TokenDrawer.exe"; Description: "Open TokenDrawer"; Flags: nowait postinstall skipifsilent; Check: WasNotRunning
; The history in %LOCALAPPDATA%\TokenDrawer stays after uninstalling

[Code]
const
  WM_CLOSE = $10;
  WM_QUERYENDSESSION = $11;
  SYNCHRONIZE = $100000;
  PROCESS_QUERY_LIMITED_INFORMATION = $1000;

var
  WasRunning, WasVisible: Boolean;

function OpenEvent(Access: DWORD; Inherit: BOOL; Name: String): THandle;
  external 'OpenEventW@kernel32.dll stdcall';
function OpenProcess(Access: DWORD; Inherit: BOOL; ProcessId: DWORD): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function QueryFullProcessImageName(Process: THandle; Flags: DWORD; Name: String; var Size: DWORD): BOOL;
  external 'QueryFullProcessImageNameW@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): BOOL;
  external 'CloseHandle@kernel32.dll stdcall';
function FindWindowEx(Parent, After: HWND; ClassName: Cardinal; Title: String): HWND;
  external 'FindWindowExW@user32.dll stdcall';
function GetWindowThreadProcessId(Window: HWND; var ProcessId: DWORD): DWORD;
  external 'GetWindowThreadProcessId@user32.dll stdcall';
function IsWindowVisible(Window: HWND): BOOL;
  external 'IsWindowVisible@user32.dll stdcall';

{ The program keeps this event for as long as it runs, see OnlyOne in background.py }
function Running: Boolean;
var
  Event: THandle;
begin
  Event := OpenEvent(SYNCHRONIZE, False, 'Local\TokenDrawer.Show');
  Result := Event <> 0;
  if Result then
    CloseHandle(Event);
end;

{ Another program can have a window with the same title }
function IsOurs(Window: HWND): Boolean;
var
  ProcessId, Size: DWORD;
  Process: THandle;
  Name: String;
begin
  Result := False;
  ProcessId := 0;
  GetWindowThreadProcessId(Window, ProcessId);
  Process := OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, ProcessId);
  if Process = 0 then
    Exit;
  Size := 1024;
  SetLength(Name, Size);
  if QueryFullProcessImageName(Process, 0, Name, Size) then
    Result := CompareText(ExtractFileName(Copy(Name, 1, Size)), 'TokenDrawer.exe') = 0;
  CloseHandle(Process);
end;

{ The main window, also when it is hidden }
function MainWindow: HWND;
begin
  Result := FindWindowEx(0, 0, 0, 'TokenDrawer');
  while (Result <> 0) and not IsOurs(Result) do
    Result := FindWindowEx(0, Result, 0, 'TokenDrawer');
end;

function Stopped(Seconds: Integer): Boolean;
var
  I: Integer;
begin
  for I := 1 to Seconds * 5 do
    if Running then
      Sleep(200);
  Result := not Running;
end;

{ Runs after Install is clicked, before any file is replaced }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Window: HWND;
  Code: Integer;
begin
  Result := '';
  if not Running then
    Exit;
  WasRunning := True;
  Window := MainWindow;
  if Window <> 0 then begin
    WasVisible := IsWindowVisible(Window);
    { Without the first message, closing can just hide the window }
    PostMessage(Window, WM_QUERYENDSESSION, 0, 1);
    PostMessage(Window, WM_CLOSE, 0, 0);
  end;
  if (Window = 0) or not Stopped(8) then begin
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im TokenDrawer.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Stopped(5);
  end;
  Sleep(500); { Windows lets go of the files just after the program ends }
end;

function HadWindow: Boolean;
begin
  Result := WasRunning and WasVisible;
end;

function WasInBackground: Boolean;
begin
  Result := WasRunning and not WasVisible;
end;

function WasNotRunning: Boolean;
begin
  Result := not WasRunning;
end;
