# DairyAI: local pilot rebaseline for a NEW EMPTY PostgreSQL database only.
# Preserves old migrations outside Alembic's active versions directory.
# Does not delete database data, reset volumes, or modify environment secrets.
param([switch]$Apply)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$compose = 'compose.local.yml'
$versions = Join-Path $root 'backend\migrations\versions'
$initialName = '0001_initial_initial_dairyai_schema.py'
$initialPath = Join-Path $versions $initialName
$archive = Join-Path $root 'backend\legacy_migrations_before_postgres_baseline'

if (-not (Test-Path $compose)) { throw 'Run this script from the DairyAI repository root (beside compose.local.yml).' }
if (-not (Test-Path $initialPath)) { throw "Expected baseline revision is missing: $initialPath" }

Write-Host 'Checking the local PostgreSQL database before changing migration files...' -ForegroundColor Cyan
$rawCount = & docker compose -f $compose exec -T postgres psql -U dairyai -d dairyai_local -Atqc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'"
if ($LASTEXITCODE -ne 0) { throw 'Could not read PostgreSQL table count. No files have been moved.' }
$countText = ($rawCount | Out-String).Trim()
$count = 0
if (-not [int]::TryParse($countText, [ref]$count)) { throw "Unexpected PostgreSQL response: $countText" }
if ($count -ne 0) {
    throw "Found $count tables in public. This tool is ONLY for a fresh empty pilot DB. No files have been moved. Do not drop tables."
}

$legacy = @(Get-ChildItem -LiteralPath $versions -File -Filter '*.py' |
    Where-Object { $_.Name -ne $initialName -and $_.Name -ne '__init__.py' })
Write-Host "Empty PostgreSQL verified. Legacy migration scripts to archive: $($legacy.Count)" -ForegroundColor Green
$legacy | ForEach-Object { Write-Host "  $($_.Name)" }
if (-not $Apply) {
    Write-Host 'DRY RUN: nothing changed. Re-run with -Apply after reviewing the list.' -ForegroundColor Yellow
    exit 0
}
if ($legacy.Count -eq 0) { throw 'No legacy migrations found; inspect Alembic heads manually before proceeding.' }
if (Test-Path $archive) { throw "Archive directory already exists: $archive. Inspect it before proceeding." }

& docker compose -f $compose stop api
if ($LASTEXITCODE -ne 0) { throw 'Unable to stop the API container; migrations have not been moved.' }
New-Item -ItemType Directory -Path $archive | Out-Null
foreach ($file in $legacy) {
    Move-Item -LiteralPath $file.FullName -Destination (Join-Path $archive $file.Name)
}
Write-Host "Legacy revisions preserved in: $archive" -ForegroundColor Green
Write-Host 'Rebuilding API image using cached dependency layers...' -ForegroundColor Cyan
& docker compose -f $compose build api
if ($LASTEXITCODE -ne 0) { throw 'Docker build failed. Archive remains preserved; fix the build before migration.' }

$headLines = @(& docker compose -f $compose run --rm --no-deps --entrypoint alembic api -c alembic.ini heads)
if ($LASTEXITCODE -ne 0) { throw 'Unable to inspect Alembic heads after rebaseline.' }
$heads = @($headLines | Where-Object { $_ -match '^\s*\S+\s+\(head\)\s*$' })
$heads | ForEach-Object { Write-Host "Alembic: $_" }
if ($heads.Count -ne 1 -or $heads[0] -notmatch '^\s*0001_initial\s+\(head\)\s*$') {
    throw 'Alembic still has an unexpected revision graph. Stopping BEFORE database migration.'
}

Write-Host 'Applying the single baseline to the EMPTY PostgreSQL database...' -ForegroundColor Cyan
& docker compose -f $compose run --rm --no-deps --entrypoint alembic api -c alembic.ini upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Alembic upgrade failed. Inspect the exception; do not reset the database.' }

$finalRaw = & docker compose -f $compose exec -T postgres psql -U dairyai -d dairyai_local -Atqc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'"
if ($LASTEXITCODE -ne 0) { throw 'Migration ran, but table-count verification failed.' }
$finalText = ($finalRaw | Out-String).Trim()
Write-Host "Public PostgreSQL tables after migration: $finalText" -ForegroundColor Green
if ($finalText -ne '61') { throw 'Unexpected table count; API was left stopped. Inspect the migration result before continuing.' }

& docker compose -f $compose up -d api
if ($LASTEXITCODE -ne 0) { throw 'Migration completed, but FastAPI did not start. Inspect docker compose logs api.' }
Write-Host 'Done. Run: docker compose -f compose.local.yml ps' -ForegroundColor Green
Write-Host 'Before committing, review git status and keep the legacy migrations archived.'
