# DairyAI local PostgreSQL migration-history correction.
# Only for the database that has both historical Alembic heads applied:
# b86d21a73232 and c9130b1a711d (and NOT 0001_initial).
# Does not delete tables, stamp revisions, reset volumes or touch credentials.
# Default: read-only dry run. Pass -Apply to back up and repair.
param([switch]$Apply)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$compose = 'compose.local.yml'
$versionsDir = Join-Path $root 'backend\migrations\versions'
$unusedBaseline = Join-Path $versionsDir '0001_initial_initial_dairyai_schema.py'
$mergeId = 'd8f022f0c001'
$mergeFile = Join-Path $versionsDir "${mergeId}_merge_applied_legacy_heads.py"
$expectedVersions = @('b86d21a73232', 'c9130b1a711d')

if (-not (Test-Path (Join-Path $root $compose))) { throw 'Put this script in the repository root beside compose.local.yml.' }
if (-not (Test-Path $unusedBaseline)) { throw 'Unused 0001_initial baseline file is missing; inspect your migrations before continuing.' }
if (Test-Path $mergeFile) { throw 'Merge revision file already exists; do not rerun this repair. Inspect migrations first.' }
foreach ($id in $expectedVersions) {
    $matches = @(Get-ChildItem -LiteralPath $versionsDir -File -Filter "${id}*.py")
    if ($matches.Count -ne 1) { throw "Expected precisely one migration for $id, found $($matches.Count)." }
}

Write-Host 'Checking local PostgreSQL (read-only checks)...' -ForegroundColor Cyan
$rawCount = & docker compose -f $compose exec -T postgres psql -U dairyai -d dairyai_local -Atqc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'"
if ($LASTEXITCODE -ne 0) { throw 'Could not check PostgreSQL tables.' }
$count = ($rawCount | Out-String).Trim()
if ($count -ne '61') { throw "Found $count public tables, expected 61. Stop: inspect the schema manually." }

$rawVersions = @(& docker compose -f $compose exec -T postgres psql -U dairyai -d dairyai_local -Atqc 'SELECT version_num FROM public.alembic_version ORDER BY version_num')
if ($LASTEXITCODE -ne 0) { throw 'Could not check applied Alembic versions.' }
$dbVersions = @($rawVersions | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ -ne '' })
if (($dbVersions -join ',') -ne ($expectedVersions -join ',')) {
    throw "Applied revisions are [$($dbVersions -join ', ')]. Expected exactly [$($expectedVersions -join ', ')]. No files changed."
}

Write-Host 'Confirmed: 61 tables and BOTH original migration branches already applied.' -ForegroundColor Green
Write-Host 'The 0001_initial baseline is unused and must be archived outside Alembic versions.' -ForegroundColor Yellow
Write-Host 'The new merge revision will have NO SQL operations (only consolidate revision tracking).'
if (-not $Apply) {
    Write-Host 'DRY RUN ONLY. Run again with -Apply when ready.' -ForegroundColor Cyan
    exit 0
}

# Stop the restarting web server. A PostgreSQL dump is mandatory before touching the migration graph.
& docker compose -f $compose stop api
if ($LASTEXITCODE -ne 0) { throw 'Could not stop API; no files changed.' }
$ts = Get-Date -Format 'yyyyMMdd_HHmmss'
$backupDir = Join-Path $root 'local-import'
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
$backupName = "dairyai_before_merging_applied_heads_${ts}.dump"
$backupPath = Join-Path $backupDir $backupName
$pgContainerId = ((& docker compose -f $compose ps -q postgres) | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or -not $pgContainerId) { throw 'PostgreSQL container not found; no files changed.' }
Write-Host 'Backing up the complete PostgreSQL database...' -ForegroundColor Cyan
& docker compose -f $compose exec -T postgres pg_dump -U dairyai -d dairyai_local -Fc -f "/tmp/$backupName"
if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed; no migration files changed.' }
& docker cp "${pgContainerId}:/tmp/$backupName" $backupPath
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $backupPath)) { throw 'Backup copy failed; no migration files changed.' }
if ((Get-Item $backupPath).Length -lt 1024) { throw 'Backup looks unexpectedly small; no migration files changed.' }
Write-Host "Verified backup at: $backupPath" -ForegroundColor Green
Write-Host 'Do not commit local-import/*.dump to Git.' -ForegroundColor Yellow

