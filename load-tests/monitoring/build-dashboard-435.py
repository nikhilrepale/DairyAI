"""Build v435 from v434's existing OTLP dashboard. Import as a new UID."""
import copy
import json
from pathlib import Path

root = Path(__file__).parent
dashboard = json.loads((root/'dairyai-434.json').read_text())
dashboard.update(title='DairyAI v435 · Admission, Sync and Request Phases', uid='dairyai-435', version=1)
panels = dashboard['panels']
for panel in panels:
    # Dynamic scales make low-rate errors visible (previous axes went to 100/s).
    panel['fieldConfig']['defaults'].pop('max',None)
    panel['fieldConfig']['defaults'].pop('min',None)
    panel['fieldConfig']['defaults'].pop('softMax',None)
    panel['fieldConfig']['defaults'].get('custom',{}).pop('axisSoftMax',None)
    if panel['id'] in (5,6,15,24):
        panel['fieldConfig']['defaults']['min']=0
    if panel['id'] in (3,4,14,30):
        panel['description']='Server ASGI duration, including admission and cleanup. Rolling histogram estimate, not the client benchmark percentile.'
    if panel['id'] == 16:
        panel['description']='Confirmed includes idempotent replays. Use disposition counters for new inserts.'
    if panel['id'] in (5,6,15):
        panel['description']='Server-observed responses; proxy failures may not reach application. See client evidence for exact counts.'
    if panel['id'] == 24:
        panel['description']='Rolling counter increase; first observation and short bursts can be missed. Compare client JSONL and server logs.'

def panel(title, expr, unit='short', legend='{{kind}}', description=''):
    i=len(panels)
    panels.append(dict(id=i+1,title=title,type='timeseries',gridPos=dict(x=(i%2)*12,y=(i//2)*8,w=12,h=8),
                       datasource=copy.deepcopy(panels[0]['datasource']),
                       targets=[dict(refId='A',expr=expr,legendFormat=legend)],
                       fieldConfig={'defaults':{'unit':unit,'min':0},'overrides':[]},description=description))
panel('Active admission permits by class','sum by(kind)(dairyai_api_admission_active)')
panel('Queued requests by class','sum by(kind)(dairyai_api_admission_waiting)',description='Sampled gauges may miss brief peaks.')
panel('Sync operations by disposition · count over 5m',
      'sum by(result)(increase(dairyai_sync_disposition_total[5m]))',legend='{{result}}',
      description='Inserted = new records; corrected = accepted new corrections; replayed = already persisted.')
panel('HTTP responses by route/status · count over 5m',
      'sum by(http_route,http_response_status_code)(increase(dairyai_api_requests_total[5m]))',
      legend='{{http_route}} {{http_response_status_code}}')
for phase,title in [('hold','Summed DB connection hold p95'),('hold_max','Longest DB connection hold p95'),
                    ('commit','Session commit p95'),('close','Session close p95'),
                    ('rollback','Explicit session rollback p95'),('response_start','Response-start p95'),('password_verify','Password verification p95')]:
    metric='dairyai_api_phase_'+phase+'_milliseconds_bucket'
    panel(title+' by route',f'histogram_quantile(0.95,sum by(le,http_route)(rate({metric}[5m])))',
          'ms','{{http_route}}','Only requests observing this phase; phases can overlap. Do not add/subtract separately aggregated percentiles.')
(root/'dairyai-435.json').write_text(json.dumps(dashboard,indent=2)+'\n')
