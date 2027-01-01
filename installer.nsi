; Kraken Windows Installer
; NSIS MUI2 script — 64-bit, Unicode, user-level, LZMA compression

Unicode true

!define APPNAME    "Kraken"
!define COMPANY    "haker146"
!ifndef VERSION
  !define VERSION  "1.0.0"
!endif
!define EXENAME    "Kraken_GUI.exe"
!define PUBLISHER  "haker146"
!define APPURL     "https://github.com/haker146/Kraken"

Name "${APPNAME}"
OutFile "Kraken-${VERSION}-Setup.exe"

InstallDir "$LOCALAPPDATA\${APPNAME}"
InstallDirRegKey HKCU "Software\${COMPANY}\${APPNAME}" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
BrandingText "${APPNAME} ${VERSION}"

; ============================================================
; MUI2
; ============================================================
!include "MUI2.nsh"
!include "x64.nsh"
!include "Sections.nsh"
!include "LogicLib.nsh"
!include "WinMessages.nsh"

!ifndef BST_UNCHECKED
  !define BST_UNCHECKED 0
!endif
!ifndef BST_CHECKED
  !define BST_CHECKED 1
!endif

!define MUI_ABORTWARNING
!define MUI_ICON    "kraken.ico"
!define MUI_UNICON  "kraken.ico"

; Deep Obsidian branded wizard bitmaps
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_RIGHT
!define MUI_HEADERIMAGE_BITMAP         "installer_header.bmp"
!define MUI_HEADERIMAGE_UNBITMAP       "installer_header.bmp"
!define MUI_HEADERIMAGE_BITMAP_NOSTRETCH
!define MUI_WELCOMEFINISHPAGE_BITMAP   "installer_sidebar.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "installer_sidebar.bmp"
!define MUI_HEADER_TRANSPARENT_TEXT

!define MUI_WELCOMEPAGE_TITLE     "Install ${APPNAME} ${VERSION}"
!define MUI_WELCOMEPAGE_TEXT      "This will install ${APPNAME} ${VERSION} on your computer.$\r$\n$\r$\nClick Next to continue."

!define MUI_FINISHPAGE_RUN        "$INSTDIR\${EXENAME}"
!define MUI_FINISHPAGE_RUN_TEXT   "Launch ${APPNAME}"
!define MUI_FINISHPAGE_LINK       "Visit GitHub"
!define MUI_FINISHPAGE_LINK_LOCATION "${APPURL}"

; Installer pages
!insertmacro MUI_PAGE_WELCOME
!define MUI_PAGE_CUSTOMFUNCTION_SHOW DirectoryPageShow
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE DirectoryPageLeave
!insertmacro MUI_PAGE_DIRECTORY
!define MUI_PAGE_CUSTOMFUNCTION_SHOW KrakenHeaderColors
!insertmacro MUI_PAGE_COMPONENTS
!define MUI_PAGE_CUSTOMFUNCTION_SHOW KrakenHeaderColors
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

; Uninstaller pages
!define MUI_PAGE_CUSTOMFUNCTION_SHOW un.KrakenHeaderColors
!insertmacro MUI_UNPAGE_CONFIRM
!define MUI_PAGE_CUSTOMFUNCTION_SHOW un.KrakenHeaderColors
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Polish"

; Localized strings for Windows Defender exclusion option
LangString DEFENDER_EXCL_LABEL ${LANG_ENGLISH} "Add this folder to Windows Defender scan exclusions"
LangString DEFENDER_EXCL_LABEL ${LANG_POLISH}  "Dodaj ten folder do wykluczeń skanowania (Windows Defender)"
LangString DEFENDER_EXCL_ADDING ${LANG_ENGLISH} "Adding installation folder to Windows Defender exclusions (may request administrator approval)..."
LangString DEFENDER_EXCL_ADDING ${LANG_POLISH}  "Dodawanie folderu instalacyjnego do wykluczeń Windows Defender (może wymagać zgody administratora)..."
LangString DEFENDER_EXCL_FAILED ${LANG_ENGLISH} "Windows Defender exclusion was cancelled or could not be added. Continuing installation."
LangString DEFENDER_EXCL_FAILED ${LANG_POLISH}  "Wykluczenie Windows Defender zostało anulowane lub nie mogło zostać dodane. Kontynuowanie instalacji."
LangString DEFENDER_EXCL_REMOVE_PROMPT ${LANG_ENGLISH} "Remove Windows Defender scan exclusion for the Kraken folder?"
LangString DEFENDER_EXCL_REMOVE_PROMPT ${LANG_POLISH}  "Usunąć wykluczenie skanowania Windows Defender dla folderu Kraken?"

