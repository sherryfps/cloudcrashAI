param(
    [string]$PythonPath,
    [switch]$BootstrapPython
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

function Test-Python([string]$Executable) {
    if (-not $Executable) { return $false }
    try {
        & $Executable -c 'import sys, venv, ensurepip; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' 2>$null | Out-Null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

$Candidates = @(
    $PythonPath,
    (Join-Path $Root '.python\tools\python.exe'),
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
)
foreach ($Name in @('python3.12', 'python', 'py')) {
    $Command = Get-Command $Name -ErrorAction SilentlyContinue
    if ($Command) { $Candidates += $Command.Source }
}
$Python = $null
foreach ($Candidate in $Candidates) {
    if (Test-Python $Candidate) { $Python = $Candidate; break }
}

if (-not $Python -and $BootstrapPython) {
    # Official PSF build: no installer, elevation, registry, or PATH changes.
    $Archive = Join-Path ([IO.Path]::GetTempPath()) ('cloudpilot-python-' + [guid]::NewGuid().ToString('N') + '.zip')
    try {
        Invoke-WebRequest 'https://www.nuget.org/api/v2/package/python/3.12.10' -OutFile $Archive
        Expand-Archive -LiteralPath $Archive -DestinationPath (Join-Path $Root '.python') -Force
    } finally {
        if (Test-Path -LiteralPath $Archive) { Remove-Item -LiteralPath $Archive }
    }
    $Python = Join-Path $Root '.python\tools\python.exe'
    if (-not (Test-Python $Python)) { throw 'Project-local Python failed its runtime check.' }
}
if (-not $Python) {
    throw 'Working Python 3.12 not found. Pass -PythonPath or -BootstrapPython to use the official project-local runtime.'
}

$VenvDirectory = Join-Path $Root '.venv'
$VenvPython = Join-Path $VenvDirectory 'Scripts\python.exe'
if (-not (Test-Python $VenvPython)) {
    if (Test-Path -LiteralPath $VenvDirectory) {
        $Resolved = (Resolve-Path -LiteralPath $VenvDirectory).Path
        if ($Resolved -ne (Join-Path $Root '.venv')) { throw 'Unexpected environment directory; refusing to move it.' }
        $Backup = Join-Path $Root ('.venv.copied-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
        Move-Item -LiteralPath $Resolved -Destination $Backup
        Write-Host "Preserved unusable environment: $Backup"
    }
    & $Python -m venv $VenvDirectory
    if ($LASTEXITCODE -ne 0 -or -not (Test-Python $VenvPython)) { throw 'Virtual environment creation failed.' }
}
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed.' }
$Requirements = Join-Path $Root 'backend\requirements.lock.txt'
if (-not (Test-Path -LiteralPath $Requirements)) { $Requirements = Join-Path $Root 'backend\requirements.txt' }
& $VenvPython -m pip install -r $Requirements
if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed.' }

Push-Location (Join-Path $Root 'frontend')
try {
    npm ci
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
} finally { Pop-Location }
Write-Host 'CloudPilot environment is ready.'
Write-Host 'API: .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000'
Write-Host 'UI:  npm run dev (from frontend, port 3000)'
