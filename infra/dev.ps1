# Launches AEGIS 360 backend API and frontend dev server in separate windows.
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Error "Virtual environment not found at $VenvPython. See docs/setup.md."
}

Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$RepoRoot'; & '$VenvPython' -m uvicorn services.api.app.main:app --reload --host 127.0.0.1 --port 8000"
)

Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$RepoRoot\apps\web'; npm run dev"
)

Write-Host "Started API (http://127.0.0.1:8000) and Web UI (http://127.0.0.1:5173)."
