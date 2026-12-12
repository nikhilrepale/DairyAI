import http from 'k6/http';
import { check, sleep } from 'k6';

export const BASE = (__ENV.BASE_URL || '').replace(/\/$/, '');
export const TIMEOUT = __ENV.REQUEST_TIMEOUT || '30s';
export const MAX_VUS=Number(__ENV.MAX_VUS||25);
if(!Number.isInteger(MAX_VUS)||MAX_VUS<1||MAX_VUS>100)throw new Error('MAX_VUS must be an integer from 1 through 100.');
export const THINK_TIME=Number(__ENV.THINK_TIME_SECONDS||2);
if(!Number.isFinite(THINK_TIME)||THINK_TIME<0.5||THINK_TIME>10)throw new Error('THINK_TIME_SECONDS must be between 0.5 and 10.');
export const TERM_START = __ENV.TERM_START || new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10);
export const TERM_END = __ENV.TERM_END || new Date().toISOString().slice(0, 10);
let TENANTS=[];
try { TENANTS=JSON.parse(__ENV.LOAD_TEST_TENANTS||'[]'); } catch (_) { throw new Error('LOAD_TEST_TENANTS must contain a JSON array.'); }
if (!Array.isArray(TENANTS)) throw new Error('LOAD_TEST_TENANTS must contain a JSON array.');
export const TENANT_COUNT=TENANTS.length||1;
export const COLLECTION_ENTRIES_PER_HOUR=Number(__ENV.COLLECTION_ENTRIES_PER_HOUR||TENANT_COUNT*100);
if(!Number.isInteger(COLLECTION_ENTRIES_PER_HOUR)||COLLECTION_ENTRIES_PER_HOUR<1)throw new Error('COLLECTION_ENTRIES_PER_HOUR must be a positive integer.');
const tenantCoverageVUs=Math.min(TENANT_COUNT,MAX_VUS);
const defaultCollectorVUs=Math.max(Math.min(20,MAX_VUS),Math.floor(MAX_VUS*0.8),tenantCoverageVUs);
export const COLLECTOR_VUS=Number(__ENV.COLLECTOR_VUS||defaultCollectorVUs);
if(!Number.isInteger(COLLECTOR_VUS)||COLLECTOR_VUS<1||COLLECTOR_VUS>MAX_VUS)throw new Error('COLLECTOR_VUS must be an integer from 1 through MAX_VUS.');
export const OWNER_VUS=Number(__ENV.OWNER_VUS||Math.min(5,MAX_VUS));
if(!Number.isInteger(OWNER_VUS)||OWNER_VUS<1||OWNER_VUS>MAX_VUS)throw new Error('OWNER_VUS must be an integer from 1 through MAX_VUS.');
if (TENANTS.length && TENANTS.some(t=>!t.dairy_code||!t.owner_token||!Array.isArray(t.collector_tokens)||!t.collector_tokens.length||!Array.isArray(t.farmer_ids)||!t.farmer_ids.length))
  throw new Error('Each tenant needs dairy_code, owner_token, collector_tokens and farmer_ids.');
if (TENANTS.length && (![1,3,5,10,20,50].includes(TENANTS.length) || new Set(TENANTS.map(t=>t.dairy_code)).size!==TENANTS.length ||
    TENANTS.some(t=>t.collector_tokens.length<2 || !t.farmer_token ||
      !Number.isInteger(Number(t.farmer_id)) || !t.farmer_ids.includes(Number(t.farmer_id)) ||
      t.farmer_ids.length<100 || new Set(t.farmer_ids.map(Number)).size!==t.farmer_ids.length ||
      t.farmer_ids.some(id=>!Number.isInteger(Number(id))||Number(id)<1)) ||
    new Set(TENANTS.flatMap(t=>t.farmer_ids.map(Number))).size!==TENANTS.reduce((n,t)=>n+t.farmer_ids.length,0)))
  throw new Error('Tenant config needs 1, 3, 5, 10, 20, or 50 unique dairies, two collectors, farmer auth, and 100 unique farmer IDs per dairy.');
const vuIndex = () => typeof __VU==='undefined' ? 0 : Math.max(0, Number(__VU)-1);
const WRITE_DATE_WINDOW_DAYS=9000;
export const tenant = () => TENANTS.length ? TENANTS[vuIndex()%TENANTS.length] : null;
export const TOKEN = (role) => {
  const t=tenant();
  if (!t) return __ENV[`${role}_TOKEN`] || '';
  if (role==='OWNER') return t.owner_token;
  if (role==='COLLECTOR') return t.collector_tokens[Math.floor(vuIndex()/TENANTS.length)%t.collector_tokens.length];
  if (role==='FARMER') return t.farmer_token || '';
  return '';
};
export const FARMER_ID = () => tenant()?.farmer_id || Number(__ENV.FARMER_ID||0);
export const BILLING_PERIOD_ID = () => Number(tenant()?.billing_period_id||__ENV.BILLING_PERIOD_ID||0);
export const BILLING_PERIODS_CONFIGURED = () => TENANTS.length ? TENANTS.every(t=>Number(t.billing_period_id)>0) : Number(__ENV.BILLING_PERIOD_ID)>0;
export const foreignFarmerId = () => TENANTS.length>1 ? TENANTS[(vuIndex()+1)%TENANTS.length].farmer_ids[0] : Number(__ENV.FOREIGN_FARMER_ID||0);

