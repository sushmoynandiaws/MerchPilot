$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (!(Test-Path -LiteralPath $python)) {
    python -m venv .venv
    if ($LASTEXITCODE) { throw "Install Python 3.13 and try again." }
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw "Dependency installation failed." }
}
if (!(Test-Path -LiteralPath "dist\index.html")) {
    npm.cmd ci --no-audit --no-fund
    if ($LASTEXITCODE) { throw "Dependency installation failed. Node 22.12+ is required." }
    npm.cmd run build
    if ($LASTEXITCODE) { throw "Frontend build failed." }
}
Write-Host "Open MerchPilot at http://127.0.0.1:8127/   -   Ctrl+C to stop."
& $python -m uvicorn app:app --host 127.0.0.1 --port 8127
