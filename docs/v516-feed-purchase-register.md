# v516 — phased cattle-feed purchases

## Owner flow
1. Purchase & stock → purchase register. Date is at the top; choose a dealer and
   feed type using the shared arrow-key chooser. Quantity, buy rate and sell
   rate follow. Enter, right at the end of the sale-rate field, or down saves
   a local draft row and returns to feed type. Previous rows fade. The draft
   count and amount update locally; no payment or inventory posting occurs yet.
2. Review: rows are grouped by dealer and date. Delete is the left-most column.
   Product, quantity and rates are editable in their cells. One confirmation
   posts all valid groups atomically, with a receipt for each group.
3. Confirmed receipt: see total, paid and due/credit. Make an optional separate
   cash/UPI/bank payment now or later. Multiple receipts can be selected and
   revisited from purchase history. The existing dealer account ledger remains
   available for general payments and opening balances.

Draft edits are saved per device/account/dairy. Ambiguous network responses
retain the original request ID and payload for explicit retry. No draft is
treated as received stock before server acknowledgement. A stale tab is blocked
from overwriting an observed newer draft. A v514 in-flight purchase is recovered
using its original API and original payment, not converted/reposted.

Confirmed corrections are inline with a single shared **Save changes** action.
The new stock receipt records the precise inventory and cost snapshot at arrival.
An unchanged latest arrival can be corrected or voided atomically. If a later
stock transaction or rate change already occurred, the row is locked to avoid
rewriting historical sale cost/stock; reconcile inventory instead. Actual dealer
payments remain recorded even when a purchase is voided; any excess is credit.
Legacy v514 receipts lack exact historical selling-rate snapshots and retain
their existing cancellation path in history.

## Deployment
Incremental from v515 (including all its fixes). No database migration, new
database tables, outbox changes, or clearing of application storage. Existing
milk, feed sales, billing, and notification endpoints are unchanged. Release
markers for all PWA roles are stamped to 516 together.

## Retest
- `python backend/app/services/release_contract.py --check`
- `cd backend && python -m pytest tests/test_v516_purchase_register.py tests/test_v513_feed_accounts.py tests/test_v514_live_receipts.py`
- `NODE_PATH="$PWD/scripts/ci/node_modules" node --test frontend/tests/test_v516_purchase_register.cjs`
- `CHROMIUM_PATH=/path/to/chromium DAIRYAI_SCREENSHOTS=/tmp/v516-views python frontend/tests/test_v516_purchase_browser.py`

The browser acceptance uses a fixture dairy and makes no real payments or sends
messages. It covers actual owner screens at 390px and 1280px, left-delete,
inline editing, confirmation, partial payment and document-width checks.
