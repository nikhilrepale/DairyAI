import { check } from 'k6';
import { get, post, requireRoles, TENANT_COUNT, MAX_VUS, think } from '../lib/common.js';
const root='/api/v3/owner/workflow';
const mode=__ENV.VERIFICATION_MODE||'read';
if(!['read','single','bulk'].includes(mode)) throw new Error('Invalid VERIFICATION_MODE');
export const options={scenarios:{verification:{executor:'constant-vus',vus:Math.min(TENANT_COUNT,MAX_VUS),duration:__ENV.DURATION||'2m'}},thresholds:{http_req_failed:['rate<0.005'],checks:['rate>0.99'], 'http_req_duration{api:pending_entries}':['p(95)<500']}};
export function setup(){requireRoles('OWNER');if(MAX_VUS<TENANT_COUNT)throw new Error('Need one VU per dairy');}
export default function(){
 const response=get('OWNER','pending_entries',root+'/pending-entries?limit=80');
 if(response.status!==200){think();return;}
 const data=response.json();
 if(!check(data,{'pending response valid':d=>Array.isArray(d.rows)&&Number.isInteger(d.total_pending)&&d.total_pending>=d.rows.length})){think();return;}
 const ready=data.rows.filter(r=>Number(r.fat)>0&&Number(r.snf)>0&&!r.price_error);
 if(mode!=='read'&&ready.length){
  if(mode==='single'){const r=ready[0];post('OWNER','confirm_single',root+`/collections/${r.id}/confirm-send`,{expected_version:r.version,quantity_litres:r.litres,fat:r.fat,snf:r.snf});}
  else {post('OWNER','confirm_bulk',root+'/pending-confirm',{entries:Object.fromEntries(ready.map(r=>[r.id,r.version]))});}
 }
 think();
}
