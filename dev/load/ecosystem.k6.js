// Run only against the synthetic V3LOAD dairy on localhost.
// k6 run -e PASSWORD=... -e SPARE_FIRST=... -e SPARE_COUNT=... ecosystem.k6.js
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import exec from 'k6/execution';

const base = __ENV.BASE_URL || 'http://127.0.0.1:8000';
if (!base.startsWith('http://127.0.0.1:') && !base.startsWith('http://localhost:')) throw new Error('Localhost only');
const firstFarmer = Number(__ENV.FIRST_FARMER || 0);
const seededFarmers = Number(__ENV.SEEDED_FARMERS || 0);
const spareFirst = Number(__ENV.SPARE_FIRST || 0);
const spareCount = Number(__ENV.SPARE_COUNT || 0);
const password = __ENV.PASSWORD;
if (!password || !firstFarmer || !seededFarmers || !spareFirst || spareCount < 200) throw new Error('Set PASSWORD, SPARE_FIRST, SPARE_COUNT from fixture.json');
const today = new Date().toISOString().slice(0,10);
const errorRate = new Rate('business_error_rate');
const recentLatency = new Trend('recent_latency_ms');
const saveLatency = new Trend('save_latency_ms');

export const options = {
  scenarios: {
    read_recent: { executor:'constant-arrival-rate', rate:Number(__ENV.READ_RPS||30), timeUnit:'1s',duration:__ENV.DURATION||'40s',preAllocatedVUs:25,maxVUs:120,exec:'readRecent' },
    write_unique: { executor:'constant-arrival-rate', rate:Number(__ENV.WRITE_RPS||3), timeUnit:'1s',duration:__ENV.DURATION||'40s',preAllocatedVUs:5,maxVUs:30,exec:'writeUnique' },
  },
  thresholds: {
    http_req_failed:['rate<0.01'],
    business_error_rate:['rate<0.01'],
    recent_latency_ms:['p(95)<300'],
    save_latency_ms:['p(95)<500'],
  },
};
let readHeaders, writeHeaders;
function login(email){
  const res=http.post(base+'/api/auth/login',JSON.stringify({identifier:email,password}),{	ags:{name:'auth/login'},headers:{'Content-Type':'application/json'}});
  if(res.status!==200)throw new Error('Login failed '+res.status+' '+res.body);
  return {headers:{'Authorization':'Bearer '+res.json('access_token'),'Content-Type':'application/json'}};
}
export function setup(){
  // A single login per role avoids measuring Argon2 password hashing on every request.
  return {
    reader:login('v3-owner@demo.invalid'),
    writer:login('v3-collector@demo.invalid')
  };
}
export function readRecent(data){
  const fid=firstFarmer + ((exec.scenario.iterationInTest||0)%seededFarmers);
  // Fixture data farmer IDs are contiguous in a fresh database.
  const res=http.get(base+`/api/v3/recent/${fid}?days=3`,data.reader);
  recentLatency.add(res.timings.duration);
  errorRate.add(res.status!==200);
  check(res,{'recent 200':r=>r.status===200});
}
export function writeUnique(data){
  const idx=exec.scenario.iterationInTest;
  if(idx>=spareCount) throw new Error('Ran out of spare farmer IDs; rerun with more --spare-farmers');
  const fid=spareFirst+idx;
  // deterministic per unique farmer, not a load test reusing a shared real customer
  const payload={farmer_id:fid,collection_date:today,shift:'morning',milk_type:'cow',quantity_litres:'8.500',
    client_request_id:`f82d9ad5-6e3c-41ae-8b0b-${String(idx).padStart(12,'0')}`};
  const res=http.post(base+'/api/v3/collections',JSON.stringify(payload),data.writer);
  saveLatency.add(res.timings.duration);
  errorRate.add(res.status!==201);
  check(res,{'saved 201':r=>r.status===201});
}
