# DairyAI V3.19 prerequisites AFTER V3.20 (DC1 / CC1)

This patch is **not** the old V3.19 patch. It is rebased for a project which has
already applied V3.20 and has the frontend files uploaded on Nov 14, 2026.

## What is included

- `backend/scripts/seed_register_farmers.py` — the script imported by existing V3.20 setup.
- `backend/data/register_farmers_seed.csv` — 55 photographed roll IDs plus 2 separate demo farmers.
- `backend/data/register_roll_review.csv` — unresolved handwritten numbers; no guessing.
- `frontend/ecosystem/marathi-typing.js` — local transliteration for supported text fields.
- Script references in the currently uploaded owner, collector, entries, farmer, and farmers HTML,
  plus the root UI; service-worker cache version update.
- Backend seed tests and frontend typing tests.

The current `frontend/ecosystem/app.js` **already implements farmer phone OTP sign-in**;
this patch deliberately leaves it unchanged to avoid overwriting your newer login.
The existing V3.20 `backend/scripts/setup_dc1_cc1_demo.py` is also unchanged.

## Apply (repo root, PowerShell)

    git status --short
    git apply --check .\DairyAI_V3_19_AFTER_V3_20_Missing_Prerequisites.patch
    git apply .\DairyAI_V3_19_AFTER_V3_20_Missing_Prerequisites.patch

Do not reapply the original V3.19 or V3.20 patches. If `git apply --check`
fails, your local files differ from the uploaded snapshot; do not use `--force`,
`--reject` or `--3way` blindly. Share the failed filename and hunk.

## DC1/CC1 demo (PostgreSQL or existing configured DATABASE_URL)

Before seeding, back up DC1 data, and ensure DC1 and CC1 are active.
In `backend/.env`, for a LOCAL, PRIVATE development database ONLY:

    DAIRYAI_ENV=development
    OTP_DEV_ECHO=1

Keep existing JWT_SECRET_KEY (>=32 random chars) and a distinct OTP_HASH_PEPPER
(>=32 random chars). `load_dotenv(..., override=False)` means IDE environment
variables can override `.env`.

Preview only:

    python backend/scripts/setup_dc1_cc1_demo.py

Apply missing farmers, the two demo OTP identities, an assigned collector,
illustrative milk collections, and in-app notices:

    python backend/scripts/setup_dc1_cc1_demo.py --apply

View all CC1 farmers:

    python backend/scripts/setup_dc1_cc1_demo.py --report

Export (use new filename if rerunning):

    python backend/scripts/setup_dc1_cc1_demo.py --report --export-csv .\dc1_cc1_demo_report.csv

The seed is idempotent, adds missing farmers, and does **not** delete or overwrite
existing farmer profiles or financial transactions. Counts depend on existing DC1 data.
Unconfirmed roll 56 is deliberately not included. Inspect the review CSV.
The two demo phones are 8830481920 (Nikhil Repale, DEMO-NIKHIL)
and 7020444988 (Demo Farmer 2, DEMO-02). Use `--apply` only on a private demo DB.

## Open pages (run Uvicorn first)

- Main owner dashboard: `http://localhost:8000/`
- Owner quality checking: `http://localhost:8000/ecosystem/owner.html`
- Farmer management: `http://localhost:8000/ecosystem/farmers.html`
- Collector: `http://localhost:8000/ecosystem/collector.html`
- Farmer: `http://localhost:8000/ecosystem/farmer.html`

Log in to the collector with V3.20's `dc1-demo-collector@example.invalid`
and its **generated or configured** password. Collector mobile OTP is an alternative
if an OTP collector has been separately provisioned. For farmer test login, enter
one of the demo phones, dairy code DC1 if prompted, then use the development OTP.
Production OTP requires an external SMS delivery configuration.

The current notification experience is **in-app**. Outbox events are saved but
closed-app push delivery is not yet implemented; don't demo it as working Web Push.

## Marathi typing

With Marathi mode selected, English phonetic typing in recognized text fields
is converted locally (e.g. Nikhil Repale -> निखिल रेपाळे).
Phone numbers, roll IDs, passwords, email and financial fields are excluded.
Conversion is approximate and user-editable. Hard refresh after updating the
service worker (`Ctrl+Shift+R`), or close/reopen the installed PWA.

## Run checks from repo root

    $env:PYTHONPATH='backend'
    python -m pytest -q backend/tests/test_seed_farmers_marathi_v319.py backend/tests/test_dc1_cc1_demo_v320.py
    node frontend/tests/marathi-typing-v319.test.js

Note: the Git-apply test validates the exact uploaded source snapshot with V3.20,
not unseen local edits or production database connectivity. No database migration
is included."
