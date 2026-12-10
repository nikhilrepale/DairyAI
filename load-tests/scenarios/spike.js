import { get, post, ids, TOKEN, MAX_VUS, think, milkWorkItem, asJson } from '../lib/common.js';
import { check } from 'k6';
const farmers=()=>ids(__ENV.FARMER_IDS);
export const options={scenarios:{spike:{executor:'ramping-vus',startVUs:Math.min(2,MAX_VUS),stages:[{duration:'1m',target:Math.min(2,MAX_VUS)},{duration:'10s',target:MAX_VUS},{duration:'2m',target:MAX_VUS},{duration:'10s',target:Math.min(2,MAX_VUS)},{duration:'1m',target:Math.min(2,MAX_VUS)},{duration:'10s',target:MAX_VUS},{duration:'1m',target:MAX_VUS},{duration:'1m',target:0}]}},
 thresholds:{http_req_failed:['rate<0.01'],checks:['rate>0.99'],'http_req_duration{api:collector_progress}':['p(95)<500'],
 'http_req_duration{api:owner_home}':['p(95)<500'],'http_req_duration{api:owner_register}':['p(95)<500'],
 'http_req_duration{api:milk_batch}':['p(95)<700']}};
export function setup(){if(!TOKEN('COLLECTOR')||!TOKEN('OWNER')||farmers().length<25)throw new Error('Spike requires tokens and 25+ test farmer IDs per dairy.');}
export default function(){
 if(__VU<=Math.min(20,MAX_VUS)){
  const item=milkWorkItem(farmers(),(__VU-1)+__ITER*MAX_VUS);
  get('COLLECTOR','collector_progress',`/api/v3/collector/shift/progress?collection_date=${item.collection_date}&shift=${item.shift}`);
  const entries=[];for(let n=0;n<10;n++)entries.push({client_request_id:crypto.randomUUID(),...milkWorkItem(farmers(),((__VU-1)+__ITER*MAX_VUS)*10+n),milk_type:'cow',quantity_litres:'8.000',operation:'CREATE'});
  const batch=post('COLLECTOR','milk_batch','/api/v3/collector/collections/batch',{entries});
  if(batch.status===200)check(asJson(batch),{'all spike milk rows are confirmed':x=>x.confirmed===entries.length&&x.needs_review===0});
 }else{
  get('OWNER','owner_home','/api/v2/home');get('OWNER','owner_register','/api/v3/owner/workflow/register?limit=40');
 }
 think();}
