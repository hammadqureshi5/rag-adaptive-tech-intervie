# Project commands for Windows. Usage:
#   .\run.ps1 setup            create .venv and install everything
#   .\run.ps1 demo [options]   simulated interviews (e.g. --candidate a --no-models)
#   .\run.ps1 dev              start the API and the website (http://localhost:5173)
#   .\run.ps1 demo-link        create a sample job and print its interview link (needs dev running)
#   .\run.ps1 api              start only the API on http://127.0.0.1:8000 (docs at /docs)
#   .\run.ps1 test             run the backend and frontend tests
# If scripts are blocked: powershell -ExecutionPolicy Bypass -File run.ps1 demo
$Task = $args[0]
$Rest = @($args | Select-Object -Skip 1)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Python = Join-Path $Root '.venv\python.exe'                                         # conda layout
if (-not (Test-Path $Python)) { $Python = Join-Path $Root '.venv\Scripts\python.exe' }  # venv layout
$env:PYTHONUTF8 = '1'

# Optional .env file: NAME=value lines. Variables already set in the terminal win.
$EnvFile = Join-Path $Root '.env'
if (Test-Path $EnvFile) {
    foreach ($Line in Get-Content $EnvFile) {
        if ($Line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$' -and $Matches[2] -and -not (Test-Path "env:$($Matches[1])")) {
            Set-Item "env:$($Matches[1])" $Matches[2].Trim('"', "'")
        }
    }
}

function Assert-Success { if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } }

if ($Task -ne 'setup' -and -not (Test-Path $Python)) { throw 'Run .\run.ps1 setup first.' }

Push-Location (Join-Path $Root 'backend')
try {
    switch ($Task) {
        'setup' {
            # Installed packages add up to 180 characters, and Windows stops at 260 by default.
            $LongPaths = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem').LongPathsEnabled
            if ($Root.Length -gt 60 -and $LongPaths -ne 1) {
                throw "This folder's path is too long for Windows ($($Root.Length) characters, the limit is 60). Move the project somewhere shorter, such as C:\interview, and run setup again."
            }
            if (Test-Path $Python) {
                # An interrupted setup can leave a half-written environment that still has python.exe.
                & cmd.exe /c "`"$Python`" -c `"import ctypes, ssl, sqlite3, pip`" >nul 2>&1"
                if ($LASTEXITCODE -ne 0) {
                    Write-Host 'The Python environment is incomplete, so it will be rebuilt.'
                    Remove-Item -Recurse -Force (Join-Path $Root '.venv')
                }
            }
            if (-not (Test-Path $Python)) {
                $conda = (Get-Command conda -ErrorAction SilentlyContinue).Source
                if (-not $conda) { $conda = Join-Path $env:USERPROFILE 'miniconda3\Scripts\conda.exe' }
                if (Test-Path $conda) {
                    & $conda create -y -q -p (Join-Path $Root '.venv') --override-channels -c conda-forge python=3.11 pip
                } else {
                    & py -3.11 -m venv (Join-Path $Root '.venv')
                }
                Assert-Success
                $Python = Join-Path $Root '.venv\python.exe'
                if (-not (Test-Path $Python)) { $Python = Join-Path $Root '.venv\Scripts\python.exe' }
            }
            & $Python -m pip install -r requirements.lock.txt; Assert-Success
            Push-Location (Join-Path $Root 'frontend'); try { & npm.cmd ci; Assert-Success } finally { Pop-Location }
        }
        'demo' { & $Python -m app.cli demo @Rest; Assert-Success }
        'api' { & $Python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 @Rest; Assert-Success }
        'demo-link' { & $Python -m app.cli demo-link; Assert-Success }
        'dev' {
            if (-not (Test-Path (Join-Path $Root 'frontend\node_modules'))) { throw 'Run .\run.ps1 setup first.' }
            $api = Start-Process $Python -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000' -NoNewWindow -PassThru
            try {
                Push-Location (Join-Path $Root 'frontend')
                & npm.cmd run dev
            } finally {
                Pop-Location
                if (-not $api.HasExited) { & taskkill.exe /T /F /PID $api.Id | Out-Null }
            }
        }
        'test' {
            & $Python -m pytest @Rest; Assert-Success
            Push-Location (Join-Path $Root 'frontend'); try { & npm.cmd test; Assert-Success } finally { Pop-Location }
        }
        default { Write-Host 'Usage: .\run.ps1 setup | dev | demo-link | demo | api | test'; exit 1 }
    }
} finally { Pop-Location }
