import { post, ids, TOKEN, asJson, MAX_VUS, think, foreignFarmerId, milkWorkItem } from '../lib/common.js';
import { check } from 'k6';
const farmers=()=>ids(__ENV.FARMER_IDS);
const target=Number(__ENV.SYNC_ENTRIES||25);
const syncVus=Math.min(20,MAX_VUS);
if(!Number.isInteger(target)||target<1||target>100)throw new Error('SYNC_ENTRIES must be an integer from 1 through 100.');
export const options={scenarios:{offline_sync:{executor:'ramping-vus',startVUs:1,stages:[{duration:'30s',target:Math.min(5,syncVus)},{duration:'30s',target:syncVus},{duration:'1m',target:syncVus},{duration:'20s',target:0}]}},
 thresholds:{http_req_failed:['rate<0.01'],checks:['rate>0.99'],'http_req_duration{api:sync_batch}':['p(95)<3000'],'http_req_duration{api:sync_retry}':['p(95)<3000'],'http_req_duration{api:sync_reconcile}':['p(95)<3000']}};
export function setup(){if(!TOKEN('COLLECTOR')||farmers().length<target)throw new Error(`Offline sync needs collector tokens and ${target} distinct FARMER_IDS per batch.`);}
export default function(){const entries=[];const start=(__VU-1)*target+__ITER*MAX_VUS*target;
 for(let n=0;n<target;n++){const item=milkWorkItem(farmers(),start+n);entries.push({client_request_id:crypto.randomUUID(),...item,milk_type:'cow',quantity_litres:'8.000',operation:'CREATE'});}
 const foreign=foreignFarmerId();
 if(foreign&&target<100)entries.push({client_request_id:crypto.randomUUID(),farmer_id:foreign,collection_date:entries[0].collection_date,shift:entries[0].shift,milk_type:'cow',quantity_litres:'8.000',operation:'CREATE'});
 const body={entries};const first=post('COLLECTOR','sync_batch','/api/v3/collector/collections/batch',body);
 if(first.status!==200)return;
 const summary=asJson(first);check(summary,{'valid offline entries confirmed and foreign tenant row rejected':x=>x.confirmed===target&&x.needs_review===(foreign&&target<100?1:0)});
 // Simulated lost response: safely repeat the same idempotency keys, then reconcile.
 const retry=post('COLLECTOR','sync_retry','/api/v3/collector/collections/batch',body);
 const retried=asJson(retry),firstIds=new Set((summary.results||[]).filter(x=>x.state==='confirmed').map(x=>x.record?.id));
 check(retried,{'retry returns the same persisted rows without duplication':x=>retry.status===200&&x.confirmed===target&&
  (x.results||[]).filter(y=>y.state==='confirmed').length===target&&
  (x.results||[]).filter(y=>y.state==='confirmed').every(y=>firstIds.has(y.record?.id))});
 const receipt=post('COLLECTOR','sync_reconcile','/api/v3/collector/collections/reconcile',body);
 const reconciled=asJson(receipt),expected=new Map(entries.map(x=>[x.client_request_id,x]));
 check(reconciled,{'reconcile receipts match persisted IDs and values':x=>receipt.status===200&&
  (x.results||[]).filter(y=>y.state==='confirmed').length===target&&
  (x.results||[]).filter(y=>y.state==='confirmed').every(y=>{const source=expected.get(y.client_request_id);return source&&y.farmer_id===source.farmer_id&&
    y.record?.id&&y.record.litres===source.quantity_litres&&y.record.version===1})});
 const accepted=summary.results?.[0]?.record;
 if(accepted?.id){
  const correction={entries:[{client_request_id:crypto.randomUUID(),farmer_id:entries[0].farmer_id,collection_date:entries[0].collection_date,shift:entries[0].shift,milk_type:'cow',quantity_litres:'8.125',operation:'CORRECT',collection_id:accepted.id,expected_version:1}]};
  const corrected=post('COLLECTOR','sync_correction','/api/v3/collector/collections/batch',correction);
  const correctedResult=asJson(corrected).results?.[0];
  check(corrected,{'versioned correction is accepted':x=>x.status===200&&correctedResult?.state==='confirmed'&&correctedResult?.record.version===2});
  correction.entries[0].quantity_litres='8.250';
  const stale=post('COLLECTOR','sync_stale_version','/api/v3/collector/collections/batch',correction);
  const staleResult=asJson(stale).results?.[0];
  check(stale,{'stale row version returns conflict without overwrite':x=>x.status===200&&staleResult?.state==='conflict'});
 }
 think();
}
