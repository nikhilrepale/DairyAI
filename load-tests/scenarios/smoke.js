import { get, post, ids, asJson, TOKEN, TERM_START, TERM_END, foreignFarmerId, think, MAX_VUS, milkWorkItem, authLogin, BASE } from '../lib/common.js';
import http from 'k6/http';
import { check } from 'k6';

const farmers = () => ids(__ENV.FARMER_IDS);
export const options = { scenarios: { smoke: { executor: 'shared-iterations', vus: 5, iterations: 5, maxDuration: '90s' } },
  thresholds: { http_req_failed: ['rate<0.01'], checks: ['rate>0.99'],
    'http_req_duration{api:owner_home}':['p(95)<500'],'http_req_duration{api:owner_term}':['p(95)<500'],
    'http_req_duration{api:farmer_recent}':['p(95)<500'],'http_req_duration{api:milk_batch}':['p(95)<700'] } };
export function setup() {
  if (!TOKEN('COLLECTOR') || !TOKEN('OWNER') || farmers().length < 2) throw new Error('Smoke requires owner/collector tokens and at least two FARMER_IDS per dairy.');
  if (!!__ENV.AUTH_IDENTIFIER !== !!__ENV.AUTH_PASSWORD) throw new Error('Set both AUTH_IDENTIFIER and AUTH_PASSWORD to exercise password login.');
  if (__ENV.AUTH_IDENTIFIER) {
    const token=authLogin('owner',__ENV.AUTH_IDENTIFIER,__ENV.AUTH_PASSWORD,__ENV.DAIRY_CODE||undefined);
    if (!token) throw new Error('Owner login failed; confirm the dedicated staging account and dairy code.');
    const session=http.get(`${BASE}/api/auth/me`,{headers:{Authorization:`Bearer ${token}`,'X-Request-ID':crypto.randomUUID()},tags:{api:'auth_me'},redirects:0});
    check(session,{'login token opens the authenticated session':x=>x.status===200&&x.json('role')==='OWNER'});
  }
  const r=get('COLLECTOR','bootstrap','/api/v3/collector/offline/bootstrap');
  check(r,{ 'collector bootstrap contains farmer directory': x=>x.status===200 && Array.isArray(x.json('farmers')) });
  return { baseline: Number(r.timings.duration) };
}
export default function () {
  const denied=http.get(`${__ENV.BASE_URL.replace(/\/$/,'')}/api/v3/collector/offline/bootstrap`,{headers:{'X-Request-ID':crypto.randomUUID()},tags:{api:'authz_unauthenticated'},redirects:0});
  check(denied,{'collector endpoint rejects unauthenticated requests':x=>x.status===401||x.status===403});
  const roleDenied=http.get(`${__ENV.BASE_URL.replace(/\/$/,'')}/api/v2/billing/history`,{headers:{Authorization:`Bearer ${TOKEN('COLLECTOR')}`,'X-Request-ID':crypto.randomUUID()},tags:{api:'authz_wrong_role'},redirects:0});
  check(roleDenied,{'collector cannot access owner billing history':x=>x.status===403});
  const item=milkWorkItem(farmers(),(__VU-1)+__ITER*MAX_VUS), f=item.farmer_id, d=item.collection_date, shift=item.shift;
  get('OWNER','owner_home','/api/v2/home');
  get('OWNER','owner_term',`/api/v3/owner/workflow/term?start=${TERM_START}&end=${TERM_END}`);
  get('OWNER','farmer_recent',`/api/v3/owner/workflow/farmers/${f}/recent?limit=10`);
  const id=crypto.randomUUID();
  const body={entries:[{client_request_id:id,farmer_id:f,collection_date:d,shift,milk_type:'cow',quantity_litres:'8.250',operation:'CREATE'}]};
  const w=post('COLLECTOR','milk_batch','/api/v3/collector/collections/batch',body);
  if(w.status===200){const item=asJson(w).results?.[0]; check(item||{}, {'milk row persisted/confirmed':x=>x.state==='confirmed' && !!x.record?.id});
    const retry=post('COLLECTOR','milk_retry','/api/v3/collector/collections/batch',body);
    const retried=asJson(retry).results?.[0];check(retry,{'same request ID safely confirms':x=>x.status===200 && retried?.state==='confirmed'});
  }
  const foreign=foreignFarmerId();
  if(foreign){const isolation=post('COLLECTOR','tenant_isolation','/api/v3/collector/collections/batch',{entries:[{client_request_id:crypto.randomUUID(),farmer_id:foreign,collection_date:d,shift,milk_type:'cow',quantity_litres:'8.000',operation:'CREATE'}]});
    const result=asJson(isolation).results?.[0];check(isolation,{'collector cannot write a farmer in another tenant':x=>x.status===200&&result?.state==='conflict'&&result?.status_code===404});}
  think();
}
