; Inno Setup 6; kompilować po PyInstaller. Nie zawiera danych, nie usuwa danych.
#define MyAppName "RK KANCELARIA"
#define MyAppVersion "0.5.0-rc-next1"
[Setup]
AppId=RK.Kancelaria.Installed
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\RK KANCELARIA
DefaultGroupName=RK KANCELARIA
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=RK_KANCELARIA_RC_NEXT1_SETUP
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\RK KANCELARIA.exe
[Languages]
Name: "polish"; MessagesFile: "compiler:Languages\Polish.isl"
[Files]
Source: "..\dist\RK KANCELARIA PORTABLE\*"; DestDir: "{app}"; Excludes: "portable.flag,Data,Data\*,Dane,Dane\*,*.sqlite3,*.sqlite3-wal,*.sqlite3-shm"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\RK KANCELARIA"; Filename: "{app}\RK KANCELARIA.exe"
Name: "{autodesktop}\RK KANCELARIA"; Filename: "{app}\RK KANCELARIA.exe"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Utwórz skrót na pulpicie"; Flags: unchecked
[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if FileExists(ExpandConstant('{app}\portable.flag')) or DirExists(ExpandConstant('{app}\Data')) or FileExists(ExpandConstant('{app}\sprawnik.sqlite3')) then
    Result := 'Wskazany folder zawiera tryb portable lub dane. Wybierz inny katalog instalacji.';
end;
