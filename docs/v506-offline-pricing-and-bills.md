# DairyAI v506 — release notes and verification
Apply on v505 **including the v505 test hotfix**. No schema migration; no
existing financial record or IndexedDB queue is rewritten. Release markers
are stamped together via release_contract.py.

## Bills
Owner, farmer and printable statements use a signed credit/debit column and
a separate outstanding column. Only the final payable/outstanding totals
are displayed. Legacy negative payable is displayed as zero and the
recorded shortfall contributes to outstanding (never added twice to an
existing carry-forward amount). Modern allocation and finalization totals
remain unchanged, including loan principal balances. Interest remains in
other deductions in the farmer-facing projection. Applicable line items and
the complete morning/evening milk register remain visible. Normal compact
PDFs pair two complete 10/11-day statements on A4 portrait; unusual long
statements retain all rows with more pages.

## Local pricing
GET /api/v3/register/pricing-cache: owner/manager or assigned-center
collector, current purchase/sale cow/buffalo charts and current-term
effective-dated farmer rate adjustments. GET /api/v3/farmer/rate-chart:
verified farmer only, current farmer-facing rates and benchmark. No bank
data, authentication secrets, historical rate-chart collection or bills in
this cache. Preview arithmetic uses integer 1/10000-unit rates and
ROUND_HALF_UP money calculation. Server save/approval revalidates all
entries. A historical correction must match its original chart and frozen
pricing basis; if not available, use online verification. Stale offline
figures are estimates and not authority for final payment.

Separate IndexedDB database dairyai-current-pricing, schema 1, bundles
store, scope by app/dairy/account/device or collector center. One latest
bundle per scope; atomic replacement; at most 2 MiB serialized payload
across cached scopes (browser's actual disk overhead varies). Old scopes
may be evicted; pending records, drafts, snapshots, sessions and service
worker data are never deleted by this cache. No background accumulation of
chart versions. In-memory current bundle, coalesced refresh at most once
per two minutes for routine calls, refresh on app resume/reconnect and
publication changes. In the absence of a valid cached chart/rule interval,
show verification pending offline and allow existing draft/queue behavior.
Large installations beyond bundle capacity retain online pricing.

Farmer home has a compact chart button; rates available offline after the
first successful download. Chart changes continue the existing atomic
notice/outbox mechanism and include the old/new benchmark, signed change,
effective date and timing. Future charts not displayed as active before
their effective date. Live push still requires existing notification
configuration; server outbox unchanged.

## Release checks
Run python backend/app/services/release_contract.py --check.
Run python scripts/ci/run-js.py (with previous frontend trees for upgrade
tests) and backend pytest in the normal Linux production test environment.
Run real device/PWA smoke tests before production deployment. Existing
payment, register, settlement, messaging and sync endpoints remain in
place. Do not clear site data as part of the update.
