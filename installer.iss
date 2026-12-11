#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

#ifdef TestBuild
  #define AppName "Chandler's Calendar (Setup Test)"
  #define AppExe "ChandlersCalendarSetupTest"
  #define AppId "ChandlersCalendar.Desktop.SetupTest"
#else
  #define AppName "Chandler's Calendar"
  #define AppExe "ChandlersCalendar"
  #define AppId "ChandlersCalendar.Desktop"
#endif

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
VersionInfoVersion={#AppVersion}.0
DefaultDirName={localappdata}\Programs\{#AppExe}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.22000
DisableProgramGroupPage=yes
OutputBaseFilename={#AppExe}-Setup-{#AppVersion}-x64
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\{#AppExe}.exe
AppMutex=Local\{#AppExe}.Running
RestartApplications=no

[Languages]
Name: "zh"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "autostart"; Description: "{cm:AutoStartProgram,{#AppName}}"; GroupDescription: "{cm:AutoStartProgramGroupDescription}"; Check: IsFreshInstall

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\{#AppName}"; Filename: "{app}\{#AppExe}.exe"; WorkingDir: "{app}"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppExe}"; ValueData: """{app}\{#AppExe}.exe"" --startup"; Tasks: autostart; Check: IsFreshInstall

[Run]
Filename: "{app}\{#AppExe}.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: postinstall nowait skipifsilent

[Code]
var
  FreshInstall: Boolean;

function InitializeSetup(): Boolean;
begin
  FreshInstall := not RegKeyExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#AppId}_is1');
  Result := True;
end;

function IsFreshInstall(): Boolean;
begin
  Result := FreshInstall;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Command: String;
begin
  if Step = usPostUninstall then
    if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', '{#AppExe}', Command) then
      if CompareText(Command, ExpandConstant('"{app}\{#AppExe}.exe" --startup')) = 0 then
        RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', '{#AppExe}');
end;
