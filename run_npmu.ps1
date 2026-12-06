$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendDir = Join-Path $projectRoot "backend"
$venvPython = Join-Path $backendDir ".venv\Scripts\python.exe"
Set-Location $backendDir
if (Test-Path $venvPython) {
    & $venvPython -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
} else {
    Write-Host "Starting with the current Python environment. If Uvicorn is missing, follow README.md setup first." -ForegroundColor Yellow
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
}
