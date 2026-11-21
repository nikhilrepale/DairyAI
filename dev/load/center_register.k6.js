/* Run on YOUR local PostgreSQL-backed API. Reports measured p95; no invented benchmarks.
   Example: k6 run -e BASE_URL=http://localhost:8000 -e EMAIL=... -e PASSWORD=... \
             -e RPS=100 -e DURATION=60s dev/load/center_register.k6.js */
import http from 'k6/http';
import {check,sleep} from 'k6';
import {Rate,Trend} from 'k6/metrics';

const failures=new Rate('center_register_failure');
const lookupLatency=new Trend('center_register_search_ms',true);
const rps=Number(__ENV.RPS||30);
export const options={
  scenarios:{register:{executor:'constant-arrival-rate',rate:rps,timeUnit:'1s',duration:__ENV.DURATION||'40s',preAllocatedVUs:Math.max(20,Math.ceil(rps/2)),maxVUs:Math.max(100,rps*2)}},
  thresholds:{center_register_failure:['rate<0.01'],center_register_search_ms:['p(95)<300']},
};
const base=__ENV.BASE_URL||'http://127.0.0.1:8000';
const day=__ENV.DAY||new Date().toISOString().slice(0,10);
export function setup(){
  if(!__ENV.EMAIL||!__ENV.PASSWORD)throw new Error('EMAIL and PASSWORD (collector account) required');
  const r=http.post(base+'/api/auth/login',JSON.stringify({identifier:__ENV.EMAIL,password:__ENV.PASSWORD}),{headers:{'Content-Type':'application/json'}});
  if(r.status!==200)throw new Error('Collector login failed (status '+r.status+')');
  return {token:r.json('access_token')};
}
export default function(auth){
  const sample=__VU%4===0?'101':__VU%4===1?'10':__VU%4===2?'':String(__VU%10);
  const url=base+'/api/v3/collector/register?collection_date='+day+'&shift=morning&limit=50&q='+encodeURIComponent(sample);
  const r=http.get(url,{headers:{Authorization:'Bearer '+auth.token},tags:{endpoint:'center_register'}});
  const ok=check(r,{'status 200':x=>x.status===200,'rows bound <=50':x=>x.status===200&&x.json('rows').length<=50,'no bank/account data':x=>!x.body.includes('masked_account')&&!x.body.includes('pan_encrypted')});
  failures.add(!ok);lookupLatency.add(r.timings.duration);
}
