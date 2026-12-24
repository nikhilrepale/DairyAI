# DairyAI v489 — simple rule workspace

Incremental patch for **v488**, not a replacement archive. Apply at the project root after backing up the database and verifying the v488 baseline:

```sh
git apply --check DairyAI_v489_increment.patch
git apply DairyAI_v489_increment.patch
cd backend
alembic upgrade head
```

Expected schema head: `a48900000001`. Restart backend and deploy frontend together; `/api/version` should report 489 and schema/shell ready. Existing PWA update coordination and local outboxes are unchanged.

## Owner workflow

Management → कपात व नियम → नियम. The three main tabs are नियम, बिल नमुना, बाकी / वाटप. History, previous dairy-wide groups, bill presentation and the temporary support grant are under अधिक पर्याय. No previous group or rule is erased.

- **मूलभूत नियम निवडा:** select which common settings should appear in farmer profiles; select up to three columns for the mobile farmer list. Live, synthetic farmer-profile and list previews update as selection changes. On desktop all selected basic and active custom rule columns appear (horizontal scroll when needed). Save display options for the dairy. This is deliberately **not an accounting enable/disable switch**. Hidden rules and outstanding amounts continue as before. Use the original accounts/settings to change common financial policies.
- **नवीन नियम:** first name it and choose all farmers or selected farmers. Selected rules do not run until an owner assigns them. Choose the calculation in the next step. Litre loss shows the ratio; per-litre, fixed and percentage charge operators expose their own input. Optionally add named types, each with its own amount, ratio base or rate payout. For all-farmer types, explicitly choose the default type. For existing v488 scoped rules, legacy scope filters still apply. Advanced conditions and bill labels remain available.
- **बक्षीसचे ३ प्रकार:** regular, Diwali, no bonus. Choose BASE vs GROSS chart as in v488. For each farmer just select a named type. On a BASE ₹42 chart a ₹1.50 premium gives ₹43.50 regularly and ₹42 with ₹1.50/L reserved for Diwali; deferred is not a bill deduction. On a GROSS chart, the existing gross semantics are unchanged. This is a new configurable rate policy, not an automatic migration of the older Bakshis policy. Do not create a second policy for the same premium or litre loss.
- Save draft → preview a synthetic ten-day bill with any configured type → confirm approval. No milk, actual bill, ledger or message is created by preview.
- In the rule list, choose शेतकरी निवडा to assign the type to several farmers at once. Or open a farmer profile: the former दर व कपात tab is now नियम for owners. Milk species is on the information tab. The profile shows the rule-specific selection only, with individual detail fields when the owner chooses a custom amount/ratio. Selected standard fields are on demand under मूलभूत नियम; legacy Bakshis is one dropdown. A single profile save commits type selections and contact/bank changes in the same transaction. New farmer creation can also include the types. Managers retain their prior permissions and view.
- Onboarding: choose the basic profile rules and list columns first, then create new rule(s) or grant 7 days of support. Platform support may draft/preview; owner approves. This does not send a support ticket automatically.

## Accounting and compatibility

The typed evaluator resolves default rule, scoped rule-specific farmer type, then individual override on each entry date. Rule types are stored in immutable rule-version JSON with stable keys; assignment and overrides use the existing effective-dated tenant-scoped table. A farmer type does not change COW1/COW2, physical milk or other policies. Existing global groups/overrides continue unchanged unless explicitly edited. A missing assignment does not modify collection or settlement. Existing types cannot be removed from a published rule (rename or update their values); incompatible overrides block approval. Date guards protect finalized terms. Quantity calculation groups by both amount and base litres, avoiding combining different ratio segments. Rule-specific category choices and savings/quantity overrides are independent.

The only schema addition is nullable display preferences on `dairy_rule_access`; no migration of prior milk, payment or finalized-bill data. Directory display values are saved settings/as-of-today custom values, not settlement totals. Scope/quality-dependent policies are marked as conditional; a row is not a promise of a specific bill total. No register, approval, voiding or message-sending handler was rewritten. Rollback after applying real policy changes requires normal database backup/restore procedures.

## Verify before production

Run with the installed backend environment:

```sh
python -m pytest tests/test_v489_rule_types.py tests/test_v489_rule_workflow.py tests/test_v488_business_rules.py tests/test_v485_open_term_bakshis.py tests/test_v487_feed_register.py
```

From project root:

```sh
node --test frontend/tests/test_v489_rules.cjs frontend/tests/test_v487_register.cjs frontend/tests/test_v458_recovery.cjs frontend/tests/test_v457_clean_entry.cjs frontend/tests/test_v468_farmer_tabs.cjs frontend/tests/test_v469_people.cjs
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v488_rules_browser.py
```

Use a staging dairy to verify the base/gross chart scenario, legacy and configured policies, an opt-in farmer, a non-assigned farmer, laptop/mobile columns, same-term and scheduled changes, preview, finalized bill, and collector/owner register flows. Do not finalize real bills until the checks pass.
