import { check } from 'k6';
import { post, ids, TOKEN, MAX_VUS, TENANT_COUNT, COLLECTION_ENTRIES_PER_HOUR, THINK_TIME, think } from '../lib/common.js';

const collectorVUs=TENANT_COUNT*2;
const farmers=()=>ids(__ENV.FARMER_IDS);
export const options={scenarios:{steady_collection:{executor:'constant-arrival-rate',
  rate:COLLECTION_ENTRIES_PER_HOUR,timeUnit:'1h',duration:__ENV.STEADY_DURATION||'1h',
  preAllocatedVUs:Math.min(collectorVUs,MAX_VUS),maxVUs:Math.min(collectorVUs,MAX_VUS)}},
  thresholds:{http_req_failed:['rate<0.01'],checks:['rate>0.99'],
    'http_req_duration{api:steady_milk_batch}':['p(95)<700'],dropped_iterations:['count<1']}};

export function setup(){
  if(MAX_VUS<collectorVUs)throw new Error(`Steady workload needs MAX_VUS >= ${collectorVUs} (two collectors for each configured dairy).`);
  if(!TOKEN('COLLECTOR')||farmers().length<100)throw new Error('Steady workload needs collector tokens and 100 unique farmer IDs per dairy.');
  if(THINK_TIME<0.5)throw new Error('THINK_TIME_SECONDS is too low for the supported interactive workload.');
}

export default function(){
  const farmerIds=farmers();
  const collectorReplica=Math.floor((__VU-1)/TENANT_COUNT);
  const slot=collectorReplica+__ITER*2;
  const dayOffset=Math.floor(slot/farmerIds.length)+1;
  const collectionDate=new Date(Date.now()+dayOffset*86400000).toISOString().slice(0,10);
  const body={entries:[{client_request_id:crypto.randomUUID(),farmer_id:farmerIds[slot%farmerIds.length],
    collection_date:collectionDate,shift:dayOffset%2?'morning':'evening',milk_type:'cow',
    quantity_litres:'8.000',operation:'CREATE'}]};
  const response=post('COLLECTOR','steady_milk_batch','/api/v3/collector/collections/batch',body);
  if(response.status===200){
    const json=response.json(),result=json.results?.[0];
    check(json,{'steady collection row is confirmed':()=>json.confirmed===1&&result?.state==='confirmed'});
  }
  think();
}
