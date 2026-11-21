// Safe local, read-only, center-scoped quality grid load test for DairyAI V3.2.
// k6 run -e EMAIL=owner@example.test -e PASSWORD=... -e RPS=30 -e DAY=2026-11-11 dev/load/owner_quality_grid.k6.js
import http from 'k6/http';
import {check} from 'k6';
import {Rate,Trend} from 'k6/metrics';
const base=__ENV.BASE_URL||'http://127.0.0.1:8000';
if(!/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(base))throw Error('Only localhost targets are supported');
const rate=Number(__ENV.RPS||30);
const failure=new Rate('owner_grid_failures'),latency=new Trend('owner_grid_latency_ms',true);
export const options={scenarios:{owner_grid:{executor:'constant-arrival-rate',rate,timeUnit:'1s',duration:__ENV.DURATION||'40s',preAllocatedVUs:Math.max(20,Math.ceil(rate/2)),maxVUs:Math.max(100,rate*2)}},thresholds:{owner_grid_failures:['rate<0.01'],owner_grid_latency_ms:['p(95)<300']}};
export function setup(){
 if(!__ENV.EMAIL||!__ENV.PASSWORD)throw Error('Provide an owner/tester EMAIL and PASSWORD for seeded local dairy');
 const r=http.post(base+'/api/auth/login',JSON.stringify({identifier:__ENV.EMAIL,password:__ENV.PASSWORD}),{headers:{'Content-Type':'application/json'}});
 if(r.status!==200)throw Error('Cannot authenticate owner/tester: '+r.status);
 return {token:r.json('access_token')};
}
export default function(auth){
 const shift=__VU%2?'morning':'evening';
 const day=__ENV.DAY||new Date().toISOString().slice(0,10);
 const center=__ENV.CENTER_ID?'&center_id='+encodeURIComponent(__ENV.CENTER_ID):'';
 const q=__VU%3===0?'101':__VU%3===1?'10':'';
 const url=base+'/api/v3/owner/quality-grid?collection_date='+day+'&shift='+shift+'&limit=80&q='+encodeURIComponent(q)+center;
 const r=http.get(url,{headers:{Authorization:'Bearer '+auth.token},tags:{endpoint:'quality_grid'}});
 const ok=check(r,{'200':x=>x.status===200,'bounded <=80':x=>x.status===200&&x.json('rows').length<=80});
 failure.add(!ok);latency.add(r.timings.duration);
}
