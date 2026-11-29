# One-time setup: Python environment, web dependencies and the demo database.
# Run from the repository root:  powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONUTF8 = '1'

if (-not (Test-Path '.venv')) {
    Write-Host 'Creating Python environment (.venv)...'
    py -3.12 -m venv .venv
}
$py = Join-Path $root '.venv\Scripts\python.exe'
& $py -m pip install --upgrade pip
& $py -m pip install torch --index-url https://download.pytorch.org/whl/cpu
& $py -m pip install -r services/api/requirements.txt

Write-Host 'Installing web dependencies...'
npm install --no-audit --no-fund

Write-Host 'Seeding the demo database (downloads the e5 embedding model on first run)...'
& $py ml/seed_db.py
Write-Host 'Done. Start the app with: powershell -ExecutionPolicy Bypass -File scripts/dev.ps1'
