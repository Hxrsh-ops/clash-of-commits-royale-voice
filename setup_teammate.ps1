param([switch]$Runtime)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
if ($Runtime) {
    & '.\.venv\Scripts\python.exe' -m pip install -r requirements-runtime.txt
    if ($LASTEXITCODE -ne 0) { throw 'Optional runtime installation failed' }
}
& '.\.venv\Scripts\python.exe' -m pytest -q
if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
Write-Host 'Ready. Run: .\.venv\Scripts\python.exe main.py'
