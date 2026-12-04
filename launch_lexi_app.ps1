# Launches LEXI as a standalone desktop app window (no browser tabs/bookmarks!)
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:NO_PROXY = "localhost,127.0.0.1"

Write-Host "Starting LEXI Backend (:8000) & Frontend (:3000)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root'; `$env:NO_PROXY='localhost,127.0.0.1'; & '$Root\.venv\Scripts\uvicorn.exe' backend.main:app --host 0.0.0.0 --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npx vite --host 0.0.0.0 --port 3000"
Start-Sleep -Seconds 3

$edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
$chrome = "${env:ProgramFiles}\Google\Chrome\Application\chrome.exe"
if (Test-Path $edge) {
    Start-Process $edge "--app=http://localhost:3000 --window-size=1360,860"
} elseif (Test-Path $chrome) {
    Start-Process $chrome "--app=http://localhost:3000 --window-size=1360,860"
} else {
    Start-Process "http://localhost:3000"
}
