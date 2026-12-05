<#
.SYNOPSIS
Starts YOUR laptop (RTX 3070 8GB) as the shared Clan Hub for all 5 teammates over LAN/Hotspot.
Exposes:
  - Ollama GPU Server:  http://<LAN_IP>:11434
  - FastAPI Backend:    http://<LAN_IP>:8000  (Swagger UI: /docs)
  - React/Vite HUD:     http://<LAN_IP>:5173
#>

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

# Detect primary non-virtual IPv4 address (Wi-Fi / Hotspot / Ethernet)
$LanIP = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object {
        $_.IPAddress -notlike "127.*" -and
        $_.IPAddress -notlike "169.254.*" -and
        $_.InterfaceAlias -notmatch "vEthernet|WSL|Loopback|Bluetooth"
    } |
    Sort-Object InterfaceMetric |
    Select-Object -First 1 -ExpandProperty IPAddress)

if (-not $LanIP) { $LanIP = "127.0.0.1" }

$env:NO_PROXY = "localhost,127.0.0.1,$LanIP"
$env:OLLAMA_HOST = "0.0.0.0:11434"
$env:OLLAMA_ORIGINS = "*"

Write-Host "=====================================================" -ForegroundColor Yellow
Write-Host " CLASH OF COMMITS — CLAN HUB LAUNCHER" -ForegroundColor Yellow
Write-Host "=====================================================" -ForegroundColor Yellow
Write-Host " Detected LAN/Hotspot IP : $LanIP" -ForegroundColor Green
Write-Host " Backend API + Swagger   : http://$LanIP`:8000/docs" -ForegroundColor Cyan
Write-Host " Frontend Live HUD       : http://$LanIP`:5173" -ForegroundColor Cyan
Write-Host " Shared GPU Ollama       : http://$LanIP`:11434" -ForegroundColor Cyan
Write-Host ""
Write-Host " Teammate .env snippet (paste in WhatsApp):" -ForegroundColor Magenta
Write-Host "   OLLAMA_BASE_URL=http://$LanIP`:11434" -ForegroundColor White
Write-Host "   VITE_API_TARGET=http://$LanIP`:8000" -ForegroundColor White
Write-Host "=====================================================" -ForegroundColor Yellow

# 1. Start Ollama bound to 0.0.0.0 so all 5 laptops share the RTX 3070 GPU
$existingOllama = Get-Process -Name "ollama*" -ErrorAction SilentlyContinue
if ($existingOllama) {
    Write-Host "[!] Existing Ollama process detected. If teammates cannot connect, quit Ollama from system tray first so it restarts on 0.0.0.0:11434." -ForegroundColor DarkYellow
} else {
    Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Minimized
    Start-Sleep -Seconds 3
}

# 2. Start FastAPI Backend on 0.0.0.0:8000
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root'; `$env:NO_PROXY='localhost,127.0.0.1,$LanIP'; & '$Root\.venv\Scripts\uvicorn.exe' backend.main:app --reload --host 0.0.0.0 --port 8000"

# 3. Start Vite Frontend on 0.0.0.0:5173
if (Test-Path "$Root\frontend\package.json") {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npm run dev -- --host 0.0.0.0 --port 5173"
}

Write-Host "`nAll Clan Hub services launched!" -ForegroundColor Green
