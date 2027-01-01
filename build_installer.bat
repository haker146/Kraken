@echo off
setlocal EnableExtensions

set "NSIS=C:\Program Files (x86)\NSIS\makensis.exe"
set "MODE=%~1"

:: Extract version from sff/core/strings.py
set "APP_VERSION="
for /f "tokens=3" %%v in ('findstr /B /C:"VERSION =" sff\core\strings.py') do set "APP_VERSION=%%~v"
if "%APP_VERSION%"=="" (
    echo Could not read VERSION from sff\core\strings.py
    if /i not "%CI%"=="true" pause
    exit /b 1
)
echo Version: %APP_VERSION%

:: Optional modes:
::   nsi      — compile NSIS installer only (skip UI and PyInstaller)
::   skip-ui  — skip React Web UI build (useful when CI already ran npm run build)
if /i "%MODE%"=="nsi" goto compile_nsi
if /i "%MODE%"=="skip-ui" goto build_pyinstaller

:: Build React Web UI
if exist "frontend\package.json" (
    echo [0/2] Building React Web UI...
    pushd frontend
    call npm.cmd run build
    if errorlevel 1 (
        echo Failed to build React Web UI!
        popd
        if /i not "%CI%"=="true" pause
        exit /b 1
    )
    popd
)

:build_pyinstaller
echo [1/2] Building PyInstaller distribution...
if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
) else (
    echo .venv not found — using current Python
)
python -m PyInstaller build_sff_gui.spec --noconfirm
if errorlevel 1 (
    echo PyInstaller build failed.
    if /i not "%CI%"=="true" pause
    exit /b 1
)

:compile_nsi
echo [2/2] Compiling NSIS installer...
if not exist "%NSIS%" (
    echo NSIS not found at "%NSIS%"
    echo Install NSIS from https://nsis.sourceforge.io/Download
    if /i not "%CI%"=="true" pause
    exit /b 1
)
"%NSIS%" /DVERSION=%APP_VERSION% installer.nsi
if errorlevel 1 (
    echo NSIS compile failed.
    if /i not "%CI%"=="true" pause
    exit /b 1
)

echo Done. Installer written to Kraken-%APP_VERSION%-Setup.exe
if /i not "%CI%"=="true" pause
