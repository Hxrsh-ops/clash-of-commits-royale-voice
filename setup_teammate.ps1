<#
.SYNOPSIS
One-command Windows teammate setup script.
Run inside the cloned repo folder:
  powershell -ExecutionPolicy Bypass -File .\setup_teammate.ps1 -HubIP 192.168.x.x -Full
#>
param(
    [string]$HubIP = "127.0.0.1",
    [switch]$Full
)

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "[1/4] Creating Python virtual environment..." -ForegroundColor Cyan
if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

Write-Host "[2/4] Installing Python dependencies..." -ForegroundColor Cyan
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
if ($Full) {
    & ".\.venv\Scripts\pip.exe" install -r requirements.txt
} else {
    & ".\.venv\Scripts\pip.exe" install -r requirements-teammate.txt
}

Write-Host "[3/4] Configuring .env and frontend/.env for Clan Hub ($HubIP)..." -ForegroundColor Cyan
@"
OLLAMA_BASE_URL=http://$HubIP`:11434
OLLAMA_MODEL=llama3.1:8b
OLLAMA_VISION_MODEL=llava:latest
BACKEND_HOST=0.0.0.0
BACKEND_PORT=8000
NO_PROXY=localhost,127.0.0.1,$HubIP
"@ | Set-Content -Path ".env" -Encoding UTF8

"VITE_API_TARGET=http://$HubIP`:8000" | Set-Content -Path "frontend\.env" -Encoding UTF8

Write-Host "[4/4] Installing frontend packages..." -ForegroundColor Cyan
if (Test-Path "frontend\package.json") {
Push-Location frontend
npm install
Pop-Location
} else { Write-Host "    No React frontend; the Lexi dashboard is served by python main.py --dashboard" }

Write-Host "`nSetup complete! Run tests with: .\.venv\Scripts\pytest.exe -q" -ForegroundColor Green
