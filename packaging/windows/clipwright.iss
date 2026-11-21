; Windows installer for the standalone build.
;   iscc /DAppVersion=1.0.0 /DDistDir=..\..\dist\clipwright packaging\windows\clipwright.iss
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef DistDir
  #define DistDir "..\..\dist\clipwright"
#endif

[Setup]
AppId={{6E3C2B4A-6D7B-4F7E-9C51-2C1E0A9F7C11}
AppName=Clipwright
AppVersion={#AppVersion}
AppPublisher=Dhia Mahdaoui
AppPublisherURL=https://github.com/dhia-eddine-mahdaoui/clipwright
DefaultDirName={localappdata}\Programs\Clipwright
DefaultGroupName=Clipwright
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputBaseFilename=Clipwright-{#AppVersion}-Windows-Setup
OutputDir=..\..\dist
SetupIconFile=..\..\src\clipwright\web\clipwright.ico
UninstallDisplayIcon={app}\clipwright.exe
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesEnvironment=yes
LicenseFile=..\..\LICENSE

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "addtopath"; Description: "Add the clipwright command to PATH"; GroupDescription: "Command line:"
Name: "connectai"; Description: "Connect Clipwright to my AI apps (Claude, Codex, Cursor, VS Code, Gemini CLI...)"; GroupDescription: "AI assistants (MCP):"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Clipwright"; Filename: "{app}\clipwright.exe"; Parameters: "ui"; WorkingDir: "{app}"; Comment: "Clipwright Studio"
Name: "{autodesktop}\Clipwright"; Filename: "{app}\clipwright.exe"; Parameters: "ui"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; Tasks: addtopath; Check: NeedsAddPath(ExpandConstant('{app}'))

[Run]
Filename: "{app}\clipwright.exe"; Parameters: "connect --quiet"; Flags: runhidden; Tasks: connectai; StatusMsg: "Connecting to your AI apps..."
Filename: "{app}\clipwright.exe"; Parameters: "ui"; Description: "Open Clipwright now"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\clipwright.exe"; Parameters: "connect --remove --quiet"; Flags: runhidden; RunOnceId: "DisconnectAI"

[Code]
function NeedsAddPath(Dir: string): Boolean;
var
  Paths: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Paths) then
  begin
    Result := True;
    exit;
  end;
  Result := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Paths) + ';') = 0;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Paths, Dir: string;
  P: Integer;
begin
  if CurUninstallStep <> usPostUninstall then exit;
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Paths) then exit;
  Dir := ExpandConstant('{app}');
  P := Pos(';' + Uppercase(Dir), Uppercase(Paths));
  if P > 0 then
  begin
    Delete(Paths, P, Length(Dir) + 1);
    RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Paths);
  end;
end;
