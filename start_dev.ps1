# Quick launcher for VIT Hackathon (runs everything 100% locally)
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:NO_PROXY = "localhost,127.0.0.1"

Write-Host "1. Ensuring Ollama server is running..." -ForegroundColor Cyan
$ollamaUp = $false
try {
    Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -TimeoutSec 2 | Out-Null
    $ollamaUp = $true
} catch {}

if (-not $ollamaUp) {
    Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Minimized
    Start-Sleep -Seconds 3
}

Write-Host "2. Starting FastAPI backend on http://localhost:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root'; & '$Root\.venv\Scripts\uvicorn.exe' backend.main:app --reload --port 8000"

Write-Host "3. Starting React/Vite HUD on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npm run dev"

Write-Host "All local services launched!" -ForegroundColor Green
