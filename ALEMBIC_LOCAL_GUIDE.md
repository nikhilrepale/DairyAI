# DairyAI — Versioned PostgreSQL schema migrations (Alembic)

This is the Python/SQLAlchemy counterpart to Spring Boot Flyway/Liquibase.
The repository includes **migration 0001_initial** with explicit CREATE TABLE,
constraint and index operations for the **60 SQLAlchemy model tables**.
Alembic tracks the applied revision in `public.alembic_version` (61 total tables).

## 1. First run — EMPTY PostgreSQL database

From the existing Git repo root, run:

```powershell
docker compose -f compose.local.yml up -d --build
docker compose -f compose.local.yml logs --tail=60 api
```

The `api` Docker entrypoint first runs `alembic -c alembic.ini upgrade head`, and
only then starts Uvicorn. If migration fails, FastAPI never starts. Do not run
`create_pilot_schema` anymore for new databases.

Verify:

```powershell
docker compose -f compose.local.yml exec api alembic -c alembic.ini current
docker compose -f compose.local.yml exec postgres psql -U dairyai -d dairyai_local -c "SELECT version_num FROM alembic_version;"
docker compose -f compose.local.yml exec postgres psql -U dairyai -d dairyai_local -c "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public';"
docker compose -f compose.local.yml exec postgres psql -U dairyai -d dairyai_local -c "SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name;"
```

Expected: `0001_initial`, and **61 public tables** (60 application tables +
`alembic_version`). This does not create any dairy or administrator accounts.

## 2. Existing PostgreSQL schema created with `create_pilot_schema`

**Do not let the new startup migration run against existing unstamped tables!**
Back up your PostgreSQL volume/data first. If the existing schema was created
using the exact same models and contains rows, no data copy is needed.

After applying this patch and building the image, start **only postgres**:

```powershell
docker compose -f compose.local.yml up -d postgres
docker compose -f compose.local.yml build api
docker compose -f compose.local.yml run --rm --no-deps --entrypoint python api -m scripts.verify_alembic_baseline
```

If (and **only** if) this reports `VERIFIED` and you have a verified backup:

```powershell
docker compose -f compose.local.yml run --rm --no-deps --entrypoint alembic api -c alembic.ini stamp 0001_initial
docker compose -f compose.local.yml up -d api
```

`stamp` records the revision; it **does not create or change** business tables.
If the check reports a schema mismatch, stop and investigate; don't force
`stamp head` or drop the database. For old SQLite->PostgreSQL import, apply
schema migrations to an EMPTY PostgreSQL DB first, then run your guarded copier.

## 3. Create your accounts — pick ONE path

A) **Empty DB / first dairy + two new distinct accounts**:

```powershell
docker compose -f compose.local.yml exec api python -m scripts.bootstrap_pilot --dairy-code DAIRY001 --dairy-name "My First Dairy" --owner-email owner@example.com --owner-name "Owner Name" --admin-email admin@example.com --admin-name "Your Name"
```

The command prompts for strong, separate passwords. Replace all names/emails.
Admin signs in at `http://localhost:8000/platform-admin/` and owner at
`http://localhost:8000/`.

B) **Already migrated a dairy & owner from SQLite, but need an admin**:

```powershell
docker compose -f compose.local.yml exec api python -m scripts.create_platform_admin --email admin@example.com --name "Your Name"
docker compose -f compose.local.yml exec api python -m scripts.create_platform_admin --email admin@example.com --name "Your Name" --apply
```

The first command is a dry run. It refuses a duplicate user and keeps existing
owner records intact. Do **not** run the fresh-db bootstrap on populated data.

## 4. Subsequent releases — versioned migrations

After editing models, from `backend/` with a DB at the latest revision:

```powershell
alembic -c alembic.ini revision --autogenerate -m "add farmer verification field"
```

**Review the generated migration before committing it.** On an environment
with suitable DB credentials, run `alembic -c alembic.ini upgrade head`, or
let the single-instance Docker entrypoint perform that step at startup.
Alembic executes only pending revisions. Never edit an already-applied revision.

See history/status:

```powershell
docker compose -f compose.local.yml exec api alembic -c alembic.ini history
docker compose -f compose.local.yml exec api alembic -c alembic.ini current
```

This startup pattern is for **one API instance**. Before introducing multiple
replicas, run Alembic exactly once as a deployment/release job to avoid concurrent
DDL. In production, always back up data before new revisions, review generated
SQL, and explicitly design data backfills. Avoid automatic downgrade for financial
records. The present implementation has not been validated against a running
PostgreSQL server in this environment, so verify it on local Docker before use.
