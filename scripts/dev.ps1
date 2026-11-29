# Start the API (http://127.0.0.1:8000) and the web app (http://127.0.0.1:5173) together. Ctrl+C stops both.
# Run from the repository root:  powershell -ExecutionPolicy Bypass -File scripts/dev.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONUTF8 = '1'
$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw 'Run scripts/setup.ps1 first.' }

$api = Start-Process -FilePath $py -NoNewWindow -PassThru -ArgumentList @(
    '-m', 'uvicorn', 'app.main:app', '--app-dir', 'services/api', '--host', '127.0.0.1', '--port', '8000')
try {
    Write-Host 'API on http://127.0.0.1:8000  ·  web app on http://127.0.0.1:5173'
    npm run dev -- --host 127.0.0.1 --port 5173
}
finally {
    if (-not $api.HasExited) { Stop-Process -Id $api.Id -Force }
}
