"""Summarize k6 JSON output without exposing response bodies or credentials."""
import json
import sys


if len(sys.argv) != 2:
    raise SystemExit('Usage: python validate-results.py <k6-summary.json>')
try:
    with open(sys.argv[1], encoding='utf-8') as summary_file:
        data = json.load(summary_file)
except (OSError, json.JSONDecodeError) as exc:
    raise SystemExit(f'Unable to read a valid k6 summary: {exc}') from exc

metrics = data.get('metrics') if isinstance(data, dict) else None
if not isinstance(metrics, dict) or not metrics:
    raise SystemExit('The k6 summary contains no metrics.')
required = {'http_reqs', 'http_req_failed', 'http_req_duration', 'checks', 'iterations'}
missing = sorted(required - metrics.keys())
if missing:
    raise SystemExit('The k6 summary is missing required metrics: ' + ', '.join(missing))
def values_of(metric):
    values = metric.get('values')
    return values if isinstance(values, dict) else metric

if not values_of(metrics['http_reqs']).get('count', 0):
    raise SystemExit('The k6 summary contains no HTTP requests.')

for name in ('http_reqs', 'http_req_failed', 'http_req_duration', 'checks', 'iterations', 'dropped_iterations'):
    values = values_of(metrics.get(name, {}))
    print(f"{name}: count={values.get('count','-')} rate={values.get('rate',values.get('value','-'))} "
          f"p50={values.get('med','-')} p90={values.get('p(90)','-')} "
          f"p95={values.get('p(95)','-')} p99={values.get('p(99)','-')}")

failures = []
threshold_count = 0
for name, metric in metrics.items():
    if name.startswith('http_req_duration{'):
        values = values_of(metric)
        print(f"{name}: p50={values.get('med','-')} p90={values.get('p(90)','-')} "
              f"p95={values.get('p(95)','-')} p99={values.get('p(99)','-')}")
    for threshold, result in metric.get('thresholds', {}).items():
        threshold_count += 1
        if not (result is False or (isinstance(result, dict) and result.get('ok') is True)):
            failures.append(f'{name}: {threshold}')
if not threshold_count:
    raise SystemExit('The k6 summary contains no evaluated thresholds.')
print('Threshold failures: ' + ('; '.join(failures) if failures else 'none'))
sys.exit(bool(failures))
