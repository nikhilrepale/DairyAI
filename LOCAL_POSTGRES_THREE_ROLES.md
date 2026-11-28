# DairyAI: local PostgreSQL + three-role test first

This is an **overlay** for your existing repo's `backend/` + `frontend/` layout. It is not a production deployment. It does **not** connect to your GitHub automatically, alter a remote repository, or migrate your private SQLite file without your explicit command. Leave the existing business logic as-is for these tests.

## Before starting

1. Make your existing GitHub repository **private** in GitHub repository **Settings → General → Danger Zone → Change repository visibility**. If you ever committed API keys, JWT secrets or bank encryption keys while it was public, rotate them; changing visibility cannot undo public exposure.
2. Save a copy of your repo and your current database. Use a new branch: `git switch -c local-postgres-pilot`.
3. Install and start Docker Desktop on Windows (Linux containers enabled). You need Docker Compose v2. Nothing needs to be deployed to Render yet.
4. Copy the overlay files into your repository root, where `Dockerfile`, `backend/` and `frontend/` live. **Do not overwrite your existing `.gitignore`, `.dockerignore` or application source**. `Dockerfile.local.dockerignore` is specific to the local build. Confirm `.env` and `local-import/` are ignored using `git check-ignore .env local-import/dairyai.db` (add both patterns to your repo `.gitignore` if necessary). Check `git diff` before committing.

## Step A — Create local configuration in PowerShell

Run from your repo root:

```powershell
Copy-Item .env.local.example .env
python -c "import secrets; print('POSTGRES_PASSWORD='+secrets.token_hex(16)); print('JWT_SECRET_KEY='+secrets.token_urlsafe(48)); print('OTP_HASH_PEPPER='+secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print('BANK_DATA_KEY='+Fernet.generate_key().decode())"
```

Paste the four generated values over the placeholder lines in `.env`. They must never be pushed to Git. A URL-safe hexadecimal database password is required because it is embedded in `DATABASE_URL`. If cryptography isn't installed locally, generate the Fernet key with `docker run --rm python:3.11-slim sh -c "pip install -q cryptography && python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"`.

Start the local stack:

```powershell
docker compose -f compose.local.yml up -d --build
docker compose -f compose.local.yml ps
```

This runs **PostgreSQL 16** in Docker, exposed only to your machine at `127.0.0.1:5433`, and FastAPI at `http://localhost:8000`. PostgreSQL data remains in a named Docker volume. Development OTP codes are exposed only because the app is bound to loopback; do **not** expose these settings to other devices or the public internet.

## Step B — Choose exactly one migration path

### Path 1: Empty local database (recommended for first test)

```powershell
docker compose -f compose.local.yml exec api python -m scripts.create_pilot_schema
docker compose -f compose.local.yml exec api python -m scripts.create_pilot_schema --apply
docker compose -f compose.local.yml exec api python -m scripts.smoke_test --require-postgres
```

Create a new **separate platform admin and dairy owner**. This is interactive and asks for passwords (no values hardcoded):

```powershell
docker compose -f compose.local.yml exec api python -m scripts.bootstrap_pilot --dairy-code PILOT01 --dairy-name "Pilot Dairy" --owner-email owner@example.com --owner-name "Pilot Owner" --admin-email admin@example.com --admin-name "Platform Admin"
```

Use email addresses you control or distinct local test email addresses. Do not use real financial data for this smoke test.

### Path 2: Migrate an existing SQLite dairy database into local PostgreSQL

Choose this path **only if you have real local data you want to keep**. Never run it after bootstrap or other writes, because the destination must have no application records. The source must have the **exact current model schema**, otherwise the copier safely refuses. If it is an older SQLite version, migrate a COPY of that SQLite schema with your original Alembic migration history first.

1. **Stop the old local SQLite app**, back it up, and copy the stable SQLite file to `local-import/dairyai.db` in the repository root. Example with Python's safe SQLite backup API:

```powershell
New-Item -ItemType Directory -Force local-import | Out-Null
python -c "import sqlite3; a=sqlite3.connect('backend/dairyai.db'); b=sqlite3.connect('local-import/dairyai.db'); a.backup(b); b.close(); a.close()"
```

2. Start PostgreSQL and initialize the **empty** PostgreSQL schema as in Path 1 (but **do not run bootstrap_pilot**).
3. Preview the source-table row counts. The file is mounted read-only into the API container:

```powershell
docker compose -f compose.local.yml exec api python -m scripts.copy_sqlite_to_postgres --sqlite /mnt/local-import/dairyai.db
```

4. Only after checking the output and the backup, apply in a single PostgreSQL transaction:

```powershell
docker compose -f compose.local.yml exec api python -m scripts.copy_sqlite_to_postgres --sqlite /mnt/local-import/dairyai.db --execute --confirm EMPTY_DESTINATION
docker compose -f compose.local.yml exec api python -m scripts.smoke_test --require-postgres
```

