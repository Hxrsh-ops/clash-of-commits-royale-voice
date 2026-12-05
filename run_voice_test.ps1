# One-command test run for the voice module.
# Usage (from this folder):  powershell -ExecutionPolicy Bypass -File .\run_voice_test.ps1
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # makes Invoke-WebRequest much faster
Set-Location $PSScriptRoot

Write-Host "[1/4] Installing packages..." -ForegroundColor Cyan
python -m pip install -q -r requirements-voice.txt

$model = Join-Path $PSScriptRoot "models\vosk"
if (-not (Test-Path (Join-Path $model "am"))) {
    Write-Host "[2/4] Downloading Vosk model (~40 MB)..." -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path "models" | Out-Null
    $zip = "models\vosk-small.zip"
    Invoke-WebRequest -Uri "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip" -OutFile $zip
    Expand-Archive $zip -DestinationPath "models" -Force
    if (Test-Path $model) { Remove-Item $model -Recurse -Force }
    Rename-Item "models\vosk-model-small-en-us-0.15" "vosk"
    Remove-Item $zip
} else {
    Write-Host "[2/4] Vosk model already present." -ForegroundColor Cyan
}

Write-Host "[3/4] Running parser tests + vocabulary check..." -ForegroundColor Cyan
python -m pytest tests\test_voice.py -q -p no:cacheprovider
python -m voice.voice_service --check-vocab

Write-Host "[4/4] Live test - speak now, e.g. 'valkyrie middle then fireball right bridge'. Ctrl+C to stop." -ForegroundColor Green
python -m voice.voice_service
