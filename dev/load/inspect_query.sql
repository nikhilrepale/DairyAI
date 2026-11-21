-- Run inside the LOCAL TEST postgres database (after fixture seed), replace the farmer ID.
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, collection_date, shift, quantity_litres, state
FROM v3_milk_collections
WHERE dairy_id=1
  AND farmer_id=1
  AND collection_date >= CURRENT_DATE - INTERVAL '2 days'
ORDER BY collection_date DESC, id DESC
LIMIT 10;

EXPLAIN (ANALYZE, BUFFERS)
SELECT id, farmer_id, quantity_litres
FROM v3_milk_collections
WHERE dairy_id=1 AND collection_date=CURRENT_DATE AND state='RECEIVED'
ORDER BY id DESC
LIMIT 40;
