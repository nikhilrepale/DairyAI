# Live API error monitor. Local Docker only; for Render use Dashboard > Service > Logs.
# Run from repository root: .\scripts\watch_api_errors.ps1
param([int]$Tail = 80)
$ErrorActionPreference = 'Stop'
Write-Host 'DairyAI API failures: method, route, status and request ID (Ctrl+C to stop)' -ForegroundColor Cyan
docker compose -f compose.local.yml logs --no-log-prefix --tail=$Tail -f api |
  ForEach-Object {
    $line = [string]$_
    if ($line -notmatch '"event":"api_request"') { return }
    try {
      # Access log never contains request bodies or invitation query strings.
      $entry = $line | ConvertFrom-Json
      if ($entry.status -ge 400) {
        $color = if ($entry.status -ge 500) { 'Red' } else { 'Yellow' }
        Write-Host ('[{0}] {1} {2} => {3} ({4} ms) Ref {5}' -f $entry.ts, $entry.method, $entry.route, $entry.status, $entry.duration_ms, $entry.request_id) -ForegroundColor $color
      }
    } catch { Write-Host $line }
  }
