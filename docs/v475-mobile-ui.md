# DairyAI v475 — mobile UI polish

Incremental patch against the delivered v474 baseline. This release adds **no
Alembic migration** and changes no offline queue schema, sync payload, payment
calculation, settlement, advance, or annual-bonus eligibility logic.

## Changes

- Square edge-to-edge, sticky green secondary-page header on owner and collector.
  Keep the header visible when the visual viewport shrinks. Consult its lower
  edge before scrolling focused fields into view.
- Owner historical register back arrow returns to the selected history list,
  then the history landing, using the same actions as the existing list controls.
  Existing dirty/durable-draft protection remains in effect.
- Larger mobile register and history text; previous two entries remain in the
  four-column person/litres/FAT/SNF layout. Selected shift history shows all
  six columns (including rate and amount) and scrolls vertically. Preserve
  numeric-exact roll search and the existing entry/approval semantics.
- Seven readable farmer-directory rows, with financial columns and WhatsApp
  action on owner, and centre-scoped basic directory on collector.
- Keep Marathi typing suggestions inline at the current text field, never
  floating over search or numeric entry. Name transcription and the local
  English/Marathi switch remain available.
- Full-width payout-method selector, larger annual-bonus/payment tabs,
  non-overlapping annual distribution action and larger report metrics.
- Bump all app-shell version markers and cache keys to 475; retain the v474
  safe update algorithm.

## Review / verification

Synthetic dairy fixtures in real Chromium; no production dairy or external
messages. A 360×800 CSS-pixel mobile viewport and 360×390 reduced viewport
were used to inspect register editing. Actual Android IME behavior still
needs a physical-device smoke test; the resized viewport is not an image of
a physical Android keyboard.

Commands (from repo root; set CHROMIUM_PATH for local browser if necessary):

    node --test frontend/tests/*.cjs frontend/tests/marathi-typing-v319.test.js
    python frontend/tests/test_v471_owner_register_browser.py
    python frontend/tests/test_v471_register_browser.py
    python frontend/tests/test_v475_mobile_typing_browser.py
    OLD_FRONTEND=/path/to/v474/frontend python frontend/tests/test_v474_browser_upgrade.py

Backend regression commands from backend/ (with project dependencies installed):

    python -m pytest -q tests/test_v474_deployment_ready.py tests/test_v473_annual_bakshis.py tests/test_v472_bakshis.py tests/test_v471_register_workflows.py tests/test_v468_profile_settlement_isolation.py tests/test_v466_daily_safety.py
    DAIRYAI_PREVIOUS_SOURCES=/path/to/v471:/path/to/v474 python -m pytest -q tests/test_v465_upgrade_replay.py

Use the same migration/startup deployment procedure as v474. Before accepting
the build, compare /api/version with the loaded application release. Do not
clear browser storage to force an update; allow an active edit to finish and
the v474 update guard to proceed.
