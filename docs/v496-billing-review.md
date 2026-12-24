# DairyAI v496 — billing review

Apply to the complete v495 tree. No server database migration, rule reset,
register rewrite or pending-outbox clearing is required.

- Settlement Excel is the review workspace. The three default financial
  columns are credits, deductions and net payable; expand to all columns.
  Direct milk margin uses approved, comparable purchase/sale records only.
- Open the selected term's purchase, sale or feed history to correct an entry.
  Back from a drill-down restores the billing term, search, columns and scroll.
  Amber warnings are advisory, based on historical quantities and quality.
  Milk purchase uses the existing three-day/10-litre threshold. Milk sales
  and feed use a five-record prior-day median, threefold and at least five
  units larger; 100 bags is also flagged. Warning queries are dairy-scoped.
- Farmer bills and payroll receipts can be previewed before finalization.
  Official full-term PDF and bank transfers require online finalized records.
  Bank Excel remains separately available after finalization; a download
  does not initiate a transfer.
- The separate finalized-bill IndexedDB has a 64 MiB soft JSON budget,
  further reduced when browser quota is tight, and prunes older terms
  on archive writes (90 days). Only opened finalized terms are cached.
  No locally queued entries or drafts are pruned by this archive. The
  existing read cache and app shell remain separate. A missing or evicted
  bill is retrieved online from its frozen snapshot.
  Browser eviction cannot be prevented; the server remains authoritative.
- Settings shows estimated origin storage usage and finalized archive size.
  Official PDFs are streamed/downloaded, not retained in the archive.
- Release contract keeps the API, shell, owner and collector update markers
  at 496. Existing safe-update checks continue protecting queued entries.
