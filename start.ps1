# One-step launcher: sets up whatever is missing, then starts the API and the Streamlit UI.
#   .\start.ps1           normal start (setup runs only the first time)
#   .\start.ps1 -Reset    rebuild the demo database and retrain the model before starting
# Ctrl+C stops both servers.
param([switch]$Reset)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"

$ApiPort = 8000
$UiPort = 8501
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

function Write-Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }

function Test-PortBusy($port) {
    [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

function New-Secret($bytes) {
    $b = New-Object byte[] $bytes
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    [Convert]::ToBase64String($b).TrimEnd("=").Replace("+", "-").Replace("/", "_")
}

# 1. Virtual environment + dependencies (reinstalled when requirements.txt changes)
if (-not (Test-Path $py)) {
    Write-Step "Creating virtual environment (.venv)"
    $sysPy = if (Get-Command python -ErrorAction SilentlyContinue) { "python" } elseif (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { throw "Python not found on PATH." }
    & $sysPy -m venv .venv
    if ($LASTEXITCODE) { throw "venv creation failed" }
}
$marker = ".venv\.deps-installed"
if (-not (Test-Path $marker) -or (Get-Item requirements.txt).LastWriteTime -gt (Get-Item $marker).LastWriteTime) {
    Write-Step "Installing dependencies"
    & $py -m pip install -q --upgrade pip
    & $py -m pip install -q -r requirements.txt
    if ($LASTEXITCODE) { throw "pip install failed" }
    New-Item -ItemType File -Force $marker | Out-Null
}

# 2. .env with a random secret key and demo passwords
if (-not (Test-Path .env)) {
    Write-Step "Creating .env from .env.example"
    $text = [IO.File]::ReadAllText((Join-Path $PSScriptRoot ".env.example"))
    $text = $text -replace "(?m)^SECRET_KEY=.*$", "SECRET_KEY=$(New-Secret 48)"
    $text = $text -replace "(?m)^DEMO_ADMIN_PASSWORD=\s*$", "DEMO_ADMIN_PASSWORD=Admin-$(New-Secret 6)"
    $text = $text -replace "(?m)^DEMO_RESPONSABLE_PASSWORD=\s*$", "DEMO_RESPONSABLE_PASSWORD=Resp-$(New-Secret 6)"
    $text = $text -replace "(?m)^DEMO_ENSEIGNANT_PASSWORD=\s*$", "DEMO_ENSEIGNANT_PASSWORD=Prof-$(New-Secret 6)"
    [IO.File]::WriteAllText((Join-Path $PSScriptRoot ".env"), $text, (New-Object Text.UTF8Encoding $false))
}

# 3. Demo database + model
$dbPath = (Select-String -Path .env -Pattern "^DATABASE_PATH=(.+)$" | Select-Object -First 1).Matches.Groups[1].Value
if (-not $dbPath) { $dbPath = "data/academique.db" }
if ($Reset) {
    Write-Step "Resetting demo database and retraining model"
    & $py -m scripts.init_demo --reset --retrain
    if ($LASTEXITCODE) { throw "init_demo failed" }
} elseif (-not (Test-Path $dbPath) -or -not (Test-Path "backend\ai\artifacts\model.joblib")) {
    Write-Step "Initialising demo database and model"
    & $py -m scripts.init_demo
    if ($LASTEXITCODE) { throw "init_demo failed" }
}

# 4. Start servers
foreach ($p in $ApiPort, $UiPort) {
    if (Test-PortBusy $p) { throw "Port $p is already in use. Stop whatever is running there and retry." }
}

Write-Step "Starting API on http://127.0.0.1:$ApiPort"
$api = Start-Process -FilePath $py -NoNewWindow -PassThru `
    -ArgumentList "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "$ApiPort"

try {
    $ok = $false
    for ($i = 0; $i -lt 40 -and -not $api.HasExited; $i++) {
        try { Invoke-RestMethod "http://127.0.0.1:$ApiPort/api/v1/health" -TimeoutSec 2 | Out-Null; $ok = $true; break }
        catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $ok) { throw "API did not become ready (see output above)." }

    Write-Host ""
    Write-Host "  Dashboard : http://localhost:$UiPort" -ForegroundColor Green
    Write-Host "  API docs  : http://127.0.0.1:$ApiPort/docs" -ForegroundColor Green
    Write-Host "  Demo accounts (passwords in .env):"
    Get-Content .env | Where-Object { $_ -match "^DEMO_.*_PASSWORD=" } | ForEach-Object { Write-Host "    $_" }
    Write-Host "    -> admin / responsable / prof_a, prof_b (ENSEIGNANT password)"
    Write-Host "  Press Ctrl+C to stop both servers."
    Write-Host ""

    Write-Step "Starting Streamlit UI"
    & $py -m streamlit run frontend/app.py --server.port $UiPort
}
finally {
    if ($api -and -not $api.HasExited) {
        Write-Step "Stopping API"
        Stop-Process -Id $api.Id -Force -ErrorAction SilentlyContinue
    }
}
