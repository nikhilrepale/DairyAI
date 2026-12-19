[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][ValidateSet('smoke','steady','rush','offline-sync','dashboard','reports','spike','endurance','verification')][string]$Scenario,
  [Parameter(Mandatory=$true)][string]$BaseUrl,
  [string]$TenantConfigPath,
  [switch]$StagingConfirmed,
  [switch]$Prometheus
)
$ErrorActionPreference='Stop'
try { $targetUri=[uri]$BaseUrl } catch { throw 'Set -BaseUrl to the HTTPS staging origin.' }
if ($targetUri.Scheme -ne 'https' -or $targetUri.AbsolutePath -ne '/' -or $targetUri.Query -or $targetUri.Fragment -or $targetUri.UserInfo -or $targetUri.IsLoopback -or $targetUri.Host -match '(^localhost$|\.localhost$)') { throw 'BaseUrl must be a public HTTPS staging origin with no credentials, path, query or fragment.' }
if (-not $StagingConfirmed) { throw 'Pass -StagingConfirmed after verifying this URL is an isolated staging deployment.' }
if (-not $env:PRODUCTION_URL) { throw 'Set PRODUCTION_URL so the safety gate can compare targets.' }
try { $productionUri=[uri]$env:PRODUCTION_URL } catch { throw 'PRODUCTION_URL must be the production HTTPS origin.' }
if ($productionUri.Scheme -ne 'https' -or $productionUri.AbsolutePath -ne '/' -or $productionUri.Query -or $productionUri.Fragment -or $productionUri.UserInfo -or $targetUri.Host -ieq $productionUri.Host) { throw 'Refusing to run against PRODUCTION_URL or a non-HTTPS production configuration.' }
if ($TenantConfigPath) {
  try { $tenantJson=Get-Content -LiteralPath $TenantConfigPath -Raw; $tenantData=ConvertFrom-Json -InputObject $tenantJson }
  catch { throw 'TenantConfigPath must point to a readable JSON array.' }
  $tenantCount=@($tenantData).Count
  if ($tenantCount -notin @(1,3,5,10,20,50)) { throw 'TenantConfigPath must contain 1, 3, 5, 10, 20, or 50 tenant entries.' }
  if (@($tenantData.dairy_code | Select-Object -Unique).Count -ne $tenantCount) { throw 'TenantConfigPath must contain unique dairy_code values.' }
  foreach ($tenant in $tenantData) {
    $farmerIds=@($tenant.farmer_ids)
    if ($tenant.owner_token -notmatch '^[^.]+\.[^.]+\.[^.]+$' -or
        @($tenant.collector_tokens).Count -lt 2 -or
        @($tenant.collector_tokens | Where-Object { $_ -notmatch '^[^.]+\.[^.]+\.[^.]+$' }).Count -gt 0 -or
        $tenant.farmer_token -notmatch '^[^.]+\.[^.]+\.[^.]+$' -or
        $farmerIds.Count -lt 100 -or
        @($farmerIds | Select-Object -Unique).Count -ne $farmerIds.Count -or
        [int]$tenant.farmer_id -notin @($farmerIds | ForEach-Object { [int]$_ })) {
      throw 'Every tenant needs JWTs for owner, two collectors and farmer, plus 100 unique farmer IDs including farmer_id.'
    }
    if ($Scenario -eq 'reports' -and [int]$tenant.billing_period_id -lt 1) {
      throw 'Reports requires a finalized billing_period_id for every tenant in TenantConfigPath.'
    }
  }
  $env:LOAD_TEST_TENANTS=$tenantJson
}
if (-not (Get-Command k6 -ErrorAction SilentlyContinue)) { throw 'Grafana k6 is not installed or not on PATH.' }
$env:BASE_URL=$targetUri.GetLeftPart([System.UriPartial]::Authority); $env:STAGING_CONFIRM='I_UNDERSTAND'
$script=Join-Path $PSScriptRoot "scenarios/$Scenario.js"
$outDir=Join-Path $PSScriptRoot 'results'; New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$stamp=Get-Date -Format 'yyyyMMdd-HHmmss'; $summary=Join-Path $outDir "$Scenario-$stamp-summary.json"
$raw=Join-Path $outDir "$Scenario-$stamp.json"
$env:K6_SUMMARY_TREND_STATS='avg,med,p(90),p(95),p(99),max'
$env:K6_SYSTEM_TAGS='status,method,name,scenario,expected_response,error,error_code'
$env:K6_PROMETHEUS_RW_TREND_STATS='p(95),p(99),avg,max'
# Use the CLI tag syntax, not the version-dependent K6_TAGS env map syntax.
Remove-Item Env:K6_TAGS -ErrorAction SilentlyContinue
$tag="testid=$Scenario-$stamp"
if ($Prometheus) {
  if (-not $env:K6_PROMETHEUS_RW_SERVER_URL) { $env:K6_PROMETHEUS_RW_SERVER_URL='http://localhost:9090/api/v1/write' }
  k6 run --tag $tag --summary-export $summary --out experimental-prometheus-rw $script
} else { k6 run --tag $tag --summary-export $summary --out "json=$raw" $script }
$k6Exit=$LASTEXITCODE
$validationExit=1
if (Test-Path -LiteralPath $summary) {
  python (Join-Path $PSScriptRoot 'scripts/validate-results.py') $summary
  $validationExit=$LASTEXITCODE
}
if ($k6Exit -ne 0 -or $validationExit -ne 0) { throw "Load test or result validation failed (k6=$k6Exit, validation=$validationExit). Summary: $summary" }
