# v458: category-wise deduction recovery

Upgrade from v457 after taking a database backup. Run `alembic upgrade head`
from the backend before starting the updated application. Refresh installed
PWAs so the v458 frontend and service worker are active.

The owner can configure the recovery sequence in Settings (Deduction recovery
priority / कपात वसुली क्रम). The selected sequence applies to future settlements.
Priority applies between categories; within each category, the oldest unpaid
amount is recovered first. Default: legacy balance, cattle feed, advance
interest, advance instalment, anamat, litre reduction, application fee,
management, negative rate difference, other.

Only actual available credits are recovered. Each category has an actual
recovery and a closing amount outstanding. A loan row's closing balance
includes its overdue principal (not in addition to it). The interest row
contains unpaid interest only. Anamat is credited to savings only when
recovered. No new interest is charged on unpaid feed or unpaid interest.
A term cannot be finalized out of chronological order after a later term
was finalized. Earlier finalized snapshots are unchanged.

Example: milk earnings ₹2,000 and feed purchase ₹3,000 recover ₹2,000;
feed outstanding ₹1,000; payout ₹0. Next term milk earnings ₹2,500 and
new feed ₹500 recover older ₹1,000 first, then ₹500; payout ₹1,000;
feed outstanding ₹0. This assumes no competing higher-priority deductions.

Legacy negative balances are carried under a separate legacy category
without guessing their original deduction type. Do not downgrade after
finalizing v458 bills; restore the pre-upgrade backup instead.

Farmer web view and PDF use the same breakdown, including feed itemization
and milk column separators. Owner print PDF keeps two slips per A4 page
when both fit; longer statements may use a full page.
