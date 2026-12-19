# DairyAI v433 — account recovery, centres and referral presentation

Apply to v432. No database schema migration, new indexes, billing-rule
changes or additional infrastructure are required by this release.

## Farmer session and existing installed PWA

- Explicit logout immediately hides account data, clears the scoped local
  session and revokes the server refresh session when reachable. A persistent
  non-secret marker prevents the old cookie from silently signing the farmer
  back in. A failed server request is reported accurately; it is not a
  confirmed remote logout. If the session expires, show link recovery rather
  than a raw 401 or a retry loop. Temporary server/network failures can be
  retried.
- The owner issues another private farmer link by the existing workflow.
  New links activate at `/farmer/activate?invite=...`; old
  `/onboarding/join.html?invite=...` links remain supported. Existing
  single-use/expiry/role checks are unchanged. The new invitation page is
  not itself an installable app and activation returns to `/farmer/`.
- The existing farmer manifest ID, start URL and scope are unchanged.
  Keep the installed icon; update the service worker in place. Do not ask
  returning farmers to install again. On a device where the browser's
  app container does not share cookies with WhatsApp's browser, copy the
  unopened new link, open the existing farmer app, expand
  “नवीन लिंक मिळाली आहे?” and paste it there.
- The WhatsApp recovery contact uses the dairy's configured public contact
  phone when available; otherwise the farmer can use the WhatsApp contact
  chooser or contact their dairy directly.
- Same origin is important, including hostname and scheme. Browser profiles
  and separately installed copies may have isolated storage. A PWA cannot
  delete existing OS home-screen shortcuts, merge different browser profiles
  or guarantee an OS/browser-specific installation dialog will never occur.
  Do not change the farmer manifest ID to fix an icon or login issue.

## Collection centres

The owner directory shows centre code/name and active farmer/collector
membership counts rather than ambiguous milk-checking counters. Open a
centre to edit its name/code or view its assigned people; existing role and
tenant checks apply. Counts use grouped queries and do not load all farmer
records or add database indexes.

## Referral page

The public link has separate owner and farmer tabs, clear example service
fees, a farmer-count slider, an estimated cash cost breakdown and an
expandable assumptions section. The example WhatsApp cost is the supplied
quote of 50,000 messages for ₹5,000; it is not a guaranteed provider tariff.
The farmer's possible discrepancy is an illustration, not a promised saving.

Optional Render environment variables (public advertising prices only):

| Variable | Default |
| --- | --- |
| DAIRYAI_PUBLIC_OWNER_TERM_FEE | 100.00 |
| DAIRYAI_PUBLIC_FARMER_TERM_FEE | 0.67 |

Owner monthly example assumes three bill terms. The values do not change
settlements, actual configured fees, farmer balances, referral discounts or
private pricing. Verify them against your commercial offer before sharing.
The existing `DAIRYAI_REFERRAL_CONTACT` setting, when valid, provides the
WhatsApp demo/contact action.

## Deploy and test on Render staging

1. Apply the incremental v433 patch to a clean v432 checkout, commit and push
   to the staging branch. No new Alembic revision.
2. Open an existing installed v432 farmer app while online. Let the service
   worker update and reopen; do not clear storage or uninstall. Check bills
   and farmer data before logout.
3. Logout, reopen the same icon, and confirm the recovery screen. Verify
   a fresh owner-issued link restores the same farmer account. Repeat via
   the pasted-link option, using a fresh single-use invitation. Check that a
   reused/expired link fails safely, and that no new icon is requested.
4. Check airplane mode/temporary API unavailability versus an expired
   session, and verify owner/collector sessions still work.
5. In owner management, open a centre, confirm assigned counts, edit its
   name/code, and view assigned farmers/collectors. Confirm cross-tenant
   access is denied.
6. Open a referral link in mobile and desktop browsers. Switch tabs, adjust
   the slider/assumptions and verify the published fees and totals. Check the
   owner referral status and existing admin completion workflow.

## Test commands

From the checkout root (use the project's existing test dependencies):

```sh
(cd backend && DATABASE_URL=sqlite:///:memory: python -m pytest -q tests)
node --test $(find tests frontend/tests -maxdepth 1 -name '*.cjs' -print | sort) frontend/tests/marathi-typing-v319.test.js frontend/tests/test_print_bills.js
python -m pytest -q tests/test_backup_v429.py
python frontend/tests/test_v430_workflows_browser.py
```

The browser smoke script requires Playwright Chromium. A physical Android
PWA test is still necessary to verify browser/OS integration and installed
icon behavior; Node tests exercise the app's JavaScript and FastAPI tests
exercise actual invitation/session endpoints in the test database. No live
Render or phone validation is claimed.
