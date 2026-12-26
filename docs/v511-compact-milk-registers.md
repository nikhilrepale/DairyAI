# v511 — compact milk registers

The owner and collector compact milk registers use a single monetary column
(rate · total), with a rupee symbol and one decimal place for display only.
Exact amounts, underlying readings, price calculations, and bill/export precision
are unchanged. Clicking a farmer opens the existing detailed record.

In review, the destructive action is on the left and confirm/send (or sale
approval) is on the right. Daily recent rows keep the delete control on the
left and the existing status ticks on the right. Existing version checks,
online/queue safety, and confirmation eligibility still control deletion.
The redundant completed/no-milk summary line is omitted; the progress detail
and no-milk functionality remain available.

The responsive entry/editor layout keeps the active input and save button
above a reduced keyboard-height viewport. The owner/collector transaction
handlers and billing logic are retained; no database migrations are required.
The PWA/backend release markers advance together to 511. The existing safe
update protocol and IndexedDB stores are unchanged.

Run `python scripts/ci/run-js.py` for JS regressions. For cross-version tests
set `DAIRYAI_PREVIOUS_FRONTENDS` to a clean v510 frontend directory. The actual
browser regression can be run with `CHROMIUM_PATH=/path/to/chromium python
frontend/tests/test_v511_compact_milk_browser.py`; set `DAIRYAI_SCREENSHOTS`
to save screenshots. Browser tests use synthetic data and simulated API
responses, not production banking or messaging.
