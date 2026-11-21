# DairyAI V3.22 — fix edited demo CSV and seed DC1/CC1 in one command

This is an **add-only compatibility patch** for projects where V3.20 and the V3.19-after-V3.20 compatibility patch are installed. You **do not** reapply V3.19, V3.20 or V3.21. It adds `backend/scripts/fix_dc1_demo_nikhil_v322.py` and tests; it does **not** patch your edited CSV or replace `setup_dc1_cc1_demo.py`.

## What caused the error?

The V3.21 `repair_dc1_demo_phones.py` contains a literal expectation that `DEMO-NIKHIL` is `8830481920`. If you edit its CSV entry to the requested `8805926634`, it exits with `Demo phone numbers in CSV were modified; review them before proceeding`.

This replacement one-command workflow reads the existing CSV, changes **only** the `DEMO-NIKHIL` phone to **8805926634** (and confirms the name `Nikhil Repale`), backs up the CSV if changed, resolves eligible conflicting farmer phone assignments in DC1, and runs the existing V3.20 demo bootstrap. `DEMO-02` stays at **7020444988**. The 55 photographed roll codes are unchanged.

## Steps on Windows PowerShell

Your recent prompt shows you are inside `...\DairyAI_V2\backend`. Apply the patch from **one directory above**:

```powershell
cd ..
git apply --check .\DairyAI_V3_22_DC1_Nikhil_Phone_and_Seed_Once.patch
git apply .\DairyAI_V3_22_DC1_Nikhil_Phone_and_Seed_Once.patch
cd backend
```

Ensure `backend/.env` uses the **development database** you intend to demonstrate, and contains:

```dotenv
DAIRYAI_ENV=development
OTP_DEV_ECHO=1
```

Your usual `DATABASE_URL`, `JWT_SECRET_KEY`, and `OTP_HASH_PEPPER` still need to be configured. **Back up the database** before modifying anything. The script prints the SQLAlchemy database URL with its password hidden. If the URL points to an unexpected database, stop.

Preview the changes without writing anything:

```powershell
py scripts/fix_dc1_demo_nikhil_v322.py
```

After checking which roll, if any, currently holds either demo phone number, perform the one-command setup:

```powershell
py scripts/fix_dc1_demo_nikhil_v322.py --apply --confirm DC1/CC1
```

This both repairs the demo phones and invokes `setup_dc1_cc1_demo.py` internally, so you do **not** have to run the old repair script or the setup script separately. To skip creating sample milk records, add `--no-activity`.

To inspect the imported data again:

```powershell
py scripts/setup_dc1_cc1_demo.py --report
```

Or export all CC1 farmers to a local CSV:

```powershell
py scripts/setup_dc1_cc1_demo.py --report --export-csv .\dc1_cc1_farmer_report.csv
```

### Where to open the interfaces

- Owner: `http://localhost:8000/` or `http://localhost:8000/ecosystem/owner.html`
- Farmer list: `http://localhost:8000/ecosystem/farmers.html`
- Collector: `http://localhost:8000/ecosystem/collector.html`
- Farmer login: `http://localhost:8000/ecosystem/farmer.html` (DC1; Nikhil **8805926634**, second demo **7020444988**)

## Safeguards and expected behavior

- The patch **does not modify your original CSV by Git**, so local CSV edits will not cause a Git merge error. On `--apply`, it preserves your other CSV edits and creates a timestamped CSV backup if it changes Nikhil's phone or name.
- A phone assigned to a different DC1 farmer may be released **only with** development mode and `--confirm DC1/CC1`. The original farmer is **not deleted**, and its milk and financial history is not moved to a demo farmer. Its previous farmer login, if any, is revoked.
- If `DEMO-NIKHIL` already exists with an old login, the script revokes that login and provisions a separate new OTP login for **8805926634**. Any old sessions must log in again.
- An owner, collector, platform-admin, user from another dairy, or ambiguous phone holder **cannot be automatically reassigned**. The script stops instead of impersonating them.
- Missing roll farmers are created. Existing records are skipped, not overwritten. Existing rolls without a center are linked to CC1; farmers already assigned to another center are reported but **not moved**. Missing master profiles for CC1 rolls may be created with placeholder category from the CSV.
- The number of created farmers can be lower than 57 because DC1 is not empty. The target seed file contains 55 photographed roll codes and 2 demo codes. No real FAT/SNF or financial settlements are fabricated; V3.20 can create clearly marked sample milk quantities and in-app notices.
- Use only on an authorized private development database. Real push notifications while the app is closed remain outside this patch.

## Testing evidence

The focused V3.22, V3.20, V3.19, and V3.21 integration tests pass against an isolated SQLite database. Test data does not modify your actual DC1 database. These checks cannot guarantee successful deployment with uninspected local DB changes.
