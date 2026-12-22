# GhostEraser Windows installer
# Usage: powershell -ExecutionPolicy Bypass -File .\install.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "[+] Creating virtual environment in .venv..."
    python -m venv .venv
}

$py = ".\.venv\Scripts\python.exe"
Write-Host "[+] Upgrading pip..."
& $py -m pip install --upgrade pip

Write-Host "[+] Installing GhostEraser dependencies..."
& $py -m pip install -r requirements.txt

Write-Host "[+] Verifying AI models..."
& $py -m ghosteraser.setup_models

Write-Host ""
Write-Host "GhostEraser is ready. Run .\start.bat to launch on http://127.0.0.1:8766"