This copier checks exact table/column compatibility, refuses a populated destination, copies rows in foreign-key order, updates numeric primary-key sequences, and verifies row counts. **A source SQLite database was not provided, so actual migration of your data remains untested until you run it.** You must additionally reconcile farmer counts, account access, ledger totals and opening balances against the backup.

5. If the SQLite database already contains your owner and dairy, use those credentials instead of creating duplicates. If there is no platform administrator yet, create one separately:

```powershell
docker compose -f compose.local.yml exec api python -m scripts.create_platform_admin --email admin@example.com --name "Platform Admin" --apply
```

Keep the **original `BANK_DATA_KEY`** if you are importing already-encrypted bank details. Using a new Fernet key would make the old fields unreadable.

## Step C — Verify database and the three applications

Open:

| Role | Local URL | Login |
|---|---|---|
| Your platform admin | http://localhost:8000/platform-admin/ | Admin email and password |
| Dairy owner (full app) | http://localhost:8000/ | Owner email and password |
| Owner milk-check grid | http://localhost:8000/ecosystem/owner.html | Same owner credentials |
| Milk collector | http://localhost:8000/ecosystem/collector.html | Phone + `PILOT01` + development OTP |
| API health | http://localhost:8000/api/ready | None |

The collector can only log in after a center exists, a collector account is registered and assigned to it, and a farmer belongs to that center. You can create those via the owner UI, or run the controlled smoke test below on the **disposable** `dairyai_local` DB.

### Automatic three-role, real-PostgreSQL smoke test

The following command prompts for the previously created owner and admin credentials. It creates **one uniquely named synthetic center, farmer, collector and milk entry**, and retries the same entry to confirm idempotency. It then checks that the owner sees that entry in the CHECK grid. It intentionally leaves those synthetic records in the local database so you can inspect the UIs.

```powershell
docker compose -f compose.local.yml exec api python -m scripts.local_three_role_smoke --apply --confirm LOCAL_PILOT
```

Expected summary: `PASS: admin login, owner login, tenant separation, center, farmer, collector OTP login, offline directory, idempotent milk save, owner CHECK visibility`.

For isolated tests (using SQLite test fixtures, not production data):

```powershell
docker compose -f compose.local.yml exec api python -m pytest -q tests/test_local_three_roles.py tests/test_chart_gemini_cache.py tests/test_migration_guard.py
```

For PostgreSQL directly in Windows, a DB client can connect to host `127.0.0.1`, port `5433`, DB `dairyai_local`, user `dairyai`, password from `.env`.

### Manual browser checks

- Admin: list the dairy, verify it shows the owner and farmer count; the admin must not be treated as a dairy owner.
- Owner: create a center, add a farmer, view the owner register, and review the synthetic milk entry under CHECK. Activate a rate chart before testing quality pricing.
- Collector: enter the development OTP shown on the collector login page, load the assigned center, confirm the farmer's roll number, and try saving a new morning/evening entry. Repeating an identical request should not create a duplicate.
- On **desktop Chrome at localhost**, exercise PWA offline drafts, reconnect and sync; test with an actual phone later over a **secure HTTPS** development origin. Do not expose `OTP_DEV_ECHO=1` on your LAN.
- Compare calculated rate/amount and 10-day settlement against your trusted manual records before any live financial use.

## Common commands

```powershell
# View app logs
docker compose -f compose.local.yml logs -f api

# Stop app, keeping PostgreSQL data
docker compose -f compose.local.yml down

# Run again later
docker compose -f compose.local.yml up -d

# Important: `down -v` DELETES the local database volume; never do this if the data matters.
```

## What was and wasn't tested during preparation

- **Passed:** 13 isolated regression tests (FastAPI endpoints, role isolation, OTP, collector offline bootstrap, idempotent collection, owner CHECK visibility, Gemini/rate-chart tests, and schema-copy guard logic).
- **Prepared, not executed here:** real PostgreSQL 16 Docker container startup, SQLite-to-PostgreSQL transfer, role smoke against a live local PostgreSQL instance, live phone/browser testing. Docker and PostgreSQL were unavailable in the execution environment. A headless browser attempt was blocked by the runtime network policy; no visual test is claimed.
- Original app limitations remain: photo scans currently retain original images by default; monthly pricing and bank-credit reconciliation are not implemented; PDF-assisted onboarding isn't implemented. These are outside the scope of this local PostgreSQL pilot.

## GitHub after the local test

Review all changed files with `git status` / `git diff`. Commit the overlay on your test branch, and push **only after your GitHub repository is private and no secrets are tracked**. You can then reuse the existing repo for Render deployment after your pilot passes.
