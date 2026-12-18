# DairyAI v432 — test reliability, following v431

This incremental maintenance release is based on the v431 register workflows release.
It does not change the production authentication policy, milk pricing, settlement,
bank export, balance calculations, offline queue implementation or database schema.

## Failure assessment

The reproduced v431 backend run had **225 passing / 40 failing** tests. The reproduced
Node suite had **80 passing / 32 failing** tests. Most failures were compatibility
drift between older tests and the current application contracts, not production
regressions. In particular:

- Invitation/PIN is now the default for staff and private invitations for farmers.
  Legacy SMS tests must explicitly opt in to the legacy endpoints using a scoped
  fixture; defaults continue to reject SMS starts. A previously owner-supplied
  collector password is not automatically activated. Account-kind isolation
  permits separate farmer and collector accounts with the same number without
  transferring access to either role.
- Collector access tokens need the current credential fingerprint. Durable batch
  receipts mean retrying an acknowledged correction returns its original result.
- Test requests for obsolete owner review, term ledger and PWA routes now use the
  existing current API paths. They still assert changes, permissions, audit
  records, notification behavior, and rejection of finalized/stale edits.
- Gemini recognition already sends the actual generation request without an
  additional model metadata GET; realistic mocked HTTP responses validate the
  one-request behavior and refusal to retry an invalid key. No live OCR calls.
- Frontend tests now model durable enqueue, acknowledgement, retry/backoff,
  scoped cache, current login/activation fields, three primary collector work
  tabs, mobile owner Management navigation, historical finalized farmer bills,
  and authenticated report downloads. They do not restore retired UI flows.
- A shared release contract checks the current frontend/backend release and
  worker cache naming instead of making each new release fail assertions
  against historical release numbers.
- Demo seed assertions match the reviewed seed file. The old CSV migration test
  still deliberately uses its historical input so the legacy migration remains
  covered.

## Actual fixes outside regression tests

1. `backend/scripts/local_three_role_smoke.py`: a development-only smoke
   run now creates a collector, issues a private invite, activates a randomly
   generated valid PIN and logs in before testing offline bootstrap and
   idempotent collection. It no longer relies on an ignored owner password.
2. `backend/scripts/repair_dc1_demo_phones.py`: the reviewed demo-phone guard
   now matches the current seed file. The repair is safe to re-run once correct
   farmer logins already exist, and explicitly refuses multiple role accounts
   sharing the number rather than throwing an ambiguous query exception.
   Existing development-only and explicit confirmation guards remain in place.
   Never use this repair utility against production.

The only other runtime changes are v432 release metadata/cache-busting markers.

## Apply

From the repository root on the **v431** source:

```sh
git status --short
git apply --check /path/to/DairyAI_patch_432_test_reliability.patch
git apply --index /path/to/DairyAI_patch_432_test_reliability.patch
git commit -m "DairyAI v432: correct regression coverage and dev smoke tools"
git push
```

There is no new Alembic migration, DB index, environment setting, secret,
production dependency or Render plan requirement. Use the normal deploy.
Do not enable SMS OTP on your deployed instance for these tests.

## Repeat the regression checks

Use a disposable local environment, not a live Render database. Install the
existing backend requirements and test requirements in a clean virtualenv:

```sh
cd backend
python -m pip install -r requirements.txt -r requirements-dev.txt
DATABASE_URL=sqlite:///:memory: python -m pytest -q tests
cd ..
```

Frontend (Node; install the existing test-only IndexedDB emulator outside
the source tree or in a disposable directory):

```sh
npm install --prefix /tmp/dairyai-test-deps --no-save fake-indexeddb@6.2.9
NODE_PATH=/tmp/dairyai-test-deps/node_modules node --test $(find tests frontend/tests -maxdepth 1 -name '*.cjs' -print | sort)
NODE_PATH=/tmp/dairyai-test-deps/node_modules node --test frontend/tests/marathi-typing-v319.test.js frontend/tests/test_print_bills.js
python -m pytest -q tests/test_backup_v429.py
```

Windows PowerShell from the project root after installing test dependencies:

```powershell
npm install --prefix "$env:TEMP/dairyai-test-deps" --no-save fake-indexeddb@6.2.9
$env:NODE_PATH = "$env:TEMP/dairyai-test-deps/node_modules"
$tests = @(Get-ChildItem tests,frontend/tests -File -Filter *.cjs | ForEach-Object FullName)
node --test $tests
node --test frontend/tests/marathi-typing-v319.test.js frontend/tests/test_print_bills.js
```

## Test evidence and boundaries

The original 112 Node checks and two additional legacy JS checks passed (114/114).
The five backup-script unit tests passed. Backend and JS tests use isolated
fixtures, SQLite, simulated browser/IndexedDB or mocked providers, not a connected
production or staging database. Results are not a substitute for real
PostgreSQL concurrency, Android device, Firebase, WhatsApp, live OCR, real R2
restore or Render capacity tests. Existing deprecation warnings are not errors.

### Backend results

- Full in-progress regression run: **265 passed, 1 failed**. The single failure
  was collected before the final edit to the collector self-change fixture:
  it tried an old password in a PIN-enrolled account.
- Final targeted run of the demo repair, private invitation/password/PIN and
  three-role smoke suites: **14 passed**, including that failed test and the
  three newly added security/repair cases.
- Final patch collects 269 backend tests. The full 269-test suite was not run
  again end to end after the last fixture edit. All cases in the original
  failure set were covered by passing focused or full-run results.
- Clean v431 worktree: patch applies successfully and source bytes match.
- Syntax checks passed. Live browser test unavailable because the installed
  Chromium launcher has no Chromium executable.
