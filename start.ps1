# One command to set up (first run) and start Second Brain, then open it in the browser.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$py = Join-Path $backend '.venv\Scripts\python.exe'

if (-not (Test-Path $py)) {
    Write-Host 'First run: creating Python environment...'
    python -m venv (Join-Path $backend '.venv')
    & $py -m pip install -q -r (Join-Path $backend 'requirements.txt')
}

if (-not (Test-Path (Join-Path $frontend 'dist\index.html'))) {
    Write-Host 'First run: building the interface...'
    Push-Location $frontend
    npm install --silent
    npm run build
    Pop-Location
}

Start-Job { Start-Sleep 3; Start-Process 'http://127.0.0.1:8765' } | Out-Null
Write-Host 'Second Brain is running at http://127.0.0.1:8765  (Ctrl+C to stop)'
Push-Location $backend
& $py -m uvicorn app.main:app --host 127.0.0.1 --port 8765 --no-access-log --timeout-graceful-shutdown 2
Pop-Location
