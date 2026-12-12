# v423 monitoring

Import `dairyai-423.json` in Grafana (Dashboards > New > Import), selecting the existing Prometheus-compatible data source receiving DairyAI OTLP metrics. Keep existing OTEL_EXPORTER_OTLP_ENDPOINT and OTEL_EXPORTER_OTLP_HEADERS on Render; do not commit credentials. Deploy backend and frontend. No migration required.

Select Last 30 minutes and generate normal authenticated test traffic. Verify metric names in Explore; OTLP translation settings can change suffixes. The dashboard assumes the metric names used by the existing DairyAI dashboard. Empty latency panels mean insufficient observations or missing metrics, not zero latency. Error panels show zero only when a request series exists. Use a separate data source or filter by deployment if multiple environments share metrics.

SQL counts measure cursor executions (executemany counts as one); SELECT/WITH is a heuristic, and timings exclude pool checkout, result processing and commit. Process RSS and CPU are per process, not whole Render instance or managed database. RSS is Linux-only. Checked-out connections are sampled, not pool wait times. No additional database queries are issued by these instruments.

Default request logging includes errors, slow requests and /api/auth/login; set DAIRYAI_API_LOG_REQUESTS=all temporarily for diagnostics, or off to disable request logs. No passwords, request bodies, SQL text or query parameters are logged. Inspect login status and frequency before changing authentication. Owner login already guards duplicate form submission; no authentication behavior was changed because the source of observed traffic is not established. Stop any k6 runs and compare login traffic before and after; check browser Network and Render logs if it persists.

Compare equivalent isolated staging workloads before/after v422 and v423 using the existing k6 runner. Start with read tests, then mixed write workloads at increasing rates. Check p95/p99, SQL count by route, RSS, CPU cores, and connection usage. Do not run destructive load tests against real customer data. Dashboard does not add managed DB CPU, pool wait, or notification backlog metrics.
