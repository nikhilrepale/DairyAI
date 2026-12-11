import { get, post, ids, TOKEN, TERM_START, TERM_END, MAX_VUS, OWNER_VUS, think, milkWorkItem, BILLING_PERIOD_ID, BILLING_PERIODS_CONFIGURED } from '../lib/common.js';
import { check } from 'k6';
const farmers=()=>ids(__ENV.FARMER_IDS);
const ownerVUs=Math.min(OWNER_VUS,MAX_VUS),collectorVUs=MAX_VUS-ownerVUs;
export const options={scenarios:{reports:{executor:'ramping-vus',startVUs:1,stages:[{duration:'30s',target:ownerVUs},{duration:'2m',target:ownerVUs},{duration:'30s',target:0}]}},
 thresholds:{http_req_failed:['rate<0.01'],checks:['rate>0.99'],'http_req_duration{api:owner_billing_preview}':['p(95)<30000'],
 'http_req_duration{api:owner_billing_history}':['p(95)<500'],'http_req_duration{api:owner_reports}':['p(95)<30000'],
 'http_req_duration{api:settlement_xlsx}':['p(95)<30000'],'http_req_duration{api:bills_pdf}':['p(95)<30000'],
 'http_req_duration{api:collector_progress}':['p(95)<500'],'http_req_duration{api:concurrent_milk_batch}':['p(95)<700']}};
if(collectorVUs>0) options.scenarios.collector_writes={executor:'ramping-vus',exec:'collectorWrites',startVUs:1,stages:[{duration:'30s',target:collectorVUs},{duration:'2m',target:collectorVUs},{duration:'30s',target:0}]};
export function setup(){if(!TOKEN('OWNER')||collectorVUs>0&&!TOKEN('COLLECTOR')||farmers().length<10||!BILLING_PERIODS_CONFIGURED())throw new Error('Reports needs owner/collector tokens, 10 test farmers, and a finalized BILLING_PERIOD_ID for the single dairy or every tenant.');}
export default function(){get('OWNER','owner_billing_preview',`/api/v2/billing/preview?start=${TERM_START}&end=${TERM_END}`);
 get('OWNER','owner_billing_history','/api/v2/billing/history');
 get('OWNER','owner_reports',`/api/v2/reports?start=${TERM_START}&end=${TERM_END}`);
 const period=BILLING_PERIOD_ID();
 if(period){get('OWNER','settlement_xlsx',`/api/v2/billing/${period}/settlement.xlsx`,'none');get('OWNER','bills_pdf',`/api/v2/billing/${period}/bills.pdf`,'none');}
 think();
}
export function collectorWrites(){const item=milkWorkItem(farmers(),(__VU-1)+__ITER*MAX_VUS);
 get('COLLECTOR','collector_progress',`/api/v3/collector/shift/progress?collection_date=${item.collection_date}&shift=${item.shift}`);
 const batch=post('COLLECTOR','concurrent_milk_batch','/api/v3/collector/collections/batch',{entries:[{client_request_id:crypto.randomUUID(),...item,milk_type:'cow',quantity_litres:'8.000',operation:'CREATE'}]});
 if(batch.status===200){const result=batch.json().results?.[0];check(result||{}, {'concurrent milk write is confirmed':r=>batch.json().confirmed===1&&r.state==='confirmed'});}
 think();}
