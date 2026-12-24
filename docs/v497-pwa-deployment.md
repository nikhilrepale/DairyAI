# v497 — PWA release recovery

Root cause of v496 being stuck at v495: the new finalized bill archive script
was present in the repository and required by the worker, but FastAPI never
served GET /finalized-bills.js (HTTP 404). The manifest verified files on disk,
not route availability. The failed staging correctly retained the older
offline shell and its data. Also, platform-admin and invitation pages could
veto activation despite having no role update coordinator.

v497 exposes the missing static script and verifies required HTTP route
coverage at production startup and in /api/version. Known network-only
administration/onboarding tabs no longer vote in role update activation.
Unsaved role edits still veto the update. No database migration, device data
reset, service-worker unregister, or IndexedDB deletion is required.

Before every deployment, from repository root:

    python backend/app/services/release_contract.py --check
    cd backend
    python -m pytest -q tests/test_v497_served_shell.py tests/test_v494_release_contract.py tests/test_v474_deployment_ready.py

The HTTP test GETs every required shell asset and each versioned JS/CSS URL;
the response digest must match the server's manifest. It does not merely
verify local files.

After deploying, check /api/version: release and pwa_release should agree,
shell_ready and schema_ready should be true, and shell_missing_routes should
be empty. /finalized-bills.js must return JavaScript with HTTP 200.
When online, return the owner/collector to a safe screen and allow the app
to update automatically. If desired use the existing update-check action.
Do not clear app/site data; offline entries may be queued locally.
