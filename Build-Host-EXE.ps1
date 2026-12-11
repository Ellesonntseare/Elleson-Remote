# Run this on the ADMIN Windows PC, after downloading a private host bundle from Elleson Admin.
# The final product is ONE self-contained Elleson-Host.exe for host users.
# Packaging flags: --onefile --windowed
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'agent-deploy.json'))) {
    throw 'First download the private Host Setup ZIP from Elleson Admin and extract it here.'
}

$pyCommand = Get-Command py -ErrorAction SilentlyContinue
if ($env:VIRTUAL_ENV) {
    $executable = Join-Path $env:VIRTUAL_ENV 'Scripts\python.exe'
    $prefix = @()
} elseif ($pyCommand) {
    $executable = $pyCommand.Source
    $prefix = @('-3')
} else {
    $pyCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $pyCommand) { throw 'Python 3.11 or later is needed ONLY on this admin/build computer.' }
    $executable = $pyCommand.Source
    $prefix = @()
}

& $executable @prefix -c "import sys; assert sys.platform == 'win32'; assert (3,11) <= sys.version_info[:2] < (3,15)"
if ($LASTEXITCODE -ne 0) { throw 'Windows and Python 3.11–3.14 are required for the EXE build.' }

& $executable @prefix -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt') 'pyinstaller>=6,<8'
if ($LASTEXITCODE -ne 0) { throw 'Unable to install EXE build dependencies.' }

$pyInstaller = @('-m','PyInstaller','--noconfirm','--clean','--onefile','--windowed',
  '--name','Elleson-Host','--collect-submodules','pystray','--collect-submodules','soundcard',
  '--hidden-import','announcement_display','--hidden-import','broadcast_display','--hidden-import','voice_player','--hidden-import','host_chat',
  '--add-data','agent-deploy.json;.','host_gui.py')
# Some managed Python runtimes require this additional certificate data in ssl.py.
$runtimeCert = & $executable @prefix -c "from pathlib import Path; import ssl; p=Path(ssl.__file__).with_name('codex-rejected-cas.pem'); print(str(p) if p.is_file() else '')"
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect Python TLS runtime data.' }
if ($runtimeCert) { $pyInstaller = $pyInstaller[0..($pyInstaller.Length-2)] + @('--add-data', "$runtimeCert;.", 'host_gui.py') }
& $executable @prefix @pyInstaller
if ($LASTEXITCODE -ne 0) { throw 'EXE build failed. No distributable host file was created.' }

$exe = Join-Path $PSScriptRoot 'dist\Elleson-Host.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw 'Build finished without Elleson-Host.exe.' }
Write-Host ''
Write-Host 'SUCCESS: Distribute ONLY dist\Elleson-Host.exe to authorized host computers.' -ForegroundColor Green
Write-Host 'Do not send the source folder or agent-deploy.json to the host.'
Write-Host 'The host computer requires no Python, build tools, or manually entered pairing code.'
Write-Host 'First launch asks: What is your name? Then a system-tray icon remains.'
Write-Host 'The administrator must approve the new computer before access is granted.'