; State for the Directory page exclusion checkbox
Var hDefenderChk
Var AddDefenderExclusion
Var DefenderExclusionAdded

; Escapes single quotes for a PowerShell single-quoted literal (' -> '')
!macro DEF_ESCAPE_PS_SINGLE_QUOTE UN
Function ${UN}EscapePsSingleQuote
    Exch $0 ; input string
    Push $1 ; output string
    Push $2 ; current index
    Push $3 ; current char
    Push $4 ; input length

    StrCpy $1 ""
    StrLen $4 $0
    StrCpy $2 0

    ${While} $2 < $4
        StrCpy $3 $0 1 $2
        ${If} $3 == "'"
            StrCpy $1 "$1''"
        ${Else}
            StrCpy $1 "$1$3"
        ${EndIf}
        IntOp $2 $2 + 1
    ${EndWhile}

    Pop $4
    Pop $3
    Pop $2
    StrCpy $0 $1
    Pop $1
    Exch $0
FunctionEnd
!macroend
!insertmacro DEF_ESCAPE_PS_SINGLE_QUOTE ""
!insertmacro DEF_ESCAPE_PS_SINGLE_QUOTE "un."

; Directory page: add opt-in checkbox below the Destination Folder groupbox
Function DirectoryPageShow
    Call KrakenHeaderColors

    StrCpy $0 $mui.DirectoryPage
    ${If} $0 == 0
        Return
    ${EndIf}

    ; Avoid creating a duplicate checkbox if the page HWND is reused
    ${If} $hDefenderChk != 0
        System::Call 'user32::IsWindow(p $hDefenderChk) i.r1'
        ${If} $1 != 0
            SendMessage $hDefenderChk ${BM_SETCHECK} $AddDefenderExclusion 0
            Return
        ${EndIf}
    ${EndIf}

    ; Measure Destination Folder groupbox (1020) and Space Required label (1023)
    ; in inner-dialog client pixels so placement adapts cleanly to DPI and language.
    GetDlgItem $1 $0 1020
    ${If} $1 == 0
        Return
    ${EndIf}

    System::Call '*(i, i, i, i)p.r2'
    System::Call 'user32::GetWindowRect(p $1, p $2)'
    System::Call 'user32::MapWindowPoints(p 0, p $0, p $2, i 2)'
    System::Call '*$2(i.r3, i, i.r5, i.r6)' ; $3=left, $5=right, $6=bottom

    IntOp $4 $6 + 6       ; y = groupbox bottom + 6px
    IntOp $7 $5 - $3      ; width = groupbox width
    StrCpy $9 24          ; default height = 24px

    GetDlgItem $1 $0 1023
    ${If} $1 != 0
        System::Call 'user32::GetWindowRect(p $1, p $2)'
        System::Call 'user32::MapWindowPoints(p 0, p $0, p $2, i 2)'
        System::Call '*$2(i, i.r8, i, i)' ; $8=top of Space Required label
        IntOp $9 $8 - $4
        IntOp $9 $9 - 4   ; leave 4px gap above Space Required
        ${If} $9 > 34
            StrCpy $9 34
        ${ElseIf} $9 < 20
            StrCpy $9 20
        ${EndIf}
    ${EndIf}

    System::Free $2

    ; WS_CHILD (0x40000000) | WS_VISIBLE (0x10000000) | WS_TABSTOP (0x00010000)
    ; | BS_MULTILINE (0x00002000) | BS_AUTOCHECKBOX (0x00000003) = 0x50012003
    System::Call 'user32::CreateWindowExW(i 0, w "BUTTON", w "$(DEFENDER_EXCL_LABEL)", i 0x50012003, i $3, i $4, i $7, i $9, p $0, p 0, p 0, p 0) p.s'
    Pop $hDefenderChk

    ${If} $hDefenderChk != 0
        ; Match dialog font from Space Required (1023), falling back to groupbox (1020)
        GetDlgItem $1 $0 1023
        ${If} $1 == 0
            GetDlgItem $1 $0 1020
        ${EndIf}
        ${If} $1 != 0
            SendMessage $1 ${WM_GETFONT} 0 0 $1
            ${If} $1 != 0
                SendMessage $hDefenderChk ${WM_SETFONT} $1 1
            ${EndIf}
        ${EndIf}
        SendMessage $hDefenderChk ${BM_SETCHECK} $AddDefenderExclusion 0
    ${EndIf}
FunctionEnd

Function DirectoryPageLeave
    ${If} $hDefenderChk != 0
        System::Call 'user32::IsWindow(p $hDefenderChk) i.r1'
        ${If} $1 != 0
            SendMessage $hDefenderChk ${BM_GETCHECK} 0 0 $AddDefenderExclusion
        ${EndIf}
    ${EndIf}
FunctionEnd

; Deep Obsidian header styling (NSIS SetCtlColors uses BGR: #0D1118=0x18110D, #F1F5F9=0xF9F5F1, #94A3B8=0xB8A394)
Function KrakenHeaderColors
    GetDlgItem $0 $HWNDPARENT 1034
    ${If} $0 != 0
        SetCtlColors $0 0xF9F5F1 0x18110D
    ${EndIf}
    GetDlgItem $0 $HWNDPARENT 1037
    ${If} $0 != 0
        SetCtlColors $0 0xF9F5F1 transparent
    ${EndIf}
    GetDlgItem $0 $HWNDPARENT 1038
    ${If} $0 != 0
        SetCtlColors $0 0xB8A394 transparent
    ${EndIf}
FunctionEnd

Function un.KrakenHeaderColors
    GetDlgItem $0 $HWNDPARENT 1034
    ${If} $0 != 0
        SetCtlColors $0 0xF9F5F1 0x18110D
    ${EndIf}
    GetDlgItem $0 $HWNDPARENT 1037
    ${If} $0 != 0
        SetCtlColors $0 0xF9F5F1 transparent
    ${EndIf}
    GetDlgItem $0 $HWNDPARENT 1038
    ${If} $0 != 0
        SetCtlColors $0 0xB8A394 transparent
    ${EndIf}
FunctionEnd

; ============================================================
; .onInit — require 64-bit Windows
; ============================================================
Function .onInit
    ${Unless} ${RunningX64}
        MessageBox MB_OK|MB_ICONSTOP "This installer requires a 64-bit version of Windows."
        Abort
    ${EndUnless}
    StrCpy $hDefenderChk 0
    StrCpy $AddDefenderExclusion ${BST_UNCHECKED}
    StrCpy $DefenderExclusionAdded 0
FunctionEnd

; ============================================================
; Main install section
; ============================================================
Section "Kraken (required)" SEC_MAIN
    SectionIn RO

    SetOutPath "$INSTDIR"

    ; During silent in-place self-updates (/S), make sure the app process is closed before overwriting files
    ${If} ${Silent}
        nsExec::ExecToLog 'taskkill /F /IM "${EXENAME}" /T'
        Pop $0
    ${EndIf}

    ; Add Windows Defender exclusion before extracting files if user opted in
    ${If} $AddDefenderExclusion == ${BST_CHECKED}
        DetailPrint "$(DEFENDER_EXCL_ADDING)"
        Push $INSTDIR
        Call EscapePsSingleQuote
        Pop $1
        ClearErrors
        ExecShellWait "runas" "powershell.exe" "-NoProfile -Command $\"Add-MpPreference -ExclusionPath '$1'$\""
        ${If} ${Errors}
            DetailPrint "$(DEFENDER_EXCL_FAILED)"
        ${Else}
            StrCpy $DefenderExclusionAdded 1
        ${EndIf}
    ${EndIf}

    File /r "dist\Kraken_GUI\*"

    ; Bundle the icon at root so shortcuts and ARP show it
    File /oname=Kraken.ico "kraken.ico"
    File /oname=kraken.png "kraken.png"

    WriteUninstaller "$INSTDIR\Uninstall.exe"

    ; Compute installed size in KB for Add/Remove Programs
    SectionGetSize ${SEC_MAIN} $0

    ; Add/Remove Programs (64-bit registry hive)
    SetRegView 64
    WriteRegStr   HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "DisplayName"          "${APPNAME}"
    WriteRegStr   HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "DisplayVersion"       "${VERSION}"
    WriteRegStr   HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "Publisher"            "${PUBLISHER}"
    WriteRegStr   HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "DisplayIcon"          "$INSTDIR\Kraken.ico"
    WriteRegStr   HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "InstallLocation"      "$INSTDIR"
    WriteRegStr   HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "URLInfoAbout"         "${APPURL}"
    WriteRegStr   HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "UninstallString"      '"$INSTDIR\Uninstall.exe"'
    WriteRegStr   HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "NoModify"             1
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "NoRepair"             1
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}" "EstimatedSize"        $0
    WriteRegStr   HKCU "Software\${COMPANY}\${APPNAME}" "InstallDir" "$INSTDIR"
    ${If} $DefenderExclusionAdded == 1
        WriteRegStr HKCU "Software\${COMPANY}\${APPNAME}" "DefenderExclusionPath" "$INSTDIR"
    ${EndIf}
SectionEnd

; ============================================================
; Optional: .NET 9 Runtime
; ============================================================
Section ".NET 9 Runtime (required for downloads)" SEC_DOTNET
    FindFirst $0 $1 "$PROGRAMFILES64\dotnet\shared\Microsoft.NETCore.App\9.*"
    FindClose $0
    ${If} $1 != ""
        DetailPrint ".NET 9 Runtime is already installed (system-wide) - skipping."
        Goto dotnet_done
    ${EndIf}

    FindFirst $0 $1 "$LOCALAPPDATA\Microsoft\dotnet\shared\Microsoft.NETCore.App\9.*"
    FindClose $0
    ${If} $1 != ""
        DetailPrint ".NET 9 Runtime is already installed (per-user) - skipping."
        Goto dotnet_done
    ${EndIf}

    DetailPrint "Downloading .NET 9 Runtime (x64)..."
    ClearErrors
    nsExec::ExecToLog 'powershell.exe -NoProfile -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri ''https://aka.ms/dotnet/9.0/dotnet-runtime-win-x64.exe'' -OutFile ''$TEMP\dotnet9-installer.exe'' -UseBasicParsing"'
    Pop $0
    ${If} $0 != 0
    ${OrIfNot} ${FileExists} "$TEMP\dotnet9-installer.exe"
        DetailPrint "Could not download .NET 9 Runtime (exit code $0). Kraken will offer to install it on first launch."
        Delete "$TEMP\dotnet9-installer.exe"
        Goto dotnet_done
    ${EndIf}

    DetailPrint "Launching .NET 9 Runtime installer (may request administrator approval)..."
    ExecShellWait "runas" "$TEMP\dotnet9-installer.exe" "/install /quiet /norestart"
    ${If} ${Errors}
        DetailPrint ".NET 9 Runtime installation was cancelled or failed. Kraken will offer to install it on first launch."
    ${EndIf}
    Delete "$TEMP\dotnet9-installer.exe"
dotnet_done:
SectionEnd

; ============================================================
; Optional: Visual C++ 2022 Redistributable
; ============================================================
Section "Visual C++ 2022 Redistributable" SEC_VCREDIST
    ; x64
    SetRegView 64
    ReadRegDWORD $0 HKLM "SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64" "Installed"
    ${If} $0 == 1
        DetailPrint "VC++ 2022 x64 already installed - skipping."
    ${Else}
        DetailPrint "Downloading Visual C++ 2022 Redistributable (x64)..."
        ClearErrors
        nsExec::ExecToLog 'powershell.exe -NoProfile -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri ''https://aka.ms/vs/17/release/vc_redist.x64.exe'' -OutFile ''$TEMP\vcredist_x64.exe'' -UseBasicParsing"'
        Pop $0
        ${If} $0 != 0
        ${OrIfNot} ${FileExists} "$TEMP\vcredist_x64.exe"
            DetailPrint "Could not download VC++ 2022 x64 (exit code $0). Skipping."
        ${Else}
            DetailPrint "Launching VC++ 2022 x64 installer (may request administrator approval)..."
            ExecShellWait "runas" "$TEMP\vcredist_x64.exe" "/install /quiet /norestart"
            ${If} ${Errors}
                DetailPrint "VC++ 2022 x64 installation was cancelled or failed. Skipping."
            ${EndIf}
        ${EndIf}
        Delete "$TEMP\vcredist_x64.exe"
    ${EndIf}

    ; x86
    SetRegView 32
    ReadRegDWORD $1 HKLM "SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x86" "Installed"
    ${If} $1 == 1
        DetailPrint "VC++ 2022 x86 already installed - skipping."
    ${Else}
        DetailPrint "Downloading Visual C++ 2022 Redistributable (x86)..."
        ClearErrors
        nsExec::ExecToLog 'powershell.exe -NoProfile -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri ''https://aka.ms/vs/17/release/vc_redist.x86.exe'' -OutFile ''$TEMP\vcredist_x86.exe'' -UseBasicParsing"'
        Pop $0
        ${If} $0 != 0
        ${OrIfNot} ${FileExists} "$TEMP\vcredist_x86.exe"
            DetailPrint "Could not download VC++ 2022 x86 (exit code $0). Skipping."
        ${Else}
            DetailPrint "Launching VC++ 2022 x86 installer (may request administrator approval)..."
            ExecShellWait "runas" "$TEMP\vcredist_x86.exe" "/install /quiet /norestart"
            ${If} ${Errors}
                DetailPrint "VC++ 2022 x86 installation was cancelled or failed. Skipping."
            ${EndIf}
        ${EndIf}
        Delete "$TEMP\vcredist_x86.exe"
    ${EndIf}
    SetRegView 64
SectionEnd

; ============================================================
; Optional: Desktop shortcut
; ============================================================
Section "Desktop Shortcut" SEC_DESKTOP
    CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\${EXENAME}" "" "$INSTDIR\Kraken.ico"
SectionEnd

; ============================================================
; Optional: Start Menu shortcut
; ============================================================
Section "Start Menu Shortcut" SEC_STARTMENU
    CreateDirectory "$SMPROGRAMS\${APPNAME}"
    CreateShortcut  "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk"  "$INSTDIR\${EXENAME}" "" "$INSTDIR\Kraken.ico"
    CreateShortcut  "$SMPROGRAMS\${APPNAME}\Uninstall.lnk"   "$INSTDIR\Uninstall.exe"
SectionEnd

; ============================================================
; Section descriptions shown in the Components page
; ============================================================
!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
    !insertmacro MUI_DESCRIPTION_TEXT ${SEC_MAIN}      "Core application files. Required."
    !insertmacro MUI_DESCRIPTION_TEXT ${SEC_DOTNET}    "Required for the DepotDownloaderMod download tool. Skipped automatically if .NET 9 is already installed."
    !insertmacro MUI_DESCRIPTION_TEXT ${SEC_VCREDIST}  "Visual C++ runtime libraries used by Kraken and bundled tools. Skipped automatically if already present."
    !insertmacro MUI_DESCRIPTION_TEXT ${SEC_DESKTOP}   "Add a shortcut on your Desktop."
    !insertmacro MUI_DESCRIPTION_TEXT ${SEC_STARTMENU} "Add a shortcut in the Start Menu."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

; ============================================================
; Uninstaller helpers
; ============================================================
Function un.PromptRemoveLumaCore
    Exch $0 ; Steam folder path
    ${IfNot} ${FileExists} "$0\steam.exe"
        Pop $0
        Return
    ${EndIf}

    MessageBox MB_YESNO "Remove LumaCore files from Steam folder ($0)?$\nThis will delete:$\n  - LumaCore.dll$\n  - LumaCorePayload.dll$\n  - dwmapi.dll$\n  - xinput1_4.dll$\n  - version.dll$\n  - bin\lcoverlay.dll$\n$\nSelect Yes to clean these files." IDNO skip_clean
    Delete "$0\LumaCore.dll"
    Delete "$0\LumaCorePayload.dll"
    Delete "$0\dwmapi.dll"
    Delete "$0\xinput1_4.dll"
    Delete "$0\version.dll"
    Delete "$0\bin\lcoverlay.dll"
    RMDir "$0\bin"
skip_clean:
    Pop $0
FunctionEnd

Function un.PromptRemoveDefenderExclusion
    Exch $0 ; excluded folder path
    Push $1
    MessageBox MB_YESNO "$(DEFENDER_EXCL_REMOVE_PROMPT)$\n($0)" IDNO skip_excl_clean
    Push $0
    Call un.EscapePsSingleQuote
    Pop $1
    ClearErrors
    ExecShellWait "runas" "powershell.exe" "-NoProfile -Command $\"Remove-MpPreference -ExclusionPath '$1'$\""
skip_excl_clean:
    Pop $1
    Pop $0
FunctionEnd

; ============================================================
; Uninstaller
; ============================================================
Section "Uninstall"
    ; Terminate the app before deleting files
    nsExec::ExecToLog 'taskkill /F /IM "${EXENAME}" /T'
    Pop $0

    ; Remove files
    RMDir /r "$INSTDIR"

    ; Remove shortcuts
    Delete "$DESKTOP\${APPNAME}.lnk"
    Delete "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk"
    Delete "$SMPROGRAMS\${APPNAME}\Uninstall.lnk"
    RMDir  "$SMPROGRAMS\${APPNAME}"

    ; Remove registry keys (64-bit registry hive)
    SetRegView 64
    ReadRegStr $R0 HKCU "Software\${COMPANY}\${APPNAME}" "DefenderExclusionPath"
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}"
    DeleteRegKey HKCU "Software\${COMPANY}\${APPNAME}"

    ; Offer to remove the Windows Defender exclusion if the installer added one
    ${If} $R0 != ""
        Push $R0
        Call un.PromptRemoveDefenderExclusion
    ${EndIf}

    ; Prompt to clean LumaCore DLLs from Steam folder
    ReadRegStr $0 HKLM "SOFTWARE\WOW6432Node\Valve\Steam" "InstallPath"
    ${If} $0 == ""
        ReadRegStr $0 HKCU "Software\Valve\Steam" "SteamPath"
    ${EndIf}
    ${If} $0 == ""
    ${OrIfNot} ${FileExists} "$0\steam.exe"
        ${If} ${FileExists} "$PROGRAMFILES64\Steam\steam.exe"
            StrCpy $0 "$PROGRAMFILES64\Steam"
        ${ElseIf} ${FileExists} "$PROGRAMFILES\Steam\steam.exe"
            StrCpy $0 "$PROGRAMFILES\Steam"
        ${Else}
            StrCpy $0 ""
        ${EndIf}
    ${EndIf}

    ${If} $0 != ""
        Push $0
        Call un.PromptRemoveLumaCore
    ${EndIf}
SectionEnd
