import { get, post, ids, TOKEN, MAX_VUS, COLLECTOR_VUS, think, milkWorkItem } from '../lib/common.js';
import { check } from 'k6';
const farmers=()=>ids(__ENV.FARMER_IDS);
export const options={scenarios:{rush:{executor:'ramping-vus',startVUs:1,stages:[
 {duration:__ENV.RAMP_DURATION||'2m',target:Math.min(10,MAX_VUS)},{duration:'5m',target:MAX_VUS},{duration:'30s',target:MAX_VUS},
 {duration:'2m',target:Math.min(5,MAX_VUS)},{duration:'30s',target:MAX_VUS},{duration:'30s',target:0}]}},
 thresholds:{http_req_failed:['rate<0.01'],checks:['rate>0.99'],'http_req_duration{api:collector_progress}':['p(95)<500'],
 'http_req_duration{api:milk_batch}':['p(95)<700'],'http_req_duration{api:owner_home}':['p(95)<500'],
 'http_req_duration{api:owner_register}':['p(95)<500'],'http_req_duration{api:farmer_recent}':['p(95)<500']}};
export function setup(){if(!TOKEN('COLLECTOR')||COLLECTOR_VUS<MAX_VUS&&!TOKEN('OWNER')||farmers().length<25)throw new Error('Rush needs collector tokens, owner tokens when owner VUs are enabled, and 25+ unique FARMER_IDS per dairy.');}
export default function(){const item=milkWorkItem(farmers(),(__VU-1)+__ITER*MAX_VUS), f=item.farmer_id, day=item.collection_date, shift=item.shift;
 if(__VU<=COLLECTOR_VUS){
  get('COLLECTOR','collector_progress',`/api/v3/collector/shift/progress?collection_date=${day}&shift=${shift}`);
  const batch=post('COLLECTOR','milk_batch','/api/v3/collector/collections/batch',{entries:[{client_request_id:crypto.randomUUID(),farmer_id:f,collection_date:day,shift,milk_type:'cow',quantity_litres:'7.850',operation:'CREATE'}]});
  if(batch.status===200){const result=batch.json().results?.[0];check(result||{}, {'collector milk write is confirmed':r=>batch.json().confirmed===1&&r.state==='confirmed'});}
 }else{
  get('OWNER','owner_home','/api/v2/home');
  get('OWNER','owner_register',`/api/v3/owner/workflow/register?collection_date=${day}&shift=${shift}&limit=40`);
  get('OWNER','farmer_recent',`/api/v3/owner/workflow/farmers/${f}/recent?limit=10`);
 }
 think();
}
