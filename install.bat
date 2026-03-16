@echo off
setlocal EnableDelayedExpansion
title Whisper Voice Input — Installer

echo.
echo  =============================================
echo   Whisper Voice Input  ^|  Windows Installer
echo  =============================================
echo.

:: ── Check Python ──────────────────────────────────────────────────────────────
python --version >nul 2>&1
if errorlevel 1 (
    echo  [ERROR] Python not found.
    echo  Please install Python 3.9+ from https://python.org
    echo  Make sure to tick "Add Python to PATH" during install.
    pause
    exit /b 1
)
for /f "tokens=2" %%v in ('python --version 2^>^&1') do set PYVER=%%v
echo  [OK] Python %PYVER% found.

:: ── Create venv ───────────────────────────────────────────────────────────────
set VENV=%~dp0venv
if not exist "%VENV%" (
    echo  Creating virtual environment…
    python -m venv "%VENV%"
)
echo  [OK] Virtual environment ready.

:: ── Install dependencies ──────────────────────────────────────────────────────
echo.
echo  Installing dependencies (this may take a few minutes on first run)…
echo  ^(Whisper model weights download on first launch, not here^)
echo.

"%VENV%\Scripts\pip" install --quiet --upgrade pip
"%VENV%\Scripts\pip" install --quiet ^
    openai-whisper ^
    sounddevice ^
    scipy ^
    numpy ^
    keyboard ^
    pyperclip ^
    pyautogui ^
    pystray ^
    Pillow

if errorlevel 1 (
    echo.
    echo  [ERROR] Dependency installation failed.
    echo  Try running this script as Administrator.
    pause
    exit /b 1
)
echo  [OK] All dependencies installed.

:: ── Create launcher script ────────────────────────────────────────────────────
set LAUNCHER=%~dp0launch.bat
(
    echo @echo off
    echo cd /d "%~dp0"
    echo "%VENV%\Scripts\pythonw.exe" "%~dp0voice_input.py"
) > "%LAUNCHER%"
echo  [OK] Launcher created.

:: ── Add to Windows startup ────────────────────────────────────────────────────
set STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
set SHORTCUT=%STARTUP%\WhisperVoiceInput.bat

:: Copy launcher to startup folder
copy /y "%LAUNCHER%" "%SHORTCUT%" >nul
echo  [OK] Added to Windows startup folder.

:: ── Done ──────────────────────────────────────────────────────────────────────
echo.
echo  =============================================
echo   Installation complete!
echo  =============================================
echo.
echo   How to use:
echo   -----------
echo   ^• The app will start automatically on every login
echo   ^• A mic icon appears in your system tray
echo   ^• Press RIGHT CTRL + ' to start recording, press again to stop
echo   ^• Text types itself into whatever window is focused
echo   ^• Right-click the tray icon to change settings or quit
echo.
echo   To change the hotkey or model, right-click the tray icon
echo   and choose "Edit config..." — then restart the app.
echo.
echo   Starting now…
echo.

start "" "%LAUNCHER%"

timeout /t 3 >nul
exit /b 0
