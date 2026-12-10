import { get, ids, pick, TOKEN, TERM_START, TERM_END, FARMER_ID, MAX_VUS, think } from '../lib/common.js';
const farmers=()=>ids(__ENV.FARMER_IDS);
const ownerVUs=MAX_VUS===1?0:Math.min(MAX_VUS-1,Math.ceil(MAX_VUS*0.8));
export const options={scenarios:{reads:{executor:'ramping-vus',startVUs:1,stages:[{duration:'1m',target:Math.min(10,MAX_VUS)},{duration:'3m',target:MAX_VUS},{duration:'1m',target:0}]}},
 thresholds:{http_req_failed:['rate<0.01'],checks:['rate>0.99'],'http_req_duration{api:owner_home}':['p(95)<500'],
 'http_req_duration{api:owner_term_board}':['p(95)<500'],'http_req_duration{api:owner_term}':['p(95)<500'],
 'http_req_duration{api:owner_farmer_recent}':['p(95)<500'],'http_req_duration{api:farmer_dashboard}':['p(95)<500'],
 'http_req_duration{api:farmer_summary}':['p(95)<500'],'http_req_duration{api:farmer_bills}':['p(95)<500']}};
export function setup(){if(!TOKEN('OWNER')||!TOKEN('FARMER')||farmers().length===0||!FARMER_ID())throw new Error('Dashboard scenario needs owner/farmer tokens and farmer IDs per dairy.');}
export default function(){const f=pick(farmers(),__VU+__ITER);
 const useOwner=MAX_VUS===1?__ITER%5!==0:__VU<=ownerVUs;
 if(useOwner){
  get('OWNER','owner_home','/api/v2/home');
  get('OWNER','owner_term_board',`/api/v2/term-board?start=${TERM_START}&end=${TERM_END}`);
  get('OWNER','owner_term',`/api/v3/owner/workflow/term?start=${TERM_START}&end=${TERM_END}`);
  get('OWNER','owner_farmer_recent',`/api/v3/owner/workflow/farmers/${f}/recent?limit=20`);
 }else{
  get('FARMER','farmer_dashboard',`/api/v3/farmer/dashboard?start=${TERM_START}&end=${TERM_END}`);
  get('FARMER','farmer_summary',`/api/v3/farmer/summary?start=${TERM_START}&end=${TERM_END}`);
  get('FARMER','farmer_bills',`/api/v3/farmer/bills?start=${TERM_START}&end=${TERM_END}`);
 }
 think();
}
