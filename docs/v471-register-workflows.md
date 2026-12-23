# DairyAI v471 — register workflows

Base: supplied v470 source. This change does not add an Alembic revision,
change the IndexedDB database version, delete pending records, or change
the offline write protocol. The rollout uses the existing safe service-worker
update policy.

## User workflow

- Owner: Milk entry is still roll-first; all records is a separate date/farmer
  picker. Select a day and shift or a farmer, then view saved values, search
  an exact roll (including Devanagari digits), or tap a row to edit. The
  day register returns to roll lookup on Save & next; farmer register
  advances to the next editable date for that shift. Saved rows retain rates,
  amounts and the previous two entries in context. Existing owner correction
  and review/send semantics remain in the backend.
- Collector: milk entry, feed, all records, and centre farmers are accessible
  directly. His directory is scoped to the assigned centre and has seven
  farmers per page, basic creation and existing-farmer WhatsApp invitation.
  Date/shift and farmer-term history display actual values; owner-approved
  or other-collector records cannot be edited. The collector still cannot
  reverse feed sales or modify confirmed owner entries.
- Historic day lists are readable without exposing a grid of editable inputs.
  Directory and history pages show seven records per page. Secondary headers
  are square and full width on mobile; rates and amounts do not require
  horizontal scrolling in the milk register.
- Sale history is grouped by date/shift, while feed retains date/farmer
  filters and paging. Existing today-only milk-sale edit restriction remains.

## Offline safety

Existing pending, draft, feed-pending and recovery stores are preserved.
The new snapshot fields are additive. A late acknowledgement/GET cannot
replace a newer owner-approved cached row. An offline conflicting correction
is not silently overwritten or deleted: the server refuses the update, the
local item remains available for review/backup, and confirmed values remain
authoritative. The same identity and receipt protocol continue to be used.
A collector's full farmer-term history is an online read; previously cached
date/shift history and durable local records remain accessible offline.

## Verification

- Node frontend regressions: 262 passed, 2 skipped.
- Targeted backend regression run: 51 passed, 1 skipped, 3 failed. All three
  failures also reproduced against the unmodified v470 source:
  `test_bootstrap_auth_scope_and_partial_batch` (old immediate-notification
  expectation), `test_live_register_totals_include_more_than_visible_rows`,
  and `test_sale_reprice_and_void`. Their behavior is not modified to satisfy
  legacy expectations. The new v471 permission/history tests passed.
- Chromium responsive tests: existing v470 owner navigation and new v471
  owner and collector register tests passed with synthetic API data and
  real IndexedDB. The collector test includes late-acknowledgement handling.
  Render production, physical Android device keyboards and real WhatsApp/push
  delivery were not exercised.

Apply from the v470 repository root with `git apply --check <patch>` and
`git apply <patch>`. Deploy backend and frontend together; existing v470
clients continue to use the same write endpoints until background refresh.
