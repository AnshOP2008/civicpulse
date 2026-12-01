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

# Optional: IndicTrans2 translation (better and faster than NLLB for Hindi/Telugu/Urdu). Its models need
# transformers 4.x, so they get their own environment; the app starts it as a helper process.
if (-not (Test-Path '.venv-mt')) {
    Write-Host 'Creating the translation environment (.venv-mt)...'
    py -3.12 -m venv .venv-mt
}
$mt = Join-Path $root '.venv-mt\Scripts\python.exe'
& $mt -m pip install --upgrade pip
& $mt -m pip install torch --index-url https://download.pytorch.org/whl/cpu
& $mt -m pip install -r services/api/indictrans_worker/requirements.txt
& $mt -m pip install --no-deps urduhack==1.1.1
Write-Host 'Downloading IndicTrans2 models (needs a Hugging Face login that accepted AI4Bharat''s terms)...'
& $py -c "from huggingface_hub import snapshot_download as d; [d(r) for r in ('ai4bharat/indictrans2-en-indic-dist-200M','ai4bharat/indictrans2-indic-en-dist-200M','ai4bharat/indictrans2-indic-indic-dist-320M')]"
if ($LASTEXITCODE -ne 0) { Write-Host 'IndicTrans2 models not downloaded: translation will use NLLB instead.' }

Write-Host 'Installing web dependencies...'
npm install --no-audit --no-fund

Write-Host 'Seeding the demo database (downloads the e5 embedding model on first run)...'
& $py ml/seed_db.py
Write-Host 'Done. Start the app with: powershell -ExecutionPolicy Bypass -File scripts/dev.ps1'
