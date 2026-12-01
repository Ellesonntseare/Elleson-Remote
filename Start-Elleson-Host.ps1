param([Parameter(ValueFromRemainingArguments=$true)][string[]]$AppArguments)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Find-Python {
    $privatePython = Join-Path $PSScriptRoot '.runtime\Python\python.exe'
    $candidates = @($privatePython, 'py', 'python', 'python3')
    foreach ($candidate in $candidates) {
        $command = Get-Command $candidate -ErrorAction SilentlyContinue
        if (-not $command) { continue }
        $pythonArgs = @()
        if ($candidate -eq 'py') { $pythonArgs += '-3' }
        try {
            $result = @(& $command.Source @pythonArgs -c 'import sys; assert sys.version_info >= (3,11); print(sys.executable)' 2>$null)
            if ($LASTEXITCODE -eq 0 -and $result -and (Test-Path -LiteralPath ([string]$result[-1]))) {
                return [string]$result[-1]
            }
        } catch { }
    }
    return $null
}

try {
    Write-Host "`nElleson Host - automatic setup`n"
    $pythonExe = Find-Python
    if (-not $pythonExe) {
        Write-Host 'Downloading Python from python.org. No administrator rights are needed.'
        $runtimeFolder = Join-Path $PSScriptRoot '.runtime'
        New-Item -ItemType Directory -Path $runtimeFolder -Force | Out-Null
        # Resolve the newest published Python 3.13 Windows installer from the official index.
        $index = (Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/' -TimeoutSec 60).Content
        $versions = [regex]::Matches($index, 'href="(3\.13\.\d+)/"') | ForEach-Object { $_.Groups[1].Value } | Sort-Object { [version]$_ } -Descending -Unique
        if (-not $versions) { throw 'Could not find a Python release on python.org. Check your internet and try again.' }
        $machine = $env:PROCESSOR_ARCHITEW6432
        if (-not $machine) { $machine = $env:PROCESSOR_ARCHITECTURE }
        $suffix = if ($machine -eq 'ARM64') { '-arm64' } elseif ($machine -eq 'AMD64') { '-amd64' } else { '' }
        $installer = Join-Path $runtimeFolder 'python-setup.exe'
        $downloaded = $false
        foreach ($version in $versions) {
            $url = "https://www.python.org/ftp/python/$version/python-$version$suffix.exe"
            try {
                Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $installer -TimeoutSec 120
                $downloaded = $true
                break
            } catch {
                # Source-only versions may have no Windows installer.
                if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 404) { continue }
                throw
            }
        }
        if (-not $downloaded) { throw 'Python Windows installer could not be downloaded.' }
        $signature = Get-AuthenticodeSignature -LiteralPath $installer
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
            throw 'Python installer signature could not be verified. Setup was stopped.'
        }
        $target = Join-Path $runtimeFolder 'Python'
        Write-Host 'Installing Python for this app. Please wait...'
        $installArgs = '/quiet InstallAllUsers=0 PrependPath=0 Include_launcher=0 Include_test=0 Shortcuts=0 TargetDir="' + $target + '"'
        $setup = Start-Process -FilePath $installer -ArgumentList $installArgs -Wait -PassThru
        if ($setup.ExitCode -ne 0 -and $setup.ExitCode -ne 3010) { throw "Python installation failed (exit $($setup.ExitCode))." }
        Remove-Item -LiteralPath $installer -Force
        $pythonExe = Join-Path $target 'python.exe'
        if (-not (Test-Path -LiteralPath $pythonExe)) { throw 'Python installation did not produce python.exe.' }
    }
    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venvPython) {
        try {
            & $venvPython -c 'import sys; assert sys.version_info >= (3,11)' 2>$null
            if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath (Join-Path $PSScriptRoot '.venv') -Recurse -Force }
        } catch { Remove-Item -LiteralPath (Join-Path $PSScriptRoot '.venv') -Recurse -Force }
    }
    if (-not (Test-Path -LiteralPath $venvPython)) {
        & $pythonExe -m venv (Join-Path $PSScriptRoot '.venv')
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python environment.' }
    }
    $packagesReady = $false
    try {
        & $venvPython -c 'import sys, mss, PIL, pystray, soundcard, numpy; assert sys.version_info >= (3,11); assert int(PIL.__version__.split(chr(46))[0]) >= 11' 2>$null
        $packagesReady = ($LASTEXITCODE -eq 0)
    } catch { $packagesReady = $false }
    if (-not $packagesReady) {
        Write-Host 'Installing app packages...'
        & $venvPython -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Package installation failed. Check the error above and run again.' }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'agent-deploy.json'))) {
        throw 'Missing agent-deploy.json. Use a host package generated by your Elleson Admin dashboard.'
    }
    # pythonw.exe opens no Windows console and gives the agent no taskbar button.
    # The name box appears on first launch; afterward the process uses only the tray icon.
    $pythonw = Join-Path (Split-Path $venvPython -Parent) 'pythonw.exe'
    if (-not (Test-Path $pythonw)) { throw 'pythonw.exe is missing from the app environment.' }
    Start-Process -FilePath $pythonw -WorkingDirectory $PSScriptRoot -ArgumentList @('"' + (Join-Path $PSScriptRoot 'host_gui.py') + '"')
    Write-Host 'Elleson Host started. Use the system-tray icon to check status or stop sharing.'
    exit 0
} catch {
    Write-Host "`nStartup failed: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'Check your connection and run Start-Elleson-Host.bat again.'
    exit 1
}
