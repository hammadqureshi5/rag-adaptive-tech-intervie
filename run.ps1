# Project commands for Windows. Usage:
#   .\run.ps1 setup            create .venv and install everything
#   .\run.ps1 demo [options]   simulated interviews (e.g. --candidate a --no-models)
#   .\run.ps1 api                start the API on http://127.0.0.1:8000 (docs at /docs)
#   .\run.ps1 test [options]   run the test suite
# If scripts are blocked: powershell -ExecutionPolicy Bypass -File run.ps1 demo
$Task = $args[0]
$Rest = @($args | Select-Object -Skip 1)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Python = Join-Path $Root '.venv\python.exe'                                         # conda layout
if (-not (Test-Path $Python)) { $Python = Join-Path $Root '.venv\Scripts\python.exe' }  # venv layout
$env:PYTHONUTF8 = '1'

function Assert-Success { if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } }

if ($Task -ne 'setup' -and -not (Test-Path $Python)) { throw 'Run .\run.ps1 setup first.' }

Push-Location (Join-Path $Root 'backend')
try {
    switch ($Task) {
        'setup' {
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
            & $Python -m pip install torch --index-url https://download.pytorch.org/whl/cpu; Assert-Success
            & $Python -m pip install -r requirements.in; Assert-Success
            & $Python -m spacy download en_core_web_sm; Assert-Success
        }
        'demo' { & $Python -m app.cli demo @Rest; Assert-Success }
        'api' { & $Python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 @Rest; Assert-Success }
        'test' { & $Python -m pytest @Rest; Assert-Success }
        default { Write-Host 'Usage: .\run.ps1 setup | demo | api | test'; exit 1 }
    }
} finally { Pop-Location }
