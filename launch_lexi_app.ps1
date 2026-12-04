# 1-Click Split-Screen Launcher:
#   Left 68%  -> 60 FPS Native scrcpy Clash Royale Window (auto-launches Clash Royale on phone)
#   Right 32% -> LEXI AI Trainer Sidebar App (Edge/Chrome --app mode)
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:NO_PROXY = "localhost,127.0.0.1"

Write-Host "1. Ensuring Ollama AI server is running..." -ForegroundColor Yellow
$ollamaUp = $false
try { Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2 | Out-Null; $ollamaUp = $true } catch {}
if (-not $ollamaUp) {
    Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Minimized
    Start-Sleep -Seconds 2
}

Write-Host "2. Starting LEXI Engine (:8000) & Trainer UI (:3000)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root'; `$env:NO_PROXY='localhost,127.0.0.1'; & '$Root\.venv\Scripts\uvicorn.exe' backend.main:app --host 0.0.0.0 --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npx vite --host 0.0.0.0 --port 3000"
Start-Sleep -Seconds 3

Write-Host "3. Opening Clash Royale on phone & 60 FPS scrcpy mirror..." -ForegroundColor Green
try {
    $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/scrcpy/launch" -Method POST -TimeoutSec 8
    Write-Host "   Device: $($resp.device) | Clash Royale launched: $($resp.clash_royale_launched)" -ForegroundColor Green
} catch {
    Write-Host "   [Note] Could not auto-launch scrcpy (check USB cable)." -ForegroundColor DarkYellow
}

Start-Sleep -Seconds 2
try {
    Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/calibration/auto-scrcpy" -Method POST -TimeoutSec 5 | Out-Null
} catch {}

Write-Host "4. Launching LEXI Desktop Trainer App docked on right..." -ForegroundColor Magenta
$edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
$chrome = "${env:ProgramFiles}\Google\Chrome\Application\chrome.exe"
if (Test-Path $edge) {
    Start-Process $edge "--app=http://localhost:3000 --window-size=460,920 --window-position=900,40"
} elseif (Test-Path $chrome) {
    Start-Process $chrome "--app=http://localhost:3000 --window-size=460,920 --window-position=900,40"
} else {
    Start-Process "http://localhost:3000"
}
