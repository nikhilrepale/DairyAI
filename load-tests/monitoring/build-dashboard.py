"""Generate an importable Grafana dashboard for existing OTLP Prometheus metrics."""
import json
from pathlib import Path
panels=[]
def panel(title, expr, unit='short'):
    i=len(panels)
    panels.append(dict(id=i+1,title=title,type='timeseries',gridPos=dict(x=(i%2)*12,y=(i//2)*8,w=12,h=8),datasource={'type':'prometheus','uid':'${DS_PROMETHEUS}'},targets=[dict(refId='A',expr=expr,legendFormat='{{http_route}} {{http_response_status_code}}')],fieldConfig={'defaults':{'unit':unit},'overrides':[]}))
r='dairyai_api_requests_total'; d='dairyai_api_duration_milliseconds'
panel('Requests per second by route',f'sum by (http_route) (rate({r}[5m]))','reqps')
panel('Login requests by status',f'sum by (http_response_status_code) (rate({r}{{http_route="/api/auth/login"}}[5m]))','reqps')
for q in (.95,.99):
 panel(f'API p{int(q*100)} by route',f'histogram_quantile({q}, sum by (le,http_route) (rate({d}_bucket[5m])))','ms')
panel('5xx per second (zero only when traffic series exists)',f'sum(rate({r}{{http_response_status_code=~"5.."}}[5m])) or (0 * sum(rate({r}[5m])))','reqps')
panel('4xx per second',f'sum(rate({r}{{http_response_status_code=~"4.."}}[5m])) or (0 * sum(rate({r}[5m])))','reqps')
for metric,title,unit in [('dairyai_api_sql_count','SQL executions per request','short'),('dairyai_api_sql_selects','SELECT/WITH executions per request','short'),('dairyai_api_sql_duration_milliseconds','SQL time per request','ms')]:
 panel(title,f'sum by (http_route) (rate({metric}_sum[5m])) / sum by (http_route) (rate({metric}_count[5m]))',unit)
panel('Process RSS','dairyai_process_rss_bytes','bytes')
panel('Process CPU cores','rate(dairyai_process_cpu_seconds_total[5m])','short')
panel('Checked-out DB connections','dairyai_db_pool_checkedout')
panel('DB statement p95','histogram_quantile(0.95,sum by (le) (rate(dairyai_db_duration_milliseconds_bucket[5m])))','ms')
dashboard=dict(title='DairyAI API and SQL performance',uid='dairyai-423',schemaVersion=39,version=1,refresh='30s',time={'from':'now-1h','to':'now'},panels=panels,__inputs=[{'name':'DS_PROMETHEUS','label':'Prometheus','type':'datasource','pluginId':'prometheus','pluginName':'Prometheus'}])
Path(__file__).with_name('dairyai-423.json').write_text(json.dumps(dashboard,indent=2)+'\n')
