# 1-Click Split-Screen Launcher (Native 60-120 FPS scrcpy + LEXI Operator Sidebar)
#   Left  -> Native scrcpy Android mirror (launched directly in your desktop session!)
#   Right -> LEXI Operator Sidebar App (Edge/Chrome --app mode at http://127.0.0.1:3000)
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendPython = Join-Path $Root '.venv\team312\Scripts\python.exe'
if (!(Test-Path (Join-Path $Root '.venv\team312\Scripts\uvicorn.exe'))) {
    $backendPython = Join-Path $Root '.venv\Scripts\python.exe'
}
$env:HTTP_PROXY = ""
$env:HTTPS_PROXY = ""
$env:ALL_PROXY = ""
$env:NO_PROXY = "localhost,127.0.0.1"

Write-Host "0. Clearing any stale processes on ports 8000 & 3000..." -ForegroundColor DarkGray
foreach ($port in @(8000, 3000)) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
        Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
    }
}
Start-Sleep -Milliseconds 400

# Auto-discover scrcpy.exe and adb.exe
$scrcpyExe = (Get-Command scrcpy -ErrorAction SilentlyContinue).Source
if (-not $scrcpyExe) {
    $scrcpyExe = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Filter "scrcpy.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
}
$adbExe = (Get-Command adb -ErrorAction SilentlyContinue).Source
if (-not $adbExe) {
    $adbExe = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Filter "adb.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
}

Write-Host "1. Launching Clash Royale & native 120 FPS scrcpy directly on the left..." -ForegroundColor Green
if ($adbExe) {
    & $adbExe shell monkey -p com.supercell.clashroyale -c android.intent.category.LAUNCHER 1 2>$null | Out-Null
}
if ($scrcpyExe) {
    Get-Process scrcpy -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Process -FilePath $scrcpyExe -ArgumentList @(
        "--window-title", "scrcpy",
        "--max-fps", "120",
        "--video-bit-rate", "12M",
        "--no-audio",
        "--stay-awake",
        "--always-on-top",
        "--window-x", "20",
        "--window-y", "20",
        "--window-height", "920"
    )
} else {
    Write-Host "   [Warn] scrcpy.exe not found! Install via: winget install Genymobile.scrcpy" -ForegroundColor Yellow
}

Write-Host "2. Starting interactive desktop LEXI Engine (:8000) & UI (:3000)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root'; `$env:HTTP_PROXY=''; `$env:HTTPS_PROXY=''; `$env:ALL_PROXY=''; `$env:NO_PROXY='localhost,127.0.0.1'; & '$backendPython' -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend"
if (Test-Path "$Root\frontend\package.json") {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; `$env:HTTP_PROXY=''; `$env:HTTPS_PROXY=''; `$env:NO_PROXY='localhost,127.0.0.1'; npx vite --host 127.0.0.1 --port 3000 --strictPort"
}

for ($i = 0; $i -lt 30; $i++) {
    try {
        Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -Method GET -TimeoutSec 2 | Out-Null
        break
    } catch {
        Start-Sleep -Milliseconds 400
    }
}

Start-Sleep -Seconds 1
try {
    Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/calibration/auto-scrcpy" -Method POST -TimeoutSec 5 | Out-Null
} catch {}

Write-Host "3. Opening LEXI Operator Sidebar docked beside scrcpy..." -ForegroundColor Magenta
$edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
$chrome = "${env:ProgramFiles}\Google\Chrome\Application\chrome.exe"
if (Test-Path $chrome) {
    Start-Process $chrome "--app=http://127.0.0.1:3000 --window-size=920,940 --window-position=470,20"
} elseif (Test-Path $edge) {
    Start-Process $edge "--app=http://127.0.0.1:3000 --window-size=920,940 --window-position=470,20"
} else {
    Start-Process "http://127.0.0.1:3000"
}
