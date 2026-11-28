# DairyAI local-pilot migration-history repair for a database ALREADY at 0001_initial.
# Dry-run by default. Runs only if public has exactly 61 tables AND
# alembic_version contains exactly one revision: 0001_initial.
# Makes a pg_dump backup; does NOT drop tables, reset volumes, or stamp revisions.
# Run from anywhere; save this file to your DairyAI repository root.
param([switch]$Apply)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$compose = 'compose.local.yml'
$versions = Join-Path $root 'backend\migrations\versions'
$baseline = '0001_initial_initial_dairyai_schema.py'

if (-not (Test-Path $compose)) { throw 'Place this script in your DairyAI repo root next to compose.local.yml.' }
if (-not (Test-Path (Join-Path $versions $baseline))) { throw 'The 0001_initial revision file is missing.' }

Write-Host 'Reading PostgreSQL schema and Alembic version (no changes yet)...' -ForegroundColor Cyan
$rawTables = & docker compose -f $compose exec -T postgres psql -U dairyai -d dairyai_local -Atqc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'"
if ($LASTEXITCODE -ne 0) { throw 'Cannot query the PostgreSQL table count.' }
$tables = ($rawTables | Out-String).Trim()
if ($tables -ne '61') { throw "Database has $tables tables, not 61. DO NOT use this local-pilot repair; inspect schema first." }

$rawRegclass = & docker compose -f $compose exec -T postgres psql -U dairyai -d dairyai_local -Atqc "SELECT COALESCE(to_regclass('public.alembic_version')::text, '')"
$regclass = ($rawRegclass | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or -not $regclass) { throw 'alembic_version missing. DO NOT stamp or archive migrations.' }
$rawVersion = & docker compose -f $compose exec -T postgres psql -U dairyai -d dairyai_local -Atqc 'SELECT version_num FROM public.alembic_version ORDER BY version_num'
if ($LASTEXITCODE -ne 0) { throw 'Cannot query Alembic version.' }
$versionsInDb = @($rawVersion | ForEach-Object { [string]$_ } | Where-Object { $_.Trim() -ne '' })
if ($versionsInDb.Count -ne 1 -or $versionsInDb[0].Trim() -ne '0001_initial') {
    throw "Database revisions are [$($versionsInDb -join ', ')], not exactly 0001_initial. STOP; do not archive migration files."
}

$legacyFiles = @(Get-ChildItem -LiteralPath $versions -File -Filter '*.py' | Where-Object {
    $_.Name -ne $baseline -and $_.Name -ne '__init__.py'
})
Write-Host 'Confirmed: 61 public tables; Alembic revision = 0001_initial.' -ForegroundColor Green
Write-Host "Other active migration files: $($legacyFiles.Count)"
$legacyFiles | ForEach-Object { Write-Host " - $($_.Name)" }
if ($legacyFiles.Count -eq 0) { throw 'No unrelated migration files found. Check why Alembic still reports multiple heads.' }
if (-not $Apply) {
    Write-Host 'DRY RUN ONLY. If these are older branches not used by this PostgreSQL DB, rerun with -Apply.' -ForegroundColor Yellow
    exit 0
}

# Make an actual binary PostgreSQL backup before touching the migration files.
$ts = Get-Date -Format 'yyyyMMdd_HHmmss'
$backupName = "dairyai_before_heads_repair_${ts}.dump"
$backupDir = Join-Path $root 'local-import'
if (-not (Test-Path $backupDir)) { New-Item -ItemType Directory -Path $backupDir | Out-Null }
$backupPath = Join-Path $backupDir $backupName
$containerId = ((& docker compose -f $compose ps -q postgres) | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or -not $containerId) { throw 'Could not find PostgreSQL container for backup.' }
Write-Host 'Creating local PostgreSQL backup...' -ForegroundColor Cyan
& docker compose -f $compose exec -T postgres pg_dump -U dairyai -d dairyai_local -Fc -f "/tmp/$backupName"
if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed; no migration files moved.' }
& docker cp "${containerId}:/tmp/$backupName" $backupPath
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $backupPath) -or (Get-Item $backupPath).Length -lt 1024) {
    throw 'Could not verify the backup; no migration files moved.'
}
Write-Host "Backup saved: $backupPath (do not commit this file)" -ForegroundColor Green

& docker compose -f $compose stop api
if ($LASTEXITCODE -ne 0) { throw 'Could not stop API; no migration files moved.' }
$archive = Join-Path $root "backend\legacy_migrations_before_postgres_baseline_$ts"
New-Item -ItemType Directory -Path $archive | Out-Null
foreach ($file in $legacyFiles) {
    Move-Item -LiteralPath $file.FullName -Destination (Join-Path $archive $file.Name)
}
Write-Host "Archived legacy migration files at $archive" -ForegroundColor Green
Write-Host 'Rebuilding API image; cached dependencies should be reused...' -ForegroundColor Cyan
& docker compose -f $compose build api
if ($LASTEXITCODE -ne 0) { throw 'Build failed. Existing database and backup are unchanged; inspect the Docker build.' }

$headsOut = @(& docker compose -f $compose run --rm --no-deps --entrypoint alembic api -c alembic.ini heads)
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect heads in rebuilt image.' }
$heads = @($headsOut | Where-Object { $_ -match '^\s*\S+\s+\(head\)\s*$' })
if ($heads.Count -ne 1 -or $heads[0] -notmatch '^\s*0001_initial\s+\(head\)\s*$') {
    throw "Still unexpected heads: $($headsOut -join '; '); API remains stopped."
}

# This should be a no-op because the DB version is already 0001_initial.
& docker compose -f $compose run --rm --no-deps --entrypoint alembic api -c alembic.ini upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Alembic upgrade failed; API remains stopped. DO NOT reset the database.' }
& docker compose -f $compose up -d api
if ($LASTEXITCODE -ne 0) { throw 'FastAPI did not start; check docker compose logs api.' }
Write-Host 'Repair completed. Your PostgreSQL records and 61 tables were preserved.' -ForegroundColor Green
Write-Host 'Next: docker compose -f compose.local.yml logs --tail=50 api'
Write-Host 'Review the archived legacy revisions before any production release.'
