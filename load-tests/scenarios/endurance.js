import { get, post, ids, TOKEN, MAX_VUS, COLLECTOR_VUS, think, milkWorkItem } from '../lib/common.js';
import { check } from 'k6';
const farmers=()=>ids(__ENV.FARMER_IDS);
export const options={scenarios:{endurance:{executor:'ramping-vus',startVUs:Math.min(2,MAX_VUS),stages:[{duration:'5m',target:MAX_VUS},{duration:__ENV.DURATION||'2h',target:MAX_VUS},{duration:'5m',target:0}]}},
 thresholds:{http_req_failed:['rate<0.01'],checks:['rate>0.99'],'http_req_duration{api:collector_progress}':['p(95)<500'],
 'http_req_duration{api:milk_batch}':['p(95)<700'],'http_req_duration{api:owner_home}':['p(95)<500'],
 'http_req_duration{api:owner_register}':['p(95)<500']}};
export function setup(){if(!TOKEN('COLLECTOR')||COLLECTOR_VUS<MAX_VUS&&!TOKEN('OWNER')||farmers().length<100)throw new Error('Endurance requires collector tokens, owner tokens when owner VUs are enabled, and all 100 synthetic FARMER_IDS per dairy for its 2–4 hour write window.');}
export default function(){
 if(__VU<=COLLECTOR_VUS){
  const item=milkWorkItem(farmers(),(__VU-1)+Math.floor(__ITER/3)*MAX_VUS);
  get('COLLECTOR','collector_progress',`/api/v3/collector/shift/progress?collection_date=${item.collection_date}&shift=${item.shift}`);
  if(__ITER%3===0){const batch=post('COLLECTOR','milk_batch','/api/v3/collector/collections/batch',{entries:[{client_request_id:crypto.randomUUID(),...item,milk_type:'cow',quantity_litres:'8.000',operation:'CREATE'}]});
   if(batch.status===200){const result=batch.json().results?.[0];check(result||{}, {'endurance milk write is confirmed':r=>batch.json().confirmed===1&&r.state==='confirmed'});}}
 }else{
  get('OWNER','owner_home','/api/v2/home');
  if(__ITER%5===0)get('OWNER','owner_register','/api/v3/owner/workflow/register?limit=40');
 }
 think();}
