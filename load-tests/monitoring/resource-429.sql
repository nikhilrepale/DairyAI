-- Read-only snapshots. Run sparingly on staging/production as a privileged
-- observer, not from API health. Never print query text or parameter values.
SELECT pg_database_size(current_database()) AS database_bytes;
SELECT state, count(*) FROM pg_stat_activity WHERE datname=current_database() GROUP BY state;
SELECT numbackends, xact_commit, xact_rollback, blks_read, blks_hit,
       temp_files, temp_bytes, deadlocks
FROM pg_stat_database WHERE datname=current_database();
SELECT relname, n_live_tup, n_dead_tup, seq_scan, idx_scan
FROM pg_stat_user_tables
WHERE relname IN ('v3_milk_collections','milk_sync_receipts','report_jobs','customer_bills','ledger_entries');
-- If pg_stat_statements is already available, query its aggregate timing by
-- queryid only; don't enable extensions or new indexes without approval.
-- SELECT queryid,calls,mean_exec_time,total_exec_time FROM pg_stat_statements ORDER BY total_exec_time DESC LIMIT 15;
