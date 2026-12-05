import http from 'k6/http';
import {check} from 'k6';
const base = (__ENV.BASE_URL || '').replace(/\/$/, '');
const mode = __ENV.MODE || 'smoke';
if (!base.startsWith('https://') && !base.startsWith('http://localhost:')) throw Error('Set BASE_URL');
if (mode !== 'smoke' && (__ENV.ALLOW_STAGING_LOAD !== 'yes' || base === __ENV.PRODUCTION_URL || !__ENV.PRODUCTION_URL)) throw Error('Explicit staging URL and production URL required');
const term = `start=${__ENV.TERM_START}&end=${__ENV.TERM_END}`;
const cases = [
 ['health','/api/health','',100],
 ['farmer_dashboard',`/api/v3/farmer/dashboard?${term}`,'FARMER',400],
 ['notifications','/api/v3/notifications','FARMER',200],
 ['farmer_bills',`/api/v3/farmer/bills?${term}`,'FARMER',750],
 ['collector_bootstrap','/api/v3/collector/offline/bootstrap','COLLECTOR',1000],
 ['owner_register','/api/v3/owner/workflow/register','OWNER',750],
 ['rate_chart','/api/rate-charts/current?milk_type=cow','OWNER',300],
 ['admin_dairies','/api/platform/dairies','ADMIN',750],
].filter(c=>!c[2] || __ENV[`${c[2]}_TOKEN`]);
if (mode !== 'smoke' && cases.length !== 8) throw Error('All four role tokens required');
if (cases.some(c=>c[2]==='FARMER') && (!__ENV.TERM_START || !__ENV.TERM_END)) throw Error('Set term dates');
const thresholds = {http_req_failed:['rate<0.01'],checks:['rate>0.99']};
for (const c of cases) thresholds[`http_req_duration{api:${c[0]}}`] = [`p(95)<${c[3]}`];
if (mode !== 'smoke') thresholds.dropped_iterations=['count==0'];
export const options = {discardResponseBodies:true, thresholds, scenarios: mode==='smoke'?{smoke:{executor:'shared-iterations',vus:1,iterations:3}}:{load:{executor:'constant-arrival-rate',rate:Number(__ENV.RPS||5),timeUnit:'1s',duration:'60s',preAllocatedVUs:10,maxVUs:50}}};
export default function(){
 const selected = mode==='smoke'?cases:[cases[__ITER % cases.length]];
 for(const [name,path,role] of selected){
  const r=http.get(base+path,{headers:role?{Authorization:`Bearer ${__ENV[`${role}_TOKEN`]}`}:{},tags:{api:name,name},redirects:0});
  check(r,{[`${name} success`]:x=>x.status===200});
 }
}
export function handleSummary(data){return {'performance-summary.json':JSON.stringify(data,null,2),stdout:JSON.stringify(data.metrics.http_req_duration.values)+'\n'};}
