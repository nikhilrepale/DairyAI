# Check the running image; never print secrets or invitation tokens.
param([string]$PublicUrl = "")
$ErrorActionPreference = "Stop"
Write-Host "Local backend release:" -ForegroundColor Cyan
try { $local = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/version' -TimeoutSec 12; $local | ConvertTo-Json -Depth 5 }
catch { Write-Warning "Local /api/version failed: $($_.Exception.Message)" }
if ($PublicUrl) {
  Write-Host "Public backend release:" -ForegroundColor Cyan
  try { $public = Invoke-RestMethod -Uri ($PublicUrl.TrimEnd('/') + '/api/version') -TimeoutSec 12; $public | ConvertTo-Json -Depth 5 }
  catch { Write-Warning "Public /api/version failed: $($_.Exception.Message)" }
}
Write-Host "Backend routes (code only; not account data):" -ForegroundColor Cyan
docker compose -f compose.local.yml exec -T api python -c "from app.main import app; print('\n'.join(sorted(r.path for r in app.routes if 'collector-otp/password-login' in r.path or 'invite/activate' in r.path)))"
Write-Host "Feature flags passed to running container:" -ForegroundColor Cyan
docker compose -f compose.local.yml exec -T api python -c "import os; print('FARMER_MAGIC_LINK_ENABLED='+os.getenv('FARMER_MAGIC_LINK_ENABLED','0')); print('COLLECTOR_OTP_ENABLED='+os.getenv('COLLECTOR_OTP_ENABLED','0')); print('PUBLIC_APP_BASE_URL configured='+str(bool(os.getenv('PUBLIC_APP_BASE_URL')))); print('DAIRYAI_API_LOG_REQUESTS='+os.getenv('DAIRYAI_API_LOG_REQUESTS','errors'))"
Write-Host "If collector.html still displays OTP, its installed PWA/browser may have an older cached script. Do not clear site data before backing up unsynced milk drafts." -ForegroundColor Yellow
