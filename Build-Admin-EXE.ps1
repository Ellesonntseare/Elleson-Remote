# Build a native, packaged Elleson Admin desktop app on a Windows build machine.
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$py=Get-Command 'py' -ErrorAction SilentlyContinue
if($env:VIRTUAL_ENV){$cmd=Join-Path $env:VIRTUAL_ENV 'Scripts\python.exe';$prefix=@()}
elseif($py){$cmd=$py.Source;$prefix=@('-3')}else{$py=Get-Command 'python' -ErrorAction Stop;$cmd=$py.Source;$prefix=@()}
& $cmd @prefix -c "import sys; assert sys.platform=='win32'; assert (3,11)<=sys.version_info[:2]<(3,15)"
if($LASTEXITCODE -ne 0){throw 'Requires Windows and Python 3.11-3.14 on the build PC.'}
& $cmd @prefix -m pip install 'pywebview>=5,<7' 'pyinstaller>=6,<8' 'Pillow>=11,<13'
if($LASTEXITCODE -ne 0){throw 'Could not install Windows build dependencies.'}
$argv=@('-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed',
        '--name','Elleson-Admin',
        '--hidden-import','webview.platforms.edgechromium',
        '--add-data','mobile;mobile','--add-data','admin;admin','--add-data','web;web','--add-data','fleet;fleet',
        '--add-data','groups;groups','--add-data','broadcast;broadcast','--add-data','chat;chat')
# Files needed to generate host setup ZIP from the packaged native app.
$source=@('host_gui.py','host_chat.py','host_autostart.py','agent.py','host.py','control_windows.py','ink.py',
 'overlay_windows.py','clipboard_windows.py','audio_loopback.py','file_worker.py','file_access.py','wake_on_lan.py','lan_discovery.py',
 'broadcast_display.py','announcement_display.py','voice_player.py','requirements.txt',
 'Start-Elleson-Host.bat','Start-Elleson-Host.ps1','Build-Host-EXE.ps1','Build-Host-EXE.bat',
 'Build-Host-Installer.ps1','Build-Host-Installer.bat','Elleson-Host.iss','HOST-SETUP-INSTRUCTIONS.txt')
foreach($item in $source){$argv += @('--add-data',"$item;.")}
$argv+='admin_desktop.py'
& $cmd @prefix @argv
if($LASTEXITCODE -ne 0){throw 'Admin EXE build failed.'}
Write-Host 'Admin desktop created in dist\Elleson-Admin\Elleson-Admin.exe' -ForegroundColor Green
Write-Host 'Keep the entire dist\Elleson-Admin folder together. Run the EXE directly, not through Chrome.'
