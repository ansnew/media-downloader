; Media Downloader — NSIS installer (per-user)
;
; Built by app/build_tools/pyinstaller_build.py, which passes:
;   /DAPP_VERSION=x.y.z       display version
;   /DAPP_VERSION_WIN=x.y.z.w resource version (4 parts)
;   /DAPP_SOURCE_DIR=<dist>   PyInstaller onedir output to install
;   /DOUT_FILE=<path>         where to write MediaDownloader_Setup.exe
;
; Silent mode: MediaDownloader_Setup.exe /S [/D=install dir]
; Replaces the previous Inno Setup installer; installs to the same
; per-user location so existing installs upgrade in place.

Unicode true
!include "MUI2.nsh"

!define APP_NAME "Media Downloader"
!define APP_PUBLISHER "ANSNEW TECH."
!define APP_URL "https://github.com/needyamin/media-downloader"
!define APP_EXE_NAME "Media-Downloader.exe"
!define APP_ANIKA_EXE "Anika.exe"
!define APP_RUN_KEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define APP_UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"
!define APP_COMPANY_KEY "Software\${APP_NAME}"
!define LEGACY_RUN_NAME "Video Downloader"
; Uninstall entry created by the previous Inno Setup installer.
!define INNO_UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\{EE7A0919-7BE4-4A6D-AB0A-DBD30A51C5B4}_is1"

!ifndef APP_VERSION
  !define APP_VERSION "4.2.3"
!endif
!ifndef APP_VERSION_WIN
  !define APP_VERSION_WIN "${APP_VERSION}.0"
!endif
!ifndef APP_SOURCE_DIR
  !define APP_SOURCE_DIR "..\..\..\..\release\windows\build\pyinstaller\output\media_download.dist"
!endif
!ifndef OUT_FILE
  !define OUT_FILE "..\..\..\..\release\windows\MediaDownloader_Setup.exe"
!endif
!ifndef APP_ICON
  !define APP_ICON "..\assets\needyamin.ico"
!endif

Name "${APP_NAME}"
OutFile "${OUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\${APP_NAME}"
InstallDirRegKey HKCU "${APP_COMPANY_KEY}" "InstallPath"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUnInstDetails show

!define MUI_ICON "${APP_ICON}"
!define MUI_UNICON "${APP_ICON}"
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_EXE_NAME}"
!define MUI_FINISHPAGE_RUN_TEXT "Launch ${APP_NAME}"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

VIProductVersion "${APP_VERSION_WIN}"
VIAddVersionKey "ProductName" "${APP_NAME}"
VIAddVersionKey "FileVersion" "${APP_VERSION_WIN}"
VIAddVersionKey "ProductVersion" "${APP_VERSION}"
VIAddVersionKey "CompanyName" "${APP_PUBLISHER}"
VIAddVersionKey "LegalCopyright" "MIT License"
VIAddVersionKey "FileDescription" "${APP_NAME} installer"

; ─── Sections ─────────────────────────────────────────────────────────

Section "${APP_NAME} (required)" SEC_CORE
  SectionIn RO
  SetOutPath "$INSTDIR"
  File /r "${APP_SOURCE_DIR}\*.*"
  File "${APP_ICON}"

  ; Remove leftovers from previous Inno Setup installs at this location.
  Delete "$INSTDIR\unins000.exe"
  Delete "$INSTDIR\unins000.dat"
  DeleteRegKey HKCU "${INNO_UNINSTALL_KEY}"

  WriteUninstaller "$INSTDIR\Uninstall ${APP_NAME}.exe"

  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortCut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE_NAME}"
  CreateShortCut "$SMPROGRAMS\${APP_NAME}\Anika.lnk" "$INSTDIR\${APP_ANIKA_EXE}"
  CreateShortCut "$SMPROGRAMS\${APP_NAME}\Uninstall ${APP_NAME}.lnk" "$INSTDIR\Uninstall ${APP_NAME}.exe"

  WriteRegStr HKCU "${APP_COMPANY_KEY}" "InstallPath" "$INSTDIR"
  WriteRegStr HKCU "${APP_COMPANY_KEY}" "Version" "${APP_VERSION}"

  WriteRegStr HKCU "${APP_UNINSTALL_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "${APP_UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${APP_UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\needyamin.ico"
  WriteRegStr HKCU "${APP_UNINSTALL_KEY}" "Publisher" "${APP_PUBLISHER}"
  WriteRegStr HKCU "${APP_UNINSTALL_KEY}" "URLInfoAbout" "${APP_URL}"
  WriteRegStr HKCU "${APP_UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${APP_UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall ${APP_NAME}.exe"'
  WriteRegStr HKCU "${APP_UNINSTALL_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall ${APP_NAME}.exe" /S'
  WriteRegDWORD HKCU "${APP_UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${APP_UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Section "Desktop icon" SEC_DESKTOP
  CreateShortCut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE_NAME}"
SectionEnd

; On by default: fresh installs start Media Downloader with Windows.
; The in-app Auto-start checkbox turns it off later if wanted.
Section "Start with Windows" SEC_AUTOSTART
  WriteRegStr HKCU "${APP_RUN_KEY}" "${APP_NAME}" '"$INSTDIR\${APP_EXE_NAME}" --autostart'
  DeleteRegValue HKCU "${APP_RUN_KEY}" "${LEGACY_RUN_NAME}"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run" "${APP_NAME}"
SectionEnd

; ─── Installer callbacks ──────────────────────────────────────────────

Function CloseRunningApps
  nsExec::Exec 'taskkill /IM "${APP_EXE_NAME}"'
  Pop $0
  nsExec::Exec 'taskkill /IM "${APP_ANIKA_EXE}"'
  Pop $0
  Sleep 600
  nsExec::Exec 'taskkill /F /IM "${APP_EXE_NAME}"'
  Pop $0
  nsExec::Exec 'taskkill /F /IM "${APP_ANIKA_EXE}"'
  Pop $0
  Sleep 300
FunctionEnd

Function .onInit
  Call CloseRunningApps
FunctionEnd

; (Auto-start ships enabled by default; the in-app File / Settings checkbox
;  or the uninstaller removes the Run entry when the user opts out.)

; ─── Uninstaller ──────────────────────────────────────────────────────

Function un.CloseRunningApps
  nsExec::Exec 'taskkill /IM "${APP_EXE_NAME}"'
  Pop $0
  nsExec::Exec 'taskkill /IM "${APP_ANIKA_EXE}"'
  Pop $0
  Sleep 600
  nsExec::Exec 'taskkill /F /IM "${APP_EXE_NAME}"'
  Pop $0
  nsExec::Exec 'taskkill /F /IM "${APP_ANIKA_EXE}"'
  Pop $0
  Sleep 300
FunctionEnd

Section Uninstall
  Call un.CloseRunningApps

  Delete "$DESKTOP\${APP_NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_NAME}"

  ; Same user-data cleanup the previous installer performed.
  RMDir /r "$LOCALAPPDATA\Media Downloader"
  RMDir /r "$PROFILE\.yamos_witch_mate"

  RMDir /r "$INSTDIR"

  ; Remove auto-start leftovers from older app versions.
  DeleteRegValue HKCU "${APP_RUN_KEY}" "${APP_NAME}"
  DeleteRegValue HKCU "${APP_RUN_KEY}" "${LEGACY_RUN_NAME}"
  DeleteRegKey HKCU "${APP_UNINSTALL_KEY}"
  DeleteRegKey HKCU "${APP_COMPANY_KEY}"
SectionEnd
