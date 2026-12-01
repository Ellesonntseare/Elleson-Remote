# Admin/build-PC-only: first compile the host EXE, then wrap it in a proper Windows installer.
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if(-not (Test-Path -LiteralPath 'agent-deploy.json')){
  throw 'Download the private host bundle from Elleson Admin before building. It contains the enrollment credential.'
}
& (Join-Path $PSScriptRoot 'Build-Host-EXE.ps1')
if(-not (Test-Path -LiteralPath 'dist\Elleson-Host.exe')){throw 'Host EXE was not built.'}
$iscc=Get-Command ISCC.exe -ErrorAction SilentlyContinue
$compiler=if($iscc){$iscc.Source}else{
  @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "${env:ProgramFiles}\Inno Setup 6\ISCC.exe") |
    Where-Object {Test-Path -LiteralPath $_} | Select-Object -First 1
}
if(-not $compiler){
  throw 'Inno Setup 6 is required on the admin build PC. Install from https://jrsoftware.org/isdl.php, then rerun this builder.'
}
& $compiler (Join-Path $PSScriptRoot 'Elleson-Host.iss')
if($LASTEXITCODE -ne 0){throw 'Windows installer build failed.'}
if(-not (Test-Path -LiteralPath 'dist\Elleson-Host-Setup.exe')){throw 'Installer output missing.'}
Write-Host 'USB installer ready: dist\Elleson-Host-Setup.exe' -ForegroundColor Green
Write-Host 'Copy that ONE installer onto your USB. Users manually start it and approve installation.'