const baseOrigin=BASE.match(/^https:\/\/[^/?#]+/i)?.[0].toLowerCase();
const productionUrl=(__ENV.PRODUCTION_URL||'').replace(/\/$/,'');
const productionOrigin=productionUrl.match(/^https:\/\/[^/?#]+/i)?.[0].toLowerCase();
const authorityHost=(origin)=>{
  const authority=origin?.replace(/^https:\/\//i,'');
  if(!authority||authority.includes('@'))return '';
  return (authority.startsWith('[')?authority.slice(0,authority.indexOf(']')+1):authority.replace(/:\d+$/,'')).toLowerCase();
};
const baseHost=authorityHost(baseOrigin),productionHost=authorityHost(productionOrigin);
const isLoopback=(host)=>host==='localhost'||host.endsWith('.localhost')||host==='127.0.0.1'||host.startsWith('127.')||host==='[::1]';
if (!baseOrigin || BASE.toLowerCase()!==baseOrigin || !productionOrigin || productionUrl.toLowerCase()!==productionOrigin ||
    !baseHost || !productionHost || __ENV.STAGING_CONFIRM!=='I_UNDERSTAND' || !__ENV.PRODUCTION_URL || isLoopback(baseHost)) {
  throw new Error('Safety gate: use HTTPS origin-only BASE_URL, set STAGING_CONFIRM=I_UNDERSTAND and HTTPS PRODUCTION_URL explicitly.');
}
if (baseHost===productionHost) throw new Error('Safety gate: BASE_URL must not use the production hostname.');

// Smoke intentionally sends one unauthenticated request and may probe an
// owner-only route with a collector token. Keep those expected auth denials out
// of http_req_failed; checks still assert their exact status and all other
// unexpected client/server responses remain failures.
http.setResponseCallback(http.expectedStatuses({min:200,max:299},401,403));

export function headers(role, extra = {}) {
  const token = TOKEN(role);
  if (!token) throw new Error(`Missing ${role}_TOKEN (obtain it using the real /api/auth/login flow).`);
  return { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json',
    'X-Request-ID': crypto.randomUUID(), ...extra };
}

export function get(role, name, path, responseType='text') {
  const response = http.get(`${BASE}${path}`, { headers: headers(role), timeout: TIMEOUT,
    tags: { api: name, name }, responseCallback: http.expectedStatuses({min:200,max:299}), redirects: 0, responseType });
  check(response, { [`${name} returns 2xx`]: (r) => r.status >= 200 && r.status < 300 });
  return response;
}

export function post(role, name, path, body) {
  const response = http.post(`${BASE}${path}`, JSON.stringify(body), { headers: headers(role), timeout: TIMEOUT,
    tags: { api: name, name }, responseCallback: http.expectedStatuses({min:200,max:299}), redirects: 0 });
  check(response, { [`${name} returns 2xx`]: (r) => r.status >= 200 && r.status < 300 });
  return response;
}

export function authLogin(role, identifier, password, dairyCode) {
  const response = http.post(`${BASE}/api/auth/login`, JSON.stringify({ identifier, password, dairy_code: dairyCode }),
    { headers: { 'Content-Type': 'application/json', 'X-Request-ID': crypto.randomUUID() }, tags: { api: 'login' }, redirects: 0 });
  check(response, { [`${role} login`]: (r) => r.status === 200 && !!r.json('access_token') });
  return response.status === 200 ? response.json('access_token') : '';
}

export const ids = (raw) => {
  if (tenant()) return tenant().farmer_ids;
  let parsed; try { parsed=JSON.parse(raw || '[]'); } catch (_) { throw new Error('ID list must be JSON, e.g. [12,13].'); }
  if (!Array.isArray(parsed)||parsed.some(x=>!Number.isInteger(Number(x))||Number(x)<=0)) throw new Error('Farmer IDs must be positive integers.');
  return parsed;
};
export const milkWorkItem = (farmerIds, slot) => {
  if (!farmerIds.length) throw new Error('Milk write scenarios need FARMER_IDS.');
  const index=Math.floor(slot/2)%farmerIds.length;
  const dayOffset=Math.floor(slot/(farmerIds.length*2))+1;
  if(dayOffset>WRITE_DATE_WINDOW_DAYS)throw new Error('Write fixture date window exhausted; use a fresh test database or reduce test duration/throughput.');
  return {farmer_id:farmerIds[index],collection_date:new Date(Date.now()+dayOffset*86400000).toISOString().slice(0,10),shift:slot%2?'morning':'evening'};
};
export const requireRoles = (...roles) => {
  if (TENANTS.length) {
    for (const t of TENANTS) for (const role of roles) {
      if (role==='OWNER'&&!t.owner_token || role==='COLLECTOR'&&(!t.collector_tokens||!t.collector_tokens.length) || role==='FARMER'&&!t.farmer_token) throw new Error(`Tenant ${t.dairy_code} is missing ${role} token.`);
    }
  } else for (const role of roles) if (!__ENV[`${role}_TOKEN`]) throw new Error(`Missing ${role}_TOKEN.`);
};
export const pick = (arr, i) => arr.length ? arr[i % arr.length] : 0;
export const asJson = (response) => { try { return response.json(); } catch (_) { return {}; } };
export const think = () => sleep(THINK_TIME);
