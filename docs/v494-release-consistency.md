# v494 — release consistency and existing-device update safety

## Incident and fix
v493's API and HTML/update manager reported release 493, while the worker
declared release 492. The readiness API rejected the shell, as designed.
Previously installed devices stayed on v492. The v493 hotfix aligned that
constant. This increment adds a repeatable single-command bump and fail-closed
production startup check.

## Every future increment
From the Git repository root, stamp the intended next release **once**:

    python backend/app/services/release_contract.py --set 495
    python backend/app/services/release_contract.py --check

The backend/app/observability.py RELEASE is authoritative. The command updates
the worker RELEASE and static-cache name, the PWA update manager RELEASE, and
all numeric versioned asset URLs and the release meta tag in shipped app pages.
It preserves original line endings. It does not rename feature-specific CSS/JS
classes or change database/API/offline schemas. New role/page entrypoints should
be added to the contract's PAGES/ROLE_PAGES.

Before generating a patch or deploying, run the check and the release tests,
then run the browser upgrade harness against the actual prior revision when a
working Chromium and Playwright are available:

    python -m pytest -q backend/tests/test_v494_release_contract.py
    node --test frontend/tests/test_v465_worker_coordination.cjs frontend/tests/test_v474_update_retry.cjs frontend/tests/test_v467_durable_update.cjs

In Render (RENDER=true) or DAIRYAI_ENV=production, the startup gate independently
aborts a mismatched or incomplete static deployment **before admin bootstrap**.
It also validates the existing required shell asset manifest; no database data
is modified by that check. The existing /api/version endpoint still checks the
migration graph and live database. After successful deployment verify
release/pwa_release match, shell_ready=true, schema_ready=true, and verify the
installed owner and collector UIs update on safe screens. The health endpoint
alone is not proof of correct release readiness.

## Automatic updates and data safety
The existing update manager checks on startup, reconnect, foreground/focus,
and at intervals, and retries when the verified shell is unavailable. It waits
until live role tabs approve activation and unfinished values are safely saved
or the user leaves the active editor. A suspended device or unknown/unsafe tab
can delay activation; reopening after saving is safe. It never clears local
storage or IndexedDB to make an update happen; the service worker only prunes
old static-shell caches. Existing owner/collector milk and feed queues, draft
keys, schema and request identities are unchanged. Data that exists only in an
unsaved input, device/OS eviction, or manual storage clearing cannot be
protected by this protocol.
