@echo off
setlocal
cd /d "%~dp0"

set "PY="
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY if exist "%~dp0..\Kinopyx\.venv\Scripts\python.exe" set "PY=%~dp0..\Kinopyx\.venv\Scripts\python.exe"
if not defined PY set "PY=python"

echo Starting GhostEraser on http://127.0.0.1:8766
echo Using Python: %PY%
"%PY%" -m ghosteraser.server
if errorlevel 1 (
  echo.
  echo GhostEraser stopped with an error. Check that dependencies are installed (run install.ps1).
  pause
)
