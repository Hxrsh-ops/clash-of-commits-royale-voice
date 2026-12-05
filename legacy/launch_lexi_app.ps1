# 1-Click Split-Screen Launcher (scrcpy + LEXI live control desk)
#   Left  -> Native scrcpy Android mirror (launched directly in your desktop session!)
#   Right -> LEXI Operator Sidebar App (Edge/Chrome --app mode at http://127.0.0.1:3000)
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonExe = Join-Path $Root ".venv\Scripts\python.exe"
$viteExe = Join-Path $Root "frontend\node_modules\.bin\vite.cmd"
$env:HTTP_PROXY = ""
$env:HTTPS_PROXY = ""
$env:ALL_PROXY = ""
$env:NO_PROXY = "localhost,127.0.0.1"

$apiReady = $false
$apiStale = $false
$uiReady = $false
try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
    $catalog = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/cards" -TimeoutSec 2
    $apiReady = $health.status -eq "ready" -and @($catalog.cards).Count -gt 0 -and
        $catalog.api_version -ge 2 -and $catalog.features.dictation_auto_send -eq $true -and
        $catalog.features.expanded_voice_phrases -eq $true
    $apiStale = $health.status -eq "ready" -and -not $apiReady
} catch {
    # A responsive health route alone is insufficient: old LEXI processes can
    # keep answering while serving code that predates required APIs.
    try {
        $oldHealth = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
        $apiStale = $oldHealth.status -eq "ready"
    } catch {}
}
try {
    $page = Invoke-WebRequest -Uri "http://127.0.0.1:3000" -TimeoutSec 2
    $uiReady = $page.StatusCode -eq 200 -and $page.Content -match "LEXI"
} catch {}

# Never terminate an unrelated process just because it owns a conventional dev port.
foreach ($port in @(8000, 3000)) {
    $ready = if ($port -eq 8000) { $apiReady } else { $uiReady }
    $listeners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -gt 0 -and -not $ready) {
        $owners = ($listeners | Select-Object -ExpandProperty OwningProcess -Unique) -join ", "
        if ($port -eq 8000 -and $apiStale) {
            $expectedPython = [System.IO.Path]::GetFullPath($pythonExe)
            foreach ($owner in $listeners | Select-Object -ExpandProperty OwningProcess -Unique) {
                $process = Get-CimInstance Win32_Process -Filter "ProcessId = $owner"
                $processPython = if ($process.ExecutablePath) { [System.IO.Path]::GetFullPath($process.ExecutablePath) } else { "" }
                if ($processPython -ieq $expectedPython -and $process.CommandLine -match "uvicorn\s+backend\.main:app") {
                    Write-Host "   Restarting stale LEXI backend process $owner so the new voice/dictation routes load..." -ForegroundColor Yellow
                    Stop-Process -Id $owner -Force -ErrorAction Stop
                } else {
                    throw "Port 8000 has an outdated LEXI response, but process $owner is not the project's verified virtual-environment backend. Stop that server manually, then rerun this launcher."
                }
            }
            Start-Sleep -Milliseconds 400
            if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
                throw "The old LEXI server is still holding port 8000. Close its server window, then rerun .\launch_lexi_app.ps1."
            }
            $apiReady = $false
        } else {
            throw "Port $port is occupied by process ID(s) $owners and did not answer as LEXI. Close that app or change the LEXI port; this launcher will not stop unrelated processes."
        }
    }
}

# Auto-discover scrcpy.exe and adb.exe
$scrcpyExe = (Get-Command scrcpy -ErrorAction SilentlyContinue).Source
if (-not $scrcpyExe) {
    $scrcpyExe = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Filter "scrcpy.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
}
$adbExe = (Get-Command adb -ErrorAction SilentlyContinue).Source
if (-not $adbExe) {
    $adbExe = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Filter "adb.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
}

Write-Host "1. Launching Clash Royale & scrcpy with a 144 FPS ceiling; measured rates depend on device and display..." -ForegroundColor Green
if ($adbExe) {
    & $adbExe shell monkey -p com.supercell.clashroyale -c android.intent.category.LAUNCHER 1 2>$null | Out-Null
}
if ($scrcpyExe) {
    Get-Process scrcpy -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Process -FilePath $scrcpyExe -ArgumentList @(
        "--window-title", "scrcpy",
        "--max-fps", "144",
        "--video-bit-rate", "12M",
        "--no-audio",
        "--stay-awake",
        "--window-x", "1180",
        "--window-y", "20",
        "--window-height", "740"
    )
} else {
    Write-Host "   [Warn] scrcpy.exe not found! Install via: winget install Genymobile.scrcpy" -ForegroundColor Yellow
}

Write-Host "2. Starting interactive desktop LEXI Engine (:8000) & UI (:3000)..." -ForegroundColor Cyan
if (-not (Test-Path -LiteralPath $pythonExe)) { throw "Project virtual-environment Python is missing: $pythonExe. Run the project setup first." }
if (-not (Test-Path -LiteralPath $viteExe)) { throw "Frontend dependencies are missing: $viteExe. Run npm install in the frontend folder first." }
if (-not $apiReady) {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location -LiteralPath '$Root'; `$env:HTTP_PROXY=''; `$env:HTTPS_PROXY=''; `$env:ALL_PROXY=''; `$env:NO_PROXY='localhost,127.0.0.1'; & '$pythonExe' -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"
}
if (-not $uiReady) {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location -LiteralPath '$Root\frontend'; `$env:HTTP_PROXY=''; `$env:HTTPS_PROXY=''; `$env:NO_PROXY='localhost,127.0.0.1'; & '$viteExe' --host 127.0.0.1 --port 3000 --strictPort"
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
    Start-Process $chrome "--app=http://127.0.0.1:3000 --window-size=1150,780 --window-position=15,20"
} elseif (Test-Path $edge) {
    Start-Process $edge "--app=http://127.0.0.1:3000 --window-size=1150,780 --window-position=15,20"
} else {
    Start-Process "http://127.0.0.1:3000"
}
