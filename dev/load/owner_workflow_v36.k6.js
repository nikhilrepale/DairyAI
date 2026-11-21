// Read-only load test against local PostgreSQL. Targets are not achieved measurements.
// k6 run -e EMAIL=... -e PASSWORD=... -e RPS=50 -e DAY=2026-11-13 dev/load/owner_workflow_v36.k6.js
import http from 'k6/http';
import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
const base = __ENV.BASE_URL || 'http://127.0.0.1:8000';
if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(base)) throw Error('Localhost only');
const rps = Number(__ENV.RPS || 30);
const latency = new Trend('owner_check_latency_ms', true);
const failures = new Rate('owner_check_failures');
export const options = {scenarios:{owner_check:{executor:'constant-arrival-rate',rate:rps,timeUnit:'1s',duration:__ENV.DURATION||'30s',preAllocatedVUs:Math.max(12,rps),maxVUs:Math.max(80,2*rps)}},thresholds:{owner_check_failures:['rate<0.01'],owner_check_latency_ms:['p(95)<300']}};
export function setup(){
  if (!__ENV.EMAIL || !__ENV.PASSWORD) throw Error('Local test account required');
  const resp=http.post(base+'/api/auth/login',JSON.stringify({identifier:__ENV.EMAIL,password:__ENV.PASSWORD}),{headers:{'Content-Type':'application/json'}});
  if (resp.status!==200) throw Error('Login failed: '+resp.status);
  return {token:resp.json('access_token')};
}
export default function(data){
  const shift=__VU%2===0?'morning':'evening';
  const day=__ENV.DAY || new Date().toISOString().slice(0,10);
  const stage=__VU%3===0?'READY':'CHECK';
  const center=__ENV.CENTER_ID?'&center_id='+encodeURIComponent(__ENV.CENTER_ID):'';
  const url=base+'/api/v3/owner/workflow/register?stage='+stage+'&collection_date='+day+'&shift='+shift+'&limit=80'+center;
  const resp=http.get(url,{headers:{Authorization:'Bearer '+data.token},tags:{endpoint:'owner_check'}});
  const success=check(resp,{'HTTP 200':r=>r.status===200,'bounded rows':r=>r.status===200 && r.json('rows').length<=80,'history prefetched':r=>r.status===200 && r.json('history')!==undefined});
  latency.add(resp.timings.duration);failures.add(!success);
}
