# Read-only local Wi-Fi onboarding diagnostics. Never prints application secrets.
$ErrorActionPreference = 'Stop'
$repo = Resolve-Path (Join-Path $PSScriptRoot '..')
$envFile = Join-Path $repo '.env'
if (-not (Test-Path $envFile)) { throw "Missing root .env file at $envFile" }
$setting = @{}
Get-Content $envFile | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.*?)\s*$') {
        $setting[$matches[1]] = $matches[2].Trim('"', "'")
    }
}
$bind = $setting['DAIRYAI_HTTP_BIND']
$base = $setting['PUBLIC_APP_BASE_URL']
$claim = $setting['LOCAL_FARMER_LINK_ACTIVATION']
Write-Host 'DairyAI local-phone test (read-only):'
Write-Host "  DAIRYAI_HTTP_BIND: $bind"
Write-Host "  PUBLIC_APP_BASE_URL: $base"
Write-Host "  LOCAL_FARMER_LINK_ACTIVATION: $claim"
Write-Host ''
if (-not $base -or $base -match 'localhost|127\.0\.0\.1') {
    Write-Warning 'A localhost invitation will only open on the same computer. Use your Wi-Fi IPv4 address.'
}
if (-not $bind -or $bind -eq '127.0.0.1' -or $bind -eq 'localhost') {
    Write-Warning 'API port is probably bound to loopback, not reachable from the phone.'
}
if ($claim -ne '1') {
    Write-Warning 'Local link-only activation is disabled. The farmer will be asked for phone OTP.'
}
$wifi = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
    $_.IPAddress -match '^(192\.168\.|10\.|172\.(1[6-9]|2[0-9]|3[01])\.)' -and
    $_.InterfaceAlias -notmatch 'vEthernet|Docker|WSL'
})
Write-Host 'Candidate computer Wi-Fi / LAN IPs:'
$wifi | ForEach-Object { Write-Host "  $($_.InterfaceAlias) : $($_.IPAddress)" }
if ($base -match '^http://([^/:]+):8000$') {
    $hostName = $matches[1]
    try {
        $r = Invoke-WebRequest -Uri "$base/api/ready" -TimeoutSec 6 -UseBasicParsing
        Write-Host "Health check from this PC: HTTP $($r.StatusCode)"
    } catch {
        Write-Warning 'Health check failed from this computer. Confirm Docker port mapping and API status.'
    }
}
Write-Host ''
Write-Host 'Next: On the PHONE (same Wi-Fi), open the PUBLIC_APP_BASE_URL /api/ready first.'
Write-Host 'Then create a NEW invitation, send the complete /onboarding/join.html?invite=... URL, and DO NOT claim it on the laptop.'
Write-Host 'Local HTTP on a LAN IP does not support full PWA install. Use HTTPS for installation.'
