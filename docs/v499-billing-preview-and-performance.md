# DairyAI v499 — forest-green home and billing review

Incremental update for v498 (the separately issued v498 rate-chart hotfix is a prerequisite for that fix; v499 does not reapply it). No SQL migration, IndexedDB version change, or user-data reset is required.

## Owner workflow

- Forest-green Option A dashboard, with the existing shortcuts, pending counts and daily milk margin. Collector uses the same palette without changing collection/register workflows.
- Farmer and employee billing each offer PDF review and Payment Excel. The separate Hishob Excel navigation is removed; the original settlement Excel backend remains compatible.
- PDF review has roll/name search, previous/next bill, anomalous-payment filter, and the term's milk margin for farmer bills. Draft detail is fetched on demand; finalized bills can be downloaded individually or together. Corrections and pending review preserve the selected term and PDF-review state on Back.
- Finalization still requires the server's existing reconciliation, fee, permissions and pending-entry checks. The UI confirms totals and asks whether collectors have synced; finalization is a server action, never an offline action. Unfinalized bank previews are estimates and cannot be downloaded as payment files.
- Finalized Payment Excel previews display 25 rows per page, with roll/name search and all 19 bank columns available inside a horizontally scrollable container. The full export is not filtered by the preview page or search. Existing bank validation, account masking, export permissions and duplicate-payment warning remain in place. Downloading is not payment submission.
- Farmer Kapat editing is aligned and annual interest can be edited; blank means the dairy's default. Legacy per-term overrides are not silently converted. The farmer-facing receipt groups advance interest into Other deductions, including older cached receipts, while the accounting ledger and advance history retain the individual accounting amounts.

## Performance and storage

The compact billing index contains comparison and monetary totals but excludes milk-line and full receipt arrays. The single-farmer draft details are computed using the same settlement service. Frozen snapshots are still the source of truth for finalized details. Large list queries use batching; a separate per-worker admission slot bounds concurrent heavy previews (busy requests receive the existing retry response). PDF layout materializes flowables page by page, but the completed PDF is still buffered under the existing report job limits. Existing report and synchronization admission controls are unchanged.

The separate finalized-bills IndexedDB archive keeps the same database/store/version. It stores a compact term index and previously opened individual frozen receipts (4 MiB index limit, 2 MiB per receipt, 64 MiB archive soft cap, 90-day pruning when new archive writes occur, and a lower budget when storage is limited). Older full-term archives remain readable. Archive eviction never touches the durable outbox, drafts, acknowledgements, or actual server bill records. An uncached frozen receipt requires connectivity; bank details are not persisted as offline archive data. The existing scoped, bounded read cache and service-worker versioned static assets remain separate.

Backend, service worker, update coordinator and all HTML bootstrap release markers are v499. The existing coordinated reload/unsaved-entry safeguards remain intact. No new deletion/reset path for offline entries was introduced.

## Verification

Run release marker validation:
`python backend/app/services/release_contract.py --check`

Run backend regression tests from backend/ (including test_v499_billing_preview.py, test_v495_documents_and_kapat.py, test_v496_review.py, test_v498_farmer_and_comparison.py, test_v497_served_shell.py, test_v446_bill_layout.py and test_bank_preview_v326.py). Register tests may be run in isolated pytest processes to avoid older fixture module-reload interference.

Run frontend Node tests, including test_v499_archive.cjs (uses fake-indexeddb, already used by other offline tests). Browser regression: `DAIRYAI_CHROMIUM=/path/to/chromium python frontend/tests/test_v495_documents_browser.py` with Playwright. The isolated fixture exercises mobile and desktop, 60 farmers/25-row pages, draft/finalized views, PDF search, bank columns and payroll preview.

These are sandbox regression tests, not production traffic/load benchmarks. Measure server RSS, response time and concurrency with representative dairy sizes before scaling limits. Browser storage availability varies and a PWA cannot guarantee that the browser will never reclaim disposable cache data; pending entries must still be synced regularly.
