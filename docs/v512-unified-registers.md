# v512 – Compact daily registers and sale/advance history

Apply the incremental patch to v511, then run the usual backend migrations and
deploy the complete frontend and backend together. The new migration
`a51200000001` only adds the dairy-scoped buyer directory; it does not rewrite
milk dispatches, finalized bills, farmer identities or message records.

- Daily milk purchase and sale show up to three recent entries, without a repeated
  "previous two" heading; the latest row is visually strongest. Feed recents follow
  the same convention.
- Rate (₹/litre) and total (₹) are aligned side by side inside one financial cell;
  the total is bold. Displayed numeric measurements use one decimal; existing
  precise rates, calculation, payment data and server-side settlement precision are
  unchanged.
- Review has a narrow delete target on the left, farmer/buyer identity and values
  in the middle, and send/approve on the right. Sale review excludes already
  approved records; they remain available in term history.
- Buyers have a distinct search/select, previous/next and add workflow. The buyer
  list is scoped to the dairy; historical names are included without rewriting old
  records. Adding a name alone does not create financial entries.
- Sale history has term navigation, buyer/date views and inline correction. Owner
  editing uses existing pricing preview, optimistic version checks and sale
  cancellation endpoints; collectors retain pending/returned-only edit rights.
- Advance term history displays actual movements, not empty date placeholders;
  cash repayments and non-cash bill deductions remain distinct in totals.
- All PWA release markers advance to 512; existing offline stores/session/update
  safety and messaging logic remain in place.

## Verification
`NODE_PATH=scripts/ci/node_modules node --test frontend/tests/*.cjs tests/*.cjs`
`python frontend/tests/test_v511_compact_milk_browser.py`
(requires Playwright and Chromium; can set CHROMIUM_PATH; fixture APIs only).
`pytest backend/tests/test_v512_milk_buyers.py` in the standard Linux backend environment.

Run the full backend regression suite and migration check on a staging copy of the
real database before production rollout. No user-side cache clearing is required
by this patch.
