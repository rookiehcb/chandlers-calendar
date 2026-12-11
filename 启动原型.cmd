@echo off
setlocal
set "prototype_python=%LOCALAPPDATA%\DesktopCalendarPrototype\venv\Scripts\pythonw.exe"
if exist "%~dp0.venv\Scripts\pythonw.exe" set "prototype_python=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%prototype_python%" (
    echo Install the dependencies in requirements.txt in a .venv next to this file.
    pause
    exit /b 1
)
start "" "%prototype_python%" "%~dp0main.py"
