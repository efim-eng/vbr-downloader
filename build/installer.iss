; Inno Setup script for VBR Downloader (Windows installer)
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{12BE0E01-AE19-4DEF-9CC4-43715A119068}
AppName=VBR Downloader
AppVersion={#AppVersion}
AppPublisher=VBR
DefaultDirName={localappdata}\Programs\VBR Downloader
DefaultGroupName=VBR
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=VBR-Downloader-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\VBR Downloader.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Ярлык на рабочем столе"; Flags: checkedonce

[Files]
Source: "..\dist\VBR Downloader\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\VBR Downloader"; Filename: "{app}\VBR Downloader.exe"
Name: "{userdesktop}\VBR Downloader"; Filename: "{app}\VBR Downloader.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\VBR Downloader.exe"; Description: "Запустить VBR Downloader"; Flags: nowait postinstall skipifsilent
