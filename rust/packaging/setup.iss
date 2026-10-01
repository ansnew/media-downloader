; Inno Setup script for the Rust Media Downloader build.
; Compile with: ISCC.exe rust\packaging\setup.iss
; The release binaries are produced by rust\packaging\build.ps1.

#define AppName "Media Downloader"
#define AppVersion "3.0.0"
#define AppPublisher "needyamin"
#define AppExe "md-app.exe"
#define SourceDir "..\..\target\release"

[Setup]
AppId={{A7B2C1E4-6D10-4F0A-9B33-111122223333}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputDir=..\..\dist
OutputBaseFilename=MediaDownloader_Setup
Compression=lzma
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
WizardStyle=modern

[Files]
Source: "{#SourceDir}\md-app.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\anika.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\ffmpeg.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\ffprobe.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\yt-dlp.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\tool_versions.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\..\app_flags.json"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch Media Downloader"; Flags: nowait postinstall skipifsilent
