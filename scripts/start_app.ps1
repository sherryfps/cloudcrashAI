param(
    [switch]$NoBrowser,
    [switch]$Rebuild,
    [ValidateRange(0, 86400)]
    [int]$RunForSeconds = 0
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$FrontendRoot = Join-Path $ProjectRoot 'frontend'
$PythonExe = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$NextCli = Join-Path $FrontendRoot 'node_modules\next\dist\bin\next'
$LogRoot = Join-Path $ProjectRoot '.logs'
$BackendProcess = $null
$FrontendProcess = $null
$LauncherExitCode = 0
Set-Location -LiteralPath $ProjectRoot

function Assert-FreePort([int]$Port) {
    $Listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
    try { $Listener.Start() }
    catch { throw "Port $Port is already in use. Stop the existing server before starting CloudPilot again." }
    finally { $Listener.Stop() }
}

function Wait-ForService([string]$Url, $ServiceProcess, [string]$Label, [string]$ErrorLog) {
    $Deadline = [DateTime]::UtcNow.AddSeconds(120)
    while ([DateTime]::UtcNow -lt $Deadline) {
        $ServiceProcess.Refresh()
        if ($ServiceProcess.HasExited) {
            if (Test-Path -LiteralPath $ErrorLog) { Get-Content -LiteralPath $ErrorLog -Tail 15 | Out-Host }
            throw "$Label exited during startup. See $ErrorLog"
        }
        try {
            $Response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($Response.StatusCode -eq 200) { return }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    throw "$Label did not become ready within 120 seconds. See $ErrorLog"
}

function Stop-OwnedService($ServiceProcess) {
    if ($null -eq $ServiceProcess) { return }
    $ServiceProcess.Refresh()
    if (-not $ServiceProcess.HasExited) {
        # Only terminate the process tree started by this launcher.
        & "$env:SystemRoot\System32\taskkill.exe" /PID $ServiceProcess.Id /T /F 2>&1 | Out-Null
    }
}

try {
    Write-Host ''
    Write-Host 'CloudPilot AI - complete application launcher' -ForegroundColor Cyan
    Write-Host ''
    if (-not (Test-Path -LiteralPath $PythonExe)) {
        throw 'Python environment is missing. Run: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -BootstrapPython'
    }
    $NodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
    if (-not $NodeCommand) { throw 'Node.js is missing from PATH. Install Node.js 20.19+ and reopen the launcher.' }
    $NodeExe = $NodeCommand.Source
    $NodeVersion = [version]((& $NodeExe --version).Trim().TrimStart('v'))
    if ($LASTEXITCODE -ne 0 -or $NodeVersion -lt [version]'20.19') { throw 'Node.js 20.19 or newer is required.' }
    & $PythonExe -c 'import sys, uvicorn, fastapi, sqlalchemy, pandas, numpy, sklearn, xgboost, pyarrow, yaml; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)'
    if ($LASTEXITCODE -ne 0) {
        throw 'Python 3.12 or backend dependencies need repair. Run: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -BootstrapPython'
    }
    if (-not (Test-Path -LiteralPath $NextCli)) {
        throw 'Frontend dependencies are missing. Run: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1'
    }
    Assert-FreePort 8000
    Assert-FreePort 3000
    New-Item -ItemType Directory -Path $LogRoot -Force | Out-Null

    $BuildId = Join-Path $FrontendRoot '.next\BUILD_ID'
    $NeedsBuild = $Rebuild -or -not (Test-Path -LiteralPath $BuildId)
    if (-not $NeedsBuild) {
        $BuildTime = (Get-Item -LiteralPath $BuildId).LastWriteTimeUtc
        $SourceFiles = @(
            Get-ChildItem -LiteralPath (Join-Path $FrontendRoot 'src') -Recurse -File
            if (Test-Path -LiteralPath (Join-Path $FrontendRoot 'public')) {
                Get-ChildItem -LiteralPath (Join-Path $FrontendRoot 'public') -Recurse -File
            }
            Get-ChildItem -LiteralPath $FrontendRoot -File |
                Where-Object { $_.Name -match '^(package(-lock)?\.json|next\.config\..+|tsconfig\.json|tailwind\.config\..+|postcss\.config\..+|\.env.*)$' }
        )
        $NeedsBuild = @($SourceFiles | Where-Object { $_.LastWriteTimeUtc -gt $BuildTime }).Count -gt 0
    }
    if ($NeedsBuild) {
        Write-Host 'Building the frontend. This may take a minute...'
        Push-Location -LiteralPath $FrontendRoot
        try {
            & $NodeExe $NextCli build
            if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed. Correct the build error above, then launch again.' }
        } finally { Pop-Location }
    }

    $BackendError = Join-Path $LogRoot 'backend-error.log'
    $FrontendError = Join-Path $LogRoot 'frontend-error.log'
    Write-Host 'Starting backend on http://127.0.0.1:8000 ...'
    $BackendProcess = Start-Process -FilePath $PythonExe -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', '8000') -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $LogRoot 'backend.log') -RedirectStandardError $BackendError
    Wait-ForService 'http://127.0.0.1:8000/api/health' $BackendProcess 'Backend' $BackendError

    Write-Host 'Starting frontend on http://127.0.0.1:3000 ...'
    # A relative CLI path keeps project paths containing spaces safe in ArgumentList.
    $FrontendProcess = Start-Process -FilePath $NodeExe -ArgumentList @('node_modules/next/dist/bin/next', 'start', '--hostname', '127.0.0.1', '--port', '3000') -WorkingDirectory $FrontendRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $LogRoot 'frontend.log') -RedirectStandardError $FrontendError
    Wait-ForService 'http://127.0.0.1:3000' $FrontendProcess 'Frontend' $FrontendError

    Write-Host ''
    Write-Host 'CloudPilot is ready.' -ForegroundColor Green
    Write-Host 'Dashboard: http://127.0.0.1:3000'
    Write-Host 'API docs:  http://127.0.0.1:8000/docs'
    Write-Host "Logs:      $LogRoot"
    if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:3000' }
    Write-Host ''
    Write-Host 'Keep this window open. Press Q or Ctrl+C to stop both servers.'
    if ($RunForSeconds -gt 0) { $StopAt = [DateTime]::UtcNow.AddSeconds($RunForSeconds) }
    while ($true) {
        foreach ($Service in @($BackendProcess, $FrontendProcess)) {
            $Service.Refresh()
            if ($Service.HasExited) { throw "A server stopped unexpectedly. Review the logs in $LogRoot" }
        }
        if ($RunForSeconds -gt 0 -and [DateTime]::UtcNow -ge $StopAt) { break }
        if (-not [Console]::IsInputRedirected -and [Console]::KeyAvailable) {
            if ([Console]::ReadKey($true).Key -eq [ConsoleKey]::Q) { break }
        }
        Start-Sleep -Milliseconds 250
    }
} catch {
    Write-Host ''
    Write-Host $_.Exception.Message -ForegroundColor Red
    $LauncherExitCode = 1
} finally {
    if ($BackendProcess -or $FrontendProcess) { Write-Host 'Stopping CloudPilot services...' }
    Stop-OwnedService $FrontendProcess
    Stop-OwnedService $BackendProcess
}
exit $LauncherExitCode