# Archive ONLY the unrelated initial migration (never archive the already-applied migrations).
$archiveDir = Join-Path $root "backend\unused_initial_baseline_archive_$ts"
New-Item -ItemType Directory -Path $archiveDir -ErrorAction Stop | Out-Null
Move-Item -LiteralPath $unusedBaseline -Destination (Join-Path $archiveDir (Split-Path -Leaf $unusedBaseline)) -ErrorAction Stop
Write-Host "Archived unused baseline: $archiveDir" -ForegroundColor Green

$mergeSource = @'
"""Merge already-applied DairyAI legacy Alembic branches.

Revision ID: d8f022f0c001
Revises: b86d21a73232, c9130b1a711d

Both parents were already present in alembic_version. This migration
contains no DDL and must not recreate any existing tables.
"""
revision = 'd8f022f0c001'
down_revision = ('b86d21a73232', 'c9130b1a711d')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
'@
Set-Content -LiteralPath $mergeFile -Value $mergeSource -Encoding UTF8 -ErrorAction Stop
Write-Host "Wrote safe, empty merge revision: $mergeFile" -ForegroundColor Green

Write-Host 'Rebuilding the API image so Alembic sees the corrected revision graph...' -ForegroundColor Cyan
& docker compose -f $compose build api
if ($LASTEXITCODE -ne 0) { throw 'Docker build failed. DB unchanged; fix build, then inspect migration files.' }
$headOutput = @(& docker compose -f $compose run --rm --no-deps --entrypoint alembic api -c alembic.ini heads)
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect new Alembic heads. DB unchanged.' }
$headLines = @($headOutput | Where-Object { $_ -match '\(head\)' })
if ($headLines.Count -ne 1 -or $headLines[0] -notmatch '^\s*d8f022f0c001\s+\(head\)\s*$') {
    throw "Expected exactly one merged head, found: $($headOutput -join '; '). Database unchanged; API stopped."
}
Write-Host 'Single Alembic head verified. Applying no-DDL merge revision...' -ForegroundColor Cyan
& docker compose -f $compose run --rm --no-deps --entrypoint alembic api -c alembic.ini upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Alembic merge failed. Do not stamp/reset the database; inspect the traceback.' }

$afterVersionsRaw = @(& docker compose -f $compose exec -T postgres psql -U dairyai -d dairyai_local -Atqc 'SELECT version_num FROM public.alembic_version ORDER BY version_num')
if ($LASTEXITCODE -ne 0) { throw 'Cannot verify database versions after merge.' }
$afterVersions = @($afterVersionsRaw | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ -ne '' })
if ($afterVersions.Count -ne 1 -or $afterVersions[0] -ne $mergeId) {
    throw "Unexpected database Alembic state: [$($afterVersions -join ', ')]. Do not run stamp."
}
$afterCount = ((& docker compose -f $compose exec -T postgres psql -U dairyai -d dairyai_local -Atqc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'") | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $afterCount -ne '61') { throw "Unexpected table count after merge: $afterCount. API remains stopped." }
Write-Host 'Validated: one applied merge revision and all 61 original tables retained.' -ForegroundColor Green
& docker compose -f $compose up -d api
if ($LASTEXITCODE -ne 0) { throw 'FastAPI could not be started; inspect logs. Database migration is complete.' }
Write-Host 'Done. Check: docker compose -f compose.local.yml ps' -ForegroundColor Green
Write-Host 'Then: docker compose -f compose.local.yml logs --tail=40 api'
Write-Host 'Keep the dump and archived initial migration until the pilot is validated.'
