# Run on ADMIN HUB Windows PC as administrator, after configuring a remotely managed
# Cloudflare tunnel via Cloudflare dashboard with service http://localhost:8787.
# Only the Admin PC needs cloudflared; host agents use outbound HTTPS.
$ErrorActionPreference='Stop'
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
 throw 'Run this script in an elevated PowerShell window (Run as Administrator).'
}
$cloudflared=Get-Command 'cloudflared.exe' -ErrorAction SilentlyContinue
if (-not $cloudflared) {
    $winget=Get-Command 'winget.exe' -ErrorAction SilentlyContinue
    if (-not $winget) { throw 'Install official cloudflared or Windows Package Manager (winget) first. See Cloudflare docs.' }
    Write-Host 'Installing the official Cloudflare cloudflared package with Windows Package Manager...'
    & $winget.Source install --id Cloudflare.cloudflared --exact --silent --accept-source-agreements --accept-package-agreements
    if ($LASTEXITCODE -ne 0) { throw 'cloudflared installation failed. See the error above.' }
    $cloudflared=Get-Command 'cloudflared.exe' -ErrorAction SilentlyContinue
    if (-not $cloudflared) {
        $possible=@("$env:ProgramFiles\cloudflared\cloudflared.exe", "$env:ProgramFiles\Cloudflare\cloudflared.exe", "$env:LOCALAPPDATA\Microsoft\WinGet\Links\cloudflared.exe")
        $found=$possible | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
        if ($found) { $cloudflared = Get-Item -LiteralPath $found }
    }
    if (-not $cloudflared) { throw 'cloudflared installed but executable not in PATH. Open a new elevated PowerShell and retry.' }
}
$cloudflaredPath=if ($cloudflared.Source) { $cloudflared.Source } else { $cloudflared.FullName }

Write-Host 'Cloudflare > Networking > Tunnels > Create Tunnel > Published application'
Write-Host 'Route a subdomain you own to http://localhost:8787'
$token=Read-Host 'Paste the Cloudflare REMOTELY MANAGED tunnel token (not an admin password)'
if ([string]::IsNullOrWhiteSpace($token)) { throw 'Tunnel token required.' }
& $cloudflaredPath service install $token
if ($LASTEXITCODE -ne 0) {throw 'Cloudflare service install failed. Check whether cloudflared is already installed as a service.'}
Write-Host 'cloudflared is installed as a background Windows service. Keep this token private.'
