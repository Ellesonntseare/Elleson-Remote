# Creates a per-user scheduled task to start Elleson Admin Hub at Windows logon.
# Starts the headless hub automatically; the admin desktop remains password-prompt-free.
$ErrorActionPreference='Stop'
$start=Join-Path $PSScriptRoot 'Start-Admin.ps1'
if (-not (Test-Path -LiteralPath $start)) {throw 'Start-Admin.ps1 missing'}
$action=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "'+$start+'" --hub-only')
$trigger=New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$principal=New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'EllesonAdminHub' -Action $action -Trigger $trigger -Principal $principal -Description 'Starts the Elleson Admin Hub when the administrator signs in.' -Force | Out-Null
Write-Host 'EllesonAdminHub starts automatically when this Windows account signs in.'
Write-Host 'For always-on 24/7 access, host the hub on an always-on PC or server.'
