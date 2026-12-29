/* DairyAI V2 — small screens, human approval, server-calculated money.
   No framework or build step; all calls are same-origin FastAPI requests. */
'use strict';
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const storageRead=(storage,key)=>{try{return storage.getItem(key)||''}catch{return ''}};
const storageWrite=(storage,key,value)=>{try{storage.setItem(key,value)}catch{/* Session still works in memory. */}};
const storageForget=(storage,key)=>{try{storage.removeItem(key)}catch{/* Browser storage may be blocked. */}};
const state = {token:storageRead(sessionStorage,'dairyai_token'),session:null,page:'home',lang:storageRead(localStorage,'dairyai_language')||'mr',
  customers:[],products:[],feedTab:'landing',scan:null,scanType:'milk',chartDraft:null,chartSource:null,rateMilk:'cow',ratePurpose:'PURCHASE',currentChart:null,
  start:'',end:'',billing:null,editTarget:null,showAllFarmers:false,scanSelectedFile:null,editReturnPage:'milk',bankPeriod:null,centers:[],customerProfile:null,
   entryDay:'',entryShift:'',workflowStage:'CHECK',workflowCenter:'',workflowSearch:'',workflowHistory:{},
   workflowRows:[],workflowCursor:null,workflowNext:null,workflowEditMode:false,workflowCounts:[],workflowSeq:0,termSent:null,manualKey:null};
const t=(mr,en)=>state.lang==='mr'?mr:en;
const clean=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=v=>new Intl.NumberFormat(state.lang==='mr'?'mr-IN-u-nu-latn':'en-IN',{style:'currency',currency:'INR',minimumFractionDigits:0,maximumFractionDigits:2}).format(Number(v||0));
const num=v=>new Intl.NumberFormat(state.lang==='mr'?'mr-IN-u-nu-latn':'en-IN',{maximumFractionDigits:2}).format(Number(v||0));
// The server supplies UTC; the dairy business clock is IST regardless of device locale.
let v531Clock=null;
function v531SetClock(iso){const n=Date.parse(iso);if(Number.isFinite(n))v531Clock={ms:n,mono:performance.now()};}
function v531Now(){return v531Clock?new Date(v531Clock.ms+Math.max(0,performance.now()-v531Clock.mono)):new Date();}
function today(){return dairyDay();}
function termFor(iso){const [y,m,d]=iso.split('-').map(Number),last=new Date(y,m,0).getDate();return {start:`${y}-${String(m).padStart(2,'0')}-${String(d<=10?1:d<=20?11:21).padStart(2,'0')}`,end:`${y}-${String(m).padStart(2,'0')}-${String(d<=10?10:d<=20?20:last).padStart(2,'0')}`}}
// Bounded and editable term ledgers. Filters survive a refresh, but unsaved values do not.
state.ledgerQ=''; state.ledgerStart=termFor(today()).start; state.ledgerEnd=termFor(today()).end;
state.ledgerOffset=0; state.ledgerRows=[]; state.ledgerNext=null;
state.ledgerActiveId=null;state.ledgerPreviewSeq=0;state.ledgerPreviewTimer=null;
state.feedStart=termFor(today()).start; state.feedEnd=today(); state.feedQ='';state.feedMode='date';state.feedDay=today();state.feedFarmerId=null;
state.feedSort='desc'; state.feedOffset=0; state.feedRows=[]; state.feedNext=null;state.feedShowVoided=false;
Object.assign(state,termFor(today()));
// Scan review selection is per batch; extracted values remain unmodified until edited.
state.scanSelectedIds=new Set();state.scanSelectionBatch=null;state.scanTransferReport=[];
state.scanFastQuery="";state.scanFastFilter="all";state.scanActiveId=null;state.scanFastPreviewSeq=0;state.scanFastPreviewTimer=null;state.scanPhotoZoom=1;state.scanPhotoCache=null;state.scanTransferDate='';state.scanTransferShift='';
// Auto date/shift is based on the dairy's local business day. Owners may override
// the shift while entering a delayed record; it is not a permanent filter.
function dairyDay(){const parts=Object.fromEntries(new Intl.DateTimeFormat('en-GB',
 {timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(v531Now())
 .filter(p=>p.type!=='literal').map(p=>[p.type,p.value]));
 return `${parts.year}-${parts.month}-${parts.day}`;}
function dairyShift(){const hour=Number(new Intl.DateTimeFormat('en-GB',
 {timeZone:'Asia/Kolkata',hour:'2-digit',hourCycle:'h23'}).format(v531Now()));
 return hour<14?'morning':'evening';}
state.entryDay=dairyDay();state.entryShift=dairyShift();
function milkRequestId(){if(globalThis.crypto?.randomUUID)return crypto.randomUUID();
 const a=new Uint8Array(16);if(globalThis.crypto?.getRandomValues)crypto.getRandomValues(a);
 else for(let i=0;i<a.length;i++)a[i]=Math.floor(Math.random()*256);
 return 'manual-'+Array.from(a,n=>n.toString(16).padStart(2,'0')).join('');}
const qs=o=>new URLSearchParams(Object.entries(o).filter(([k,v])=>v!==''&&v!==null&&v!==undefined)).toString();

function alertError(error){const dialog=$('#dialog');if(dialog?.open){let msg=dialog.querySelector('.dialog-error');if(!msg){msg=document.createElement('p');msg.className='notice bad dialog-error';msg.setAttribute('role','alert');dialog.querySelector('.dialog-foot')?.before(msg);}msg.textContent=error.message||String(error);return;}toast(error.message||String(error),true)}
function toast(message,isError=false){const n=$('#toast');n.textContent=message;n.style.background=isError?'#a23c32':'';n.classList.add('show');clearTimeout(toast.timer);toast.timer=setTimeout(()=>{n.classList.remove('show');n.style.background=''},3500)}
function ownerOfflineScope(session=state.session){
 const dairyId=session?.dairy?.id??session?.dairy_id,userId=session?.user?.id??session?.user_id,role=session?.role;
 if(!dairyId||!userId||!role)return '';
 let device=storageRead(localStorage,'dairyai-owner-device');
 if(!device){device=globalThis.crypto?.randomUUID?.()||`device-${Date.now()}-${Math.random().toString(36).slice(2)}`;storageWrite(localStorage,'dairyai-owner-device',device)}
 return `d${dairyId}:u${userId}:r${role}:device:${device}`;
}
const ownerPricing=window.DairyAIOfflinePricing?.createClient({
 scope:()=>ownerOfflineScope()?'owner:'+ownerOfflineScope():'',
 get:()=>api('/api/v3/register/pricing-cache','GET',null,{persist:false,fresh:true})});
function ownerLocalQuote(args,basis){void ownerPricing?.refresh();return ownerPricing?.quote(args,basis);}
function v515QualityIssues(args,basis){return window.DairyAIOfflinePricing?.qualityIssues(ownerPricing?.current(),args,basis)||{};}
function v515QualityMessage(issues){return window.DairyAIOfflinePricing?.qualityMessage(issues,state.lang==='en')||'FAT / SNF';}
function v515Guard(args,basis){const issues=v515QualityIssues(args,basis);if(Object.keys(issues).length)throw Error(v515QualityMessage(issues));}
function v515Mark(fields,args,basis){const issues=v515QualityIssues(args,basis);window.DairyAIOfflinePricing?.markQuality(fields,issues,state.lang==='en');return issues;}
function v515ReviewShifts(id,shift){return '<div class="v515-review-shifts">'+['morning','evening'].map(sh=>'<button type="button" class="v515-shift-button '+(sh===shift?'active':'')+'" data-v515-review-shift="'+id+'" data-shift-value="'+sh+'" aria-pressed="'+(sh===shift)+'" aria-label="'+saleShiftLabel(sh)+'" title="'+saleShiftLabel(sh)+'">'+v515ShiftIcon(sh)+'</button>').join('')+'</div>';}
document.addEventListener('click',e=>{const b=e.target.closest?.('[data-v515-review-shift]');if(!b||b.disabled)return;const field=document.getElementById(b.dataset.v515ReviewShift);if(field){field.value=field.value===b.dataset.shiftValue?'':b.dataset.shiftValue;field.dispatchEvent(new Event('change',{bubbles:true}));}});
function cacheableOwnerRead(path){
 if(path==='/api/v3/register/pricing-cache')return false;
 if(!path.startsWith('/api/')||path.startsWith('/api/auth/'))return false;
 return !/^\/api\/(?:assistant|transliteration|platform-admin|version|health|v2\/bank|v2\/finance\/platform-fees|v2\/rules|v3\/banks\/suggest|v[23]\/push)(?:\/|\?|$)/.test(path);
}
const ownerMasterReads=new Map();
let ownerDataRevision=0;
async function invalidateOwnerFinancialReads(path,scope){
 if(path.includes('/preview')||path.startsWith('/api/auth/')||!scope)return;
 if(/\/register\/(milk|no-milk|supply)|\/term-ledger\/milk\/|\/customers|\/farmers|\/billing\//.test(path))window.DairyAIRegister486?.invalidateProgress('owner:'+scope);
 const cache=window.DairyAIOwnerOffline;
 if(scope===ownerOfflineScope()){
  ownerDataRevision++;milkLookupCache.clear();state.pendingGlobalCount=null;
  if(/rate-chart|bakshis|anamat|kapat|\/customers|\/farmers/.test(path))void ownerPricing?.refresh(true);
  for(const [key,hit] of ownerMasterReads)if(!cache?.affectsRead||cache.affectsRead(path,hit.path))ownerMasterReads.delete(key);
  recentOwnerCache.clear();milkPendingBadge.count=null;
  state.pendingReviewSeed=null;
 }
 await cache?.invalidateWrite?.(scope,path).catch(()=>{});
 v523RefreshFeedReads(scope,path);
 if(scope===ownerOfflineScope()&&(path.startsWith('/api/v3/owner/workflow/')||path.startsWith('/api/v3/owner/term-ledger/')||path.startsWith('/api/v3/register/milk/')||path.startsWith('/api/v2/milk-sales')))schedulePendingRefresh();
}

const OWNER_MASTER_TTL=60000, OWNER_TERM_TTL=30000, OWNER_CHECK_TTL=10000;
const v523FeedReadPaths=new Map();let v523FeedRefreshTimer;
function v523RememberFeedRead(scope,path){if(!scope)return;let seen=v523FeedReadPaths.get(scope);if(!seen){v523FeedReadPaths.clear();v523FeedReadPaths.set(scope,seen=new Set());}seen.delete(path);seen.add(path);if(seen.size>16)seen.delete(seen.values().next().value);}
async function v523FeedRead(path,refresh){
 const scope=ownerOfflineScope(),token=state.token,revision=ownerDataRevision;
 const current=()=>scope===ownerOfflineScope()&&token===state.token&&revision===ownerDataRevision;
 v523RememberFeedRead(scope,path);
 const snapshot=await ownerSnapshot(scope,path);
 if(scope!==ownerOfflineScope()||token!==state.token)throw Error('Account changed');
 if(!current())return api(path,'GET',null,{fresh:navigator.onLine!==false});
 if(snapshot&&!snapshot.dirty){
  if(navigator.onLine!==false&&!ownerSnapshotFresh(snapshot,/^\/api\/feed\/(?:products|dealers)$/.test(path)?OWNER_MASTER_TTL:OWNER_CHECK_TTL))void api(path,'GET',null,{fresh:true}).then(data=>{if(current())refresh?.(data);}).catch(()=>{});
  return snapshot.value;
 }
 // A write marks its affected snapshots dirty before they can be displayed again.
 return api(path,'GET',null,{fresh:navigator.onLine!==false});
}
function v523RefreshFeedReads(scope,path){
 if(scope!==ownerOfflineScope()||navigator.onLine===false||!/^\/api\/(?:feed\/|v2\/feed\/|v3\/register\/feed\/)/.test(path))return;
 // Collapse a keyboard-driven burst into one refresh. Dirty snapshots never
 // become clean until the current server revision is acknowledged.
 const token=state.token;clearTimeout(v523FeedRefreshTimer);
 v523FeedRefreshTimer=setTimeout(()=>{if(scope!==ownerOfflineScope()||token!==state.token||navigator.onLine===false)return;
  const seen=v523FeedReadPaths.get(scope)||new Set();
  const paths=new Set(['/api/feed/products','/api/feed/dealers',...seen]);
  for(const read of paths)if(/^\/api\/feed\/(?:products|dealers|dashboard|accounts|purchase-register\/(?:calendar|day))(?:$|\?)/.test(read))void api(read,'GET',null,{fresh:true}).catch(()=>{});
 },300);
}
function ownerSnapshotFresh(snapshot,ttl){const age=Date.now()-snapshot?.savedAt;return !!snapshot&&!snapshot.dirty&&age>=0&&age<ttl;}
async function ownerSnapshot(scope,path){return window.DairyAIOwnerOffline?.getSnapshot?.(scope,path).catch(()=>undefined);}
function ownerTemporaryReadError(error){return !error.status||error.status>=500||[408,429].includes(error.status);}

// Identity lists used by entry screens may be displayed even during a server
// restart. Background refresh writes the scoped cache, not an active roll
// selection; the next page opening uses the refreshed directory.
async function ownerDisplayRead(path,ttl){
 const scope=ownerOfflineScope(),token=state.token,snapshot=await ownerSnapshot(scope,path);
 if(scope!==ownerOfflineScope()||token!==state.token)throw Error('Account changed');
 if(snapshot){
  const fresh=ownerSnapshotFresh(snapshot,ttl)&&navigator.onLine!==false;
  if(!fresh&&navigator.onLine!==false)void api(path,'GET',null,{fresh:true}).catch(()=>{});
  return {value:snapshot.value,cached:!fresh};
 }
 return {value:await api(path),cached:navigator.onLine===false};
}

const ownerInflightReads=new Map();
let ownerWriteInFlight=0;
function api(path,method='GET',body=null,options={}){
 if(method!=='GET'){ownerWriteInFlight++;return apiImpl(path,method,body,options).finally(()=>ownerWriteInFlight--);}
 const key=JSON.stringify([ownerOfflineScope(),state.token,ownerDataRevision,path,!!options.fresh]);
 if(ownerInflightReads.has(key))return ownerInflightReads.get(key);
 const promise=apiImpl(path,method,body,options).finally(()=>ownerInflightReads.delete(key));
 ownerInflightReads.set(key,promise);return promise;
}
async function apiImpl(path,method='GET',body=null,options={}){
 const revision=ownerDataRevision;
 const isRead=method==='GET',offline=typeof navigator!=='undefined'&&navigator.onLine===false,cache=window.DairyAIOwnerOffline;
 const scope=ownerOfflineScope(),sessionProbe=isRead&&path==='/api/auth/me';
 const masterKey=scope+'|'+state.token+'|'+path,master=isRead&&!!scope&&['/api/customers','/api/feed/products','/api/feed/dealers','/api/v3/centers'].includes(path);
 const requestToken=state.token;
 if(master&&!offline&&!options.fresh){
  const snapshot=await ownerSnapshot(scope,path);
  if(scope!==ownerOfflineScope()||requestToken!==state.token)throw Error('Account changed');
  if(ownerSnapshotFresh(snapshot,OWNER_MASTER_TTL))return snapshot.value;
  if(!cache?.getSnapshot){const hit=ownerMasterReads.get(masterKey);if(hit&&hit.until>Date.now())return hit.value;}
 }
 if(offline&&!isRead)throw new Error('ही कृती करण्यासाठी इंटरनेट जोडणी आवश्यक आहे.');
 if(isRead&&offline){
  if(options.fresh)throw Error('Internet connection unavailable');
  if(sessionProbe&&cache){const saved=await cache.getSession(state.token).catch(()=>undefined);if(saved){state.session=saved;return saved}}
  if(cacheableOwnerRead(path)&&cache){const saved=await cache.get(scope,path).catch(()=>undefined);if(saved!==undefined)return path.includes('/daily-summary?')?{...saved,__offlineCached:true}:saved}
  throw new Error('ही माहिती या फोनवर जतन केलेली नाही. इंटरनेट जोडल्यावर हे पान पुन्हा उघडा.');
 }
 const persistentRevision=isRead&&scope?await cache?.revision?.(scope).catch(()=>undefined):undefined;
 if(scope!==ownerOfflineScope()||requestToken!==state.token)throw Error('Account changed');
 const headers={};if(state.token)headers.Authorization=`Bearer ${state.token}`;
 if(body!==null && !(body instanceof FormData))headers['Content-Type']='application/json';
 try{
  const res=await fetch(path,{method,headers,cache:'no-store',signal:(isRead||path.startsWith('/api/feed/purchase-register/')||['/api/v3/owner/workflow/manual','/api/v3/owner/workflow/manual/batch','/api/feed/sales','/api/feed/sales/bulk'].includes(path))?globalThis.AbortSignal?.timeout?.(20000):undefined,body:body===null?undefined:body instanceof FormData?body:JSON.stringify(body)});
  if(res.ok&&res.headers?.get){const stamp=res.headers.get('Date');if(stamp)v531SetClock(stamp);}
  let result;try{result=await res.json()}catch{if(res.ok)throw Error('Invalid server acknowledgement');result={detail:`Server returned ${res.status}`}}
  if(!res.ok){let d=result.detail||result.message||`HTTP ${res.status}`;if(Array.isArray(d))d=d.map(e=>`${(e.loc||[]).slice(1).join('.')||'field'}: ${e.msg||String(e)}`).join('; ');const error=new Error(typeof d==='string'?d:JSON.stringify(d));error.status=res.status;error.retryAfter=res.headers.get('Retry-After');error.requestId=res.headers.get('x-request-id');if(error.requestId)error.message+=' · Ref '+error.requestId;throw error}
  if(scope!==ownerOfflineScope()||requestToken!==state.token)throw Error('Account changed');
  if(sessionProbe&&cache&&state.token){state.session=result;await cache.putSession(state.token,result).catch(()=>{})}
  else if(isRead&&options.persist!==false&&revision===ownerDataRevision&&cacheableOwnerRead(path)&&cache&&scope){
   const save=()=>cache.put(scope,path,result,persistentRevision).catch(()=>{});
   if(path.startsWith('/api/v2/billing/')||path.startsWith('/api/v2/owner-summary?'))void save();else await save();
  }
  if(!isRead)await invalidateOwnerFinancialReads(path,scope);
  if(method!=='GET'&&path.startsWith('/api/v3/owner/workflow/'))recentOwnerCache.clear();
  if(master&&revision===ownerDataRevision&&scope===ownerOfflineScope()){if(ownerMasterReads.size>=32)ownerMasterReads.clear();ownerMasterReads.set(masterKey,{path,value:result,until:Date.now()+OWNER_MASTER_TTL});}
  return result;
 }catch(error){
  if(isRead&&!options.fresh&&cache&&scope===ownerOfflineScope()&&requestToken===state.token&&!/^\/api\/(?:v3\/owner\/(?:workflow|term-ledger)|v2\/billing)/.test(path)&&(!error.status||error.status>=500||error.status===408||error.status===429)){
   if(sessionProbe){const saved=await cache.getSession(state.token).catch(()=>undefined);if(saved){state.session=saved;return saved}}
   if(cacheableOwnerRead(path)){const saved=await cache.get(scope,path).catch(()=>undefined);if(saved!==undefined)return path.includes('/daily-summary?')?{...saved,__offlineCached:true}:saved}
  }
  throw error;
 }
}
// Only endpoints with existing server-side idempotency are replayed automatically.
let ownerSyncRunning=false, ownerFlushPromise=null;
const ownerSubmitting=new Set();
// Older unresolved records can affect carry-forward balances; future records cannot.
function ownerPendingForBilling(snapshot,end){
 const relevant=date=>{if(typeof date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(date))return true;const parsed=new Date(date+'T00:00:00Z');return !Number.isFinite(parsed.getTime())||parsed.toISOString().slice(0,10)!==date||date<=end;};
 const queue=snapshot.queue.filter(r=>{
  const body=r.body||{};
  if(r.path==='/api/feed/sales/bulk')return !Array.isArray(body.sales)||!body.sales.length||body.sales.some(x=>relevant(x.sale_date||body.sale_date));
  if(r.path==='/api/feed/sales')return relevant(body.sale_date);
  if(r.path==='/api/v3/owner/workflow/manual')return relevant(body.collection_date);
  return true;
 });
 return {queue,drafts:snapshot.drafts.filter(d=>relevant(d.date)),quickDraft:snapshot.quickDraft&&relevant(snapshot.quickDraft.day)?snapshot.quickDraft:null};
}
function ownerPendingCount(p){return p.queue.length+p.drafts.length+(p.quickDraft?1:0);}
function ownerIncludeQuickDraft(snapshot,scope){
 const d=state.quickDraft;return {...snapshot,quickDraft:d?.scope===scope&&['litres','fat','snf'].some(k=>d[k]!=null&&d[k]!=='')?d:null};
}
async function ownerBillingReadiness(end){
 const scope=ownerOfflineScope(),store=window.DairyAIOwnerOffline;
 if(!scope||!store?.pendingSnapshot)throw Error(t('फोनमधील नोंदी तपासता आल्या नाहीत. नोंदी हटवू नका.','Cannot verify local records. Do not clear app data.'));
 if(termUI.scope===scope){
  await Promise.allSettled([...termUI.writes.values()]);
  if(termUI.errors.size)throw Error(t('मसुदा जतन झाला नाही. नोंद पुन्हा उघडा.','A draft could not be saved. Reopen the entry.'));
 }
 const snapshot=await store.pendingSnapshot(scope);
 if(scope!==ownerOfflineScope())throw Error('Account changed');
 return ownerPendingForBilling(ownerIncludeQuickDraft(snapshot,scope),end);
}
function ownerPendingLabel(p){
 return [p.queue.length?t('बाकी','Pending')+': '+p.queue.length:'',(p.drafts.length||p.quickDraft)?t('मसुदे','Drafts')+': '+(p.drafts.length+(p.quickDraft?1:0)):''].filter(Boolean).join(' · ');
}
async function ownerQueueStatus(){
 const scope=ownerOfflineScope(),box=$('#ownerSyncStatus'),store=window.DairyAIOwnerOffline;
 if(!scope||!store)return;
 const billing=$('#v480BillingPending'),end=state.end;
 try{
  const p=ownerIncludeQuickDraft(await store.pendingSnapshot(scope),scope);if(scope!==ownerOfflineScope())return;
  if(box&&box.isConnected){
   const critical=p.queue.some(r=>r.error&&!r.retry_exhausted)||!!(ownerSyncPaused()&&p.queue.length);
   box.hidden=!ownerPendingCount(p);box.dataset.syncCritical=String(critical);
   box.textContent='';
   if(ownerPendingCount(p))box.append(v479Button(ownerPendingLabel(p),()=>openOwnerPending()));
   if(ownerSyncPaused()&&p.queue.length&&navigator.onLine!==false){
    box.append(v479Button(t('PIN टाका','Enter PIN'),()=>{window.DairyAISession?.clear();state.token='';storageForget(sessionStorage,'dairyai_token');storageForget(sessionStorage,'dairyai-v3-token');registering=false;ownerUseFullLogin=false;authPage();}));
   }
  }
  if(billing?.isConnected&&state.end===end){
   const relevant=ownerPendingForBilling(p,end);billing.replaceChildren();const final=billing.closest?.('.settlement-workspace')?.querySelector('[data-action="finalizeBills"]');if(final?.dataset.v496Ready==='true')final.disabled=ownerPendingCount(relevant)>0;
   if(ownerPendingCount(relevant))billing.append(v479Button(ownerPendingLabel(relevant)+' · '+t('तपासा','Review'),()=>openOwnerPending(end)));
  }
 }catch(e){
  for(const el of [box,billing])if(el?.isConnected){el.hidden=false;el.textContent=t('फोनमधील नोंदी तपासता आल्या नाहीत. नोंदी हटवू नका.','Cannot read local records. Do not clear app data.');}
  if(box)box.dataset.syncCritical='true';
 }
}
function ownerPendingIdentity(d){
 const f=(state.customers||[]).find(x=>Number(x.id)===Number(d.farmer_id||d.expected_farmer_id||d.customer_id));
 const c=(state.centers||[]).find(x=>Number(x.id)===Number(d.center_id));
 return [d.roll? t('रोल','Roll')+' '+d.roll:'',f?.name||((d.farmer_id||d.expected_farmer_id||d.customer_id)?t('शेतकरी क्र.','Farmer ID')+' '+(d.farmer_id||d.expected_farmer_id||d.customer_id):''),c?.name||(d.center_id?t('केंद्र','Centre')+' '+d.center_id:''),d.date||d.collection_date||d.sale_date||'',d.shift==='morning'?t('सकाळ','Morning'):d.shift==='evening'?t('संध्याकाळ','Evening'):''].filter(Boolean).join(' · ');
}
async function ownerOpenPendingDraft(d){
 const scope=ownerOfflineScope(),range=termFor(d.date);
 if(!d.farmer_id||!d.center_id||!validCalendarDate(d.date))throw Error(t('मसुदा बॅकअप तपासा','Review the draft backup'));
 if(scope!==ownerOfflineScope())throw Error('Account changed');
 closeModal();state.termOpenEntry={farmer:String(d.farmer_id),day:d.date,shift:d.shift,center:String(d.center_id),recoveryKey:d.key};
 state.ledgerStart=range.start;state.ledgerEnd=range.end;state.workflowStage='TERM';await go('check');
}
async function ownerArchiveDraft(scope,d){
 if(scope!==ownerOfflineScope())throw Error('Account changed');
 if(termUI.scope===scope){await Promise.allSettled([...termUI.writes.values()]);if(termUI.errors.has(d.key))throw Error(t('मसुदा जतन झाला नाही','Could not save draft'));}
 if(scope!==ownerOfflineScope())throw Error('Account changed');
 if(!await window.DairyAIOwnerOffline.archivePending(scope,'draft',d))throw Error(t('मसुदा बदलला आहे. पुन्हा तपासा.','Draft changed. Review again.'));
 if(termUI.scope===scope){termUI.drafts.delete(d.key);termUI.errors.delete(d.key);if($('#compactTermRows'))termPaintRows();}
 void ownerQueueStatus();
}
async function openOwnerPending(end=null){
 const scope=ownerOfflineScope(),store=window.DairyAIOwnerOffline;
 if(!scope||!store)throw Error('Account unavailable');
 const snapshot=ownerIncludeQuickDraft(await store.pendingSnapshot(scope),scope);
 const [customers,centers]=await Promise.all([state.customers.length?null:ownerDisplayRead('/api/customers',OWNER_MASTER_TTL).catch(()=>null),state.centers.length?null:ownerDisplayRead('/api/v3/centers',OWNER_MASTER_TTL).catch(()=>null)]);
 if(scope!==ownerOfflineScope())throw Error('Account changed');
 if(customers&&Array.isArray(customers.value))state.customers=customers.value;if(centers&&Array.isArray(centers.value?.centers))state.centers=centers.value.centers;
 const p=end?ownerPendingForBilling(snapshot,end):snapshot;
 const current=()=>{if(scope!==ownerOfflineScope())throw Error('Account changed');};
 showModal(t('फोनमधील नोंदी','Records on this phone'),'<div id="v480PendingList" class="v480-pending"></div>');
 const host=$('#v480PendingList');
 const note=(message,parent=host)=>{const el=document.createElement('p');el.textContent=message;parent.append(el);};
 note(end?t('या बिलावर परिणाम करणाऱ्या स्थानिक नोंदी','Local records affecting this bill')+' · '+end:t('मसुदा म्हणजे अजून जतन न केलेली नोंद. Sync बाकी म्हणजे जतन केलेली नोंद.','Drafts have not been submitted. Awaiting sync means the entry was submitted.'));
 if(!ownerPendingCount(p))note(t('या बिलासाठी फोनवरील नोंदी बाकी नाहीत.','No local records pending for this selection.'));
 if(p.queue.length)host.append(v479Button(t('पुन्हा Sync करा','Sync now'),async()=>{current();await ownerFlushQueue();current();await openOwnerPending(end);},true));
 for(const r of p.queue){
  const body=r.body||{},card=document.createElement('section');host.append(card);
  note((r.path==='/api/v3/owner/workflow/manual'?t('दूध','Milk'):t('पशुखाद्य','Feed'))+' · '+ownerPendingIdentity(body),card);
  if(body.quantity_litres!=null)note(milkDecimal(body.quantity_litres)+' L · FAT '+milkDecimal(body.fat??'—')+' · SNF '+milkDecimal(body.snf??'—'),card);
  if(r.path==='/api/feed/sales/bulk'){note((body.sales||[]).length+' '+t('नोंदी','entries'),card);for(const sale of body.sales||[])note(ownerPendingIdentity(sale),card);}
  note(r.error||t('सर्व्हरवर पाठवणे बाकी','Waiting for server acknowledgement'),card);
  if(r.error&&!r.retry_exhausted){
   card.append(v479Button(t('पुन्हा प्रयत्न','Retry'),async()=>{current();if(!confirm(t('हीच नोंद पुन्हा पाठवायची?','Retry this exact entry?')))return;if(!await store.retryPending(scope,r))throw Error(t('नोंद बदलली आहे','Record changed'));current();await ownerFlushQueue();current();await openOwnerPending(end);}));
   card.append(v479Button(t('बाजूला जतन करा','Set aside'),async()=>{current();if(!confirm(t('ही नोंद चुकीची किंवा आधीच जतन झाली आहे हे तपासले आहे का? या बिलात ती धरली जाणार नाही. मूळ माहिती बॅकअपमध्ये राहील.','Confirm this record is incorrect or already saved. It will not be included in this bill. The original is preserved in recovery.')))return;if(!await store.archivePending(scope,'outbox',r))throw Error(t('नोंद बदलली आहे','Record changed'));if(termUI.scope===scope&&r.path==='/api/v3/owner/workflow/manual')termUI.queued.delete(termQueueKey(r.body));void ownerQueueStatus();await openOwnerPending(end);}));
  }
 }
 if(p.quickDraft){
  const d=p.quickDraft,card=document.createElement('section');host.append(card);
  note(t('अपूर्ण दूध नोंद','Unfinished milk entry form')+' · '+ownerPendingIdentity({...d,date:d.day,center_id:d.center}),card);
  note((d.litres||'—')+' L · FAT '+(d.fat||'—')+' · SNF '+(d.snf||'—'),card);
  card.append(v479Button(t('दूध नोंद उघडा','Open milk entry'),async()=>{current();closeModal();await go('milk',{entry:true});},true));
 }
 for(const d of p.drafts){
  const card=document.createElement('section');host.append(card);note(ownerPendingIdentity(d),card);
  note(t('मसुदा','Draft')+' · '+(d.litres||'—')+' L · FAT '+(d.fat||'—')+' · SNF '+(d.snf||'—'),card);
  note(termDraftComplete(d)?t('जतन करणे बाकी','Not submitted'):t('लिटर, FAT किंवा SNF अपूर्ण','Missing/invalid litres, FAT or SNF'),card);
  card.append(v479Button(t('नोंद उघडा','Open entry'),()=>{current();return ownerOpenPendingDraft(d);},true));
  card.append(v479Button(t('मसुदा बाजूला ठेवा','Set aside draft'),async()=>{current();if(!confirm(t('ही नोंद या बिलात धरायची नाही? मसुदा फोन आणि बॅकअपमध्ये जतन राहील.','Exclude this draft from billing? The original remains on the phone and in recovery backup.')))return;await ownerArchiveDraft(scope,d);await openOwnerPending(end);}));
 }
 if(snapshot.archives.length){
  const details=document.createElement('details'),summary=document.createElement('summary');summary.textContent=t('बाजूला जतन केलेले','Preserved records')+' ('+snapshot.archives.length+')';details.append(summary);host.append(details);
  for(const a of snapshot.archives){
   const d=a.kind==='draft'?a.source.draft:a.source.body,card=document.createElement('section');details.append(card);note(ownerPendingIdentity(d||{}),card);
   if(d?.litres||d?.quantity_litres)note((d.litres||d.quantity_litres)+' L · FAT '+(d.fat||'—')+' · SNF '+(d.snf||'—'),card);
   if(a.kind==='draft')card.append(v479Button(t('मसुदा परत आणा','Restore draft'),async()=>{
    current();if(navigator.onLine===false)throw Error(t('इंटरनेट आवश्यक','Internet required'));
    const locked=await api('/api/v3/owner/term-ledger/locked?'+qs({start:d.date,end:d.date}),'GET',null,{fresh:true,persist:false});current();
    if(locked.periods?.some(x=>x.start<=d.date&&d.date<=x.end))throw Error(t('बिल अंतिम झाले आहे. बॅकअप जतन ठेवा.','Bill finalized. Keep the recovery backup for a formal correction.'));
    if(!await store.restoreDraft(scope,a.key))throw Error(t('स्थानिक मसुदा आधीच आहे','An active draft already exists'));void ownerQueueStatus();await openOwnerPending(end);
   }));
  }
 }
 host.append(v479Button(t('नोंदींचा बॅकअप','Recovery backup'),ownerRecoveryBackup));
}
let ownerPaused=null;
function ownerSyncPaused(){return ownerPaused?.token===state.token&&ownerPaused?.scope===ownerOfflineScope()?ownerPaused:null;}
function ownerWriteAcknowledged(r,result){
 if(r.path==='/api/feed/sales/bulk')return Array.isArray(result?.sales)&&result.sales.length===r.body.sales.length&&result.sales.every(x=>Number(x.id)>0);
 return Number(r.path==='/api/feed/sales'?result?.sale?.id:result?.id)>0;
}
function ownerFlushQueue(){
 if(ownerFlushPromise)return ownerFlushPromise;
 ownerFlushPromise=flushOwnerQueueOnce().finally(()=>{ownerFlushPromise=null;});
 return ownerFlushPromise;
}
let ownerRetryTimer=null,ownerRetryAt=0;
function scheduleOwnerFlush(delay=0){
 if(!state.session||navigator.onLine===false||ownerSyncPaused())return;
 const due=Date.now()+Math.max(0,delay);
 if(ownerRetryTimer&&ownerRetryAt<=due)return;
 clearTimeout(ownerRetryTimer);ownerRetryAt=due;
 ownerRetryTimer=setTimeout(()=>{ownerRetryTimer=null;void ownerFlushQueue()},Math.max(0,due-Date.now()));
}
function ownerRetryDelay(e,n){
 if(window.DairyAISyncPolicy?.retryDelay)return window.DairyAISyncPolicy.retryDelay(e.retryAfter,n);
 const seconds=Number(e.retryAfter),retry=e.retryAfter?(Number.isFinite(seconds)?seconds*1000:Date.parse(e.retryAfter)-Date.now()):0;
 return Math.max(Number.isFinite(retry)?retry:0,Math.min(300000,2000*2**Math.min(8,n-1))*(.75+Math.random()*.5));
}
// Retry independent milk even if an earlier operation is delayed; keep feed writes FIFO.
function ownerDrainCandidates(queue,now=Date.now()){
 const milk='/api/v3/owner/workflow/manual',feed=queue.find(r=>r.path!==milk);
 return queue.filter(r=>(r.path===milk||r===feed)&&(r.next_attempt_at||0)<=now);
}
function ownerNextDrain(queue){
 const milk='/api/v3/owner/workflow/manual',feed=queue.find(r=>r.path!==milk);
 return Math.min(...queue.filter(r=>r.path===milk||r===feed).map(r=>r.next_attempt_at||0));
}
async function flushOwnerQueueOnce(){
 if(ownerSyncRunning||navigator.onLine===false||!state.session||ownerSyncPaused())return;
 const scope=ownerOfflineScope(), token=state.token, store=window.DairyAIOwnerOffline;if(!scope||!store)return;
 ownerSyncRunning=true;void ownerQueueStatus();
 let acknowledged=0;const drainStarted=Date.now();
 const same=()=>scope===ownerOfflineScope()&&token===state.token&&navigator.onLine!==false;
 const flush=async()=>{
  while(same()){
   const allQueue=await store.queueList(scope);
   for(let i=0;i<allQueue.length;i++)if(allQueue[i].retry_exhausted){
    allQueue[i]=window.DairyAISyncPolicy.recover(allQueue[i]);await store.queueWrite(scope,allQueue[i]);
   }
   const policy=window.DairyAISyncPolicy;
   for(const r of allQueue.filter(r=>r.path==='/api/v3/owner/workflow/manual'&&r.error&&!r.retry_exhausted&&policy.definitiveQualityRejection({state:'invalid',status_code:422,error:r.error}))){
    if(await store.archivePending(scope,'outbox',r)){if(termUI.scope===scope)termUI.queued.delete(termQueueKey(r.body));}
   }
   for(const r of allQueue.filter(r=>!r.error&&(!policy.supported(r)||!['/api/v3/owner/workflow/manual','/api/feed/sales','/api/feed/sales/bulk'].includes(r.path)))){
    r.error='Unsupported offline payload; preserve original for recovery';r.retry_exhausted=false;await store.queueWrite(scope,r);
   }
   const queue=allQueue.filter(r=>!r.error);
   if(!queue.length)break;
   const due=ownerDrainCandidates(queue);
   if(!due.length){scheduleOwnerFlush(ownerNextDrain(queue)-Date.now());break;}
   const first=due[0], milk=first.path==='/api/v3/owner/workflow/manual';
   const batch=milk?due.filter(r=>r.path===first.path).slice(0,window.DairyAISyncPolicy?.batchSize||15):[first];
   for(const r of batch){r.retry_count=(r.retry_count||0)+1;r.last_attempt_at=new Date().toISOString();await store.queueWrite(scope,r);}
   try{
    if(milk){
     const result=await policy.isolate422(entries=>api('/api/v3/owner/workflow/manual/batch','POST',{entries,queue_metrics:policy.summarize(allQueue,drainStarted)}),batch.map(policy.ownerWire),'client_request_id');
     const acks=[];let missing=false;
     for(const r of batch){
      const out=result.results?.find(x=>x.client_request_id===r.id);
      if(out?.state==='confirmed'&&ownerWriteAcknowledged(r,out.record))acks.push({operation:r,record:out.record});
      else if(out&&['conflict','invalid'].includes(out.state)&&window.DairyAISyncPolicy.classify({status:out.status_code||409})!=='retry'){
       const rejected={...r,error:out.error||'Review required'};
       await store.queueWrite(scope,rejected);
       if(policy.definitiveQualityRejection(out)&&await store.archivePending(scope,'outbox',rejected)){
        if(termUI.scope===scope){termUI.queued.delete(termQueueKey(r.body));termUI.recentSaved=(termUI.recentSaved||[]).filter(x=>x.request_id!==r.id);}
        if(same())toast(t('चुकीची दूध नोंद Sync मधून काढली · बॅकअपमध्ये जतन','Invalid milk entry removed from sync · preserved in recovery'),true);
       }
      }
      else missing=true;
     }
     if(acks.length){
      await store.queueAcknowledgeMany(scope,acks);
      for(const {operation,record} of acks){acknowledged++;if(same()){if(typeof termQueueAcknowledged==='function')termQueueAcknowledged(scope,operation,record);}}
     }
     if(missing)throw Error('Server acknowledgement missing record ID');
    }else{
     const result=await api(first.path,'POST',policy.ownerWire(first));
     if(!ownerWriteAcknowledged(first,result))throw Error('Server acknowledgement missing record ID');
     await store.queueRemove(scope,first.id);acknowledged++;
    }
   }catch(e){
    if([401,403].includes(e.status)){ownerPaused={token,scope};break;}
    const remaining=new Map((await store.queueList(scope)).map(r=>[r.id,r]));
    for(const r of batch){
     if(!remaining.has(r.id)||remaining.get(r.id).error)continue;
     if((window.DairyAISyncPolicy?.classify(e)??(!e.status||e.status>=500||[408,425,429].includes(e.status)?'retry':'review'))==='retry'){
      const next=window.DairyAISyncPolicy?.deferred(r,e)??{...r,next_attempt_at:Date.now()+ownerRetryDelay(e,r.retry_count),error:null,retry_exhausted:false};
      await store.queueWrite(scope,next);
      scheduleOwnerFlush(Math.max(0,next.next_attempt_at-Date.now()));
     }else await store.queueWrite(scope,{...r,error:e.message||'नोंद तपासा'});
    }
    break;
   }
   await new Promise(resolve=>setTimeout(resolve,window.DairyAISyncPolicy?.batchDelay?.()??1500));
  }
 };
 try{if(navigator.locks)await navigator.locks.request('dairyai-owner-outbox:'+scope,{ifAvailable:true},lock=>lock?flush():scheduleOwnerFlush(3000));else if(!await store.withSyncLock(scope,flush))scheduleOwnerFlush(3000);}
 catch(e){scheduleOwnerFlush(5000);}
 finally{ownerSyncRunning=false;void ownerQueueStatus();if(!acknowledged&&same()&&state.page==='milk')void refreshQuickRegister({localOnly:true});if(same()&&!ownerSyncPaused()){try{const pending=(await store.queueList(scope)).filter(r=>!r.error||r.retry_exhausted);if(pending.length)scheduleOwnerFlush(Math.max(1500,ownerNextDrain(pending)-Date.now()));}catch(e){scheduleOwnerFlush(5000);}}if(acknowledged&&same()){
  if(typeof schedulePendingRefresh==='function')schedulePendingRefresh();
  if(state.page==='milk')void refreshQuickRegister();
  if(state.page==='feed'&&$('#feedQuickHistory'))void refreshFeedQuick();
  if(state.page==='feed'&&$('#feedLedgerRows')&&!$('#v517SaleEditForm'))void feedLedgerLoad().catch(()=>{});
  if(state.page==='home'&&typeof homePage==='function')void homePage(true).catch(()=>{});
 }}
}
function milkDuplicateError(entry){return Object.assign(Error(t('या दिवशी व पाळीत दूध नोंद आधीच आहे. संपादनासाठी सर्व नोंदी उघडा.','Milk entry already exists for this date and shift. Open Full term to edit.')),{status:409,duplicate:entry});}
const milkLookupCache=new Map();
async function ownerExistingMilk(scope,body,online=true){
 const store=window.DairyAIOwnerOffline;
 let entry=await store.findMilk(scope,body);
 if(entry?.local||!online||navigator.onLine===false)return entry;
 const revision=ownerDataRevision,persistentRevision=await store.revision(scope);
 const key=[scope,revision,persistentRevision,body.expected_farmer_id,body.collection_date,body.shift,body.milk_type].join('|');
 let cached=milkLookupCache.get(key);
 if(!cached||Date.now()-cached.at>3500){
  const promise=api('/api/v3/owner/workflow/farmers/'+Number(body.expected_farmer_id)+'/entry?'+qs({collection_date:body.collection_date,shift:body.shift,milk_type:body.milk_type}),'GET',null,{fresh:true,persist:false});
  cached={at:Date.now(),promise};milkLookupCache.set(key,cached);
  if(milkLookupCache.size>32)milkLookupCache.delete(milkLookupCache.keys().next().value);
  promise.catch(()=>{if(milkLookupCache.get(key)===cached)milkLookupCache.delete(key);});
 }
 try{
  const result=await cached.promise;
  if(scope!==ownerOfflineScope())throw Object.assign(Error('Account changed'),{status:403});
  if(!result||!Object.prototype.hasOwnProperty.call(result,'entry'))throw Error('Invalid milk lookup');
  if(revision!==ownerDataRevision||persistentRevision!==await store.revision(scope))return ownerExistingMilk(scope,body,online);
  await store.rememberMilk(scope,body,result.entry??null,persistentRevision);
  if(revision!==ownerDataRevision||persistentRevision!==await store.revision(scope))return ownerExistingMilk(scope,body,online);
  return (await store.findMilk(scope,body))||result.entry||null;
 }catch(e){if(!ownerTemporaryReadError(e))throw e;}
 return entry;
}
async function ownerRecoveryBackup(){
 const scope=ownerOfflineScope();if(!scope)throw Error('खाते तपासा');
 const snapshot=await window.DairyAIOwnerOffline.recoverySnapshot(scope);
 if(scope!==ownerOfflineScope())throw Error('Account changed');
 window.DairyAISyncPolicy.downloadRecovery(snapshot,'owner');
}
async function ownerDurablePost(path,body,draftKey=null){
 const scope=ownerOfflineScope(), store=window.DairyAIOwnerOffline;
 const id=body.client_request_id||body.idempotency_key||(path==='/api/feed/sales/bulk'&&body.sales?.length?'bulk-'+body.sales[0].idempotency_key:null);
 if(path.endsWith('/manual')){const farmer=state.customers.find(c=>Number(c.center_id)===Number(body.center_id)&&String(c.code)===body.roll);if(!farmer||(body.expected_farmer_id!=null&&Number(body.expected_farmer_id)!==Number(farmer.id)))throw Error('शेतकरी व केंद्र तपासा; यादी अद्ययावत करा');body={...body,expected_farmer_id:farmer.id,milk_type:body.milk_type||defaultMilkType(farmer),quality_policy:515};v515Guard(body);if(!(Number(body.fat)>0&&Number(body.fat)<=15&&Number(body.snf)>0&&Number(body.snf)<=20))throw Error(t('FAT व SNF दोन्ही भरा','Enter both FAT and SNF'));}
 if(!scope||!id)throw Error('खाते किंवा नोंद क्रमांक उपलब्ध नाही');
 // If local storage is unavailable, do not silently fall back to an unsafe
 // network write: an interrupted response could otherwise lose the request ID.
 if(!store)throw Error('ऑफलाइन जतन सुविधा लोड झाली नाही. ॲप अपडेट करा.');
 const key=scope+'|'+id;
 if(ownerSubmitting.has(key))throw Error('ही नोंद जतन होत आहे');
 ownerSubmitting.add(key);
 try{
  const operation={id,path,body,at:Date.now(),retry_count:0,payload_schema_version:path.endsWith('/manual')&&body.submission_mode==='REVIEW'?2:1};
  if(path.endsWith('/manual')){
   const local=await store.findMilk(scope,body);
   const existing=local&&!local.local&&navigator.onLine!==false?await ownerExistingMilk(scope,body):local;if(existing)throw milkDuplicateError(existing);
   if(scope!==ownerOfflineScope())throw Error('Account changed');
   const duplicate=await store.enqueueMilk(scope,operation,draftKey);if(duplicate)throw milkDuplicateError(duplicate);
  }else if(path==='/api/feed/sales'||path==='/api/feed/sales/bulk'){const duplicate=store.enqueueFeed?await store.enqueueFeed(scope,operation,draftKey):null;if(duplicate)throw Error(t('खाद्य आधीच नोंदले आहे','Feed already recorded'));if(!store.enqueueFeed)await store.queueWrite(scope,operation,draftKey);}else await store.queueWrite(scope,operation,draftKey);
  void ownerQueueStatus();
  if(path.endsWith('/manual')){scheduleOwnerFlush(0);return {queued:true,error:null};}
  if(navigator.onLine!==false)await ownerFlushQueue();
  const pending=(await store.queueList(scope)).find(r=>r.id===id);
  return {queued:!!pending,error:pending?.error||null};
 }finally{ownerSubmitting.delete(key);}
}
window.addEventListener('online',()=>{scheduleOwnerFlush(window.DairyAISyncPolicy?.reconnectDelay?.()??1500);void ownerQueueStatus();if($('#termSaveNext'))termUpdateFooter();schedulePendingRefresh();if(state.page==='milk')void refreshQuickRegister();if(state.session&&state.page==='home')void homePage(true).catch(()=>{})});
window.addEventListener('offline',()=>{void ownerQueueStatus();if($('#termSaveNext'))termUpdateFooter()});

document.addEventListener('visibilitychange',()=>{if(!document.hidden){scheduleOwnerFlush(window.DairyAISyncPolicy?.reconnectDelay?.()??1500);if(state.session&&['milk','check'].includes(state.page))schedulePendingRefresh();else if(state.session&&state.page==='home')void homePage().catch(()=>{});}});
window.DairyAIUpdateGuard=async()=>{
 // Management is a navigation-only screen, including its manual update button.
 // Other workspaces may contain unsaved forms: never bypass their safe boundary.
 const safePage=()=>['home','management'].includes(state.page)&&!!state.session;
 if(!state.session){
   const form=document.getElementById('authForm');
   const typed=form&&Array.from(form.querySelectorAll('input')).some(input=>input.value.trim()!=='');
   return {home:!!form&&!form.closest('[hidden]'),blocked:!!(typed||ownerWriteInFlight||form?.querySelector('button[type="submit"]:disabled'))};
 }
 const home=safePage();
 if(!home)return {home:false,blocked:true};
 const scope=ownerOfflineScope(),token=state.token,store=window.DairyAIOwnerOffline;
 if(!store||!scope)return {home:true,blocked:true};
 // Reading both stores proves the account's durable outbox and drafts are
 // accessible. Pending, conflicted and retryable records need NOT be synced
 // before a release; the new app opens the same IDB and replays them unchanged.
 const [,drafts]=await Promise.all([store.queueList(scope),store.draftList(scope)]);
 const persisted=new Map(drafts.map(d=>[d.key,d]));
 const worksheet=typeof v532Editor!=='undefined'&&v532Editor?.host.isConnected?v532Editor:null;
 const busy=worksheet?.busy||globalThis.document?.querySelector('.v486-batch [data-save]:disabled')?.disabled||ownerWriteInFlight||ownerSyncRunning||ownerSubmitting.size||termUI.saving||termUI.writes.size||saleUI.saving||feedQuickUI.busy||v500Advance.busy||rateStudio.loading||state.reviewBusy;
 // A quick entry containing only a selected farmer is not an unsaved milk record.
 const quick=state.quickDraft;
 const dirty=worksheet?.dirty||(!!feedQuickUI.receiptDraft?.length||!!feedQuickUI.stockRequest)&&!v514ReceiptRecovery(scope)||v500AdvanceDirty()||!!saleUI.termDraft&&JSON.stringify(saleUI.termDraft.body)!==JSON.stringify(saleUI.termDraft.original)||!!(quick&&['litres','fat','snf'].some(k=>quick[k]!==''&&quick[k]!=null))||
   !!termUI.errors.size||[...termUI.drafts].some(([key,draft])=>
     termUI.scope!==scope||JSON.stringify(persisted.get(key))!==JSON.stringify(draft));
 return {home:safePage()&&scope===ownerOfflineScope()&&state.token===token,
   blocked:!!(busy||dirty),message:dirty?t('अपूर्ण नोंदी आधी फोनवर जतन करा.','Save unfinished entries on this device first.'):busy?t('नोंदी जतन होत आहेत. थोडे थांबा.','Saving records. Please wait.'):undefined};
};
const post=(p,b)=>api(p,'POST',b),put=(p,b)=>api(p,'PUT',b);
const run=async fn=>{try{return await fn()}catch(e){alertError(e);return null}};
const loading=()=>'<div class="loading">'+t('माहिती येत आहे…','Loading…')+'</div>';
const empty=(msg=t('नोंदी उपलब्ध नाहीत','Nothing to show yet'))=>`<div class="empty"><span class="symbol">☘</span>${clean(msg)}</div>`;
const pill=(text,type='')=>`<span class="pill ${type}">${clean(text)}</span>`;
const stat=(label,value,note='',icon='◈')=>`<div class="card statcard"><div class="statlabel">${label}<span class="stat-icon">${icon}</span></div><div class="statvalue">${value}</div><div class="statnote">${note}</div></div>`;
const panel=(heading,content,extra='')=>`<section class="panel"><div class="panelhead"><h2>${heading}</h2>${extra}</div>${content}</section>`;
const table=(heads,rows)=>`<div class="scrolltable"><table><thead><tr>${heads.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows||`<tr><td colspan="${heads.length}">${empty()}</td></tr>`}</tbody></table></div>`;
const btn=(text,action,css='outline',extra='')=>`<button class="btn ${css}" data-action="${action}" ${extra}>${text}</button>`;
const input=(id,label,value='',type='text',extra='')=>`<div class="field"><label for="${id}">${label}</label><input id="${id}" type="${type}" value="${clean(value)}" ${extra}></div>`;
const select=(id,label,options,value)=>`<div class="field"><label for="${id}">${label}</label><select id="${id}">${options.map(o=>`<option value="${clean(o[0])}" ${String(o[0])===String(value)?'selected':''}>${clean(o[1])}</option>`).join('')}</select></div>`;
const customerOptions=()=>[['',t('शेतकरी निवडा','Select farmer')],...state.customers.map(c=>[c.id,`${c.code} · ${c.name}`])];
const productOptions=()=>[['',t('पशुखाद्य निवडा','Select feed')],...state.products.map(p=>[p.id,`${p.product_name} · ${({BAG:t('पोते','BAG'),KG:t('किलो','KG'),TON:t('टन','TON'),LITRE:t('लिटर','LITRE')})[p.unit]||p.unit}`])];
const jsonField=(r,key)=>r.field_values?.[key]?.corrected_value??r.field_values?.[key]?.value??'';
const amountColor=(amount)=>Number(amount)<0?'negative':'positive';
const showModal=(title,content,foot='',includeCancel=true)=>{const d=$('#dialog');d.classList.remove('farmer-profile-dialog');$('#dialogBody').innerHTML=`<div class="dialog-inner"><div class="dialog-title"><h2>${title}</h2><button class="iconbutton" data-action="close" aria-label="${t('बंद करा','Close')}">×</button></div><div>${content}</div>${foot?`<div class="dialog-foot">${foot}</div>`:''}</div>`;if(!d.open)d.showModal()};
const closeModal=()=>{$('#dialog').close()};
const value=id=>$('#'+id)?.value??'';
const check=id=>$('#'+id)?.checked??false;
// V3.34: one purpose per sidebar item. Detailed operations live in workspace tabs.
const v524FilterIcon=name=>dairyNavIcon(['farmer','dealer'].includes(name)?'users':'calendar');
const dairyNavIcon=name=>`<svg class="dairy-icon" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#${name}"/></svg>`;
const navItems=[['home',dairyNavIcon('home'),'मुख्यपृष्ठ','Home'],['milk',dairyNavIcon('milk'),'दूध व्यवस्थापन','Milk Management'],
 ['feed',dairyNavIcon('feed'),'पशुखाद्य','Cattle Feed'],['billing',dairyNavIcon('receipt'),'देयके व पगार','Payments & Salary'],
 ['customers',dairyNavIcon('users'),'शेतकरी व कर्मचारी','People & Centres'],['messages',dairyNavIcon('messages'),'संदेश','Messages'],
 ['rates',dairyNavIcon('rates'),'दरपत्रक','Rate Charts'],['advances',dairyNavIcon('advance'),'अॅडव्हान्स','Advance'],
 ['reports',dairyNavIcon('reports'),'व्यवसाय अहवाल','Reports'],['settings',dairyNavIcon('settings'),'सेटिंग्ज','Settings'],
 ['rules',dairyNavIcon('settings'),'कपात','Deductions'],['assistant',dairyNavIcon('assistant'),'मराठी सहाय्यक','Assistant'],['referrals',dairyNavIcon('referrals'),'शिफारस योजना','Referrals']];
const extraNavPages=['rules','customers','messages','reports','settings','assistant','rates','referrals'];
const paymentPages=['billing','payroll','rebates','anamat'];
const peoplePages=['customers','peopleWorkers','centers'];
state.moreNavOpen=false;
state.moreCategory='people';
function navGroup(page){return paymentPages.includes(page)?'billing':peoplePages.includes(page)?'more':
 page==='milkSales'?'milk':['check','scan'].includes(page)?'milk':extraNavPages.includes(page)?'more':page;}
const pageLabel=id=>{if(id==='milk')return t('दूध खरेदी','Milk purchase');if(id==='milkSales')return t('दूध विक्री','Milk sales');if(id==='management')return t('व्यवस्थापन','Management');if(id==='customers')return t('शेतकरी','Farmers');if(id==='check')return state.workflowStage==='TERM'?t('दूध खरेदी','Milk purchase'):t('दूध तपासणी','Milk checking');if(id==='peopleWorkers')return t('संकलक व कर्मचारी','Collectors & staff');if(id==='payroll')return t('कर्मचारी पगार','Monthly Salaries');
 if(id==='billing')return t('देयके व पगार','Payments & Salary');if(id==='scan')return t('नोंदी स्कॅन करा','Scan records');if(id==='anamat')return t('अनामत वितरण','Anamat distribution');if(id==='rebates')return t('बक्षीस / रिबेट','Bakshis / Rebates');if(id==='centers')return t('संकलन केंद्रे','Collection Centres');
 const item=navItems.find(x=>x[0]===id);return item?t(item[2],item[3]):id};
function buildNav(){const current=state.page==='management'?'more':navGroup(state.page),sideCurrent=state.page==='customers'?'customers':current;
 const visible=navItems.filter(x=>(x[0]==='customers'||!extraNavPages.includes(x[0])) && x[0]!=='rates' && (x[0]!=='messages'||['OWNER','MANAGER'].includes(state.session?.role)));
 $('#sideNav').innerHTML=visible.map(x=>`<button class="navbutton ${x[0]===sideCurrent?'active':''}" data-page="${x[0]}" title="${clean(t(x[2],x[3]))}" aria-label="${clean(t(x[2],x[3]))}" ${x[0]===current?'aria-current="page"':''}><span class="symbol" aria-hidden="true">${x[1]}</span><span>${(x[0]==='customers'?t('शेतकरी','Farmers'):t(x[2],x[3]))}</span></button>`).join('')+
 `<button class="navbutton ${current==='more'?'active':''}" type="button" data-action="toggleMoreNav" aria-expanded="${state.moreNavOpen||current==='more'}"><span class="symbol" aria-hidden="true"><svg class="dairy-icon" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#more"/></svg></span><span>${t('अधिक','More')}</span><span class="nav-chevron">${state.moreNavOpen||current==='more'?'⌃':'⌄'}</span></button>`+
 `<div class="sidebar-more" ${state.moreNavOpen||current==='more'?'':'hidden'}>${extraNavPages.filter(key=>key!=='customers'&&(!['referrals','rules'].includes(key)||state.session?.role==='OWNER')).map(key=>{const x=navItems.find(y=>y[0]===key);return `<button class="navbutton nav-subitem ${state.page===key?'active':''}" data-page="${key}"><span class="symbol" aria-hidden="true">${x[1]}</span>${t(x[2],x[3])}</button>`}).join('')}${!window.DairyAIInstall?.installed?.()?'<button class="navbutton nav-subitem" data-action="installOwnerApp"><span class="symbol" aria-hidden="true">↓</span>'+t('ॲप इन्स्टॉल करा','Install app')+'</button>':''}<button class="navbutton nav-subitem" data-action="checkAppUpdate"><span class="symbol" aria-hidden="true"><svg class="dairy-icon" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#refresh"/></svg></span>${t('अ‍ॅप अपडेट तपासा','Check app update')}</button></div>`;
 const mobilePrimary=['home','billing'];
 const mobileCurrent=['milk','check','milkSales','scan','feed','home'].includes(state.page)?'home':paymentPages.includes(state.page)?'billing':'more';
 const mobileLabels={home:t('मुख्यपृष्ठ','Home'),milk:t('दूध','Milk'),feed:t('पशुखाद्य','Cattle feed'),billing:t('हिशोब','Accounts')};
 $('#mobileNav').innerHTML=mobilePrimary.map(key=>{const x=navItems.find(i=>i[0]===key);return `<button type="button" class="${key===mobileCurrent?'active':''}" data-page="${key}" ${key===mobileCurrent?'aria-current="page"':''}><span class="symbol" aria-hidden="true">${x[1]}</span><span>${mobileLabels[key]}</span></button>`}).join('')+`<button type="button" data-action="mobileMenu" class="${mobileCurrent==='more'?'active':''}"><span class="symbol management-icon" aria-hidden="true"><svg class="dairy-icon" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#grid"/></svg></span><span>${t('व्यवस्थापन','Management')}</span></button>`;
 const moreGroups=[
  {name:t('डेअरी व्यवस्थापन','Dairy management'),tools:[['customers',dairyNavIcon('users'),t('शेतकरी','Farmers')],['peopleWorkers',dairyNavIcon('users'),t('संकलक व कर्मचारी','Collectors & staff')],['advances',dairyNavIcon('advance'),t('अॅडव्हान्स','Advance')],['rules',dairyNavIcon('settings'),t('कपात','Deductions')]]},
  {name:t('दूध व्यवस्थापन','Milk management'),tools:[['rates',dairyNavIcon('rates'),t('दरपत्रक','Rate chart')],['@openScanArchive',dairyNavIcon('archive'),t('मागील AI स्कॅन','Previous AI scans')]]},
  {name:t('इतर सुविधा','Other tools'),tools:[['referrals',dairyNavIcon('referrals'),t('शिफारस योजना','Referrals')],['messages',dairyNavIcon('messages'),t('संदेश','Messages')],['reports',dairyNavIcon('reports'),t('व्यवसाय अहवाल','Reports')],['assistant',dairyNavIcon('assistant'),t('मराठी सहाय्यक','Assistant')],['settings',dairyNavIcon('settings'),t('सेटिंग्ज','Settings')],['@checkAppUpdate',dairyNavIcon('refresh'),t('ॲप अपडेट तपासा','Check app update')],['@openOwnerPending',dairyNavIcon('refresh'),t('फोनमधील नोंदी','Records on this phone')],['@ownerRecoveryBackup',dairyNavIcon('reports'),t('प्रलंबित नोंदींचा बॅकअप','Back up pending records')],...(!window.DairyAIInstall?.installed?.()?[['@installOwnerApp','↓',t('ॲप इन्स्टॉल करा','Install app')]]:[])]}
 ];
 $('#mobileMoreCategories').hidden=true;
 $('#mobileMoreItems').innerHTML=moreGroups.map(g=>`<section class="management-group"><h3>${g.name}</h3><div class="management-list">${g.tools.filter(([page])=>(page!=='messages'||['OWNER','MANAGER'].includes(state.session?.role))&&(!['referrals','rules'].includes(page)||state.session?.role==='OWNER')).map(([page,icon,label])=>`<button type="button" ${page.startsWith('@')?`data-action="${page.slice(1)}"`:`data-page="${page}"`} class="management-link"><span aria-hidden="true">${icon}</span><b>${label}</b><span aria-hidden="true">›</span></button>`).join('')}</div></section>`).join('');
 $('#ownerMoreTitle').textContent=t('व्यवस्थापन','Management');
 $('#ownerMoreDescription').hidden=true;
 syncOwnerPageHeader();
 $('#langButton').textContent=state.lang==='mr'?'EN':'मराठी';$('#dairyName').textContent=state.session?.dairy?.name||'DairyAI';
 $('#topTerm').textContent=`${state.start} — ${state.end}`;
}
// Navigation history contains pages only, never draft data or account identifiers.
const ownerPageTrail=[];
function trackOwnerPage(page){
 if(page==='home'){ownerPageTrail.length=0;return;}
 if(page===state.page||(['milk','check'].includes(page)&&['milk','check'].includes(state.page)))return; // refreshes and language switches are not navigation
 const previous=ownerPageTrail.lastIndexOf(page);
 if(previous!==-1)ownerPageTrail.splice(previous);
 else ownerPageTrail.push(state.page);
}
function syncOwnerPageHeader(){
 const home=state.page==='home',shell=$('#shell'),back=$('#ownerPageBack');
 shell.classList.toggle('v470-secondary-page',!home);
 $('#pageTitle').textContent=state.page==='feed'&&['purchase','purchaseSetup'].includes(state.feedTab)?t('पशुखाद्य / खरेदी नोंदी','Feed / Purchase entries'):pageLabel(state.page);
 if(back){back.hidden=home;back.title=t('मागे जा','Go back');back.setAttribute('aria-label',back.title);}
}
// A billing drill-down is not a new navigation stack. Keep its return target
// scoped to one account and selected term, including mobile/browser Back.
let v496Drill=null,v496ReviewRestore=null;
function v496BillingReviewState(){
 const r=v496ReviewRestore;
 if(!r||r.scope!==ownerOfflineScope()||r.start!==state.start||r.end!==state.end)return null;
 v496ReviewRestore=null;return r.table;
}
function v496StartDrill(page){
 if(state.page!=='billing')return;
 v496Drill={scope:ownerOfflineScope(),start:state.start,end:state.end,page,subview:state.billingSubview||'pdf',table:$('#v495DocumentView')?._v496Snapshot?.()||$('#settlementRows')?._v496Snapshot?.(),pushed:false};
 try{if(!history.state?.v496Drill){history.pushState({...history.state,v496Drill:true},'');v496Drill.pushed=true;}}catch{}
}
function v496ClearDrill(){
 if(!v496Drill)return;
 v496Drill=null;
 try{if(history.state?.v496Drill){const h={...history.state};delete h.v496Drill;history.replaceState(h,'');}}catch{}
}
function v496DrillActive(){
 return !!v496Drill&&v496Drill.scope===ownerOfflineScope()&&v496Drill.page===state.page;
}
function v496ReturnBilling(fromPop=false){
 if(!v496DrillActive())return false;
 if(!v496Drill.returnApproved&&v496Drill.account&&v504AccountDrafts(v496Drill.account.id)&&!confirm(t('जतन न केलेल्या नोंदी फोनवर मसुदा म्हणून ठेवून बिलाकडे परत जायचे?','Return to billing and keep unsaved local drafts?'))){if(fromPop){try{history.pushState({...history.state,v496Drill:true},'');}catch{}}return true;}
 if(!v496Drill.returnApproved&&(state.reviewBusy||termUI.saving||saleUI.saving||feedQuickUI.busy||!ledgerConfirmDiscard()||!milkSaleConfirmDiscard())){
  if(fromPop){try{history.pushState({...history.state,v496Drill:true},'');v496Drill.pushed=true;}catch{}}return true;
 }
 if(!fromPop&&v496Drill.pushed&&history.state?.v496Drill){v496Drill.returnApproved=true;history.back();return true;}
 const target=v496Drill;v496ClearDrill();v496ReviewRestore=target;Object.assign(state,{start:target.start,end:target.end});
 void go('billing',{billingSubview:target.subview||'pdf',motion:'back'});return true;
}
window.addEventListener('popstate',()=>{if(v496DrillActive())v496ReturnBilling(true);});
function v496ReturnLink(){
 return v496DrillActive()?'<button type="button" class="btn outline v496-return" data-action="ownerPageBack">‹ '+t('बिलाकडे परत','Back to bill review')+'</button>':'';
}
async function v496EditRecords(el){
 const kind=el.dataset.kind,start=state.start,end=state.end;
 if(state.billing?.status==='FINALIZED')return;
 if(kind==='milk'){
  v496StartDrill('check');state.workflowStage='TERM';state.ledgerStart=start;state.ledgerEnd=end;
  termUI.landing=true;termUI.landingMode='day';termUI.landingQuery='';return go('check');
 }
 if(kind==='sale'){v496StartDrill('milkSales');return go('milkSales',{v496SaleRange:{start,end}});}
 v496StartDrill('feed');return go('feed',{v496FeedRange:{start,end: end>dairyDay()?dairyDay():end}});
}
async function v496ReviewSales(){
 const day=state.billingMargin?.first_sale_review_day||state.start;
 v496StartDrill('milkSales');return go('milkSales',{v496SaleReview:{start:state.start,end:state.end,day}});
}
let v521OwnerNavSeq=0,v522DeductionGuard=null;
function v521OwnerRouteKey(){
 let key=state.page;
 if(key==='feed'){key+=':'+state.feedTab;if(state.feedTab==='purchase'){try{key+=':'+v516Purchase().stage;}catch{}}if(state.feedTab==='accounts'&&feedQuickUI.v520AccountOpen)key+=':dealer';if(state.feedTab==='history'&&feedQuickUI.historyOpen)key+=':detail';}
 else if(key==='milk')key+=':'+(state.milkLanding?'landing':'entry');
 else if(key==='milkSales')key+=':'+(saleUI.landing?'landing':saleUI.review?'review':saleUI.all?'all':'entry');
 else if(key==='check')key+=':'+state.workflowStage+(state.workflowStage==='TERM'?(termUI.landing?':landing':termUI.v472Register?':register':':detail'):'');
 else if(key==='advances')key+=':'+v500Advance.tab;
 else if(key==='billing')key+=':'+(state.billingSubview||'main');
 else if(key==='payroll')key+=':'+(state.payrollSubview||'main');
 return key;
}
function v521EnterOwnerRoute(direction){window.DairyAINavigationMotion?.enter($('#view'),v521OwnerRouteKey(),direction);}
function ownerPageBack(){
 if(typeof v532Editor!=='undefined'&&v532Editor?.host.isConnected&&v531GuardNavigation(()=>ownerPageBack()))return;
 if(state.page==='feed'&&v531GuardNavigation(()=>ownerPageBack()))return;
 if(typeof v496Drill!=='undefined'&&v496Drill&&v496ReturnBilling())return;
 if(state.page==='feed'&&state.feedTab!=='landing'){if(v528FeedDeleting||v528FeedReview.busy)return;if(state.feedTab==='feedReview'&&v528FeedReview.fromHome){v528FeedReview.fromHome=false;return go('home',{motion:'back'});}if(feedQuickUI.busy||!ledgerConfirmDiscard())return;if(v516PurchaseBack())return;if(!v509FeedDiscard())return;
  if(state.feedTab==='accounts'&&feedQuickUI.v520AccountOpen){feedQuickUI.v520AccountOpen=false;const detail=$('#v520DealerDetail'),list=$('#v520DealerCards');if(detail)detail.hidden=true;if(list){list.closest('.v520-account-layout')?.classList.remove('is-open');list.querySelectorAll('[data-v520-dealer]').forEach(b=>b.setAttribute('aria-expanded','false'));list.querySelector('[data-v520-dealer="'+Number(feedQuickUI.accountDealer)+'"]')?.focus({preventScroll:true});}if(typeof v521EnterOwnerRoute==='function')v521EnterOwnerRoute('back');return;}
  if(state.feedTab==='saleDay'&&feedQuickUI.v524SaleDayParent){const parent=feedQuickUI.v524SaleDayParent;feedQuickUI.v524SaleDayParent=null;return go('feed',{feedTab:parent,motion:'back'});}
  if(state.feedTab==='sales'&&feedQuickUI.v525RegisterContext){const c=feedQuickUI.v525RegisterContext;feedQuickUI.v525RegisterContext=null;state.feedMode=c.mode;return go('feed',{feedTab:c.parent,motion:'back'});}
  if(state.feedTab==='history'&&feedQuickUI.historyOpen){feedQuickUI.historyOpen=false;if(feedQuickUI.historyReturnMode)state.feedMode=feedQuickUI.historyReturnMode;return go('feed',{motion:'back'});}
  if(state.feedTab==='purchase'){feedQuickUI.stockDay=v516Purchase().rows[0]?.purchase_date||v516Purchase().input?.purchase_date||feedQuickUI.stockDay;feedQuickUI.purchaseDateTerm=feedQuickUI.stockDay;}const parent=({feedReview:'saleHub',sellingRates:'saleHub',sales:'saleHub',saleHub:'landing',purchase:'purchaseSetup',purchaseSetup:'purchaseHub',purchaseHub:'landing',saleDay:'saleHub',purchaseDay:'purchaseHistory',history:'saleHub',purchaseHistory:'purchaseHub',stockDetail:'stock',stock:'purchaseHub',accounts:'purchaseHub'})[state.feedTab]||'landing';return go('feed',{feedTab:parent,motion:'back'});}
 if(state.page==='advances'&&typeof v532AdvanceBack==='function'&&v532AdvanceBack())return;
 if(state.page==='advances'&&v500Advance.tab!=='hub'){if(v500Advance.busy||v500AdvanceDirty()&&!confirm(t('अपूर्ण अॅडव्हान्स नोंद सोडायची?','Discard unfinished advance entry?')))return;v500AdvanceReset();v500Advance.tab='hub';return go('advances',{motion:'back'});}
 if(state.page==='check'&&state.workflowStage==='TERM'&&!v504FarmerAccount()){if(termUI.saving)return;if($('.compact-term-panel')?.classList.contains('v486-farmer-grid-open')){const back=$('#v486GridBack');if(back){back.click();return;}}if(termUI.v472Register){const back=$('#v472BackToList');if(back){back.click();v521EnterOwnerRoute('back');return;}}if(!termUI.landing&&$('#v471HistoryBack')){$('#v471HistoryBack').click();v521EnterOwnerRoute('back');return;}}
 if(state.page==='billing'&&state.billingSubview&&state.billingSubview!=='main')return go('billing',{motion:'back'});
 if(state.page==='payroll'&&state.payrollSubview&&state.payrollSubview!=='main')return go('payroll',{motion:'back'});
 if(['milk','check','milkSales','feed'].includes(state.page)){
  if(state.reviewBusy||termUI.saving||saleUI.saving||feedQuickUI.busy||$('#quickMilkForm')?.dataset?.saving==='true'||document.querySelector('.v486-batch [data-save]:disabled')?.disabled)return;
  if(!ledgerConfirmDiscard()||!milkSaleConfirmDiscard())return;
  if(state.page==='check'&&!state.v514Combined)return go('milk',{landing:true,motion:'back'});
  if(state.page==='milk'&&!state.milkLanding)return go('milk',{landing:true,motion:'back'});
  if(state.page==='milkSales'&&state.v514Combined)return v514CombinedReview();
  if(state.page==='milkSales'&&saleUI.v532ReturnHistory){saleUI.v532ReturnHistory=false;return milkSaleAll();}
  if(state.page==='milkSales'&&!saleUI.landing)return go('milkSales',{landing:true,motion:'back'});
  return go('home',{motion:'back'});
 }
 // The same guards used for navigation tabs also protect the new toolbar.
 if(!ledgerConfirmDiscard()||!studioConfirmDiscard()||!milkSaleConfirmDiscard())return;
 if(state.page==='check')return go('milk',{landing:true,motion:'back'});
 if(state.page==='feed'&&state.feedTab==='history'){state.feedTab='sales';return feedPage();}
 if(state.page==='scan'&&scanFastDirty()&&!scanFastClose())return;
 return go(ownerPageTrail.at(-1)||'home',{motion:'back'});
}
async function rulesPage(){if(state.session?.role!=='OWNER')throw Error(t('मालकाची परवानगी आवश्यक','Owner permission required'));const host=document.createElement('div');$('#view').replaceChildren(host);const setup=!!state.ruleSetupRequested;state.ruleSetupRequested=false;await window.DairyAIRules.mount(host,{api,initialTab:'rules'});}
function managementPage(){ $('#view').innerHTML=$('#mobileMoreItems').innerHTML; }
async function go(page,options={}){if(typeof v532Editor!=='undefined'&&v532Editor?.host.isConnected&&v531GuardNavigation(()=>go(page,options)))return;if(state.page==='feed'&&v531GuardNavigation(()=>go(page,options)))return;window.DairyAIEntryKeys?.installBack(()=>$('#dialog')?.open?closeModal():ownerPageBack(),()=>!!state.session&&!v496DrillActive(),()=>state.page!=='home'||!!$('#dialog')?.open);if(state.reviewBusy||state.page==='feed'&&(v528FeedDeleting||v528FeedReview.busy))return;if(state.page==='billing'&&state.billingSubview==='deductions'&&v522DeductionGuard&&!v522DeductionGuard())return;if(state.page==='feed'&&page!=='feed'&&!v509FeedDiscard())return;if(state.page==='advances'&&page!=='advances'&&v500AdvanceDirty()){if(v500Advance.busy||!confirm(t('अपूर्ण अॅडव्हान्स नोंद सोडायची?','Discard unfinished advance entry?')))return;v500AdvanceReset();}if(state.page==='payroll'&&!v495PayrollDiscard())return;if((state.page==='check'&&document.querySelector('.v486-batch [data-save]:disabled')?.disabled)||saleUI.saving||(state.page==='rates'&&rateStudio.loading)||feedQuickUI.busy||v500Advance.busy)return;
 const motionSeq=++v521OwnerNavSeq;v522DeductionGuard=null;
 if(v496Drill&&v496Drill.page!==page)v496ClearDrill();
 if(page==='payroll'&&state.page==='payroll'&&state.payrollSubview==='pdf'&&options.payrollSubview==='edit'){staffUI.pdfRestore={scope:ownerOfflineScope(),run:staffUI.run?.id,snapshot:$('#v495SalaryDocument')?._v496Snapshot?.()};}
 if(page==='billing')state.billingSubview=options.billingSubview==='excel'?'bank':options.billingSubview||'main';if(page==='payroll')state.payrollSubview=options.payrollSubview==='excel'?'bank':options.payrollSubview||'main';
 if(page==='milk'){if(state.reviewTerm||state.reviewFilter?.day||state.reviewFilter?.shift)state.pendingReviewCount=state.pendingGlobalCount??null;state.reviewTerm=null;state.reviewFilter=null;if(options.entry)state.milkLanding=false;else if(options.landing||state.page!=='milk')state.milkLanding=true;}if(page==='milkSales'&&state.page!=='milkSales'){saleUI.v532ReturnHistory=false;saleUI.day=dairyDay();saleUI.shift=dairyShift();saleUI.review=false;saleUI.landing=!options.entry&&!options.v496SaleRange&&!options.v496SaleReview;}if(page==='milkSales'&&options.landing)saleUI.landing=true;if(page==='milkSales'&&options.entry)saleUI.landing=false; if(page!=='check'&&!options.keepCombined)state.v514Combined=false;if(page==='rates'&&state.page!=='rates'&&!state.studioIncoming){state.ratePurpose='PURCHASE';state.rateMilk='cow';rateStudio.model=null;rateStudio.dirty=false;rateStudio.ruleDraft=null;rateStudio.rulesOpen=false;}if(typeof termUI!=='undefined'&&termUI.saving)return;if(state.page==='milk'&&$('#quickMilkForm')){state.quickDraft=value('quickRoll')||value('quickLitres')||value('quickFat')||value('quickSnf')?{scope:ownerOfflineScope(),roll:value('quickRoll'),center:value('quickCenter'),litres:value('quickLitres'),fat:value('quickFat'),snf:value('quickSnf'),day:state.entryDay,shift:state.entryShift}:null;}
 if(page==='advances'&&state.page!=='advances'){v500Advance.tab='hub';Object.assign(v532AdvanceState,{fid:null,transactions:false,returnTo:null});}if(page==='milk'&&state.page!=='milk'&&state.page!=='check'){state.entryDay=dairyDay();state.entryShift=dairyShift();state.reviewTerm=null;}if(page==='milk'&&state.quickDraft?.scope===ownerOfflineScope()){state.entryDay=state.quickDraft.day;state.entryShift=state.quickDraft.shift;}if(page==='feed')feedQuickScope();if(page==='feed'&&state.page!=='feed'){state.feedTab='landing';state.feedMode='date';feedQuickUI.historyOpen=false;feedQuickUI.v525RegisterContext=null;feedQuickUI.v525LegacyHistory=false;feedQuickUI.saleDay=dairyDay();state.feedDay=dairyDay();state.feedFarmerId=null;state.feedStart=termFor(dairyDay()).start;state.feedEnd=dairyDay();}if(page==='feed'&&options.feedTab)state.feedTab=options.feedTab;if(options.v496FeedRange){feedQuickUI.v525LegacyHistory=true;state.feedTab='history';feedQuickUI.historyOpen=true;state.feedMode='term';state.feedStart=options.v496FeedRange.start;state.feedEnd=options.v496FeedRange.end;}trackOwnerPage(page);state.page=page;if(['milk','check','milkSales','payroll','rates'].includes(page))void warmOwnerPricing();$('#shell').classList.toggle('v469-people-workspace',['customers','peopleWorkers'].includes(page));$('#shell').classList.toggle('owner-milk-workspace',['milk','check','milkSales'].includes(page));$('#shell').classList.remove('owner-keyboard-edit','owner-term-edit','owner-term-search','owner-quick-edit','owner-register-tight','owner-register-tiny','owner-register-minimal','owner-review-edit','owner-register-form-edit');buildNav();const view=$('#view'),previousChild=view.firstElementChild;
 window.DairyAIEntryKeys?.close(true);if(!previousChild){window.scrollTo({top:0,behavior:'instant'});view.setAttribute('data-owner-page',page);view.innerHTML=loading();view.inert=false;}else view.inert=true;
 // Commit the direction at the first real replacement, not after a slow secondary request.
 // Remove stale interaction while keeping the previous opaque frame, never a flashing blank page.
 const commitObserver=typeof MutationObserver==='function'?new MutationObserver(()=>{if(motionSeq!==v521OwnerNavSeq){commitObserver.disconnect();return;}if(view.firstElementChild!==previousChild){window.scrollTo({top:0,behavior:'instant'});view.setAttribute('data-owner-page',page);view.inert=false;commitObserver.disconnect();if(!view.querySelector('[data-v523-feed-wait]'))v521EnterOwnerRoute(options.motion);}}):null;
 if(previousChild)commitObserver?.observe(view,{childList:true});
 const routes={rules:rulesPage,referrals:referralsPage,management:managementPage,home:homePage,milk:milkPage,milkSales:milkSalesPage,check:checkPage,scan:scanPage,feed:feedPage,
  customers:customersPage,peopleWorkers:peopleWorkersPage,centers:centersPage,
  messages:messagesPage,billing:billingPage,payroll:payrollPage,rebates:rebatesPage,
  rates:ratesPage,advances:advancesPage,anamat:anamatPage,reports:reportsPage,settings:settingsPage,assistant:assistantPage};
 try{if(!routes[page])throw Error('Unknown workspace');if(page==='milkSales'&&(options.v496SaleRange||options.v496SaleReview)){saleScope();const r=options.v496SaleRange||options.v496SaleReview;Object.assign(saleUI,{allStart:r.start,allEnd:r.end,allQuery:'',allShift:'',allDetail:null,day:r.day||r.end,reviewRange:options.v496SaleReview||null});if(options.v496SaleReview)await milkSaleCheck();else await milkSaleAll();}else if(page==='feed')await feedPage(options.motion);else await routes[page]();if(v496DrillActive()&&!v504FarmerAccount()&&!$('.v496-return'))$('#view').insertAdjacentHTML('afterbegin',v496ReturnLink());if(['billing','management','home'].includes(page))void ownerQueueStatus();if(page==='anamat')decorateWorkspace('payments');if(page==='rates'&&!$('#view .milk-work-tabs'))$('#view').insertAdjacentHTML('afterbegin',milkTabs('rates'));}
 catch(error){if(state.page!==page||motionSeq!==v521OwnerNavSeq)return;const offline=navigator.onLine===false;
  $('#view').innerHTML=`<section class="panel"><h2>${clean(pageLabel(page))}</h2><p>${clean(offline?'या पानाची माहिती या फोनवर जतन केलेली नाही. इतर उपलब्ध विभाग उघडू शकता.':'हे पान लोड करता आले नाही.')}</p>${!offline?`<p class="small-muted">${clean(error.message||String(error))}</p>`:''}</section>`;
  if(['milk','check'].includes(page))$('#view').insertAdjacentHTML('afterbegin',milkTabs(page==='milk'?'milk':state.workflowStage==='TERM'?'term':'check'));
  if(page==='feed'){const retry=document.createElement('button');retry.type='button';retry.className='btn outline';retry.textContent=t('पुन्हा प्रयत्न करा','Retry');retry.onclick=()=>go('feed',{feedTab:state.feedTab});view.querySelector('section')?.append(retry);}else if(offline)$('#view').insertAdjacentHTML('beforeend',`<div class="actions">${btn(t('दूध नोंदी','Milk entry'),'milkGo') }<button class="btn outline" data-page="feed">${t('पशुखाद्य','Feed')}</button></div>`);else alertError(error);
 }
 finally{commitObserver?.disconnect();if(motionSeq===v521OwnerNavSeq&&state.page===page){view.setAttribute('data-owner-page',page);view.inert=false;v521EnterOwnerRoute(options.motion);}}
}
// Workspace navigation does not duplicate the financial or people records.
function workspaceTabs(group){
 const payments=[['billing',t('शेतकरी देयके','Farmer 10-day Payments'),t('१० दिवस','10-day')],
  ['payroll',t('कर्मचारी पगार','Monthly Employee Salary'),t('मासिक','Monthly')],
  ['anamat',t('अनामत वाटप','Anamat distribution'),'']];
 const people=[['customers',t('शेतकरी','Farmers'),''],['peopleWorkers',t('संकलक व कर्मचारी','Collectors & Staff'),'']];
 const opts=group==='payments'?payments:people;
 return `<section class="unified-workspace-nav" aria-label="${group==='payments'?t('देयके आणि पगार','Payments and salary'):t('लोक आणि केंद्रे','People and centres')}">
 <nav class="workspace-tabbar" role="tablist">${opts.map(([page,label,note])=>
 `<button type="button" role="tab" aria-selected="${state.page===page}" class="workspace-tab ${state.page===page?'active':''}" data-page="${page}"><b>${label}</b>${note?`<small>${note}</small>`:''}</button>`).join('')}</nav></section>`;
}
function decorateWorkspace(group){const view=$('#view');if(!view||view.querySelector('.unified-workspace-nav'))return;
 view.insertAdjacentHTML('afterbegin',workspaceTabs(group));}
async function refreshCustomers(){state.customers=await api('/api/customers')}
async function refreshProducts(){const scope=ownerOfflineScope();const data=await api('/api/feed/products');if(scope===ownerOfflineScope())state.products=data;}
let ownerWarmRunning=false;
async function warmOwnerPricing(force=false){return ownerPricing?.refresh(force);}
async function warmOwnerOperations(){
 void warmOwnerPricing();
 if(ownerWarmRunning||!state.session||navigator.onLine===false)return;
 ownerWarmRunning=true;const scope=ownerOfflineScope();
 try{for(const path of ['/api/customers','/api/v3/centers','/api/feed/products']){if(scope!==ownerOfflineScope())break;await api(path).catch(()=>{});}}
 finally{ownerWarmRunning=false;}
}
window.addEventListener('online',()=>{void warmOwnerPricing(true);void warmOwnerOperations();});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&state.session)void warmOwnerPricing();});
async function init(){
 if(window.DairyAISession)state.token=await window.DairyAISession.resume()||'';
 if(!state.token){$('#shell').hidden=true;$('#auth').hidden=false;if(window.DairyAIActivation&&await window.DairyAIActivation.check($('#auth'),'owner',authPage))return;authPage();return;}
 try{state.session=await api('/api/auth/me');}
 catch(e){
   if(window.DairyAIActivation?.isPendingBilling(e)){
     $('#shell').hidden=true;$('#auth').hidden=false;window.DairyAIActivation.pendingBilling($('#auth'),'owner',init,async()=>{await window.DairyAISession?.logout();state.token='';storageForget(sessionStorage,'dairyai_token');storageForget(sessionStorage,'dairyai-v3-token');authPage();});return;
   }
   if(e.status===401||e.status===403){state.token='';storageForget(sessionStorage,'dairyai_token');storageForget(sessionStorage,'dairyai-v3-token');}
   authPage();const node=$('#ownerLoginError');if(node){node.textContent=(e.status===401||e.status===403)?
     'सत्र संपले आहे किंवा खात्यास परवानगी नाही. पुन्हा लॉगिन करा.':
     'सर्व्हरवर सत्र तपासता आले नाही. इंटरनेट आणि backend तपासा. तुमचा PIN चुकीचा असेलच असे नाही.';
     node.hidden=false;}return;
 }
 if(navigator.onLine!==false){try{const clock=await api('/api/business-clock','GET',null,{fresh:true,persist:false});v531SetClock(clock.server_now);}catch{}}
 const businessDay=dairyDay();Object.assign(state,termFor(businessDay),{entryDay:businessDay,entryShift:dairyShift(),feedDay:businessDay,feedStart:termFor(businessDay).start,feedEnd:businessDay,ledgerStart:termFor(businessDay).start,ledgerEnd:termFor(businessDay).end});
 ownerLastLifecycleRefresh=Date.now();
 if(['OWNER','MANAGER'].includes(state.session?.role)){
   const user=state.session.user||{},dairy=state.session.dairy||{};
   const identifier=user.phone||user.email;
   if(identifier&&dairy.dairy_code)window.DairyAIRememberedLogin?.remember('owner',{
     identifier,dairy_code:dairy.dairy_code,dairy_name:dairy.name,display_name:user.name
   });
 }
 void window.DairyAIOwnerOffline?.askForDurableStorage?.().catch(()=>{});
 ownerPaused=null;$('#auth').hidden=true;$('#shell').hidden=false;scheduleOwnerFlush(window.DairyAISyncPolicy?.reconnectDelay?.()??1500);void ownerQueueStatus();
 void warmOwnerOperations();
 try{await go('home');}catch(e){
   // A failed dashboard load must never log out a successfully authenticated owner.
   const view=$('#view');if(view)view.textContent='लॉगिन यशस्वी झाले; मुख्यपृष्ठ लोड झाले नाही. कृपया Refresh करा.';
   toast('मुख्यपृष्ठ लोड झाले नाही: '+String(e.message||'सर्व्हर तपासा'),true);
 }
}
let ownerLastLifecycleRefresh=0;
function refreshOwnerPageAfterResume(){
 if(!state.session||!state.page||document.hidden||navigator.onLine===false||Date.now()-ownerLastLifecycleRefresh<30000)return;
 ownerLastLifecycleRefresh=Date.now();if(state.page==='home')void (async()=>{try{const clock=await api('/api/business-clock','GET',null,{fresh:true,persist:false});v531SetClock(clock.server_now);}catch{}if(state.page==='home')await go('home');})();
}
window.addEventListener('online',refreshOwnerPageAfterResume);
window.addEventListener('pageshow',refreshOwnerPageAfterResume);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshOwnerPageAfterResume()});
let registering=false, ownerUseFullLogin=false, ownerDeviceHintChecked=false, ownerDeviceHintPending=false;
function authPage(){window.DairyAINavigationMotion?.reset($('#view'));v496ClearDrill();v496ReviewRestore=null;ownerPageTrail.length=0;state.customers=[];state.products=[];state.centers=[];ownerMasterReads.clear();state.session=null;$('#shell').hidden=true;$('#auth').hidden=false;
 window.DairyAIRememberedLogin?.consumeHandoff('owner');
 const remembered=window.DairyAIRememberedLogin?.get('owner');
 if(!remembered&&!registering&&!ownerUseFullLogin&&!ownerDeviceHintChecked&&!ownerDeviceHintPending){
   ownerDeviceHintPending=true;
   Promise.resolve(window.DairyAIRememberedLogin?.restoreFromDevice?.('owner')).catch(()=>null).then(account=>{
     ownerDeviceHintChecked=true;ownerDeviceHintPending=false;
     // Show the PIN field immediately. Refresh the account label only if the
     // owner has not started typing; never erase a PIN during a slow lookup.
     if(account&&!state.token&&!registering&&!ownerUseFullLogin&&!$('#password')?.value&&!$('#auth .d459-auth-card'))authPage();
   });
 }
 const requestedDairy=(new URLSearchParams(location.search).get('dairy_code')||'').trim().toUpperCase();
 // An invitation's old dairy_code must never turn a returning owner's PIN
 // screen back into the three-field form. Only an explicit account switch does.
 // With no local account hint, the signed HttpOnly device cookie can still
 // identify the account securely on the server after a PWA/browser restart.
 const quickLogin=!registering&&!ownerUseFullLogin;
 $('#auth').innerHTML=`<section class="auth-card ${quickLogin?'pin-compact':''}"><div class="auth-head"><img class="brandmark dairy-brand" src="/icons/brand.svg" width="48" height="48" alt=""><div><b style="font-size:23px">DairyAI</b><small style="display:block;color:#788b7c">${t('तुमची डेअरी · तुमचा सोपा हिशोब','Your dairy · simplified')}</small></div></div>
 <h1>${registering?t('नवीन डेअरी तयार करा','Create dairy account'):quickLogin?t('तुमचा PIN टाका','Enter your PIN'):t('डेअरीमध्ये स्वागत आहे','Welcome back')}</h1>
 <p>${registering?t('तुमची माहिती सुरक्षित डेअरी खात्यात जतन होईल.','Create your private dairy workspace.'):quickLogin?t('दरवेळी फक्त तुमचा ४ अंकी PIN टाका.','Enter only your four-digit PIN to continue.'):t('दूध, पशुखाद्य आणि १० दिवसांचा हिशोब — एकाच ठिकाणी.','Milk, feed and settlements in one place.')}</p>
 ${quickLogin&&remembered?`<div class="login-remembered"><strong>${clean(remembered.display_name||t('तुमचे खाते','Your account'))}</strong><small>${clean(window.DairyAIRememberedLogin.hint(remembered.identifier))} · ${clean(remembered.dairy_name||remembered.dairy_code)}</small></div>`:''}
 <form id="authForm" class="stack">${registering?`${input('dairyTitle',t('डेअरीचे नाव','Dairy name'),'','','required minlength="2"')}${input('dairyCode',t('डेअरी कोड','Dairy code'),'','','required minlength="3"')}${input('ownerName',t('तुमचे नाव','Your name'),'','','required minlength="2"')}`:''}
 ${quickLogin?'':input('identifier',registering?t('ईमेल','Email'):t('ईमेल किंवा मोबाईल','Email or mobile'),'','text',registering?'':'required')}
 ${registering?input('phone',t('मोबाईल (ऐच्छिक)','Mobile (optional)'),'','tel'):quickLogin?'':input('loginDairy',t('डेअरी कोड (अनेक डेअरी असल्यास)','Dairy code (if multiple)'),requestedDairy,'text')}
 ${input('password',registering?t('पासवर्ड','Password'):quickLogin?t('४ अंकी PIN (जुना ६ अंकी PIN चालेल)','Four-digit PIN (existing six-digit PIN also accepted)'):t('PIN किंवा जुना पासवर्ड','PIN or existing password'),'','password',registering?'required minlength="8"':quickLogin?'required autocomplete="current-password" inputmode="numeric" enterkeyhint="go" minlength="4" maxlength="6" pattern="[0-9]{4}|[0-9]{6}"':'required autocomplete="current-password"')}
 <p id="ownerLoginError" class="auth-login-error" role="alert" aria-live="assertive" hidden></p>
 <button type="submit" class="btn primary">${registering?t('खाते तयार करा','Create account'):quickLogin?t('PIN वापरून पुढे','Continue with PIN'):t('लॉग इन करा','Sign in')} →</button></form>
 ${quickLogin?`<button type="button" class="login-switch" data-action="ownerSwitchAccount">${t('नवीन फोन / खाते बदलायचे आहे?','New device or change account?')}</button>`:
 !registering?`<button type="button" class="login-switch" data-action="ownerQuickLogin">${t('फक्त PIN ने लॉगिन करा','Back to PIN-only login')}</button>`:
 `<button class="auth-switch" data-action="authMode">${registering?t('खाते आहे? लॉग इन करा','Already have an account? Sign in'):t('नवीन डेअरी नोंदवा','Create a dairy account')}</button>`}
 ${registering?'':quickLogin?`<details class="pin-recovery"><summary>${t('PIN विसरलात?','Forgot PIN?')}</summary><p class="small-muted">${t('जुना ६ अंकी PIN देखील चालेल. PIN विसरलात तर प्रशासकाकडून नवीन WhatsApp सक्रियता लिंक मागा.','Your existing six-digit PIN also works. If you forgot it, ask the administrator for a new WhatsApp activation link.')}</p></details>`:`<p class="small-muted">${t('नवीन फोन असल्यास एकदाच खाते जोडा. PIN विसरलात तर प्रशासकाकडून नवीन WhatsApp सक्रियता लिंक मागा.','Add your account once on a new phone. Ask the administrator for a new WhatsApp activation link if you forgot your PIN.')}</p>`}
 <button class="auth-switch" data-action="language">${state.lang==='mr'?'English':'मराठी'}</button></section>`;
 if(window.DairyAIActivation?.standalone()){
 const activate=document.createElement('button');activate.className='login-switch';activate.type='button';activate.textContent='पहिल्यांदा खाते सुरू करा / कोड';activate.onclick=()=>window.DairyAIActivation.codeForm($('#auth'),'owner',authPage);$('#auth .auth-card').append(activate);
 }
 if(quickLogin&&window.matchMedia?.('(min-width: 721px)').matches)$('#password')?.focus();
 $('#authForm').onsubmit=async e=>{
   e.preventDefault();const submit=e.currentTarget.querySelector('button[type="submit"]');if(submit.disabled)return;
   const errorNode=$('#ownerLoginError');errorNode.hidden=true;errorNode.textContent='';
   for(const id of ['identifier','password','loginDairy'])$('#'+id)?.removeAttribute('aria-invalid');
   if(!registering){
     const identifier=quickLogin?(remembered?.identifier||''):value('identifier').trim(),password=value('password'),code=quickLogin?(remembered?.dairy_code||''):value('loginDairy').trim().toUpperCase();
     if(!quickLogin&&!identifier){$('#identifier')?.setAttribute('aria-invalid','true');errorNode.textContent='नोंदणीकृत मोबाईल किंवा ईमेल टाका.';errorNode.hidden=false;$('#identifier')?.focus();return;}
     if(!quickLogin&&/^\d+$/.test(identifier)&&!/^\d{10}$/.test(identifier)){$('#identifier')?.setAttribute('aria-invalid','true');errorNode.textContent='१० अंकी नोंदणीकृत मोबाईल नंबर टाका.';errorNode.hidden=false;$('#identifier')?.focus();return;}
     if(!password){$('#password').setAttribute('aria-invalid','true');errorNode.textContent='PIN किंवा जुना पासवर्ड टाका.';errorNode.hidden=false;$('#password').focus();return;}
     if(quickLogin&&!/^(?:[0-9]{4}|[0-9]{6})$/.test(password)){$('#password').setAttribute('aria-invalid','true');errorNode.textContent='४ अंकी PIN टाका (जुना ६ अंकी PIN देखील चालेल).';errorNode.hidden=false;$('#password').focus();return;}
     if(code&&!quickLogin)$('#loginDairy').value=code;
   }
   submit.disabled=true;submit.textContent=t('तपासत आहे…','Checking…');
   try{
     let result;if(registering){result=await post('/api/auth/register',{dairy_name:value('dairyTitle'),dairy_code:value('dairyCode'),name:value('ownerName'),email:value('identifier')||null,phone:value('phone')||null,password:value('password'),preferred_language:state.lang})}
     else if(quickLogin){try{result=await post('/api/auth/device-pin-login',{pin:value('password')})}catch(e){if(e.status!==404||!remembered)throw e;result=await post('/api/auth/login',{identifier:remembered.identifier,password:value('password'),dairy_code:remembered.dairy_code})}}
     else{result=await post('/api/auth/login',{identifier:quickLogin?remembered.identifier:value('identifier').trim(),password:value('password'),dairy_code:(quickLogin?remembered.dairy_code:value('loginDairy').trim())||null})}
     if(!result.access_token)throw Error('लॉगिन टोकन मिळाले नाही.');
     const enteredIdentifier=result.user?.phone||result.user?.email||value('identifier').trim()||(quickLogin?remembered?.identifier:'');
     if(['OWNER','MANAGER'].includes(result.role))window.DairyAIRememberedLogin?.remember('owner',{
       identifier:enteredIdentifier,dairy_code:result.dairy?.dairy_code||value(registering?'dairyCode':'loginDairy'),
       dairy_name:result.dairy?.name,display_name:result.user?.name});
     ownerUseFullLogin=false;
     state.token=result.access_token;window.DairyAISession?.markLogin(state.token);storageWrite(sessionStorage,'dairyai_token',state.token);storageWrite(sessionStorage,'dairyai-v3-token',state.token);await init();
   }catch(error){
     if(registering){errorNode.textContent=error.message||'नोंदणी अयशस्वी';}
     else if(error.status===401){
       errorNode.textContent=quickLogin?'PIN जुळत नाही. योग्य PIN टाका किंवा नवीन PIN साठी प्रशासकाशी संपर्क साधा.':'मोबाईल/ईमेल, डेअरी कोड किंवा PIN जुळत नाही. PIN सक्रिय केला नसेल तर प्रशासकाने पाठवलेली WhatsApp लिंक उघडा.';
       $('#identifier')?.setAttribute('aria-invalid','true');$('#password').setAttribute('aria-invalid','true');
     }else if(error.status===429)errorNode.textContent='खूप चुकीचे PIN प्रयत्न झाले. १५ मिनिटांनी पुन्हा प्रयत्न करा.';
     else if(error.status===400)errorNode.textContent='या खात्यासाठी योग्य डेअरी कोड आवश्यक आहे. तुमच्या डेअरीचा कोड टाका.';
     else if(error.status===403)errorNode.textContent='डेअरी सदस्यत्व सक्रिय नाही. प्रशासकाशी संपर्क साधा.';
     else if(error.status===404)errorNode.textContent=quickLogin&&!remembered?'या फोनवर आधीचे खाते सापडले नाही. खालील “नवीन फोन / खाते बदलायचे आहे?” निवडून एकदाच खाते जोडा.':'लॉगिन API उपलब्ध नाही. backend पुन्हा deploy करा.';
     else if(error.status===422)errorNode.textContent='मोबाईल/ईमेल, डेअरी कोड किंवा PIN चा प्रकार तपासा.';
     else if(error.status>=500)errorNode.textContent='सर्व्हरवर त्रुटी आहे. backend logs आणि PIN database migration तपासा.';
     else if(error instanceof TypeError)errorNode.textContent='सर्व्हरशी संपर्क होत नाही. इंटरनेट आणि HTTPS पत्ता तपासा.';
     else errorNode.textContent=error.message||'लॉगिन पूर्ण झाले नाही. पुन्हा प्रयत्न करा.';
     if(error.requestId)errorNode.textContent+=' · Ref '+error.requestId;
     errorNode.hidden=false;
   }finally{submit.disabled=false;submit.textContent=(registering?t('खाते तयार करा','Create account'):quickLogin?t('PIN वापरून पुढे','Continue with PIN'):t('लॉग इन करा','Sign in'))+' →';}
 };
}
// Previous completed dairy settlement is always safe to inspect (and may be finalized).
function previousCompletedTerm(){
 const current=termFor(today());const [year,month,day]=current.start.split('-').map(Number);
 const previousDay=new Date(year,month-1,day-1,12);
 const iso=[previousDay.getFullYear(),String(previousDay.getMonth()+1).padStart(2,'0'),String(previousDay.getDate()).padStart(2,'0')].join('-');
 return termFor(iso);
}
function termControls(){return `<div class="filterbar auto-range"><div class="field"><label for="periodStart">${t('पासून','From')}</label><input id="periodStart" type="date" value="${state.start}"></div><div class="field"><label for="periodEnd">${t('पर्यंत','To')}</label><input id="periodEnd" type="date" value="${state.end}"></div>${btn(t('सध्याचा हिशोब','Current term'),'currentTerm')}<p class="date-range-error" id="periodRangeError" role="status" aria-live="polite" hidden></p></div>`}
function actionTile(symbol,label,note,page){return `<button class="action-tile" data-page="${page}"><span class="big">${symbol}</span><b>${label}</b><small>${note}</small></button>`}
// One native, keyboard-accessible card for each daily workflow. Keep precise values,
// not shortened K/L figures; missing API fields are unknown rather than zero.
const ownerDashboardNumber=new Intl.NumberFormat('en-IN',{minimumFractionDigits:0,maximumFractionDigits:3});
function v515ShiftIcon(sh){return '<span class="v515-shift-icon '+sh+'" aria-hidden="true">'+dairyNavIcon(sh==='morning'?'sun':'moon')+'</span>';}
const ownerDashboardQuantity=new Intl.NumberFormat('en-IN',{maximumFractionDigits:3});
const ownerDashboardMoney=new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:0,maximumFractionDigits:2});
const ownerDashboardWholeMoney=new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:0});
function ownerDashboardValue(value,formatter){
 if(value==null||String(value).trim()===''||!Number.isFinite(Number(value)))return '—';
 return formatter.format(Number(value));
}
function ownerDashboardCard({page,kind,legacy='',icon,label,value,unit='',secondary='',secondaryLabel='',note='',quality=null,description=''}){
 const primary=clean(value),hasUnit=value!=='—'&&unit;
 const valueClass=primary.length>13?' dai-value-long':primary.length>10?' dai-value-medium':'';
 return `<button type="button" class="v451-home-card dai-metric-card dai-metric-${kind} ${legacy}" data-page="${page}" title="${clean(description)}">
  <span class="dai-metric-heading"><span class="dai-metric-icon" aria-hidden="true">${dairyNavIcon(icon)}</span><span class="v483-metric-title">${clean(label)}</span><span class="dai-metric-arrow" aria-hidden="true">${dairyNavIcon('chevron-right')}</span></span>
  <strong class="dai-metric-value${valueClass}">${primary}${hasUnit?` <span class="dai-metric-unit">${clean(unit)}</span>`:''}</strong>
  <span class="dai-metric-footer"><span class="dai-metric-detail">${secondaryLabel?`<small class="dai-metric-label">${clean(secondaryLabel)}</small>`:''}${secondary!==''?`<b class="dai-metric-secondary">${clean(secondary)}</b>`:''}</span></span>
  ${quality?`<span class="v483-quality"><span>FAT <b>${clean(quality[0])}</b></span><span>SNF <b>${clean(quality[1])}</b></span></span>`:''}
  ${note?`<small class="dai-metric-note">${clean(note)}</small>`:''}
 </button>`;
}
function dashboardReviewRow(action,icon,label,count,detail=''){
 return `<button type="button" class="v451-home-alert" data-action="${action}"><span class="v483-review-icon">${dairyNavIcon(icon)}</span><span class="v483-review-label">${clean(label)}${detail?`<small>${clean(detail)}</small>`:''}</span><b>${num(count)}</b>${dairyNavIcon('chevron-right')}</button>`;
}
async function v514HomeQueue(data,scope,day){
 if(!data?.operational)return data;
 const queue=await globalThis.window?.DairyAIOwnerOffline?.queueList(scope).catch(()=>[])||[];
 const records=queue.filter(r=>r.path==='/api/v3/owner/workflow/manual'&&r.body?.collection_date===day);
 if(!records.length)return data;
 const out={...data,local_unsynced:records.length},live={...data.operational,shifts:{...data.operational.shifts}};out.operational=live;
 let missing=live.incoming_amount==null;
 for(const record of records.filter(r=>!r.sync_attempted&&!r.error)){
  const b=record.body,q=Number(b.quantity_litres),old=Number(live.incoming_litres)||0;if(!(q>0)||Object.keys(v515QualityIssues({...b,collection_date:day})).length)continue;
  for(const k of ['fat','snf']){const prev=live['incoming_'+k],reading=Number(b[k]);live['incoming_'+k]=reading>0&&(old===0||prev!=null)?((old*(Number(prev)||0)+q*reading)/(old+q)):null;}
  live.incoming_litres=old+q;
  const quote=ownerLocalQuote({farmer_id:b.expected_farmer_id,milk_type:b.milk_type,collection_date:day,quantity:b.quantity_litres,fat:b.fat,snf:b.snf});
  const sh={...live.shifts[b.shift]};live.shifts[b.shift]=sh;const oldShift=Number(sh.incoming_litres)||0;for(const k of ['fat','snf']){const prev=sh['incoming_'+k],reading=Number(b[k]);sh['incoming_'+k]=reading>0&&(oldShift===0||prev!=null)?(oldShift*(Number(prev)||0)+q*reading)/(oldShift+q):null;}sh.incoming_litres=oldShift+q;
  if(quote&&sh.incoming_amount!=null){sh.incoming_amount=Number(sh.incoming_amount)+Number(quote.amount);sh.margin=Number(sh.outgoing_litres)>0&&sh.outgoing_amount!=null?Number(sh.outgoing_amount)-sh.incoming_amount:null;}else{sh.incoming_amount=null;sh.margin=null;}
  if(!quote)missing=true;else if(!missing)live.incoming_amount=Number(live.incoming_amount)+Number(quote.amount);
 }
 if(missing)live.incoming_amount=null;
 live.milk_margin=!missing&&Number(live.incoming_litres)>0&&Number(live.outgoing_litres)>0&&live.outgoing_amount!=null?Number(live.outgoing_amount)-Number(live.incoming_amount):null;
 return out;
}
let ownerHomeSeq=0,v528HomeShift=null,v528HomeDay=null;
async function ownerSummaryPage(force=false){
 const day=dairyDay(),scope=ownerOfflineScope(),token=state.token,seq=++ownerHomeSeq,rev=ownerDataRevision;
 if(v528HomeDay!==day){v528HomeDay=day;v528HomeShift=null;}
 const path='/api/v2/owner-summary?'+qs({day});
 const current=()=>seq===ownerHomeSeq&&scope===ownerOfflineScope()&&token===state.token&&state.page==='home'&&rev===ownerDataRevision;
 const paint=(data,cached=false)=>{
  if(!current())return;
  const qty=v=>ownerDashboardValue(v,ownerDashboardNumber);
  const amount=(v,whole=false)=>ownerDashboardValue(v,whole&&Number.isInteger(Number(v))?ownerDashboardWholeMoney:ownerDashboardMoney);
  const feedQty=Array.isArray(data?.feed_sales_quantities)?data.feed_sales_quantities.map(r=>ownerDashboardValue(r.quantity,ownerDashboardQuantity)+' '+feedUnit(r.unit)).join(' · '):'';
  const live=data?.operational||data,shift=v528HomeShift||dairyShift(),shiftData=live?.shifts?.[shift];
  const pending=data?.pending_review_count!=null?Number(data.pending_review_count):Math.max(Number(data?.pending_purchase_count)||0,Number(data?.pending_prices)||0),pendingSales=Number(data?.pending_sales_global_count??data?.pending_sales_count)||0,lowStock=Number(data?.low_stock_count)||0;
  const pendingFeed=Number(data?.pending_feed_count)||0,known=!!data?.operational,taskCount=pending+pendingSales;
  const quality=v=>ownerDashboardValue(v,new Intl.NumberFormat('en-IN',{minimumFractionDigits:1,maximumFractionDigits:1}));
  const balance=Number(live?.incoming_litres)-Number(live?.outgoing_litres);
  const margin=Number(live?.incoming_litres)>0&&Number(live?.outgoing_litres)>0?live?.milk_margin:null,hasBalance=Number.isFinite(balance)&&Math.abs(balance)>.0001;
  const alerts=data&&taskCount?'<button type="button" data-action="v514CombinedReview" class="v514-task v514-task-pending">'+dairyNavIcon('check')+'<span><b>'+t('तपासणी पूर्ण करा','Complete review')+' · '+num(taskCount)+'</b><small>'+t('विक्री मंजुरी','Sales approvals')+' '+num(pendingSales)+' · '+t('संदेश बाकी','Messages pending')+' '+num(pending)+'</small></span>'+dairyNavIcon('chevron-right')+'</button>':known&&!cached&&!data?.local_unsynced&&!pendingFeed?'<div class="v514-task v514-task-done">'+dairyNavIcon('check')+'<b>'+t('सर्व तपासणी पूर्ण','All checks complete')+'</b></div>':'';
  const dateLabel=new Intl.DateTimeFormat(t('mr-IN-u-nu-latn','en-IN'),{day:'numeric',month:'long',year:'numeric'}).format(new Date(day+'T12:00:00'));
  $('#view').innerHTML=`<section class="v451-home v483-home" aria-label="${t('आजचा हिशोब','Today’s totals')}">
   <div class="v449-day v483-date"><span>${dairyNavIcon('calendar')} ${clean(dateLabel)}</span>${cached?` <small>${t('जतन केलेली माहिती','Cached data')}</small>`:`<small>${t('आज','Today')}</small>`}</div>
   <div class="v464-margin v514-home-profit v515-home-profit ${Number(margin)<0?'v464-margin-negative':''}"><div class="v514-profit-main"><span><b>${t('नफा','Milk margin')}</b><small>${live?.outgoing_litres!=null&&Number(live.outgoing_litres)===0&&Number(live.incoming_litres)>0?t('विक्री बाकी','Sales pending'):hasBalance?(balance>0?t('शिल्लक दूध','Remaining milk'):t('विक्री जास्त','Sales exceed purchases'))+' '+qty(Math.abs(balance))+' '+t('लि.','L'):''}</small></span><strong>${amount(margin)}</strong></div><div class="v514-shift-profit v531-shifts" role="group" aria-label="${t('पाळी','Shift')}">${['morning','evening'].map(sh=>`<button type="button" data-v528-home-shift="${sh}" aria-pressed="${sh===shift}" class="${sh===shift?'active':''}">${v515ShiftIcon(sh)} <span>${saleShiftLabel(sh)} <b>${amount(live?.shifts?.[sh]?.margin)}</b></span></button>`).join('')}</div></div>
    ${alerts?'<div class="v514-home-task">'+alerts+'</div>':''}
    ${pendingFeed&&state.session?.role==='OWNER'?'<div class="v514-home-task"><button type="button" class="v514-task v514-task-pending" data-action="v528OpenFeedReview">'+dairyNavIcon('feed')+'<span><b>'+t('पशुखाद्य तपासणी बाकी','Feed review pending')+' · '+num(pendingFeed)+'</b></span>'+dairyNavIcon('chevron-right')+'</button></div>':''}
    ${data?.local_unsynced?'<div class="v514-home-task v514-task-pending">'+t('फोनवर जतन · सर्व्हर पुष्टी बाकी','Saved on device · sync pending')+' '+num(data.local_unsynced)+'</div>':''}
      <div class="v451-home-grid v483-metric-grid">
    ${ownerDashboardCard({page:'milk',kind:'incoming',legacy:'v449-milk-box incoming',icon:'milk-in',label:t('दूध खरेदी','Milk purchase'),value:qty(shiftData?.incoming_litres),unit:t('लि.','L'),secondary:amount(shiftData?.incoming_amount),quality:[quality(shiftData?.incoming_fat),quality(shiftData?.incoming_snf)],description:t('दूध नोंदी','Milk entries')})}
    ${ownerDashboardCard({page:'milkSales',kind:'outgoing',legacy:'v449-milk-box outgoing',icon:'truck',label:t('दूध विक्री','Milk sold'),value:qty(shiftData?.outgoing_litres),unit:t('लि.','L'),secondary:amount(shiftData?.outgoing_amount),quality:[quality(shiftData?.outgoing_fat),quality(shiftData?.outgoing_snf)],description:t('विक्री नोंदी','Sales records')})}
    ${ownerDashboardCard({page:'feed',kind:'feed',legacy:'v451-feed-card',icon:'feed',label:t('पशुखाद्य','Cattle feed'),value:amount(data?.feed_sales_amount),secondaryLabel:t('आजची विक्री','Today’s sales'),note:feedQty,description:t('विक्री व साठा','Sales & stock')})}
    ${ownerDashboardCard({page:'advances',kind:'advance',legacy:'v449-advance-box',icon:'advance',label:t('बाकी अॅडव्हान्स','Outstanding advance'),value:amount(data?.advance_outstanding,true),secondaryLabel:t('महिन्याचे व्याज','Billed interest this month'),secondary:amount(data?.month_billed_interest),description:t('अॅडव्हान्स तपशील · या महिन्यातील बिलातील व्याज','Advance details · interest billed this month')})}
   </div>
   ${lowStock?`<div class="v451-home-alerts">${dashboardReviewRow('homeFeedStock','alert',t('पशुखाद्याचा कमी साठा','Feed stock low'),lowStock)}</div>`:''}
   </section>`;
  ($('#view').querySelectorAll?.('[data-v528-home-shift]')||[]).forEach(b=>b.onclick=()=>{v528HomeShift=b.dataset.v528HomeShift;paint(data,cached);});
 };
 if(!$('.v514-home-profit'))paint(null);
 const snapshot=await ownerSnapshot(scope,path);
 if(!current())return false;
 if(snapshot){if(((!force||!$('.v514-home-profit'))&&!snapshot.dirty)||navigator.onLine===false)paint(await v514HomeQueue(snapshot.value,scope,day),true);if(navigator.onLine===false)return true;}
 try{const data=await api(path,'GET',null,{fresh:navigator.onLine!==false});if(!current())return false;paint(await v514HomeQueue(data,scope,day),navigator.onLine===false);return true;}
 catch(e){if(!current())return false;if(!snapshot){paint(null);$('#view .v449-day').insertAdjacentHTML('beforeend',`<small>${t('माहिती उपलब्ध नाही','Data unavailable')}</small>`);}return !!snapshot;}
}

async function homePage(force=false){
 if(['OWNER','MANAGER'].includes(state.session?.role))return ownerSummaryPage(force);
 return roleDailyHomePage();
}
function renderOwnerHome(sent,start,end,cached){
 const previousSearch=$('#sentTermSearch')?.value||'',previousOpen=$('#ownerTermMobile')?.open;
 state.termSent=sent;
 const day=dairyDay(),showToday=start<=day&&day<=end;
 const daily=sent.farmers.map(f=>f.days?.[day]).filter(Boolean);
 const summary=showToday?{litres:daily.reduce((n,d)=>n+Number(d.litres||0),0),amount:daily.reduce((n,d)=>n+Number(d.amount||0),0),farmers:daily.length}:{litres:sent.total_litres,amount:sent.total_amount,farmers:sent.farmers.length};
 const days=[...new Set(sent.farmers.flatMap(f=>Object.keys(f.days||{})))].sort();
 const mobileFarmers=sent.farmers.map(f=>`<button type="button" class="record-card owner-term-card" data-sentfind="${clean((f.code+' '+f.name).toLowerCase())}" data-action="sentFarmer" data-id="${clean(f.farmer_id)}"><span><b>${clean(f.name)}</b><small>${t('रोल','Roll')} ${clean(f.code)}</small></span><span class="card-numbers"><strong>${milkDecimal(f.litres)} L</strong><small>${money(f.amount)}</small></span><span aria-hidden="true">›</span></button>`).join('');
 const dayHeaders=days.map(d=>`<th>${clean(d.slice(8))}</th>`).join('');
 const farmerRows=sent.farmers.map(f=>`<tr data-sentfind="${clean((f.code+' '+f.name).toLowerCase())}">
 <td><b>${clean(f.code)}</b></td><td><button class="farmer-link" data-action="sentFarmer" data-id="${f.farmer_id}">${clean(f.name)} ↗</button></td>
 ${days.map(d=>`<td class="numeric">${f.days[d]?milkDecimal(f.days[d].litres):'—'}</td>`).join('')}
 <td class="numeric"><b>${milkDecimal(f.litres)} L</b></td><td class="numeric positive">${money(f.amount)}</td></tr>`).join('');
 $('#view').innerHTML=`<section class="hero compact-hero owner-home-hero"><div class="owner-home-desktop-heading"><h2>${t('सध्याचा दूध हिशोब','Current term milk')}</h2>
 <p>${clean(state.start)} — ${clean(state.end)} · ${t('पाठवलेल्या दूध नोंदी','Confirmed and sent entries')}</p></div>
 <div class="owner-mobile-summary"><div class="owner-summary-heading"><h2>${showToday?t('आजचे पाठवलेले दूध','Today’s sent milk'):t('निवडलेल्या कालावधीचा हिशोब','Selected period')}</h2><small>${showToday?clean(day):`${clean(start)} — ${clean(end)}`}</small></div><div><small>${t('दूध','Milk')}</small><strong>${milkDecimal(summary.litres)} L</strong></div><div><small>${t('दूध रक्कम','Milk earnings')}</small><strong>${money(summary.amount)}</strong></div><div><small>${t('शेतकरी','Farmers')}</small><strong>${num(summary.farmers)}</strong></div></div>
 ${cached?`<small class="small-muted">${t('शेवटची जतन केलेली माहिती','Last cached data')}</small>`:''}
 ${btn('＋ '+t('दूध नोंद','New milk entry'),'milkGo','primary')}</section>
 ${termControls()}
 <div class="stats owner-home-stats">${stat(t('टर्ममध्ये पाठवलेले दूध','Sent milk this term'),`${milkDecimal(sent.total_litres)} L`,`${num(sent.total_entries)} ${t('नोंदी','entries')}`,'◉')}
 ${stat(t('पाठवलेली दूध कमाई','Sent milk earnings'),money(sent.total_amount),t('दरपत्रकानुसार','Based on effective rate charts'),'₹')}
 ${stat(t('शेतकरी','Farmers'),num(sent.farmers.length),t('पाठवलेल्या नोंदी असलेले','With sent records'),'♙')}</div>
 ${panel(t('सर्व नोंदीच्या दूध नोंदी','All sent milk entries for selected term'),`
 <div class="term-topline"><p class="small-muted">${t('रोल नंबर शोधा किंवा शेतकऱ्यावर क्लिक करून सकाळ/संध्याकाळचे सर्व तपशील पाहा','Search roll or open a farmer for morning/evening records')}</p>
 <strong>${milkDecimal(sent.total_litres)} L · ${money(sent.total_amount)}</strong></div>
 <input class="search term-search" id="sentTermSearch" placeholder="${t('F · रोल / नाव शोधा','F · Search roll / name')}" aria-label="Search sent milk">
 <div class="scrolltable owner-term-desktop"><table class="workflow-term"><thead><tr><th>${t('रोल','Roll')}</th><th>${t('शेतकरी','Farmer')}</th>${dayHeaders}<th>${t('लिटर','Litres')}</th><th>${t('रक्कम','Amount')}</th></tr></thead>
 <tbody>${farmerRows||`<tr><td colspan="${days.length+4}">${t('या टर्ममध्ये पाठवलेल्या नोंदी नाहीत','No sent entries yet this term')}</td></tr>`}</tbody></table></div>
 <details class="owner-term-mobile" id="ownerTermMobile"><summary>${t('शेतकऱ्यांचा संपूर्ण हिशोब पहा','View all farmer records')} · ${num(sent.farmers.length)}</summary><div class="owner-term-card-list">${mobileFarmers||empty(t('या टर्ममध्ये पाठवलेल्या नोंदी नाहीत','No sent entries yet this term'))}</div></details>
 <p class="small-muted">${t('ही पाठवलेली V3 दूध कमाई आहे. पशुखाद्य, अनामत, अॅडव्हान्स व अंतिम देय रक्कम वेगळ्या १०-दिवसांच्या बिलिंगमध्ये तपासा. पूर्ण टर्ममध्ये तपासून पाठवलेल्या V3 नोंदी अंतिम बिलात मोजल्या जातात.','V3 sent milk earnings are not final payable. Feed, savings, advances and bank payouts use the verified completed-term billing snapshot.')}</p>`)}
 <div class="actions">${btn(t('१० दिवसांचा हिशोब / जुन्या नोंदी','Open billing / legacy records'),'openBilling','outline')}</div>`;
 const search=$('#sentTermSearch');if(search){search.value=previousSearch;search.oninput=()=>{const q=search.value.trim().toLowerCase();if(q&&$('#ownerTermMobile'))$('#ownerTermMobile').open=true;$$('[data-sentfind]').forEach(el=>{el.hidden=!el.dataset.sentfind.includes(q)})};if(previousOpen)$('#ownerTermMobile').open=true;search.oninput();}
 return true;
}
function homeFarmer(el){const id=Number(el.dataset.id),date=el.dataset.date||'';
 const board=state.termBoard;const f=board?.farmers.find(r=>r.customer_id===id);if(!f)return;
 const rows=(state.milkRows||[]).filter(r=>r.customer_id===id&&(!date||r.date===date));
 showModal(`${clean(f.name)} · ${clean(f.code)}`,`<div class="stack">
  <div class="moneyline"><span>${t('दूध एकूण','Total milk')}</span><b>${milkDecimal(f.litres)} L · ${money(f.milk_amount)}</b></div>
  <div class="moneyline total"><span>${t('आतापर्यंत देय','Payable so far')}</span><b>${money(f.payable)}</b></div>
  <h3>${date?clean(date):t('या टर्मच्या नोंदी','Entries in this term')}</h3>
  ${rows.length?rows.map(r=>`<div class="milk-detail-line"><div><b>${clean(r.date)} · ${clean(r.session||'')}</b><small>${milkDecimal(r.quantity)} L · FAT ${milkDecimal(r.fat??'—',true)} · SNF ${milkDecimal(r.snf??'—',true)}</small></div><strong>${money(r.amount)}</strong>${r.source==='V3'?`<button class="iconbutton icon-edit" data-action="reviewHomeV3" data-date="${clean(r.date)}" aria-label="${t('V3 तपासणी उघडा','Open V3 quality review')}" title="${t('तपासणी / दुरुस्ती','Review or correct')}">✎</button>`:`<button class="iconbutton icon-edit" data-action="editHomeMilk" data-id="${r.id}" title="${t('दुरुस्ती','Correct entry')}" aria-label="${t('नोंद दुरुस्त करा','Correct entry')}">✎</button>`}</div>`).join(''):empty(t('या दिवशी दूध नोंद नाही','No milk entries for this date'))}
 </div>`,btn('＋ '+t('दूध नोंद','Add milk'),'manualMilk','outline'));}
async function sentFarmer(el){const id=Number(el.dataset.id);const result=await api(`/api/v3/owner/workflow/term/farmer/${id}?${qs({start:state.start,end:state.end})}`);
 state.sentDetailRows=result.rows;showModal(`${clean(result.farmer.name)} · ${clean(result.farmer.code)}`,`<div class="stack">
 ${result.rows.map(r=>`<div class="milk-detail-line"><span><b>${clean(r.date)} · ${r.shift==='morning'?'सकाळ':'संध्याकाळ'}</b>
 <small>${milkDecimal(r.litres)} L · FAT ${milkDecimal(r.fat??'—',true)} · SNF ${milkDecimal(r.snf??'—',true)} · ${money(r.rate)}/L</small></span>
 <b>${money(r.amount)}</b><button class="iconbutton icon-edit" data-action="editSent" data-id="${r.id}" title="${t('दुरुस्ती','Correct entry')}" aria-label="${t('दुरुस्ती','Correct entry')}">✎</button></div>`).join('')}
 <p class="notice">${t('दुरुस्ती आवश्यक असल्यास तपासणी पानावर नोंद शोधा; पाठवलेल्या नोंदींचा बदल इतिहासात जतन होतो.','To correct a sent entry, open quality review; changes are audited.')}</p></div>`);}
function editSent(el){const r=(state.sentDetailRows||[]).find(x=>x.id===Number(el.dataset.id));if(!r)return;
 state.sentEdit=r;showModal(`${clean(r.code)} · ${clean(r.name)} · ${clean(r.date)}`,
 `<p class="notice">${t('पाठवलेली नोंद बदलल्यास नवीन सूचना तयार यादीत जाईल. अंतिम बिल बदलता येणार नाही.','Corrections return to Ready; finalized bills cannot be edited.')}</p>
 <div class="formgrid">${input('sentL',t('लिटर','Litres'),r.litres,'number','step="0.001"')}${input('sentF','FAT',r.fat,'number','step="0.01"')}
 ${input('sentS','SNF',r.snf,'number','step="0.01"')}${input('sentReason',t('दुरुस्ती कारण','Reason'),'','text','required')}</div>`,
 btn(t('दुरुस्ती जतन करा','Save correction'),'saveSent','primary'));}
async function saveSent(){const r=state.sentEdit;if(!r)return;const reason=value('sentReason').trim();if(!reason)throw Error(t('दुरुस्ती कारण आवश्यक','Reason required'));
 await post(`/api/v3/owner/workflow/collections/${r.id}/prepare`,{expected_version:r.version,quantity_litres:value('sentL'),fat:value('sentF'),snf:value('sentS'),correction_reason:reason});
 closeModal();state.workflowStage='READY';state.entryDay=r.date;state.entryShift=r.shift;state.workflowCenter=r.center_id?String(r.center_id):'';await go('check');toast(t('सुधारलेली नोंद पुन्हा पाठवायला तयार','Corrected entry is ready to resend'));}
function editHomeMilk(el){state.editReturnPage='home';milkDetails(el.dataset.id)}

function fieldBadge(row,key){const conf=row.field_confidence?.[key];const value=key==='quantity_litres'?row.quantity:key==='fat_percent'?row.fat:key==='snf_percent'?row.snf:key==='quantity'?row.quantity:'';
 const corrected=row.corrected_by||row.field_values?.[key]?.corrected_value!==undefined&&row.field_values?.[key]?.corrected_value!==row.field_values?.[key]?.value;
 if(value===null||value===undefined||value==='')return `<span class="invalid">?</span>`;
 return !corrected&&conf!==undefined&&conf<.9?`<span class="${conf<.7?'invalid':'uncertain'}">${num(value)}</span>`:num(value)}
// V3.33: A single three-tab navigation with a locally updated Check count.
// The pending count is refreshed by existing center-summary calls when opening
// Entries or Checking, never by an extra request after saving a manual entry.
const milkPendingBadge={day:null,shift:null,count:null};
function setMilkPendingFromSummary(summary){return (summary.centers||[]).reduce((n,c)=>n+Number(c.check||0),0)+Number(summary.unassigned?.check||0);}
let pendingRefreshTimer, pendingRefreshSeq=0,pendingRefreshDue=0,lastPendingRefresh=0;
function schedulePendingRefresh(){
 if(!['milk','check','home'].includes(state.page)||navigator.onLine===false)return;
 const delay=ownerSyncRunning?Math.max(1200,15000-(Date.now()-lastPendingRefresh)):1200;
 const due=Date.now()+delay;
 if(pendingRefreshTimer&&pendingRefreshDue<=due)return;
 clearTimeout(pendingRefreshTimer);pendingRefreshDue=due;
 pendingRefreshTimer=setTimeout(()=>{
  pendingRefreshTimer=null;
  if(!state.session||navigator.onLine===false||!['milk','check','home'].includes(state.page))return;
  if(state.page==='home'){void homePage(true).catch(()=>{});return;}
  if(state.page==='check'&&state.workflowStage==='TERM'&&$('#compactTermRows')){
   if(termUI.saving||document.activeElement?.matches?.('#compactTermRows input')){schedulePendingRefresh();return;}
   void termLoadSelection(true);
  }
  lastPendingRefresh=Date.now();
  void refreshPendingCount(true);
  if(state.page==='milk')void refreshMilkCenterSummary(true);
 },delay);
}
async function refreshPendingCount(force=false){
 if(state.page==='check'&&state.workflowStage!=='TERM'&&$('#checkRows')){
  if(state.reviewBusy||$('#checkRows .review-dirty')||document.activeElement?.matches('#checkRows input:not(:disabled)')){state.reviewRefreshNeeded=true;return;}
  state.reviewRefreshNeeded=false;try{await checkPage(true);}catch{state.reviewRefreshNeeded=true;}return;
 }
 const seq=++pendingRefreshSeq,revision=ownerDataRevision,scope=ownerOfflineScope();
 const term=state.page==='check'&&state.workflowStage!=='TERM'?state.reviewTerm:null;
 const path='/api/v3/owner/workflow/pending-days'+(term?'?'+qs(term):'');
 const current=()=>seq===pendingRefreshSeq&&revision===ownerDataRevision&&scope===ownerOfflineScope()&&['milk','check'].includes(state.page)&&term===(state.page==='check'&&state.workflowStage!=='TERM'?state.reviewTerm:null);
 const paint=(pending,cached)=>{if(!current())return;
  state.pendingReviewCount=pending?.total_pending??pending?.days?.reduce((n,d)=>n+Number(d.check)+Number(d.ready),0)??null;
  $$('[data-pending-count]').forEach(el=>{el.textContent=state.pendingReviewCount==null?'—':String(state.pendingReviewCount);el.title=cached?t('शेवटची जतन केलेली माहिती','Last cached count'):'';});
 };
 const snapshot=await ownerSnapshot(scope,path);
 if(!current())return;
 if(snapshot&&(!snapshot.dirty||navigator.onLine===false))paint(snapshot.value,true);
 if(navigator.onLine===false)return;
 try{paint(await api(path,'GET',null,{fresh:true}),false);}catch(e){if(!ownerTemporaryReadError(e))paint(null,false);}
}
function milkTabs(active){
 if(active!=='landing')return '';
 return milkRegisterTabs('purchase',active);
}
function milkRegisterTabs(kind,active){
 if(active!=='landing')return '';
 const sale=kind==='sale',count=sale?(saleUI.pendingCount??'—'):(state.pendingReviewCount??'—');
 const options=[[sale?'milkSaleDaily':'milkEntryOpen',sale?t('विक्री नोंदी','Sales entry'):t('दूध नोंदी','Milk entry'),'register-pen',''],[sale?'milkSaleCheck':'openCheck',t('तपासणी','Checking'),'check',count],[sale?'milkSaleAll':'openTermLedger',t('सर्व नोंदी','All records'),'register-table','']];
 return '<nav class="v514-milk-menu" aria-label="'+(sale?t('दूध विक्री','Milk sales'):t('दूध खरेदी','Milk purchase'))+'">'+options.map(([action,label,icon,n])=>'<button type="button" data-action="'+action+'"><span class="v515-menu-icon">'+dairyNavIcon(icon)+'</span><b>'+label+'</b>'+(n!==''?'<span class="v515-menu-count" '+(!sale?'data-pending-count':'data-v514-sale-count')+'>'+n+'</span>':'')+'</button>').join('')+'</nav>';
}
async function v514MilkLanding(kind){
 const sale=kind==='sale',host=$('#view'),key=ownerOfflineScope(),day=dairyDay();
 host.innerHTML='<section class="v514-milk-landing"><div id="v514MilkOverview"></div>'+milkRegisterTabs(kind,'landing')+'</section>';
 const current=()=>host.querySelector('#v514MilkOverview')&&key===ownerOfflineScope()&&state.page===(sale?'milkSales':'milk')&&(sale?saleUI.landing:state.milkLanding);
 const paint=data=>{if(!current()||!data)return;const x=data.operational||data,k=sale?'outgoing':'incoming';$('#v514MilkOverview').innerHTML='<div class="v514-module-total"><span>'+clean(day.split('-').reverse().join('/'))+'<b>'+ownerDashboardValue(x[k+'_litres'],ownerDashboardNumber)+' '+t('लि.','L')+'</b></span><strong>'+ownerDashboardValue(x[k+'_amount'],ownerDashboardMoney)+'</strong><div class="v515-module-quality"><span>FAT '+v511MoneyNumber(x[k+'_fat'])+'</span><span>SNF '+v511MoneyNumber(x[k+'_snf'])+'</span></div></div>';if(sale){saleUI.pendingCount=data.pending_sales_global_count??data.pending_sales_count;const c=$('[data-v514-sale-count]');if(c)c.textContent=saleUI.pendingCount??'—';}else{state.pendingReviewCount=data.pending_review_count;const c=$('[data-pending-count]');if(c)c.textContent=state.pendingReviewCount??'—';}};
 const path='/api/v2/owner-summary?'+qs({day}),snapshot=await ownerSnapshot(key,path);if(snapshot)paint(snapshot.value);
 try{paint(await api(path,'GET',null,{fresh:navigator.onLine!==false}));}catch{}
}
const saleUI={scope:'',day:'',shift:'morning',rows:[],rowsDay:'',allRows:[],buyers:[],edit:null,form:false,all:false,seq:0,previewSeq:0,price:null,timer:null,request:null,saving:false,initialSignature:null,buyer:'',kind:'cow',animate:null,status:'loading',cached:false,allStart:'',allEnd:'',allQuery:'',allShift:''};
function saleBody(){
 return {quality_policy:515,dispatch_date:value('milkSaleDay'),shift:value('milkSaleShift'),milk_type:value('milkSaleType'),buyer:value('milkSaleBuyer').trim(),litres:value('milkSaleLitres'),fat:value('milkSaleFat'),snf:value('milkSaleSnf')};
}
function saleSignature(body){return JSON.stringify(body);}
function milkSaleTotals(rows){
 return {litres:rows.reduce((sum,r)=>sum+Math.round(Number(r.litres||0)*1000),0)/1000,amount:rows.reduce((sum,r)=>sum+Math.round(Number(r.amount||0)*100),0)/100};
}
function milkSaleQuantity(v){return v==null?'—':new Intl.NumberFormat(state.lang==='mr'?'mr-IN-u-nu-latn':'en-IN',{minimumFractionDigits:0,maximumFractionDigits:3}).format(Number(v));}
function milkSaleClearPreview(){clearTimeout(saleUI.timer);saleUI.price=null;++saleUI.previewSeq;}
function saleRegisterTabs(all){return milkRegisterTabs('sale',saleUI.review?'check':all?'term':'milk');}
function v510DateHeader(id,day,back,locked=false){
 return '<div class="v510-day-header"><button type="button" class="v510-date-step" data-v510-date="'+id+'" data-step="-1" '+(locked?'disabled':'')+' aria-label="'+t('मागील दिवस','Previous day')+'">‹</button><label><input type="date" id="'+id+'" value="'+clean(day)+'" max="'+dairyDay()+'" '+(locked?'readonly':'')+' aria-label="'+t('तारीख','Date')+'"></label><button type="button" class="v510-date-step" data-v510-date="'+id+'" data-step="1" '+(locked||day>=dairyDay()?'disabled':'')+' aria-label="'+t('पुढील दिवस','Next day')+'">›</button></div>';
}
function v510DateClick(e){
 const b=e.target.closest('[data-v510-date]');if(!b||b.disabled)return;
 const field=document.getElementById(b.dataset.v510Date);if(!field||field.readOnly||!validCalendarDate(field.value)||saleUI.saving||state.reviewBusy||ownerSubmitting.size)return;
 if(field.id==='milkSaleDay'&&!milkSaleConfirmDiscard())return;
 const next=billingNextDate(field.value,Number(b.dataset.step));if(next>dairyDay()||next<'2000-01-01')return;
 field.value=next;field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));
 const nextButton=b.parentElement?.querySelector('[data-step="1"]');if(nextButton)nextButton.disabled=field.value>=dairyDay();
}
function registerShiftToggle(shift,action,legacy=false){
 const options=[['morning',t('सकाळ','Morning'),'☀'],['evening',t('संध्याकाळ','Evening'),'☾']];
 if(legacy)options.push(['legacy',t('जुनी नोंद','Earlier sale'),'']);
 return `<div class="dai-shift-toggle" role="group" aria-label="${t('पाळी','Shift')}">${options.map(([key,label,icon])=>`<button type="button" class="${shift===key?'active':''}" aria-pressed="${shift===key}" data-action="${action}" data-value="${key}"><span aria-hidden="true">${icon}</span> ${label}</button>`).join('')}</div>`;
}
function saleScope(){
 const scope=ownerOfflineScope();
 if(scope!==saleUI.scope){milkSaleClearPreview();Object.assign(saleUI,{scope,day:dairyDay(),shift:dairyShift(),rows:[],rowsDay:'',allRows:[],buyers:[],edit:null,all:false,form:false,price:null,request:null,buyer:'',kind:'cow',animate:null,allStart:'',allEnd:'',allQuery:'',allShift:'',cached:false,reviewRange:null,editFromReview:false,termMode:'buyer',termBuyer:'',termSelected:null,termDraft:null});}
 return scope;
}
function saleBuyerNames(rows=[]){
 return [...new Set([...saleUI.buyers,...rows.map(r=>r.buyer),saleUI.buyer,saleUI.edit?.buyer].map(v=>String(v||'').trim()).filter(Boolean))];
}
function paintSaleBuyers(){
 const list=$('#milkSaleBuyerPick');if(!list)return;
 const names=saleBuyerNames(saleUI.rows);list.innerHTML=names.map(x=>'<option value="'+clean(x)+'"></option>').join('');const f=$('#milkSaleBuyer');if(f&&!f.value&&names.length){f.value=names[0];if(!saleUI.edit&&saleUI.initialSignature){const before=JSON.parse(saleUI.initialSignature);before.buyer=f.value;saleUI.initialSignature=JSON.stringify(before);}f.dispatchEvent(new Event('input',{bubbles:true}));}f?._v512BuyerPaint?.();
}
async function loadMilkSaleBuyers(scope){
 const pick=$('#milkSaleBuyerPick');if(!pick)return;
 const path='/api/v2/milk-sales/buyers',snapshot=await ownerSnapshot(scope,path);
 const current=()=>scope===ownerOfflineScope()&&state.page==='milkSales'&&pick.isConnected;
 if(!current())return;
 if(snapshot?.value?.buyers){saleUI.buyers=[...new Set([...saleUI.buyers,...snapshot.value.buyers])];paintSaleBuyers();}
 if(navigator.onLine===false)return;
 try{const result=await api(path,'GET',null,{fresh:true});if(current()){saleUI.buyers=[...new Set([...saleUI.buyers,...(result.buyers||[])])];paintSaleBuyers();}}catch{/* existing choices remain available */}
}
function saleShiftLabel(shift){
 return shift==='morning'?t('सकाळ','Morning'):shift==='evening'?t('संध्याकाळ','Evening'):t('जुनी नोंद','Earlier sale');
}
function v496WarningLabel(fields){
 return '⚠ '+(fields||[]).map(f=>f==='litres'||f==='quantity'?t('प्रमाण','Quantity'):f.toUpperCase()).join(' · ');
}
function v496SaleWarning(r){const baseline=Number(r.volume_baseline),volume=r.volume_baseline!=null&&Math.abs(Number(r.litres)-baseline)>=Math.max(10,baseline*.5);return r.v496Warning||[...(volume?['litres']:[]),...['fat','snf'].filter(f=>{const v=Number(r[f]);return v>0&&(f==='fat'?(v<2||v>10):(v<6||v>12));})];}
let v510SalePrior={scope:'',day:'',rows:[]};
function v510SaleVolume(body,rows){
 const day=body.dispatch_date;if(!validCalendarDate(day))return false;const first=billingNextDate(day,-3),prior=rows.filter(r=>r.dispatch_date>=first&&r.dispatch_date<day&&r.shift===body.shift&&r.milk_type===body.milk_type&&String(r.buyer).trim().toLowerCase()===String(body.buyer).trim().toLowerCase()&&Number(r.litres)>0);
 const n=Number(body.litres);if(!prior.length||!(n>0))return false;
 const avg=prior.reduce((x,r)=>x+Number(r.litres),0)/prior.length;
 return Math.abs(n-avg)>=Math.max(10,avg*.5);
}
function v510SaleAdvice(){
 const hint=$('#v510SaleVague');if(!hint)return;
 const body=saleBody(),issues=v515Mark({fat:$('#milkSaleFat'),snf:$('#milkSaleSnf')},{...body,purpose:'SALE'},saleUI.edit?{chart_id:saleUI.edit.rate_chart_id??saleUI.edit.chart_id}:undefined);
 const invalid=Object.keys(issues).filter(k=>body[k]);
 const save=$('#milkSaleForm [type=submit]');if(save)save.disabled=saleUI.saving||Object.keys(issues).length>0;
 hint.classList.toggle('v515-quality-error',invalid.length>0);
 if(invalid.length){hint.hidden=false;hint.textContent=v515QualityMessage(Object.fromEntries(invalid.map(k=>[k,issues[k]])));return;}
 const rows=v510SalePrior.scope===ownerOfflineScope()&&v510SalePrior.day===body.dispatch_date?v510SalePrior.rows:[];
 const warning=v510SaleVolume(body,rows)||v496SaleWarning(body).length>0;
 hint.hidden=!warning;$('#milkSaleLitres')?.classList.toggle('v486-amber',warning);hint.textContent=warning?t('⚠ असामान्य नोंद · तपासा','Unusual entry · please review'):'';
}
async function v510WarmSalePrior(scope,day){
 const field=$('#milkSaleDay');if(!field||!validCalendarDate(day))return;
 const path='/api/v2/milk-sales?'+qs({day,start:billingNextDate(day,-3),end:billingNextDate(day,-1)});
 const current=()=>field.isConnected&&field.value===day&&scope===ownerOfflineScope();
 try{const snapshot=await ownerSnapshot(scope,path);if(current()&&snapshot?.value?.rows){v510SalePrior={scope,day,rows:snapshot.value.rows};v510SaleAdvice();}
 if(navigator.onLine!==false){const result=await api(path,'GET',null,{fresh:true});if(current()){v510SalePrior={scope,day,rows:result.rows||[]};v510SaleAdvice();}}}catch{}
}
function saleTypeLabel(kind){return kind==='cow'?t('गाय','Cow'):kind==='buffalo'?t('म्हैस','Buffalo'):'—';}
function canModifyMilkSale(row){return !!row&&!row.term_locked&&(state.session?.role==='OWNER'||row.dispatch_date===dairyDay()||['PENDING','RETURNED'].includes(row.approval_status))&&navigator.onLine!==false&&!saleUI.cached;}
function saleApprovalLabel(r){return r.approval_status==='APPROVED'?t('मंजूर','Approved'):r.approval_status==='LEGACY'?t('जुनी नोंद','Legacy record'):r.approval_status==='RETURNED'?t('दुरुस्ती बाकी','Returned'):t('तपासणी बाकी','Pending review');}
function saleRecordActions(r,actions=true){
 if(!actions||!canModifyMilkSale(r))return '';
 return `<div class="v464-sale-row-actions">${btn(t('संपादन','Edit'),'milkSaleEdit','outline small',`data-id="${Number(r.id)}"`)}${btn(t('रद्द','Cancel'),'milkSaleDeleteRow','outline small',`data-id="${Number(r.id)}"`)}</div>`;
}
function saleMobileCards(sorted,actions){
 let day='';
 return '<div class="v466-sale-cards">'+sorted.map(r=>{
  const head=day!==r.dispatch_date;day=r.dispatch_date;
  return `${head?`<h3>${day===dairyDay()?t('आज','Today')+' · ':''}${clean(day.split('-').reverse().join('-'))}</h3>`:''}
   <article class="v466-sale-card ${v496SaleWarning(r).length?'v496-vague-row':''}"><small>${v496SaleWarning(r).length?v496WarningLabel(v496SaleWarning(r))+' · ':''}${saleShiftLabel(r.shift)} · ${saleTypeLabel(r.milk_type)} · ${saleApprovalLabel(r)}</small><b>${clean(r.buyer||'—')}</b>
   <div class="v466-sale-amount"><strong>${milkSaleQuantity(r.litres)} ${t('लि.','L')}</strong><strong>${money(r.amount)}</strong></div>
   <small>FAT ${milkSaleQuantity(r.fat)} · SNF ${milkSaleQuantity(r.snf)} · ${r.rate_per_litre==null?'—':money(r.rate_per_litre)+'/L'}</small>
   ${saleRecordActions(r,actions)}</article>`;
 }).join('')+'</div>';
}
function saleRecordTable(rows,{actions=true}={}){
 if(!rows.length)return `<p class="v450-sale-empty">${t('नोंद नाही','No records')}</p>`;
 const sorted=[...rows].sort((a,b)=>b.dispatch_date.localeCompare(a.dispatch_date)||(b.shift==='evening')-(a.shift==='evening')||b.id-a.id);
 return saleMobileCards(sorted,actions)+`<div class="v464-table-scroll v466-sale-desktop" tabindex="0" aria-label="${t('विक्री नोंदी','Sales records')}"><table class="v464-sale-table"><thead><tr><th>${t('दिनांक','Date')}</th><th>${t('पाळी','Shift')}</th><th>${t('खरेदीदार','Buyer')}</th><th>${t('प्रकार','Type')}</th><th>${t('लिटर','Litres')}</th><th>FAT</th><th>SNF</th><th>${t('दर ₹/लि.','Rate ₹/L')}</th><th>${t('रक्कम ₹','Amount ₹')}</th>${actions?`<th>${t('कृती','Actions')}</th>`:''}</tr></thead><tbody>${sorted.map(r=>`<tr class="${v496SaleWarning(r).length?'v496-vague-row':''}"><td>${clean(r.dispatch_date.split('-').reverse().join('-'))}</td><td>${saleShiftLabel(r.shift)}</td><td><b>${clean(r.buyer||'—')}</b><small class="v482-status">${saleApprovalLabel(r)}${v496SaleWarning(r).length?' · '+v496WarningLabel(v496SaleWarning(r)):''}</small></td><td>${saleTypeLabel(r.milk_type)}</td><td>${milkSaleQuantity(r.litres)}</td><td>${milkSaleQuantity(r.fat)}</td><td>${milkSaleQuantity(r.snf)}</td><td>${r.rate_per_litre==null?'—':money(r.rate_per_litre)}</td><td><b>${money(r.amount)}</b></td>${actions?`<td>${saleRecordActions(r)}</td>`:''}</tr>`).join('')}</tbody></table></div>`;
}
function saleTotalsMarkup(rows){
 const totals=milkSaleTotals(rows);
 return `<div class="v450-sale-summary"><span>${t('एकूण विक्री','Total sold')} <strong>${milkSaleQuantity(totals.litres)} ${t('लि.','L')}</strong></span><strong>${money(totals.amount)}</strong></div>`;
}
async function milkSalesPage(){
 if(!['OWNER','MANAGER'].includes(state.session?.role))throw Error(t('परवानगी नाही','Not permitted'));
 const scope=saleScope();if(!saleUI.day)saleUI.day=dairyDay();if(saleUI.landing)return v514MilkLanding('sale');
 milkSaleClearPreview();saleUI.review=false;saleUI.reviewRange=null;saleUI.allDetail=null;saleUI.all=false;saleUI.form=true;saleUI.edit=null;saleUI.rows=[];saleUI.rowsDay='';saleUI.cached=false;saleUI.status='loading';
 renderMilkSales();void loadMilkSaleBuyers(scope);
 await loadMilkSaleHistory();
}
function renderMilkSales(){
 const e=saleUI.edit,shift=['morning','evening'].includes(e?.shift)?e.shift:['morning','evening'].includes(saleUI.shift)?saleUI.shift:dairyShift(),kind=e?.milk_type||saleUI.kind||'cow';
 const offline=navigator.onLine===false,buyer=e?.buyer??saleUI.buyer??'';
 $('#view').innerHTML=`${saleRegisterTabs(saleUI.all)}<div class="entry-workflow v464-milk-entry"><section class="panel manual-milk-panel"><form id="milkSaleForm" autocomplete="off" class="quick-milk-form v464-sale-form v450-sale-form">
 ${e?`<div class="v464-edit-head"><strong>${t('विक्री दुरुस्त करा','Edit sale')} · ${clean(e.buyer||'—')}</strong>${btn(t('मागे','Back'),'milkSaleCancel','outline','type="button"')}</div>`:''}
 <div class="v515-dayline">${v510DateHeader('milkSaleDay',e?.dispatch_date||saleUI.day,'ownerPageBack',!!e)}<div class="entry-shifts v510-shifts"><input type="hidden" id="milkSaleShift" value="${shift}">${['morning','evening'].map(s=>`<button type="button" class="chip ${s===shift?'active':''}" aria-pressed="${s===shift}" data-action="milkSaleFormShift" data-value="${s}" aria-label="${saleShiftLabel(s)}" title="${saleShiftLabel(s)}">${v515ShiftIcon(s)}</button>`).join('')}</div></div>
 <div id="v486SaleCount" class="v486-simple-count"></div><div id="milkSaleHistory" class="dai-live-register" aria-label="${t('मागील विक्री नोंदी','Recent sales')}"></div>
 <div class="quick-identity"><div class="field v464-buyer-field"><label for="milkSaleBuyer">${t('खरेदीदार','Buyer')}</label><input id="milkSaleBuyer" readonly aria-label="${t('खरेदीदाराचे नाव','Buyer name')}" value="${clean(buyer)}" placeholder="${t('खरेदीदार निवडा','Choose buyer')}"><datalist id="milkSaleBuyerPick"></datalist></div>
 <label class="field"><span>${t('दूध प्रकार','Milk type')}</span><select id="milkSaleType"><option value="cow" ${kind==='cow'?'selected':''}>${t('गाय','Cow')}</option><option value="buffalo" ${kind==='buffalo'?'selected':''}>${t('म्हैस','Buffalo')}</option></select></label></div>
 ${[['milkSaleLitres',t('लिटर','Litres'),e?.litres],['milkSaleFat','FAT',e?.fat],['milkSaleSnf','SNF',e?.snf]].map(([id,label,val])=>`<label class="field"><span>${label}</span><input id="${id}" inputmode="decimal" autocomplete="off" enterkeyhint="${id==='milkSaleSnf'?'done':'next'}" value="${clean(val==null?'':String(Number(val)))}"></label>`).join('')}
 <div class="dai-register-action"><small id="v510SaleVague" class="workflow-volume-hint" hidden></small><div id="milkSalePrice" class="v449-sale-price" aria-live="polite" hidden></div><button class="btn primary" type="submit" ${offline?'disabled':''}>${e?t('दुरुस्ती जतन करा','Save correction'):t('जतन व पुढे','Save & next')}</button></div>
 ${offline?`<p class="small-muted v464-sale-note">${t('ऑफलाइन · नोंदी पाहता येतील. विक्री जतन करण्यासाठी इंटरनेट आवश्यक.','Offline · view records; connect to save a sale.')}</p>`:''}
 </form></section><section id="milkSaleDailySummary" class="v464-sale-daily-summary"></section></div>`;
 milkSaleClearPreview();saleUI.initialSignature=saleSignature(saleBody());
 DairyAIRegister486.buyerPicker($('#milkSaleBuyer'),{names:()=>saleBuyerNames(saleUI.rows),say:t,busy:()=>saleUI.saving,disabled:()=>navigator.onLine===false,add:async name=>{const scope=ownerOfflineScope(),r=await post('/api/v2/milk-sales/buyers',{name});if(scope!==ownerOfflineScope())throw Error(t('खाते बदलले','Account changed'));saleUI.buyers=[r.name,...saleUI.buyers.filter(x=>x!==r.name)];return r.name;}});paintSaleBuyers();paintMilkSaleHistory();
 const form=$('#milkSaleForm');
 bindQualityInput($('#milkSaleFat'),15,()=>$('#milkSaleSnf')?.focus({preventScroll:true}));bindQualityInput($('#milkSaleSnf'),20);
 for(const id of ['milkSaleBuyer','milkSaleLitres','milkSaleFat','milkSaleSnf','milkSaleShift','milkSaleType','milkSaleDay']){
  $('#'+id).addEventListener('input',()=>{milkSaleClearPreview();$('#milkSalePrice').hidden=true;$('#milkSalePrice').textContent='';if(id==='milkSaleDay'){if(!saleUI.edit&&validCalendarDate(value(id)))saleUI.day=value(id);void loadMilkSaleHistory();void v510WarmSalePrior(ownerOfflineScope(),value(id));}else if(id==='milkSaleBuyer'){if(!saleUI.edit)saleUI.buyer=value(id);}else if(id==='milkSaleShift'){if(!saleUI.edit)saleUI.shift=value(id);paintMilkSaleHistory();}v510SaleAdvice();const cached=ownerPricing?.quote({...saleBody(),purpose:'SALE'},saleUI.edit?{chart_id:saleUI.edit.rate_chart_id??saleUI.edit.chart_id}:undefined);if(cached)void previewMilkSale();else saleUI.timer=setTimeout(()=>void previewMilkSale(),250);});
 }
 const order=['milkSaleBuyer','milkSaleType','milkSaleLitres','milkSaleFat','milkSaleSnf'];
 for(const id of order)$('#'+id).addEventListener('keydown',event=>{if(event.key!=='Enter'||event.isComposing)return;event.preventDefault();const next=order.slice(order.indexOf(id)+1).map(x=>$('#'+x)).find(el=>!el.hidden&&!el.closest('[hidden]'));if(next)next.focus();else form.requestSubmit();});
 form.onsubmit=event=>{event.preventDefault();void run(milkSaleSave);};
 window.DairyAIEntryKeys?.bind(form,{fields:()=>['#milkSaleBuyer','#milkSaleType','#milkSaleLitres','#milkSaleFat','#milkSaleSnf'].map($),validate:el=>el.id==='milkSaleBuyer'?!!el.value.trim():el.reportValidity(),save:()=>form.requestSubmit()});
 if(offline)form.querySelectorAll('input:not([type=date]):not([type=hidden]),select').forEach(el=>el.disabled=true);
 v510SaleAdvice();void warmOwnerPricing().then(()=>{if(form.isConnected)v510SaleAdvice();});if(e)void previewMilkSale();
 void v486TodayCount($('#v486SaleCount'),'sales',api);
 void v510WarmSalePrior(ownerOfflineScope(),value('milkSaleDay'));
}
function paintMilkSaleHistory(){
 const host=$('#milkSaleHistory'),summary=$('#milkSaleDailySummary');if(!host||!summary)return;
 const body=saleBody(),ready=saleUI.rowsDay===body.dispatch_date&&saleUI.status==='ready';
 if(!ready){host.textContent=saleUI.status==='error'?t('नोंदी उपलब्ध नाहीत','Records unavailable'):t('नोंदी येत आहेत…','Loading records…');summary.innerHTML=saleUI.status==='error'?btn(t('पुन्हा तपासा','Retry'),'milkSaleReload','outline'):'';return;}
 const selected=saleUI.rows.filter(r=>r.dispatch_date===body.dispatch_date&&r.shift===body.shift);
 const recent=selected.filter(r=>r.id!==saleUI.edit?.id).sort((a,b)=>b.id-a.id).slice(0,4).map(r=>({...r,name:r.buyer,rate:r.rate_per_litre,request_id:r.id}));
 host.innerHTML=flowingRegisterMarkup(recent.map(r=>({...r,canDelete:!saleUI.cached&&canModifyMilkSale(r)})),{kind:'sale',animate:saleUI.animate});
 if(saleUI.cached)host.innerHTML+=`<small class="register-read-note">${t('जतन केलेली माहिती','Cached data')}</small>`;
 void v486TodayCount($('#v486SaleCount'),'sales',api);summary.innerHTML=saleTotalsMarkup(selected)+`<small class="v482-status">${selected.filter(r=>!['APPROVED','LEGACY'].includes(r.approval_status)).length} ${t('तपासणी बाकी','pending review')}</small>`;
}
async function saleRead(path,scope){
 const snapshot=await ownerSnapshot(scope,path);
 if(scope!==ownerOfflineScope())throw Error('Account changed');
 if(navigator.onLine===false)return {data:snapshot?.value??await api(path),cached:true};
 try{return {data:await api(path,'GET',null,{fresh:true}),cached:false};}
 catch(e){if(snapshot&&ownerTemporaryReadError(e))return {data:snapshot.value,cached:true};throw e;}
}
async function loadMilkSaleHistory(){
 const host=$('#milkSaleHistory'),day=value('milkSaleDay'),scope=ownerOfflineScope(),seq=++saleUI.seq;
 if(!host||!validCalendarDate(day))return;
 if(saleUI.rowsDay!==day||saleUI.status!=='ready')saleUI.status='loading';paintMilkSaleHistory();
 const current=()=>host.isConnected&&state.page==='milkSales'&&seq===saleUI.seq&&scope===ownerOfflineScope()&&value('milkSaleDay')===day;
 try{const {data,cached}=await saleRead('/api/v2/milk-sales?'+qs({day}),scope);if(!current())return;saleUI.rows=data.rows||[];saleUI.rowsDay=day;saleUI.cached=cached;saleUI.status='ready';paintSaleBuyers();paintMilkSaleHistory();}
 catch(e){if(current()){if(saleUI.rowsDay===day&&saleUI.status==='ready')saleUI.cached=true;else saleUI.status='error';paintMilkSaleHistory();}}
}
function milkSaleConfirmDiscard(){
 if(state.page==='milkSales'&&saleUI.all&&saleUI.termDraft&& !v512SaleTermDiscard())return false;
 if(state.page!=='milkSales'||!saleUI.form||!$('#milkSaleBuyer'))return true;
 const before=JSON.parse(saleUI.initialSignature||'{}'),after=saleBody();
 const keys=saleUI.edit?Object.keys(after):['milk_type','litres','fat','snf'];
 return keys.every(k=>before[k]===after[k])||confirm(t('जतन न केलेली विक्री रद्द करायची?','Discard unsaved sale?'));
}
async function milkSaleDaily(){saleUI.landing=false;if(saleUI.saving||!milkSaleConfirmDiscard())return;if(!saleUI.all&&!saleUI.edit&&!saleUI.review&&saleUI.form&&$('#milkSaleForm'))return;await milkSalesPage();if(state.page==='milkSales'&&typeof v521EnterOwnerRoute==='function')v521EnterOwnerRoute();}
function openMilkSaleAll(){saleUI.landing=false;if(saleUI.saving||!milkSaleConfirmDiscard())return;saleUI.allDetail=null;saleUI.allPage=0;return milkSaleAll();}
function v512SaleTermDirty(){return !!saleUI.termDraft&&JSON.stringify(saleUI.termDraft.body)!==JSON.stringify(saleUI.termDraft.original);}
function v512SaleTermDiscard(){if(saleUI.saving)return false;if(v512SaleTermDirty()&&!confirm(t('जतन न केलेली विक्री दुरुस्ती सोडायची?','Discard unsaved sale correction?')))return false;saleUI.termDraft=null;return true;}
function v512SaleTermBody(row){
 return {dispatch_date:row.dispatch_date,shift:row.shift||'morning',milk_type:row.milk_type||'cow',buyer:row.buyer||'',litres:String(row.litres??''),fat:String(row.fat??''),snf:String(row.snf??'')};
}
function v512SaleTermRender(host,rows,scope,current){
 const byBuyer=saleUI.termMode!=='date',list=[...rows].sort((a,b)=>a.dispatch_date.localeCompare(b.dispatch_date)||(['morning','evening'].indexOf(a.shift)-['morning','evening'].indexOf(b.shift))||Number(a.id)-Number(b.id));
 const selected=list.find(r=>Number(r.id)===Number(saleUI.termSelected));if(!selected){saleUI.termSelected=null;saleUI.termDraft=null;}
 const rowMark=r=>r.approval_status==='APPROVED'||r.approval_status==='LEGACY'?'✓':r.approval_status==='RETURNED'?'↶':'◷';
 const shortShift=r=>r.shift==='morning'?t('सका.','AM'):r.shift==='evening'?t('संध्या.','PM'):'—';
 host.innerHTML=(saleUI.cached?'<p class="small-muted">'+t('जतन केलेली माहिती · संपादनासाठी इंटरनेट आवश्यक','Cached records · connect to edit')+'</p>':'')+saleTotalsMarkup(list)+'<div class="v532-sale-desktop-tools"><button type="button" class="btn outline" id="v532SaleRegister">'+dairyNavIcon('register-pen')+' '+t('नोंदवही','Register')+'</button><button type="button" class="btn outline" id="v532SaleEdit" '+(list.some(canModifyMilkSale)?'':'disabled')+'>'+dairyNavIcon('pencil')+' Edit</button></div>'+
 (list.length?`<table class="v512-sale-sheet ${byBuyer?'by-buyer':'by-date'}"><colgroup><col class="day"><col class="shift">${byBuyer?'':'<col class="buyer">'}<col class="quantity"><col class="quality"><col class="quality"><col class="money v532-sale-mobile-money"><col class="v532-sale-rate"><col class="v532-sale-amount"><col class="status"></colgroup><thead><tr><th>${t('दिनांक','Date')}</th><th>${t('पाळी','Shift')}</th>${byBuyer?'':'<th>'+t('खरेदीदार','Buyer')+'</th>'}<th>${t('लि.','L')}</th><th>FAT</th><th>SNF</th><th class="v532-sale-mobile-money">${v512MoneyHead()}</th><th class="v532-sale-rate">${t('₹/लि.','₹/L')}</th><th class="v532-sale-amount">${t('एकूण ₹','Total ₹')}</th><th>✓</th></tr></thead><tbody>${list.map(r=>`<tr tabindex="0" role="button" data-v512-term-row="${Number(r.id)}" aria-label="${clean(r.dispatch_date+' '+r.buyer+' '+saleApprovalLabel(r))}" class="${selected===r?'selected ':''}${v496SaleWarning(r).length?'v486-amber':''}"><td>${clean(r.dispatch_date.slice(8)+'/'+r.dispatch_date.slice(5,7))}</td><td>${shortShift(r)}<small>${saleTypeLabel(r.milk_type)}</small></td>${byBuyer?'':'<td class="buyer-name" title="'+clean(r.buyer)+'">'+clean(v510ShortName(r.buyer))+'</td>'}<td>${v511MoneyNumber(r.litres)}</td><td>${v511MoneyNumber(r.fat)}</td><td>${v511MoneyNumber(r.snf)}</td><td class="v532-sale-mobile-money">${v511MoneyPair(r.rate_per_litre,r.amount)}</td><td class="v532-sale-rate">${v532Money(r.rate_per_litre)}</td><td class="v532-sale-amount"><b>${v532Money(r.amount)}</b></td><td title="${clean(saleApprovalLabel(r))}" class="${r.term_locked?'locked':''}">${r.term_locked?'🔒':rowMark(r)}</td></tr>`).join('')}</tbody></table>`:`<p class="small-muted v500-empty">${t('या टर्ममध्ये विक्री नाही','No sales in this term')}</p>`)+
 '<div id="v512TermEditor"></div>';
 const editor=host.querySelector('#v512TermEditor');
 function showEditor(row){
  if(!row||!current())return;const writable=canModifyMilkSale(row),original=v512SaleTermBody(row);
  if(!saleUI.termDraft||saleUI.termDraft.id!==row.id)saleUI.termDraft={id:row.id,original,body:{...original}};
  const draft=saleUI.termDraft,body=draft.body;
  editor.innerHTML=`<form class="v512-term-edit"><div class="v512-term-edit-head"><b>${clean(row.dispatch_date.split('-').reverse().join('/'))} · ${saleShiftLabel(row.shift)} · ${clean(row.buyer||'—')}</b><small>${saleApprovalLabel(row)}${row.term_locked?' · '+t('टर्म अंतिम','Finalized'):''}</small></div>${writable?`<div class="v512-term-details"><label>${t('पाळी','Shift')}<select name="shift"><option value="morning" ${body.shift==='morning'?'selected':''}>${t('सकाळ','Morning')}</option><option value="evening" ${body.shift==='evening'?'selected':''}>${t('संध्याकाळ','Evening')}</option></select></label><label>${t('दूध प्रकार','Milk type')}<select name="milk_type"><option value="cow" ${body.milk_type==='cow'?'selected':''}>${t('गाय','Cow')}</option><option value="buffalo" ${body.milk_type==='buffalo'?'selected':''}>${t('म्हैस','Buffalo')}</option></select></label><label>${t('खरेदीदार','Buyer')}<input name="buyer" id="v512TermEditBuyer" readonly value="${clean(body.buyer)}"></label></div><div class="v512-term-fields">${[['litres',t('लिटर','Litres')],['fat','FAT'],['snf','SNF']].map(([k,label])=>`<label>${label}<input name="${k}" value="${clean(body[k]===''?'':v511MoneyNumber(body[k]))}" inputmode="decimal" autocomplete="off" required></label>`).join('')}</div>`:''}<div class="v512-term-quote"><span id="v512TermPrice" aria-live="polite">${v512MoneyHead()}${v511MoneyPair(row.rate_per_litre,row.amount)}</span>${writable?`<button type="button" class="btn outline small" id="v512TermDelete">${DairyAIRegister486.icon('trash')} ${t('रद्द','Cancel')}</button>`:''}</div><div class="v512-term-actions"><button type="button" class="btn outline" id="v512TermNext">${t('पुढील नोंद','Next entry')}</button>${writable?`<button type="submit" class="btn primary" id="v512TermSave" disabled>${t('जतन करा','Save')} (0)</button>`:''}</div></form>`;
  const form=editor.querySelector('form'),save=form.querySelector('#v512TermSave'),del=form.querySelector('#v512TermDelete'),out=form.querySelector('#v512TermPrice');
  form.querySelector('#v512TermNext').onclick=()=>{if(!v512SaleTermDiscard())return;const i=list.findIndex(x=>x.id===row.id);choose(list[(i+1)%list.length]);};
  if(!writable)return;
  DairyAIRegister486.buyerPicker(form.elements.buyer,{names:()=>saleBuyerNames(saleUI.allRows),say:t,busy:()=>saleUI.saving,disabled:()=>saleUI.cached,add:async name=>{const r=await post('/api/v2/milk-sales/buyers',{name});if(scope!==ownerOfflineScope())throw Error(t('खाते बदलले','Account changed'));saleUI.buyers=[r.name,...saleUI.buyers.filter(n=>n!==r.name)];return r.name;}});
  bindQualityInput(form.elements.fat,15,()=>form.elements.snf.focus());bindQualityInput(form.elements.snf,20);
  let timer,seq=0,quote=null;
  const fields=()=>{const v={...draft.body};for(const k of ['shift','milk_type','buyer','litres','fat','snf'])v[k]=form.elements[k].value.trim();for(const k of ['litres','fat','snf'])if(v[k]!==''&&Number(v[k])===Number(original[k]))v[k]=original[k];return v;};
  const valid=b=>b.buyer&&!Object.keys(v515QualityIssues({...b,purpose:'SALE'},{chart_id:row.rate_chart_id??row.chart_id})).length&&['litres','fat','snf'].every(k=>Number.isFinite(+b[k])&&+b[k]>0);
  const preview=async b=>{const key=JSON.stringify(b),n=++seq;quote=null;if(!valid(b))return null;try{const p=ownerLocalQuote({...b,purpose:'SALE'},b.milk_type===row.milk_type?{chart_id:row.rate_chart_id??row.chart_id}:undefined)||await post('/api/v2/milk-sales/preview?sale_id='+row.id,b);if(!current()||!form.isConnected||seq!==n||JSON.stringify(fields())!==key)return null;quote={key,data:p};out.innerHTML=v512MoneyHead()+v511MoneyPair(p.rate_per_litre,p.amount);return p;}catch(e){if(current()&&form.isConnected&&n===seq)out.textContent=e.message;return null;}};
  const onInput=()=>{draft.body=fields();const dirty=v512SaleTermDirty();save.textContent=t('जतन करा','Save')+' ('+(dirty?1:0)+')';save.disabled=!dirty||!valid(draft.body);clearTimeout(timer);seq++;quote=null;if(!dirty){out.innerHTML=v512MoneyHead()+v511MoneyPair(row.rate_per_litre,row.amount);return;}out.textContent='…';timer=setTimeout(()=>void preview(draft.body),180);};
  form.addEventListener('input',onInput);form.addEventListener('change',onInput);for(const [a,b] of [['litres','fat'],['fat','snf']])form.elements[a].addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();form.elements[b].focus();}});
  del.onclick=()=>{if(saleUI.saving||!confirm(t('ही विक्री आणि न जतन केलेले बदल रद्द करायचे?','Cancel this sale and discard unsaved changes?')))return;void run(async()=>{await milkSaleDeleteRow(row.id,true);});};
  form.onsubmit=e=>{e.preventDefault();void run(async()=>{if(saleUI.saving||!current()||!canModifyMilkSale(row))return;draft.body=fields();if(!v512SaleTermDirty()||!valid(draft.body))return;const b={...draft.body,quality_policy:515};saleUI.saving=true;clearTimeout(timer);const controls=[...form.elements].filter(x=>!x.disabled);controls.forEach(x=>x.disabled=true);try{const price=quote?.key===JSON.stringify(b)?quote.data:await preview(b);if(!price||!current())throw Error(t('विक्री दर तपासा','Check selling rate'));const saved=await put('/api/v2/milk-sales/'+row.id,{...b,expected_chart_id:price.chart_id,expected_version:row.version});if(!current())return;saleUI.termDraft=null;saleUI.termSelected=saved.id??row.id;if(byBuyer)saleUI.termBuyer=b.buyer;toast(t('दुरुस्ती जतन झाली','Correction saved'));saleUI.saving=false;await milkSaleAll();}finally{saleUI.saving=false;controls.forEach(x=>{if(x.isConnected)x.disabled=false;});}});};
 }
 function choose(r){if(!r||!current())return;saleUI.termSelected=r.id;host.querySelectorAll('[data-v512-term-row]').forEach(tr=>tr.classList.toggle('selected',Number(tr.dataset.v512TermRow)===Number(r.id)));showEditor(r);editor.scrollIntoView({block:'nearest'});}
 host.querySelectorAll('[data-v512-term-row]').forEach(tr=>{const open=()=>{const r=list.find(x=>Number(x.id)===Number(tr.dataset.v512TermRow));if(Number(saleUI.termSelected)===Number(r.id))return;if(v512SaleTermDiscard())choose(r);};tr.onclick=open;tr.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();open();}if(['ArrowDown','ArrowUp'].includes(e.key)){e.preventDefault();const sibling=e.key==='ArrowDown'?tr.nextElementSibling:tr.previousElementSibling;sibling?.focus();}};});
 host.querySelector("#v532SaleRegister").onclick=()=>{if(v512SaleTermDiscard()){saleUI.v532ReturnHistory=true;void run(milkSaleDaily);}};
 host.querySelector("#v532SaleEdit").onclick=()=>{if(selected&&canModifyMilkSale(selected)){showEditor(selected);editor.querySelector("input")?.focus();return;}if(v512SaleTermDiscard())choose(list.find(canModifyMilkSale));};
 if(selected)showEditor(selected);
}
async function milkSaleAll(){
 const scope=saleScope(),seq=++saleUI.seq,term=termFor(saleUI.day||dairyDay());
 milkSaleClearPreview();saleUI.review=false;saleUI.all=true;saleUI.form=false;saleUI.edit=null;saleUI.allRows=[];saleUI.cached=false;
 const start=saleUI.allStart||term.start,end=saleUI.allEnd||term.end;const byBuyer=saleUI.termMode!=='date';
 $('#view').innerHTML=`${saleRegisterTabs(true)}${v496ReturnLink()}<section class="panel v464-sale-ledger v512-sale-term"><div class="v532-sale-toolbar"><div class="v500-date-nav"><button type="button" data-v512-term-step="-1" aria-label="${t('मागील टर्म','Previous term')}">‹</button><b title="${clean(start+' — '+end)}">${clean(compactTermLabel({start,end}))}</b><button type="button" data-v512-term-step="1" aria-label="${t('पुढील टर्म','Next term')}" ${end>=dairyDay()?'disabled':''}>›</button></div><div class="tabs v512-term-tabs"><button type="button" class="tab ${byBuyer?'active':''}" data-v512-term-mode="buyer">${t('खरेदीदारानुसार','By buyer')}</button><button type="button" class="tab ${byBuyer?'':'active'}" data-v512-term-mode="date">${v524FilterIcon('term')}${t('दिनांकानुसार','By date')}</button></div><div class="v512-term-buyer" ${byBuyer?'':'hidden'}><input id="v512TermBuyer" aria-label="${t('खरेदीदार','Buyer')}" readonly placeholder="${t('खरेदीदार निवडा','Choose buyer')}" value="${clean(saleUI.termBuyer||saleUI.buyer||'')}"></div></div><details class="v512-term-filters"><summary>${t('तारीख / पाळी','Date / shift')}</summary><div class="v464-sale-filters"><label>${t('पासून','From')}<input id="saleAllStart" type="date" value="${clean(start)}"></label><label>${t('पर्यंत','To')}<input id="saleAllEnd" type="date" value="${clean(end)}"></label><label>${t('पाळी','Shift')}<select id="saleAllShift"><option value="">${t('सर्व','All')}</option>${['morning','evening','legacy'].map(sh=>`<option value="${sh}" ${saleUI.allShift===sh?'selected':''}>${saleShiftLabel(sh)}</option>`).join('')}</select></label><label ${byBuyer?'hidden':''}>${t('खरेदीदार शोधा','Search buyer')}<input id="saleAllQuery" type="search" value="${clean(saleUI.allQuery||'')}"></label></div></details><div id="saleAllRows">${loading()}</div></section>`;
 if(typeof v521EnterOwnerRoute==='function')v521EnterOwnerRoute();
 const host=$('#saleAllRows'),current=()=>scope===ownerOfflineScope()&&seq===saleUI.seq&&state.page==='milkSales'&&host.isConnected;
 const change=fn=>{if(v512SaleTermDiscard()){saleUI.termSelected=null;fn();void milkSaleAll();}};
 $$('[data-v512-term-step]').forEach(b=>b.onclick=()=>change(()=>{const next=termFor(billingNextDate(Number(b.dataset.v512TermStep)<0?start:end,Number(b.dataset.v512TermStep)));saleUI.allStart=next.start;saleUI.allEnd=next.end;}));
 $$('[data-v512-term-mode]').forEach(b=>b.onclick=()=>change(()=>{saleUI.termMode=b.dataset.v512TermMode;saleUI.allQuery='';}));
 for(const id of ['saleAllStart','saleAllEnd'])$('#'+id).onchange=()=>{const val=value(id);if(!v512SaleTermDiscard()){$('#'+id).value=id==='saleAllStart'?start:end;return;}saleUI.termSelected=null;saleUI.allStart=value('saleAllStart');saleUI.allEnd=value('saleAllEnd');void milkSaleAll();};
 const rangeOk=validCalendarDate(start)&&validCalendarDate(end)&&start<=end&&(Date.parse(end)-Date.parse(start))/86400000<=34;if(!rangeOk){host.textContent=t('योग्य तारीख निवडा (जास्तीत जास्त ३५ दिवस).','Choose a valid range of at most 35 days.');return;}
 try{const {data,cached}=await saleRead('/api/v2/milk-sales?'+qs({day:start,start,end}),scope);if(!current())return;saleUI.allRows=data.rows||[];saleUI.cached=cached;
  const warnings=await v496Warnings('sale',start,end);if(!current())return;const warningMap=new Map((warnings||[]).map(r=>[r.id,r.fields]));for(const r of saleUI.allRows)r.v496Warning=warningMap.get(r.id)||['fat','snf'].filter(f=>DairyAIRegister486.quality(f,r[f]));
  const buyer=$('#v512TermBuyer'),paint=()=>{let q=String(saleUI.allQuery||'').trim().toLowerCase(),sh=saleUI.allShift||'';const rows=saleUI.allRows.filter(r=>(byBuyer?String(r.buyer||'').trim().toLowerCase()===buyer.value.trim().toLowerCase():String(r.buyer||'').toLowerCase().includes(q))&&(!sh||(sh==='legacy'?!['morning','evening'].includes(r.shift):r.shift===sh)));v512SaleTermRender(host,rows,scope,current);};
  if(byBuyer){const names=saleBuyerNames(saleUI.allRows);if(!buyer.value||!names.includes(buyer.value))buyer.value=names[0]||'';saleUI.termBuyer=buyer.value;DairyAIRegister486.buyerPicker(buyer,{names:()=>saleBuyerNames(saleUI.allRows),say:t,busy:()=>saleUI.saving,disabled:()=>false});buyer.oninput=()=>{if(!v512SaleTermDiscard()){buyer.value=saleUI.termBuyer;buyer._v512BuyerPaint?.();return;}saleUI.termBuyer=buyer.value;saleUI.termSelected=null;paint();};}
  $('#saleAllShift').onchange=()=>{if(!v512SaleTermDiscard()){$('#saleAllShift').value=saleUI.allShift||'';return;}saleUI.allShift=value('saleAllShift');saleUI.termSelected=null;paint();};
  $('#saleAllQuery').oninput=()=>{if(!v512SaleTermDiscard()){$('#saleAllQuery').value=saleUI.allQuery||'';return;}saleUI.allQuery=value('saleAllQuery');saleUI.termSelected=null;paint();};paint();
  if(byBuyer&&navigator.onLine!==false)void api('/api/v2/milk-sales/buyers','GET',null,{fresh:true}).then(r=>{if(current()){saleUI.buyers=r.buyers||[];buyer._v512BuyerPaint?.();}}).catch(()=>{});
 }catch(e){if(current())host.textContent=e.message||String(e);}
}
async function milkSaleCheck(){
 saleUI.landing=false;
 if(saleUI.saving||!milkSaleConfirmDiscard())return;
 milkSaleClearPreview();saleUI.review=true;saleUI.all=false;saleUI.form=false;saleUI.edit=null;
 const scope=saleScope(),seq=++saleUI.seq,day=saleUI.day||dairyDay();
 $('#view').innerHTML=`${saleRegisterTabs(false)}${v496ReturnLink()}<section class="panel v482-sale-review v500-sale-review"><div class="v482-review-head"><div class="v515-dayline">${v510DateHeader('saleCheckDay',day,'ownerPageBack')}${v515ReviewShifts('saleCheckShift',saleUI.checkShift)}</div><label class="v510-sale-term"><input type="checkbox" id="v510SaleTerm" ${saleUI.reviewRange?'checked':''}> ${t('पूर्ण टर्म','Full term')}</label><select aria-label="${t('पाळी','Shift')}" id="saleCheckShift" class="v515-review-select"><option value="">${t('सर्व','All')}</option>${['morning','evening'].map(sh=>`<option value="${sh}" ${saleUI.checkShift===sh?'selected':''}>${saleShiftLabel(sh)}</option>`).join('')}</select></div><div id="saleReviewRows">${loading()}</div></section>`;
 if(typeof v521EnterOwnerRoute==='function')v521EnterOwnerRoute();
 const host=$('#saleReviewRows'),current=()=>host.isConnected&&scope===ownerOfflineScope()&&seq===saleUI.seq&&state.page==='milkSales'&&saleUI.review;
 $('#saleCheckDay').onchange=e=>{if(validCalendarDate(e.target.value)){saleUI.reviewRange=null;saleUI.day=e.target.value;void milkSaleCheck();}};
 $('#saleCheckShift').onchange=e=>{saleUI.checkShift=e.target.value;void milkSaleCheck();};
 $('#v510SaleTerm').onchange=e=>{saleUI.reviewRange=e.target.checked?termFor(day):null;void milkSaleCheck();};
 try{
  const {data,cached}=await saleRead('/api/v2/milk-sales?'+qs({day,...(saleUI.reviewRange?{start:saleUI.reviewRange.start,end:saleUI.reviewRange.end}:{})}),scope);if(!current())return;
  const rows=(data.rows||[]).filter(r=>!saleUI.checkShift||r.shift===saleUI.checkShift);
  saleUI.rows=rows;saleUI.rowsDay=day;saleUI.cached=cached;
  for(const r of rows)if(v510SaleVolume(r,rows))r.v496Warning=[...v496SaleWarning(r),'litres'];
  const pending=rows.filter(r=>!['APPROVED','LEGACY'].includes(r.approval_status));

  const eligible=pending.filter(v514SaleEligible);
  host.innerHTML=(cached?`<p class="notice">${t('जतन केलेली माहिती · मंजुरीसाठी इंटरनेट आवश्यक','Cached records · connect to approve')}</p>`:'')+
   `<div class="v510-review-count"><h3>${t('तपासणी बाकी','Pending review')} · ${pending.length}</h3>${!cached&&state.session?.role==='OWNER'&&eligible.length?'<button type="button" class="btn primary small" id="v510ApproveAll">'+t('सर्व मंजूर करा','Approve all')+' ('+eligible.length+')</button>':''}</div>${saleUI.reviewRange?'<p class="small-muted">'+clean(saleUI.reviewRange.start+' — '+saleUI.reviewRange.end)+'</p>':''}`+
   (pending.length?'<div class="v510-ledger v510-sale-check v511-sale-safe"><div class="v510-ledger-row v510-ledger-head"><span class="v511-delete-head">'+DairyAIRegister486.icon('trash')+'</span><span>'+t('खरेदीदार','Buyer')+'</span><span>लि.</span><span>FAT</span><span>SNF</span><span class="v511-money-head">'+v512MoneyHead()+'</span><span>✓</span></div>'+pending.map(r=>`<div class="v510-ledger-row ${v496SaleWarning(r).length?'v486-amber':''}"><span class="v511-recent-delete">${!cached&&navigator.onLine!==false&&r.version&&canModifyMilkSale(r)&&['PENDING','RETURNED'].includes(r.approval_status)?v486DeleteButton('sale',r.id,r.version):''}</span><button type="button" class="v510-review-person" data-action="v509RecentMilkSale" data-id="${Number(r.id)}" title="${clean(r.buyer||'—')}"><b class="v510-short">${clean(v510ShortName(r.buyer))}</b><b class="v510-full">${clean(r.buyer||'—')}</b><small>${clean(r.dispatch_date.slice(8)+'/'+r.dispatch_date.slice(5,7))} · ${saleShiftLabel(r.shift)}</small></button><span>${v511MoneyNumber(r.litres)}</span><span>${v511MoneyNumber(r.fat)}</span><span>${v511MoneyNumber(r.snf)}</span>${v511MoneyPair(r.rate_per_litre,r.amount)}${state.session?.role==='OWNER'&&!cached&&navigator.onLine!==false?`<button type="button" class="v510-approve" data-sale-review="APPROVED" data-id="${Number(r.id)}" aria-label="${t('मंजूर करा','Approve')}">✓</button>`:'<span>◷</span>'}</div>`).join('')+'</div>':`<p class="v500-empty small-muted">${t('✓ तपासणी बाकी नाही','✓ No pending sales')}</p>`);
  const bulk=$('#v510ApproveAll');if(bulk)bulk.onclick=async()=>{if(saleUI.saving||!current())return;saleUI.saving=true;host.querySelectorAll('button').forEach(b=>b.disabled=true);let sent=0;try{for(const row of eligible){if(!current())break;await post('/api/v2/milk-sales/'+row.id+'/review',{expected_version:row.version,decision:'APPROVED',note:'',quality_policy:515});sent++;}toast(sent+' '+t('नोंदी मंजूर','sales approved'));}catch(e){if(current())alertError(e);}finally{saleUI.saving=false;if(current())void milkSaleCheck();}};
  host.querySelectorAll('[data-sale-review]').forEach(button=>button.onclick=async()=>{
    if(saleUI.saving||!current())return;const row=rows.find(r=>Number(r.id)===Number(button.dataset.id));if(!row)return;
    const decision=button.dataset.saleReview;if(decision==='APPROVED'){try{v515Guard({...row,purpose:'SALE'},{chart_id:row.rate_chart_id??row.chart_id});}catch(e){alertError(e);return;}}const note=decision==='RETURNED'?window.prompt(t('दुरुस्तीचा तपशील (ऐच्छिक)','Correction note (optional)'),''):'';
    if(note===null)return;if(!confirm(decision==='APPROVED'?(v496SaleWarning(row).length?t('असामान्य नोंद आहे. तरी मंजूर करायची?','Unusual entry. Approve after checking?'):t('ही विक्री मंजूर करायची?','Approve this sale?')):t('ही विक्री दुरुस्तीसाठी परत पाठवायची?','Return this sale?')))return;
    saleUI.saving=true;host.querySelectorAll('button').forEach(b=>b.disabled=true);
    try{await post('/api/v2/milk-sales/'+row.id+'/review',{expected_version:row.version,decision,note:note.trim().slice(0,255),quality_policy:515});if(current())toast(decision==='APPROVED'?t('विक्री मंजूर झाली','Sale approved'):t('दुरुस्तीसाठी परत पाठवली','Returned for correction'));}
    catch(e){if(current())alertError(e);}
    finally{saleUI.saving=false;if(current())void milkSaleCheck();}
   });
 }catch(e){if(current())host.textContent=e.message||String(e);}
}
function saleFind(id){return (saleUI.all?saleUI.allRows:saleUI.rows).find(r=>Number(r.id)===Number(id));}
function editMilkSale(id){
 if(navigator.onLine===false||saleUI.cached||saleUI.saving||!milkSaleConfirmDiscard())return;
 const row=saleFind(id);if(!canModifyMilkSale(row))return;
 if(!row.chart_id&&!confirm(t('जुनी विक्री आहे. दरपत्रकानुसार नवीन रक्कम मोजली जाईल. पुढे जायचे?','Legacy sale: the amount will be recalculated by the selling chart. Continue?')))return;
 saleUI.editFromReview=!!saleUI.review;saleUI.edit=row;saleUI.review=false;saleUI.form=true;renderMilkSales();void loadMilkSaleHistory();
}
function milkSaleCancel(){
 if(saleUI.saving||!milkSaleConfirmDiscard())return;
 if(saleUI.editFromReview){saleUI.editFromReview=false;saleUI.edit=null;saleUI.form=false;return milkSaleCheck();}
 if(saleUI.all)return milkSaleAll();
 return milkSalesPage();
}
async function milkSaleDeleteRow(id,confirmed=false){
 if(saleUI.saving||saleUI.cached||navigator.onLine===false)return;
 const e=saleFind(id),scope=ownerOfflineScope();if(!canModifyMilkSale(e)||(!confirmed&&!['PENDING','RETURNED'].includes(e.approval_status)&&!confirm(t('ही दूध विक्री रद्द करायची?','Cancel this milk sale?'))))return;
 saleUI.saving=true;
 try{await api('/api/v2/milk-sales/'+e.id+'?expected_version='+e.version,'DELETE');if(scope!==ownerOfflineScope())return;toast(t('विक्री रद्द झाली','Sale cancelled'));saleUI.termDraft=null;saleUI.saving=false;if(saleUI.all)await milkSaleAll();else if(saleUI.review)await milkSaleCheck();else if($('#milkSaleForm'))await loadMilkSaleHistory();else await milkSalesPage();}
 finally{saleUI.saving=false;}
}
async function previewMilkSale(){
 const host=$('#milkSalePrice');if(!host||state.page!=='milkSales'||!saleUI.form)return null;
 const body=saleBody(),signature=saleSignature(body),seq=++saleUI.previewSeq,scope=ownerOfflineScope();
 if(Object.keys(v515QualityIssues({...body,purpose:'SALE'},saleUI.edit?{chart_id:saleUI.edit.rate_chart_id??saleUI.edit.chart_id}:undefined)).length)return null;
 if(!body.buyer||!(Number(body.litres)>0)||!(Number(body.fat)>0)||!(Number(body.snf)>0)||!validCalendarDate(body.dispatch_date))return null;
 const current=()=>state.page==='milkSales'&&saleUI.form&&host.isConnected&&seq===saleUI.previewSeq&&scope===ownerOfflineScope()&&signature===saleSignature(saleBody());
 try{
  const result=ownerLocalQuote({...body,purpose:'SALE'},saleUI.edit?{chart_id:saleUI.edit.rate_chart_id??saleUI.edit.chart_id}:undefined)||await post('/api/v2/milk-sales/preview'+(saleUI.edit?'?sale_id='+saleUI.edit.id:''),body);
  if(!current())return null;
  saleUI.price={...result,signature};host.hidden=false;host.innerHTML=`<span>${t('दर','Rate')} <b>${money(result.rate_per_litre)}/L</b></span><span>${t('रक्कम','Amount')} <b>${money(result.amount)}</b></span>`;return saleUI.price;
 }catch(e){if(current()){saleUI.price=null;host.hidden=false;host.textContent=e.message||String(e);}return null;}
}
async function milkSaleSave(){
 if(saleUI.saving||!saleUI.form||navigator.onLine===false)return;
 const body=saleBody(),sig=saleSignature(body),scope=ownerOfflineScope(),editing=saleUI.edit,form=$('#milkSaleForm');
 v515Guard({...body,purpose:'SALE'},editing?{chart_id:editing.rate_chart_id??editing.chart_id}:undefined);
 if(editing&&(!canModifyMilkSale(editing)||body.dispatch_date!==editing.dispatch_date))throw Error(t('मूळ तारीख बदलता येणार नाही किंवा टर्म अंतिम आहे','Keep the original date; finalized terms are locked'));
 const controls=[...form.querySelectorAll('input,select,button')].filter(el=>!el.disabled);
 saleUI.saving=true;controls.forEach(el=>el.disabled=true);
 try{
  clearTimeout(saleUI.timer);
  let price=saleUI.price?.signature===sig?saleUI.price:await previewMilkSale();
  if(!price||sig!==saleSignature(saleBody()))throw Error(t('सर्व माहिती आणि विक्री दर तपासा','Check all fields and selling rate'));
  if(!editing&&(!saleUI.request||saleUI.request.signature!==sig))saleUI.request={signature:sig,id:milkRequestId()};
  const saved=editing?await put('/api/v2/milk-sales/'+editing.id,{...body,expected_chart_id:price.chart_id,expected_version:editing.version}):await post('/api/v2/milk-sales',{...body,expected_chart_id:price.chart_id,request_id:saleUI.request.id});
  if(scope!==ownerOfflineScope())return;
  saleUI.request=null;saleUI.edit=null;saleUI.day=body.dispatch_date;saleUI.shift=body.shift;saleUI.buyer=body.buyer;saleUI.kind=body.milk_type;saleUI.animate=saved.id;
  saleUI.buyers=[body.buyer,...saleUI.buyers.filter(x=>x!==body.buyer)];toast(t('विक्री जतन झाली','Sale saved'));
  if(saleUI.editFromReview){saleUI.editFromReview=false;saleUI.saving=false;saleUI.form=false;await milkSaleCheck();return;}
  if(saleUI.all){await milkSaleAll();return;}
  if(state.page==='milkSales'){
   if(saleUI.rowsDay===body.dispatch_date&&saleUI.status==='ready'&&!saleUI.cached){saleUI.rows=[...saleUI.rows.filter(r=>r.id!==saved.id),saved];}
   else{saleUI.rows=[];saleUI.rowsDay='';saleUI.status='loading';}
   saleUI.form=true;renderMilkSales();$('#milkSaleLitres')?.focus({preventScroll:true});ownerKeepFocusedVisible();void loadMilkSaleHistory();
  }
 }catch(e){if(e.status===409){saleUI.price=null;await warmOwnerPricing(true);void previewMilkSale();}throw e;}
 finally{saleUI.saving=false;controls.forEach(el=>{if(el.isConnected)el.disabled=false;});}
}

function milkCenterSummaryMarkup(rows){return rows.map(c=>`<button class="center-summary-item" data-action="openCenterCheck" data-id="${c.id}"><strong>${clean(c.name)}</strong><span>${t('तपासणी बाकी','Pending')} <b>${c.check==null?'—':num(c.check)}</b></span></button>`).join('')||empty(t('केंद्रे उपलब्ध नाहीत','No centers configured'));}
let milkCenterSummarySeq=0;
async function refreshMilkCenterSummary(force=false){
 const details=$('.milk-centre-summary');if(!details?.open||state.page!=='milk')return;
 const scope=ownerOfflineScope(),day=state.entryDay,shift=state.entryShift,revision=ownerDataRevision,seq=++milkCenterSummarySeq;
 const path='/api/v3/owner/workflow/centers-summary?'+qs({collection_date:day,shift});
 const current=()=>seq===milkCenterSummarySeq&&details.isConnected&&scope===ownerOfflineScope()&&day===state.entryDay&&shift===state.entryShift&&revision===ownerDataRevision;
 const paint=(rows,cached)=>{if(!current())return;const host=details.querySelector('.center-summary');host.innerHTML=milkCenterSummaryMarkup(rows);host.title=cached?t('जतन केलेली माहिती','Cached data'):'';};
 details.querySelector('summary').textContent=t('केंद्रनिहाय आलेल्या नोंदी','Received from collection centers')+' · '+day+' · '+(shift==='morning'?t('सकाळ','Morning'):t('संध्याकाळ','Evening'));
 const snapshot=await ownerSnapshot(scope,path);
 if(!current())return;
 paint(snapshot?.value?.centers||state.centers,true);
 if(navigator.onLine===false)return;
 try{const summary=await api(path,'GET',null,{fresh:true});paint(summary.centers,false);}catch(e){if(!ownerTemporaryReadError(e))paint(state.centers,true);}
}
// Keep exact stored precision while removing redundant trailing zeroes.
function milkDecimal(value,quality=false){
 const raw=String(value??'');
 const n=/^\d+\.\d+$/.test(raw)?raw.replace(/0+$/,'').replace(/\.$/,''):raw;
 return /^\d+$/.test(n)?n+'.0':n;
}
// Fast one-decimal entry for ordinary readings. Paste is deliberately accepted
// for two-digit readings (10.5), while existing precise values are not rounded.
function qualityInputValue(raw,previous,inputType,max){
 const digits=raw.replace(/[०-९]/g,c=>String(c.charCodeAt(0)-0x966));
 if(inputType==='deleteContentBackward'||inputType==='deleteContentForward'||inputType==='deleteByCut')return digits;
 if(/^\d$/.test(digits))return digits+'.';
 if(/^\d{2}$/.test(digits)&&previous===digits[0])return digits[0]+'.'+digits[1];
 if(/^\d+\.\d$/.test(previous)&&digits.startsWith(previous)&&digits.length===previous.length+1&&/\d$/.test(digits)&&!String(inputType||'').includes('Paste')){const next=previous.slice(0,-1)+digits.slice(-1);if(Number(next)<=max)return next;}
 if(/^\d{1,2}(?:\.\d?)?$/.test(digits)&&Number(digits)<=max)return digits;
 return previous;
}
function bindQualityInput(input,max,onComplete){
 if(!input||input.dataset.fastQuality)return;
 input.dataset.fastQuality='1';
 input.dataset.previousValue=input.value;
 input.addEventListener('focus',()=>{input.dataset.previousValue=input.value;input.select();});
 input.addEventListener('input',e=>{
  if(e.isComposing)return;
  const prior=input.dataset.previousValue||'';
  const raw=input.value;
  if((e.inputType==='insertFromPaste'||e.inputType==='insertReplacementText')&&/^\d{1,2}\.\d$/.test(raw)&&Number(raw)<=max)input.value=raw;
  else input.value=globalThis.DairyAIMilkDecimal?globalThis.DairyAIMilkDecimal.normalize(raw,prior,max===15?'fat':'snf',e.inputType||''):qualityInputValue(raw,prior,e.inputType,max);
  input.dataset.previousValue=input.value;
  // Stay in the active field until explicit Next/Enter.
 });
}
function bindMilkQualityFields(host,selector,attribute){
 host?.querySelectorAll(selector).forEach(input=>bindQualityInput(input,input.dataset[attribute]==='fat'?15:20));
}
const milkPreviewText=(rate,amount,estimated=false)=>rate==null||amount==null?'—':
  '<strong>'+clean(money(amount))+'</strong><small>'+clean(money(rate))+'/लि.'+(estimated?' · ~':'')+'</small>';
function quickFarmer(){return state.customers.find(c=>Number(c.center_id)===Number(value('quickCenter'))&&termSearchText(c.code)===termSearchText(value('quickRoll')));}
const v510QuickHistory=new Map();
function v510HistoryPath(day,shift,center){return '/api/v3/owner/workflow/quantity-history?'+qs({collection_date:day,shift,center_id:center});}
async function v510WarmQuickHistory(scope,day,shift,center){
 const path=v510HistoryPath(day,shift,center),key=scope+'|'+path,hit=v510QuickHistory.get(key);
 if(!center||hit?.loading||hit?.revision===ownerDataRevision&&Date.now()-hit.at<60000)return;
 const revision=ownerDataRevision,current=()=>scope===ownerOfflineScope()&&revision===ownerDataRevision;
 const paint=rows=>{if(!current())return;v510QuickHistory.set(key,{rows,revision,at:Date.now()});if(v510QuickHistory.size>12)v510QuickHistory.delete(v510QuickHistory.keys().next().value);const f=quickFarmer();if(f&&state.entryDay===day&&state.entryShift===shift&&Number(value('quickCenter'))===center){quickBaseline=v510MilkBaseline(rows,f.id,day,shift,defaultMilkType(f))??quickBaseline;quickVague();}};
 v510QuickHistory.set(key,{...(hit||{}),loading:true});
 try{const snapshot=await ownerSnapshot(scope,path);if(snapshot?.value?.rows)paint(snapshot.value.rows);if(navigator.onLine!==false)paint((await api(path,'GET',null,{fresh:true})).rows||[]);}
 catch(e){/* local advice is optional; no entry is lost */}
 finally{const item=v510QuickHistory.get(key);if(item?.loading)v510QuickHistory.delete(key);}
}
let quickBaseline=null;
function quickVague(){const el=$('#quickLitres'),hint=$('#quickVague');if(!el)return;const vague=workflowVague({volume_baseline:quickBaseline},el.value);el.classList.toggle('workflow-volume-vague',vague);if(hint){hint.hidden=!vague;hint.textContent=vague?t('⚠ दूध प्रमाण तपासा','⚠ Check milk quantity'):'';}}
let quickPreviousSeq=0,quickPreviousTimer=null,quickPreviousKey='',quickPriceSeq=0,quickPriceTimer=null;
function quickPreviousText(row,day){
 const date=row.date.split('-').reverse().join('-');
 const yesterday=new Date(day+'T00:00:00Z');yesterday.setUTCDate(yesterday.getUTCDate()-1);
 const when=row.date===yesterday.toISOString().slice(0,10)?t('काल','Yesterday')+' '+date:date;
 const shift=row.shift==='morning'?t('सकाळ','Morning'):t('संध्याकाळ','Evening');
 return when+' · '+shift+' · '+milkDecimal(row.litres)+' '+t('लि.','L')+' · FAT '+milkDecimal(row.fat??'—',true)+' · SNF '+milkDecimal(row.snf??'—',true);
}
function quickPrevious(immediate=false){
 const farmer=quickFarmer(),host=$('#quickPrevious'),day=state.entryDay,shift=state.entryShift,scope=ownerOfflineScope();
 if(!host)return;
 const key=farmer?JSON.stringify([scope,farmer.id,day,shift,defaultMilkType(farmer)]):'';
 // A roll change supersedes any previous request; focus and debounce share one read.
 if(key&&key===quickPreviousKey&&!quickPreviousTimer)return;
 clearTimeout(quickPreviousTimer);quickPreviousTimer=null;
 const seq=++quickPreviousSeq;quickPreviousKey=key;quickBaseline=farmer?v510MilkBaseline(v510QuickHistory.get(scope+'|'+v510HistoryPath(day,shift,Number(farmer.center_id)))?.rows||(termUI.scope===scope?termUI.rows:[]),farmer.id,day,shift,defaultMilkType(farmer)):null;quickVague();
 host.hidden=true;host.textContent='';
 if(!key)return;
 const current=()=>seq===quickPreviousSeq&&scope===ownerOfflineScope()&&day===state.entryDay&&shift===state.entryShift&&quickFarmer()?.id===farmer.id&&host.isConnected;
 const read=async()=>{
  quickPreviousTimer=null;
  try{
   const path='/api/v3/owner/workflow/farmers/'+Number(farmer.id)+'/previous?'+qs({before:day,shift,milk_type:defaultMilkType(farmer)});
   const snapshot=await ownerSnapshot(scope,path);if(current()&&snapshot?.value){quickBaseline=snapshot.value.volume_baseline??quickBaseline;quickVague();}
   if(navigator.onLine===false)return;
   const result=await api(path,'GET',null,{fresh:true});
   if(!current())return;
   quickBaseline=result.volume_baseline??quickBaseline;quickVague();
   host.textContent=result.entry?quickPreviousText(result.entry,day):'';
   host.hidden=!result.entry;
   if(typeof document!=='undefined'&&document.activeElement?.matches('#quickMilkForm input'))ownerKeepFocusedVisible();
  }catch(e){if(current())quickPreviousKey='';}
 };
 if(immediate)void read();else quickPreviousTimer=setTimeout(read,240);
}
function quickPrice(){
 quickVague();
 const host=$('#quickPrice'),farmer=quickFarmer(),seq=++quickPriceSeq,scope=ownerOfflineScope(),day=state.entryDay;
 clearTimeout(quickPriceTimer);
 if(!host)return;
 host.hidden=true;host.textContent='';
 const quantity=value('quickLitres'),fat=value('quickFat'),snf=value('quickSnf');
 const issues=v515Mark({fat:$('#quickFat'),snf:$('#quickSnf')},{farmer_id:farmer?.id,milk_type:farmer?defaultMilkType(farmer):'cow',collection_date:day,fat,snf});
 const invalid=Object.keys(issues).filter(k=>k==='fat'?fat:snf);
 const form=$('#quickMilkForm'),save=form?.querySelector('[type=submit]');
 if(save)save.disabled=!!form.dataset.saving||!!quickDuplicateEntry&&(!quickDuplicateEntry.id||quickDuplicateEntry.stage==='SENT'||quickDuplicateEntry.local)||Object.keys(issues).length>0;
 host.classList.toggle('v515-quality-error',invalid.length>0);
 if(invalid.length){host.textContent=v515QualityMessage(Object.fromEntries(invalid.map(k=>[k,issues[k]])));host.hidden=false;return;}
 if(!farmer||!/^\d+(?:\.\d+)?$/.test(quantity)||![fat,snf].every(v=>/^\d{1,2}\.\d$/.test(v))||!(Number(quantity)>0&&Number.isFinite(Number(quantity))&&Number(fat)>0&&Number(fat)<=15&&Number(snf)>0&&Number(snf)<=20))return;
 const args={farmer_id:farmer.id,milk_type:defaultMilkType(farmer),collection_date:day,quantity,fat,snf};
 const paint=result=>{host.innerHTML='<span>'+v511MoneyLabel(result.rate_per_litre)+'/लि.</span><strong>'+v511MoneyLabel(result.amount)+' <small>'+t('अंदाज','Estimate')+'</small></strong>';host.hidden=false;};
 const cached=ownerLocalQuote(args);if(cached){paint(cached);return;}
 if(navigator.onLine===false){host.textContent=t('दर पडताळणी बाकी','Rate verification pending');host.hidden=false;return;}
 quickPriceTimer=setTimeout(async()=>{
  try{
   const result=ownerPricing?.quote(args)||await post('/api/rate-charts/preview',args);
   if(seq!==quickPriceSeq||scope!==ownerOfflineScope()||day!==state.entryDay||!host.isConnected)return;
   host.innerHTML='<span>'+v511MoneyLabel(result.rate_per_litre)+'/लि.</span><strong>'+v511MoneyLabel(result.amount)+' <small>'+t('अंदाज','Estimate')+'</small></strong>';host.hidden=false;
   if(document.activeElement?.matches('#quickMilkForm input'))ownerKeepFocusedVisible();
  }catch(e){if(seq===quickPriceSeq&&host.isConnected){host.textContent=t('दर उपलब्ध नाही','Rate unavailable');host.hidden=false;}}
 },240);
}
let quickDuplicateSeq=0,quickDuplicateTimer,quickDuplicateEntry=null;
function showQuickDuplicate(entry){
 const previous=quickDuplicateEntry;quickDuplicateEntry=entry;
 const box=$('#quickDuplicate'),form=$('#quickMilkForm');if(!box||!form)return;
 box.hidden=!entry;const fields=['quickLitres','quickFat','quickSnf'];
 if(entry){const editable=entry.id&&entry.version&&!entry.local&&entry.stage!=='SENT'&&navigator.onLine!==false;
  [entry.litres??entry.quantity_litres,entry.fat,entry.snf].forEach((v,i)=>{const el=$('#'+fields[i]);el.value=v==null?'':window.DairyAIMilkDecimal.display(v);el.disabled=!editable;});
  box.querySelector('small').textContent=editable?t('बदल करून जतन करा','Edit and save'):t('सर्व नोंदींमध्ये पहा','View in all records');
  form.querySelector('[type=submit]').disabled=!editable||form.dataset.saving==='true';
  quickPrice();return;
 }
 fields.forEach(id=>{const el=$('#'+id);el.disabled=false;if(previous)el.value='';});
 form.querySelector('[type=submit]').disabled=form.dataset.saving==='true'||!!form.querySelector('.v515-invalid');
}
function quickCheckDuplicate(now=false){
 clearTimeout(quickDuplicateTimer);const seq=++quickDuplicateSeq,farmer=quickFarmer(),scope=ownerOfflineScope();
 showQuickDuplicate(null);if(!farmer)return;
 const body={expected_farmer_id:farmer.id,collection_date:state.entryDay,shift:state.entryShift,milk_type:defaultMilkType(farmer)};
 quickDuplicateTimer=setTimeout(async()=>{
  try{const entry=await ownerExistingMilk(scope,body);
   if(seq===quickDuplicateSeq&&scope===ownerOfflineScope()&&state.page==='milk'&&quickFarmer()?.id===farmer.id)showQuickDuplicate(entry);
  }catch(e){if(seq===quickDuplicateSeq&&!ownerTemporaryReadError(e))console.warn('Milk duplicate lookup:',e.message);}
 },now?0:200);
}
function quickNextFarmer(){
 state.manualKey=null;state.quickDraft=null;clearTimeout(quickDuplicateTimer);++quickDuplicateSeq;showQuickDuplicate(null);
 for(const id of ['quickRoll','quickLitres','quickFat','quickSnf']){const item=$('#'+id);if(item){item.value='';item.dataset.previousValue='';}}
 if($('#quickName')){$('#quickName').textContent='—';$('#quickName').hidden=true;}
 quickPrevious();quickPrice();const inputRoll=$('#quickRoll');if(inputRoll){inputRoll.focus({preventScroll:true});ownerKeepFocusedVisible();}
}
// Live register: authoritative recent rows plus durable local entries.
let quickRegisterSeq=0,quickRegisterCache=null;
function registerRows(server,queue,context,customers){
 const byFarmer=new Map(customers.map(c=>[Number(c.id),c]));
 const ids=new Set((server?.rows||[]).map(r=>r.request_id));
 const pending=queue.filter(r=>r.path==='/api/v3/owner/workflow/manual'&&r.body.collection_date===context.day&&r.body.shift===context.shift&&Number(r.body.center_id)===context.center&&!ids.has(r.id)).sort((a,b)=>b.at-a.at);
 return [...pending.map(r=>({request_id:r.id,farmer_id:r.body.expected_farmer_id,milk_type:r.body.milk_type,date:r.body.collection_date,code:r.body.roll,name:byFarmer.get(Number(r.body.expected_farmer_id))?.name||r.body.roll,
  litres:r.body.quantity_litres,fat:r.body.fat,snf:r.body.snf,local:true,canDelete:!r.retry_count&&!r.sync_attempted||!!r.error&&!r.retry_exhausted,error:r.error&&!r.retry_exhausted,rate:null,amount:null})),...(server?.rows||[])].slice(0,8);
}
// Render the short register with the newest saved entry directly above the inputs.
let v510RecentRows=new Map(),v510RecentScope='';
function v510ShortName(name){const parts=String(name||'—').trim().split(/\s+/);return parts.length>2?parts[0]+' '+parts[parts.length-1]:parts.join(' ');}
function v510RowStatus(r,kind){
 if(r.local)return '<span class="v510-status" title="'+(r.error?t('नोंद तपासा','Review required'):t('फोनवर जतन · पाठवणे बाकी','Saved on device · sync pending'))+'">'+(r.error?'!':'◷')+'</span>';
 if(kind==='sale')return r.approval_status==='APPROVED'||r.approval_status==='LEGACY'?'<span class="v510-status sent" title="'+t('मंजूर','Approved')+'">✓</span>':'<span class="v510-status" title="'+t('तपासणी बाकी','Pending review')+'">◷</span>';
 const sent=r.stage==='SENT'&&!r.pending_action;
 return '<span class="v510-status '+(sent?'sent double':'')+'" title="'+(sent?t('शेतकऱ्याला संदेश नोंदवला','Farmer message recorded'):t('सर्व्हरवर जतन · तपासणी बाकी','Server saved · review pending'))+'">'+(sent?'<i>✓</i><i>✓</i>':'✓')+'</span>';
}
// Compact amounts are rounded for presentation only; exact amounts stay in the
// record, price preview dataset and detail dialog.
function v511MoneyNumber(value){return value==null||value===''||!Number.isFinite(Number(value))?'—':Number(value).toFixed(1);}
function v511MoneyLabel(value){const n=v511MoneyNumber(value);return n==='—'?n:'₹'+n;}
function v511ExactMoney(value){return value==null||value===''||!Number.isFinite(Number(value))?'—':'₹'+Number(value).toFixed(2);}
function v512MoneyHead(){return '<span class="v512-money-head"><span>₹/लि.</span><span aria-hidden="true"></span><span>'+t('एकूण ₹','Total ₹')+'</span></span>';}
function v519FeedMoney(v){return v==null||v===''||!Number.isFinite(Number(v))?'—':'₹'+Number(Number(v).toFixed(1)).toLocaleString('en-IN',{maximumFractionDigits:1});}
function v511MoneyPair(rate,amount,id=null,feed=false){
 const key=id==null?'':'="'+Number(id)+'"';
 return '<span class="v511-money"><span class="v511-rate" data-exact="'+v511ExactMoney(rate)+'" '+(id==null?'':'data-review-rate'+key)+' title="'+v511ExactMoney(rate)+(feed?' / unit':'/L')+'">'+(feed?v519FeedMoney(rate):v511MoneyLabel(rate))+'</span><span class="v511-money-divider" aria-hidden="true"></span><b class="v511-amount" data-exact="'+v511ExactMoney(amount)+'" '+(id==null?'':'data-review-amount'+key)+' title="'+v511ExactMoney(amount)+'">'+(feed?v519FeedMoney(amount):v511MoneyLabel(amount))+'</b></span>';
}
function v511PaintReviewMoney(rate,amount,quote){
 rate.textContent=v511MoneyLabel(quote.rate_per_litre);rate.dataset.exact=v511ExactMoney(quote.rate_per_litre);rate.title=rate.dataset.exact+'/L';
 amount.textContent=v511MoneyLabel(quote.amount);amount.dataset.exact=v511ExactMoney(quote.amount);amount.title=amount.dataset.exact;
}
function v511RecentDeleteMarkup(r,kind){
 if(kind==='sale')return ['PENDING','RETURNED'].includes(r.approval_status)&&r.canDelete?v486DeleteButton('sale',r.id,r.version):'';
 return v486RecentDelete(r,kind);
}
function v510MilkRecent(rows,kind,animate,all=false){
 if(!rows.length)return '';
 const scope=ownerOfflineScope();if(v510RecentScope!==scope){v510RecentRows.clear();v510RecentScope=scope;}
 const fmt=v=>clean(v511MoneyNumber(v));
 for(const r of rows)v510RecentRows.set(kind+'|'+String(r.id||r.request_id),r);
 if(v510RecentRows.size>100)v510RecentRows=new Map([...v510RecentRows].slice(-30));
 return '<div class="v510-ledger v510-recent v511-recent-safe'+(all?'':' v518-recent')+'"><div class="v510-ledger-row v510-ledger-head"><span class="v511-delete-head" aria-label="'+t('नोंद हटवा','Delete entry')+'">'+DairyAIRegister486.icon('trash')+'</span><span>'+t(kind==='milk'?'रोल · शेतकरी':'खरेदीदार',kind==='milk'?'Roll · Farmer':'Buyer')+'</span><span>लि.</span><span>FAT</span><span>SNF</span><span class="v511-money-head">'+v512MoneyHead()+'</span><span>✓</span></div>'+(all?[...rows]:rows.slice(0,4).reverse()).map((r,i,visible)=>{
  const name=[r.code,r.name||r.buyer].filter(Boolean).join(' · ');
  const quote=r.rate==null&&kind==='milk'?ownerPricing?.quote({farmer_id:r.farmer_id,milk_type:r.milk_type,collection_date:r.date,quantity:r.litres,fat:r.fat,snf:r.snf}):null;
  const rate=r.rate??quote?.rate_per_litre,amount=r.amount??quote?.amount;
  const warning=kind==='milk'?workflowVague(r,r.litres)||DairyAIRegister486.quality('fat',r.fat)||DairyAIRegister486.quality('snf',r.snf):v496SaleWarning(r).length;
  const attrs='data-action="v510Recent" data-kind="'+kind+'" data-id="'+clean(r.id||r.request_id)+'"';
  return '<div class="v510-ledger-row '+(!all?'v512-age-'+(visible.length-1-i)+' ':'')+(warning?'v486-amber':'')+(r.request_id===animate&&animate!=null?' just-saved':'')+'" '+attrs+' title="'+clean(name)+'"><span class="v511-recent-delete">'+v511RecentDeleteMarkup(r,kind)+'</span><button type="button" class="v510-person v511-person-button" '+attrs+' aria-label="'+clean(name)+'"><b class="v510-short">'+clean((r.code?r.code+' · ':'')+v510ShortName(r.name||r.buyer))+'</b><b class="v510-full">'+clean(name)+'</b>'+(r.reviewContext?'<small>'+clean(r.dispatch_date.slice(8)+'/'+r.dispatch_date.slice(5,7))+' · '+(r.shift==='morning'?'☀':'☾')+'</small>':'')+'</button><span>'+fmt(r.litres)+'</span><span>'+fmt(r.fat)+'</span><span>'+fmt(r.snf)+'</span>'+v511MoneyPair(rate,amount)+v510RowStatus(r,kind)+'</div>';
 }).join('')+'</div>';
}
function v513FeedRecent(rows,kind,animate){
 const view=rows.slice(0,kind==='feed'?2:4).reverse();if(!view.length)return '';
 return '<div class="v513-feed-recent v518-recent"><div class="v513-feed-row v513-feed-head" '+(kind==='feed'?'hidden':'')+'><span>'+DairyAIRegister486.icon('trash')+'</span><span>'+t(kind==='feed'?'रोल · शेतकरी':'पशुखाद्य',kind==='feed'?'Roll · Farmer':'Feed')+'</span><span>'+t(kind==='feed'?'खाद्य':'व्यापारी',kind==='feed'?'Feed':'Dealer')+'</span><span>'+t('प्रमाण','Qty')+'</span><span>'+t('दर ₹ │ एकूण ₹','Rate ₹ │ Total ₹')+'</span><span>'+t('स्थिती','Status')+'</span></div>'+view.map((r,i)=>{
 const action=kind==='stock'?'':r.local?(r.canDelete?'v509RecentLocal':''):(r.editable&&state.session?.role==='OWNER'?'v500QuickFeedEdit':'');
 const del=kind==='stock'?(state.session?.role==='OWNER'?'<button class="v486-delete" type="button" data-v513-stock-delete="'+Number(r.purchase_id)+'" aria-label="'+t('खरेदी रद्द','Cancel purchase')+'">'+DairyAIRegister486.icon('trash')+'</button>':''):r.local?(r.canDelete?v486RecentDelete(r,'feed'):''):(r.editable?v486DeleteButton('feed-pending',r.item_id):'');
 const paid=r.payment_mode&&r.payment_mode!=='BILL',safeDel=kind==='stock'||r.local||r.notice_state==='PENDING'&&!paid?del:r.editable&&state.session?.role==='OWNER'?'<button type="button" class="v486-delete" data-action="v513CancelRecentFeed" data-id="'+Number(r.item_id)+'" aria-label="'+t('विक्री रद्द','Cancel feed sale')+'">'+DairyAIRegister486.icon('trash')+'</button>':'';
 return '<div class="v513-feed-row v512-age-'+(view.length-1-i)+(r.request_id===animate?' just-saved':'')+'"><span>'+safeDel+'</span><button type="button" class="v513-person" '+(action?'data-action="'+action+'" data-id="'+clean(r.item_id||r.request_id)+'"':'disabled')+' title="'+clean([r.code,r.name].filter(Boolean).join(' · '))+'">'+clean([r.code,v510ShortName(r.name)].filter(Boolean).join(' · '))+'</button><span>'+clean(r.product||'—')+'</span><span>'+feedQuantity(r.quantity)+'</span>'+v511MoneyPair(r.rate,r.amount,null,true)+'<small>'+ (kind==='feed'?clean(v513PayLabel(r.payment_mode))+(r.local?' ◷':r.notice_state==='SENT'?' ✓✓':' ◷'):'✓')+'</small></div>';
 }).join('')+'</div>';
}
function flowingRegisterMarkup(rows,{kind='milk',animate=null}={}){
 if(kind==='milk'||kind==='sale')return v510MilkRecent(rows,kind,animate);
 if(['feed','stock'].includes(kind))return v513FeedRecent(rows,kind,animate);
 const fmt=(v,quality=false)=>v==null||v===''?'—':clean(milkDecimal(v,quality));
 const feed=kind==='feed'||kind==='stock';
 const names=rows.slice(0,3),compact=['feed','sale','stock'].includes(kind),hasDelete=!compact&&names.some(r=>v486RecentDelete(r,kind));
 const action=r=>compact&&kind!=='stock'?(r.local&&r.canDelete?'v509RecentLocal':kind==='feed'&&r.editable&&!r.voided&&state.session?.role==='OWNER'?'v500QuickFeedEdit':kind==='sale'&&r.canDelete?'v509RecentMilkSale':''):'';
 return names.length?`<div class="dai-register-grid ${compact?'v509-recent':''} ${kind==='sale'?'v509-recent-sale':''} ${feed?'dai-register-feed':''} ${hasDelete?'v487-recent-actions':''}" role="list">${names.map((r,i)=>`<div role="listitem" ${action(r)?'tabindex="0" data-action="'+action(r)+'" data-id="'+clean(r.item_id||r.id||r.request_id)+'"':''} data-rank="${i}" class="dai-register-row ${(kind==='milk'&&(workflowVague(r,r.litres)||DairyAIRegister486.quality('fat',r.fat)||DairyAIRegister486.quality('snf',r.snf))||kind==='feed'&&DairyAIRegister486.warning('feed',r.quantity,r.unit))?'v486-amber':''} ${i===0?'recent-first':'recent-older'} ${r.request_id===animate&&animate!=null?'just-saved':''}"><span class="register-person" title="${clean([r.code,r.name].filter(Boolean).join(' · '))}"><b>${r.code?clean(r.code)+' · ':''}${clean(r.name||'—')}</b> ${r.cancellation_requested?'<small class="v486-warning">रद्द विनंती</small>':''}${r.error?`<small class="register-error">${t('तपासा','Review')}</small>`:''}</span>${feed?`<span>${clean(r.product||'—')}</span><span>${fmt(r.quantity)}</span>`:`<span aria-label="Litres ${fmt(r.litres)}">${fmt(r.litres)}</span><span aria-label="FAT ${fmt(r.fat,true)}">${fmt(r.fat,true)}</span><span aria-label="SNF ${fmt(r.snf,true)}">${fmt(r.snf,true)}</span>`}${feed||kind==='sale'?'':`<span>${r.rate==null?'—':money(r.rate)}</span>`}<span><b>${r.amount==null?'—':money(r.amount)}</b>${feed&&!compact&&r.rate!=null?`<small>${money(r.rate)}/${clean(r.unit||'')}</small>`:''}</span>${compact?'':v486RecentDelete(r,kind)}</div>`).reverse().join('')}</div>`:'';
}
function paintQuickRegister(host,server,queue,context,cached,animate,showReadNote=true){
 const rows=registerRows(server,queue,context,state.customers).slice(0,4);
 host.innerHTML=flowingRegisterMarkup(rows.map(r=>({...r,editable:cached&&!r.local?false:r.editable,v515ServerEditable:r.editable})),{animate});
 // A genuine unavailable/cached state is still visible, never a fabricated total.
 if(showReadNote&&(!server||cached))host.innerHTML+=`<small class="register-read-note">${!server?t('संपूर्ण नोंदवही उपलब्ध नाही','Full register unavailable'):t('जतन केलेली माहिती','Cached records')}</small>`;
}
async function refreshQuickRegister({animate=null,localOnly=false}={}){
 const host=$('#quickRegister'),scope=ownerOfflineScope(),center=Number(value('quickCenter'));
 if(!host||state.page!=='milk'||!scope)return;
 v486OwnerProgress($('#v486QuickProgress'),{start:state.entryDay,end:state.entryDay,shift:state.entryShift,center_id:center||null});
 const seq=++quickRegisterSeq,revision=ownerDataRevision,context={day:state.entryDay,shift:state.entryShift,center};
 if(!center){host.innerHTML=`<p class="dai-register-empty">${t('केंद्र निवडा','Select a centre')}</p>`;return;}
 const path='/api/v3/owner/workflow/register-recent?'+qs({collection_date:context.day,shift:context.shift,center_id:center}),key=scope+'|'+path;
 void v510WarmQuickHistory(scope,context.day,context.shift,center);
 const current=()=>seq===quickRegisterSeq&&host.isConnected&&scope===ownerOfflineScope()&&state.page==='milk'&&context.day===state.entryDay&&context.shift===state.entryShift&&center===Number(value('quickCenter'));
 if(quickRegisterCache?.key!==key)host.innerHTML=`<p class="dai-register-empty">${t('नोंदी येत आहेत…','Loading register…')}</p>`;
 const store=window.DairyAIOwnerOffline,queueRead=()=>store?.queueList(scope).catch(()=>[])||Promise.resolve([]);
 const [queue,snapshot]=await Promise.all([queueRead(),ownerSnapshot(scope,path)]);
 if(!current())return;
 const existing=quickRegisterCache?.key===key?quickRegisterCache.server:(!snapshot?.dirty||navigator.onLine===false?snapshot?.value:null);
 paintQuickRegister(host,existing,queue,context,navigator.onLine===false||!ownerSnapshotFresh(snapshot,OWNER_CHECK_TTL),animate,navigator.onLine===false);
 if(document.activeElement?.matches('#quickMilkForm input'))ownerKeepFocusedVisible();
 if(navigator.onLine===false||(localOnly&&existing))return;
 try{
  const server=await api(path,'GET',null,{fresh:true});
  const latestQueue=await queueRead();if(!current()||revision!==ownerDataRevision)return;
  quickRegisterCache={key,server};paintQuickRegister(host,server,latestQueue,context,false,null);
  if(document.activeElement?.matches('#quickMilkForm input'))ownerKeepFocusedVisible();
 }catch(e){const latestQueue=await queueRead();if(current())paintQuickRegister(host,existing,latestQueue,context,true,animate);}
}
async function milkPage(){
 state.scanType='milk';
 if(state.milkLanding){
  return v514MilkLanding('purchase');
 }
 const scope=ownerOfflineScope(),token=state.token;
 const [centers,customers]=await Promise.all([ownerDisplayRead('/api/v3/centers',OWNER_MASTER_TTL).catch(e=>{if([401,403].includes(e.status))throw e;return {value:{centers:[]},cached:true};}),ownerDisplayRead('/api/customers',OWNER_MASTER_TTL).catch(e=>{if([401,403].includes(e.status))throw e;return {value:null,cached:true};})]);
 if(state.page!=='milk'||scope!==ownerOfflineScope()||token!==state.token)return;
 const masterAvailable=!!customers.value;
 state.customers=customers.value||[];state.centers=centers.value.centers||[];
 $('#view').innerHTML=`${milkTabs('milk')}
 ${!masterAvailable||!state.centers.length?'<p class="notice">शेतकरी किंवा केंद्रांची यादी उपलब्ध नाही. नोंद करण्यापूर्वी इंटरनेट जोडून यादी मिळवा.</p>':''}

 <div class="entry-workflow"><section class="panel manual-milk-panel">
 <form id="quickMilkForm" autocomplete="off" class="quick-milk-form"><div class="v515-dayline">${v510DateHeader('quickDate',state.entryDay,'milkRegisterBack')}<div class="entry-shifts v510-shifts">
 <button type="button" class="chip ${state.entryShift==='morning'?'active':''}" aria-pressed="${state.entryShift==='morning'}" data-action="entryShift" data-value="morning" aria-label="${t('सकाळ','Morning')}" title="${t('सकाळ','Morning')}">${v515ShiftIcon('morning')}</button>
 <button type="button" class="chip ${state.entryShift==='evening'?'active':''}" aria-pressed="${state.entryShift==='evening'}" data-action="entryShift" data-value="evening" aria-label="${t('संध्याकाळ','Evening')}" title="${t('संध्याकाळ','Evening')}">${v515ShiftIcon('evening')}</button></div></div>
 <div class="v514-register-centre"><label class="field"><span>${t('केंद्र','Centre')}</span><select id="quickCenter" required><option value="">${t('केंद्र निवडा','Select centre')}</option>${state.centers.map(c=>`<option value="${Number(c.id)}" ${state.centers.length===1?'selected':''}>${clean(c.name)}</option>`).join('')}</select></label></div><div class="v511-typing-context" aria-hidden="true"></div><div id="v486QuickProgress"></div><div id="quickRegister" class="dai-live-register" aria-label="${t('दूध नोंदवही','Milk register')}"></div>
 <div class="quick-identity"><label class="field"><span>${t('रोल','Roll')}</span><input aria-label="${t('शेतकरी रोल नं.','Farmer roll')}" id="quickRoll" enterkeyhint="next" data-marathi-phonetic="off" required autocomplete="off" inputmode="numeric"></label><div id="quickName" class="quick-farmer-name" aria-live="polite" hidden>—</div></div>
 <div id="quickPrevious" class="quick-previous" role="status" hidden></div><div id="quickDuplicate" class="quick-duplicate v514-duplicate" role="status" hidden><b>नोंद आधीच आहे</b><small></small></div>
 <label class="field"><span>${t('लिटर','Litres')}</span><input id="quickLitres" enterkeyhint="next" type="text" inputmode="decimal" autocomplete="off" autocorrect="off" spellcheck="false" autocapitalize="off" data-marathi-phonetic="off" required></label>
 <label class="field"><span>FAT</span><input id="quickFat" autocorrect="off" spellcheck="false" autocapitalize="off" enterkeyhint="next" type="text" inputmode="decimal" data-marathi-phonetic="off" autocomplete="off" pattern="[0-9]{1,2}[.][0-9]" required></label>
 <label class="field"><span>SNF</span><input id="quickSnf" autocorrect="off" spellcheck="false" autocapitalize="off" enterkeyhint="done" type="text" inputmode="decimal" data-marathi-phonetic="off" autocomplete="off" pattern="[0-9]{1,2}[.][0-9]" required></label>
 <div class="dai-register-action"><small id="quickVague" class="workflow-volume-hint" hidden></small><div id="quickPrice" class="quick-price" hidden></div><button type="submit" class="btn primary">${t('जतन व पुढे','Save & next')}</button></div></form></section>
 <section class="panel milk-scan-panel"><div class="panelhead"><h2>▤ ${t('फोटो स्कॅन करा','Scan and fill')}</h2>${pill(t('तपासून जतन','Review first'),'gray')}</div>
 <div class="filezone"><span class="symbol">📷</span><b>${t('फोटो घ्या किंवा अपलोड करा','Take or upload a photo')}</b>
 <input id="scanCamera" type="file" accept="image/jpeg,image/png" capture="environment" class="visually-hidden-input" aria-label="Take register photo">
 <input id="scanFile" type="file" accept="image/jpeg,image/png" class="visually-hidden-input" aria-label="Upload register photo">
 <div class="actions upload-actions">${btn('📷 '+t('फोटो काढा','Camera'),'takeScanPhoto','primary')}${btn('▣ '+t('फोटो निवडा','Upload'),'selectScanPhoto')}</div>
 <div id="scanFileSummary" class="small-muted">${t('फोटो निवडा','Choose a file')}</div><img id="scanPhotoPreview" class="scan-preview" hidden alt="Selected register photo"></div>
 <div class="actions" style="margin-top:12px">${btn('✦ '+t('Gemini ने वाचा आणि तपासा','Extract with Gemini'),'scanUpload','primary')}</div>
 <div id="scanAiStatus" class="small-muted" role="status">${t('फोटो वाचल्यावर नोंदी तपासा','Review rows after extraction')}</div>
 <p class="small-muted">${t('अस्पष्ट स्कॅन नोंदी दुरुस्त करा. पूर्ण नोंदी तपासणी पानावर जातील.','Correct unclear rows before adding quantities to Check.')}</p></section></div>
 <details class="panel milk-centre-summary"><summary>${t('केंद्रनिहाय आलेल्या नोंदी','Received from collection centers')} · ${clean(state.entryDay)} · ${state.entryShift==='morning'?t('सकाळ','Morning'):t('संध्याकाळ','Evening')}</summary><div class="actions">${btn(t('मागील फोटो स्कॅन','Previous scans'),'openScanArchive','outline')}</div>
 <div class="center-summary">${milkCenterSummaryMarkup(state.centers)}</div></details>`;
 $('.milk-centre-summary').ontoggle=()=>void refreshMilkCenterSummary();
 const scanPanel=$('.milk-scan-panel');if(scanPanel){const details=document.createElement('details');details.className='mobile-scan-details';details.innerHTML=`<summary>${t('फोटो स्कॅन करा','Scan photo')}</summary>`;scanPanel.before(details);details.append(scanPanel);if(state.scan)details.open=true;}
 const form=$('#quickMilkForm');quickPreviousKey='';++quickPreviousSeq;clearTimeout(quickPreviousTimer);quickPreviousTimer=null;
 $('#quickDate').onchange=e=>{if(!e.target.value||e.target.value>dairyDay()){e.target.value=state.entryDay;return;}state.entryDay=e.target.value;state.manualKey=null;quickCheckDuplicate(true);quickPrevious(true);quickPrice();void refreshQuickRegister();void refreshMilkCenterSummary();};
 const onfile=e=>selectScanImage(e.target.files?.[0]);$('#scanCamera').onchange=onfile;$('#scanFile').onchange=onfile;
 const identifyRoll=()=>{const center=Number(value('quickCenter'));const r=state.customers.find(c=>Number(c.center_id)===center&&String(c.code).toLowerCase()===$('#quickRoll').value.trim().toLowerCase());$('#quickName').textContent=r?.name||'—';$('#quickName').hidden=!r};
 const savedCentre=storageRead(localStorage,'milk-centre:'+ownerOfflineScope());if([...$('#quickCenter').options].some(o=>o.value===savedCentre)&&savedCentre)$('#quickCenter').value=savedCentre;
 $('#quickRoll').oninput=()=>{state.manualKey=null;identifyRoll();quickCheckDuplicate();quickPrevious();quickPrice();};
 $('#quickCenter').onchange=()=>{storageWrite(localStorage,'milk-centre:'+ownerOfflineScope(),value('quickCenter'));state.manualKey=null;identifyRoll();quickCheckDuplicate(true);quickPrevious(true);quickPrice();void refreshQuickRegister();};
 const draft=state.quickDraft;if(draft?.scope===scope){for(const [id,key] of [['quickRoll','roll'],['quickCenter','center'],['quickLitres','litres'],['quickFat','fat'],['quickSnf','snf']])if(draft[key]!=null)$('#'+id).value=draft[key];identifyRoll();quickCheckDuplicate();quickPrevious();quickPrice();}else quickDuplicateEntry=null;
 bindQualityInput($('#quickFat'),15,()=>$('#quickSnf')?.focus({preventScroll:true}));bindQualityInput($('#quickSnf'),20);
 for(const id of ['quickLitres','quickFat','quickSnf'])$('#'+id).addEventListener('input',quickPrice);
 $('#quickLitres').addEventListener('focus',()=>{quickPrevious(true);ownerKeepFocusedVisible();});
 const nextField={quickRoll:'quickLitres',quickLitres:'quickFat',quickFat:'quickSnf'};
 form.addEventListener('keydown',e=>{
  const target=e.target;if(e.key!=='Enter'||e.isComposing||e.shiftKey||!nextField[target.id])return;
  e.preventDefault();
  if(target.id==='quickRoll'&&!value('quickCenter')){$('#quickCenter').focus();return;}
  if(target.id==='quickRoll'&&$('#quickName').textContent==='—'){target.focus();return;}
  if(!target.reportValidity()||(target.id==='quickFat'&&target.value&&!(/^\d{1,2}\.\d$/.test(target.value)&&Number(target.value)>0&&Number(target.value)<=15)))return;
  $('#'+nextField[target.id])?.focus({preventScroll:true});ownerKeepFocusedVisible();
 });
 window.DairyAIEntryKeys?.bind(form,{fields:()=>['#quickRoll',...(!value('quickCenter')||document.activeElement?._v513Select?.id==='quickCenter'?['#quickCenter']:[]),'#quickLitres','#quickFat','#quickSnf'].map($),validate:el=>el.id==='quickRoll'?(!value('quickCenter')||$('#quickName').textContent!=='—'):el.id==='quickCenter'?$('#quickName').textContent!=='—':el.reportValidity(),save:()=>form.requestSubmit()});
 quickPrice();void warmOwnerPricing().then(()=>{if(form.isConnected)quickPrice();});$('#quickRoll').focus({preventScroll:true});void refreshPendingCount();void refreshQuickRegister();
 form.querySelector('[type=submit]').addEventListener('pointerdown',e=>{if(document.activeElement?.matches('#quickMilkForm input')&&e.pointerType!=='mouse')e.preventDefault();});
 $('#quickMilkForm').onsubmit=async e=>{e.preventDefault();const button=e.currentTarget.querySelector('[type=submit]');if(button.disabled||e.currentTarget.dataset.saving==='true')return;const form=e.currentTarget;form.dataset.saving='true';button.disabled=true;try{await run(saveQuickMilk)}finally{delete form.dataset.saving;quickPrice()}};
 if(state.scan)renderScanReview();
}
async function saveQuickMilk(){
 ['quickLitres','quickFat','quickSnf'].forEach(id=>window.DairyAIMilkDecimal?.finalize($('#'+id)));
 const roll=value('quickRoll').trim(),quantity=value('quickLitres');if(!roll||!(Number(quantity)>0&&Number.isFinite(Number(quantity))))throw Error('रोल नंबर आणि लिटर भरा');
 for(const [id,max] of [['quickFat',15],['quickSnf',20]]){const v=value(id);if(!/^\d{1,2}\.\d$/.test(v)||Number(v)<=0||Number(v)>max)throw Error('FAT / SNF तपासा');}
 const center_id=Number(value('quickCenter'));if(!center_id)throw Error(t('प्रथम संकलन केंद्र निवडा','Select collection centre first'));
 const farmer=quickFarmer();v515Guard({milk_type:farmer?defaultMilkType(farmer):'cow',collection_date:state.entryDay,fat:value('quickFat'),snf:value('quickSnf')});
 if(quickDuplicateEntry){
  const existing=quickDuplicateEntry;if(!existing.id||existing.stage==='SENT'||existing.local||navigator.onLine===false)throw Error(t('सर्व नोंदींमध्ये तपासा','Review in all records'));
  if(Number(existing.litres??existing.quantity_litres)!==Number(quantity)||Number(existing.fat)!==Number(value('quickFat'))||Number(existing.snf)!==Number(value('quickSnf')))await put('/api/v3/owner/term-ledger/milk/'+existing.id,{expected_version:existing.version,litres:quantity,fat:value('quickFat'),snf:value('quickSnf'),reason:'Register correction',stage_for_review:true,preserve_pending:true,quality_policy:515});
  quickNextFarmer();void refreshQuickRegister();return;
 }
 const key=state.manualKey||(state.manualKey=milkRequestId());
 const scope=ownerOfflineScope(),form=$('#quickMilkForm');
 const body={submission_mode:'REVIEW',roll,center_id,quantity_litres:quantity,input_precision:1,collection_date:state.entryDay,shift:state.entryShift,client_request_id:key,
  fat:value('quickFat')||null,snf:value('quickSnf')||null};
 let saved;try{saved=await ownerDurablePost('/api/v3/owner/workflow/manual',body);}catch(e){if(e.duplicate&&form?.isConnected&&state.manualKey===key){showQuickDuplicate(e.duplicate);return;}throw e;}
 if(scope!==ownerOfflineScope())return;
 if(saved.error){toast(saved.error,true);return;}
 if(state.manualKey===key)state.manualKey=null;
 if(!form?.isConnected||$('#quickMilkForm')!==form){if(state.quickDraft?.scope===scope&&state.quickDraft.roll===roll&&state.quickDraft.litres===quantity)state.quickDraft=null;return;}
 // Local queue acknowledgement is deliberately distinct from server confirmation.
 const unchanged=body.collection_date===state.entryDay&&body.shift===state.entryShift&&Number(value('quickCenter'))===center_id&&value('quickRoll').trim()===roll&&value('quickLitres')===quantity&&value('quickFat')===body.fat&&value('quickSnf')===body.snf;
 if(unchanged)quickNextFarmer();
 void refreshQuickRegister({animate:key,localOnly:true});
 // The server-acknowledged count is updated in-place. Don't reset the form or
 // re-fetch the dashboard for a second time after the save.
}
function quickMilkDialog(){showModal(t('नवीन दूध नोंद','New milk entry'),`<p class="small-muted">${clean(state.entryDay)} · ${state.entryShift==='morning'?'सकाळ':'संध्याकाळ'}</p>
 ${select('qmdCenter',t('संकलन केंद्र','Collection centre'),[['',t('केंद्र निवडा','Select centre')],...state.centers.map(c=>[c.id,c.name])],state.centers.length===1?state.centers[0].id:'')}
 ${input('qmdRoll',t('रोल क्रमांक','Farmer roll'),'','','required autofocus')}
 ${input('qmdLitres',t('दूध (लिटर)','Litres'),'','number','min="0.001" step="0.001" required')}
 ${input('qmdFat','FAT %','','number','min="0.001" max="15" step="0.001"')}
 ${input('qmdSnf','SNF %','','number','min="0.001" max="20" step="0.001"')}`,
 btn(t('जतन करा','Save'),'quickDialogSave','primary'));$('#qmdRoll')?.focus()}
async function quickDialogSave(){const roll=value('qmdRoll').trim(),quantity=value('qmdLitres');if(!roll||Number(quantity)<=0)throw Error('रोल आणि लिटर भरा');
 const center_id=Number(value('qmdCenter'));if(!center_id)throw Error(t('संकलन केंद्र निवडा','Select collection centre'));
 const saved=await ownerDurablePost('/api/v3/owner/workflow/manual',{submission_mode:'REVIEW',roll,center_id,quantity_litres:quantity,input_precision:1,collection_date:state.entryDay,
 shift:state.entryShift,client_request_id:milkRequestId(),fat:value('qmdFat')||null,
 snf:value('qmdSnf')||null});closeModal();if(saved.error)toast(saved.error,true)}

// One keyboard-first quality workspace (CHECK -> READY -> SENT/Home).
const rowCells=['litres','fat','snf','confirm'];
async function centersPage(){
 const manage=['OWNER','MANAGER'].includes(state.session?.role),scope=ownerOfflineScope();
 const list=await api(manage?'/api/v3/owner/centres-directory':'/api/v3/centers');
 if(state.page!=='centers'||scope!==ownerOfflineScope())return;
 state.centreDirectory=list.centers||[];
 $('#view').innerHTML=`<section class="panel centre-directory"><div class="centre-directory-head"><h2>${t('संकलन केंद्रे','Collection centres')}</h2>${manage?btn(t('＋ नवीन केंद्र','New centre'),'ownerNewCenter','primary'):''}</div>
 <div class="centre-directory-list">${state.centreDirectory.map(c=>`<button type="button" class="centre-directory-row" ${manage?`data-action="ownerCentreDetail" data-id="${Number(c.id)}"`:'disabled'}><span><b>${clean(c.name)}</b><small>${clean(c.code)}${manage?` · ${num(c.farmer_count)} ${t('शेतकरी','farmers')} · ${num(c.collector_count)} ${t('संकलक','collectors')}`:''}</small></span>${manage?'<span aria-hidden="true">›</span>':''}</button>`).join('')||empty(t('अजून संकलन केंद्र नाही','No collection centres'))}</div></section>`;
}
function ownerCentreDetail(el){
 const c=state.centreDirectory?.find(row=>row.id===Number(el.dataset.id));if(!c)return;
 state.selectedCentre=c.id;
 showModal(clean(c.name),`<div class="centre-detail"><div class="centre-detail-heading"><span>${clean(c.code)}</span>${btn(t('संपादन','Edit'),'ownerCentreEdit','outline')}</div>
 <button type="button" class="centre-directory-row" data-action="ownerCentreFarmers"><b>${t('शेतकरी','Farmers')}</b><span>${num(c.farmer_count)} ›</span></button>
 <button type="button" class="centre-directory-row" data-action="ownerCentreCollectors"><b>${t('संकलक','Collectors')}</b><span>${num(c.collector_count)} ›</span></button></div>`);
}
function ownerCentreFarmers(){const id=state.selectedCentre;if(!id)return;farmerRegister.center=String(id);farmerRegister.q='';closeModal();return go('customers')}
async function ownerCentreCollectors(){
 const id=state.selectedCentre,scope=ownerOfflineScope(),c=state.centreDirectory?.find(row=>row.id===id);if(!c)return;
 const data=await api('/api/v3/owner/collectors');
 if(state.page!=='centers'||scope!==ownerOfflineScope()||id!==state.selectedCentre||!$('#dialog').open)return;
 const rows=(data.collectors||[]).filter(row=>Number(row.center_id)===id);
 showModal(`${clean(c.name)} · ${t('संकलक','Collectors')}`,`<div class="centre-detail">${rows.map(row=>`<div class="centre-collector-row"><b>${clean(row.name)}</b>${btn(t('WhatsApp लिंक','WhatsApp link'),'ownerInviteCollector','primary small dai-whatsapp',`data-id="${Number(row.user_id)}"`)}</div>`).join('')||empty(t('संकलक नेमलेला नाही','No assigned collector'))}</div>`,btn(t('मागे','Back'),'ownerCentreBack','outline'));
}
function ownerCentreBack(){ownerCentreDetail({dataset:{id:state.selectedCentre}})}
function ownerCentreEdit(){
 const c=state.centreDirectory?.find(row=>row.id===state.selectedCentre);if(!c)return;
 showModal(t('केंद्र संपादन','Edit centre'),`<div class="formgrid">${input('ownerCenterName',t('केंद्राचे नाव','Centre name'),c.name,'text','maxlength="120" required autocomplete="off" data-marathi-suggestions="off"')}</div>`,btn(t('जतन करा','Save'),'ownerCentreUpdate','primary'));
}
async function ownerCentreUpdate(){
 const id=state.selectedCentre,name=value('ownerCenterName').trim(),code=state.centreDirectory?.find(c=>c.id===id)?.code;
 if(!id||!code||name.length<2)throw Error(t('केंद्राचे नाव भरा','Enter centre name'));
 await put(`/api/v3/centers/${id}`,{code,name});closeModal();toast(t('केंद्र जतन झाले','Centre saved'));await go('centers');
}

function ownerNewCenter(){
 showModal(t('नवीन दूध संकलन केंद्र','New collection center'),
  `<div class="formgrid">${input('ownerCenterName',t('केंद्राचे नाव','Center name'),'','text','maxlength="120" required autocomplete="off" data-marathi-suggestions="off"')}</div>`,
  btn(t('केंद्र तयार करा','Create center'),'ownerSaveCenter','primary'));
}
async function ownerSaveCenter(){
 const name=value('ownerCenterName').trim();
 if(name.length<2)throw Error(t('केंद्राचे नाव भरा','Enter center name'));
 await post('/api/v3/centers',{name});closeModal();toast(t('केंद्र तयार झाले','Center created'));await go('centers');
}
async function ownerCollectorDialog(){
 const [centers,staff]=await Promise.all([api('/api/v3/centers'),api('/api/v3/owner/collectors')]);
 if(!centers.centers?.length)throw Error(t('आधी संकलन केंद्र तयार करा','Create a center first'));
 const existing=(staff.collectors||[]).map(c=>[c.user_id,`${c.name} · ${c.phone||'ई-मेल'} (${c.center_name||'केंद्र नाही'})`]);
 showModal(t('संकलक नेमणूक','Collector assignment'),
 `<div class="formgrid collector-assign-form">${select('ownerExistingCollector',t('विद्यमान संकलक (पर्यायी)','Existing collector (optional)'),[['',t('नवीन संकलक','Create new collector')],...existing],'')}${input('ownerCollectorName',t('नाव','Full name'),'','text','autocomplete="off" data-marathi-suggestions="off"')}${input('ownerCollectorPhone',t('मोबाईल (१० अंक)','Phone (10 digits)'),'','tel','maxlength="10" inputmode="numeric"')}${select('ownerCollectorCenter',t('नेमायचे केंद्र','Assign to center'),centers.centers.map(c=>[c.id,`${c.code} · ${c.name}`]),centers.centers[0].id)}</div>`,
 btn(t('संकलक नेमा','Assign collector'),'ownerSaveCollector','primary'));
 const existingSelect=$('#ownerExistingCollector');
 const update=()=>{for(const id of ['ownerCollectorName','ownerCollectorPhone'])$('#'+id).closest('.field').hidden=!!existingSelect.value;};
 existingSelect.onchange=update;update();
}
async function ownerSaveCollector(){
 const center_id=Number(value('ownerCollectorCenter')), existing_id=Number(value('ownerExistingCollector'));
 let inviteUserId=existing_id;
 if(existing_id){await put(`/api/v3/centers/${center_id}/collector`,{user_id:existing_id});}
 else{
  const name=value('ownerCollectorName').trim(),phone=value('ownerCollectorPhone').trim();
  if(name.length<2||!/^[6-9]\d{9}$/.test(phone))throw Error(t('नाव आणि वैध १० अंकी फोन आवश्यक','Enter a name and valid 10-digit phone'));
  const created=await post('/api/v3/owner/collectors',{name,phone,center_id});
  inviteUserId=Number(created.user_id)||null;
 }
 closeModal();toast(t('संकलक नेमला. WhatsApp निमंत्रण तयार करा.','Collector assigned. Send the private WhatsApp invitation.'));
 await go('centers');
 if(inviteUserId)await ownerInviteCollectorById(inviteUserId);
}
async function v496Warnings(kind,start,end){
 try{return (await api('/api/v3/owner/term-ledger/warnings?'+qs({kind,start,end}),'GET',null,{fresh:navigator.onLine!==false})).rows||[];}
 catch{return null;}
}
function v496WarningNotice(rows){
 return rows===null?'<small class="small-muted">'+t('असामान्य नोंदींची तपासणी उपलब्ध नाही','Unusual-entry check unavailable')+'</small>':rows.length?'<div class="v496-warning-notice">⚠ '+rows.length+' '+t('असामान्य नोंदी · तपासा','unusual entries · review')+'</div>':'';
}

function v510MilkBaseline(rows,farmer,day,shift,type){
 const before=new Date(day+'T00:00:00Z');if(!Number.isFinite(before.getTime()))return null;before.setUTCDate(before.getUTCDate()-3);
 const start=before.toISOString().slice(0,10);
 const valid=rows.filter(r=>Number(r.farmer_id)===Number(farmer)&&(r.date||r.collection_date)>=start&&(r.date||r.collection_date)<day&&r.shift===shift&&r.milk_type===type&&r.state!=='CANCELLED'&&Number(r.litres??r.quantity_litres)>0);
 return valid.length?valid.reduce((x,r)=>x+Number(r.litres??r.quantity_litres),0)/valid.length:null;
}
function workflowVague(r, quantity){
 const baseline=Number(r?.volume_baseline),actual=Number(quantity);
 return Number.isFinite(actual)&&actual>0?(r?.volume_baseline!=null&&Number.isFinite(baseline)&&Math.abs(actual-baseline)>=10?{baseline,difference:Math.abs(actual-baseline)}:actual>200?{large:true}:null):null;
}
function workflowVolumeBlur(input){
 const row=input.closest('[data-workflow-row]'),record=state.workflowRows.find(x=>x.id===Number(row?.dataset.workflowRow));
 if(!record)return;const problem=workflowVague(record,input.value);
 input.classList.toggle('workflow-volume-vague',!!problem);
 row?.classList.toggle('workflow-row-vague',!!problem);
 const hint=row?.querySelector('.workflow-volume-hint');if(hint){hint.hidden=!problem;hint.textContent=problem?(problem.large?t('⚠ मोठे दूध प्रमाण · तपासा; जतन करता येईल.','Large milk quantity · review; saving is allowed.'):`⚠ मागील ३ दिवसांची सरासरी ${problem.baseline.toFixed(2)} लि.; फरक ${problem.difference.toFixed(2)} लि. — तपासा; जतन करता येईल.`):'';}
}
function workflowCellInput(r,col){const val=milkDecimal(r[col]??'',col!=='litres');const label=col==='litres'?'लिटर':col==='fat'?'FAT':'SNF';
 return `<input class="${col==='litres'&&workflowVague(r,val)?'workflow-volume-vague':''}" data-cell="${col}" data-row="${r.id}" type="${col==='litres'?'number':'text'}" inputmode="decimal" data-marathi-phonetic="off" step="${col==='litres'?'0.001':'0.1'}" min="0.001" ${col==='litres'?'':`max="${col==='fat'?15:20}"`} value="${clean(val)}" ${r.pending_action==='DELETE'?'readonly':''} aria-label="${clean(r.code)} ${label}">`}
function workflowRowsMarkup(rows,stage){return rows.map(r=>`<tr class="${workflowVague(r,r.litres)?'workflow-row-vague':''} ${DairyAIRegister486.quality('fat',r.fat)||DairyAIRegister486.quality('snf',r.snf)?'v486-amber':''}" data-workflow-row="${r.id}" data-farmer="${r.farmer_id}">
 <td class="v511-review-actions">${v486MilkPending(r)?v486DeleteButton('milk',r.id,r.version):''}</td>
 <td class="namecell"><div class="v511-person-line"><b class="v510-roll">${clean(r.code)} · </b><button type="button" class="review-person" data-action="reviewDetails" data-id="${r.id}" aria-label="${t('तपशील','Details')}: ${clean(r.name)}" title="${clean(r.name)}"><span class="v510-short">${clean(v510ShortName(r.name))}</span><span class="v510-full">${clean(r.name)}</span></button></div>${r.pending_action?`<small class="v472-review-action">${r.pending_action==='DELETE'?t('नोंद रद्द','Cancel entry'):t('दुरुस्ती','Correction')}</small><button type="button" data-action="discardMilkReview" data-id="${r.id}" class="btn outline small">${t('बदल मागे','Undo')}</button>`:''}<small class="review-context-row">${clean(r.center_name||centerLabel(r.center_id))} · ${clean(r.date)} · ${r.shift==='morning'?'सकाळ':'संध्याकाळ'}</small></td>
 <td data-review-label="${t('लिटर','Litres')}">${workflowCellInput(r,'litres')}<small class="workflow-volume-hint" ${workflowVague(r,r.litres)?'':'hidden'}>${workflowVague(r,r.litres)?(workflowVague(r,r.litres).large?t('⚠ मोठे दूध प्रमाण','⚠ Large milk quantity'):`⚠ सरासरी ${Number(r.volume_baseline).toFixed(2)} L; फरक ${workflowVague(r,r.litres).difference.toFixed(2)} L`):''}</small></td><td data-review-label="FAT">${workflowCellInput(r,'fat')}</td><td data-review-label="SNF">${workflowCellInput(r,'snf')}</td>
 <td class="numeric milk-money-cell v511-money-cell" data-review-label="${t('दर / लि. आणि एकूण','Rate / L and total')}" title="${clean(r.price_error||'')}">${v511MoneyPair(r.rate,r.amount,r.id)}</td>
 <td class="v511-send-cell"><button data-cell="confirm" data-row="${r.id}" data-action="prepareRow" class="btn ${stage==='CHECK'?'primary':'outline'} small" aria-label="${t('पुष्टी व पाठवा','Confirm and send')}"> ${DairyAIRegister486.icon('send')}</button></td></tr>`).join('')}
// Focused recent history: one indexed 10-day SQL read for both views.
// 3-day history in the grid was already fetched in bulk, so focusing costs 0 SQL.
const recentOwnerCache=new Map();
function recentKey(id){return `${state.token?.slice(-8)||''}:${state.entryDay}:${id}`;}
async function ownerTenDay(id){
 const key=recentKey(id),cached=recentOwnerCache.get(key),now=Date.now();
 if(cached&&now-cached.at<3000)return cached.data;
 const data=await api(`/api/v3/owner/workflow/farmers/${Number(id)}/recent?on=${encodeURIComponent(state.entryDay)}`);
 recentOwnerCache.set(key,{data,at:Date.now()});
 if(recentOwnerCache.size>40)recentOwnerCache.delete(recentOwnerCache.keys().next().value);
 return data;
}
function patchRecentAfterCommit(row){
 // Apply only DB-acknowledged values. Never generate a client-only payable.
 for(const [key,item] of recentOwnerCache){
  if(!item.data.last_ten_days.some(x=>x.id===row.id)){recentOwnerCache.delete(key);continue}
  const original=item.data.last_ten_days.find(x=>x.id===row.id);
  const updated={...original,date:row.date,litres:row.litres,fat:row.fat,snf:row.snf,
                 rate:row.rate,amount:row.amount,version:row.version};
  item.data.last_ten_days=item.data.last_ten_days.map(x=>x.id===row.id?updated:x);
  item.data.last_three_days=item.data.last_three_days.map(x=>x.id===row.id?updated:x);
  item.at=Date.now();
 }
}
async function showOwnerTenDay(id){
 const box=$('#lastThree');if(!box)return;
 box.querySelector('#tenDayList')?.remove();
 box.insertAdjacentHTML('beforeend',`<p class="small-muted" id="recentLoading">${t('मागील १० दिवस वाचत आहे…','Loading 10 days…')}</p>`);
 try{
  const data=await ownerTenDay(id);if(state.workflowFocusedFarmer!==Number(id))return;
  box.querySelector('#recentLoading')?.remove();
  const html=`<div id="tenDayList"><h4>${t('मागील १० दिवस','Last 10 days')}</h4>
  ${(data.last_ten_days||[]).map(r=>`<div class="history-entry"><span>${clean(r.date)} · ${r.shift==='morning'?'सकाळ':'संध्याकाळ'}</span>
   <b>${milkDecimal(r.litres)} L</b><span>FAT ${r.fat===null?'—':milkDecimal(r.fat??'—',true)} · SNF ${r.snf===null?'—':milkDecimal(r.snf??'—',true)}</span>
   <span>${r.amount===null?t('मोजणी बाकी','Not priced'):money(r.amount)}</span></div>`).join('')||t('नोंदी नाहीत','No records')}</div>`;
  box.insertAdjacentHTML('beforeend',html);
 }catch(e){box.querySelector('#recentLoading')?.remove();toast(e.message,true)}
}
function updateLastThree(id){const box=$('#lastThree');if(!box)return;
 state.workflowFocusedFarmer=Number(id);
 const farmer=state.workflowRows.find(x=>x.farmer_id===Number(id));
 const rows=state.workflowHistory[String(id)]||[];
 box.innerHTML=`<div class="history-name"><b>${clean(farmer?.code||'')} · ${clean(farmer?.name||'')}</b><span class="small-muted">${t('मागील ३ दिवस','Last 3 days')}</span></div>
 ${rows.length?rows.slice(0,6).map(r=>`<div class="history-entry"><span>${clean(r.date.slice(5))} · ${r.shift==='morning'?'सकाळ':'संध्याकाळ'}</span><b>${milkDecimal(r.litres)} L</b>
 <span>FAT ${r.fat===null?'—':milkDecimal(r.fat??'—',true)} · SNF ${r.snf===null?'—':milkDecimal(r.snf??'—',true)}</span></div>`).join(''):
 `<p class="small-muted">${t('मागील नोंदी उपलब्ध नाहीत','No previous entries')}</p>`}
 <button type="button" class="btn outline small" data-action="ownerTenDays" data-id="${Number(id)}">${t('मागील १० दिवस पाहा','View last 10 days')}</button>`;}
async function v514CombinedReview(){
 state.v514Combined=true;state.workflowStage='CHECK';state.reviewTerm=null;state.reviewFilter=null;state.workflowSearch='';return go('check',{keepCombined:true});
}
let v514SalePendingRows=[];
async function v514ReadPendingSales(){
 const rows=[];let cursor=null;do{const data=await api('/api/v2/milk-sales/pending?'+qs({cursor}),'GET',null,{fresh:true});rows.push(...data.rows);cursor=data.next_cursor;}while(cursor);return rows;
}
function v514SaleEligible(r){return !v496SaleWarning(r).includes('litres')&&!Object.keys(v515QualityIssues({...r,purpose:'SALE'},{chart_id:r.rate_chart_id??r.chart_id})).length&&!(r.volume_baseline!=null&&Math.abs(Number(r.litres)-Number(r.volume_baseline))>=Math.max(10,Number(r.volume_baseline)*.5))&&!v510SaleVolume(r,v514SalePendingRows)&&['litres','fat','snf'].every(k=>Number(r[k])>0)&&r.amount!=null;}
async function v514PaintCombinedSales(){
 const host=$('#v514CombinedSales'),scope=ownerOfflineScope(),seq=state.workflowSeq;if(!host)return;
 try{const items=await v514ReadPendingSales();if(!host.isConnected||scope!==ownerOfflineScope()||seq!==state.workflowSeq)return;
 v514SalePendingRows=items;
 host.innerHTML='<h3>'+t('दूध विक्री · मंजुरी बाकी','Milk sales · approvals pending')+' '+items.length+'</h3>'+(items.length?v510MilkRecent(items.map(r=>({...r,name:r.buyer,rate:r.rate_per_litre,request_id:r.id,canDelete:false,reviewContext:true})), 'sale',null,true):'<p class="small-muted">'+t('मंजुरी बाकी नाही','No pending approvals')+'</p>')+(items.length?'<button class="btn outline small" data-action="v514SaleReviewEdit">'+t('विक्री तपासा / दुरुस्त करा','Review / edit sales')+'</button>':'');
 host.querySelectorAll('[data-action=v510Recent]').forEach(el=>{el.removeAttribute('data-action');el.removeAttribute('tabindex');if(el.tagName==='BUTTON')el.disabled=true;});
 const button=$('[data-action=workflowSendEligible]');if(button){button.hidden=!(items.length||state.pendingReviewCount);button.innerHTML=DairyAIRegister486.icon('send')+' '+t('पूर्ण नोंदी मंजूर व पाठवा','Approve ready rows & send messages');}
 }catch(e){if(host.isConnected)host.textContent=e.message;}
}
async function v514SaleReviewEdit(){
 const day=v514SalePendingRows[0]?.dispatch_date||dairyDay();await go('milkSales',{entry:true,keepCombined:true});if(state.page==='milkSales'){saleUI.day=day;saleUI.reviewRange=null;await milkSaleCheck();}
}
async function openPendingCheck(){
 state.v514Combined=false;
 if(!ledgerConfirmDiscard())return;
 state.workflowStage='CHECK';state.workflowCenter='';state.workflowSearch='';state.reviewTerm=null;state.reviewFilter=null;
 return go('check');
}
function pendingPath(cursor){
 const range={...state.reviewTerm},filter=state.reviewFilter||{};
 if(filter.day){range.start=filter.day;range.end=filter.day;}
 return '/api/v3/owner/workflow/pending-entries?'+qs({...range,shift:filter.shift||undefined,cursor,limit:80});
}
function v510ReviewFilter(next){
 if(state.reviewBusy)return;
 if($('#checkRows .review-dirty')&&!confirm(t('जतन न केलेले बदल सोडायचे?','Discard unsaved review changes?')))return;
 if(next.day&&state.reviewTerm&&(next.day<state.reviewTerm.start||next.day>state.reviewTerm.end)){toast(t('टर्ममधील दिनांक निवडा','Choose a date within this term'),true);return;}
 state.reviewFilter=next;$('#view').innerHTML=milkTabs('check')+loading();void run(()=>checkPage(true));
}
function reviewContextText(r){return [r.center_name||centerLabel(r.center_id),r.date,r.shift==='morning'?t('सकाळ','Morning'):t('संध्याकाळ','Evening')].join(' · ');}
function updateReviewContext(){
 const host=$('#reviewContext'),register=$('.review-register');if(!host||!register)return;
 const rows=state.workflowRows||[],common=rows.length>0&&rows.every(r=>r.center_id===rows[0].center_id&&r.date===rows[0].date&&r.shift===rows[0].shift);
 register.classList.toggle('review-shared-context',common);host.hidden=!common;host.textContent=common?reviewContextText(rows[0]):'';
}
function reviewDetails(el){
 const r=state.workflowRows.find(row=>Number(row.id)===Number(el.dataset.id));if(!r)return;
 const row=el.closest('[data-workflow-row]');
 const rateCell=row.querySelector('[data-review-rate]'),rate=rateCell?.dataset.exact||rateCell?.textContent||'—';
 const amountCell=row.querySelector('[data-review-amount]'),amount=amountCell?.dataset.exact||amountCell?.textContent||'—',diagnostic=amountCell?.title||r.price_error||'';
 const quality=['litres','fat','snf'].map((key,i)=>`<div class="moneyline"><span>${[t('लिटर','Litres'),'FAT','SNF'][i]}</span><b>${clean(row.querySelector('[data-cell="'+key+'"]')?.value||'—')}</b></div>`).join('');
 showModal(clean(r.code)+' · '+clean(r.name),`<div class="v438-detail"><p>${clean(reviewContextText(r))}</p>${quality}<div class="moneyline"><span>${t('दर / लिटर','Rate / litre')}</span><b>${clean(rate)}</b></div><div class="moneyline"><span>${t('रक्कम','Amount')}</span><b>${clean(amount)}</b></div>${diagnostic?'<p class="small-muted">'+clean(diagnostic)+'</p>':''}</div>`,btn(t('बंद करा','Close'),'close','outline')+(v486MilkPending(r)&&!row.querySelector('input')?.disabled&&navigator.onLine!==false?btn(t('नोंद हटवा','Delete entry'),'v510RecentDelete','danger','data-kind="milk" data-id="'+Number(r.id)+'" data-version="'+Number(r.version)+'"'):''));
}
function updatePendingBadge(){ updateReviewContext();const badge=state.reviewTerm||state.reviewFilter?.day||state.reviewFilter?.shift?state.pendingGlobalCount:state.pendingReviewCount;const count=$('#reviewCount');if(count)count.textContent=state.pendingReviewCount==null?'—':state.pendingReviewCount+' '+t('नोंदी बाकी','entries pending')+(state.workflowRows.length<state.pendingReviewCount?' · '+state.workflowRows.length+' '+t('दाखवल्या','shown'):'');$$('[data-pending-count]').forEach(el=>el.textContent=badge??'—'); const empty=$('#reviewEmpty');if(empty)empty.hidden=state.pendingReviewCount!==0;const bulk=$('.review-toolbar [data-action=workflowSendEligible]');if(bulk)bulk.hidden=!state.workflowRows.length&&!state.v514Combined;const table=$('.review-register .scrolltable');if(table)table.hidden=state.pendingReviewCount===0; }
async function checkPage(force=false){
 if(state.workflowStage==='TERM')return termLedgerPage();
 state.workflowStage='CHECK';
 const seq=++state.workflowSeq,revision=ownerDataRevision,scope=ownerOfflineScope(),path=pendingPath(),token=state.token;
 const current=()=>seq===state.workflowSeq&&scope===ownerOfflineScope()&&token===state.token&&state.page==='check'&&state.workflowStage==='CHECK'&&path===pendingPath();
 const snapshot=await ownerSnapshot(scope,path);
 const persistentRevision=await window.DairyAIOwnerOffline.revision(scope).catch(()=>undefined);
 if(!current())return;
 // The initial cached page is read-only until server refresh succeeds.
 const initial=!$('#checkRows');
 if(initial&&snapshot&&(!snapshot.dirty||navigator.onLine===false)){
  renderChecking(snapshot.value,true);
 }
 if(navigator.onLine===false){
  if(!snapshot){const data=await api(path);if(current())renderChecking(data,true);}
  return;
 }
 try{
  const data=await api(path,'GET',null,{fresh:true});
  if(!current())return;
  if(revision!==ownerDataRevision||(persistentRevision!==undefined&&persistentRevision!==await window.DairyAIOwnerOffline.revision(scope).catch(()=>-1))){
   // A response started before a mutation must not restore old rows or counts.
   schedulePendingRefresh();return;
  }
  if(!current())return;
  if(state.reviewBusy||$('#checkRows .review-dirty')||document.activeElement?.matches?.('#checkRows input:not(:disabled)')){
   state.reviewRefreshNeeded=true;return;
  }
  renderChecking(data,false);
 }catch(error){
  if(!current())return;
  if(!ownerTemporaryReadError(error)||!snapshot||snapshot.dirty)throw error;
  if(!state.reviewBusy&&!$('#checkRows .review-dirty')&&!document.activeElement?.matches?.('#checkRows input:not(:disabled)'))renderChecking(snapshot.value,true);
 }
}
async function v510RefreshGlobalPending(){
 const scope=ownerOfflineScope(),revision=ownerDataRevision,seq=state.workflowSeq;
 try{const data=await api('/api/v3/owner/workflow/pending-days','GET',null,{fresh:navigator.onLine!==false});
 if(scope===ownerOfflineScope()&&revision===ownerDataRevision&&seq===state.workflowSeq&&state.page==='check'){state.pendingGlobalCount=data.total_pending??data.days?.reduce((n,d)=>n+Number(d.check)+Number(d.ready),0);updatePendingBadge();}}catch{}
}
function renderChecking(data,cached){
 const search=$('#checkSearch')?.value||'';if(reviewRegisterScope!==ownerOfflineScope()){reviewRegisterScope=ownerOfflineScope();reviewRegisterSaved=[];}
 state.workflowRows=data.rows;state.workflowHistory={};state.workflowCursor=data.next_cursor;state.pendingReviewCount=data.total_pending;
 $('#view').innerHTML=`${milkTabs('check')}<section class="panel review-register"><div class="v510-review-filters"><div class="v515-dayline">${v510DateHeader('v510ReviewDay',state.reviewFilter?.day||state.reviewTerm?.end||state.entryDay||dairyDay(),state.v514Combined?'ownerPageBack':'milkRegisterBack')}${v515ReviewShifts('v510ReviewShift',state.reviewFilter?.shift)}</div><label><input type="checkbox" id="v510ReviewAll" ${!state.reviewFilter?.day?'checked':''}> ${t('सर्व बाकी','All pending')}</label><select id="v510ReviewShift" class="v515-review-select" aria-label="${t('पाळी','Shift')}"><option value="">${t('सर्व पाळ्या','All shifts')}</option><option value="morning" ${state.reviewFilter?.shift==='morning'?'selected':''}>${t('सकाळ','Morning')}</option><option value="evening" ${state.reviewFilter?.shift==='evening'?'selected':''}>${t('संध्याकाळ','Evening')}</option></select></div>${state.v514Combined?'<section id="v514CombinedSales" class="v514-combined-sales"></section>':'<div id="v486ReviewProgress"></div>'}<div class="review-toolbar"><input class="search" id="checkSearch" value="${clean(search)}" placeholder="${t('रोल / नाव / केंद्र','Roll / name / center')}"><button type="button" class="btn primary v487-feed-tools" data-action="workflowSendEligible">${DairyAIRegister486.icon('send')} ${t('सर्व संदेश पाठवा','Send all messages')}</button></div>
 ${cached?`<p class="small-muted">${t('शेवटची जतन केलेली माहिती · अद्ययावत झाल्यावर पुष्टी करा','Last cached data · confirm after refresh')}</p>`:''}
 <div class="review-meta"><p class="small-muted review-count" id="reviewCount" aria-live="polite"></p><p id="reviewContext" class="small-muted" hidden></p></div>
 <p id="reviewEmpty" ${data.rows.length||data.total_pending?'hidden':''}>${t('सर्व नोंदी तपासल्या आहेत','All entries checked')}</p>
 <div id="reviewRegisterHistory" class="dai-live-register v456-edit-history" hidden></div><div class="v456-review-edit" hidden><button type="button" id="reviewEditDone" class="btn outline">${t('नोंदवही','Register')}</button></div><div class="scrolltable"><table class="workflow-table v512-review-table"><colgroup><col class="v512-del"><col class="v512-name"><col class="v512-lit"><col class="v512-quality"><col class="v512-quality"><col class="v512-moneycol"><col class="v512-send"></colgroup><thead><tr><th class="v511-review-actions" aria-label="${t('नोंद हटवा','Delete entry')}">${DairyAIRegister486.icon('trash')}</th><th>${t('रोल · शेतकरी','Roll · Farmer')}</th><th>${t('लि.','L')}</th><th>FAT</th><th>SNF</th><th class="v511-money-head">${v512MoneyHead()}</th><th class="v511-send-cell" aria-label="${t('पाठवा','Send')}">${DairyAIRegister486.icon('send')}</th></tr></thead><tbody id="checkRows">${workflowRowsMarkup(data.rows,'CHECK')}</tbody></table></div>
 <p id="v515ReviewQuality" class="v515-quality-error" role="alert" hidden></p><div id="v471ReviewPager" class="v471-pager"></div><div class="actions">${data.next_cursor?btn(t('पुढील नोंदी','Load more'),'workflowMore','outline small'):''}</div><div id="workflowMessage" role="status"></div></section>`;
 updatePendingBadge();if(state.v514Combined)void v514PaintCombinedSales();if(state.reviewTerm||state.reviewFilter?.day||state.reviewFilter?.shift)void v510RefreshGlobalPending();filterPendingRows();v486OwnerProgress($('#v486ReviewProgress'),{start:state.entryDay,end:state.entryDay,shift:state.entryShift});
 $('#checkSearch').oninput=()=>{state.reviewPage=0;filterPendingRows();};
 $('#v510ReviewDay').onchange=e=>{if(validCalendarDate(e.target.value)&&e.target.value<=dairyDay())v510ReviewFilter({day:e.target.value,shift:value('v510ReviewShift')});};
 $('#v510ReviewAll').onchange=e=>v510ReviewFilter({day:e.target.checked?'':value('v510ReviewDay'),shift:value('v510ReviewShift')});
 $('#v510ReviewShift').onchange=e=>v510ReviewFilter({day:state.reviewFilter?.day||'',shift:e.target.value});
 if(cached)$$('.review-register button:not([data-action=reviewDetails]),.review-register #checkRows input').forEach(el=>el.disabled=true);
 bindMilkQualityFields($('#checkRows'),'input[data-cell=fat],input[data-cell=snf]','cell');
 for(const r of data.rows){if(r.pending_action==='DELETE')continue;const row=$('[data-workflow-row="'+r.id+'"]');if(!row)continue;
  const issues=v515Mark({fat:row.querySelector('[data-cell=fat]'),snf:row.querySelector('[data-cell=snf]')},{...r,collection_date:r.date},r.pricing_basis||undefined);
  if(Object.keys(issues).length){row.classList.add('v515-quality-row');row.querySelector('[data-cell=confirm]').disabled=true;const notice=$('#v515ReviewQuality');if(notice){notice.textContent=v515QualityMessage(issues);notice.hidden=false;}for(const el of row.querySelectorAll('[data-review-rate],[data-review-amount]')){el.textContent='—';el.title=v515QualityMessage(issues);}}
 }
 $('#checkRows').onpointerdown=e=>{if(e.target.closest('[data-action=prepareRow]')&&document.activeElement?.matches('#checkRows input'))e.preventDefault();};$('#checkRows').onkeydown=workflowKeyNav;$('#reviewEditDone').onpointerdown=e=>e.preventDefault();$('#reviewEditDone').onclick=()=>{document.activeElement?.blur();ownerKeepFocusedVisible();};
 $('#checkRows').oninput=e=>{if(e.target.matches('[data-cell="litres"],[data-cell="fat"],[data-cell="snf"]'))reviewPreviewChange(e.target)};
}
function filterPendingRows(){const q=termSearchText($('#checkSearch')?.value||'');const rows=state.workflowRows.filter(r=>/^\d+$/.test(q)?termSearchText(r.code)===q:termSearchText([r.code,r.name,r.center_name,r.date].join(' ')).includes(q));const ids=new Set(rows.map(r=>r.id));$$('[data-workflow-row]').forEach(el=>el.hidden=!ids.has(Number(el.dataset.workflowRow)));const pager=$('#v471ReviewPager');if(pager)pager.innerHTML='';}
const reviewPreviewTimers=new Map();let reviewRegisterSaved=[],reviewRegisterScope='';
function reviewPreviewChange(input){const row=input.closest('[data-workflow-row]'),id=Number(row?.dataset.workflowRow),record=state.workflowRows.find(r=>r.id===id);
 if(!record||state.workflowStage!=='CHECK')return;
 const values=Object.fromEntries(['litres','fat','snf'].map(k=>[k,row.querySelector(`[data-cell="${k}"]`)?.value||'']));
 workflowVolumeBlur(row.querySelector('[data-cell=litres]'));
 row.classList.toggle('review-dirty',['litres','fat','snf'].some(k=>Number(values[k])!==Number(record[k])));
 const rate=row.querySelector('[data-review-rate]'),amount=row.querySelector('[data-review-amount]');
 if(!rate||!amount)return;
 clearTimeout(reviewPreviewTimers.get(id));
 const seq=(record.previewSeq||0)+1;record.previewSeq=seq;
 rate.textContent='—';rate.dataset.exact='';amount.textContent='…';amount.dataset.exact='';amount.title=t('मोजत आहे…','Calculating…');
 const args={farmer_id:record.farmer_id,milk_type:record.milk_type,collection_date:record.date,...values};
 const issues=v515Mark({fat:row.querySelector('[data-cell=fat]'),snf:row.querySelector('[data-cell=snf]')},args,record.pricing_basis||undefined);
 const send=row.querySelector('[data-cell=confirm]');if(send&&record.pending_action!=='DELETE')send.disabled=Object.keys(issues).length>0;
 row.classList.toggle('v515-quality-row',Object.keys(issues).length>0);const hint=$('#v515ReviewQuality');if(hint){hint.hidden=!Object.keys(issues).length;hint.textContent=hint.hidden?'':v515QualityMessage(issues);}
 if(Object.keys(issues).length){amount.textContent='—';amount.title=v515QualityMessage(issues);return;}
 if(!(Number(values.litres)>0&&Number(values.fat)>0&&Number(values.snf)>0)){
  amount.textContent='—';amount.title=t('FAT/SNF भरा','Enter FAT/SNF');return;}
 const basis=record.stage==='READY'&&record.state==='PRICED'?(record.pricing_basis||null):undefined;
 const local=ownerLocalQuote(args,basis);
 if(local){v511PaintReviewMoney(rate,amount,local);return;}
 if(navigator.onLine===false){amount.textContent='—';amount.title=t('दर पडताळणी बाकी','Rate verification pending');return;}
 reviewPreviewTimers.set(id,setTimeout(async()=>{try{
  const out=record.stage==='READY'&&record.state==='PRICED'
   ?await post('/api/v3/owner/term-ledger/milk/'+record.id+'/preview',{expected_version:record.version,...values})
   :await post('/api/rate-charts/preview',{farmer_id:record.farmer_id,milk_type:record.milk_type,collection_date:record.date,
   quantity:values.litres,fat:values.fat,snf:values.snf});
  if(seq!==record.previewSeq||!row.isConnected)return;
  v511PaintReviewMoney(rate,amount,out);
 }catch(error){if(seq===record.previewSeq&&row.isConnected){rate.textContent='—';amount.textContent='—';amount.title=error.message;}}},320));
}
async function sendEligibleReview(){
 if(state.reviewBusy||navigator.onLine===false)return;
 const seq=state.workflowSeq,scope=ownerOfflineScope(),term=JSON.stringify(state.reviewTerm||{});
 const current=()=>state.page==='check'&&seq===state.workflowSeq&&scope===ownerOfflineScope()&&term===JSON.stringify(state.reviewTerm||{});
 const button=$('.review-toolbar [data-action=workflowSendEligible]');if(button)button.disabled=true;
 state.reviewBusy=true;
 const disabled=$$('.review-register input:not(:disabled),.review-register button:not(:disabled)').filter(el=>el!==button);disabled.forEach(el=>el.disabled=true);
 let confirmed=0,skipped=0,salesApproved=0;
 try{
  if(state.v514Combined&&state.session?.role==='OWNER'){const sales=await v514ReadPendingSales();v514SalePendingRows=sales;const ready=sales.filter(v514SaleEligible);skipped+=sales.length-ready.length;for(const r of ready){if(!current())return;try{await post('/api/v2/milk-sales/'+r.id+'/review',{expected_version:r.version,decision:'APPROVED',note:'',quality_policy:515});salesApproved++;}catch(e){skipped++;if(!current())return;}}}

  const changed=new Set(state.workflowRows.filter(r=>{
   const el=$(`[data-workflow-row="${r.id}"]`);
   return el&&['litres','fat','snf'].some(k=>Number(el.querySelector(`[data-cell="${k}"]`)?.value)!==Number(r[k]));
  }).map(r=>r.id));
  const seenVersions=new Map(state.workflowRows.map(r=>[r.id,r.version]));
  const rows=new Map();let cursor=null;
  do{
   const data=await api(pendingPath(cursor),'GET',null,{fresh:true});if(!current())return;
   for(const r of data.rows)rows.set(r.id,r);
   cursor=data.next_cursor;
  }while(cursor);
  const eligible=[...rows.values()].filter(r=>!changed.has(r.id)&&(!seenVersions.has(r.id)||seenVersions.get(r.id)===r.version)&&!r.price_error&&!workflowVague(r,r.litres)&&!Object.keys(v515QualityIssues({...r,collection_date:r.date},r.pricing_basis||undefined)).length&&['litres','fat','snf'].every(k=>Number(r[k])>0));
  if(!eligible.length&&!salesApproved)throw Error(t('पूर्ण नोंदी नाहीत','No complete unchanged rows'));
  const excluded=rows.size-eligible.length;
  for(let i=0;i<eligible.length&&current();i+=80){
   const batch=await post('/api/v3/owner/workflow/pending-confirm',{quality_policy:515,entries:Object.fromEntries(eligible.slice(i,i+80).map(r=>[r.id,r.version]))});
   confirmed+=batch.confirmed_ids.length;skipped+=batch.skipped_ids.length;
   if(!current())break;
   const ids=new Set(batch.confirmed_ids);state.workflowRows=state.workflowRows.filter(r=>!ids.has(r.id));ids.forEach(id=>$(`[data-workflow-row="${id}"]`)?.remove());
   if(state.pendingReviewCount!=null)state.pendingReviewCount=Math.max(0,state.pendingReviewCount-ids.size);updatePendingBadge();
  }
  toast(`${confirmed} ${t('संदेश','messages')} · ${salesApproved} ${t('विक्री मंजूर','sales approved')} · ${skipped+excluded} ${t('बाकी','remaining')}`);
 }finally{state.reviewBusy=false;disabled.forEach(el=>{if(el.isConnected)el.disabled=el.matches('[data-cell=confirm]')&&el.closest('.v515-quality-row')!==null;});if(button?.isConnected)button.disabled=false;if(current())schedulePendingRefresh();}
}
// Shared spreadsheet navigation. F2 enters caret mode; Esc resumes cell navigation.
function ledgerKeys(event){
 const cell=event.target.closest('[data-ledger-cell]');if(!cell)return;
 if(event.key==='F2'){cell.dataset.caret='yes';return}
 if(event.key==='Escape'){delete cell.dataset.caret;return}
 if(cell.dataset.caret==='yes')return;
 if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Enter'].includes(event.key))return;
 const row=cell.closest('[data-ledger-row]');if(!row)return;
 const visible=[...row.parentElement.querySelectorAll('[data-ledger-row]:not([hidden])')];
 const columns=[...row.querySelectorAll('[data-ledger-cell]')].map(x=>x.dataset.ledgerCell);
 let r=visible.indexOf(row),c=columns.indexOf(cell.dataset.ledgerCell);
 if(r<0||c<0)return;
 event.preventDefault();
 if(event.key==='Enter'&&c===columns.length-1){row.querySelector('[data-action="saveTermMilk"],[data-action="saveTermFeed"]')?.click();return}
 if(event.key==='ArrowDown')r=Math.min(r+1,visible.length-1);
 if(event.key==='ArrowUp')r=Math.max(r-1,0);
 if(event.key==='ArrowLeft')c=Math.max(c-1,0);
 if(event.key==='ArrowRight'||event.key==='Enter')c=Math.min(c+1,columns.length-1);
 const target=[...visible[r].querySelectorAll('[data-ledger-cell]')][c];target?.focus();target?.select?.();
}
function markLedgerChange(event){const row=event.target.closest('[data-ledger-row]');
 if(row&&event.target.matches('[data-ledger-cell]')){row.classList.add('ledger-dirty');
 const status=row.querySelector('[data-ledger-status]');if(status)status.textContent=t('बदल जतन नाही','Unsaved');}}
function ledgerHasChanges(){return !!$('#view .ledger-dirty')}
function ledgerConfirmDiscard(){if(document.querySelector('.v487-feed-editor [data-save]:disabled')||typeof termUI!=='undefined'&&termUI.saving)return false;return !ledgerHasChanges()||confirm(t('जतन न केलेले बदल रद्द करायचे?','Discard unsaved changes?'))}
// V3.30 compact term worksheet: farmer/shift rows, date columns, one editor at a time.
function termDates(start,end){const result=[];let d=new Date(start+'T12:00:00Z'),last=new Date(end+'T12:00:00Z');
 for(;d<=last&&result.length<35;d.setUTCDate(d.getUTCDate()+1))result.push(d.toISOString().slice(0,10));return result;}
function termGroups(){const grouped=new Map();for(const r of state.ledgerRows){
 const key=`${r.farmer_id}|${r.shift}|${r.milk_type}`;
 if(!grouped.has(key))grouped.set(key,{key,farmer_id:r.farmer_id,code:r.code,name:r.name,center_id:r.center_id,shift:r.shift,milk_type:r.milk_type,byDate:new Map()});
 grouped.get(key).byDate.set(r.date,r);
 }
 for(const extra of state.ledgerExtraFarmers||[]){const key=`${extra.farmer_id}|${extra.shift}|${extra.milk_type}`;
  if(!grouped.has(key))grouped.set(key,{...extra,key,byDate:new Map()});}
 return [...grouped.values()];}
function centerLabel(centerId){return state.centers.find(c=>Number(c.id)===Number(centerId))?.name||t('केंद्र अज्ञात','Unknown center')}
function termGridRows(){const days=termDates(state.ledgerStart,state.ledgerEnd),pairs=new Map();
 for(const g of termGroups()){const key=`${g.farmer_id}|${g.milk_type}`;if(!pairs.has(key))pairs.set(key,{...g,shifts:{}});pairs.get(key).shifts[g.shift]=g;}
 return [...pairs.values()].sort((a,b)=>String(a.code).localeCompare(String(b.code),undefined,{numeric:true})||a.farmer_id-b.farmer_id||a.milk_type.localeCompare(b.milk_type)).map((g,i)=>`<tr data-term-group="${clean(g.farmer_id+'|'+g.milk_type)}"><th scope="row" class="term-roll">${clean(g.code)}</th>
 <td class="term-person"><strong>${clean(g.name)}</strong><small>${clean(centerLabel(g.center_id))} · ${g.milk_type==='cow'?t('गाय','Cow'):t('म्हैस','Buffalo')}</small></td>
 ${days.map((day,j)=>['morning','evening'].map((shift,k)=>{const key=`${g.farmer_id}|${shift}|${g.milk_type}`,r=g.shifts[shift]?.byDate.get(day),locked=state.ledgerLockedDates?.some(p=>p.start<=day&&day<=p.end);return `<td class="term-date-cell ${k===0?'term-day-start':''}">${r?`<button class="term-litres ${r.editable?'':'term-locked'} ${r.state==='SENT'?'term-sent':''}" type="button" data-term-open="${r.id}" data-term-row="${i}" data-term-col="${j*2+k}" data-term-cell ${r.editable?'':'data-term-locked'}>${milkDecimal(r.litres)}<small>${t('लि.','L')}</small></button>`:`<button class="term-litres term-add-cell" type="button" data-term-new="${clean(key)}" data-term-day="${day}" data-term-row="${i}" data-term-col="${j*2+k}" data-term-cell ${locked||!g.center_id?'disabled data-term-locked':''}>＋</button>`}</td>`}).join('')).join('')}</tr>`).join('');}
function termGridBody(){const days=termDates(state.ledgerStart,state.ledgerEnd);
 return `<div class="term-worksheet"><div class="term-sheet-wrap" id="termSheetWrap" tabindex="0" aria-label="Date-wise milk register">
 <table class="term-sheet"><thead><tr><th class="term-roll">${t('रोल','Roll')}</th><th class="term-person">${t('शेतकरी','Farmer')}</th>
 ${days.map(d=>`<th colspan="2" title="${d}">${Number(d.slice(-2))}/${d.slice(5,7)}</th>`).join('')}</tr><tr class="term-shift-head"><th class="term-roll"></th><th class="term-person"></th>${days.map(()=>`<th>${t('सकाळ','Morning')}</th><th>${t('संध्या.','Evening')}</th>`).join('')}</tr></thead><tbody id="termGridBody">${termGridRows()||`<tr><td colspan="${days.length*2+2}">${t('या तारखांसाठी नोंदी नाहीत','No entries in this date range')}</td></tr>`}</tbody></table></div>
 <aside class="term-inspector" id="termInspector"><div class="term-inspector-empty">${t('नोंद निवडा','Select an entry')}<small>${t('लिटरच्या सेलवर क्लिक करा किंवा Enter दाबा. शेतकऱ्याची माहिती येथे दिसेल.','Click or press Enter on a litre cell to inspect a farmer.')}</small></div></aside></div>
 <div class="term-foot"><span id="ledgerResultCount">${state.ledgerRows.length} ${t('नोंदी लोड झाल्या','records loaded')}${state.ledgerNext!==null?' · '+t('आणखी उपलब्ध','more available'):''}</span>
 ${state.ledgerNext!==null?btn(t('आणखी नोंदी','Load more'),'ledgerMore','outline'):''}<small>${t('← → ↑ ↓ ने सेल निवडा · Enter / F2 = उघडा · Ctrl+S = जतन','Arrow keys navigate · Enter/F2 opens · Ctrl+S saves')}</small></div>
 <div id="termQuickEditor" class="term-popover" role="dialog" aria-label="Edit milk collection" hidden></div>`;}
function termInspect(id){const r=state.ledgerRows.find(x=>x.id===Number(id));const el=$('#termInspector');if(!r||!el)return;
 state.ledgerActiveId=r.id;const all=state.ledgerRows.filter(x=>x.farmer_id===r.farmer_id);
 const total=all.reduce((n,x)=>n+Number(x.litres||0),0);
 const avg=(key)=>{const found=all.filter(x=>x[key]!==null&&x[key]!==undefined);return found.length?(found.reduce((n,x)=>n+Number(x[key]),0)/found.length).toFixed(2):'—'};
 el.innerHTML=`<div class="term-inspector-title">${t('निवडलेला शेतकरी','Selected farmer')}</div>
 <h3>${clean(r.name)}</h3><p class="small-muted">${t('रोल','Roll')} #${clean(r.code)} · ${r.milk_type==='cow'?t('गाय','Cow'):t('म्हैस','Buffalo')}</p>
 <div class="term-inspector-current"><b>${clean(r.date)} · ${r.shift==='morning'?t('सकाळ','Morning'):t('संध्याकाळ','Evening')}</b>
 <span>${milkDecimal(r.litres)} L</span><small>FAT ${r.fat===null?'—':milkDecimal(r.fat??'—',true)} · SNF ${r.snf===null?'—':milkDecimal(r.snf??'—',true)}</small>
 <strong>${r.amount===null?t('तपासणी बाकी','Awaiting quality'):money(r.amount)}</strong></div>
 <div class="term-inspector-stat"><span>${t('लोड केलेल्या नोंदींतील दूध','Litres in loaded entries')}</span><b>${num(total)} L</b></div>
 <div class="term-inspector-stat"><span>${t('सरासरी FAT','Average FAT')}</span><b>${avg('fat')}</b></div>
 <div class="term-inspector-stat"><span>${t('सरासरी SNF','Average SNF')}</span><b>${avg('snf')}</b></div>
 <div class="term-inspector-stat"><span>${t('नोंद स्थिती','Record status')}</span><b>${r.state==='SENT'?t('शेतकऱ्याला पाठवले','Sent'):r.state==='READY'?t('तयार','Ready'):t('तपासणी बाकी','Pending')}</b></div>
 <p class="term-info-note">${state.ledgerNext!==null?t('टीप: वरची बेरीज फक्त आत्तापर्यंत लोड झालेल्या नोंदींची आहे.','Totals cover loaded records only.'):t('या तारखांतील दिसणाऱ्या नोंदींचा सारांश.','Summary of displayed dates.')} ${t('जतन झालेला लिटर बदल शेतकऱ्याला अ‍ॅपमध्ये कळवला जातो.','Saved litre corrections notify the farmer in-app.')}</p>`;
 $$('#termGridBody [data-term-open]').forEach(b=>b.classList.toggle('term-selected',Number(b.dataset.termOpen)===r.id));}
function termEditorPosition(){const editor=$('#termQuickEditor'),button=state.ledgerNewCell?
 $(`#termGridBody [data-term-new="${state.ledgerNewCell.key}"][data-term-day="${state.ledgerNewCell.day}"]`):$(`#termGridBody [data-term-open="${state.ledgerActiveId}"]`);if(!editor||editor.hidden||!button)return;
 const rect=button.getBoundingClientRect(),width=Math.min(460,window.innerWidth-26);editor.style.width=width+'px';
 editor.style.left=Math.max(12,Math.min(window.innerWidth-width-12,rect.left-85))+'px';
 const height=editor.getBoundingClientRect().height||270;editor.style.top=(rect.bottom+height+12<window.innerHeight?rect.bottom+7:Math.max(8,rect.top-height-7))+'px';}
function termCloseEditor(force=false){const el=$('#termQuickEditor');if(!el||el.hidden)return true;
 if(!force&&termSaving)return false;
 if(!force&&el.classList.contains('ledger-dirty')&&!confirm(t('जतन न केलेली दुरुस्ती रद्द करायची?','Discard unsaved correction?')))return false;
 el.hidden=true;el.classList.remove('ledger-dirty');state.ledgerNewCell=null;state.ledgerNewRequestId=null;clearTimeout(state.ledgerPreviewTimer);return true;}
function termOpenEditor(id){const r=state.ledgerRows.find(x=>x.id===Number(id));if(!r)return;
 if(!termCloseEditor())return;
 state.ledgerNewCell=null;
 termInspect(id);if(!r.editable){toast(t('हा टर्म अंतिम झाला आहे; बदल करता येणार नाही.','Finalized term is locked.'),true);return;}
 const editor=$('#termQuickEditor');editor.hidden=false;editor.classList.remove('ledger-dirty');
 editor.innerHTML=`<div class="term-editor-heading"><b>${clean(r.code)} · ${clean(r.date)} · ${r.shift==='morning'?t('सकाळ','Morning'):t('संध्याकाळ','Evening')}</b><button type="button" data-term-cancel aria-label="Close">×</button></div>
 <div class="term-editor-fields"><label>${t('लिटर','Litres')}<input data-term-input="litres" type="number" min="0.001"  step="0.001" value="${clean(r.litres)}"></label>
 <label>${t('फॅट','FAT')} (%)<input data-term-input="fat" type="number" min="0.001" max="15" step="0.001" value="${clean(milkDecimal(r.fat,true))}"></label>
 <label>${t('एस.एन.एफ.','SNF')} (%)<input data-term-input="snf" type="number" min="0.001" max="20" step="0.001" value="${clean(milkDecimal(r.snf,true))}"></label></div>
 <div class="term-editor-amount"><span>${t('रक्कम','Amount')}</span><output id="termAmountPreview">${r.amount!==null?money(r.amount):'—'}</output></div>
 <label class="term-editor-reason">${t('बदलाचे कारण','Reason for correction')}<input id="termReason" maxlength="200" placeholder="${t('उदा. मशीन रीडिंग दुरुस्त','e.g. Corrected analyzer reading')}"></label>
 <div class="term-editor-actions"><span id="termSaveStatus" role="status"></span><button type="button" class="btn outline" id="termSaveOnly">${t('जतन करा','Save')}</button><button class="btn primary" type="button" id="termSaveButton">${t('जतन करा व पुढे','Save and next')}</button></div>`;
 editor.querySelectorAll('[data-term-cancel]').forEach(b=>b.onclick=()=>termCloseEditor());
 editor.querySelectorAll('[data-term-input]').forEach(input=>input.addEventListener('input',()=>{editor.classList.add('ledger-dirty');termSchedulePreview();}));
 termBindSave(termSaveInline);
 editor.onkeydown=termEditorKeys;termEditorPosition();editor.querySelector('[data-term-input="litres"]').focus();editor.querySelector('[data-term-input="litres"]').select();}
function termOpenNewCell(button){const [fid,shift,type]=button.dataset.termNew.split('|');const groups=termGroups();const base=groups.find(g=>String(g.farmer_id)===fid&&g.milk_type===type);const group=groups.find(g=>g.key===button.dataset.termNew)||(base?{...base,key:button.dataset.termNew,shift}:null),day=button.dataset.termDay;
 if(!group||!day||!termCloseEditor())return;
 if(state.ledgerLockedDates?.some(p=>p.start<=day&&day<=p.end))throw Error(t('या तारखेचा हिशोब अंतिम झाला आहे','This billing period is finalized'));
 state.ledgerNewCell={key:group.key,day,group};state.ledgerActiveId=null;
 const editor=$('#termQuickEditor');editor.hidden=false;editor.classList.remove('ledger-dirty');
 editor.innerHTML=`<div class="term-editor-heading"><b>${clean(group.name)} · ${clean(centerLabel(group.center_id))} · ${day} · ${group.shift==='morning'?t('सकाळ','Morning'):t('संध्याकाळ','Evening')}</b><button type="button" data-term-cancel aria-label="Close">×</button></div>

 <label>${t('दुधाचा प्रकार','Milk type')}<select id="termNewMilkType"><option value="cow" ${group.milk_type==='cow'?'selected':''}>गाय</option><option value="buffalo" ${group.milk_type==='buffalo'?'selected':''}>म्हैस</option></select></label><div class="term-editor-fields"><label>${t('लिटर','Litres')}<input data-term-input="litres" type="number" min="0.001"  step="0.001"></label><label>${t('फॅट','FAT')}<input data-term-input="fat" type="number" step="0.001" min="0.001" max="15"></label><label>${t('एस.एन.एफ.','SNF')}<input data-term-input="snf" type="number" step="0.001" min="0.001" max="20"></label></div>

 <div class="term-editor-actions"><span id="termSaveStatus" role="status"></span><button type="button" class="btn outline" id="termSaveOnly">${t('जतन करा','Save')}</button><button class="btn primary" id="termSaveButton">${t('जतन करा व पुढे','Save and next')}</button></div>`;
 editor.querySelectorAll('[data-term-cancel]').forEach(b=>b.onclick=()=>termCloseEditor());
 editor.querySelectorAll('[data-term-input]').forEach(input=>input.oninput=()=>editor.classList.add('ledger-dirty'));
 termBindSave(termSaveNewCell);editor.onkeydown=termEditorKeys;
 termEditorPosition();editor.querySelector('[data-term-input="litres"]').focus();}
async function termSaveNewCell(){const item=state.ledgerNewCell;if(!item)return;
 const fields=termEditorBody();if(!(Number(fields.litres)>0&&Number.isFinite(Number(fields.litres))))throw Error(t('योग्य लिटर भरा','Enter valid litres'));
 for(const [k,max] of [['fat',15],['snf',20]])if(fields[k]!==''&&(!(Number(fields[k])>0)||Number(fields[k])>max))throw Error(`${k.toUpperCase()} ${t('अवैध','invalid')}`);
 const request_id=state.ledgerNewRequestId||(state.ledgerNewRequestId=milkRequestId());
 const saved=await post('/api/v3/owner/term-ledger/milk',{farmer_id:item.group.farmer_id,
  collection_date:item.day,shift:item.group.shift,milk_type:$('#termNewMilkType')?.value||item.group.milk_type,
  litres:fields.litres,fat:fields.fat||null,snf:fields.snf||null,request_id});
 state.ledgerNewRequestId=null;if(!state.ledgerRows.some(r=>r.id===saved.row.id))state.ledgerRows.push(saved.row);
 void refreshPendingCount();
 const wrap=$('#termSheetWrap'),x=wrap.scrollLeft,y=wrap.scrollTop;termCloseEditor(true);
 $('#termGridBody').innerHTML=termGridRows();wrap.scrollLeft=x;wrap.scrollTop=y;
 $('#ledgerResultCount').textContent=`${state.ledgerRows.length} ${t('नोंदी लोड झाल्या','records loaded')}`;
 toast(t('उशिराची नोंद जतन झाली · तपासणी बाकी','Backdated entry saved · quality approval pending'));
}
let termSaving=false;
function termBindSave(save){$('#termSaveButton').onclick=()=>run(()=>termCommit(save,true));$('#termSaveOnly').onclick=()=>run(()=>termCommit(save,false));}
async function termCommit(save,next){if(termSaving)return;const editor=$('#termQuickEditor');if(!editor||editor.hidden)return;
 const current=state.ledgerNewCell?$(`#termGridBody [data-term-new="${state.ledgerNewCell.key}"][data-term-day="${state.ledgerNewCell.day}"]`):$(`#termGridBody [data-term-open="${state.ledgerActiveId}"]`);
 const row=Number(current?.dataset.termRow),col=Number(current?.dataset.termCol);termSaving=true;
 const controls=[...editor.querySelectorAll('button,input')];controls.forEach(x=>x.disabled=true);
 try{await save();if(next&&editor.hidden&&Number.isFinite(row)&&Number.isFinite(col)){const target=[...$$('#termGridBody [data-term-cell]')].find(b=>Number(b.dataset.termRow)>row&&Number(b.dataset.termCol)===col&&!b.hasAttribute('data-term-locked'));if(target){target.scrollIntoView({block:'nearest',inline:'nearest'});termSaving=false;target.click();}}}
 finally{termSaving=false;controls.forEach(x=>x.disabled=false);}}
function termEditorKeys(e){if(e.key==='Escape'){e.preventDefault();termCloseEditor();return;}
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();void run(()=>termCommit(state.ledgerNewCell?termSaveNewCell:termSaveInline,true));return;}
 if(e.key==='Enter'){e.preventDefault();const fields=[...$('#termQuickEditor').querySelectorAll('[data-term-input],#termReason')];const i=fields.indexOf(e.target);
 if(i>=0&&i<fields.length-1){fields[i+1].focus();fields[i+1].select?.();}else void run(()=>termCommit(state.ledgerNewCell?termSaveNewCell:termSaveInline,true));}}
function termEditorBody(){const el=$('#termQuickEditor');return Object.fromEntries(['litres','fat','snf'].map(k=>[k,el.querySelector(`[data-term-input="${k}"]`)?.value.trim()||'']));}
function termValidatedValues(r){const f=termEditorBody(),litres=Number(f.litres),fat=f.fat===''?null:Number(f.fat),snf=f.snf===''?null:Number(f.snf);
 if(!(litres>0)||!Number.isFinite(litres))throw Error(t('लिटर ० पेक्षा जास्त भरा','Litres must be positive'));
 if((fat!==null&&!(fat>0&&fat<=15))||(snf!==null&&!(snf>0&&snf<=20)))throw Error(t('FAT किंवा SNF चुकीचे आहे','Invalid FAT or SNF'));
 if(r.quality_approved&&(fat===null||snf===null))throw Error(t('मंजूर नोंदीसाठी FAT व SNF आवश्यक','Approved milk needs FAT and SNF'));
 return {litres:f.litres,fat:f.fat||null,snf:f.snf||null};}
function termSchedulePreview(){const r=state.ledgerRows.find(x=>x.id===state.ledgerActiveId);if(!r)return;const output=$('#termAmountPreview');if(!output)return;
 clearTimeout(state.ledgerPreviewTimer);const ticket=++state.ledgerPreviewSeq;output.textContent=t('मोजत आहे…','Calculating…');
 state.ledgerPreviewTimer=setTimeout(async()=>{let values;try{values=termValidatedValues(r)}catch(e){output.textContent=e.message;return;}
 try{const result=await post(`/api/v3/owner/term-ledger/milk/${r.id}/preview`,{expected_version:r.version,...values});
 if(ticket===state.ledgerPreviewSeq&&r.id===state.ledgerActiveId)output.textContent=result.amount===null?t('तपासणी बाकी','Pending quality'):money(result.amount);
 }catch(e){if(ticket===state.ledgerPreviewSeq&&r.id===state.ledgerActiveId)output.textContent=e.message;}},260);}
async function termSaveInline(){const r=state.ledgerRows.find(x=>x.id===state.ledgerActiveId),el=$('#termQuickEditor');if(!r||!el||el.hidden)return;
 const values=termValidatedValues(r),reason=$('#termReason').value.trim();
 const equivalent=(a,b)=>a===null||a===undefined||a===''?b===null||b===undefined||b==='':Number(a)===Number(b);
 if(equivalent(values.litres,r.litres)&&equivalent(values.fat,r.fat)&&equivalent(values.snf,r.snf)){termCloseEditor(true);toast(t('बदल नाही','No change'));return;}
 if(reason.length<3)throw Error(t('कारण किमान ३ अक्षरे भरा','Enter a reason (at least 3 characters)'));
 const save=$('#termSaveButton');save.disabled=true;$('#termSaveStatus').textContent=t('जतन होत आहे…','Saving…');
 try{const out=await put(`/api/v3/owner/term-ledger/milk/${r.id}`,{expected_version:r.version,...values,reason});Object.assign(r,out.row);patchRecentAfterCommit(out.row);void refreshPendingCount();
 el.classList.remove('ledger-dirty');el.hidden=true;const scroll=$('#termSheetWrap'),x=scroll?.scrollLeft||0,y=scroll?.scrollTop||0;
 $('#termGridBody').innerHTML=termGridRows();if(scroll){scroll.scrollLeft=x;scroll.scrollTop=y;}termInspect(r.id);
 toast(out.farmer_notified?t('दुरुस्ती जतन; शेतकऱ्याला सूचना पाठवली','Saved and farmer notified'):t('दुरुस्ती झाली','Correction complete'));
 $(`#termGridBody [data-term-open="${r.id}"]`)?.focus();}
 catch(e){$('#termSaveStatus').textContent=e.message;throw e;}finally{save.disabled=false;}}
// Backward-compatible action hook for existing delegated owner controls.
function saveTermMilk(){return termSaveInline();}
function termGridKeys(e){const btn=e.target.closest('[data-term-cell]');if(!btn)return;
 if(e.key==='Enter'||e.key==='F2'||e.key===' '){e.preventDefault();if(btn.dataset.termNew)termOpenNewCell(btn);else termOpenEditor(Number(btn.dataset.termOpen));return;}
 if(!['ArrowDown','ArrowUp','ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();const cells=[...$('#termGridBody').querySelectorAll('[data-term-cell]')];
 const r=Number(btn.dataset.termRow),c=Number(btn.dataset.termCol),dr=e.key==='ArrowDown'?1:e.key==='ArrowUp'?-1:0,dc=e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0;
 const next=cells.filter(b=>dr?(Number(b.dataset.termRow)-r)*dr>0:(Number(b.dataset.termRow)===r&&(Number(b.dataset.termCol)-c)*dc>0)).sort((a,b)=>
 Math.abs(Number(a.dataset.termRow)-r)*100+Math.abs(Number(a.dataset.termCol)-c)-Math.abs(Number(b.dataset.termRow)-r)*100-Math.abs(Number(b.dataset.termCol)-c))[0];
 if(next){next.focus();if(next.dataset.termOpen)termInspect(Number(next.dataset.termOpen));}}
function bindTermGrid(){const table=$('#termGridBody');if(!table)return;
 table.onclick=e=>{const btn=e.target.closest('[data-term-cell]');if(btn){if(btn.dataset.termNew)termOpenNewCell(btn);else termOpenEditor(Number(btn.dataset.termOpen));}};
 table.onkeydown=termGridKeys;
 $('#termSheetWrap').addEventListener('scroll',()=>{if(!$('#termQuickEditor').hidden)termEditorPosition()},{passive:true});
 window.addEventListener('resize',termEditorPosition,{passive:true});
 let timer;$('#ledgerSearch').oninput=e=>{state.ledgerQ=e.target.value;clearTimeout(timer);timer=setTimeout(()=>{if(termCloseEditor()){state.ledgerNext=null;void run(()=>go('check'));}},300)};
}
function termAddFarmer(){
 showModal(t('टर्ममध्ये नवीन शेतकरी ओळ','Add farmer to term'),`<div class="formgrid">
 <label class="field"><span>${t('रोल / नाव शोधा','Search by roll / name')}</span><input id="termFarmerFind" autocomplete="off" placeholder="${t('रोल / नाव / केंद्र','Roll / name / center')}"></label>
 <label class="field"><span>${t('शेतकरी निवडा','Select farmer')}</span><select id="termFarmerPick" size="6"></select></label>
 ${select('termFarmerShift',t('सत्र','Shift'),[['morning',t('सकाळ','Morning')],['evening',t('संध्याकाळ','Evening')]],'morning')}
 ${select('termFarmerType',t('दुधाचा प्रकार','Milk type'),[['cow',t('गाय','Cow')],['buffalo',t('म्हैस','Buffalo')]],'cow')}</div>
 <p class="small-muted">${t('समान रोल असणाऱ्या शेतकऱ्यांसाठी केंद्र आणि पूर्ण नाव बघा; अंतर्गत ID ने नोंद जतन होते.','When roll numbers repeat, verify the centre and name. Records use a unique farmer ID.')}</p>`,btn(t('रिकामी ओळ दाखवा','Show empty row'),'termAddFarmerConfirm','primary'));
 const find=$('#termFarmerFind'),pick=$('#termFarmerPick');const update=()=>{const q=find.value.trim().toLowerCase();
  pick.innerHTML=state.customers.filter(c=>`${c.code} ${c.name} ${centerLabel(c.center_id)}`.toLowerCase().includes(q))
   .slice(0,40).map(c=>`<option value="${c.id}">${clean(c.code)} · ${clean(c.name)} · ${clean(centerLabel(c.center_id))}</option>`).join('');};
 find.oninput=update;update();find.focus();}
function termAddFarmerConfirm(){const c=state.customers.find(f=>f.id===Number(value('termFarmerPick')));if(!c||!c.center_id)throw Error(t('केंद्र असलेला शेतकरी निवडा','Select a farmer assigned to a centre'));
 const extra={farmer_id:c.id,code:c.code,name:c.name,center_id:c.center_id,shift:value('termFarmerShift'),milk_type:value('termFarmerType')};
 state.ledgerExtraFarmers=state.ledgerExtraFarmers||[];if(!state.ledgerExtraFarmers.some(x=>x.farmer_id===extra.farmer_id&&x.shift===extra.shift&&x.milk_type===extra.milk_type))state.ledgerExtraFarmers.push(extra);
 closeModal();$('#termGridBody').innerHTML=termGridRows();$('#termGridBody').querySelector(`[data-term-group="${extra.farmer_id}|${extra.milk_type}"] [data-term-new]`)?.focus();}
// Compact term entry. Draft identity is independent of the selected view and never
// uses a visible roll number as a primary key. Completed rows join the v429 outbox.
const termUI={scope:'',mode:'day',day:'',shift:'morning',center:'',farmer:'',q:'',showFuture:false,rows:[],locked:[],drafts:new Map(),queued:new Map(),acks:new Map(),writes:new Map(),errors:new Map(),seq:0,saving:false,editing:0};
const termKey=(id,day,shift,type)=>[id,day,shift,type].join('|');
const defaultMilkType=f=>f.milk_category==='BUFFALO'?'buffalo':'cow';
const termEntryKey=r=>termKey(r.farmer_id,r.date,r.shift,r.milk_type);
function termQueueKey(body){const f=state.customers.find(c=>Number(c.id)===Number(body.expected_farmer_id));return termKey(body.expected_farmer_id,body.collection_date,body.shift,body.milk_type||(f?defaultMilkType(f):'cow'));}
function termAckValue(operation,record){
 const key=record.farmer_id&&record.date&&record.shift&&record.milk_type?
  termKey(record.farmer_id,record.date,record.shift,record.milk_type):termQueueKey(operation.body);
 const values=record.created===true||(Number(record.version)===1&&record.stage==='CHECK')?operation.body:{};
 return {key,ack:{...values,id:record.id,version:record.version,state:record.stage,request_id:operation.id}};
}
function termQueueAcknowledged(scope,operation,record){
 if(termUI.scope!==scope)return;
 const {key,ack}=termAckValue(operation,record);
 termUI.queued.delete(termQueueKey(operation.body));termUI.queued.delete(key);if(termUI.recentSaved)termUI.recentSaved=termUI.recentSaved.map(r=>r.key===key?{...r,...record,local:false,amount:record.amount??null,rate:record.rate??null}:r);
 termUI.acks.set(key,ack);
 const row=$('#compactTermRows')?.querySelector(`[data-term-key="${key}"]`);
 if(row&&!termUI.loading&&!termUI.loadFailed&&!row.contains(document.activeElement)){
  const updated=termRowList().find(r=>r.key===key);
  if(updated)row.outerHTML=termRowMarkup(updated);
  if(updated)termUI.visible?.set(key,updated);
  termUpdateFooter();termUpdateShiftProgress();
 }
}
function termAckButton(){return `<button type="button" class="term-discard term-saved" data-refresh-term>${t('नोंद पहा','Refresh entry')}</button>`;}
function termRangeLocked(day){return termUI.locked.some(p=>p.start<=day&&day<=p.end);}
function termDeleteDraft(d){return !!d.record_id&&String(d.litres??'').trim()!==''&&Number(d.litres)===0;}
function termDraftComplete(d){return termDeleteDraft(d)||!Object.keys(v515QualityIssues({...d,collection_date:d.date})).length&&[['litres',Infinity],['fat',15],['snf',20]].every(([key,max])=>/^\d+(?:\.\d{1,3})?$/.test(String(d[key]??''))&&Number(d[key])>0&&Number.isFinite(Number(d[key]))&&Number(d[key])<=max);}
function termDraftReady(d){return termDeleteDraft(d)||/^\d+(?:\.\d{1,3})?$/.test(String(d.litres??''))&&Number(d.litres)>0&&Number.isFinite(Number(d.litres))&&[['fat',15],['snf',20]].every(([key,max])=>!d[key]||(/^\d+(?:\.\d{1,3})?$/.test(String(d[key]))&&Number(d[key])>0&&Number.isFinite(Number(d[key]))&&Number(d[key])<=max));}
// Match names and rolls locally; Devanagari digits and whitespace work too.
function termSearchText(value){
 return String(value??'').normalize('NFC').replace(/[०-९]/g,c=>String(c.charCodeAt(0)-0x966)).toLowerCase().trim().replace(/\s+/g,' ');
}
function termSearchMatches(f,q){
 if(!q)return true;
 const roll=termSearchText(f.code),name=termSearchText(f.name),centre=termSearchText(centerLabel(f.center_id));
 if(/^\d+$/.test(q))return roll===q;
 return q.split(' ').every(part=>(roll+' '+name+' '+centre).includes(part));
}
function termSearchExact(farmers,query){
 const q=termSearchText(query);if(!q)return [];
 const exact=farmers.filter(f=>termSearchText(f.code)===q);
 return exact.length||/^\d+$/.test(q)?exact:farmers.filter(f=>termSearchMatches(f,q));
}
function termMasters(ignoreSearch=false,ignoreCentre=false){
 const q=termSearchText(!ignoreSearch&&termUI.mode==='day'?termUI.q:'');
 const masters=new Map(state.customers.map(f=>[Number(f.id),f]));
 for(const r of termUI.rows)if(!masters.has(Number(r.farmer_id)))masters.set(Number(r.farmer_id),{id:r.farmer_id,code:r.code,name:r.name,center_id:r.center_id,milk_category:r.milk_type==='buffalo'?'BUFFALO':'COW1',historical:true});
 return [...masters.values()].filter(f=>(ignoreCentre||!termUI.center||String(f.center_id)===termUI.center)&&termSearchMatches(f,q))
  .sort((a,b)=>(q?Number(termSearchText(b.code)===q)-Number(termSearchText(a.code)===q):0)||String(a.code).localeCompare(String(b.code),undefined,{numeric:true})||a.id-b.id);
}
function termRowList(shift=termUI.shift,ignoreSearch=false){
 const records=new Map(termUI.rows.map(r=>[termEntryKey(r),r])),today=dairyDay();
 const farmers=termMasters(ignoreSearch);
 const selected=farmers.find(f=>String(f.id)===termUI.farmer);
 const contexts=termUI.mode==='day'?farmers.map(f=>[f,termUI.day]):selected?termDates(state.ledgerStart,state.ledgerEnd).map(d=>[selected,d]):[];
 const rows=[];
 for(const [f,day] of contexts){
  const types=['cow','buffalo'].filter(type=>{
   const key=termKey(f.id,day,shift,type);
   return records.has(key)||termUI.drafts.has(key)||termUI.queued.has(key)||termUI.acks.has(key);
  });
  if(!types.length)types.push(defaultMilkType(f));
  for(const type of types){
   const key=termKey(f.id,day,shift,type),record=records.get(key),draft=termUI.drafts.get(key),queue=termUI.queued.get(key),ack=termUI.acks.get(key);
   if(f.historical&&!record)continue;
   rows.push({key,f,day,shift,type,showType:types.length>1||type!==defaultMilkType(f),record,draft,queue,ack,locked:termRangeLocked(day)||(!f.center_id&&!record)||day>today});
  }
 }
 return rows;
}
function termDraftMatches(d,r){
 return r ? Number(d.record_id)===Number(r.id)&&Number(d.expected_version)===Number(r.version) : !d.record_id;
}
function termRowMarkup(r){
 const conflict=!!(r.draft&&!termDraftMatches(r.draft,r.record));
 const source=(!conflict&&r.draft)||(r.ack&&(!r.record||Number(r.record.version)<Number(r.ack.version))?r.ack:r.record)||r.queue?.body||r.ack||{};
 const readOnly=!!(r.queue||r.ack||r.locked||(r.record&&!r.record.editable)||conflict);
 const title=termUI.mode==='day'?`<b>${clean(r.f.code)}</b> ${clean(r.f.name)}`:`<b>${clean(r.day.slice(8))}/${clean(r.day.slice(5,7))}</b>`;
 const stateText=conflict?t('बदल संघर्ष','Draft conflict'):r.queue?(r.queue.error&&!r.queue.retry_exhausted?t('तपासणे आवश्यक','Review required'):''):r.ack?((source.litres??source.quantity_litres)==null?termAckButton():''):r.locked?'':r.draft?t('मसुदा','Draft'):r.record?.pending_action==='DELETE'?t('रद्द करणे बाकी','Cancellation pending'):r.record?.pending_action==='EDIT'?t('दुरुस्ती तपासणी','Correction pending'):'';
 const sameRoll=termUI.mode==='day'&&!termUI.center&&!!r.f.center_id;
 const warnings=['litres','fat','snf'].filter(f=>f==='litres'?workflowVague(r.record||r.volumeReference,source.litres??source.quantity_litres):DairyAIRegister486.quality(f,source[f]));
 const typeLabel=r.showType?(r.type==='cow'?t('गाय','Cow'):t('म्हैस','Buffalo')):'';
 return `<tr data-term-key="${r.key}" class="${conflict?'term-conflict':''} ${!readOnly?'v471-term-editable':''} ${warnings.length?'v496-vague-row':''}"><td class="compact-term-person" data-term-pick${r.day>dairyDay()?' title="'+t('पुढील तारीख','Future date')+'"':''}>${title}${warnings.length?'<small class="v496-warning-label">'+v496WarningLabel(warnings)+'</small>':''}${!readOnly&&!termUI.cached&&navigator.onLine!==false&&v486MilkPending(r.record)?v486DeleteButton('milk',r.record.id,r.record.version):''}<small data-term-meta="${Boolean(sameRoll||typeLabel)}">${sameRoll?clean(centerLabel(r.f.center_id))+' ':''}${typeLabel}<span class="term-row-status">${stateText}</span>${conflict?` <button type="button" class="term-discard" data-discard-term>${t('मसुदा काढा','Discard draft')}</button>`:''}</small></td>
 ${['litres','fat','snf'].map((field,i)=>{const val=milkDecimal(source[field]??(field==='litres'?source.quantity_litres:'')??'',field!=='litres');return `<td class="${warnings.includes(field)?'v496-vague-cell':''}">${readOnly?`<span class="term-read-value">${clean(val||'—')}</span>`:`<span class="v471-term-value" data-term-pick>${clean(val||'—')}</span><input data-term-field="${field}" class="${field==='litres'&&workflowVague(r.record||r.volumeReference,val)?'workflow-volume-vague':''}" data-marathi-phonetic="off" type="text" autocomplete="off" inputmode="decimal" enterkeyhint="next" value="${clean(val)}" aria-label="${clean(r.f.code)} ${field}">`}</td>`;}).join('')}<td class="v464-term-rate" data-term-rate data-term-pick>${r.draft||r.queue||source.rate==null?'—':clean(money(source.rate))+(source.price_is_estimate?' ~':'')}</td><td class="milk-money-cell" data-term-price data-term-pick>${r.draft||r.queue||source.amount==null?'—':clean(money(source.amount))+(source.price_is_estimate?' ~':'')}</td></tr>`;
}
// This only changes presentation; the complete list remains available for draft validation.
function termDisplayRows(list,showFuture=termUI.showFuture){
 const today=dairyDay(),future=list.filter(r=>termUI.mode==='farmer'&&r.day>today&&r.locked&&!r.record&&!r.draft&&!r.queue&&!r.ack);
 const folded=new Set(future.map(r=>r.key));
 return {rows:showFuture?list:list.filter(r=>!folded.has(r.key)),futureDays:new Set(future.map(r=>r.day)).size};
}
function termOriginalText(row){
 if(!row?.record||(!termUI.drafts.has(row.key)&&termUI.activeKey!==row.key))return '';
 const original=row.record;
 return t('आधी','Before')+': '+milkDecimal(original.litres)+' L · FAT '+(milkDecimal(original.fat,true)||'—')+' · SNF '+(milkDecimal(original.snf,true)||'—');
}
function termUpdateOriginal(row){
 const host=$('#termOriginalValues');if(!host)return;
 const draft=row&&termUI.drafts.get(row.key);
 const changed=!!(draft&&row.record&&['litres','fat','snf'].some(field=>milkDecimal(draft[field]??'')!==milkDecimal(row.record[field]??'')));
 const old=row?.record?.pending_action==='DELETE'?t('रद्द करण्यासाठी तपासणी बाकी','Cancellation awaiting review'):changed?termOriginalText(row):'';host.textContent=old;host.hidden=!old;
}
function termMarkActiveRow(input){
 const row=input?.closest('tr');if(!row)return;
 row.classList.add('term-active-row');termUI.activeKey=row.dataset.termKey;
 for(const old of row.parentElement.querySelectorAll('.term-active-row'))if(old!==row)old.classList.remove('term-active-row');
}
function termFocusCell(input){
 if(!input||input.disabled)return;
 const row=input.closest('tr'),previous=document.activeElement?.closest?.('#compactTermRows tr');
 if(!termUI.v472Register){termUI.v472ReturnScroll=window.scrollY;termUI.v476ReturnCenter=termUI.center;termUI.v472Register=true;$('.compact-term-panel')?.classList.add('v472-register-open');window.scrollTo({top:0,behavior:'instant'});}
 const selected=termUI.visible?.get(row?.dataset.termKey);
 if(selected&&termUI.mode==='day'){
  const roll=$('#compactTermSearch'),center=$('#compactTermCenter');termUI.q=String(selected.f.code);
  if(roll)roll.value=termUI.q;
  if(center&&selected.f.center_id&&[...center.options].some(o=>o.value===String(selected.f.center_id))){termUI.center=String(selected.f.center_id);center.value=termUI.center;}
 }
 $('.compact-term-panel')?.classList.remove('v476-single-pick');
 const preview=$('#v476TermPick');if(preview)preview.hidden=true;
 $('.compact-term-panel')?.classList.remove('v472-register-searching');
 // Reveal the next actual input before focus; keyboard mode hides inactive rows.
 row?.classList.add('term-active-row');termUI.activeKey=row?.dataset.termKey;$('.compact-term-panel')?.classList.add('v471-active-editor');input.focus({preventScroll:true});
 if(document.activeElement===input){termMarkActiveRow(input);termUpdateFooter();}
 else if(row!==previous){row?.classList.remove('term-active-row');$('.compact-term-panel')?.classList.remove('v471-active-editor');}
}
function termPaintRows(){
 const table=$('#compactTermRows');if(!table||termUI.loading||termUI.loadFailed)return;
 const gridHost=$('#v486FarmerGrid'),gridOpen=termUI.mode==='farmer'&&!termUI.landing&&!!termUI.farmer;
 $('.compact-term-panel')?.classList.toggle('v486-farmer-grid-open',gridOpen);
 if(gridHost)gridHost.hidden=!gridOpen;
 if(gridOpen&&gridHost){v486OwnerGrid(gridHost);return;}
 v486OwnerProgress($('#v486TermProgress'),{start:termUI.day,end:termUI.day,shift:termUI.shift,center_id:Number(termUI.center)||null});
 const rollCounts=new Map();for(const f of termMasters(true,true)){const roll=String(f.code);rollCounts.set(roll,(rollCounts.get(roll)||0)+1);}
 termUI.duplicateRolls=new Set([...rollCounts].filter(([,n])=>n>1).map(([roll])=>roll));
 const list=termRowList(),display=termDisplayRows(list);
 const browse=display.rows.slice().sort((a,b)=>termUI.mode==='day'&&!termUI.q?Number(!!(b.record||b.draft||b.queue||b.ack))-Number(!!(a.record||a.draft||a.queue||a.ack)):0);
 const pageRows=browse;
 const panel=$('.compact-term-panel');panel?.classList.toggle('v472-register-open',!!termUI.v472Register);panel?.classList.toggle('v472-register-searching',!!termUI.q&&!termUI.activeKey);
 const pager=$('#v471TermPager');if(pager)pager.innerHTML='';
 if(panel&&!termUI.activeKey)panel.classList.remove('v471-active-editor');
 const context=$('#v472SelectedContext');if(context){const f=termMasters(true,true).find(x=>String(x.id)===termUI.farmer);context.textContent=(termUI.mode==='day'?termUI.day.split('-').reverse().join('/'):f?f.code+' · '+f.name:'')+' · '+(termUI.shift==='morning'?t('सकाळ','Morning'):t('संध्याकाळ','Evening'));}
 const editHistory=$('#v532PurchaseEdit');if(editHistory)editHistory.disabled=!browse.some(r=>r.record?.editable&&!r.locked&&!r.queue&&!r.ack);
 const count=$('#v472SelectedCount');if(count)count.textContent=browse.filter(r=>r.record||r.queue||r.ack).length+' / '+browse.length+' '+t('नोंदी','entries');
 const future=display.futureDays?`<tr class="term-future-summary"><td colspan="6"><button type="button" data-toggle-term-future aria-expanded="${termUI.showFuture}">${termUI.showFuture?'▾':'▸'} ${display.futureDays} ${t('पुढील दिवस','future days')} · ${termUI.showFuture?t('लपवा','Hide'):t('पहा','Show')}</button></td></tr>`:'';
 table.innerHTML=(pageRows.map(termRowMarkup).join('')+future)||`<tr><td colspan="6">${(termUI.q?t('शेतकरी उपलब्ध नाहीत','No farmers found'):t('नोंदी नाहीत. रोल नंबर शोधून नोंद करा.','No entries. Search a roll to add one.'))}</td></tr>`;
 termUI.visible=new Map(list.map(r=>[r.key,r]));
 const preview=$('#v476TermPick');
 const candidate=termUI.mode==='day'&&termUI.v472Register&&!termUI.activeKey&&termUI.q&&pageRows.length===1&&termSearchExact(termMasters(true),termUI.q).length===1?pageRows[0]:null;
 const pick=candidate&&!candidate.locked&&!candidate.queue&&!candidate.ack&&(!candidate.record||candidate.record.editable)&&(!candidate.draft||termDraftMatches(candidate.draft,candidate.record))?candidate:null;
 panel?.classList.toggle('v476-single-pick',!!pick);
 if(preview){preview.hidden=!pick;preview.textContent=pick?pick.f.name+(!termUI.center?' · '+centerLabel(pick.f.center_id):''):'';preview.dataset.key=pick?.key||'';}
 bindMilkQualityFields(table,'input[data-term-field=fat],input[data-term-field=snf]','termField');termUpdateFooter();termUpdateShiftProgress();requestAnimationFrame(ownerKeepFocusedVisible);
}
function termFocusKey(key){
 const row=termRowList(termUI.shift,true).find(r=>r.key===key);if(!row)return;
 if(termUI.mode==='day'){termUI.q=String(row.f.code);$('#compactTermSearch').value=termUI.q;$('#compactTermClear').hidden=false;}
 const browse=termDisplayRows(termRowList()).rows.filter(r=>termUI.mode==='farmer'||termUI.q||r.record||r.draft||r.queue||r.ack);
 termUI.page=Math.max(0,Math.floor(browse.findIndex(r=>r.key===key)/7));termPaintRows();
 termFocusCell($('#compactTermRows')?.querySelector(`[data-term-key="${key}"] input:not(:disabled)`));
}
function termEligibleDrafts(){
 const today=dairyDay();
 return [...termUI.drafts.values()].filter(d=>{
  if(d.date<state.ledgerStart||d.date>state.ledgerEnd||d.date>today||termRangeLocked(d.date)||!termDraftComplete(d)||termUI.errors.has(d.key)||termUI.queued.has(d.key)||termUI.acks.has(d.key))return false;
  const r=termUI.visible?.get(d.key);
  if(r&&(!termDraftMatches(d,r.record)||r.locked||(r.record&&!r.record.editable)))return false;
  if(d.record_id)return navigator.onLine!==false;
  const f=termUI.masterById?.get(Number(d.farmer_id));
  return !!f&&Number(d.center_id)===Number(f.center_id)&&d.roll===String(f.code);
 });
}
function termUpdateShiftProgress(){
 for(const b of $$('[data-term-shift]')){
  const label=b.dataset.termShift==='morning'?t('सकाळ','Morning'):t('संध्याकाळ','Evening');
  if(termUI.loading||termUI.loadFailed){b.textContent=label;continue;}
  const rows=termRowList(b.dataset.termShift,true),counts=new Map();
  for(const r of rows){if(r.day>dairyDay()&&!r.record&&!r.queue&&!r.ack)continue;const key=termUI.mode==='day'?r.f.id:r.day;const filled=!!(r.record||r.queue||r.ack||termDraftComplete(r.draft||{}));counts.set(key,(counts.get(key)??true)&&filled);}
  b.innerHTML=label+(counts.size?` <small>${[...counts.values()].filter(Boolean).length}/${counts.size}</small>`:'');
 }
}
function termRecentRows(row){
 const ordered=termRowList(termUI.shift,true),day=row?.day||termUI.day;
 const same=r=>(termUI.mode==='farmer'?r.day<=day:r.day===day)&&r.key!==row?.key;
 const items=ordered.filter(same).map(r=>{
  const remembered=(termUI.recentSaved||[]).find(x=>x.scope===termUI.scope&&x.key===r.key);
  const q=r.queue,ack=r.ack,record=r.record;
  if(!q&&!ack&&!record)return null;
  const source=q?{...q.body,local:true,request_id:q.id,canDelete:!q.retry_count&&!q.error&&!q.sync_attempted}:ack&&(!record||Number(ack.version)>Number(record.version))?{...ack,editable:!r.locked}:record;
  if(!source||source.litres==null&&source.quantity_litres==null&&remembered?.litres==null)return null;
  return {...remembered,...source,litres:source.litres??source.quantity_litres??remembered?.litres,fat:source.fat??remembered?.fat,snf:source.snf??remembered?.snf,
   local:!!q,editable:!q&&!r.locked&&source.editable!==false,request_id:q?.id||ack?.request_id||remembered?.request_id,
   day:r.day,code:r.f.code,name:r.f.name,key:r.key,
   recentRank:remembered?(termUI.recentSaved.indexOf(remembered)+1):0};
 }).filter(Boolean);
 return items.sort((a,b)=>b.recentRank-a.recentRank||Number(b.id||0)-Number(a.id||0)).slice(0,2).map(r=>termUI.mode==='farmer'?{...r,code:'',name:r.day.slice(8)+'/'+r.day.slice(5,7)}:r);
}
function termRegisterHistory(row){
 return flowingRegisterMarkup(termRecentRows(row),{animate:termUI.recentSaved?.at(-1)?.request_id});
}
function termUpdateFooter(){
 if(!$('#termSaveNext'))return;
 const drafts=[...termUI.drafts.values()].filter(d=>d.date>=state.ledgerStart&&d.date<=state.ledgerEnd);
 const notes=[];
 if(termUI.errors.size)notes.push(t('काही मसुदे जतन झाले नाहीत','Some drafts need attention'));
 else if(drafts.some(d=>d.key!==termUI.activeKey||!termDraftComplete(d)))notes.push(t('इतर मसुदे फोनवर जतन आहेत','Other drafts saved on this phone'));
 if(termUI.mode==='day'&&termUI.day>dairyDay())notes.push(t('पुढील तारीख · नोंद बंद','Future date · locked'));
 if(termUI.cached||termUI.masterCached)notes.push(t('जतन केलेली माहिती','Cached data'));
 $('#compactTermStatus').textContent=notes.join(' · ');
 const footer=$('.compact-term-footer');if(footer)footer.classList.toggle('term-no-drafts',!drafts.length&&!notes.length);
 const single=$('#termSaveNext');if(single)single.disabled=!!(!termUI.activeKey||termUI.saving||termUI.loading||termUI.loadFailed);
 const cancel=$('#termCancelSelected'),row=termUI.visible?.get(termUI.activeKey);
 if(cancel){cancel.hidden=!(row?.record?.editable&&!row.locked&&!row.queue&&!row.ack&&!termUI.drafts.has(row.key));cancel.disabled=termUI.saving||termUI.loading||termUI.loadFailed||termUI.cached||navigator.onLine===false;}
}
const termPriceTimers=new Map();
function termPricePreview(row){
 const key=row.key,tr=$('#compactTermRows')?.querySelector(`[data-term-key="${key}"]`),host=tr?.querySelector('[data-term-price]');
 if(!host)return;
 const rate=tr.querySelector('[data-term-rate]');
 const paint=(r,a,estimated=false)=>{if(rate)rate.textContent=r==null?'—':money(r)+(estimated?' ~':'');host.textContent=a==null?'—':money(a)+(estimated?' ~':'');};
 clearTimeout(termPriceTimers.get(key));paint(null,null);
 const draft=termUI.drafts.get(key),scope=termUI.scope;
 if(!draft){paint(row.record?.rate,row.record?.amount,row.record?.price_is_estimate);return;}
 if(!termDraftComplete(draft)||termDeleteDraft(draft))return;
 const values={litres:draft.litres,fat:draft.fat,snf:draft.snf};
 const local=ownerLocalQuote({farmer_id:row.f.id,milk_type:row.type,collection_date:row.day,...values},row.record?.quality_approved?(row.record.pricing_basis||null):undefined);
 if(local){paint(local.rate_per_litre,local.amount,true);return;}
 if(navigator.onLine===false){host.textContent=t('दर पडताळणी बाकी','Rate verification pending');return;}
 const timer=setTimeout(async()=>{
  try{
   const result=row.record?.quality_approved?await post('/api/v3/owner/term-ledger/milk/'+row.record.id+'/preview',{expected_version:row.record.version,...values}):await post('/api/rate-charts/preview',{farmer_id:row.f.id,milk_type:row.type,collection_date:row.day,quantity:values.litres,fat:values.fat,snf:values.snf});
   if(termUI.scope===scope&&termUI.drafts.get(key)===draft&&host.isConnected)paint(result.rate_per_litre,result.amount,true);
  }catch(e){if(host.isConnected&&termUI.drafts.get(key)===draft)paint(null,null)}
  finally{if(termPriceTimers.get(key)===timer)termPriceTimers.delete(key);}
 },300);termPriceTimers.set(key,timer);
}
function termPersistDraft(row,field,val){
 const key=row.key,record=row.record,hadDraft=termUI.drafts.has(key),before=termDraftComplete(termUI.drafts.get(key)||{});
 let d=termUI.drafts.get(key)||{key,id:milkRequestId(),farmer_id:row.f.id,center_id:row.f.center_id,roll:String(row.f.code),date:row.day,shift:row.shift||termUI.shift,milk_type:row.type,litres:record?.litres??'',fat:record?.fat??'',snf:record?.snf??'',...(record?{record_id:record.id,expected_version:record.version,priced:record.quality_approved}: {})};
 d={...d,[field]:val};const scope=termUI.scope,store=window.DairyAIOwnerOffline;
 const clear=record?['litres','fat','snf'].every(k=>String(d[k]??'')===String(record[k]??'')||(d[k]!==''&&record[k]!=null&&Number(d[k])===Number(record[k]))):!['litres','fat','snf'].some(k=>d[k]!=='');
 if(clear)termUI.drafts.delete(key);else termUI.drafts.set(key,d);
 const operation=(termUI.writes.get(key)||Promise.resolve()).catch(()=>{}).then(()=>store.draftWrite(scope,key,clear?null:d));
 termUI.writes.set(key,operation);
 operation.then(()=>{if(termUI.scope===scope&&termUI.writes.get(key)===operation){termUI.errors.delete(key);termUI.writes.delete(key);termUpdateFooter();if(hadDraft===clear)void ownerQueueStatus();}},()=>{if(termUI.scope===scope&&termUI.writes.get(key)===operation){termUI.errors.set(key,true);termUI.writes.delete(key);termUpdateFooter();}});
 const status=$('#compactTermRows')?.querySelector(`[data-term-key="${key}"] .term-row-status`);
 if(status)status.textContent=clear?'':t('मसुदा','Draft');
 termUpdateFooter();if(before!==(!clear&&termDraftComplete(d)))termUpdateShiftProgress();
}
async function termSaveComplete(onlyKey,cancelConfirmed=false){
 if((!onlyKey&&termUI.mode!=='farmer')||termUI.saving||termUI.loading||termUI.loadFailed)return;
 const selected=()=>termEligibleDrafts().filter(d=>onlyKey?d.key===onlyKey:String(d.farmer_id)===String(termUI.farmer));
 if(onlyKey&&!selected().length){toast(t('पूर्ण नोंद तपासा','Check the complete entry'),true);return;}
 if(!cancelConfirmed&&selected().some(termDeleteDraft)&&!confirm(t('शून्य लिटरच्या नोंदी रद्द करायच्या?','Cancel entries with zero litres?')))return;
 termUI.saving=true;termUpdateFooter();const scope=termUI.scope;let refresh=false,savedKey=false;
 const controls=$$('.compact-term-panel input,.compact-term-panel select,.compact-term-panel button').filter(x=>!x.disabled);controls.forEach(x=>x.disabled=true);
 try{
  await Promise.allSettled([...termUI.writes.values()]);
  let local=0,corrected=0,failed=0,firstError='';
  for(const d of selected()){
   if(scope!==ownerOfflineScope())break;
   try{
    if(d.record_id){
     const record=termUI.visible?.get(d.key)?.record;const direct=!!(v504FarmerAccount()&&state.session.role==='OWNER'&&record?.state==='SENT'&&record.quality_approved&&!record.pending_action);
     const out=await put('/api/v3/owner/term-ledger/milk/'+d.record_id,{expected_version:d.expected_version,litres:d.litres,fat:d.fat||null,snf:d.snf||null,reason:'Register correction',stage_for_review:!direct,preserve_pending:true,quality_policy:515});
     // Do not delete the local draft until an acknowledged correction.
     await window.DairyAIOwnerOffline.draftWrite(scope,d.key,null);
     if(scope!==ownerOfflineScope())break;
     if(out.deleted){recentOwnerCache.clear();termUI.selectionCache?.clear();termUI.rows=termUI.rows.filter(r=>r.id!==d.record_id);termUI.recentSaved=(termUI.recentSaved||[]).filter(r=>r.key!==d.key);refresh=true;}else{termUI.rows=termUI.rows.map(r=>r.id===d.record_id?out.row:r);patchRecentAfterCommit(out.row);termRememberSaved(d,out.row,false);}
     corrected++;
    }else{
     const body={submission_mode:'REVIEW',roll:d.roll,expected_farmer_id:d.farmer_id,center_id:d.center_id,...(['litres','fat','snf'].every(k=>/^\d+(?:\.\d)?$/.test(String(d[k])))?{input_precision:1}:{}),collection_date:d.date,shift:d.shift,milk_type:d.milk_type,quantity_litres:d.litres,fat:d.fat||null,snf:d.snf||null,client_request_id:d.id};
     await ownerDurablePost('/api/v3/owner/workflow/manual',body,d.key);
     if(scope!==ownerOfflineScope())break;
     if(!termUI.acks.has(d.key))termUI.queued.set(d.key,{id:d.id,body});local++;termRememberSaved(d,null,true);
    }
    termUI.drafts.delete(d.key);termUI.errors.delete(d.key);savedKey=true;
   }catch(e){failed++;if(failed===1)firstError=e.message;if(e.status===409||d.record_id){termUI.selectionCache?.clear();refresh=true;}}
  }
  if(scope===ownerOfflineScope()&&failed)toast(`${failed} ${t('नोंदी जतन झाल्या नाहीत','entries not saved')}: ${firstError}`,true);
 }finally{if(termUI.scope===scope){termUI.saving=false;void ownerQueueStatus();controls.forEach(x=>x.disabled=false);if($('#compactTermRows')){if(refresh)await termLoadSelection(true);else{termPaintRows();termUpdateNav();}}}}
 return savedKey;
}
function termRememberSaved(d,record,local){
 const f=termUI.masterById?.get(Number(d.farmer_id));const row={...record,scope:termUI.scope,key:d.key,request_id:d.id,farmerId:d.farmer_id,centerId:d.center_id,day:d.date,shift:d.shift,name:f?.name||d.roll,code:d.roll,litres:d.litres,fat:d.fat,snf:d.snf,amount:record?.amount??null,rate:record?.rate??null,local};
 termUI.recentSaved=[...(termUI.recentSaved||[]).filter(r=>r.key!==d.key),row].slice(-40);
}
async function termCancelSelected(){
 const key=termUI.activeKey,row=termUI.visible?.get(key);
 if(termUI.saving||termUI.loading||termUI.loadFailed||termUI.cached||navigator.onLine===false||!row?.record?.editable||row.locked||row.queue||row.ack||termUI.drafts.has(key))return;
 if(v486MilkPending(row.record))return v486DeleteMilk(row.record.id,row.record.version);
 if(!confirm(t('ही दूध खरेदी नोंद रद्द करायची?','Cancel this milk purchase entry?')))return;
 termPersistDraft(row,'litres','0');
 await Promise.allSettled([termUI.writes.get(key)]);
 await termSaveComplete(key,true);
}
async function termSaveNextEntry(){
 if(termUI.saving)return;const key=termUI.activeKey,row=termUI.visible?.get(key);if(!row)return;const rows=termRowList(),pos=rows.findIndex(r=>r.key===key);const next=rows.slice(pos+1).find(r=>!r.locked&&!r.queue&&!r.ack&&(!r.record||r.record.editable)&&(!r.draft||termDraftMatches(r.draft,r.record)));
 // The pointer handler keeps the keyboard open; explicitly finish the active
 // row before taking its durable snapshot (including a trailing decimal point).
 const tr=$('#compactTermRows')?.querySelector(`[data-term-key="${key}"]`);
 tr?.querySelectorAll('input[data-term-field]').forEach(input=>window.DairyAIMilkDecimal?.finalize(input));
 if(!termUI.drafts.has(key)&&!row.record){toast(t('लिटर, FAT व SNF भरा','Enter litres, FAT and SNF'),true);return;}
 if(termUI.drafts.has(key)){await Promise.allSettled([termUI.writes.get(key)]);if(!termEligibleDrafts().some(d=>d.key===key)){toast(t('पूर्ण नोंद तपासा','Check the complete entry'),true);return;}if(!await termSaveComplete(key)){termFocusCell($('#compactTermRows')?.querySelector(`[data-term-key="${key}"] input:not(:disabled)`));return;}}
 if(termUI.mode==='farmer'&&next)termFocusKey(next.key);
 else{document.activeElement?.blur();termUI.activeKey=null;termUI.q='';termUI.page=0;$('#compactTermSearch').value='';$('#compactTermClear').hidden=true;termPaintRows();$('#compactTermSearch').focus({preventScroll:true});ownerKeepFocusedVisible();}

}
async function termLoadSelection(force=false){
 const seq=++termUI.seq,scope=termUI.scope,host=$('#compactTermRows');if(!host)return;
 const revision=ownerDataRevision,token=state.token,store=window.DairyAIOwnerOffline;
 const current=()=>seq===termUI.seq&&scope===ownerOfflineScope()&&token===state.token&&host.isConnected&&state.page==='check'&&state.workflowStage==='TERM';
 const args=termUI.mode==='day'?{start:termUI.day,end:termUI.day}:{start:state.ledgerStart,end:state.ledgerEnd,farmer_id:Number(termUI.farmer)};
 const cacheKey='/api/v3/owner/term-ledger/milk?'+qs(args)+'&__local_complete=1';
 const sameSelection=termUI.loadedSelection===cacheKey;
 // A date/farmer change must not expose the previous selection's editable rows.
 if(!sameSelection){
  termUI.loading=true;termUI.loadFailed=false;termUI.loadedSelection=null;termUI.visible=new Map();termUI.rows=[];
  host.innerHTML=`<tr><td colspan="6">${t('नोंदी येत आहेत…','Loading entries…')}</td></tr>`;const grid=$('#v486FarmerGrid');if(grid){grid.innerHTML=t('नोंदी येत आहेत…','Loading entries…');grid._v486grid=null;}termUpdateFooter();termUpdateShiftProgress();
 }
 const [snapshot,outbox]=await Promise.all([ownerSnapshot(scope,cacheKey),store.queueAndAcks(scope).catch(()=>null)]);
 if(!current())return;
 if(sameSelection&&(termUI.saving||document.activeElement?.matches?.('#compactTermRows input'))){schedulePendingRefresh();return;}
 // A second tab may have synchronized entries while this tab remained open.
 // Refresh the outbox and receipt overlays together before painting a selection.
 if(outbox){termUI.acks=new Map(outbox.receipts.map(r=>{const {key,ack}=termAckValue(r.operation,r.record);return [key,ack];}));
 termUI.queued=new Map(outbox.queue.filter(r=>r.path==='/api/v3/owner/workflow/manual'&&!termUI.acks.has(termQueueKey(r.body))).map(r=>[termQueueKey(r.body),r]));}
 termUI.loading=true;termUI.loadFailed=false;termUI.cached=false;termUI.rows=[];termUI.visible=new Map();
 termUpdateShiftProgress();
 if(!args.farmer_id&&termUI.mode==='farmer'){termUI.loadedSelection=cacheKey;termUI.loading=false;termPaintRows();return;}
 if(snapshot&&Array.isArray(snapshot.value?.rows)){
  termUI.rows=snapshot.value.rows;termUI.loadedSelection=cacheKey;termUI.cached=true;termUI.loading=false;termPaintRows();termUpdateNav();
  const unreconciled=[...termUI.acks].some(([key,ack])=>{
   const [farmer,date]=key.split('|');
   return date>=args.start&&date<=args.end&&(!args.farmer_id||Number(farmer)===args.farmer_id)&&
    !termUI.rows.some(r=>r.id===ack.id&&Number(r.version)>=Number(ack.version));
  });
  if(navigator.onLine===false||(!force&&!unreconciled&&ownerSnapshotFresh(snapshot,OWNER_TERM_TTL)))return;
 }else{
  host.innerHTML=`<tr><td colspan="6">${t('नोंदी येत आहेत…','Loading entries…')}</td></tr>`;termUpdateFooter();
 }
 try{
  const persistentRevision=await store.revision(scope).catch(()=>undefined);
  const rows=[];let offset=0;
  while(offset!==null){
   const page=await api('/api/v3/owner/term-ledger/milk?'+qs({...args,limit:100,offset}),'GET',null,{fresh:navigator.onLine!==false,persist:false});
   if(!current())return;
   rows.push(...page.rows);offset=page.next_offset;
  }
  if(!current())return;
  const online=navigator.onLine!==false;
  const unchanged=revision===ownerDataRevision&&(persistentRevision===undefined||persistentRevision===await store.revision(scope).catch(()=>-1));
  if(!current())return;
  // A later mutation invalidates an in-flight multi-page snapshot. Never store
  // it as fresh or clear acknowledgement overlays on the strength of it.
  if(online&&unchanged){
   const saved=await store.put(scope,cacheKey,{rows},persistentRevision).catch(()=>false);
   if(!current())return;
   if(revision!==ownerDataRevision||(persistentRevision!==undefined&&persistentRevision!==await store.revision(scope).catch(()=>-1))){
    if(current()&&!snapshot){termUI.rows=rows;termUI.loadedSelection=cacheKey;termUI.loading=false;termUI.cached=true;termPaintRows();termUpdateNav();}
    schedulePendingRefresh();return;
   }
   if(!current())return;
   const retired=[];
   for(const r of rows){
    const key=termEntryKey(r),ack=termUI.acks.get(key);
    if(saved&&ack&&Number(r.id)===Number(ack.id)&&Number(r.version)>=Number(ack.version)){retired.push(ack.request_id);termUI.acks.delete(key);}
   }
   await store.ackRetire(scope,retired.filter(Boolean)).catch(()=>{});
   if(!current())return;
  }else if(online&&snapshot){schedulePendingRefresh();return;}
  // Don't replace the active input or reset a save in progress. Drafts are
  // durable; reconcile again after the user leaves the input.
  if(termUI.saving||document.activeElement?.matches?.('#compactTermRows input')){
   termUI.cached=true;termUI.loading=false;termUpdateFooter();schedulePendingRefresh();return;
  }
  termUI.rows=rows;termUI.loadedSelection=cacheKey;termUI.loading=false;termUI.cached=!online||!unchanged;termPaintRows();termUpdateNav();
  if(online&&!unchanged)schedulePendingRefresh();
 }catch(e){
  if(!current())return;
  termUI.loading=false;
  if(snapshot&&ownerTemporaryReadError(e)){termUI.cached=true;termUpdateFooter();return;}
  termUI.loadFailed=true;host.innerHTML=`<tr><td colspan="6">${clean(e.message)}</td></tr>`;termUpdateFooter();
 }
}
function termChooseFarmerOptions(){
 const selectEl=$('#compactTermFarmer');if(!selectEl)return;
 const farmers=termMasters(true),account=v504FarmerAccount();
 if(account){termUI.farmer=String(account.id);if(!farmers.some(f=>Number(f.id)===account.id))farmers.unshift({id:account.id,code:account.code,name:account.name});}
 else if(!farmers.some(f=>String(f.id)===termUI.farmer))termUI.farmer=String(farmers[0]?.id||'');
 selectEl.innerHTML=farmers.map(f=>`<option value="${f.id}" ${String(f.id)===termUI.farmer?'selected':''}>${clean(f.code)} · ${clean(f.name)}${!termUI.center&&termUI.duplicateRolls?.has(String(f.code))?' · '+clean(centerLabel(f.center_id)):''}</option>`).join('');
}
function termUpdateNav(){
 if(!$('#compactTermPrev'))return;
 const dayMode=termUI.mode==='day',farmers=termMasters(),index=farmers.findIndex(f=>String(f.id)===termUI.farmer);
 $('#compactTermPrev').disabled=dayMode?!termUI.day:index<=0;
 $('#compactTermNext').disabled=dayMode?termUI.day>=dairyDay():index<0||index>=farmers.length-1;
 $$('[data-term-shift]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.termShift===termUI.shift)));
}
// Date-wise editing can navigate earlier terms directly. Reload that term's
// locked periods before any editing, rather than reusing the current term's locks.
function termSelectDay(day){
 if(termUI.saving||!validCalendarDate(day)||day>dairyDay())return false;
 termUI.day=day;termUI.page=0;termUI.activeKey=null;
 if(day<state.ledgerStart||day>state.ledgerEnd){
  termUI.loadedSelection=null;
  const period=termFor(day);state.ledgerStart=period.start;state.ledgerEnd=period.end;
  void go('check');return true;
 }
 $('#compactTermDay').value=day;termUpdateNav();void termLoadSelection();return true;
}
function termMove(delta){
 if(termUI.saving)return;
 if(termUI.mode==='day'){
  if(!validCalendarDate(termUI.day))return;
  const day=new Date(termUI.day+'T12:00:00Z');day.setUTCDate(day.getUTCDate()+delta);
  termSelectDay(day.toISOString().slice(0,10));return;
 }
 const farmers=termMasters(true),next=farmers[farmers.findIndex(f=>String(f.id)===termUI.farmer)+delta];if(!next)return;
 termUI.farmer=String(next.id);$('#compactTermFarmer').value=termUI.farmer;$('#compactTermSearch').value='';$('#compactTermClear').hidden=true;
 termUpdateNav();void termLoadSelection();
}
async function termLedgerPage(){
 const scope=ownerOfflineScope(),start=state.ledgerStart,end=state.ledgerEnd,seq=++termUI.seq;
 if(termUI.scope!==scope){Object.assign(termUI,{scope,mode:'day',day:'',shift:'morning',center:'',farmer:'',q:'',showFuture:false,loadedSelection:null,recentSaved:[],activeKey:null,drafts:new Map(),queued:new Map(),acks:new Map(),writes:new Map(),errors:new Map(),selectionCache:new Map()});}
 const store=window.DairyAIOwnerOffline;
 const lockedPath='/api/v3/owner/term-ledger/locked?'+qs({start,end});
 const [locked,drafts,{queue,receipts},customers,centers]=await Promise.all([
  ownerDisplayRead(lockedPath,OWNER_TERM_TTL),store.draftList(scope),store.queueAndAcks(scope),
  ownerDisplayRead('/api/customers',OWNER_MASTER_TTL),ownerDisplayRead('/api/v3/centers',OWNER_MASTER_TTL)]);
 if(seq!==termUI.seq||scope!==ownerOfflineScope()||state.page!=='check'||state.workflowStage!=='TERM')return;
 state.customers=customers.value;state.centers=centers.value.centers||[];
 termUI.masterCached=locked.cached||customers.cached||centers.cached;
 termUI.locked=locked.value.periods;termUI.masterById=new Map(state.customers.map(f=>[Number(f.id),f]));const rolls=new Set();termUI.duplicateRolls=new Set();for(const f of state.customers){const code=String(f.code);if(rolls.has(code))termUI.duplicateRolls.add(code);rolls.add(code);}for(const key of termUI.drafts.keys())if(!termUI.writes.has(key)&&!termUI.errors.has(key)&&!drafts.some(d=>d.key===key))termUI.drafts.delete(key);for(const d of drafts)if(!termUI.writes.has(d.key)&&!termUI.errors.has(d.key))termUI.drafts.set(d.key,d);
 for(const receipt of receipts){const {key,ack}=termAckValue(receipt.operation,receipt.record);termUI.acks.set(key,ack);}
 termUI.queued=new Map(queue.filter(r=>r.path==='/api/v3/owner/workflow/manual'&&!termUI.acks.has(termQueueKey(r.body))).map(r=>[termQueueKey(r.body),r]));
 termUI.v496Warnings=[];
 const recoveryKey=state.termOpenEntry?.recoveryKey;
 if(state.termOpenEntry){termUI.landing=false;const e=state.termOpenEntry;if(v504FarmerAccount()){e.center=String(termUI.masterById.get(Number(e.farmer))?.center_id??e.center??'');}Object.assign(termUI,{mode:'farmer',farmer:e.farmer,day:e.day,shift:e.shift,center:e.center,q:'',page:Math.max(0,Math.floor(termDates(start,end).indexOf(e.day)/7))});state.termOpenEntry=null;}
 if(!termUI.day||termUI.day<start||termUI.day>end)termUI.day=dairyDay()>=start&&dairyDay()<=end?dairyDay():end<dairyDay()?end:start;
 $('#view').innerHTML=`${v504FarmerAccount()?v504AccountHeader():milkTabs('term')+v496ReturnLink()}<section class="panel compact-term-panel ${v504FarmerAccount()?'':'v524-owner-history'}" data-term-view="${termUI.mode}">
 <div id="v486TermProgress"></div><div id="v471HistoryLanding" hidden></div><div class="v472-selected-bar"><button type="button" id="v471HistoryBack" class="btn outline" hidden>‹ ${t('सर्व नोंदी','All records')}</button><strong id="v472SelectedContext"></strong></div><div class="v472-selected-summary"><b id="v472SelectedCount"></b><button type="button" id="v532PurchaseEdit" class="btn outline v532-purchase-edit">${dairyNavIcon('pencil')} Edit</button><button type="button" id="v472OpenRegister" class="btn primary">${dairyNavIcon('register-pen')} ${t('नोंदवही','Register')} →</button></div><div class="v472-register-toolbar"><button type="button" id="v472BackToList" class="btn outline">‹ ${t('नोंदी','Entries')}</button><strong>${t('दूध नोंदवही','Milk register')}</strong></div>
 <div class="term-register-controls"><div class="term-topline"><details class="term-filter"><summary>${clean(compactTermLabel({start,end}))}</summary>
 <div class="compact-term-range">${input('ledgerFrom',t('पासून','From'),start,'date')}${input('ledgerTo',t('पर्यंत','To'),end,'date')}</div><p id="ledgerRangeError" class="date-range-error" hidden></p></details>
 <nav class="compact-term-modes" aria-label="${t('नोंद पद्धत','Entry view')}"><button type="button" data-term-mode="day" aria-pressed="${termUI.mode==='day'}" aria-label="${t('दिनांकानुसार','By date')}">${v524FilterIcon('term')}${t('दिनांक','Date')}</button><button type="button" data-term-mode="farmer" aria-pressed="${termUI.mode==='farmer'}" aria-label="${t('शेतकऱ्यानुसार','By farmer')}">${v524FilterIcon('farmer')}${t('शेतकरी','Farmer')}</button></nav></div>
 <div class="term-session-line"><div class="term-navigation"><button type="button" id="compactTermPrev" aria-label="${t('मागील','Previous')}">‹</button><div id="compactTermDayWrap"><input type="date" id="compactTermDay" aria-label="${t('दिनांक','Date')}" value="${termUI.day}" max="${dairyDay()}"></div><div id="compactTermFarmerWrap"><select id="compactTermFarmer" aria-label="${t('शेतकरी','Farmer')}"></select></div><button type="button" id="compactTermNext" aria-label="${t('पुढील','Next')}">›</button></div>
 <div class="term-shifts"><button type="button" data-term-shift="morning">${t('सकाळ','Morning')}</button><button type="button" data-term-shift="evening">${t('संध्याकाळ','Evening')}</button></div></div>
 <div id="termRegisterHistory" class="dai-live-register v456-edit-history" hidden></div>
 <div class="term-search-line quick-identity"><label class="field v476-roll-field"><span>${t('रोल','Roll')}</span><input type="text" id="compactTermSearch" aria-label="${t('रोल / नाव शोधा','Roll / name')}" placeholder="" value="${clean(termUI.q)}" enterkeyhint="next" inputmode="numeric" data-marathi-phonetic="off" autocomplete="off"></label><button type="button" id="compactTermClear" aria-label="${t('शोध काढा','Clear search')}" hidden>×</button><label class="field v476-center-field"><span>${t('केंद्र','Centre')}</span><select id="compactTermCenter" aria-label="${t('केंद्र','Centre')}"><option value="">${t('सर्व केंद्रे','All centres')}</option>${state.centers.map(c=>`<option value="${Number(c.id)}" ${String(c.id)===termUI.center?'selected':''}>${clean(c.name)}</option>`).join('')}</select></label></div>
 <button type="button" class="v476-name-preview" id="v476TermPick" hidden></button></div><div class="term-edit-heading" hidden><div class="term-edit-identity"><div id="termEditContext" hidden></div><div id="termOriginalValues" hidden></div></div><button type="button" id="termEditDone" aria-label="${t('नोंदवहीकडे परत','Back to register')}">${t('नोंदवही','Register')}</button></div><div class="v476-empty-editor" aria-label="${t('दूध नोंद','Milk entry')}"><label class="field"><span>${t('लिटर','Litres')}</span><input disabled inputmode="decimal"></label><label class="field"><span>FAT</span><input disabled inputmode="decimal"></label><label class="field"><span>SNF</span><input disabled inputmode="decimal"></label></div><div class="compact-term-scroll"><table class="compact-term-table"><thead><tr><th id="compactTermPersonHead"></th><th>${t('लिटर','Litres')}</th><th>FAT</th><th>SNF</th><th>${t('दर ₹/लि.','Rate ₹/L')}</th><th>${t('रक्कम','Amount')} ₹</th></tr></thead><tbody id="compactTermRows"></tbody></table></div><div id="v471TermPager" class="v471-pager"></div>
 <div class="compact-term-footer"><div class="term-keyboard-nav" hidden><button type="button" id="termEditPrev" aria-label="${t('मागील नोंद','Previous entry')}">‹</button><button type="button" id="termEditNext" aria-label="${t('पुढील नोंद','Next entry')}">›</button></div><span id="compactTermStatus" role="status"></span><button type="button" id="termSaveNext" class="btn primary" hidden>${t('जतन व पुढे','Save & next')} →</button><button type="button" id="termCancelSelected" class="btn outline" hidden>${t('नोंद रद्द करा','Cancel entry')}</button></div><div id="v486FarmerGrid" hidden></div></section>`;
 const showLanding=()=>{
 const landing=$('#v471HistoryLanding');if(!landing)return;
 const panel=$('.compact-term-panel');
 panel.classList.toggle('v471-history-landing',!!termUI.landing);landing.hidden=!termUI.landing;if(termUI.landing){termUI.v472Register=false;termUI.activeKey=null;panel.classList.remove('v472-register-open','v471-active-editor');}$('#v471HistoryBack').hidden=!!termUI.landing;
 if(!termUI.landing)return;
 panel.classList.remove('v486-farmer-grid-open');$('#v486FarmerGrid').hidden=true;v486OwnerProgress($('#v486TermProgress'),{start,end,center_id:Number(termUI.center)||null});
 const mode=termUI.landingMode||'day',q=termUI.landingQuery||'';
 const warningRows=termUI.v496Warnings||[];
 const warns=(day,shift)=>warningRows.filter(r=>r.date===day&&r.shift===shift).length;
 const items=mode==='day'?termDates(start,end).filter(d=>d<=dairyDay()).reverse():termMasters(true).filter(f=>termSearchMatches(f,termSearchText(q)));
 const pages=1;termUI.landingPage=0;
 const itemMarkup=items.map(item=>mode==='day'?`<div class="v471-history-row"><strong>${clean(item.split('-').reverse().join('/'))}</strong><button data-history-day="${item}" data-history-shift="morning" class="${warns(item,'morning')?'v496-vague-cell':''}">${t('सकाळ','Morning')}${warns(item,'morning')?' ⚠ '+warns(item,'morning'):''}</button><button data-history-day="${item}" data-history-shift="evening" class="${warns(item,'evening')?'v496-vague-cell':''}">${t('संध्याकाळ','Evening')}${warns(item,'evening')?' ⚠ '+warns(item,'evening'):''}</button></div>`:`<button class="v471-history-farmer ${warningRows.some(r=>r.farmer_id===item.id)?'v496-vague-row':''}" data-history-farmer="${item.id}"><b>${clean(item.code)} · ${clean(item.name)}</b><small>${clean(centerLabel(item.center_id))}</small> ›</button>`).join('');
 landing.innerHTML=`<div class="compact-term-modes"><button data-landing-mode="day" aria-pressed="${mode==='day'}">${v524FilterIcon('term')}${t('दिनांकानुसार','By date')}</button><button data-landing-mode="farmer" aria-pressed="${mode==='farmer'}">${v524FilterIcon('farmer')}${t('शेतकऱ्यानुसार','By farmer')}</button></div><div class="v471-history-range"><input type="date" id="v471HistoryFrom" value="${start}"><input type="date" id="v471HistoryTo" value="${end}"></div>${v496WarningNotice(termUI.v496Warnings)}${warningRows.length?`<details class="v496-warning-list"><summary>${t('असामान्य नोंदी पहा','View unusual entries')}</summary>${warningRows.map(r=>`<button class="v496-warning-row" data-history-farmer="${Number(r.farmer_id)}"><b>${clean(r.code+' · '+r.name)}</b><small>${clean(r.date)} · ${saleShiftLabel(r.shift)} · ${clean(r.quantity)} लि. · ${v496WarningLabel(r.fields)}</small></button>`).join('')}</details>`:''}${mode==='farmer'?`<input id="v471HistorySearch" type="search" placeholder="${t('रोल / नाव / केंद्र','Roll / name / centre')}" value="${clean(q)}">`:''}<div class="v471-history-list">${itemMarkup||empty()}</div><div class="v471-pager" hidden><button data-landing-step="-1" ${termUI.landingPage===0?'disabled':''}>‹</button><span>${termUI.landingPage+1} / ${pages}</span><button data-landing-step="1" ${termUI.landingPage>=pages-1?'disabled':''}>›</button></div>`;
 landing.onclick=e=>{
 const m=e.target.closest('[data-landing-mode]'),step=e.target.closest('[data-landing-step]'),day=e.target.closest('[data-history-day]'),f=e.target.closest('[data-history-farmer]');
 if(m){termUI.landingMode=m.dataset.landingMode;termUI.landingPage=0;showLanding();}
 if(step&&!step.disabled){termUI.landingPage+=Number(step.dataset.landingStep);showLanding();}
 if(day||f){termUI.v472Register=false;termUI.activeKey=null;termUI.center='';termUI.landing=false;termUI.mode=day?'day':'farmer';termUI.page=0;termUI.q='';$('#compactTermSearch').value='';if(day){termUI.shift=day.dataset.historyShift;termUI.day=day.dataset.historyDay;$('#compactTermDay').value=termUI.day;}else termUI.farmer=f.dataset.historyFarmer;showLanding();updateMode();v521EnterOwnerRoute('forward');void termLoadSelection();}
 };
 const search=$('#v471HistorySearch');if(search)search.oninput=e=>{termUI.landingQuery=e.target.value;termUI.landingPage=0;const pos=e.target.selectionStart;showLanding();$('#v471HistorySearch')?.focus({preventScroll:true});$('#v471HistorySearch')?.setSelectionRange(pos,pos);};
 for(const id of ['v471HistoryFrom','v471HistoryTo'])$('#'+id).onchange=()=>{const a=value('v471HistoryFrom'),b=value('v471HistoryTo');if(validCalendarDate(a)&&validCalendarDate(b)&&a<=b&&(Date.parse(b)-Date.parse(a))/86400000<=34){state.ledgerStart=a;state.ledgerEnd=b;termUI.landingPage=0;void go('check');}else toast(t('योग्य तारीख निवडा','Select a valid range'),true);};
 };
 $('#v471HistoryBack').onclick=()=>{termUI.landing=true;termUI.landingMode=termUI.mode;termUI.landingPage=0;showLanding();};
 const editHistory=$('#v532PurchaseEdit');if(editHistory)editHistory.onclick=()=>{const row=termRowList().find(r=>r.record?.editable&&!r.locked&&!r.queue&&!r.ack);if(row)termFocusKey(row.key);};
 $('#v472OpenRegister').onclick=()=>{if(termUI.mode==='farmer'){const first=termRowList().find(r=>!r.locked&&!r.queue&&!r.ack&&(!r.record||r.record.editable));if(first){termFocusKey(first.key);return;}}termUI.v472ReturnScroll=window.scrollY;termUI.v476ReturnCenter=termUI.center;termUI.v472Register=true;termUI.activeKey=null;termUI.q='';if(!termUI.center&&state.centers.length===1){termUI.center=String(state.centers[0].id);$('#compactTermCenter').value=termUI.center;}$('.compact-term-panel')?.classList.add('v472-register-open');$('#compactTermSearch').value='';termPaintRows();window.scrollTo({top:0,behavior:'instant'});$('#compactTermSearch').focus({preventScroll:true});ownerKeepFocusedVisible();v521EnterOwnerRoute('forward');};
 const backToList=()=>{document.activeElement?.blur();termUI.v472Register=false;termUI.activeKey=null;$('.compact-term-panel')?.classList.remove('v472-register-open','v471-active-editor','v472-register-searching','v476-single-pick');termUI.center=termUI.v476ReturnCenter??termUI.center;$('#compactTermCenter').value=termUI.center;termUI.q='';$('#compactTermSearch').value='';$('#compactTermClear').hidden=true;termPaintRows();ownerKeepFocusedVisible();$('#shell')?.classList.remove('owner-term-edit','owner-term-search','owner-keyboard-edit');requestAnimationFrame(()=>window.scrollTo({top:termUI.v472ReturnScroll||0,behavior:'instant'}));};
 $('#v472BackToList').onpointerdown=e=>e.preventDefault();$('#v472BackToList').onclick=backToList;

 const updateMode=()=>{const dayMode=termUI.mode==='day';$('.compact-term-panel').dataset.termView=termUI.mode;$('#compactTermDayWrap').hidden=!dayMode;$('#compactTermFarmerWrap').hidden=dayMode;$('#compactTermPersonHead').textContent=dayMode?t('रोल · शेतकरी','Roll · Farmer'):t('दिनांक','Date');$('#compactTermSearch').inputMode=dayMode?'numeric':'text';$$('[data-term-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.termMode===termUI.mode)));termChooseFarmerOptions();termUpdateNav();};
 $$('[data-term-mode]').forEach(b=>b.onclick=()=>{if(termUI.saving||b.dataset.termMode===termUI.mode)return;termUI.mode=b.dataset.termMode;termUI.q='';termUI.page=0;$('#compactTermSearch').value='';$('#compactTermClear').hidden=true;updateMode();void termLoadSelection();});
 $('#compactTermPrev').onclick=()=>termMove(-1);$('#compactTermNext').onclick=()=>termMove(1);
 $('#compactTermDay').onchange=e=>{if(!termSelectDay(e.target.value))e.target.value=termUI.day;};
 $('#compactTermFarmer').onchange=e=>{if(termUI.saving)return;termUI.farmer=e.target.value;termUI.page=0;$('#compactTermSearch').value='';$('#compactTermClear').hidden=true;termUpdateNav();void termLoadSelection();};
 $('#compactTermCenter').onchange=e=>{if(termUI.saving)return;termUI.center=e.target.value;termUI.page=0;termUI.activeKey=null;termChooseFarmerOptions();termUpdateNav();if(termUI.mode==='farmer')void termLoadSelection();else{termPaintRows();$('#compactTermSearch').focus({preventScroll:true});}};
 $$('[data-term-shift]').forEach(b=>b.onclick=()=>{if(termUI.saving)return;termUI.shift=b.dataset.termShift;termUI.page=0;termUpdateNav();termPaintRows();});
 const search=$('#compactTermSearch'),clearSearch=$('#compactTermClear');
 $('#v476TermPick').onpointerdown=e=>e.preventDefault();
 $('#v476TermPick').onclick=e=>{if(!termUI.saving&&e.currentTarget.dataset.key)termFocusKey(e.currentTarget.dataset.key);};
 const setSearch=q=>{search.value=q;clearSearch.hidden=!q;if(termUI.mode==='day'){termUI.activeKey=null;termUI.q=q;termUI.page=0;termPaintRows();}};
 search.onfocus=()=>{if(termUI.activeKey)search.select();};
 search.oninput=e=>{if(!termUI.saving)setSearch(e.target.value);};
 clearSearch.onpointerdown=e=>{if(document.activeElement===search)e.preventDefault();};
 clearSearch.onclick=()=>{if(!termUI.saving){setSearch('');search.focus();}};
 $('#compactTermSearch').onkeydown=e=>{if(e.key!=='Enter'||e.isComposing||termUI.saving)return;e.preventDefault();
  const query=e.target.value,matches=termSearchExact(termMasters(true),query);
  if(matches.length!==1){toast(t('रोल / नाव किंवा केंद्र तपासा','Choose a unique roll/name or centre'),true);return;}
  if(termUI.mode==='day'){
   if(termUI.loading||termUI.loadFailed)return;
   const rows=termRowList(termUI.shift,true).filter(r=>Number(r.f.id)===Number(matches[0].id));
   const row=rows.length===1?rows[0]:null;
   const editable=row&&!row.locked&&!row.queue&&!row.ack&&(!row.record||row.record.editable)&&(!row.draft||termDraftMatches(row.draft,row.record));
   if(editable){
    setSearch(query);termFocusKey(row.key);
   }else{
    // A locked record or two genuine milk-type records must stay visible;
    // never silently focus the wrong record on Enter.
    setSearch(query);search.blur();
   }
   return;
  }
  termUI.farmer=String(matches[0].id);$('#compactTermFarmer').value=termUI.farmer;setSearch('');search.blur();termUpdateNav();void termLoadSelection();
 };
 $('#compactTermRows').oninput=e=>{const key=e.target.closest('[data-term-key]')?.dataset.termKey,row=termUI.visible.get(key);if(row&&e.target.dataset.termField&&!termUI.loading){
  if(e.target.dataset.termField==='litres')e.target.value=e.target.value.replace(/[०-९]/g,c=>String(c.charCodeAt(0)-0x966));
  if(e.target.dataset.termField==='litres')e.target.classList.toggle('workflow-volume-vague',workflowVague(row.record||row.volumeReference,e.target.value));
  termPersistDraft(row,e.target.dataset.termField,e.target.value);termPricePreview(row);termUpdateOriginal(row);ownerKeepFocusedVisible();
 }};
 $('#compactTermRows').onfocusin=e=>{if(e.target.dataset.termField){termMarkActiveRow(e.target);termUpdateFooter();e.target.select();const field=e.target,key=field.closest('[data-term-key]')?.dataset.termKey,row=termUI.visible.get(key),scope=termUI.scope;if(row&&!row.record&&!row.volumeReference&&navigator.onLine!==false){const shift=termUI.shift;void api('/api/v3/owner/workflow/farmers/'+row.f.id+'/previous?'+qs({before:row.day,shift,milk_type:row.type}),'GET',null,{persist:false}).then(ref=>{if(scope===termUI.scope&&shift===termUI.shift&&termUI.visible.get(key)===row){row.volumeReference=ref;const el=field.closest('tr')?.querySelector('[data-term-field=litres]');el?.classList.toggle('workflow-volume-vague',workflowVague(ref,el.value));}}).catch(()=>{});}}};
 $('#compactTermRows').onpointerdown=e=>{if(document.activeElement===search&&e.target.closest('[data-term-pick]')&&!e.target.closest('button'))e.preventDefault();};
 for(const [id,delta] of [['termEditPrev',-1],['termEditNext',1]]){
  const button=$('#'+id);button.onpointerdown=e=>e.preventDefault();
  button.onclick=()=>{const active=document.activeElement;if(!active?.matches('#compactTermRows input'))return;
   const rows=[...$$('#compactTermRows tr')].filter(r=>r.querySelector('input:not(:disabled)')),i=rows.indexOf(active.closest('tr'));
   termFocusCell(rows[i+delta]?.querySelector('input[data-term-field="'+active.dataset.termField+'"]:not(:disabled)'));};
 }
 $('#compactTermRows').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing&&e.target.dataset.termField){e.preventDefault();const cells=[...$$('#compactTermRows input:not(:disabled)')];const next=cells[cells.indexOf(e.target)+1];if(e.target.dataset.termField==='snf'){void run(termSaveNextEntry);return;}if(next)termFocusCell(next);else $('#termSaveNext').focus();}};
 $('#termEditDone').onpointerdown=e=>e.preventDefault();
 $('#termEditDone').onclick=backToList;
 $('#compactTermRows').onclick=e=>{if(termUI.saving)return;if(e.target.closest('[data-term-pick]')&&!e.target.closest('button')){termFocusCell(e.target.closest('tr')?.querySelector('input:not(:disabled)'));return;}if(e.target.closest('[data-toggle-term-future]')){termUI.showFuture=!termUI.showFuture;termPaintRows();return;}if(e.target.closest('[data-refresh-term]')){termUI.selectionCache?.clear();void termLoadSelection(true);return;}if(!e.target.closest('[data-discard-term]'))return;const key=e.target.closest('[data-term-key]').dataset.termKey;if(!confirm(t('स्थानिक मसुदा काढायचा?','Discard this local draft?')))return;void run(async()=>{await (termUI.writes.get(key)||Promise.resolve()).catch(()=>{});const d=termUI.drafts.get(key);if(d)await ownerArchiveDraft(scope,d);});};
 $('#termCancelSelected').onpointerdown=e=>e.preventDefault();$('#termCancelSelected').onclick=()=>run(termCancelSelected);
 $('#termSaveNext').onpointerdown=e=>e.preventDefault();$('#termSaveNext').onclick=()=>run(termSaveNextEntry);
 updateMode();showLanding();const refreshWarnings=async()=>{const rows=await v496Warnings('milk',start,end);if(seq===termUI.seq&&scope===ownerOfflineScope()&&termUI.landing){termUI.v496Warnings=rows;showLanding();}};void refreshWarnings();$('#v471HistoryBack')?.addEventListener('click',refreshWarnings);void refreshPendingCount();if(!termUI.landing)await termLoadSelection();
 if(v504FarmerAccount())v504MountAccount();
 if(recoveryKey&&scope===ownerOfflineScope()&&state.page==='check'&&termUI.visible?.has(recoveryKey))termFocusKey(recoveryKey);
}
function termCompactCorrect(id){
 const r=termUI.rows.find(x=>x.id===id);if(!r?.editable)return;
 showModal(`${clean(r.code)} · ${clean(r.name)} · ${clean(r.date)}`,`<div class="formgrid">${input('compactEditLitres',t('लिटर','Litres'),r.litres,'number','step="0.001" min="0.001" ')}${input('compactEditFat','FAT',r.fat??'','number','step="0.001" min="0.001" max="15"')}${input('compactEditSnf','SNF',r.snf??'','number','step="0.001" min="0.001" max="20"')}${input('compactEditReason',t('दुरुस्ती कारण','Correction reason'),'')}</div>`,`<button type="button" class="btn primary" id="compactCorrectSave">${t('दुरुस्ती जतन करा','Save correction')}</button>`);
 $('#compactCorrectSave').onclick=async e=>{const b=e.currentTarget;b.disabled=true;try{await run(async()=>{
  const reason=value('compactEditReason').trim();if(reason.length<3)throw Error(t('कारण किमान ३ अक्षरे भरा','Enter a reason (at least 3 characters)'));
  const out=await put('/api/v3/owner/term-ledger/milk/'+r.id,{expected_version:r.version,litres:value('compactEditLitres'),fat:value('compactEditFat')||null,snf:value('compactEditSnf')||null,reason});
  Object.assign(r,out.row);patchRecentAfterCommit(out.row);closeModal();termPaintRows();toast(t('दुरुस्ती जतन झाली','Correction saved'));
 });}finally{b.disabled=false;}};
}
async function ledgerApply(){if(termUI.saving||!termCloseEditor())return;const start=value('ledgerFrom'),end=value('ledgerTo');
 if(!start||!end||end<start||termDates(start,end).length!==Math.floor((new Date(end)-new Date(start))/86400000)+1)throw Error(t('१ ते ३५ दिवसांची तारीख निवडा','Choose 1–35 days'));
 state.ledgerStart=start;state.ledgerEnd=end;state.ledgerOffset=0;state.ledgerExtraFarmers=[];state.ledgerNewRequestId=null;await go('check');}
async function ledgerMore(){if(!termCloseEditor()||state.ledgerNext===null)return;
 const offset=state.ledgerNext,data=await api(`/api/v3/owner/term-ledger/milk?${qs({start:state.ledgerStart,end:state.ledgerEnd,q:state.ledgerQ,offset,limit:100})}`);
 const scroll=$('#termSheetWrap'),x=scroll.scrollLeft,y=scroll.scrollTop;state.ledgerRows.push(...data.rows);state.ledgerNext=data.next_offset;
 $('#termGridBody').innerHTML=termGridRows();scroll.scrollLeft=x;scroll.scrollTop=y;
 $('#ledgerResultCount').textContent=`${state.ledgerRows.length} ${t('नोंदी लोड झाल्या','records loaded')}`;
 const more=$('[data-action="ledgerMore"]');if(more)more.hidden=state.ledgerNext===null;if(state.ledgerActiveId)termInspect(state.ledgerActiveId);}

function feedQuantity(value){return new Intl.NumberFormat(state.lang==='mr'?'mr-IN-u-nu-latn':'en-IN',{minimumFractionDigits:0,maximumFractionDigits:3}).format(Number(value)||0)}
function feedUnit(unit){return t(({BAG:'पोते',KG:'किलो',TON:'टन',LITRE:'लि.'})[unit]||unit,({BAG:'bags',KG:'kg',TON:'t',LITRE:'L'})[unit]||unit)}
function feedLedgerMarkup(rows){return rows.map(r=>{
 const editable=r.editable&&!r.voided&&state.session?.role==='OWNER';return `<tr data-ledger-row="${r.item_id}" data-feed-id="${r.item_id}" data-action="${editable?'editTermFeed':'feedSaleDetails'}" data-id="${r.item_id}" tabindex="0" class="clickable ${r.v496Warning?.length?'v496-vague-row':''}" aria-label="${editable?t('विक्री बदला','Edit sale'):t('विक्री तपशील','Sale details')}">
 <td>${state.feedMode==='farmer'?clean(r.date.split('-').reverse().join('/')):clean(r.code+' · '+r.name)+(state.feedMode==='term'?'<small>'+clean(r.date)+'</small>':'')}${r.v496Warning?.length?'<small class="v496-warning-label">'+v496WarningLabel(r.v496Warning)+'</small>':''}${!editable&&!r.voided?` <small class="feed-row-status">${r.editable?t('मालक संपादन','Owner edits'):t('लॉक','Locked')}</small>`:''}</td>
 <td>${clean(r.product)} <small>${clean(feedUnit(r.unit))}</small></td>
 <td class="numeric">${feedQuantity(r.quantity)}</td><td class="numeric">${money(r.price)}</td>
 <td class="numeric"><strong>${money(r.line_total)}</strong><small> ${clean(v513PayLabel(r.payment_mode))}</small>${r.cancellation_requested?` <small class="v486-warning">रद्द विनंती</small>`:''}${r.voided?` <small class="feed-voided-label" title="${clean(r.void_reason)}">${t('रद्द','Voided')}</small>`:''}<div class="v487-feed-row-actions">${v487FeedRowActions(r,editable)}</div></td></tr>`;}).join('')}
let feedLedgerSeq=0,feedScrollObserver=null;
function v525FeedSheet(){return state.feedTab==='saleDay'||state.feedTab==='history'&&!feedQuickUI.v525LegacyHistory;}
function feedLedgerArgs(){
 const farmer=state.feedMode==='farmer',range=farmer||state.feedMode==='term';
 return {start:range?state.feedStart:state.feedDay,end:range?state.feedEnd:state.feedDay,farmer_id:farmer?state.feedFarmerId:null,...(farmer&&v525FeedSheet()?{all_history:true}:{}),sort:state.feedSort,include_voided:state.feedShowVoided,limit:80};
}
function feedLedgerCount(){
 const count=$('#feedLedgerCount');if(!count)return;
 const rows=state.feedRows,amount=rows.filter(r=>!r.voided).reduce((sum,r)=>sum+Math.round(Number(r.line_total)*100),0)/100;
 count.textContent=state.feedTab==='saleDay'?t('नोंदी','Entries')+' '+rows.length:rows.length+' '+t('दाखवलेल्या नोंदी','Shown entries')+' · '+money(amount);
}
async function feedLedgerLoad(offset=0){
 if(typeof v529FeedSheetEditing==='function'&&v529FeedSheetEditing())return;
 if(typeof offset!=='number')offset=0;
 const seq=++feedLedgerSeq,host=$('#feedLedgerRows');if(!host)return;
 const args={...feedLedgerArgs(),offset},signature=qs(args);
 const current=()=>seq===feedLedgerSeq&&host.isConnected&&state.page==='feed'&&['sales','history','saleDay'].includes(state.feedTab)&&signature===qs({...feedLedgerArgs(),offset});
 feedScrollObserver?.disconnect();if(!offset)state.feedRows=[];state.feedNext=null;
 const count=$('#feedLedgerCount');if(count)count.textContent='';const all=$('#v487FeedSendAll');if(all)all.innerHTML='';
 const loadMore=$('[data-action="feedLedgerMore"]');if(loadMore)loadMore.hidden=true;
 if(state.feedMode==='farmer'&&!state.feedFarmerId){$('#v487FeedBatch').innerHTML='';$('#v487FeedBatch')._v487key=null;$('#v487FeedQueued').innerHTML='';host.innerHTML=`<tr><td colspan="4">${t('शेतकरी निवडा','Select a farmer')}</td></tr>`;return;}
 if(!validCalendarDate(args.start)||!validCalendarDate(args.end)||args.end>dairyDay()||args.start>args.end||!args.all_history&&new Date(args.end)-new Date(args.start)>34*86400000){host.innerHTML=`<tr><td colspan="4">${t('१ ते ३५ दिवस निवडा','Choose 1–35 days')}</td></tr>`;return;}
 if(!offset){if(state.feedMode!=='term'){if(!v525FeedSheet())v487OwnerFeedRegister(args);if(!v525FeedSheet())void v487OwnerFeedQueued(args);}else{$('#v487FeedBatch').innerHTML='';$('#v487FeedQueued').innerHTML='';}host.innerHTML=`<tr><td colspan="4">${t('नोंदी येत आहेत…','Loading sales…')}</td></tr>`;}
 let data;try{data=await api('/api/v3/owner/term-ledger/feed?'+signature,'GET',null,{fresh:true});}
 catch(e){if(!current())return;host.innerHTML=`<tr><td colspan="4">${clean(e.message)}</td></tr>`;throw e;}
 if(!current())return;
 if(!offset){state.v496FeedWarnings=args.all_history?[]:await v496Warnings('feed',args.start,args.end);if(!current())return;}const warningMap=new Map((state.v496FeedWarnings||[]).map(r=>[r.id,r.fields]));for(const r of data.rows)r.v496Warning=warningMap.get(r.item_id)||((r.unit==='BAG'&&Number(r.quantity)>=100)?['quantity']:[]);if($('#v496FeedWarnings')){const warnings=(state.v496FeedWarnings||[]).filter(r=>!args.farmer_id||Number(r.farmer_id)===Number(args.farmer_id));$('#v496FeedWarnings').innerHTML=v496WarningNotice(state.v496FeedWarnings===null?null:warnings)+(state.feedMode==='term'&&warnings.length?'<details class="v496-warning-list"><summary>'+t('असामान्य नोंदी पहा','View unusual entries')+'</summary>'+warnings.map(r=>'<button type="button" class="v496-warning-row" data-action="v496FeedWarningFarmer" data-id="'+Number(r.farmer_id)+'"><b>'+clean(r.code+' · '+r.name)+'</b><small>'+clean(r.date+' · '+r.quantity+' '+(r.unit||''))+' · '+v496WarningLabel(r.fields)+'</small></button>').join('')+'</details>':'');}
 state.feedRows=offset?[...state.feedRows,...data.rows]:data.rows;if(v525FeedSheet()){if(!offset){void v487OwnerFeedQueued(args.all_history?{...args,start:'1900-01-01'}:args);const edit=$('#v517InlineSale');if(edit)edit.replaceChildren();}}state.feedNext=data.next_offset;state.feedOffset=offset;const prev=$('#v471FeedPrev');if(prev)prev.hidden=true;
 host.innerHTML=(v525FeedSheet()?v517SaleRows(state.feedRows):state.feedMode==='farmer'&&typeof v509FarmerFeedRows==='function'?v509FarmerFeedRows(args):feedLedgerMarkup(state.feedRows))||`<tr><td colspan="${v525FeedSheet()?8:5}">${empty(t('विक्री नाही','No sales'))}</td></tr>`;
 if($('#v529FeedSearch')?.value)$('#v529FeedSearch').dispatchEvent(new Event('input'));feedLedgerCount();if(v525FeedSheet()){const count=$('#feedLedgerCount'),total=$('#v517SaleTotal b');if(count)count.textContent=t('नोंदी','Entries')+' '+(data.count??state.feedRows.length);if(total)total.textContent=v529Money(data.total??state.feedRows.reduce((n,r)=>n+Number(r.line_total||0),0));}if(all&&state.session?.role==='OWNER'&&data.pending_count>0)all.innerHTML=`<button type="button" class="btn outline v487-feed-tools" data-action="feedTab" data-value="feedReview">${dairyNavIcon('check')} ${t('तपासणी बाकी','Review pending')} (${data.pending_count})</button>`;if(loadMore){loadMore.hidden=data.next_offset==null;if(data.next_offset!=null&&typeof IntersectionObserver!=='undefined'){feedScrollObserver=new IntersectionObserver(items=>{if(items.some(x=>x.isIntersecting)&&current()&&state.feedNext!=null){feedScrollObserver.disconnect();void run(feedLedgerMore);}});feedScrollObserver.observe(loadMore);}}
}
function v509FarmerFeedRows(args){
 const rows=state.feedRows,days=[];for(let d=args.start;d<=args.end;d=v500ShiftDay(d,1))days.push(d);
 return days.map(day=>{const entries=rows.filter(r=>r.date===day);return feedLedgerMarkup(entries)+'<tr class="v509-add-date"><td>'+clean(day.slice(8)+'/'+day.slice(5,7))+'</td><td colspan="4"><button type="button" data-action="v509AddFeedDay" data-day="'+clean(day)+'">＋ '+t(entries.length?'आणखी खाद्य':'नोंद','Add feed')+'</button></td></tr>';}).join('');
}
function feedFarmerLabel(c){return c?c.code+' · '+c.name+' · '+(c.center_name||centerLabel(c.center_id)):'';}
function feedLedgerFilters(){
 const farmer=state.feedMode==='farmer',range=state.feedMode==='term',selected=state.customers.find(c=>Number(c.id)===Number(state.feedFarmerId));
 return ` ${range?`<div class="dai-feed-range"><label>${t('पासून','From')}<input type="date" id="feedFrom" value="${clean(state.feedStart)}"></label><label>${t('पर्यंत','To')}<input type="date" id="feedTo" value="${clean(state.feedEnd)}"></label></div><p id="feedRangeError" class="date-range-error" hidden></p>`:farmer?`<div class="dai-feed-farmer v509-farmer-inline"><label><span>${t('शेतकरी','Farmer')}</span><input id="feedSearch" autocomplete="off" placeholder="${t('रोल / नाव / केंद्र','Roll / name / centre')}" value="${clean(selected?.code||'')}" inputmode="numeric"></label><div class="v500-roll-name" id="v500FeedSelectedName">${clean(selected?.name||'')}</div><div id="feedFarmerMatches" class="sale-matches" hidden></div></div>
 <div class="dai-feed-range" hidden><label>${t('पासून','From')}<input id="feedFrom" type="date" value="${clean(state.feedStart)}"></label><label>${t('पर्यंत','To')}<input id="feedTo" type="date" value="${clean(state.feedEnd)}"></label></div><p class="date-range-error" id="feedRangeError" role="status" hidden></p>`:
 `<div class="v450-sale-day"><button type="button" id="feedPrevTerm" aria-label="${t('मागील दिवस','Previous day')}">‹</button><input id="feedListDay" type="date" aria-label="${t('विक्री तारीख','Sale date')}" value="${clean(state.feedDay)}" max="${dairyDay()}"><button type="button" id="feedNextTerm" aria-label="${t('पुढील दिवस','Next day')}" ${state.feedDay>=dairyDay()?'disabled':''}>›</button></div>`}
 <div class="dai-feed-tools"><span id="feedLedgerCount" role="status"></span><span id="v496FeedWarnings"></span><span id="v487FeedSendAll"></span>
 <details class="compact-tools"><summary aria-label="${t('विक्री पर्याय','Sale options')}">⋮</summary><div class="compact-menu-items">${btn(t('अनेक शेतकरी एकत्र','Bulk farmer sales'),'bulkSale')}${btn(t('विक्री वही स्कॅन','Scan register'),'feedScan')}<label>${t('क्रम','Order')}<select id="feedSort"><option value="desc" ${state.feedSort==='desc'?'selected':''}>${t('नवीन आधी','Newest first')}</option><option value="asc" ${state.feedSort==='asc'?'selected':''}>${t('जुनी आधी','Oldest first')}</option></select></label><label class="feed-voided-toggle"><input id="feedShowVoided" type="checkbox" ${state.feedShowVoided?'checked':''}>${t('रद्द विक्री दाखवा','Show voided')}</label></div></details></div>
 <div id="v487FeedQueued" class="v487-feed-list"></div><div class="scrolltable ledger-scroll owner-feed-ledger"><table class="ledger-table"><thead><tr><th>${farmer?t('तारीख','Date'):t('शेतकरी','Farmer')}</th><th>${t('पशुखाद्य','Feed')}</th><th>${t('प्रमाण','Qty')}</th><th>${t('दर','Rate')} ₹</th><th>${t('रक्कम','Amount')} ₹</th></tr></thead>
 <tbody id="feedLedgerRows"></tbody></table></div><div id="v487FeedBatch"></div><div class="ledger-footer v471-pager"><button id="v471FeedPrev" class="btn outline" hidden>‹ ${t('मागे','Previous')}</button>${btn(t('पुढील नोंदी','Next'),'feedLedgerMore','outline')}</div>`;
}
function bindFeedLedger(){
 const tbody=$('#feedLedgerRows');if(!tbody)return;
 tbody.onkeydown=e=>{if(['Enter',' '].includes(e.key)&&e.target.matches('tr[data-action]')){e.preventDefault();e.target.click()}};
 const date=$('#feedListDay');
 if(state.feedMode==='term'){for(const id of ['feedFrom','feedTo'])$('#'+id).onchange=()=>run(feedLedgerApply);return;}
 if(date){
  const change=day=>{if(!validCalendarDate(day)||day>dairyDay()||!ledgerConfirmDiscard()){date.value=state.feedDay;return;}state.feedDay=day;date.value=day;$('#feedNextTerm').disabled=day>=dairyDay();void run(feedLedgerLoad);};
  const move=delta=>{const d=new Date(state.feedDay+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+delta);change(d.toISOString().slice(0,10));};
  $('#feedPrevTerm').onclick=()=>move(-1);$('#feedNextTerm').onclick=()=>move(1);date.onchange=()=>change(date.value);
 }else{
  const search=$('#feedSearch'),host=$('#feedFarmerMatches');let matches=[],active=0;
  const paint=()=>{host.hidden=!matches.length;host.innerHTML=matches.map((c,i)=>`<button type="button" class="${i===active?'active':''}" data-match="${i}">${clean(feedFarmerLabel(c))}</button>`).join('');};
  const choose=c=>{if(!c||!ledgerConfirmDiscard())return;state.feedFarmerId=Number(c.id);search.value=c.code;$('#v500FeedSelectedName').textContent=c.name+' · '+centerLabel(c.center_id);host.hidden=true;void run(feedLedgerApply);};
  search.oninput=()=>{matches=DairyAIRegister486.rollMatches(state.customers,search.value);active=0;$('#v500FeedSelectedName').textContent=matches.length===1?matches[0].name:matches.length>1?t('केंद्र निवडा','Choose centre'):'';if(matches.length>1)paint();else host.hidden=true;};
  host.onclick=e=>{const b=e.target.closest('[data-match]');if(b)choose(matches[Number(b.dataset.match)]);};
  search.onchange=()=>{if(matches.length===1&&Number(matches[0].id)!==Number(state.feedFarmerId))choose(matches[0]);};
  search.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();if(matches.length===1)choose(matches[0]);else if(!host.hidden&&matches.length)choose(matches[active]);else toast(t('रोल तपासा','Check roll'),true);}else if(!host.hidden&&['ArrowDown','ArrowUp'].includes(e.key)){e.preventDefault();active=Math.max(0,Math.min(matches.length-1,active+(e.key==='ArrowDown'?1:-1)));paint();}else if(e.key==='Escape'){host.hidden=true;}};
  for(const id of ['feedFrom','feedTo'])$('#'+id).onchange=()=>run(feedLedgerApply);
 }
}
async function feedLedgerApply(){if(!ledgerConfirmDiscard())return;
 if(['farmer','term'].includes(state.feedMode)){const start=value('feedFrom'),end=value('feedTo');if(!validCalendarDate(start)||!validCalendarDate(end)||end>dairyDay()||end<start||new Date(end)-new Date(start)>34*86400000){updateDateRangeMessage('feedFrom','feedTo','feedRangeError',t('१ ते ३५ दिवस निवडा','Choose 1–35 days'));return;}state.feedStart=start;state.feedEnd=end;updateDateRangeMessage('feedFrom','feedTo','feedRangeError','');}
 state.feedSort=value('feedSort');state.feedShowVoided=check('feedShowVoided');await feedLedgerLoad();
}
async function feedLedgerMore(){if($('#v517SaleEditForm')||!ledgerConfirmDiscard()||state.feedNext===null)return;await feedLedgerLoad(state.feedNext);}
function feedSaleDetails(button){
 const row=state.feedRows.find(x=>x.item_id===Number(button.dataset.id));if(!row)return;
 showModal(clean(row.code)+' · '+clean(row.name),`<div class="v438-detail"><p>${clean(row.date)} · ${clean(row.product)}</p>${[[t('प्रमाण','Quantity'),clean(row.quantity)+' '+clean(row.unit)],[t('नोंदलेला दर','Recorded price'),money(row.price)],[t('रक्कम','Amount'),money(row.line_total)],[t('पेमेंट','Payment'),v513PayLabel(row.payment_mode)]].map(([label,val])=>`<div class="moneyline"><span>${label}</span><b>${val}</b></div>`).join('')}${row.voided?`<p>${t('रद्द','Voided')} · ${clean(row.void_reason||'')}</p>`:!row.editable?`<p>${t('अंतिम टर्म बदलता येत नाही','Finalized term is locked')}</p>`:''}</div>`);
}
async function editTermFeed(button){
 if(v525FeedSheet()&&$('#v517SaleEditForm')){if(!v517SaleDiscard())return;v517RestoreSaleRows();}
 const row=state.feedRows.find(x=>x.item_id===Number(button.dataset.id));if(!row)return;
 if(!row.editable||row.voided||state.session?.role!=='OWNER')return feedSaleDetails(button);
 if(row.payment_mode&&row.payment_mode!=='BILL'){
  showModal(t('पैसे जमा · पशुखाद्य','Paid feed sale'),'<p>'+clean(row.name)+' · '+clean(row.product)+' · '+money(row.sale_total)+' · '+v513PayLabel(row.payment_mode)+'</p><p>'+t('दुरुस्तीसाठी प्रत्यक्ष पैसे परत देऊन पावती रद्द करा.','To correct, record an actual refund and cancel this receipt.')+'</p>'+input('feedEditReason',t('कारण','Reason'),'','text','required'),btn(t('परतफेड व रद्द','Refund and cancel'),'voidTermFeed','danger','data-id="'+row.item_id+'"'));return;
 }

 await Promise.all([refreshCustomers(),refreshProducts()]);
 const saleRows=state.feedRows.filter(x=>x.sale_id===row.sale_id);
 showModal(t('पशुखाद्य नोंद बदला','Edit feed sale'),
  `<p class="small-muted">${clean(row.code+' · '+row.name)} · ${clean(row.date)} · ${t('नोंदलेला दर','Recorded price')} ${money(row.price)}</p><div class="formgrid">${select('feedEditCustomer',t('शेतकरी','Farmer'),customerOptions(),row.farmer_id)}
  ${select('feedEditProduct',t('पशुखाद्य','Feed product'),productOptions(),row.product_id)}
  ${input('feedEditQty',t('प्रमाण','Quantity'),Number(row.quantity),'number','min="0.001" step="0.001" required')}
  <div class="feed-correction-price"><span>${t('विक्री दर','Selling rate')}</span><strong id="feedEditRate">—</strong></div></div>
  <div class="feed-correction-total"><span>${t('एकूण रक्कम','Line amount')}</span><strong id="feedEditAmount">—</strong></div>
  ${Number(row.sale_item_count)>1?`<p class="notice">${t('शेतकरी बदलल्यास संपूर्ण पावती हस्तांतरित होईल. नोंद हटवल्यास सर्व वस्तू रद्द होतील.','Changing farmer transfers the entire receipt; deleting cancels all items.')}</p>`:''}
  <label class="feed-reason">${t('बदलाचे कारण','Reason')}<textarea id="feedEditReason" rows="1" maxlength="200" required></textarea></label>`,
  btn(t('बदल जतन करा','Save changes'),'confirmFeedRevision','primary',`data-id="${row.item_id}"`)+
  btn(t('नोंद हटवा','Delete receipt'),'voidTermFeed','danger',`data-id="${row.item_id}"`),false);
 DairyAIRegister486.productChoices($('#feedEditProduct'),state.products,t,{quantity:$('#feedEditQty')});
 $('#feedEditProduct').addEventListener('change',feedEditPreview);
 $('#feedEditQty').addEventListener('input',feedEditPreview);
 $('#feedEditCustomer').addEventListener('change',feedEditPreview);
 feedEditPreview();
}
function feedEditPreview(){
 const p=state.products.find(x=>x.id===Number(value('feedEditProduct'))),q=Number(value('feedEditQty'));
 const rate=$('#feedEditRate'),sum=$('#feedEditAmount');if(!rate||!sum)return;
 rate.textContent=p?money(p.selling_price)+' / '+clean(({BAG:t('पोते','BAG'),KG:t('किलो','KG'),TON:t('टन','TON'),LITRE:t('लिटर','LITRE')})[p.unit]||p.unit):'—';
 sum.textContent=p&&Number.isFinite(q)&&q>0?money(q*Number(p.selling_price)):'—';
}
async function confirmFeedRevision(button){
 const row=state.feedRows.find(x=>x.item_id===Number(button.dataset.id));if(!row)return;
 const farmer=Number(value('feedEditCustomer')),productId=Number(value('feedEditProduct')),
  product=state.products.find(x=>x.id===productId),quantity=Number(value('feedEditQty')),
  reason=value('feedEditReason').trim();
 if(!product||!farmer||!Number.isFinite(quantity)||quantity<=0)throw Error(t('शेतकरी, प्रकार व योग्य प्रमाण निवडा','Choose farmer, product and valid quantity'));
 if(reason.length<3)throw Error(t('कारण किमान ३ अक्षरे द्या','Enter a reason of at least 3 characters'));
 const updatedLine=quantity*Number(product.selling_price),oldTotal=Number(row.sale_total),newTotal=oldTotal-Number(row.line_total)+updatedLine;
 const description=`${t('पावती','Receipt')} #${row.sale_id} · ${clean(row.date)}
${t('आधीचे एकूण देय','Old amount due')}: ${money(oldTotal)}
${t('नवीन एकूण देय','Revised amount due')}: ${money(newTotal)}${row.farmer_id!==farmer?'\n'+(row.notice_state==='PENDING'?t('संपूर्ण पावती दुसऱ्या शेतकऱ्याकडे जाईल.','Entire receipt transfers to the selected farmer.'):t('संपूर्ण पावती दुसऱ्या शेतकऱ्याकडे जाईल; दोघांना सूचना मिळेल.','Entire sale transfers to the selected farmer; both will be notified.')):''}`;
 if(!confirm(description+'\n'+t('बदल जतन करायचा?','Confirm and save?')))return;
 const result=await put(`/api/v3/owner/term-ledger/feed/${row.sale_id}/items/${row.item_id}/revise`,{
  expected_farmer_id:row.farmer_id,expected_product_id:row.product_id,expected_quantity:row.quantity,
  expected_price:row.price,expected_sale_total:row.sale_total,
  farmer_id:farmer,product_id:productId,quantity:String(quantity),expected_catalog_price:product.selling_price,
  reason});
 closeModal();toast(result.changed?(result.farmer_notified?t('विक्री दुरुस्त झाली · शेतकऱ्यांना संदेश पाठवला','Sale corrected; farmers notified'):t('विक्री दुरुस्त झाली','Sale corrected')):t('बदल नाही','No changes'));
 if(v504FarmerAccount())await v504RefreshAccountOther();else if(state.feedTab==='sales')await refreshFeedQuick();else await feedLedgerLoad();
}
let v528FeedDeleting=false;
function v528FeedRow(id){return (state.feedTab==='feedReview'?v528FeedReview.rows:state.feedTab==='sales'?feedQuickUI.recentRows:state.feedRows)?.find(r=>Number(r.item_id)===Number(id));}
function v528ClearFeedWarning(){const n=$('#toast');if(n){clearTimeout(toast.timer);n.classList.remove('show');n.style.background='';}$('#dialog .dialog-error')?.remove();}
async function v528AfterFeedDelete(row,scope){
 if(scope!==ownerOfflineScope())return;
 v528ClearFeedWarning();
 const keep=r=>Number(r.sale_id)!==Number(row.sale_id)&&(!row.client_request_id||r.request_id!==row.client_request_id);
 const deletedIds=new Set([row.item_id,...(state.feedRows||[]).filter(r=>!keep(r)).map(r=>r.item_id),...(feedQuickUI.recentRows||[]).filter(r=>!keep(r)).map(r=>r.item_id)]);
 if(feedQuickUI.dayEntries)feedQuickUI.dayEntries.rows=feedQuickUI.dayEntries.rows.filter(keep);
 feedQuickUI.recentRows=(feedQuickUI.recentRows||[]).filter(keep);state.feedRows=(state.feedRows||[]).filter(keep);
 if(v528FeedReview.scope===scope){const old=v528FeedReview.rows.length;v528FeedReview.rows=v528FeedReview.rows.filter(keep);if(old!==v528FeedReview.rows.length){v528FeedReview.count=Math.max(0,v528FeedReview.count-1);v528FeedReview.total=null;}}
 if($('#feedQuickHistory')){
   // Remove only the committed receipt without dropping unrelated queued rows.
   for(const n of $$('#feedQuickHistory .v513-feed-row'))if([...deletedIds].some(id=>n.querySelector('[data-record="'+Number(id)+'"],[data-id="'+Number(id)+'"]')))n.remove();
 }
 if($('#feedLedgerRows')&&v525FeedSheet())v517RestoreSaleRows();
 if(state.feedTab==='feedReview')v528PaintFeedReview();
 // A failed read after a successful mutation is not a deletion failure.
 void refreshProducts().catch(()=>{});
 if(v504FarmerAccount())void v504RefreshAccountOther().catch(()=>{});
 else if(state.feedTab==='feedReview')void v528LoadFeedReview().catch(()=>{});
 else void v486RefreshOwner().catch(()=>{});
}
async function v528VoidFeed(row,refund={}){
 if(!row||!row.editable||row.voided||v528FeedDeleting)return;
 const scope=ownerOfflineScope();v528FeedDeleting=true;
 try{
  const path='/api/v3/owner/term-ledger/feed/'+row.sale_id+'/void';
  const body={expected_farmer_id:row.farmer_id,expected_sale_total:row.sale_total,reason:'Wrong register entry',...refund};
  try{await post(path,body);}catch(e){
   if(scope!==ownerOfflineScope())return;
   // Lost response or repeat click: never blindly issue a second financial void.
   if(e.status&&e.status!==409&&e.status<500)throw e;
   const status=await api('/api/v3/register/feed/'+row.sale_id+'/status','GET',null,{fresh:true}).catch(()=>null);
   if(!status?.voided||Number(status.farmer_id)!==Number(row.farmer_id)||Number(status.total)!==Number(row.sale_total))throw e;
  }
  if(scope!==ownerOfflineScope())return;
  if($('#dialog')?.open)closeModal();
  await v528AfterFeedDelete(row,scope);
 }finally{v528FeedDeleting=false;}
}
async function voidTermFeed(button){
 const row=v528FeedRow(button.dataset.id)||state.feedRows.find(x=>Number(x.item_id)===Number(button.dataset.id));
 if(!row)return;
 let refund={};if(row.payment_mode&&row.payment_mode!=='BILL'){
  const method=prompt(t('प्रत्यक्ष परतफेड कशी केली? CASH किंवा UPI','Actual refund method? CASH or UPI'),row.payment_mode);if(!['CASH','UPI'].includes(method))return;
  const refunded_on=prompt(t('प्रत्यक्ष परतफेड तारीख (YYYY-MM-DD)','Actual refund date (YYYY-MM-DD)'),dairyDay());if(!validCalendarDate(refunded_on||''))return;
  refund={refund_confirmed:true,refund_method:method,refunded_on};
 }
 return v528VoidFeed(row,refund);
}
function saveTermFeed(button){return editTermFeed(button)}

function workflowKeyNav(e){const current=e.target.closest('[data-cell]');if(!current)return;
 const row=current.closest('[data-workflow-row]');if(!row)return;
 const visible=[...$('#checkRows').querySelectorAll('[data-workflow-row]:not([hidden])')];
 const index=visible.indexOf(row),cindex=rowCells.indexOf(current.dataset.cell);
 if(index<0||cindex<0)return;
 if(e.key==='F2'){current.dataset.caret='yes';return}
 if(e.key==='Escape'){delete current.dataset.caret;return}
 if(current.dataset.caret==='yes')return;
 let next=index,col=cindex;
 switch(e.key){case 'ArrowUp':next=Math.max(0,index-1);break;
 case 'ArrowDown':next=Math.min(visible.length-1,index+1);break;
 case 'ArrowLeft':col=Math.max(0,cindex-1);break;
 case 'ArrowRight':col=Math.min(rowCells.length-1,cindex+1);break;
 case 'Tab':col=cindex+(e.shiftKey?-1:1);if(col>=rowCells.length){col=0;next=Math.min(visible.length-1,index+1)}if(col<0){col=rowCells.length-1;next=Math.max(0,index-1)}break;
 case 'Enter':if(current.dataset.cell==='confirm'){e.preventDefault();current.click();return}col=cindex+1;if(col>=rowCells.length){col=0;next=Math.min(visible.length-1,index+1)}break;
 default:return;}
 e.preventDefault();if($('#shell')?.classList?.contains('owner-review-edit'))visible[next]?.classList.add('review-active-row');visible[next]?.querySelector(`[data-cell="${rowCells[col]}"]`)?.focus();
 const target=visible[next]?.querySelector(`[data-cell="${rowCells[col]}"]`);if(target?.select)target.select();}
async function discardMilkReview(el){
 const r=state.workflowRows.find(x=>x.id===Number(el.dataset.id));if(!r||state.reviewBusy)return;
 if(!confirm(t('हा बदल मागे घ्यायचा?','Discard this proposed change?')))return;
 await post('/api/v3/owner/workflow/collections/'+r.id+'/discard-review',{expected_version:r.version});
 termUI.selectionCache?.clear();await checkPage(true);
}
// v517: the next incomplete row is selected after the server acknowledges the send.
function v517ReviewTarget(rows){
 const editable=(row,key)=>row.querySelector('input[data-cell="'+key+'"]:not(:disabled):not([readonly])');
 for(const row of rows)for(const key of ['fat','snf','litres']){
  const field=editable(row,key);if(field&&(!field.value.trim()||!Number.isFinite(Number(field.value))||Number(field.value)<=0||field.getAttribute('aria-invalid')==='true'))return field;
 }
 return null;
}
async function v517AdvanceReview(index,seq){
 const rows=()=>[...($('#checkRows')?.querySelectorAll('[data-workflow-row]:not([hidden])')||[])];
 const current=()=>state.page==='check'&&seq===state.workflowSeq;
 if(!current())return;
 let visible=rows(),target=v517ReviewTarget(visible.slice(index));
 // Search the remaining pages before wrapping to an earlier incomplete row.
 while(!target&&state.workflowCursor&&current()){
  const cursor=state.workflowCursor;try{await workflowMore();}catch{break;}
  if(!current())return;visible=rows();target=v517ReviewTarget(visible.slice(index));if(cursor===state.workflowCursor)break;
 }
 if(!current())return;
 target=target||v517ReviewTarget(visible.slice(0,index))||visible[index]?.querySelector('input[data-cell]:not(:disabled):not([readonly])');
 if(target){if($('#shell')?.classList?.contains('owner-review-edit'))target.closest('tr')?.classList.add('review-active-row');target.focus({preventScroll:true});target.select?.();ownerKeepFocusedVisible();}
}
async function prepareRow(el){if(state.reviewBusy)return;const row=el.closest('[data-workflow-row]'),id=Number(el.dataset.row||row?.dataset.workflowRow),entry=state.workflowRows.find(x=>x.id===id);
 if(!entry)throw Error('नोंद उपलब्ध नाही');
 if(entry.pending_action==='DELETE'&&!confirm(t('नोंद रद्द करून संदेश पाठवायचा?','Confirm cancellation and notify farmer?')))return;
 const fields=Object.fromEntries(['litres','fat','snf'].map(k=>[k,row.querySelector(`[data-cell="${k}"]`)?.value]));
 if(entry.pending_action!=='DELETE')v515Guard({...entry,...fields,collection_date:entry.date},entry.pricing_basis||undefined);
 for(const [key,max,label] of [['litres',Infinity,t('लिटर','Litres')],['fat',15,'FAT'],['snf',20,'SNF']]){
   if(!fields[key]||!Number.isFinite(Number(fields[key]))||Number(fields[key])<=0||Number(fields[key])>max){
     const invalid=row.querySelector(`[data-cell="${key}"]`);if(invalid){invalid.style.borderColor='#b8493d';invalid.focus();}
     throw Error(`${clean(entry.code)} · ${label}: ${Number.isFinite(max)?t('० पेक्षा मोठे आणि','must be >0 and ≤')+' '+max:t('० पेक्षा मोठे हवे','must be positive')}`);
   }
 }
 const visible=[...$('#checkRows').querySelectorAll('[data-workflow-row]:not([hidden])')];const index=visible.indexOf(row);state.workflowNext=Number(visible[index+1]?.dataset.workflowRow)||null;
 if(entry.pending_action!=='DELETE'&&(workflowVague(entry,fields.litres)||DairyAIRegister486.quality('fat',fields.fat)||DairyAIRegister486.quality('snf',fields.snf))&&!confirm(t('असामान्य नोंद आहे. प्रमाण तपासले आहे का?','Unusual entry. Have you checked the values?')))return;
 const body={expected_version:entry.version,quantity_litres:fields.litres,fat:fields.fat,snf:fields.snf,quality_policy:515};
 // Delegated click handler owns the disabled state.
 const seq=state.workflowSeq;
 el.setAttribute('aria-busy','true');state.reviewBusy=true;
 try{const result=await post(`/api/v3/owner/workflow/collections/${id}/confirm-send`,body);
 if(state.page==='check'&&seq===state.workflowSeq){state.workflowRows=state.workflowRows.filter(r=>r.id!==id);reviewRegisterSaved=[...reviewRegisterSaved,{...entry,...fields,stage:'SENT',pending_action:null,amount:result?.amount??null,rate:result?.rate??null,request_id:id}].slice(-8);const moved=document.activeElement&&document.activeElement!==document.body&&!row.contains(document.activeElement)&&document.activeElement.closest('#checkRows');row.remove();if(state.pendingReviewCount!=null)state.pendingReviewCount=Math.max(0,state.pendingReviewCount-1);updatePendingBadge();if(!moved)await v517AdvanceReview(index,seq);}
 toast(t('संदेश पाठवला','Message sent'));
 }finally{el.removeAttribute('aria-busy');state.reviewBusy=false;if(state.reviewRefreshNeeded&&state.page==='check'&&state.workflowStage!=='TERM')schedulePendingRefresh();}}
async function workflowMore(){const cursor=state.workflowCursor;if(!cursor)return;const seq=state.workflowSeq,revision=ownerDataRevision;
 const data=await api(pendingPath(cursor));if(seq!==state.workflowSeq||revision!==ownerDataRevision||state.page!=='check')return;
 const ids=new Set(state.workflowRows.map(r=>r.id));const rows=data.rows.filter(r=>!ids.has(r.id));state.workflowRows.push(...rows);state.workflowCursor=data.next_cursor;
 $('#checkRows')?.insertAdjacentHTML('beforeend',workflowRowsMarkup(rows,'CHECK'));bindMilkQualityFields($('#checkRows'),'input[data-cell=fat],input[data-cell=snf]','cell');filterPendingRows();updatePendingBadge();const more=$('[data-action="workflowMore"]');if(more)more.hidden=!data.next_cursor;}
async function sendReady(){const count=state.workflowRows.length;
 if(!confirm(t(`या केंद्र व सत्रातील सर्व तयार नोंदींच्या सूचना पाठवायच्या?`,`Queue all ready notifications for this center and shift?`)))return;
 const result=await post('/api/v3/owner/workflow/send',{
 collection_date:state.entryDay,shift:state.entryShift,center_id:Number(state.workflowCenter)||null});
 toast(`${result.sent} ${t('सूचना शेतकऱ्यांच्या खात्यात जोडल्या','farmer inbox updates queued')}`);
 await go('check');}

function milkDetails(id){const r=(state.milkRows||[]).find(x=>x.id===Number(id));if(!r)return;
 state.editTarget=r.id;state.editVersion=r.version;
 showModal(`${clean(r.name)} · ${clean(r.code)}`,`<div class="stack"><div class="notice">${t('दुरुस्ती केल्यावर दर आणि रक्कम सर्व्हरवर पुन्हा मोजली जाईल. अंतिम बिलातील नोंदी बदलता येत नाहीत.','Correct a milk entry before final billing. Server recalculates the rate and amount.')}</div>
 <div class="formgrid">${select('cmCustomer',t('शेतकरी','Farmer'),customerOptions(),r.customer_id)}${input('cmDate',t('तारीख','Date'),r.date,'date')}
 ${select('cmSession',t('सत्र','Session'),[['morning',t('सकाळ','Morning')],['evening',t('संध्याकाळ','Evening')]],r.session)}
 ${select('cmType',t('दूध','Milk type'),[['cow',t('गाय','Cow')],['buffalo',t('म्हैस','Buffalo')]],r.milk_type)}
 ${input('cmQuantity',t('दूध (लिटर)','Litres'),r.quantity,'number','min="0.001" step="0.001"')}
 ${input('cmFat','FAT %',r.fat,'number','min="0.01" step="0.01"')}
 ${input('cmSnf','SNF %',r.snf,'number','min="0.01" step="0.01"')}</div>
 <div id="cmPreview" class="notice">${t('सध्याची रक्कम','Current amount')}: <b>${money(r.amount)}</b> · ${money(r.rate)}/L</div>
 <small>${t('दुरुस्तीचा इतिहास जतन केला जातो.','Every correction is audited; previously posted credits get a separate adjustment.')}</small></div>`,btn(t('दुरुस्ती जतन करा','Save correction'),'saveMilkCorrection','primary'));
}
function correctionRequest(){return {customer_id:Number(value('cmCustomer')),collection_date:value('cmDate'),
 session:value('cmSession'),milk_type:value('cmType'),quantity:value('cmQuantity'),
 fat:value('cmFat'),snf:value('cmSnf')}}
let cmPreviewTimer=0,cmRequestId=0;
async function previewCorrectedMilk(){const data=correctionRequest();const seq=++cmRequestId;
 const panel=$('#cmPreview');if(!panel)return;panel.textContent=t('दर मोजला जात आहे…','Calculating rate…');
 if(!data.customer_id||!data.collection_date||Number(data.quantity)<=0||Number(data.fat)<=0||Number(data.snf)<=0)return;
 try{const result=await post('/api/milk-entries/calculate',data);
 if(seq!==cmRequestId||!$('#cmPreview'))return;
 $('#cmPreview').innerHTML=result.calculation_status==='CALCULATED'?`${t('नवीन दर','New rate')}: <b>${money(result.rate_per_litre)}</b> /L · ${t('रक्कम','Amount')}: <b>${money(result.total_amount)}</b>`:
 `<span class="invalid">${clean((result.warnings||[]).join(' · ')||t('दर उपलब्ध नाही','Rate unavailable'))}</span>`;
 }catch(e){if(seq===cmRequestId&&$('#cmPreview'))$('#cmPreview').textContent=e.message}}
async function saveMilkCorrection(){const body={...correctionRequest(),expected_version:state.editVersion};
 const res=await put(`/api/v2/milk/${state.editTarget}`,body);closeModal();toast(`${t('दुरुस्ती जतन झाली','Correction saved')} · ${money(res.amount)}`);const destination=state.editReturnPage||'milk';state.editReturnPage='milk';await go(destination)}
function manualMilkDialog(){showModal(t('नवीन दूध नोंद','Add milk record'),`<div class="formgrid">${select('mCustomer',t('शेतकरी','Farmer'),customerOptions())}${input('mDate',t('तारीख','Date'),today(),'date')}${select('mSession',t('सत्र','Session'),[['morning',t('सकाळ','Morning')],['evening',t('संध्याकाळ','Evening')]])}${select('mType',t('दूध','Milk type'),[['cow',t('गाय','Cow')],['buffalo',t('म्हैस','Buffalo')]])}${input('mQuantity',t('दूध (लिटर)','Litres'),'','number','step="0.001" min="0.001"')}${input('mFat','FAT %','','number','step="0.01" min="0.01"')}${input('mSnf','SNF %','','number','step="0.01" min="0.01"')}</div><div class="notice" style="margin-top:12px">${t('दरपत्रकानुसार रक्कम','Amount as per rate chart')}</div>`,btn(t('नोंद जतन करा','Save milk'),'saveMilk','primary'))}
async function saveMilk(){const body={customer_id:Number(value('mCustomer')),collection_date:value('mDate'),session:value('mSession'),milk_type:value('mType'),quantity:value('mQuantity'),fat:value('mFat'),snf:value('mSnf')};
 await post('/api/v2/milk/manual',body);closeModal();await go('milk')}
async function scanPage(){const recent=await api('/api/v2/scans');
 const types=[['auto',t('आपोआप ओळखा · अतिरिक्त AI विनंती','Detect automatically · extra AI call')],['milk',t('दूध नोंद','Milk register')],['feed',t('पशुखाद्य विक्री','Feed sales')],['rate_chart',t('दूध दर पत्रक','Rate chart')]];
 $('#view').innerHTML=`<section class="hero"><div><h2>${t('फोटो घ्या. उरलेले DairyAI करेल.','Snap it. DairyAI will read it.')}</h2><p>${t('मजकूर वाचल्यानंतर तुम्ही सर्व माहिती तपासू शकता. मंजुरीशिवाय खात्यात बदल होत नाही.','Review every entry before anything is posted.')}</p></div><span style="font-size:46px">▤</span></section>
 <section class="panel narrow"><div class="panelhead"><h2>${t('AI स्मार्ट स्कॅन','AI Smart Scan')}</h2>${pill('Gemini Vision')}</div>
 <div class="filezone"><span class="symbol">📷</span><b>${t('फोटो घ्या किंवा निवडा','Take or upload a photo')}</b><p>${t('दूध · पशुखाद्य · दर पत्रक','Milk · Feed · Rate chart')}</p>
 <input id="scanCamera" type="file" accept="image/*" capture="environment" class="visually-hidden-input" aria-label="Take a register photo">
 <input id="scanFile" type="file" accept="image/jpeg,image/png" class="visually-hidden-input" aria-label="Choose an image from device">
 <div class="actions upload-actions">${btn('📷 '+t('फोटो काढा','Take photo'),'takeScanPhoto','primary')}${btn('▣ '+t('फोटो निवडा','Upload photo'),'selectScanPhoto')}</div>
 <div id="scanFileSummary" class="small-muted" role="status">${t('फोटो निवडलेला नाही','No photo selected')}</div><img id="scanPhotoPreview" class="scan-preview" hidden alt="Selected register photograph"></div>
 <div class="chips" id="scanTypes">${types.map(([k,n])=>`<button class="chip ${k===state.scanType?'active':''}" data-action="scanType" data-value="${k}">${n}</button>`).join('')}</div>
 ${state.scanType==='milk'?`<div class="field"><label>${t('दूध तारीख','Milk date')}</label><input id="aiCollectionDate" type="date" value="${state.entryDay}"></div>
 <div class="field"><label>${t('सत्र','Shift')}</label><select id="aiShift"><option value="morning" ${state.entryShift==='morning'?'selected':''}>${t('सकाळ','Morning')}</option><option value="evening" ${state.entryShift==='evening'?'selected':''}>${t('संध्याकाळ','Evening')}</option></select></div>
`:''}
 <div class="actions">${btn('✦ '+t('Gemini ने फोटो वाचा','Extract with Gemini'),'scanUpload','primary')}</div>
 <div id="scanAiStatus" class="small-muted" role="status">${t('फोटो वाचल्यावर नोंदी येथे दिसतील','Extracted rows will appear here for review')}</div>
 <div class="notice" style="margin-top:14px">${t('AI चुकू शकतो. पिवळ्या/लाल नोंदी तपासून मगच मंजूर करा.','AI can misread handwriting. Check highlighted cells before approval.')}</div></section>
 ${panel(t('मागील स्कॅन','Recent scans'),table([t('तारीख','Date'),t('प्रकार','Type'),t('नोंदी','Rows'),t('स्थिती','Status'),''],recent.map(r=>`<tr class="clickable" data-action="openBatch" data-id="${r.id}"><td>${clean((r.date||'').slice(0,10))}</td><td>${clean(kindLabel(r.kind))}</td><td>${num(r.total_rows)}</td><td>${pill(r.pending_rows?t('तपासा','Review'):t('पूर्ण','Done'),r.pending_rows?'warn':'')}</td><td>›</td></tr>`).join('')))}`;
 const onfile=evt=>selectScanImage(evt.target.files?.[0]);$('#scanCamera').addEventListener('change',onfile);$('#scanFile').addEventListener('change',onfile);
 if(state.scan)renderScanReview();
}
function kindLabel(kind){return ({milk:t('दूध','Milk'),MILK_REGISTER:t('दूध','Milk'),feed:t('पशुखाद्य विक्री','Feed sales'),CATTLE_FEED_PURCHASE:t('पशुखाद्य विक्री','Feed sales'),rate_chart:t('दरपत्रक','Rate chart'),RATE_CHART:t('दरपत्रक','Rate chart')})[kind]||kind}
function selectScanImage(file){if(!file)return;if(!['image/jpeg','image/png'].includes(file.type)){toast(t('JPG किंवा PNG फोटो निवडा','Choose a JPG or PNG photo'),true);return}state.scanSelectedFile=file;const info=$('#scanFileSummary');if(info)info.textContent=file.name+' · '+(file.size/1024/1024).toFixed(1)+' MB';const img=$('#scanPhotoPreview');if(img){if(img.dataset.url)URL.revokeObjectURL(img.dataset.url);const url=URL.createObjectURL(file);img.dataset.url=url;img.src=url;img.hidden=false}}
async function scanUpload(){const file=state.scanSelectedFile||$('#scanFile')?.files[0]||$('#scanCamera')?.files[0];if(!file)throw Error(t('फोटो निवडा','Choose a photo'));
 const kind=state.scanType, auto=false; // Verification is explicit; never auto-send Gemini rows.
 const day=$('#aiCollectionDate')?.value||state.entryDay, shift=$('#aiShift')?.value||state.entryShift;
 const status=$('#scanAiStatus');if(status)status.textContent=t('फोटो वाचला जात आहे…','Reading the image…');
 // Do not make a separate Gemini generation/health call before actual extraction;
 // failed extraction surfaces the provider's actionable error instead.
 const fd=new FormData();fd.append('file',file);
 const query=new URLSearchParams({kind});
 if(auto){query.set('auto_queue_to_check','true');query.set('collection_date',day);query.set('shift',shift)}
 $('#view').innerHTML=loading();try{const result=await api(`/api/scans?${query}`,'POST',fd);
 state.scan=await api(`/api/scans/${result.batch_id}`);if(state.scan.register_type==='MILK_REGISTER')await refreshCustomers().catch(()=>{});state.scanSelectedFile=null;state.scan.provider=result.provider;state.scan.model=result.model;state.scan.auto_queue=result.auto_queue;state.scanType=state.scan.register_type==='CATTLE_FEED_PURCHASE'?'feed':state.scan.register_type==='RATE_CHART'?'rate_chart':'milk';if(state.scan.register_type==='CATTLE_FEED_PURCHASE')await refreshProducts();await go(state.scanType==='milk'?'milk':'scan');
 const summary=state.scan.summary||{};toast(`${num(summary.extracted_rows||0)} ${t('ओळी वाचल्या','rows extracted')} · ${num(summary.matched_rows||0)} ${t('रोल जुळले','rolls matched')} · ${num(result.auto_queue?.queued||0)} ${t('तपासणीत','in Check')}`);
 }catch(e){await go('scan');throw e}}
async function openBatch(id){state.scan=await api(`/api/scans/${id}`);if(state.scan.register_type==='CATTLE_FEED_PURCHASE')await refreshProducts();if(state.scan.register_type==='MILK_REGISTER')await refreshCustomers().catch(()=>{});await go(state.scan.register_type==='MILK_REGISTER'?'milk':'scan')}
// A scan is a reviewable draft, not an authoritative quality test.
function scanCanSelect(r){return !r.approved&&!['queued_to_check','deleted'].includes(r.approval_status)&&
 !!r.customer_id&&Number.isFinite(Number(r.quantity))&&Number(r.quantity)>0&&!r.duplicate_warning&&
 [['fat',15],['snf',20]].every(([key,max])=>Number(r[key])>0&&Number(r[key])<=max);}
function scanQualityWarnings(r){const messages=[];
 if(!r.customer_id)messages.push(t('रोल जुळला नाही','Unknown roll'));
 if(!Number.isFinite(Number(r.quantity))||!(Number(r.quantity)>0))messages.push(t('लिटर ० पेक्षा जास्त हवे','Litres must be positive'));
 else if(Number(r.quantity)>200)messages.push(t('जास्त लिटर · नोंद तपासा','Large volume · verify entry'));
 for(const [key,max,label] of [['fat',15,'FAT'],['snf',20,'SNF']]){
  if(!(Number(r[key])>0&&Number(r[key])<=max))messages.push(`${label} ${t('चुकीचा','invalid')} (0–${max})`);
 }
 if(r.duplicate_warning)messages.push(t('संभाव्य दुबार नोंद','Possible duplicate'));
 if(Number(r.confidence||0)<.9&&!r.corrected_by)messages.push(t('AI विश्वास कमी; फोटो तपासा','Low AI confidence; check photo'));
 return messages;
}
function scanReviewRow(r,type){const milk=type==='milk',can=milk&&scanCanSelect(r),warnings=milk?scanQualityWarnings(r):[];
 const checked=state.scanSelectedIds.has(r.id);
 const selector=milk?`<td><input class="scan-row-select" type="checkbox" data-scan-select="${r.id}" aria-label="${clean(r.extracted_code||r.extracted_name||r.id)}" ${checked?'checked':''} ${can?'':'disabled'}></td>`:'';
 const values=milk?`<td>${fieldBadge(r,'quantity_litres')}</td><td class="${r.fat!==null&&!(Number(r.fat)>0&&Number(r.fat)<=15)?'invalid':''}">${fieldBadge(r,'fat_percent')}</td><td class="${r.snf!==null&&!(Number(r.snf)>0&&Number(r.snf)<=20)?'invalid':''}">${fieldBadge(r,'snf_percent')}</td>`:
 `<td>${clean(jsonField(r,'product_code')||jsonField(r,'product_name')||'—')}</td><td>${fieldBadge(r,'quantity')}</td>`;
 const stateText=r.approval_status==='deleted'?t('काढले','Removed'):r.approval_status==='queued_to_check'?t('तपासणीत','In Check'):r.approved?t('मंजूर','Approved'):
 !r.customer_id?t('रोल जुळला नाही','Unknown roll'):r.duplicate_warning?t('दुबार','Duplicate'):warnings.length?t('तपासा','Review'):t('योग्य','Ready');
 const issue=warnings.length?`<small class="scan-warning" title="${clean(warnings.join('; '))}">${clean(warnings.join(' · '))}</small>`:'';
 return `<tr class="clickable" data-action="reviewRow" data-id="${r.id}" style="${warnings.length?'background:#fffaf0;':''}">${selector}<td class="namecell"><b>${clean(r.extracted_code||r.extracted_name||'—')}</b>${issue}</td>${values}<td>${pill(stateText,warnings.length?'warn':'')}</td><td>✎</td></tr>`;
}
function scanSelectionCount(){const n=state.scanSelectedIds.size;const el=$('#scanSelectedCount');if(el)el.textContent=n+' '+t('निवडल्या','selected');}
function scanSelectEligible(){const b=state.scan;if(!b)return;state.scanSelectedIds=new Set(b.rows.filter(r=>scanCanSelect(r)&&(Number(r.confidence||0)>=.9||r.corrected_by)&&!(r.warnings||[]).length).map(r=>r.id));renderScanReview();}
function scanSelectNone(){state.scanSelectedIds.clear();renderScanReview();}
// V3.30: fixed evidence photograph and a compact, keyboard-first inline verification sheet.
function scanFastStatus(r){if(r.approved||r.approval_status==='queued_to_check')return t('तपासणीत','In Checking');
 if(r.approval_status==='deleted')return t('काढले','Removed');if(state.scanSelectedIds.has(r.id))return t('पुष्टी झाली','Confirmed');
 const warnings=scanQualityWarnings(r);return warnings.length?t('तपासणी आवश्यक','Needs review'):t('पुष्टी बाकी','Confirm');}
function scanFastRows(){const rows=state.scan?.rows||[],q=(state.scanFastQuery||'').trim().toLowerCase(),status=state.scanFastFilter||'all';
 return rows.filter(r=>{const f=state.customers.find(c=>c.id===r.customer_id);
 const match=!q||[r.extracted_code,r.extracted_name,f?.code,f?.name].some(x=>String(x||'').toLowerCase().includes(q));
 if(!match)return false;const locked=r.approved||['queued_to_check','deleted'].includes(r.approval_status),confirmed=state.scanSelectedIds.has(r.id);
 return status==='all'||status==='confirmed'&&confirmed||status==='pending'&&!confirmed&&!locked||status==='issues'&&scanQualityWarnings(r).length>0;});}
function scanFastRowMarkup(r,i){const matched=state.customers.find(c=>c.id===r.customer_id);const warn=scanQualityWarnings(r),confirmed=state.scanSelectedIds.has(r.id),locked=r.approved||['queued_to_check','deleted'].includes(r.approval_status);
 const code=matched?.code||r.extracted_code||'—',name=matched?.name||r.extracted_name||t('रोल जुळला नाही','Unmatched roll');
 const actualRoll=r.extracted_code||'—',differ=matched&&String(actualRoll).trim()!==String(matched.code).trim();
 return `<tr class="scan-fast-row ${warn.length?'scan-fast-warning':''} ${confirmed?'scan-fast-confirmed':''}" data-scan-fast-row="${r.id}">
 <td><button type="button" class="scan-fast-open" data-scan-open="${r.id}" title="${t('Enter दाबून संपादन करा','Press Enter to edit')}">${clean(actualRoll)}</button></td>
 <td class="scan-fast-farmer"><strong>${clean(name)}</strong><small>${matched?clean(matched.code):t('शेतकरी निवडा','Choose farmer')}${differ?' · '+t('रोल तपासा','Check roll'):''}</small></td>
 <td class="numeric">${r.quantity===null?'—':milkDecimal(r.quantity)}</td><td class="numeric">${r.fat===null?'—':milkDecimal(r.fat??'—',true)}</td><td class="numeric">${r.snf===null?'—':milkDecimal(r.snf??'—',true)}</td>
 <td class="numeric">${r.calculated_amount==null?'—':money(r.calculated_amount)}</td>
 <td><span class="scan-fast-state ${warn.length&&!confirmed?'scan-fast-needs':''}" title="${clean(warn.join(' · '))}">${scanFastStatus(r)}</span></td>
 <td>${locked?'<span class="small-muted">—</span>':`<button type="button" class="scan-fast-confirm ${confirmed?'is-on':''}" data-scan-fast-confirm="${r.id}" ${scanCanSelect(r)?'':'disabled'}>${confirmed?t('✓ पुष्टी','Confirmed'):t('पुष्टी करा','Confirm')}</button>`}</td></tr>`;}
function scanFastEditorMarkup(r){const matched=state.customers.find(c=>c.id===r.customer_id);
 return `<tr id="scanFastEditorRow" class="scan-fast-edit-row"><td colspan="8"><div class="scan-fast-edit"><div class="scan-fast-edit-head"><strong>${clean(r.extracted_code||r.id)} · ${t('फोटोशी तुलना / दुरुस्ती','Compare with photo / edit')}</strong><button type="button" id="scanFastClose" aria-label="Close">×</button></div>
 <div class="scan-fast-edit-fields"><label>${t('शेतकरी जुळवा','Matched farmer')}<select id="scanFastFarmer"><option value="">${t('शेतकरी निवडा','Choose farmer')}</option>${state.customers.map(c=>`<option value="${c.id}" ${c.id===r.customer_id?'selected':''}>${clean(c.code)} · ${clean(c.name)}</option>`).join('')}</select></label>
 <label>${t('लिटर','Litres')}<input data-scan-edit="quantity" type="number" min="0.001"  step="0.001" value="${clean(r.quantity??'')}"></label>
 <label>${t('फॅट','FAT')}<input data-scan-edit="fat" type="number" min="0.001" max="15" step="0.001" value="${clean(milkDecimal(r.fat,true))}"></label>
 <label>${t('एस.एन.एफ.','SNF')}<input data-scan-edit="snf" type="number" min="0.001" max="20" step="0.001" value="${clean(milkDecimal(r.snf,true))}"></label>
 <div class="scan-fast-money"><small>${t('अंदाजित रक्कम · अंतिम दर Checking मध्ये','Amount preview · approved in Checking')}</small><output id="scanFastAmount">${r.calculated_amount==null?'—':money(r.calculated_amount)}</output></div></div>
 <details class="scan-fast-more" ${!r.milk_type||!r.collection_date||!r.session?'open':''}><summary>${t('तारीख / सत्र / दुधाचा प्रकार','Date / shift / milk type')}</summary><div class="scan-fast-edit-fields">
 <label>${t('तारीख','Date')}<input id="scanFastDate" type="date" value="${clean(r.collection_date||state.scanTransferDate)}"></label>
 <label>${t('सत्र','Shift')}<select id="scanFastShift"><option value="morning" ${(r.session||state.scanTransferShift)==='morning'?'selected':''}>${t('सकाळ','Morning')}</option><option value="evening" ${(r.session||state.scanTransferShift)==='evening'?'selected':''}>${t('संध्याकाळ','Evening')}</option></select></label>
 <label>${t('दूध','Milk type')}<select id="scanFastMilkType"><option value="">${t('निवडा','Select')}</option><option value="cow" ${r.milk_type==='cow'?'selected':''}>${t('गाय','Cow')}</option><option value="buffalo" ${r.milk_type==='buffalo'?'selected':''}>${t('म्हैस','Buffalo')}</option></select></label></div></details>
 ${scanQualityWarnings(r).length?`<p class="scan-fast-alert">⚠ ${clean(scanQualityWarnings(r).slice(0,3).join(' · '))}</p>`:''}
 <div class="scan-fast-edit-foot"><span id="scanFastMessage" role="status">${t('Enter = पुढील फील्ड · शेवटी Enter = जतन व पुष्टी','Enter advances · last Enter saves and confirms')}</span>
 <button type="button" class="btn primary" id="scanFastSave">${t('जतन करा व पुष्टी करा','Save & Confirm')}</button></div></div></td></tr>`;}
function scanFastUpdateSummary(){const rows=state.scan?.rows||[],done=rows.filter(x=>x.approval_status==='queued_to_check').length,confirmed=state.scanSelectedIds.size;
 const n=$('#scanSelectedCount');if(n)n.textContent=`${confirmed} ${t('पुष्टी','confirmed')}`;
 const c=$('#scanConfirmedCount');if(c)c.textContent=`${confirmed} ${t('पुष्टी झाल्या','confirmed')}`;
 const btn=$('#scanToCheckButton');if(btn)btn.disabled=confirmed===0;
 const summary=$('#scanFastSummary');if(summary)summary.textContent=`${rows.length} ${t('एकूण','total')} · ${confirmed} ${t('पुष्टी','confirmed')} · ${rows.length-done-confirmed} ${t('बाकी','pending')}`;
}
function scanFastDirty(){const el=$('#scanFastEditorRow');if(!el)return false;return el.classList.contains('scan-edit-dirty');}
function scanFastClose(force=false){if(scanFastDirty()&&!force&&!confirm(t('नोंद जतन केलेली नाही. दुरुस्ती रद्द करायची?','Discard this unsaved row?')))return false;
 $('#scanFastEditorRow')?.remove();state.scanActiveId=null;clearTimeout(state.scanFastPreviewTimer);return true;}
function scanFastOpen(id,force=false){const r=state.scan?.rows.find(x=>x.id===Number(id));if(!r)return;
 if(state.scanActiveId===r.id&&!force){$('#scanFastEditorRow [data-scan-edit="quantity"]')?.focus();return;}
 if(!scanFastClose())return;
 if(r.approved||r.approval_status==='queued_to_check'||r.approval_status==='deleted')return;
 const row=$(`[data-scan-fast-row="${r.id}"]`);if(!row)return;state.scanActiveId=r.id;
 row.insertAdjacentHTML('afterend',scanFastEditorMarkup(r));
 const editor=$('#scanFastEditorRow');editor.querySelectorAll('input,select').forEach(el=>el.addEventListener('input',()=>{editor.classList.add('scan-edit-dirty');scanFastScheduleAmount();}));
 $('#scanFastClose').onclick=()=>scanFastClose();$('#scanFastSave').onclick=()=>run(scanFastSave);
 editor.onkeydown=scanFastEditorKeys;editor.scrollIntoView({block:'nearest'});
 editor.querySelector('[data-scan-edit="quantity"]')?.focus();editor.querySelector('[data-scan-edit="quantity"]')?.select();}
function scanFastEditorKeys(e){if(e.key==='Escape'){e.preventDefault();scanFastClose();return;}
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();void run(scanFastSave);return;}
 if(e.key==='Enter'&&e.target.matches('input')){e.preventDefault();const fields=[...$('#scanFastEditorRow').querySelectorAll('[data-scan-edit]')],i=fields.indexOf(e.target);
 if(i>=0&&i<fields.length-1){fields[i+1].focus();fields[i+1].select();}else void run(scanFastSave);}}
function scanFastBody(){const r=state.scan.rows.find(x=>x.id===state.scanActiveId);if(!r)throw Error('Scan row unavailable');
 const selectValue=k=>$('#scanFastEditorRow').querySelector(`[data-scan-edit="${k}"]`).value.trim();
 const litres=selectValue('quantity'),fat=selectValue('fat'),snf=selectValue('snf'),farmerId=Number($('#scanFastFarmer').value),day=$('#scanFastDate').value,shift=$('#scanFastShift').value,milk=$('#scanFastMilkType').value;
 if(!farmerId||!state.customers.some(c=>c.id===farmerId))throw Error(t('नोंदीचा रोल योग्य शेतकऱ्याशी जुळवा','Match the roll to a real farmer'));
 if(!(Number(litres)>0&&Number.isFinite(Number(litres))))throw Error(t('योग्य लिटर भरा','Invalid litres'));
 for(const [v,max,name] of [[fat,15,'FAT'],[snf,20,'SNF']])if(v!==''&&!(Number(v)>0&&Number(v)<=max))throw Error(`${name}: ${t('चुकीचे मूल्य','invalid value')}`);
 if(!/^\d{4}-\d{2}-\d{2}$/.test(day)||!['morning','evening'].includes(shift)||!['cow','buffalo'].includes(milk))throw Error(t('तारीख, सत्र व दुधाचा प्रकार तपासा','Check date, shift and milk type'));
 return {customer_id:farmerId,quantity:litres,fat:fat||null,snf:snf||null,collection_date:day,session:shift,milk_type:milk};}
function scanFastScheduleAmount(){clearTimeout(state.scanFastPreviewTimer);const result=$('#scanFastAmount');if(!result)return;
 result.textContent=t('मोजत आहे…','Calculating…');state.scanFastPreviewTimer=setTimeout(async()=>{
 let data;try{data=scanFastBody()}catch(e){result.textContent=e.message;return;}
 if(data.fat===null||data.snf===null){result.textContent=t('तपासणी बाकी','Pending quality');return;}
 const seq=++state.scanFastPreviewSeq,id=state.scanActiveId;try{const args={farmer_id:data.customer_id,milk_type:data.milk_type,collection_date:data.collection_date,quantity:data.quantity,fat:data.fat,snf:data.snf};const res=ownerLocalQuote(args)||await post('/api/rate-charts/preview',args);
 if(seq===state.scanFastPreviewSeq&&state.scanActiveId===id)result.textContent=money(res.amount);
 }catch(e){if(seq===state.scanFastPreviewSeq&&state.scanActiveId===id)result.textContent=t('दर तपासा','Rate unavailable');}},300);}
function scanFastSame(a,b){return (a===null||a===undefined||a==='')&&(b===null||b===undefined||b==='')||Number.isFinite(Number(a))&&Number(a)===Number(b);}
async function scanFastSave(){const r=state.scan?.rows.find(x=>x.id===state.scanActiveId);if(!r)return;
 const data=scanFastBody(),key=state.scanActiveId,save=$('#scanFastSave');save.disabled=true;$('#scanFastMessage').textContent=t('जतन करत आहे…','Saving…');
 const changed=r.customer_id!==data.customer_id||!scanFastSame(r.quantity,data.quantity)||!scanFastSame(r.fat,data.fat)||!scanFastSame(r.snf,data.snf)
 ||(r.collection_date||'')!==data.collection_date||(r.session||'')!==data.session||(r.milk_type||'')!==data.milk_type;
 try{if(changed){const payload={expected_version:r.version,customer_id:data.customer_id,quantity:Number(data.quantity),fat:data.fat===null?null:Number(data.fat),snf:data.snf===null?null:Number(data.snf),
 collection_date:data.collection_date,session:data.session,milk_type:data.milk_type};
 await put(`/api/scans/rows/${key}`,payload);state.scan=await api(`/api/scans/${state.scan.batch_id}`);
 state.scanSelectedIds.delete(key);}
 const latest=state.scan.rows.find(x=>x.id===key);if(!scanCanSelect(latest))throw Error(t('नोंद जतन झाली, पण रोल/लिटर तपासा','Saved, but farmer/quantity still needs correction'));
 state.scanSelectedIds.add(key);state.scanActiveId=null;const scroll=$('#scanFastScroll'),top=scroll?.scrollTop||0;
 renderMilkPhotoReview(state.scan);const target=$(`[data-scan-fast-row="${key}"]`);if(scroll)$('#scanFastScroll').scrollTop=top;
 const next=target?.nextElementSibling?.querySelector('[data-scan-open]')||target?.querySelector('[data-scan-open]');next?.focus();
 toast(t('फोटोवरून पुष्टी झाली','Confirmed against photo'));
 }catch(e){const msg=$('#scanFastMessage');if(msg)msg.textContent=e.message;throw e;}finally{if(save.isConnected)save.disabled=false;}}
function scanFastToggle(id){const r=state.scan?.rows.find(x=>x.id===Number(id));if(!r||!scanCanSelect(r))return;
 if(state.scanActiveId===r.id&&scanFastDirty()){void run(scanFastSave);return;}
 if(state.scanSelectedIds.has(r.id))state.scanSelectedIds.delete(r.id);else state.scanSelectedIds.add(r.id);
 const tr=$(`[data-scan-fast-row="${id}"]`),on=state.scanSelectedIds.has(r.id);tr?.classList.toggle('scan-fast-confirmed',on);
 const b=tr?.querySelector('[data-scan-fast-confirm]');if(b){b.textContent=on?t('✓ पुष्टी','Confirmed'):t('पुष्टी करा','Confirm');b.classList.toggle('is-on',on);}
 const status=tr?.querySelector('.scan-fast-state');if(status)status.textContent=scanFastStatus(r);
 scanFastUpdateSummary();}
function scanFastRenderTable(){const el=$('#scanFastTableBody');if(!el)return;
 const rows=scanFastRows();el.innerHTML=rows.map(scanFastRowMarkup).join('')||`<tr><td colspan="8" class="empty">${t('या फिल्टरमध्ये नोंदी नाहीत','No matching rows')}</td></tr>`;
 el.querySelectorAll('[data-scan-open]').forEach(button=>button.addEventListener('click',()=>scanFastOpen(Number(button.dataset.scanOpen))));
 el.querySelectorAll('[data-scan-fast-confirm]').forEach(button=>button.addEventListener('click',()=>scanFastToggle(Number(button.dataset.scanFastConfirm))));
 el.querySelectorAll('.scan-fast-row').forEach(row=>row.addEventListener('keydown',e=>{
 if(e.target.matches('[data-scan-open]')&&['ArrowDown','ArrowUp'].includes(e.key)){e.preventDefault();const buttons=[...$('#scanFastTableBody').querySelectorAll('[data-scan-open]')],i=buttons.indexOf(e.target);buttons[Math.max(0,Math.min(buttons.length-1,i+(e.key==='ArrowDown'?1:-1)))]?.focus();}
 }));scanFastUpdateSummary();}
function renderMilkPhotoReview(batch){const old=$('#scanReview');if(old)old.remove();
 if(state.scanSelectionBatch!==batch.batch_id){state.scanSelectionBatch=batch.batch_id;state.scanSelectedIds=new Set();state.scanTransferReport=[];state.scanFastQuery='';state.scanFastFilter='all';
  state.scanTransferDate=batch.rows.find(x=>x.collection_date)?.collection_date||state.entryDay;
  state.scanTransferShift=batch.rows.find(x=>x.session)?.session||state.entryShift;}
 state.scanSelectedIds=new Set([...state.scanSelectedIds].filter(id=>batch.rows.some(x=>x.id===id&&scanCanSelect(x))));
 const failed=state.scanTransferReport.length?`<div class="scan-fast-alert">${state.scanTransferReport.map(x=>`<p>#${x.id} · ${clean(x.reason)}</p>`).join('')}</div>`:'';
 $('#view').insertAdjacentHTML('afterbegin',`<section id="scanReview" class="scan-photo-review">
 <header class="scan-review-head"><div><h2>${t('AI फोटो तपासणी','AI photo verification')}</h2><p>${t('फोटो डावीकडे स्थिर · रोल व लिटर तपासा · Enter ने एका ओळीत दुरुस्ती','Fixed photo · compare roll/litres · Enter edits a single row')}</p></div><b id="scanFastSummary"></b></header>
 <div class="scan-split scan-fast-split"><aside class="scan-photo-column"><div class="scan-photo-tools"><b>▣ ${t('मूळ फोटो','Original photo')}</b><div><button data-scan-zoom="out" type="button">−</button><button data-scan-zoom="reset" type="button">100%</button><button data-scan-zoom="in" type="button">+</button></div></div>
 <div class="scan-photo-viewport" id="scanPhotoViewport"><img id="scanProtectedPhoto" alt="Original milk register photograph"></div></aside>
 <section class="scan-rows-column"><div class="scan-fast-metrics"><span><b>${batch.rows.length}</b> ${t('एकूण','Total')}</span><span><b>${batch.rows.filter(x=>x.approval_status==='queued_to_check').length}</b> ${t('तपासणीत','In Checking')}</span><span><b id="scanSelectedCount">${state.scanSelectedIds.size}</b></span></div>
 <div class="scan-fast-toolbar"><input id="scanFastSearch" type="search" placeholder="${t('रोल किंवा शेतकरी शोधा','Search roll or farmer')}" value="${clean(state.scanFastQuery||'')}">
 <select id="scanFastFilter" aria-label="Filter review rows"><option value="all">${t('सर्व','All')}</option><option value="pending">${t('पुष्टी बाकी','Pending')}</option><option value="confirmed">${t('पुष्टी झाली','Confirmed')}</option><option value="issues">${t('तपासणी आवश्यक','Needs attention')}</option></select>
 <label>${t('तारीख','Date')}<input id="scanCheckDate" type="date" value="${clean(state.scanTransferDate)}"></label><label>${t('सत्र','Shift')}<select id="scanCheckShift"><option value="morning" ${state.scanTransferShift==='morning'?'selected':''}>${t('सकाळ','Morning')}</option><option value="evening" ${state.scanTransferShift==='evening'?'selected':''}>${t('संध्याकाळ','Evening')}</option></select></label></div>
 <div class="scan-row-scroll scan-fast-scroll" id="scanFastScroll"><table class="scan-fast-table"><thead><tr><th>${t('रोल','Roll')}</th><th>${t('शेतकरी','Farmer')}</th><th>L</th><th>FAT</th><th>SNF</th><th>₹</th><th>${t('स्थिती','Status')}</th><th>${t('पुष्टी','Confirm')}</th></tr></thead><tbody id="scanFastTableBody"></tbody></table></div>
 ${failed}<div class="scan-submit scan-fast-footer"><div><b id="scanConfirmedCount">${state.scanSelectedIds.size} ${t('पुष्टी झाल्या','confirmed')}</b><small>↑ ↓ ${t('ओळ','row')} · Enter ${t('संपादन','edit')} · Tab ${t('पुढील','next')}</small></div><button type="button" id="scanToCheckButton" data-action="queueScanCheck" class="btn primary" ${state.scanSelectedIds.size?'':'disabled'}>${t('पुष्टी झालेल्या Checking मध्ये पाठवा','Send confirmed to Checking')} →</button>
 <div id="scanTransferProgress" role="status"></div></div></section></div></section>`);
 $('#scanCheckDate').onchange=e=>state.scanTransferDate=e.target.value;$('#scanCheckShift').onchange=e=>state.scanTransferShift=e.target.value;
 const search=$('#scanFastSearch');let timeout;search.oninput=e=>{state.scanFastQuery=e.target.value;clearTimeout(timeout);timeout=setTimeout(()=>{if(scanFastClose())scanFastRenderTable();},180)};
 $('#scanFastFilter').value=state.scanFastFilter||'all';$('#scanFastFilter').onchange=e=>{if(!scanFastClose()){e.target.value=state.scanFastFilter;return;}state.scanFastFilter=e.target.value;scanFastRenderTable();};
 $('#scanReview').querySelectorAll('[data-scan-zoom]').forEach(button=>button.onclick=()=>{const img=$('#scanProtectedPhoto');if(!img)return;
 const old=Number(img.dataset.zoom||1),next=button.dataset.scanZoom==='reset'?1:Math.max(.75,Math.min(3,old+(button.dataset.scanZoom==='in'?.25:-.25)));
 img.dataset.zoom=String(next);img.style.width=`${next*100}%`;state.scanPhotoZoom=next;});
 scanFastRenderTable();loadProtectedPhoto(batch.batch_id);
}

function renderScanReview(){const batch=state.scan;if(!batch)return;if(batch.register_type==='MILK_REGISTER'){renderMilkPhotoReview(batch);return;}const old=$('#scanReview');if(old)old.remove();
 if(state.scanSelectionBatch!==batch.batch_id){state.scanSelectedIds=new Set();state.scanSelectionBatch=batch.batch_id;state.scanTransferReport=[];
  state.scanTransferDate=batch.rows.find(r=>r.collection_date)?.collection_date||state.entryDay;
  state.scanTransferShift=batch.rows.find(r=>r.session)?.session||state.entryShift;
  // High-confidence rows are preselected; unverified rows require a deliberate choice.
  batch.rows.filter(r=>scanCanSelect(r)&&Number(r.confidence||0)>=.9&&!(r.warnings||[]).length).forEach(r=>state.scanSelectedIds.add(r.id));
 }
 const type=batch.register_type==='MILK_REGISTER'?'milk':batch.register_type==='CATTLE_FEED_PURCHASE'?'feed':batch.register_type==='RATE_CHART'?'rate_chart':'other';
 const rows=batch.rows;state.scanSelectedIds=new Set([...state.scanSelectedIds].filter(id=>rows.some(r=>r.id===id&&scanCanSelect(r))));
 let content='';if(type==='rate_chart')content=chartImportReview(batch);else{
 const problems=rows.filter(r=>type==='milk'&&scanQualityWarnings(r).length&&r.approval_status!=='deleted'&&r.approval_status!=='queued_to_check');
 const headers=type==='milk'?['',t('शेतकरी / सूचना','Roll / warnings'),t('लिटर','Litres'),'FAT','SNF',t('स्थिती','Status'),'']:
 [t('शेतकरी','Farmer'),t('पशुखाद्य','Product'),t('प्रमाण','Quantity'),t('स्थिती','Status'),''];
 const summary=`<div class="stats">${stat(t('एकूण वाचलेल्या ओळी','Extracted rows'),num(rows.length),'','▤')}${stat(t('तपासण्याच्या','Need review'),num(problems.length),'','⚠')}${stat(t('तपासणीत गेलेल्या','Already in Check'),num(rows.filter(r=>r.approval_status==='queued_to_check').length),'','→')}</div>`;
 const actions=type==='milk'?`<div class="scan-transfer-controls" style="border:1px solid #d9e6dc;border-radius:12px;padding:14px;margin:12px 0">
  <div class="actions"><button type="button" class="btn outline" data-action="scanSelectEligible">✓ ${t('विश्वसनीय निवडा','Select high-confidence')}</button><button type="button" class="btn outline" data-action="scanSelectNone">${t('निवड काढा','Clear selection')}</button><strong id="scanSelectedCount">${state.scanSelectedIds.size} ${t('निवडल्या','selected')}</strong></div>
  <div class="formgrid"><label class="field">${t('संकलन तारीख','Collection date')}<input id="scanCheckDate" type="date" value="${clean(state.scanTransferDate)}"></label>
  <label class="field">${t('सत्र','Shift')}<select id="scanCheckShift"><option value="morning" ${state.scanTransferShift==='morning'?'selected':''}>${t('सकाळ','Morning')}</option><option value="evening" ${state.scanTransferShift==='evening'?'selected':''}>${t('संध्याकाळ','Evening')}</option></select></label></div>
  <p class="small-muted">${t('निवडलेल्या रोल आणि लिटरची मूळ फोटोशी खात्री करा. लाल FAT/SNF पुढील Check टप्प्यात नव्याने तपासले जातील; इथे बिल तयार होत नाही.','Verify selected roll numbers and litres against the photo. FAT/SNF are tested in Check; this does not create earnings.')}</p>
  ${btn('→ '+t('निवडलेल्या नोंदी पुढील तपासणीत पाठवा','Send selected rows to Check'),'queueScanCheck','primary')}
  <div class="small-muted" id="scanTransferProgress" role="status"></div></div>`:'';
 content=summary+actions+`<div class="desktop-table" style="overflow:auto">${table(headers,rows.map(r=>scanReviewRow(r,type)).join(''))}</div>
 <div class="mobile-card-list">${rows.map(r=>`<div class="record-card" style="display:flex;gap:10px;align-items:center;${scanQualityWarnings(r).length?'background:#fffaf0;':''}">
 ${type==='milk'?`<input class="scan-row-select" data-scan-select="${r.id}" aria-label="${clean(r.extracted_code||r.id)}" type="checkbox" ${state.scanSelectedIds.has(r.id)?'checked':''} ${scanCanSelect(r)?'':'disabled'}>`:''}
 <button type="button" style="flex:1;text-align:left;border:0;background:transparent" data-action="reviewRow" data-id="${r.id}"><b>${clean(r.extracted_code||r.extracted_name||'—')}</b><br><small>${type==='milk'?`${clean(r.quantity??'—')} L · FAT ${clean(r.fat??'—')} · SNF ${clean(r.snf??'—')}`:clean(jsonField(r,'product_name')||'—')}</small><br><small class="scan-warning">${clean(type==='milk'?scanQualityWarnings(r).join(' · '):'')}</small></button></div>`).join('')}</div>
 <div class="actions" style="margin-top:12px">${btn('＋ '+t('नोंद जोडा','Add row'),'addScanRow')}${type==='milk'?'':btn('✓ '+t('योग्य नोंदी मंजूर करा','Approve eligible'),'approveScan','primary')}</div>`;
 if(state.scanTransferReport.length)content+=`<div class="notice" role="status"><b>${t('अजून दुरुस्ती आवश्यक','Rows still needing attention')}:</b> ${state.scanTransferReport.slice(0,30).map(x=>`<div>#${x.id} ${clean(x.reason)}</div>`).join('')}</div>`;
 }
 const review=`<section id="scanReview" class="panel"><div class="panelhead"><div><h2>${t('AI स्कॅन — सर्व नोंदी','AI scan — all extracted rows')} · ${kindLabel(batch.kind)}</h2><div class="sub">${clean(batch.provider||'AI')} · #${batch.batch_id}</div></div>${pill(batch.status==='approved'?t('पूर्ण','Done'):t('मसुदा','Draft'),batch.status==='approved'?'':'warn')}</div>${content}
 <details style="margin-top:18px"><summary class="small-muted" style="cursor:pointer">${t('मूळ फोटो पहा','View original photo')}</summary><img class="photo" loading="lazy" id="scanProtectedPhoto" alt="Original register photograph"></details></section>`;
 $('#view').insertAdjacentHTML('afterbegin',review);
 $$('.scan-row-select').forEach(el=>{el.addEventListener('click',e=>e.stopPropagation());el.addEventListener('change',e=>{e.stopPropagation();const id=Number(el.dataset.scanSelect);if(el.checked)state.scanSelectedIds.add(id);else state.scanSelectedIds.delete(id);$$(`[data-scan-select="${id}"]`).forEach(peer=>{peer.checked=el.checked});scanSelectionCount();});});
 const dateEl=$('#scanCheckDate'),shiftEl=$('#scanCheckShift');if(dateEl)dateEl.onchange=()=>state.scanTransferDate=dateEl.value;if(shiftEl)shiftEl.onchange=()=>state.scanTransferShift=shiftEl.value;
 loadProtectedPhoto(batch.batch_id);
}
async function loadProtectedPhoto(id){const el=$('#scanProtectedPhoto');if(!el)return;
 const old=state.scanPhotoCache;
 if(old&&old.id===id&&old.token===state.token){el.src=old.url;el.dataset.zoom=String(state.scanPhotoZoom||1);el.style.width=`${100*(state.scanPhotoZoom||1)}%`;return;}
 if(old){URL.revokeObjectURL(old.url);state.scanPhotoCache=null;}
 try{const res=await fetch(`/api/scans/${id}/image`,{headers:{Authorization:`Bearer ${state.token}`}});if(!res.ok)throw Error(`HTTP ${res.status}`);
 const blob=await res.blob(),url=URL.createObjectURL(blob);state.scanPhotoCache={id,token:state.token,url};
 if(el.isConnected){el.src=url;el.dataset.zoom=String(state.scanPhotoZoom||1);el.style.width=`${100*(state.scanPhotoZoom||1)}%`;}}
 catch{const info=$('#scanPhotoViewport');if(info)info.setAttribute('aria-label','Could not load protected photograph');}}
function scanRowDialog(id){const r=state.scan?.rows.find(r=>r.id===Number(id));if(!r)return;
 const type=state.scan.register_type;
 let fields=`<div class="formgrid">${select('reviewCustomer',t('शेतकरी','Farmer'),customerOptions(),r.customer_id)}${input('reviewQty',t('प्रमाण / लिटर','Quantity / Litres'),r.quantity??'','number','min="0.001"  step="0.001"')}`;
 if(type==='MILK_REGISTER')fields+=`${input('reviewFat','FAT %',r.fat??'','number','min="0.01" max="15" step="0.01"')}${input('reviewSnf','SNF %',r.snf??'','number','min="0.01" max="20" step="0.01"')}${input('reviewDate',t('तारीख','Date'),r.collection_date||today(),'date')}${select('reviewSession',t('सत्र','Session'),[['',t('निवडा','Select')],['morning',t('सकाळ','Morning')],['evening',t('संध्याकाळ','Evening')]],r.session||'')}${select('reviewMilkType',t('दूध','Milk'),[['',t('निवडा','Select')],['cow',t('गाय','Cow')],['buffalo',t('म्हैस','Buffalo')]],r.milk_type||'')}`;
 else {const code=jsonField(r,'product_code'),name=jsonField(r,'product_name');
 const match=state.products.find(p=>p.product_code.toLowerCase()===String(code).toLowerCase()||p.product_name.toLowerCase()===String(name).toLowerCase());
 fields+=select('reviewProduct',t('पशुखाद्य निवडा','Select actual feed'),productOptions(),match?.id||'');}
 fields+='</div>';
 const amounts=type==='MILK_REGISTER'?`<div class="moneyline"><span>${t('दर / लिटर','Rate / L')}</span><b>${r.rate_per_litre!==null?money(r.rate_per_litre):'—'}</b></div><div class="moneyline total"><span>${t('रक्कम','Amount')}</span><span>${r.calculated_amount!==null?money(r.calculated_amount):'—'}</span></div>`:'';
 const notices=(r.warnings||[]).slice(0,3).map(w=>`<small style="display:block;color:var(--ambertext)">⚠ ${clean(w)}</small>`).join('');
 if(type==='MILK_REGISTER'&&$('#scanInlineEditor')){
  state.editTarget=r.id;state.scanSelectedIds.delete(r.id);
  const container=$('#scanInlineEditor');container.hidden=false;
  container.innerHTML=`<div class="scan-editor-head"><b>${clean(r.extracted_code||r.extracted_name||r.id)} · ${t('तपासणी / दुरुस्ती','Review / correct')}</b><button type="button" id="scanCloseInline">✕</button></div>${fields}${notices}<p class="small-muted">${t('सुधारणा जतन केल्यानंतर फोटो तपासून पुष्टी करा.','After saving, compare with the photo and explicitly confirm.')}</p><p id="scanRowError" class="invalid" role="alert"></p><button type="button" class="btn primary" id="scanSaveInline">${t('दुरुस्ती जतन करा','Save correction')}</button>`;
  $('#scanCloseInline').onclick=()=>{container.hidden=true;container.innerHTML=''};
  $('#scanSaveInline').onclick=()=>saveScanRow();
  container.scrollIntoView({block:'nearest',behavior:'smooth'});return;
 }
 state.editTarget=r.id;showModal(`${clean(r.extracted_code||r.extracted_name)} · ${t('तपशील','Details')}`,`<div class="stack">${r.approved?'<div class="notice">Approved record (read only).</div>':''}${fields}${amounts}${notices}<p id="scanRowError" class="invalid" role="alert"></p></div>`,r.approved?'':btn(t('जतन करा आणि दर पुन्हा मोजा','Save and recalculate'),'saveScanRow','primary'))}
function readScanField(id,label,max,previous){const text=value(id).trim(),original=previous===null||previous===undefined?'':String(previous);
 if(text===original)return {changed:false};
 if(text==='')return {changed:true,value:null};
 const n=Number(text);if(!Number.isFinite(n)||n<=0||n>max)throw Error(`${label}: ${Number.isFinite(max)?t('० पेक्षा मोठे आणि','must be >0 and ≤')+' '+max:t('० पेक्षा मोठे हवे','must be positive')}`);
 return {changed:true,value:n};}
async function saveScanRow(){const r=state.scan.rows.find(x=>x.id===state.editTarget);if(!r)return;
 const err=$('#scanRowError');if(err)err.textContent='';
 try{
 const body={expected_version:r.version,customer_id:Number(value('reviewCustomer'))||null};
 const qty=readScanField('reviewQty',t('लिटर','Litres'),Infinity,r.quantity);if(qty.changed)body.quantity=qty.value;
 if(state.scan.register_type==='MILK_REGISTER'){
  for(const [id,label,max,key] of [['reviewFat','FAT',15,'fat'],['reviewSnf','SNF',20,'snf']]){const v=readScanField(id,label,max,r[key]);if(v.changed)body[key]=v.value;}
  Object.assign(body,{collection_date:value('reviewDate')||null,session:value('reviewSession')||null,milk_type:value('reviewMilkType')||null});
 }else{const product=state.products.find(p=>p.id===Number(value('reviewProduct')));if(!product)throw Error(t('योग्य पशुखाद्य निवडा','Choose a registered feed product'));Object.assign(body,{product_code:product.product_code,product_name:product.product_name});}
 await put(`/api/scans/rows/${r.id}`,body);
 const wasInline=!!$('#scanInlineEditor');if(!wasInline)closeModal();state.scanSelectedIds.delete(r.id);
 state.scan=await api(`/api/scans/${state.scan.batch_id}`);
 if(wasInline)renderMilkPhotoReview(state.scan);else await go(state.scan.register_type==='MILK_REGISTER'?'milk':'scan',{entry:true});
 toast(t('नोंद जतन झाली. फोटोशी तपासून पुन्हा पुष्टी करा.','Saved. Verify against photo and confirm.'));
 }catch(error){if(err)err.textContent=error.message;else toast(error.message,true);}
}
function addScanRowDialog(){const b=state.scan;if(!b||b.register_type==='RATE_CHART')return;
 const milk=b.register_type==='MILK_REGISTER';showModal(t('हाताने नोंद जोडा','Add missing row'),`<div class="formgrid">${select('newRowCustomer',t('शेतकरी','Farmer'),customerOptions())}${input('newRowQty',t('प्रमाण','Quantity'),'','number','step="0.001"')}${milk?`${input('newRowFat','FAT %','','number','step="0.01"')}${input('newRowSnf','SNF %','','number','step="0.01"')}${select('newRowType',t('दूध','Milk type'),[['cow',t('गाय','Cow')],['buffalo',t('म्हैस','Buffalo')]])}${select('newRowSession',t('सत्र','Session'),[['morning',t('सकाळ','Morning')],['evening',t('संध्याकाळ','Evening')]])}`:`${select('newRowProduct',t('पशुखाद्य','Product'),productOptions())}`}${input('newRowDate',t('तारीख','Date'),today(),'date')}</div>`,btn(t('नोंद जोडा','Add entry'),'saveNewRow','primary'))}
async function saveNewRow(){const b=state.scan,milk=b.register_type==='MILK_REGISTER';let body={customer_id:Number(value('newRowCustomer')),quantity:Number(value('newRowQty')),
 collection_date:value('newRowDate')};
 if(milk)Object.assign(body,{fat:Number(value('newRowFat')),snf:Number(value('newRowSnf')),milk_type:value('newRowType'),session:value('newRowSession')});
 else{const product=state.products.find(p=>p.id===Number(value('newRowProduct')));if(!product)throw Error(t('पशुखाद्य निवडा','Choose product'));Object.assign(body,{product_code:product.product_code,product_name:product.product_name})}
 await post(`/api/scans/${b.batch_id}/rows`,body);closeModal();state.scan=await api(`/api/scans/${b.batch_id}`);await go(b.register_type==='MILK_REGISTER'?'milk':'scan');toast(t('नोंद जोडली','Row added'))}
async function queueScanCheck(){const b=state.scan;if(!b||b.register_type!=='MILK_REGISTER')return;
 const selected=b.rows.filter(r=>state.scanSelectedIds.has(r.id)&&scanCanSelect(r));
 if(!selected.length)throw Error(t('आधी योग्य रोल व लिटर असलेल्या नोंदी निवडा','Select matched farmers with valid litres first'));
 const day=$('#scanCheckDate')?.value||state.scanTransferDate,shift=$('#scanCheckShift')?.value||state.scanTransferShift;
 if(!/^\d{4}-\d{2}-\d{2}$/.test(day)||!['morning','evening'].includes(shift))throw Error(t('तारीख आणि सत्र तपासा','Choose collection date and shift'));
 if(!confirm(t(`${selected.length} निवडलेल्या रोल/लिटर फोटोवरून तपासले आहेत? नोंदी FAT/SNF तपासणी टप्प्यात पाठवायच्या?`,
 `Have you verified roll numbers and litres for ${selected.length} selected rows against the photo? Send them to Check for FAT/SNF testing?`)))return;
 const url=`/api/v3/owner/workflow/scans/${b.batch_id}/to-check`,queued=[],failed=[];
 const progress=$('#scanTransferProgress');
 async function sendGroup(group){if(!group.length)return;
  try{const result=await post(url,{row_ids:group.map(r=>r.id),reviewed_row_ids:group.map(r=>r.id),collection_date:day,shift});
   queued.push(...group.map(r=>r.id));if(progress)progress.textContent=`${queued.length}/${selected.length} ${t('तपासणीत पाठवल्या','sent to Check')}`;
  }catch(error){if(group.length===1||error.status && ![409,422,404].includes(error.status)){
   group.forEach(r=>failed.push({id:r.id,reason:error.message}));return;
  }const middle=Math.floor(group.length/2);await sendGroup(group.slice(0,middle));await sendGroup(group.slice(middle));}
 }
 const available=[],scope=ownerOfflineScope(),store=window.DairyAIOwnerOffline;
 for(const r of selected){
  const f=state.customers.find(c=>Number(c.id)===Number(r.customer_id));
  if(!f){failed.push({id:r.id,reason:'शेतकरी तपासा'});continue;}
  const body={expected_farmer_id:f.id,collection_date:day,shift,milk_type:defaultMilkType(f)};
  const existing=await store.findMilk(scope,body);
  if(existing?.local){failed.push({id:r.id,reason:'या शेतकऱ्याची नोंद फोनमध्ये आधीच आहे'});continue;}
  available.push(r);
 }
 for(let i=0;i<available.length;i+=25)await sendGroup(available.slice(i,i+25));
 state.entryDay=day;state.entryShift=shift;state.scanTransferReport=failed;
 // Refresh from the authoritative server even when some rows were rejected.
 state.scan=await api(`/api/scans/${b.batch_id}`);state.scanSelectedIds.clear();
 if(queued.length&&failed.length===0){state.scan=null;await go('check');}
 else await go('milk');
 toast(`${queued.length} ${t('नोंदी तपासणीत','rows sent to Check')} · ${failed.length} ${t('बाकी दुरुस्तीसाठी','need correction')}`,!!failed.length);
}
async function approveScan(){const b=state.scan;if(!b)return;const selected=b.rows.filter(r=>!r.approved&&r.approval_status!=='deleted'&&r.customer_id&&Number(r.quantity)>0&&
   (b.register_type!=='MILK_REGISTER'||r.calculation_status==='CALCULATED'));
 if(!selected.length)throw Error(t('मंजुरीसाठी योग्य नोंदी नाहीत','No eligible rows to approve'));
 if(!confirm(t(`${selected.length} नोंदी मंजूर करून खात्यात जतन करायच्या?`,`Approve ${selected.length} rows and post to ledger?`)))return;
 let result;if(b.register_type==='MILK_REGISTER')result=await post(`/api/scans/${b.batch_id}/approve`,{row_ids:selected.map(r=>r.id)});
 else if(b.register_type==='CATTLE_FEED_PURCHASE')result=await post(`/api/v2/feed/scans/${b.batch_id}/approve`,{row_ids:selected.map(r=>r.id),sale_date:today()});
 else throw Error('Unsupported batch kind');
 state.scan=await api(`/api/scans/${b.batch_id}`);await go('scan');toast(result.errors?.length?result.errors.join('; '):t('नोंदी मंजूर झाल्या','Entries approved'));
}
function feedStockMarkup(d){
 const rows=d.products||[];
 return '<div class="v521-stock-summary"><div><small>'+t('उपलब्ध साठ्याची किंमत','Available stock value')+'</small><strong>'+v521HubMoney(d.total_inventory_value)+'</strong></div><div><b>'+num(rows.length)+' '+t('खाद्य प्रकार','feed types')+'</b>'+((d.low_stock_alerts||[]).length?'<small class="feed-stock-warning">'+t('कमी साठा','Low stock')+' · '+num(d.low_stock_alerts.length)+'</small>':'')+'</div></div><div class="v521-stock-grid">'+(rows.map(p=>'<button type="button" class="v521-stock-card" data-action="v509StockDetail" data-id="'+Number(p.id)+'"><span class="v521-stock-name"><span class="v520-card-icon">'+dairyNavIcon('warehouse')+'</span><b>'+clean(p.product_name)+'</b><span aria-hidden="true">›</span></span><strong class="v521-stock-qty">'+feedQuantity(p.available_quantity)+' <small>'+clean(feedUnit(p.unit))+'</small></strong>'+(p.low_stock?'<small class="feed-stock-warning">'+t('कमी साठा','Low stock')+'</small>':'')+'<span class="v521-stock-rates"><span><small>'+t('खरेदी दर','Buy rate')+'</small><b>'+v519FeedMoney(p.purchase_price)+'</b></span><span><small>'+t('विक्री दर','Sell rate')+'</small><b>'+v519FeedMoney(p.selling_price)+'</b></span></span><span class="v521-stock-value"><small>'+t('साठ्याची किंमत','Stock value')+'</small><b>'+v521HubMoney(p.stock_value)+'</b></span></button>').join('')||empty(t('साठा नाही','No stock')))+'</div>';
}

// Single-row feed and stock entry. All writes continue through existing validated APIs.
const feedQuickUI={scope:'',product:'',centre:'',stockDay:'',stockProduct:'',stockRequest:null,saleRequest:null,busy:false,seq:0};
function v514ReceiptKey(scope){return 'dairyai-v514-receipt:'+scope;}
function v514ReceiptRecovery(scope){try{const r=JSON.parse(globalThis.localStorage?.getItem(v514ReceiptKey(scope))||'null');return r?.id&&r.body?.lines?.length&&r.sig===JSON.stringify(r.body)?r:null;}catch{return null;}}
function v514ReceiptStore(scope,request){if(!scope||!globalThis.localStorage)throw Error(t('फोनवर खरेदी सुरक्षित जतन करता आली नाही','Could not safeguard the purchase on this device'));const key=v514ReceiptKey(scope);if(request){const data=JSON.stringify(request);localStorage.setItem(key,data);if(localStorage.getItem(key)!==data)throw Error(t('फोनवर खरेदी जतन झाली नाही','Purchase recovery could not be saved'));}else localStorage.removeItem(key);}
function feedQuickScope(){
 const scope=ownerOfflineScope();if(feedQuickUI.scope!==scope){Object.assign(feedQuickUI,{scope,dayEntries:null,purchaseDuplicate:null,accountDealer:'',v520AccountOpen:false,v520FocusHistory:false,historyDealer:'',purchaseHistoryMode:'term',product:'',centre:storageRead(localStorage,'milk-centre:'+scope)||'',stockDay:dairyDay(),saleDay:dairyDay(),saleDateTerm:dairyDay(),purchaseDateTerm:dairyDay(),historyDay:dairyDay(),historyOpen:false,stockProduct:'',stockRequest:null,receiptDraft:[],saleRequest:null,stockDetailId:null,adjustRequest:null,purchaseHistoryDay:dairyDay(),historyReturnMode:null,dealer:'',dealers:[],accountsDay:dairyDay(),seq:0});feedQuickUI.v525RegisterContext=null;feedQuickUI.v525LegacyHistory=false;feedQuickUI.v521Context=false;feedQuickUI.v521FocusProduct=false;feedQuickUI.v521ReceiptReturn=false;feedQuickUI.purchase516=null;feedQuickUI.purchase516LoadError=null;try{feedQuickUI.purchase516=v516LoadPurchase(scope);}catch(error){feedQuickUI.purchase516LoadError=error;}feedQuickUI.v516FromHistory=false;const r=v514ReceiptRecovery(scope);if(r)Object.assign(feedQuickUI,{stockRequest:r,stockDay:r.body.purchase_date,dealer:String(r.body.dealer_id)});}
}
function v513LineTotal(q,rate){
 const qty=BigInt(Math.round(Number(q)*1000)), cents=BigInt(Math.round(Number(rate)*100));
 return (Number((qty*cents+500n)/1000n)/100).toFixed(2);
}
function v513PayLabel(mode){return ({BILL:t('बिल','Bill'),CASH:t('रोख','Cash'),UPI:'UPI'})[mode||'BILL']||'';}
function feedQuickMarkup(){
 const centre=feedQuickUI.centre,ctx=feedQuickUI.v525RegisterContext,farmer=state.customers.find(f=>Number(f.id)===Number(ctx?.farmer));
 return `<form id="feedQuickForm" class="v456-register-form">
 <div class="v518-summary"><input id="feedQuickDay" type="date" aria-label="${t('तारीख','Date')}" max="${ctx?.end||dairyDay()}" ${ctx?.start?'min="'+ctx.start+'"':''} value="${feedQuickUI.saleDay||dairyDay()}"><span id="v486FeedCount">${t('नोंदी','Entries')} —</span><b id="v518QuickFeedTotal">—</b></div>
 <div id="feedQuickHistory" class="dai-live-register"></div>
 <div class="v509-identity"><label class="field"><span>${t('रोल','Roll')}</span><input id="feedQuickRoll" ${farmer?'readonly value="'+clean(farmer.code)+'" tabindex="-1"':''} inputmode="numeric" enterkeyhint="next" autocomplete="off" data-marathi-phonetic="off" required></label><label class="field"><span>${t('शेतकरी · केंद्र','Farmer · centre')}</span><output id="feedQuickName" class="v509-identity-name" aria-live="polite"></output></label></div>
 <div id="v509CentreChoice" hidden>${select('feedQuickCentre',t('केंद्र','Centre'),[['',t('केंद्र निवडा','Select centre')],...state.centers.map(c=>[c.id,c.name])],centre)}</div>
 <div class="v509-product-field">${select('feedQuickProduct',t('पशुखाद्य','Feed'),productOptions(),feedQuickUI.product)}<small id="v514FeedStock" class="v513-pay-info" hidden></small></div>
 <div class="v509-quantity-line">${input('feedQuickQty',t('प्रमाण','Quantity'),'','number','min="0.001" step="0.001" inputmode="decimal" enterkeyhint="done" required')}<div id="feedQuickPrice" class="v456-entry-price" hidden></div></div>
 <div class="v513-payment-line">${select('feedQuickPayment',t('पेमेंट','Payment'),[['BILL',t('दूध बिलातून','Milk bill deduction')],['CASH',t('आत्ता रोख जमा','Cash received now')],['UPI',t('आत्ता UPI दिले','UPI received now')]],'BILL')}<div id="feedQuickPaymentInfo" class="v513-pay-info" aria-live="polite"></div></div>
 <p class="v519-duplicate" id="v519FeedDuplicate" role="status" hidden></p><div class="dai-register-action v519-desktop-save"><button class="btn primary" type="submit">${t('जतन व पुढे','Save & next')} →</button></div></form>`;
}
function feedQuickFarmer(){
 if(feedQuickUI.v525RegisterContext?.farmer)return state.customers.find(f=>Number(f.id)===Number(feedQuickUI.v525RegisterContext.farmer)&&f.active!==false)||null;
 const roll=value('feedQuickRoll').trim().replace(/[०-९]/g,c=>String(c.charCodeAt(0)-0x966)),centre=Number(value('feedQuickCentre'));
 const matches=state.customers.filter(c=>String(c.code)===roll&&c.active!==false);
 if(matches.length===1)return matches[0];const within=matches.filter(c=>Number(c.center_id)===centre);return within.length===1?within[0]:null;
}
function v519FeedDuplicate(farmer,product,day,exclude=null){
 return (feedQuickUI.dayEntries?.day===day?feedQuickUI.dayEntries.rows:[]).find(r=>Number(r.farmer_id)===Number(farmer)&&Number(r.product_id)===Number(product)&&r.request_id!==exclude);
}
function v519DuplicateText(r){return t('खाद्य आधीच नोंदले आहे','Feed already recorded')+(r?' · '+feedQuantity(r.quantity)+' · '+money(r.amount||0):'');}
async function v519LoadFeedDay(day,scope,form){
 if(!form)return;const seq=(feedQuickUI.dayKeySeq||0)+1;feedQuickUI.dayKeySeq=seq;
 try{
  const d=await api('/api/v3/register/feed/day-entries?'+qs({day}),'GET',null,{fresh:navigator.onLine!==false});
  if(scope!==ownerOfflineScope()||!form.isConnected||value('feedQuickDay')!==day||seq!==feedQuickUI.dayKeySeq)return;
  feedQuickUI.dayEntries={day,rows:d.rows||[]};
 }catch{}
 const pending=await window.DairyAIOwnerOffline?.queueList(scope).catch(()=>[])||[];
 if(scope!==ownerOfflineScope()||!form.isConnected||value('feedQuickDay')!==day||seq!==feedQuickUI.dayKeySeq)return;
 const rows=feedQuickUI.dayEntries?.day===day?feedQuickUI.dayEntries.rows.filter(r=>!r.local):[];
 for(const r of pending)for(const b of (r.path==='/api/feed/sales'?[r.body]:r.path==='/api/feed/sales/bulk'?r.body.sales||[]:[]))if(b.sale_date===day)for(const i of b.items||[])if(!rows.some(x=>x.request_id===r.id&&Number(x.product_id)===Number(i.product_id)))rows.push({farmer_id:b.customer_id,product_id:i.product_id,quantity:i.quantity,amount:v513LineTotal(i.quantity,state.products.find(p=>Number(p.id)===Number(i.product_id))?.selling_price||0),request_id:r.id,local:true});
 feedQuickUI.dayEntries={day,rows};
 form.dispatchEvent(new Event('input',{bubbles:true}));
}
async function refreshFeedQuick(animate=null){
 const host=$('#feedQuickHistory');if(!host)return;const scope=ownerOfflineScope(),day=value('feedQuickDay'),seq=++feedQuickUI.seq,store=window.DairyAIOwnerOffline;
 const current=()=>host.isConnected&&scope===ownerOfflineScope()&&seq===feedQuickUI.seq&&day===value('feedQuickDay');
 if(host.dataset.day!==day){host.dataset.day=day;host.innerHTML='';}const ctx=feedQuickUI.v525RegisterContext,fixed=ctx?.farmer,from=ctx?.start||day;const path='/api/v3/owner/term-ledger/feed?'+qs({start:from,end:day,farmer_id:fixed||null,all_history:fixed?true:null,sort:'desc',include_voided:false,limit:8});
 let rows=[],unavailable=false;
 try{const data=await api(path,'GET',null,{fresh:navigator.onLine!==false});rows=(data.rows||[]).map(r=>({...r,amount:r.line_total,rate:r.price,request_id:r.client_request_id||r.item_id}));}catch(e){unavailable=true;}
 const queue=await store?.queueList(scope).catch(()=>[])||[];
 const serverRequests=new Set(rows.map(r=>r.client_request_id));
 const pending=queue.filter(r=>r.path==='/api/feed/sales'&&r.body.sale_date<=day&&(fixed?Number(r.body.customer_id)===Number(fixed):r.body.sale_date>=from)&&!serverRequests.has(r.id)).sort((a,b)=>b.at-a.at).flatMap(r=>(r.body.items||[]).map(i=>({request_id:r.id,date:r.body.sale_date,code:state.customers.find(c=>c.id===r.body.customer_id)?.code,name:state.customers.find(c=>c.id===r.body.customer_id)?.name||String(r.body.customer_id),product:state.products.find(p=>p.id===i.product_id)?.product_name,quantity:i.quantity,payment_mode:r.body.payment_mode||'BILL',rate:state.products.find(p=>p.id===i.product_id)?.selling_price,amount:Number(i.quantity)*Number(state.products.find(p=>p.id===i.product_id)?.selling_price||0),local:true,canDelete:!r.retry_count&&!r.error&&!r.sync_attempted,error:r.error&&!r.retry_exhausted})));
 if(current()){if(!fixed&&(!feedQuickUI.dayEntries||feedQuickUI.dayEntries.day!==day))feedQuickUI.dayEntries={day,rows:rows.filter(r=>r.date===day).map(r=>({...r,request_id:r.client_request_id||r.request_id}))};void v519LoadFeedDay(day,scope,$('#feedQuickForm'));feedQuickUI.recentRows=rows;const count=$('#v486FeedCount');if(count){count.textContent=t('नोंदी','Entries')+' —';void api('/api/v3/register/feed/summary?'+qs({start:day,end:day,group:'date',farmer_id:fixed||null}),'GET',null,{fresh:navigator.onLine!==false}).then(d=>{if(current()){count.textContent=t('नोंदी','Entries')+' '+d.count+(pending.length?' · ◷ '+new Set(pending.map(r=>r.request_id)).size:'');const total=$('#v518QuickFeedTotal');if(total)total.textContent=d.total==null?'—':money(d.total);}}).catch(()=>{});}host.innerHTML=flowingRegisterMarkup([...pending,...rows].sort((a,b)=>String(b.date||day).localeCompare(String(a.date||day))).slice(0,2),{kind:'feed',animate});if(unavailable)host.insertAdjacentHTML('beforeend',`<small class="register-read-note">${t('संपूर्ण नोंदवही उपलब्ध नाही','Full register unavailable')}</small>`);ownerKeepFocusedVisible();}
}
function bindFeedQuick(){
 const form=$('#feedQuickForm');if(!form)return;
 if(!feedQuickUI.product&&state.products.length)$('#feedQuickProduct').value=String(DairyAIRegister486.rankedProducts(state.products)[0].id);
 DairyAIRegister486.productChoices($('#feedQuickProduct'),state.products,t,{desktopInline:true,quantity:$('#feedQuickQty'),keyboard:true,filter:p=>Number(p.selling_price)>0});
 $$('[data-feed-quick-day]').forEach(b=>b.onclick=()=>{if(feedQuickUI.busy)return;if(value('feedQuickQty')&&!confirm(t('अपूर्ण नोंद सोडायची?','Discard unfinished entry?')))return;feedQuickUI.saleDay=v500ShiftDay(value('feedQuickDay'),Number(b.dataset.feedQuickDay));void go('feed');});
 const ctx=feedQuickUI.v525RegisterContext,fixed=!!ctx?.farmer;const dayField=$('#feedQuickDay');dayField.onchange=()=>{if(!validCalendarDate(dayField.value)||dayField.value>(ctx?.end||dairyDay())||ctx?.start&&dayField.value<ctx.start||feedQuickUI.busy||(value('feedQuickQty')&&!confirm(t('अपूर्ण नोंद सोडायची?','Discard unfinished entry?')))){dayField.value=feedQuickUI.saleDay;return;}feedQuickUI.saleDay=dayField.value;feedQuickUI.dayEntries=null;void go('feed');};
 const centre=$('#feedQuickCentre');if(state.centers.length===1)centre.value=String(state.centers[0].id);
 const update=()=>{const f=feedQuickFarmer(),p=state.products.find(p=>p.id===Number(value('feedQuickProduct'))),q=Number(value('feedQuickQty')),name=$('#feedQuickName'),price=$('#feedQuickPrice'),matches=DairyAIRegister486.rollMatches(state.customers.filter(c=>c.active!==false),value('feedQuickRoll'));name.hidden=false;name.textContent=f?f.name+' · '+centerLabel(f.center_id):matches.length>1?t('केंद्र निवडा','Choose centre'):'';name.title=name.textContent;$('#v509CentreChoice').hidden=fixed||matches.length<=1;const stock=$('#v514FeedStock');if(stock)stock.textContent=p?t('साठा ','Stock ')+feedQuantity(p.available_quantity??p.stock_quantity)+' '+feedUnit(p.unit):'';price.hidden=!(p&&Number.isFinite(q)&&q>0);price.innerHTML=p&&Number.isFinite(q)&&q>0?`<strong>${money(v513LineTotal(q,p.selling_price))}</strong>`:'';
 const duplicate=f&&p&&v519FeedDuplicate(f.id,p.id,value('feedQuickDay'),feedQuickUI.saleRequest?.id);const hint=$('#v519FeedDuplicate');hint.hidden=!duplicate;hint.textContent=duplicate?v519DuplicateText(duplicate):'';$('#feedQuickQty').setAttribute('aria-invalid',String(!!duplicate));
 const mode=value('feedQuickPayment')||'BILL',info=$('#feedQuickPaymentInfo');info.textContent=p&&Number.isFinite(q)&&q>0?(mode==='BILL'?t('बिलातून कपात ','Bill deduction '):t('आत्ता जमा · बिल कपात ₹0 · ','Received now · bill deduction ₹0 · '))+money(v513LineTotal(q,p.selling_price)):'';};
 form.addEventListener('input',update);form.addEventListener('change',update);
 centre.onchange=()=>{feedQuickUI.centre=centre.value;update();};

 $('#feedQuickRoll').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();if(feedQuickFarmer()){$('#feedQuickProduct')._v513Focus?.();}else if(!centre.value)centre.focus();else toast(t('रोल व केंद्र तपासा','Check roll and centre'),true);}};
 $('#feedQuickProduct').onchange=update;
 form.querySelector('[type=submit]').onpointerdown=e=>{if(e.pointerType!=='mouse'&&document.activeElement?.closest('#feedQuickForm'))e.preventDefault();};
 form.onsubmit=e=>{e.preventDefault();void run(saveFeedQuick);};
 window.DairyAIEntryKeys?.bind(form,{fields:()=>[...(fixed?[]:['#feedQuickRoll',...(!$('#v509CentreChoice').hidden?['#feedQuickCentre']:[])]),'#feedQuickProduct','#feedQuickQty','#feedQuickPayment'].map(id=>$(id)),validate:el=>el.id==='feedQuickRoll'?!$('#v509CentreChoice').hidden||!!feedQuickFarmer():el.id==='feedQuickCentre'?!!feedQuickFarmer():el.id==='feedQuickQty'?Number(el.value)>0:true,save:()=>form.requestSubmit()});
 update();if(fixed)$('#feedQuickProduct')._v513Focus?.();void refreshFeedQuick();v486Advise('feedQuickQty',()=>({kind:'feed',day:value('feedQuickDay'),farmer_id:feedQuickFarmer()?.id,product_id:value('feedQuickProduct'),quantity:value('feedQuickQty'),unit:state.products.find(p=>p.id===Number(value('feedQuickProduct')))?.unit}));
}
async function saveFeedQuick(){
 const form=$('#feedQuickForm');if(!form||feedQuickUI.busy)return;
 const farmer=feedQuickFarmer(),product=state.products.find(p=>p.id===Number(value('feedQuickProduct'))),quantity=value('feedQuickQty'),sale_date=value('feedQuickDay');
 if(product&&Number(product.selling_price)<=0)throw Error(t('विक्री दर आधी भरा','Set the selling rate first'));
 if(!farmer||!product||!/^\d+(?:\.\d{1,3})?$/.test(quantity)||!Number.isFinite(Number(quantity))||!(Number(quantity)>0)||!validCalendarDate(sale_date)||sale_date>dairyDay())throw Error(t('रोल, केंद्र, पशुखाद्य आणि प्रमाण तपासा','Check roll, centre, feed and quantity'));
 const payment_mode=value('feedQuickPayment')||'BILL',received_amount=payment_mode==='BILL'?null:v513LineTotal(quantity,product.selling_price),body={customer_id:farmer.id,sale_date,items:[{product_id:product.id,quantity,expected_selling_price:String(product.selling_price)}],payment_mode,received_amount,auto_notify:true},sig=JSON.stringify(body),scope=ownerOfflineScope();
 if(feedQuickUI.saleRequest?.sig!==sig)feedQuickUI.saleRequest={sig,id:milkRequestId()};
 const id=feedQuickUI.saleRequest.id;const duplicate=v519FeedDuplicate(farmer.id,product.id,sale_date,id);if(duplicate){const hint=$('#v519FeedDuplicate');hint.hidden=false;hint.textContent=v519DuplicateText(duplicate);return;}feedQuickUI.busy=true;const controls=[...form.elements].filter(el=>!el.disabled);controls.forEach(el=>el.disabled=true);
 try{
  const saved=await ownerDurablePost('/api/feed/sales',{...body,idempotency_key:id});
  if(scope!==ownerOfflineScope()||!form.isConnected)return;
  if(saved.error){const hint=$('#v519FeedDuplicate');if(String(saved.error).includes('खाद्य आधीच नोंदले आहे')){hint.hidden=false;hint.textContent=v519DuplicateText();void v519LoadFeedDay(sale_date,scope,form);}else toast(saved.error,true);return;}
  v528ClearFeedWarning();
  const rows=feedQuickUI.dayEntries?.day===sale_date?feedQuickUI.dayEntries.rows:[];rows.push({farmer_id:farmer.id,product_id:product.id,quantity,amount:v513LineTotal(quantity,product.selling_price||0),request_id:id,local:!!saved.queued});feedQuickUI.dayEntries={day:sale_date,rows};feedQuickUI.saleRequest=null;feedQuickUI.product=String(product.id);feedQuickUI.centre=String(farmer.center_id);
  if(value('feedQuickQty')===quantity&&feedQuickFarmer()?.id===farmer.id&&Number(value('feedQuickProduct'))===product.id&&value('feedQuickDay')===sale_date){if(!feedQuickUI.v525RegisterContext?.farmer)$('#feedQuickRoll').value='';$('#feedQuickQty').value='';if($('#feedQuickPayment'))$('#feedQuickPayment').value='BILL';if($('#feedQuickPaymentInfo'))$('#feedQuickPaymentInfo').textContent='';if(!feedQuickUI.v525RegisterContext?.farmer)$('#feedQuickName').textContent='';$('#feedQuickCentre').value=String(farmer.center_id);if($('#v509CentreChoice'))$('#v509CentreChoice').hidden=true;$('#feedQuickPrice').hidden=true;}
  void refreshFeedQuick(id);
  if(!saved.queued&&navigator.onLine!==false)void api('/api/feed/products','GET',null,{fresh:true}).then(fresh=>{if(form.isConnected&&scope===ownerOfflineScope())$('#feedQuickProduct')?._v518UpdateProducts?.(fresh);}).catch(()=>{});
 }finally{feedQuickUI.busy=false;controls.forEach(el=>el.disabled=false);if(form.isConnected&&scope===ownerOfflineScope()){if(feedQuickUI.v525RegisterContext?.farmer&&!value('feedQuickQty'))$('#feedQuickProduct')._v513Focus?.();else if(!value('feedQuickRoll'))$('#feedQuickRoll').focus({preventScroll:true});ownerKeepFocusedVisible();}}
}
function v516PurchaseKey(scope){return 'dairyai-v516-purchase:'+scope;}
function v516EmptyPurchase(){return {version:1,stage:'entry',rows:[],input:{},pending:null,refs:[],selected:'',snapshots:{},edits:{},operation:null};}
function v516LoadPurchase(scope){
 const raw=globalThis.localStorage?.getItem(v516PurchaseKey(scope));
 if(feedQuickUI.scope===scope)feedQuickUI.purchase516Raw=raw??null;
 if(!raw)return v516EmptyPurchase();
 const saved=JSON.parse(raw);
 if(saved?.version!==1||!Array.isArray(saved.rows)||!Array.isArray(saved.refs))throw Error(t('खरेदी मसुदा वाचता आला नाही; मूळ माहिती सुरक्षित आहे','Could not read the purchase draft; original data is retained'));
 return {...v516EmptyPurchase(),...saved};
}
function v516Purchase(){if(feedQuickUI.purchase516LoadError)throw feedQuickUI.purchase516LoadError;return feedQuickUI.purchase516||(feedQuickUI.purchase516=v516EmptyPurchase());}
function v516SavePurchase(next){
 const scope=ownerOfflineScope();if(!scope||feedQuickUI.scope!==scope||feedQuickUI.purchase516LoadError||!globalThis.localStorage)throw Error(t('खरेदी फोनवर सुरक्षित जतन झाली नाही','Could not safeguard this purchase on the device'));
 const json=JSON.stringify(next),key=v516PurchaseKey(scope);
 if(localStorage.getItem(key)!==(feedQuickUI.purchase516Raw??null))throw Error(t('या खरेदीत दुसऱ्या टॅबमधून बदल झाले आहेत. पान पुन्हा उघडा.','Purchase changed in another tab. Reload before continuing.'));
 localStorage.setItem(key,json);
 if(localStorage.getItem(key)!==json)throw Error(t('खरेदी जतन झाली नाही','Purchase recovery could not be saved'));
 feedQuickUI.purchase516Raw=json;feedQuickUI.purchase516=next;return next;
}
function v516PatchPurchase(changes){return v516SavePurchase({...v516Purchase(),...changes});}
function v516GroupKey(row){return String(row.dealer_id)+'|'+row.purchase_date;}
function v516Groups(rows){
 const groups=new Map();for(const r of rows){const key=v516GroupKey(r);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(r);}return [...groups.values()];
}
function v516DealerName(id){return feedQuickUI.dealers.find(d=>Number(d.id)===Number(id))?.name||'—';}
function v516Product(id){return state.products.find(p=>Number(p.id)===Number(id));}
function v516LineValid(r,withGroup=true){
 const quantity=String(r.quantity??''),buy=String(r.purchase_rate??'');
 return !!r.product_id&&!!v516Product(r.product_id)&&/^\d{1,11}(?:\.\d{1,3})?$/.test(quantity)&&Number(quantity)>0&&
 /^\d{1,10}(?:\.\d{1,2})?$/.test(buy)&&(!withGroup||!!r.dealer_id&&feedQuickUI.dealers.some(d=>Number(d.id)===Number(r.dealer_id))&&validCalendarDate(r.purchase_date)&&r.purchase_date<=dairyDay());
}
function v516LineAmount(r){return /^\d{1,11}(?:\.\d{1,3})?$/.test(String(r.quantity??''))&&/^\d{1,10}(?:\.\d{1,2})?$/.test(String(r.purchase_rate??''))?Number(v513LineTotal(r.quantity,r.purchase_rate)):0;}
function v516Total(rows){return rows.reduce((sum,r)=>sum+Math.round(v516LineAmount(r)*100),0)/100;}
function v516WireLine(r,withGroup=true){return {product_id:Number(r.product_id),quantity:String(r.quantity),purchase_rate:String(r.purchase_rate),...(withGroup?{dealer_id:Number(r.dealer_id),purchase_date:r.purchase_date}:{})};}
function v516CheckRows(rows){
 if(!rows.length||rows.length>100||rows.some(r=>!v516LineValid(r)))throw Error(t('व्यापारी, तारीख, खाद्य, प्रमाण व दर तपासा','Check dealer, date, feed, quantity and rates'));
 if(v516Groups(rows).some(group=>new Set(group.map(r=>Number(r.product_id))).size!==group.length))throw Error(t('एकाच व्यापारी व तारखेच्या खरेदीत तेच खाद्य एकत्र करा','Combine repeated products for the same dealer and date'));
}
function v516DayLabel(day){return String(day||'').split('-').reverse().join('/');}
function v516Summary(rows){return '<div class="v516-summary"><span>'+t('नोंदी','Entries')+' <b>'+num(rows.length)+'</b></span><span>'+t('एकूण','Total')+' <b>'+money(v516Total(rows))+'</b></span></div>';}
function v516ProductOptions(selected,priorName=''){
 const list=DairyAIRegister486.rankedProducts(state.products||[]),opts=list.map(p=>[p.id,p.product_name]);
 if(selected&&!opts.some(o=>String(o[0])===String(selected)))opts.push([selected,priorName||String(selected)]);
 return [['',t('खाद्य निवडा','Choose feed')],...opts];
}
function v516OptionMarkup(opts,selected){return opts.map(([id,label])=>'<option value="'+clean(id)+'" '+(String(id)===String(selected)?'selected':'')+'>'+clean(label)+'</option>').join('');}
function v516RecentRows(rows){
 if(!rows.length)return '';
 const rate=v=>'₹'+Number(v).toLocaleString('en-IN',{maximumFractionDigits:2});const recent=rows.slice(-4),mixed=new Set(recent.map(v516GroupKey)).size>1;
 return '<table class="v516-sheet v516-recent v518-purchase-recent"><colgroup><col class="v516-name"><col class="v516-qty"><col class="v516-rate"><col class="v516-total"></colgroup><thead><tr><th>'+t('खाद्य प्रकार','Feed type')+'</th><th>'+t('प्रमाण','Qty')+'</th><th>'+t('खरेदी ₹','Buy ₹')+'</th><th>'+t('एकूण ₹','Total ₹')+'</th></tr></thead><tbody>'+recent.map((r,i)=>'<tr class="'+(i===recent.length-1?'v516-last':i===0&&recent.length===4?'v516-fade v518-oldest':'v516-fade')+'"><td>'+clean(v516Product(r.product_id)?.product_name||r.product_name||'—')+(mixed?'<small>'+clean(v516DealerName(r.dealer_id))+' · '+clean(v516DayLabel(r.purchase_date))+'</small>':'')+'</td><td>'+feedQuantity(r.quantity)+'<small>'+clean(feedUnit(v516Product(r.product_id)?.unit||r.unit))+'</small></td><td>'+rate(r.purchase_rate)+'</td><td><b>'+money(v516LineAmount(r))+'</b></td></tr>').join('')+'</tbody></table>';
}
function v523PurchaseProducts(){const used=new Set(v516Purchase().rows.map(r=>Number(r.product_id)));return state.products.filter(p=>p.active!==false&&!used.has(Number(p.id)));}
function v516StockEntryMarkup(){
 const p=v516Purchase(),d=p.input||{},day=d.purchase_date||feedQuickUI.stockDay||dairyDay(),dealerId=d.dealer_id||feedQuickUI.dealer||'',candidates=v523PurchaseProducts(),preferred=d.product_id||feedQuickUI.stockProduct,productId=candidates.some(p=>Number(p.id)===Number(preferred))?preferred:d.quantity?'':DairyAIRegister486.rankedProducts(candidates)[0]?.id||'';
 const locked=p.rows.length>0,header=locked?p.rows[0]:null,context=!!(feedQuickUI.v521Context||locked||p.returnDay)&&!!(header?.dealer_id||dealerId)&&validCalendarDate(header?.purchase_date||day);
 return '<form id="stockQuickForm" class="v516-entry-form" novalidate>'+(context?'<div class="v521-register-identity"><span><small>'+t('व्यापारी','Dealer')+'</small><b>'+clean(v516DealerName(header?.dealer_id||dealerId))+'</b></span><span><small>'+t('खरेदी तारीख','Purchase date')+'</small><b>'+clean(v516DayLabel(header?.purchase_date||day))+'</b></span>'+(!locked&&!d.quantity?'<button type="button" class="btn outline small" id="v521ChangeContext">'+t('बदला','Change')+'</button>':'')+'</div>':'')+'<div class="v517-purchase-header" '+(context?'hidden':'')+'>'+input('stockQuickDay',t('खरेदी तारीख','Purchase date'),header?.purchase_date||day,'date','required max="'+dairyDay()+'"'+((locked||context)?' disabled':''))+
 '<div class="v516-choice-field">'+select('stockQuickDealer',t('व्यापारी','Dealer'),[['',t('व्यापारी निवडा','Choose dealer')],...feedQuickUI.dealers.map(x=>[x.id,x.name])],header?.dealer_id||dealerId).replace('<select ','<select '+((locked||context)?'disabled ':'') )+'<button type="button" class="v516-new" id="v513NewDealer" '+(locked?'disabled ':'')+'aria-label="'+t('नवीन व्यापारी','New dealer')+'">+</button></div></div><div id="v519PurchaseDuplicate" class="v519-duplicate" role="status" hidden></div><div id="v516EntrySummary">'+v516Summary(p.rows)+'</div><div id="stockQuickHistory" class="v516-history">'+v516RecentRows(p.rows)+'</div><div class="v516-entry-fields">'+
 '<div class="v516-choice-field">'+select('stockQuickProduct',t('खाद्य प्रकार','Feed type'),[['',t('खाद्य निवडा','Choose feed')],...DairyAIRegister486.rankedProducts(candidates).map(p=>[p.id,p.name||p.product_name])],productId)+'<button type="button" class="v516-new" id="v513NewFeed" aria-label="'+t('नवीन खाद्य','New feed')+'" title="'+t('नवीन खाद्य','New feed')+'">+</button></div>'+
 input('stockQuickQty',t('प्रमाण','Quantity'),d.quantity||'','text','inputmode="decimal" autocomplete="off" required')+
 input('stockQuickBuy',t('खरेदी दर ₹','Buy rate ₹'),d.purchase_rate??'','text','inputmode="decimal" autocomplete="off" required')+
 '</div>'+
 '<div class="v516-line-footer"><small id="v513ProductStock" hidden></small><span>'+t('या नोंदीची किंमत','Line amount')+' <b id="stockQuickPrice">—</b></span></div><div class="v516-entry-actions"><button type="submit" class="btn outline v519-desktop-save">'+t('नोंद जतन करा','Save row')+' ↵</button><button type="button" class="btn primary" id="v516Review">'+t('पूर्ण करा','Finish entries')+' ('+p.rows.length+') →</button></div></form>';
}
function v516Table(rows,{draft=false,locked=false,edits={},receipt=null}={}){
 const title=t('नोंद हटवा','Delete row'),owner=state.session?.role==='OWNER';
 return '<table class="v516-sheet v516-edit-sheet"><colgroup><col class="v516-del"><col class="v516-name"><col class="v516-qty"><col class="v516-rate"><col class="v516-total"></colgroup><thead><tr><th aria-label="'+title+'">'+DairyAIRegister486.icon('trash')+'</th><th>'+t('खाद्य','Feed')+'</th><th>'+t('प्रमाण','Qty')+'</th><th>'+t('खरेदी ₹','Buy ₹')+'</th><th>'+t('रक्कम ₹','Amount ₹')+'</th></tr></thead><tbody>'+
 rows.filter(r=>!edits[r.id]?.delete).map(r=>{
  const current=edits[r.id]?.line?{...r,...edits[r.id].line}:r,editable=!locked&&(draft||owner&&r.editable),id=clean(r.id),product=v516Product(current.product_id);
  const attr=(field,label)=>' data-v516-row="'+id+'" data-v516-cell="'+field+'" aria-label="'+clean(label)+'"';
  const numeric=(field,label)=>editable?'<input type="text" inputmode="decimal" autocomplete="off" '+attr(field,label)+' value="'+clean(current[field]??'')+'">':clean(field==='quantity'?feedQuantity(current[field]):current[field]==null?'—':money(current[field]));
  const name=editable?'<select '+attr('product_id',t('खाद्य','Feed'))+'>'+v516OptionMarkup(v516ProductOptions(current.product_id,r.product_name),current.product_id)+'</select>':clean(product?.product_name||r.product_name||'—');
  return '<tr data-v516-table-row="'+id+'" class="'+(!draft&&!r.editable?'v516-readonly':'')+'"><td>'+(editable?'<button type="button" class="v486-delete" data-v516-remove="'+id+'" aria-label="'+title+'">'+DairyAIRegister486.icon('trash')+'</button>':'')+'</td><td>'+name+'</td><td>'+numeric('quantity',t('प्रमाण','Quantity'))+'<small class="v516-unit">'+clean(feedUnit(product?.unit||r.unit))+'</small></td><td>'+numeric('purchase_rate',t('खरेदी दर','Buy rate'))+'</td><td class="v516-line-total"><b>'+money(v516LineAmount(current))+'</b></td></tr>';
 }).join('')+'</tbody></table>';
}
function v516ReviewMarkup(){
 const p=v516Purchase(),legacy=feedQuickUI.stockRequest,rows=legacy?legacy.body.lines.map((r,i)=>({...r,id:'legacy-'+i,dealer_id:legacy.body.dealer_id,purchase_date:legacy.body.purchase_date})):p.rows,locked=!!(legacy||p.pending);
 return '<section id="v516ReviewStage" class="v516-stage"><div class="v516-stage-heading"><b>'+t('खरेदी तपासणी','Review purchases')+'</b>'+v516Summary(rows)+'</div>'+

 (locked?'<p class="notice">'+t('खरेदी सुरक्षित जतन झाली आहे. तीच विनंती पुन्हा पाठवा.','Purchase request is safely retained. Retry the exact same request.')+'</p>':'')+
 v516Groups(rows).map(g=>'<section class="v516-group" data-v516-group="'+clean(v516GroupKey(g[0]))+'"><div class="v516-group-heading"><span>'+clean(v516DealerName(g[0].dealer_id))+'</span><small>'+clean(v516DayLabel(g[0].purchase_date))+'</small><b data-v516-group-total>'+money(v516Total(g))+'</b></div>'+v516Table(g,{draft:true,locked})+'</section>').join('')+
 (!locked&&v516Groups(rows).length===1&&state.session?.role==='OWNER'?v522ReviewPay(p,rows):'')+
 '<div class="v516-stage-actions">'+(!locked?'<button type="button" class="btn outline" id="v516BackToEntry">'+dairyNavIcon('register-pen')+' '+t('नोंदवही','Register')+'</button>':'')+'<button type="button" class="btn primary" id="v516Confirm" '+(!rows.length?'disabled':'')+'>'+(locked?t('पुन्हा जतन करा','Retry purchase'):t('खरेदी निश्चित करा','Finalize purchase'))+' ('+rows.length+')</button></div></section>';
}
function v522ReviewPay(p,rows){
 const amount=p.reviewPayment?.amount||'',method=p.reviewPayment?.method||'CASH';
 return '<section class="v516-payment v522-review-payment"><b>'+t('पेमेंट','Payment')+'</b><div class="v516-pay-fields">'+input('v522InitialAmount',t('आत्ता दिले ₹','Paid now ₹'),amount,'text','inputmode="decimal" autocomplete="off"')+select('v522InitialMethod',t('पेमेंट प्रकार','Method'),[['CASH',t('रोख','Cash')],['UPI','UPI'],['BANK',t('बँक','Bank')]],method)+'</div><div class="v516-pay-preview"><span>'+t('देणे बाकी','Due after payment')+'</span><b id="v522InitialDue">'+money(Math.max(0,v516Total(rows)-(Number(amount)||0)))+'</b></div></section>';
}
function v522PaintReviewPay(){
 const field=$('#v522InitialAmount'),due=$('#v522InitialDue');if(!field||!due)return;
 due.textContent=money(Math.max(0,v516Total(v516Purchase().rows)-(Number(field.value)||0)));
}
function stockQuickMarkup(){return '<div id="v516PurchaseStage">'+(v516Purchase().stage==='payment'&&!feedQuickUI.stockRequest?'<div class="v516-stage">'+loading()+'</div>':feedQuickUI.stockRequest||v516Purchase().stage==='review'||v516Purchase().pending?v516ReviewMarkup():v516StockEntryMarkup())+'</div>';}
function v516RenderPurchase(){
 const host=$('#v516PurchaseStage');if(!host)return;window.DairyAIEntryKeys?.close();
 const p=v516Purchase(),entry=p.stage==='entry'&&!p.pending&&!feedQuickUI.stockRequest;const nav=$('.v514-stock-nav'),all=$('.v509-feed-header [data-value=purchaseHistory]');if(nav)nav.hidden=!entry;if(all)all.hidden=!entry;host.innerHTML=p.stage==='payment'&&!feedQuickUI.stockRequest?(p.snapshots[p.selected]?v516PaymentMarkup(p.snapshots[p.selected],navigator.onLine===false):'<div class="v516-stage">'+loading()+'</div>'):feedQuickUI.stockRequest||p.stage==='review'||p.pending?v516ReviewMarkup():v516StockEntryMarkup();
 if(p.stage==='payment'&&p.snapshots[p.selected]&&!feedQuickUI.stockRequest)v516BindPayment(p.snapshots[p.selected],navigator.onLine===false);else bindStockQuick();if(typeof v521EnterOwnerRoute==='function')v521EnterOwnerRoute();
}
function v516StockLine(){return {dealer_id:Number(value('stockQuickDealer')),purchase_date:value('stockQuickDay'),product_id:Number(value('stockQuickProduct')),quantity:value('stockQuickQty'),purchase_rate:value('stockQuickBuy')};}
function v516CaptureInput(){if(!$('#stockQuickForm'))return;const r=v516StockLine();if(JSON.stringify(v516Purchase().input)!==JSON.stringify(r))v516PatchPurchase({input:r,...(v516Purchase().returnDay&&validCalendarDate(r.purchase_date)?{returnDay:r.purchase_date}:{})});feedQuickUI.stockDay=r.purchase_date||dairyDay();feedQuickUI.dealer=String(r.dealer_id||'');feedQuickUI.stockProduct=String(r.product_id||'');}
function v516PaintEntry(){
 const p=v516Purchase(),summary=$('#v516EntrySummary'),history=$('#stockQuickHistory'),review=$('#v516Review');
 if(summary)summary.innerHTML=v516Summary(p.rows);if(history)history.innerHTML=v516RecentRows(p.rows);
 if(review){review.textContent=t('पूर्ण करा','Finish entries')+' ('+p.rows.length+') →';review.disabled=!p.rows.length&&!value('stockQuickQty');}
}
function v516PaintLine(){
 const p=v516Product(value('stockQuickProduct')),q=value('stockQuickQty'),r=value('stockQuickBuy'),price=$('#stockQuickPrice'),stock=$('#v513ProductStock');
 if(stock)stock.textContent=p?t('साठा ','Stock ')+feedQuantity(p.available_quantity??p.stock_quantity)+' '+feedUnit(p.unit):'';
 if(price)price.textContent=Number(q)>0&&/^\d+(?:\.\d{1,2})?$/.test(r)&&/^\d+(?:\.\d{1,3})?$/.test(q)?money(v516LineAmount({quantity:q,purchase_rate:r})):'—';
 const review=$('#v516Review');if(review)review.disabled=!v516Purchase().rows.length&&!q;
}
function v516PrefillStock(){
 const id=Number(value('stockQuickProduct')),p=v516Product(id),last=[...v516Purchase().rows].reverse().find(r=>Number(r.product_id)===id);
 $('#stockQuickBuy').value=last?.purchase_rate??(Number(p?.purchase_price)>0?String(Number(p.purchase_price)):'');
 v516PaintLine();
}
async function v519CheckPurchaseDay(){
 const day=value('stockQuickDay'),dealerId=Number(value('stockQuickDealer')),form=$('#stockQuickForm'),scope=ownerOfflineScope();
 if(!form||v516Purchase().rows.length)return;const hint=$('#v519PurchaseDuplicate');hint.hidden=true;hint.replaceChildren();feedQuickUI.purchaseDuplicate=null;if(!validCalendarDate(day)||!dealerId)return;
 try{const result=await api('/api/feed/purchase-register/day?'+qs({day}),'GET',null,{fresh:true});
 if(!form.isConnected||scope!==ownerOfflineScope()||day!==value('stockQuickDay')||dealerId!==Number(value('stockQuickDealer')))return;
 const match=(result.receipts||[]).find(r=>!r.voided&&Number(r.dealer_id)===dealerId);
 feedQuickUI.purchaseDuplicate={day,dealerId,match};
 hint.hidden=!match;hint.textContent=match?t('या व्यापाऱ्याची खरेदी या दिवशी आधीच नोंदली आहे','Purchase already recorded for this dealer and date'):'';
 if(match){const b=document.createElement('button');b.type='button';b.className='btn outline small';b.textContent=t('नोंद पहा','View receipt');b.onclick=()=>{if(value('stockQuickQty')){if(!confirm(t('अपूर्ण नोंद सोडायची?','Discard this unfinished row?')))return;v516PatchPurchase({input:{...v516Purchase().input,quantity:''}});$('#stockQuickQty').value='';}if(match.receipt)void run(()=>v516OpenReceipt(match.receipt));else{feedQuickUI.purchaseHistoryDay=day;state.feedTab='purchaseHistory';void go('feed');}};hint.append(b);}
 }catch{}
}
function v516AddStockLine(focus=true){
 if(feedQuickUI.busy||v516Purchase().pending||feedQuickUI.stockRequest)return false;
 const row=v516StockLine(),p=v516Purchase();
 const duplicate=feedQuickUI.purchaseDuplicate;if(duplicate?.match&&duplicate.day===row.purchase_date&&duplicate.dealerId===row.dealer_id){$('#v519PurchaseDuplicate')?.scrollIntoView({block:'nearest'});return false;}
 if(!v516LineValid(row))throw Error(t('व्यापारी, तारीख, खाद्य, प्रमाण व दर तपासा','Check dealer, date, feed, quantity and rates'));
 if(p.rows.length&&p.rows.some(r=>v516GroupKey(r)!==v516GroupKey(row)))throw Error(t('या खरेदीची तारीख व व्यापारी निश्चित आहेत. आधी पूर्ण करा.','Date and dealer are fixed for this purchase. Finish it first.'));
 if(p.rows.length>=100)throw Error(t('१०० नोंदी पूर्ण · आधी निश्चित करा','100 rows ready · confirm this batch first'));
 if(p.rows.some(r=>v516GroupKey(r)===v516GroupKey(row)&&Number(r.product_id)===Number(row.product_id)))throw Error(t('हे खाद्य आधी आहे · तपासणीत प्रमाण बदला','This product is already entered for this dealer and date · edit its quantity in review'));
 const nextInput={...row,quantity:''};v516PatchPurchase({rows:[...p.rows,{...row,id:milkRequestId()}],input:nextInput});
 $('#stockQuickQty').value='';$('#v521ChangeContext')?.remove();for(const id of ['stockQuickDay','stockQuickDealer','v513NewDealer']){const field=$('#'+id);if(field){field.disabled=true;field.dispatchEvent(new Event('change',{bubbles:true}));}}const fieldNext=$('#stockQuickProduct');fieldNext._v523RefreshCandidates?.();v516PrefillStock();v516CaptureInput();v516PaintEntry();v516PaintLine();if(focus){const field=$('#stockQuickProduct');if(!field.value){$('#v516Review')?.focus({preventScroll:true});return true;}if(field._v513Focus)field._v513Focus();else field.focus();ownerKeepFocusedVisible();}return true;
}
function v516EnterReview(){
 if(value('stockQuickQty')&&!v516AddStockLine(false))return;
 const p=v516Purchase();if(!p.rows.length)return;v516PatchPurchase({stage:'review'});v516RenderPurchase();
}
function v516EditLine(old,field,value){
 const next={...old,[field]:field==='product_id'?Number(value):value};
 if(field==='product_id'){const product=v516Product(value);if(product){next.purchase_rate=Number(product.purchase_price)>0?String(product.purchase_price):'';}}
 return next;
}
function v516PaintInline(row,el){
 const tr=el.closest('tr');if(!tr)return;
 const price=tr.querySelector('.v516-line-total b');if(price)price.textContent=money(v516LineAmount(row));
 if(el.dataset.v516Cell==='product_id'){for(const key of ['purchase_rate']){const field=tr.querySelector('[data-v516-cell="'+key+'"]');if(field)field.value=row[key];}const unit=tr.querySelector('.v516-unit');if(unit)unit.textContent=feedUnit(v516Product(row.product_id)?.unit);}
}
function v516BindCells(host,rows,onEdit,onRemove,finish){
 host.addEventListener('input',e=>{if(!e.target.matches('input[data-v516-cell]'))return;try{onEdit(e.target);}catch(error){alertError(error);}});
 host.addEventListener('change',e=>{if(!e.target.matches('select[data-v516-cell]'))return;try{onEdit(e.target);}catch(error){alertError(error);}});
 host.addEventListener('click',e=>{const b=e.target.closest('[data-v516-remove]');if(b)void run(()=>onRemove(b.dataset.v516Remove));});
 window.DairyAIEntryKeys?.bind(host,{fields:()=>[...host.querySelectorAll('[data-v516-cell],#v522InitialAmount,#v522InitialMethod')],validate:el=>el.id==='v522InitialAmount'?el.value===''||Number(el.value)>=0:el.id==='v522InitialMethod'?!!el.value:el.dataset.v516Cell==='product_id'?!!el.value:el.dataset.v516Cell==='quantity'?Number(el.value)>0:el.value!==''&&Number(el.value)>=0,save:finish});
}
function v516BindReview(){
 const host=$('#v516ReviewStage');if(!host)return;const p=v516Purchase();
 if(!p.pending&&!feedQuickUI.stockRequest){
  for(const id of ['v517ReviewDay','v517ReviewDealer']){const field=$('#'+id);if(field)field.onchange=()=>void run(()=>{const d=value('v517ReviewDay'),dealer=Number(value('v517ReviewDealer'));if(!validCalendarDate(d)||d>dairyDay()||!dealer)throw Error(t('तारीख व व्यापारी तपासा','Check date and dealer'));const rows=v516Purchase().rows.map(r=>({...r,purchase_date:d,dealer_id:dealer}));v516PatchPurchase({rows,input:{...v516Purchase().input,purchase_date:d,dealer_id:dealer},returnDay:d});feedQuickUI.stockDay=d;v516RenderPurchase();});}
  v516BindCells(host,p.rows,el=>{
   const old=v516Purchase().rows.find(r=>String(r.id)===el.dataset.v516Row);if(!old)return;
   const row=v516EditLine(old,el.dataset.v516Cell,el.value),rows=v516Purchase().rows.map(r=>r.id===old.id?row:r);v516PatchPurchase({rows});v516PaintInline(row,el);
   const group=el.closest('[data-v516-group]');if(group)group.querySelector('[data-v516-group-total]').textContent=money(v516Total(rows.filter(r=>v516GroupKey(r)===group.dataset.v516Group)));
   host.querySelector('.v516-summary').outerHTML=v516Summary(rows);v522PaintReviewPay();
  },id=>{v516PatchPurchase({rows:v516Purchase().rows.filter(r=>String(r.id)!==id)});v516RenderPurchase();},()=>$('#v516Confirm')?.focus());
  $('#v516BackToEntry').onclick=()=>void run(()=>{if(v516Groups(v516Purchase().rows).length>1){toast(t('जुना मिश्र मसुदा आधी निश्चित करा','Confirm the older mixed draft first'),true);return;}v516PatchPurchase({stage:'entry'});v516RenderPurchase();});
 }
 const amount=$('#v522InitialAmount'),method=$('#v522InitialMethod');
 if(amount&&method){const capture=()=>{v516PatchPurchase({reviewPayment:{amount:amount.value,method:method.value}});v522PaintReviewPay();};amount.oninput=capture;method.onchange=capture;}
 $('#v516Confirm').onclick=()=>void run(v516ConfirmPurchase);
}
function v516Definite(error){return Number(error?.status)>=400&&Number(error.status)<500&&![408,425,429].includes(Number(error.status));}
async function v516ConfirmPurchase(){
 if(feedQuickUI.busy)return;const p=v516Purchase(),legacy=feedQuickUI.stockRequest,scope=ownerOfflineScope();
 let request=p.pending;if(!legacy&&!request){v516CheckRows(p.rows);const single=v516Groups(p.rows).length===1,amount=$('#v522InitialAmount')?.value??p.reviewPayment?.amount??'',method=$('#v522InitialMethod')?.value??p.reviewPayment?.method??'CASH';
 if(single&&state.session?.role==='OWNER'&&amount!==''&&(!/^\d{1,12}(?:\.\d{1,2})?$/.test(amount)||Number(amount)>v516Total(p.rows)))throw Error(t('पेमेंट रक्कम तपासा','Check payment amount'));
 request={id:milkRequestId(),lines:p.rows.map(r=>v516WireLine(r)),finalize:single};
 if(single&&state.session?.role==='OWNER'&&Number(amount)>0)request.payment={amount,method,paid_on:dairyDay()};v516PatchPurchase({pending:request,stage:'review'});}
 feedQuickUI.busy=true;const host=$('#v516PurchaseStage');if(host)host.querySelectorAll('button,input,select').forEach(el=>el.disabled=true);
 try{
  const out=legacy?await post('/api/feed/dealer-receipts',{...legacy.body,idempotency_key:legacy.id}):await post('/api/feed/purchase-register/batches',{lines:request.lines,idempotency_key:request.id,...(request.payment?{payment:request.payment}:{})});
  if(scope!==ownerOfflineScope())return;
  const receipts=legacy?[{receipt:out.receipt}]:(out.receipts||[]);
  if(!receipts.length||receipts.some(r=>!r.receipt))throw Error(t('खरेदी पावती मिळाली नाही · पुन्हा प्रयत्न करा','Purchase receipt not acknowledged · retry'));
  const snapshots={...v516Purchase().snapshots};for(const r of receipts)if(r.lines)snapshots[r.receipt]=r;
  const refs=receipts.map(r=>r.receipt);
  if(!legacy&&request.finalize){
   v516PatchPurchase({stage:'entry',rows:[],pending:null,reviewPayment:null,refs:[],selected:'',snapshots:{},edits:{},additions:{},editPayment:null,operation:null,fromHistory:false,returnDay:null,input:{...p.input,quantity:''}});
   await refreshProducts().catch(()=>{});feedQuickUI.busy=false;toast(t('खरेदी जतन झाली','Purchase finalized'));
   state.feedTab='purchaseHub';await go('feed',{motion:'back'});return;
  }
  // Commit the new recovery state before clearing the older exact wire request.
  v516PatchPurchase({stage:'payment',rows:[],pending:null,refs,selected:refs[0],snapshots,edits:{},operation:null,fromHistory:false,returnDay:request?.lines?.[0]?.purchase_date||legacy?.body?.purchase_date||v516Purchase().returnDay||feedQuickUI.stockDay,input:{...v516Purchase().input,quantity:''}});
  if(legacy){v514ReceiptStore(scope,null);feedQuickUI.stockRequest=null;}
  await refreshProducts().catch(()=>{});toast(t('खरेदी साठ्यात जतन झाली','Purchase confirmed into stock'));
 }catch(e){if(scope===ownerOfflineScope()&&!legacy&&v516Definite(e))v516PatchPurchase({pending:null});throw e;}
 finally{feedQuickUI.busy=false;if(scope===ownerOfflineScope()&&host?.isConnected)v516RenderPurchase();}
}
function v516ReceiptRows(receipt){
 const edits=v516Purchase().edits[receipt.receipt]||{};
 return [...receipt.lines.filter(r=>!edits[r.id]?.delete).map(r=>edits[r.id]?.line?{...r,...edits[r.id].line}:r),...(v516Purchase().additions?.[receipt.receipt]||[])];
}
function v516PaymentMarkup(receipt,stale){
 const p=v516Purchase(),edits=p.edits[receipt.receipt]||{},n=Object.keys(edits).length+(p.additions?.[receipt.receipt]||[]).length,op=p.operation,owner=state.session?.role==='OWNER',locked=!!op||stale;
 const due=Number(receipt.due),credit=Number(receipt.credit),refs=p.refs,labels=refs.map(ref=>{const r=p.snapshots[ref];return [ref,r? r.dealer_name+' · '+v516DayLabel(r.purchase_date):ref];});
 return '<section id="v516PaymentStage" class="v516-stage"><div class="v516-confirmed">'+DairyAIRegister486.icon('check')+' '+t('खरेदी साठ्यात जमा','Purchase posted to stock')+'</div>'+
 (refs.length>1?select('v516ReceiptSelect',t('व्यापारी / खरेदी','Dealer / purchase'),labels,receipt.receipt):'')+
 (stale?'<p class="notice">'+t('शेवटची जतन केलेली पावती · ऑनलाइन आल्यानंतर बदल करा','Last saved receipt · connect before changing')+'</p>':'')+
 (op?'<p class="notice">'+t('विनंती सुरक्षित आहे · तीच विनंती पुन्हा पाठवा','Request retained · retry the same request')+'</p>':'')+
 '<section class="v516-group" id="v516ConfirmedRows"><div class="v516-group-heading"><span>'+clean(receipt.dealer_name)+'</span><small>'+clean(v516DayLabel(receipt.purchase_date))+'</small><b id="v516CorrectedTotal">'+money(v516Total(v516ReceiptRows(receipt)))+'</b></div>'+v516Table(receipt.lines,{locked,edits,receipt})+
 (!locked&&owner&&receipt.receipt.startsWith('v516batch-')?'<div class="v522-add-stock">'+(p.additions?.[receipt.receipt]||[]).map((r,i)=>'<div class="v522-added-line"><button type="button" class="btn outline small" data-v522-remove-add="'+i+'">'+DairyAIRegister486.icon('trash')+'</button><span>'+clean(v516Product(r.product_id)?.product_name||'')+' · '+feedQuantity(r.quantity)+'</span><b>'+money(v516LineAmount(r))+'</b></div>').join('')+'<details><summary>'+t('खाद्य नोंद जोडा','Add stock line')+'</summary><div class="v516-entry-fields">'+select('v522AddProduct',t('खाद्य','Feed'),v516ProductOptions(''),'')+input('v522AddQty',t('प्रमाण','Qty'),'','text','inputmode="decimal"')+input('v522AddBuy',t('खरेदी दर','Buy rate'),'','text','inputmode="decimal"')+'</div><button type="button" class="btn outline small" id="v522AddRow">'+t('नोंद जोडा','Add line')+'</button></details></div>':'')+'</section>'+
 (!stale&&owner&&n&&!op?'<div class="v516-stage-actions" id="v516InlineActions"><button class="btn outline" id="v516UndoCorrections" type="button">'+t('बदल रद्द','Discard changes')+'</button><button class="btn primary" id="v516SaveCorrections" type="button">'+t('बदल जतन करा','Save changes')+' ('+n+')</button></div>':'')+
 (receipt.lines.some(x=>!x.editable)&&owner?'<small class="small-muted">'+t('साठा / दर बदललेल्या नोंदी सुरक्षिततेसाठी संपादनास बंद आहेत.','Rows with later stock or rate changes are locked for safety.')+'</small>':'')+
 '<div class="v516-payment"><b class="v522-section-title">'+t('पेमेंट हिशोब','Payment details')+'</b><div class="v516-payment-total"><div><span>'+t('एकूण खरेदी','Purchase total')+'</span><b>'+money(receipt.total)+'</b></div><div><span>'+t('दिलेले','Paid')+'</span><b>'+money(receipt.paid)+'</b></div><div><span>'+(credit>0?t('आगाऊ','Credit'):t('देणे बाकी','Due'))+'</span><b class="v516-due">'+money(credit>0?credit:due)+'</b></div></div>'+
 (receipt.payments?.length?'<div class="v516-payment-log">'+receipt.payments.map(r=>'<span>'+clean(v516DayLabel(r.paid_on))+' · '+clean(({CASH:t('रोख','Cash'),UPI:'UPI',BANK:t('बँक','Bank')})[r.method]||r.method)+' <b>'+money(r.amount)+'</b>'+(!locked&&owner?'<button type="button" class="btn outline small" data-v522-edit-pay="'+r.id+'">'+t('बदला','Edit')+'</button>':'')+'</span>').join('')+'</div>':'')+
 (op?'<button type="button" class="btn primary" id="v516RetryOperation">'+t('पुन्हा जतन करा','Retry request')+'</button>':!locked&&owner&&(due>0||p.editPayment)?'<form id="v516PaymentForm" '+(n?'hidden':'')+' novalidate><div class="v516-pay-fields">'+input('v516PaidOn',t('पेमेंट तारीख','Payment date'),p.editPayment?.paid_on||dairyDay(),'date','min="'+receipt.purchase_date+'" max="'+dairyDay()+'"')+input('stockQuickPaid',p.editPayment?t('पेमेंट बदला ₹','Correct payment ₹'):t('आत्ता दिले ₹','Paid now ₹'),p.editPayment?.amount||'','text','inputmode="decimal" autocomplete="off"')+select('stockQuickMethod',t('पेमेंट प्रकार','Payment method'),[['CASH',t('रोख','Cash')],['UPI','UPI'],['BANK',t('बँक','Bank')]],p.editPayment?.method||'CASH')+'</div><button type="button" class="btn outline small" id="v517PayFull">'+t('पूर्ण रक्कम','Pay full amount')+'</button><div class="v516-pay-preview"><span>'+t('पेमेंटनंतर बाकी','Balance after payment')+'</span><b id="v516PayPreview">'+money(due)+'</b></div><button type="submit" class="btn primary">'+t('पेमेंट जतन करा','Save payment')+'</button>'+(p.editPayment?'<button type="button" class="btn outline small" id="v522CancelPayEdit">'+t('बदल रद्द','Cancel edit')+'</button>':'')+'</form>':'')+
 '</div><div class="v516-stage-actions"><button type="button" class="btn outline" id="v516Finish" '+(op?'disabled':'')+'>'+(due>0?t('नंतर देईन','Pay later'):t('पूर्ण','Done'))+(refs.indexOf(receipt.receipt)<refs.length-1?' · '+t('पुढे','Next')+' →':'')+'</button></div></section>';
}
async function v516ReadReceipt(){
 const p=v516Purchase(),host=$('#v516PurchaseStage'),scope=ownerOfflineScope(),ref=p.selected||p.refs[0];if(!host||!ref)return;
 let receipt=p.snapshots[ref],stale=navigator.onLine===false;
 try{const current=await api('/api/feed/purchase-register/receipts/'+encodeURIComponent(ref),'GET',null,{fresh:true});if(!host.isConnected||scope!==ownerOfflineScope()||v516Purchase().selected!==ref)return;receipt=current;v516PatchPurchase({snapshots:{...v516Purchase().snapshots,[ref]:current}});}
 catch(e){if(!host.isConnected||scope!==ownerOfflineScope()||v516Purchase().selected!==ref)return;if(!receipt){host.innerHTML='<p class="notice">'+clean(e.message||t('पावती उपलब्ध नाही','Receipt unavailable'))+'</p><button type="button" class="btn outline" id="v516ReloadReceipt">'+t('पुन्हा प्रयत्न करा','Retry')+'</button>';$('#v516ReloadReceipt').onclick=()=>void v516ReadReceipt();return;}stale=true;}
 if(receipt.lines){host.innerHTML=v516PaymentMarkup(receipt,stale);v516BindPayment(receipt,stale);}
}
function v516PaintPaymentEdits(receipt,el,row){
 if(el)v516PaintInline(row,el);
 const total=$('#v516CorrectedTotal');if(total)total.textContent=money(v516Total(v516ReceiptRows(receipt)));
 // Show one shared correction action; never replace the active input or move focus.
 let actions=$('#v516InlineActions');const count=Object.keys(v516Purchase().edits[receipt.receipt]||{}).length+(v516Purchase().additions?.[receipt.receipt]||[]).length;
 if(!actions){actions=document.createElement('div');actions.id='v516InlineActions';actions.className='v516-stage-actions';$('#v516ConfirmedRows').insertAdjacentElement('afterend',actions);}
 actions.hidden=!count;actions.innerHTML=count?'<button type="button" class="btn outline" id="v516UndoCorrections">'+t('बदल रद्द','Discard changes')+'</button><button type="button" class="btn primary" id="v516SaveCorrections">'+t('बदल जतन करा','Save changes')+' ('+count+')</button>':'';
 // Payment controls are disabled while corrections are unposted.
 const pay=$('#v516PaymentForm');if(pay)pay.hidden=!!count;
 v516BindCorrectionButtons(receipt);
}
function v516BindCorrectionButtons(receipt){
 const undo=$('#v516UndoCorrections'),save=$('#v516SaveCorrections');
 if(undo)undo.onclick=()=>void run(()=>{const all={...v516Purchase().edits};delete all[receipt.receipt];v516PatchPurchase({edits:all,additions:{...v516Purchase().additions,[receipt.receipt]:[]}});v516RenderPurchase();});
 if(save)save.onclick=()=>void run(()=>v516SaveCorrections(receipt));
}
function v516BindPayment(receipt,stale){
 const host=$('#v516PaymentStage'),p=v516Purchase(),op=p.operation;if(!host)return;
 const select=$('#v516ReceiptSelect');if(select){select.disabled=!!op;select.onchange=()=>void run(()=>{v516PatchPurchase({selected:select.value});v516RenderPurchase();});}
 const finish=$('#v516Finish');if(finish)finish.onclick=()=>void run(()=>v516FinishPurchase(true));
 if(op){const retry=$('#v516RetryOperation');if(retry)retry.onclick=()=>void run(v516RunOperation);return;}
 if(!stale&&state.session?.role==='OWNER'){
  const tableHost=$('#v516ConfirmedRows');
  v516BindCells(tableHost,receipt.lines,el=>{
   const original=receipt.lines.find(r=>String(r.id)===el.dataset.v516Row);if(!original?.editable)return;
   const all={...v516Purchase().edits},edits={...(all[receipt.receipt]||{})},old=edits[original.id]?.line||v516WireLine(original,false);
   const row=v516EditLine(old,el.dataset.v516Cell,el.value),line=v516WireLine(row,false);
   if(['product_id','quantity','purchase_rate'].every(k=>line[k]!==''&&Number(line[k])===Number(original[k])))delete edits[original.id];else edits[original.id]={id:original.id,delete:false,line};
   all[receipt.receipt]=edits;v516PatchPurchase({edits:all});v516PaintPaymentEdits(receipt,el,row);
  },id=>{
   const original=receipt.lines.find(r=>String(r.id)===id);if(!original?.editable)return;
   const all={...v516Purchase().edits},edits={...(all[receipt.receipt]||{}),[id]:{id:Number(id),delete:true,line:null}};all[receipt.receipt]=edits;v516PatchPurchase({edits:all});
   const stage=$('#v516PurchaseStage');stage.innerHTML=v516PaymentMarkup(receipt,false);v516BindPayment(receipt,false);
  },()=>$('#v516SaveCorrections')?.focus());
  v516BindCorrectionButtons(receipt);
  const add=$('#v522AddRow'),product=$('#v522AddProduct');
  if(product)product.onchange=()=>{const p=v516Product(product.value);$('#v522AddBuy').value=p?.purchase_price??'';};
  if(add)add.onclick=()=>void run(()=>{const row={product_id:Number(value('v522AddProduct')),quantity:value('v522AddQty'),purchase_rate:value('v522AddBuy')};if(!v516LineValid(row,false))throw Error(t('खाद्य, प्रमाण व दर तपासा','Check product, quantity and rates'));if(v516ReceiptRows(receipt).some(r=>Number(r.product_id)===row.product_id))throw Error(t('हे खाद्य आधी आहे','Feed already exists'));const all={...v516Purchase().additions},rows=all[receipt.receipt]||[];all[receipt.receipt]=[...rows,row];v516PatchPurchase({additions:all});v516RenderPurchase();});
  host.querySelectorAll('[data-v522-remove-add]').forEach(b=>b.onclick=()=>{const all={...v516Purchase().additions};all[receipt.receipt]=(all[receipt.receipt]||[]).filter((_,i)=>i!==Number(b.dataset.v522RemoveAdd));v516PatchPurchase({additions:all});v516RenderPurchase();});
  host.querySelectorAll('[data-v522-edit-pay]').forEach(b=>b.onclick=()=>{v516PatchPurchase({editPayment:receipt.payments.find(r=>r.id===Number(b.dataset.v522EditPay))});const stage=$('#v516PurchaseStage');stage.innerHTML=v516PaymentMarkup(receipt,false);v516BindPayment(receipt,false);$('#stockQuickPaid')?.focus();});
  const cancelEdit=$('#v522CancelPayEdit');if(cancelEdit)cancelEdit.onclick=()=>{v516PatchPurchase({editPayment:null});v516RenderPurchase();};
  const form=$('#v516PaymentForm');if(form){
   const paint=()=>{$('#v516PayPreview').textContent=money(Math.max(0,Number(receipt.due)+Number(v516Purchase().editPayment?.amount||0)-(Number(value('stockQuickPaid'))||0)));};form.addEventListener('input',paint);const full=$('#v517PayFull');if(full)full.onclick=()=>{$('#stockQuickPaid').value=String(Number(receipt.due)+Number(v516Purchase().editPayment?.amount||0));paint();};
   form.onsubmit=e=>{e.preventDefault();void run(()=>v516SavePayment(receipt));};
   window.DairyAIEntryKeys?.bind(form,{fields:()=>['#v516PaidOn','#stockQuickPaid','#stockQuickMethod'].map($),validate:el=>el.id==='stockQuickPaid'?Number(el.value)>0:!!el.value,save:()=>form.requestSubmit()});
  }
 }
}
async function v516SaveCorrections(receipt){
 const p=v516Purchase(),changes=Object.values(p.edits[receipt.receipt]||{}),additions=p.additions?.[receipt.receipt]||[];if((!changes.length&&!additions.length)||p.operation)return;
 if(changes.some(c=>!c.delete&&!v516LineValid(c.line,false)))throw Error(t('खाद्य, प्रमाण व दर तपासा','Check product, quantity and rates'));
 const rows=v516ReceiptRows(receipt);if(new Set(rows.map(r=>Number(r.product_id))).size!==rows.length)throw Error(t('तेच खाद्य एकत्र करा','Combine repeated products'));
 v516PatchPurchase({operation:{type:'corrections',receipt:receipt.receipt,body:{preserve_selling_rate:true,changes:changes.map(c=>c.line?{...c,line:v516WireLine(c.line,false)}:c),...(additions.length?{additions:additions.map(r=>v516WireLine(r,false))}:{}),idempotency_key:milkRequestId()}}});return v516RunOperation();
}
async function v516SavePayment(receipt){
 const p=v516Purchase(),amount=value('stockQuickPaid'),paid_on=value('v516PaidOn'),method=value('stockQuickMethod');
 if(p.operation||Object.keys(p.edits[receipt.receipt]||{}).length||(p.additions?.[receipt.receipt]||[]).length)return;
 if(!/^\d{1,12}(?:\.\d{1,2})?$/.test(amount)||Number(amount)<=0||Number(amount)>Number(receipt.due)+Number(p.editPayment?.amount||0)||!validCalendarDate(paid_on)||paid_on<receipt.purchase_date||paid_on>dairyDay()||!['CASH','BANK','UPI'].includes(method))throw Error(t('पेमेंट तारीख व रक्कम तपासा','Check payment date and amount'));
 const edit=p.editPayment;v516PatchPurchase({operation:{type:edit?'payment-corrections':'payments',receipt:receipt.receipt,body:{paid_on,amount,method,request_key:milkRequestId(),...(edit?{payment_id:edit.id,expected:{paid_on:edit.paid_on,amount:edit.amount,method:edit.method}}:{})}}});return v516RunOperation();
}
async function v516RunOperation(){
 const p=v516Purchase(),op=p.operation,scope=ownerOfflineScope();if(!op||feedQuickUI.busy)return;
 feedQuickUI.busy=true;const host=$('#v516PurchaseStage');host?.querySelectorAll('button,input,select').forEach(el=>el.disabled=true);
 try{const out=await post('/api/feed/purchase-register/receipts/'+encodeURIComponent(op.receipt)+'/'+op.type,op.body);if(scope!==ownerOfflineScope())return;if(out.receipt!==op.receipt)throw Error(t('पावतीची पुष्टी बाकी','Receipt acknowledgement missing'));
  const edits={...v516Purchase().edits};if(op.type==='corrections')delete edits[op.receipt];v516PatchPurchase({operation:null,edits,editPayment:null,additions:{...v516Purchase().additions,[op.receipt]:[]},snapshots:{...v516Purchase().snapshots,[op.receipt]:out}});
  if(op.type==='corrections')await refreshProducts().catch(()=>{});toast(op.type==='payments'?t('पेमेंट जतन झाले','Payment saved'):t('बदल जतन झाले','Changes saved'));
 }catch(e){if(scope===ownerOfflineScope()&&v516Definite(e))v516PatchPurchase({operation:null});throw e;}
 finally{feedQuickUI.busy=false;if(scope===ownerOfflineScope()&&host?.isConnected)v516RenderPurchase();}
}
function v516FinishPurchase(advance=false){
 const motion=arguments[1];
 const p=v516Purchase();if(p.operation)return;
 // All purchase data has already been posted. Unsubmitted inline changes stay
 // in local recovery until deliberately saved or discarded.
 if(Object.values(p.edits).some(e=>Object.keys(e).length)||Object.values(p.additions||{}).some(a=>a.length)){toast(t('आधी बदल जतन किंवा रद्द करा','Save or discard the pending corrections first'),true);return;}
 const next=p.refs[p.refs.indexOf(p.selected)+1];if(advance&&next){v516PatchPurchase({selected:next,editPayment:null});v516RenderPurchase();return;}
 const returnAccount=p.returnTo==='accounts',returnHistory=!!p.fromHistory,returnSetup=!!feedQuickUI.v521ReceiptReturn;feedQuickUI.v521ReceiptReturn=false;feedQuickUI.v516FromHistory=false;feedQuickUI.purchaseDuplicate=null;
 v516PatchPurchase({stage:'entry',refs:[],selected:'',snapshots:{},edits:{},additions:{},editPayment:null,operation:null,fromHistory:false});
 if(returnSetup){state.feedTab='purchaseSetup';return go('feed',{motion:motion||'back'});}
 if(returnAccount){state.feedTab='accounts';return go('feed',{motion:'back'});}
 if(returnHistory){state.feedTab='purchaseHistory';return go('feed',{motion});}
 if(p.returnDay){feedQuickUI.stockDay=p.returnDay;feedQuickUI.purchaseDateTerm=p.returnDay;feedQuickUI.purchaseHistoryDay=p.returnDay;v516PatchPurchase({returnDay:null});}state.feedTab='purchaseHistory';return go('feed',{motion});
 v516RenderPurchase();
}
function v516PurchaseBack(){
 if(state.page!=='feed'||state.feedTab!=='purchase'||feedQuickUI.busy)return false;const p=v516Purchase();
 if(p.stage==='review'&&!p.pending&&!feedQuickUI.stockRequest&&v516Groups(p.rows).length<=1){v516PatchPurchase({stage:'entry'});v516RenderPurchase();return true;}
 if(p.stage==='payment'&&!p.operation){if(Object.values(p.edits).some(e=>Object.keys(e).length)||Object.values(p.additions||{}).some(a=>a.length)){toast(t('बदल जतन किंवा रद्द करा','Save or discard the pending corrections first'),true);return true;}v516FinishPurchase(false,'back');return true;}
 return false;
}
async function v516OpenReceipt(ref,returnDay=null){
 const p=v516Purchase();
 if(p.rows.length||p.input?.quantity||p.pending||p.operation||feedQuickUI.stockRequest||(Object.values(p.edits).some(e=>Object.keys(e).length)||Object.values(p.additions||{}).some(a=>a.length))){toast(t('आधीची खरेदी किंवा बदल पूर्ण करा','Finish the previous purchase or changes first'),true);return;}
 feedQuickUI.v521ReceiptReturn=state.feedTab==='purchaseSetup';feedQuickUI.v516FromHistory=true;v516PatchPurchase({stage:'payment',refs:[ref],selected:ref,snapshots:{},edits:{},additions:{},editPayment:null,operation:null,returnTo:state.feedTab,fromHistory:!returnDay,returnDay});state.feedTab='purchase';await go('feed');
}
function bindStockQuick(){
 const p=v516Purchase(),entry=p.stage==='entry'&&!p.pending&&!feedQuickUI.stockRequest;const nav=$('.v514-stock-nav'),all=$('.v509-feed-header [data-value=purchaseHistory]');if(nav)nav.hidden=!entry;if(all)all.hidden=!entry;
 if(feedQuickUI.stockRequest||p.pending||p.stage==='review'){v516BindReview();return;}
 if(p.stage==='payment'){void v516ReadReceipt();return;}
 const form=$('#stockQuickForm');if(!form)return;
 const current=p.input||{},prod=$('#stockQuickProduct');
 DairyAIRegister486.productChoices(prod,state.products,t,{purchase:true,keyboard:true,desktopInline:true,compactMeta:true,filter:product=>!v516Purchase().rows.some(r=>Number(r.product_id)===Number(product.id)),quantity:$('#stockQuickQty')});
 if(!current.product_id||String(current.product_id)!==prod.value||current.purchase_rate===undefined)v516PrefillStock();
 form.addEventListener('input',e=>{if(e.target.matches('input:not([type=date])')){v516PaintLine();try{v516CaptureInput();}catch(error){alertError(error);}}});
 $('#stockQuickDealer').onchange=()=>{void run(v516CaptureInput);void v519CheckPurchaseDay();};
 prod.onchange=()=>void run(()=>{v516PrefillStock();v516CaptureInput();});
 const date=$('#stockQuickDay');date.onchange=()=>void run(()=>{if(!validCalendarDate(date.value)||date.value>dairyDay())date.value=feedQuickUI.stockDay||dairyDay();const next=$('[data-v516-day="1"]');if(next)next.disabled=date.value>=dairyDay();v516CaptureInput();void v519CheckPurchaseDay();});
 $$('[data-v516-day]').forEach(b=>b.onclick=()=>{const day=v500ShiftDay(date.value,Number(b.dataset.v516Day));if(day<=dairyDay()){date.value=day;date.dispatchEvent(new Event('change',{bubbles:true}));}});
 const change=$('#v521ChangeContext');if(change)change.onclick=()=>{if(v517HasPurchaseDraft(v516Purchase())){toast(t('अपूर्ण नोंदी आधी पूर्ण करा','Finish the current entries first'),true);return;}void go('feed',{motion:'back',feedTab:'purchaseSetup'});};
 $('#v513NewDealer').onclick=v513DealerDialog;$('#v513NewFeed').onclick=newProductDialog;$('#v516Review').onclick=()=>void run(v516EnterReview);
 form.onsubmit=e=>{e.preventDefault();void run(v516AddStockLine);};
 window.DairyAIEntryKeys?.bind(form,{fields:()=>[...($('#stockQuickDay').closest('[hidden]')?[]:['#stockQuickDay','#stockQuickDealer']),'#stockQuickProduct','#stockQuickQty','#stockQuickBuy'].map($),validate:el=>el.id==='stockQuickDay'?validCalendarDate(el.value)&&el.value<=dairyDay():el.id==='stockQuickDealer'||el.id==='stockQuickProduct'?!!el.value:el.id==='stockQuickQty'?Number(el.value)>0:el.value!==''&&Number(el.value)>=0,save:()=>void run(v516AddStockLine)});
 v516PaintLine();v516PaintEntry();void v519CheckPurchaseDay();
}
async function refreshStockQuick(){if($('#v516PurchaseStage')&&v516Purchase().stage==='payment')return v516ReadReceipt();v516PaintEntry();}
function v500FeedHistory(){
 const range=termFor(feedQuickUI.historyDay||dairyDay()),mode=state.feedMode;
 if(feedQuickUI.v525LegacyHistory)return feedLedgerFilters();
 const filters='<div class="dai-shift-toggle">'+[['term',t('टर्मनुसार','By term')],['farmer',t('शेतकऱ्यानुसार','By farmer')]].map(([id,label])=>'<button type="button" data-v500-feed-mode="'+id+'" class="'+(mode===id?'active':'')+'" aria-pressed="'+(mode===id)+'">'+v524FilterIcon(id)+label+'</button>').join('')+'</div>';
 if(mode==='farmer'&&feedQuickUI.historyOpen){const f=state.customers.find(x=>Number(x.id)===Number(state.feedFarmerId));return '<div class="v525-selected-farmer"><b>'+clean(f?.code+' · '+f?.name)+'</b><small>'+clean(centerLabel(f?.center_id))+'</small></div>'+v517SaleDayMarkup();}
 if(mode==='farmer')return filters+'<input id="v500FeedFarmerSearch" type="search" placeholder="'+t('रोल / नाव शोधा','Search roll / name')+'"><div id="v500FeedHistoryList" class="v525-farmer-directory"></div>';
 state.feedStart=range.start;state.feedEnd=range.end<dairyDay()?range.end:dairyDay();
 return filters+'<div class="v500-date-nav"><button type="button" data-feed-history-term="-1" aria-label="'+t('मागील टर्म','Previous term')+'">‹</button><b>'+clean(range.start.slice(8)+'–'+range.end.slice(8)+'/'+range.end.slice(5,7)+'/'+range.end.slice(0,4))+'</b><button type="button" data-feed-history-term="1" aria-label="'+t('पुढील टर्म','Next term')+'" '+(range.end>=dairyDay()?'disabled':'')+'>›</button></div>'+v517SaleDayMarkup();
}
function v500BindFeedHistory(){
 if(feedQuickUI.v525LegacyHistory)return false;
 const range=termFor(feedQuickUI.historyDay||dairyDay());
 const host=$('#v500FeedHistoryList'),field=$('#v500FeedFarmerSearch');
 $$('[data-v500-feed-mode]').forEach(b=>b.onclick=()=>{if(v531GuardNavigation(()=>b.click()))return;if(!v509FeedDiscard())return;state.feedMode=b.dataset.v500FeedMode;feedQuickUI.historyOpen=false;state.feedFarmerId=null;void go('feed');});
 $$('[data-feed-history-term]').forEach(b=>b.onclick=()=>{if(v531GuardNavigation(()=>b.click()))return;if(!v509FeedDiscard())return;feedQuickUI.historyDay=Number(b.dataset.feedHistoryTerm)<0?v500ShiftDay(range.start,-1):v500ShiftDay(range.end,1);void go('feed');});
 if(host&&field){
  const open=fid=>{feedQuickUI.historyReturnMode='farmer';feedQuickUI.historyOpen=true;state.feedStart=dairyDay();state.feedEnd=dairyDay();state.feedFarmerId=Number(fid);void go('feed');};
  const paint=()=>{const q=field.value.trim().toLowerCase();host.innerHTML=state.customers.filter(f=>!q||String(f.code)===q||String(f.name).toLowerCase().includes(q)||centerLabel(f.center_id).toLowerCase().includes(q)).map(f=>'<button class="v500-history-row" type="button" data-feed-farmer="'+f.id+'"><b>'+clean(f.code+' · '+f.name)+'</b><small>'+clean(centerLabel(f.center_id))+'</small></button>').join('')||'<p>'+t('शेतकरी सापडला नाही','No matching farmer')+'</p>';};field.oninput=paint;field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();const b=host.querySelectorAll('[data-feed-farmer]');if(b.length===1)open(b[0].dataset.feedFarmer);else b[0]?.focus();}};host.onclick=e=>{const b=e.target.closest('[data-feed-farmer]');if(b)open(b.dataset.feedFarmer);};paint();v520CardKeys(host,'.v500-history-row');
 }else void run(v517BindSaleDay);
 return true;
}
function v509FeedDiscard(){if(feedQuickUI.busy||!v517SaleDiscard()||$('#v513DealerPayForm')?.dataset.saving==='true')return false;if(state.feedTab==='purchase'&&$('#stockQuickForm')){try{v516CaptureInput();}catch(e){alertError(e);return false;}}if(!value('feedQuickQty'))return true;return confirm(t('अपूर्ण पशुखाद्य नोंद सोडायची?','Discard unfinished feed entry?'));}
// v517 date-box navigation. The day is explicit; opening and closing the
// entry register never changes the selected term or sends messages by itself.
if(typeof document!=='undefined')document.addEventListener('keydown',e=>{
 if(e.key!=='Escape'||e.defaultPrevented||e.isComposing||state.page!=='feed'||!['purchaseHub','purchaseSetup','purchaseHistory','accounts','stock','stockDetail'].includes(state.feedTab)||document.querySelector('dialog[open]')||e.target.matches?.('input,select,textarea')||e.target.closest?.('.v513-entry-keypad'))return;
 e.preventDefault();ownerPageBack();
});
function v517FeedSymbol(kind){
 const path='M14 15h7';
 return '<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 3h11l-2 4H7L5 3ZM7 7l-4 8v4a2 2 0 0 0 2 2h9M14 7l2 4M7 12h4"/><path d="'+(kind==='sale'?'M14 15h7':path+'M17.5 11.5v7')+'"/></svg>';
}
function v517FeedRange(kind){
 const key=kind==='sale'?'saleDateTerm':'purchaseDateTerm',range=termFor(feedQuickUI[key]||dairyDay());
 const end=range.end<dairyDay()?range.end:dairyDay();return {key,start:range.start,end,termEnd:range.end};
}
function v517DraftDay(p){
 return p.rows[0]?.purchase_date||p.pending?.lines?.[0]?.purchase_date||feedQuickUI.stockRequest?.body?.purchase_date||p.returnDay||p.input?.purchase_date||feedQuickUI.stockDay;
}
function v517HasPurchaseDraft(p){return !!(p.rows.length||p.pending||p.operation||p.input?.quantity||p.stage==='payment'||feedQuickUI.stockRequest);}
function v517CalendarMarkup(kind){
 const r=v517FeedRange(kind),days=[];for(let d=r.start;d<=r.end;d=v500ShiftDay(d,1))days.push(d);
 return '<div class="v500-date-nav v517-term"><button type="button" data-v517-term="-1" aria-label="'+t('मागील टर्म','Previous term')+'">‹</button><b>'+clean(v516DayLabel(r.start)+' — '+v516DayLabel(r.termEnd))+'</b><button type="button" data-v517-term="1" aria-label="'+t('पुढील टर्म','Next term')+'" '+(r.termEnd>=dairyDay()?'disabled':'')+'>›</button></div><div class="v517-term-total" id="v517TermTotal">'+t('टर्मची एकूण रक्कम','Term total')+' <b>—</b></div><div class="v517-date-grid" id="v517DateGrid">'+days.map(d=>'<button type="button" data-v517-day="'+d+'" class="v517-date-box '+(d===dairyDay()?'today':'')+'"><b>'+clean(d.slice(8)+'/'+d.slice(5,7))+'</b><small data-v517-count="'+d+'">—</small></button>').join('')+'</div><div id="v517DateMessage" role="status"></div><div class="v517-calendar-tools">'+(kind==='purchase'?btn(t('साठा','Stock'),'feedTab','outline','data-value="stock"')+btn(t('व्यापारी हिशोब','Dealer accounts'),'feedTab','outline','data-value="accounts"')+btn(t('सर्व नोंदी','All records'),'feedTab','outline','data-value="purchaseHistory"'):btn(t('शेतकरी / टर्म','Farmer / term'),'feedTab','outline','data-value="history"'))+'</div>';
}
async function v517BindCalendar(kind){
 const host=$('#v517DateGrid'),r=v517FeedRange(kind),scope=ownerOfflineScope();
 const current=()=>host?.isConnected&&scope===ownerOfflineScope();
 $$('[data-v517-term]').forEach(b=>b.onclick=()=>{feedQuickUI[r.key]=Number(b.dataset.v517Term)<0?v500ShiftDay(r.start,-1):v500ShiftDay(r.termEnd,1);void go('feed');});
 host.onclick=e=>{const b=e.target.closest('[data-v517-day]');if(!b)return;const day=b.dataset.v517Day;if(day>dairyDay())return;if(kind==='sale'){feedQuickUI.saleDay=day;state.feedDay=day;state.feedTab='saleDay';}else{feedQuickUI.stockDay=day;state.feedTab='purchaseDay';}void go('feed');};
 if(kind==='purchase'){
  const p=v516Purchase();if(v517HasPurchaseDraft(p)){const day=v517DraftDay(p),b=host.querySelector('[data-v517-count="'+day+'"]');if(b)b.insertAdjacentHTML('afterend','<small class="v517-draft">'+t('मसुदा','Draft')+'</small>');const message=$('#v517DateMessage');message.innerHTML='<button class="btn outline" type="button" id="v517Resume">'+t('अपूर्ण खरेदी','Resume purchase')+' · '+clean(v516DayLabel(day))+' ›</button>';$('#v517Resume').onclick=()=>v517StartPurchase(day,true);}
 }
 try{const data=await api((kind==='sale'?'/api/v3/register/feed/summary?':'/api/feed/purchase-register/calendar?')+qs({start:r.start,end:r.end,...(kind==='sale'?{group:'date'}:{})}),'GET',null,{fresh:true});if(!current())return;const map=new Map(data.rows.map(row=>[row.date,row]));host.querySelectorAll('[data-v517-count]').forEach(el=>{const row=map.get(el.dataset.v517Count);el.textContent=num(row?.count||0)+' '+t(kind==='sale'?'नोंदी':'खरेदी',kind==='sale'?'entries':'receipts');el.closest('button').classList.toggle('has-records',!!row?.count);});$('#v517TermTotal b').textContent=money(data.total);}
 catch(error){if(current())$('#v517TermTotal b').textContent=t('उपलब्ध नाही','Unavailable');}
}
function v517StartPurchase(day,resume=false){
 const p=v516Purchase(),existing=v517HasPurchaseDraft(p);
 if(day>dairyDay())return;
 if(existing&&!resume&&v517DraftDay(p)!==day){toast(t('आधीची अपूर्ण खरेदी पूर्ण करा','Finish the existing purchase first'),true);return;}
 if(!existing)v516PatchPurchase({stage:'entry',returnDay:day,reviewPayment:null,fromHistory:false,input:{...p.input,purchase_date:day,dealer_id:p.input?.dealer_id||feedQuickUI.dealer||'',quantity:''}});
 else if(!p.returnDay)v516PatchPurchase({returnDay:v517DraftDay(p)});
 feedQuickUI.stockDay=existing?v517DraftDay(p):day;feedQuickUI.v521Context=existing;state.feedTab=existing?'purchase':'purchaseSetup';void go('feed');
}
function v517PurchaseDayMarkup(){
 const day=feedQuickUI.stockDay||dairyDay(),p=v516Purchase(),draft=v517HasPurchaseDraft(p),same=draft&&v517DraftDay(p)===day;
 return '<div class="v518-summary"><span>'+clean(v516DayLabel(day))+'</span><span id="v518ReceiptCount"></span><span id="v517DayTotal"><b>—</b></span></div><div id="v517Receipts"></div>'+
 (same?'<button class="btn primary" id="v517ResumeDay" type="button">'+t('अपूर्ण खरेदी उघडा','Resume purchase')+' ('+p.rows.length+') →</button>':draft?'<button class="btn outline" id="v517ResumeDay" type="button">'+t('अपूर्ण खरेदी','Resume purchase')+' · '+clean(v516DayLabel(v517DraftDay(p)))+' →</button>':'<button class="btn primary" id="v517NewPurchase" type="button">+ '+t('नवीन खरेदी','New purchase')+'</button>');
}
async function v517BindPurchaseDay(){
 const host=$('#v517Receipts'),day=feedQuickUI.stockDay,scope=ownerOfflineScope();
 if($('#v517ResumeDay'))$('#v517ResumeDay').onclick=()=>v517StartPurchase(v517DraftDay(v516Purchase()),true);
 if($('#v517NewPurchase'))$('#v517NewPurchase').onclick=()=>v517StartPurchase(day);
 try{
  const data=await api('/api/feed/purchase-register/day?'+qs({day}),'GET',null,{fresh:true});if(!host.isConnected||scope!==ownerOfflineScope())return;
  $('#v517DayTotal b').textContent=money(data.total);if($('#v518ReceiptCount'))$('#v518ReceiptCount').textContent=t('खरेदी','Purchases')+' '+data.receipts.length;
  host.innerHTML=data.receipts.map(r=>'<button type="button" class="v517-receipt" '+(r.receipt?'data-v517-receipt="'+clean(r.receipt)+'"':'data-v517-legacy="'+r.legacy_id+'"')+'><div><b>'+clean(r.dealer_name||t('जुनी खरेदी','Legacy purchase'))+'</b><strong>'+money(r.total)+'</strong></div><div><small>'+num(r.count)+' '+t('खाद्य','products')+(r.voided?' · '+t('रद्द','Voided'):'')+'</small><small>'+t('दिले','Paid')+' '+money(r.paid)+' · '+(Number(r.credit)>0?t('आगाऊ','Credit')+' '+money(r.credit):t('बाकी','Due')+' '+money(r.due))+' ›</small></div></button>').join('')||'<p class="small-muted">'+t('या दिवशी खरेदी नाही','No purchases on this date')+'</p>';
  host.onclick=e=>{const b=e.target.closest('[data-v517-receipt],[data-v517-legacy]');if(!b)return;if(b.dataset.v517Receipt)void run(()=>v516OpenReceipt(b.dataset.v517Receipt,day));else{feedQuickUI.purchaseHistoryDay=day;state.feedTab='purchaseHistory';void go('feed');}};
 }catch(error){if(host.isConnected)host.textContent=error.message;}
}
function v517SaleDayMarkup(){
 return '<div class="v531-sale-toolbar">'+(state.feedTab==='saleDay'?'<div class="v500-date-nav"><button type="button" data-v525-sale-day="-1" aria-label="'+t('मागील दिवस','Previous day')+'">‹</button><input id="v519SaleDay" type="date" aria-label="'+t('तारीख','Date')+'" value="'+clean(feedQuickUI.saleDay||dairyDay())+'" max="'+dairyDay()+'"><button type="button" data-v525-sale-day="1" aria-label="'+t('पुढील दिवस','Next day')+'" '+((feedQuickUI.saleDay||dairyDay())>=dairyDay()?'disabled':'')+'>›</button></div>':'')+'<div class="v518-summary v525-feed-summary"><span id="feedLedgerCount" role="status"></span><span id="v517SaleTotal"><b>—</b></span></div><div class="v529-feed-tools"><input id="v529FeedSearch" type="search" placeholder="'+t('रोल / नाव','Roll / name')+'"><button type="button" id="v517OpenSale" class="btn outline v525-register-button">'+dairyNavIcon('register-pen')+' '+t('नोंदवही','Register')+'</button><button id="v529FeedEdit" type="button" class="btn outline" '+(state.session?.role==='OWNER'?'':'hidden')+'>'+dairyNavIcon('pencil')+' Edit</button><button type="button" id="v529FeedSave" class="btn primary" hidden>'+t('बदल जतन करा','Save changes')+'</button><button type="button" id="v529FeedCancel" class="btn outline" hidden>'+t('रद्द','Cancel')+'</button><button type="button" id="v529FeedMessages" class="btn outline" hidden>'+t('संदेश पाठवा','Send messages')+'</button><span id="v529FeedNotice" role="status"></span></div></div><div id="v487FeedSendAll"></div><div id="v487FeedQueued"></div><div class="v517-sale-sheet"><table class="v516-sheet"><colgroup><col class="v517-s-del"><col class="v531-s-roll"><col class="v517-s-name"><col class="v517-s-feed"><col class="v517-s-qty"><col class="v517-s-rate"><col class="v517-s-total"><col class="v517-s-status"></colgroup><thead><tr><th aria-label="'+t('हटवा','Delete')+'">'+DairyAIRegister486.icon('trash')+'</th><th>'+t('रोल','Roll')+'</th><th>'+t('शेतकरी','Farmer')+'</th><th>'+t('खाद्य','Feed')+'</th><th>'+t('प्रमाण','Qty')+'</th><th>₹/'+t('एकक','unit')+'</th><th>'+t('एकूण ₹','Total ₹')+'</th><th>✓</th></tr></thead><tbody id="feedLedgerRows"></tbody></table></div><div id="v517InlineSale"></div><div id="v487FeedBatch" hidden></div><div id="v496FeedWarnings"></div>'+btn(t('आणखी नोंदी','More entries'),'feedLedgerMore','outline');
}
function v517SaleRows(rows){
 return rows.map(r=>{
  const paid=r.payment_mode&&r.payment_mode!=='BILL',detail=paid&&r.editable&&!r.voided&&state.session?.role==='OWNER'?'<button type="button" class="v486-delete" data-action="v517CancelDayFeed" data-id="'+r.item_id+'" aria-label="'+t('परतावा व रद्द','Refund and cancel')+'">'+DairyAIRegister486.icon('trash')+'</button>':'';
  return '<tr data-feed-id="'+r.item_id+'" class="'+(r.voided?'v516-readonly':'')+'"><td>'+detail+'</td><td>'+clean(r.code)+'</td><td>'+clean(r.name)+'<small>'+clean(r.date.slice(8)+'/'+r.date.slice(5,7))+'</small></td><td>'+clean(r.product)+'</td><td>'+v529Number(r.quantity)+'</td><td>'+v529Money(r.price)+'</td><td><b>'+v529Money(r.line_total)+'</b><small>'+clean(v513PayLabel(r.payment_mode))+'</small></td><td data-v529-status>'+(r.voided?'—':r.notice_state==='SENT'?'✓✓':'◷')+'</td></tr>';
 }).join('');
}
async function v517BindSaleDay(){
 const field=$('#v519SaleDay'),day=state.feedTab==='saleDay';
 const change=d=>{if(v531GuardNavigation(()=>change(d))){if(field)field.value=state.feedDay;return;}if(!validCalendarDate(d)||d>dairyDay()||!v517SaleDiscard()){if(field)field.value=state.feedDay;return;}feedQuickUI.saleDay=state.feedDay=d;void go('feed');};
 if(field){field.onchange=()=>change(field.value);$$('[data-v525-sale-day]').forEach(b=>b.onclick=()=>change(v500ShiftDay(state.feedDay,Number(b.dataset.v525SaleDay))));}
 $('#v517OpenSale').onclick=()=>{if(v531GuardNavigation(()=>$('#v517OpenSale')?.click()))return;if(!ledgerConfirmDiscard()||!v517SaleDiscard())return;const mode=day?'date':state.feedMode;feedQuickUI.v525RegisterContext={parent:state.feedTab,mode,farmer:mode==='farmer'?state.feedFarmerId:null,start:mode==='term'?state.feedStart:null,end:mode==='term'?state.feedEnd:null};feedQuickUI.saleDay=day?state.feedDay:mode==='term'?state.feedEnd:dairyDay();if(mode==='farmer'){const f=state.customers.find(x=>Number(x.id)===Number(state.feedFarmerId));if(!f||f.active===false){toast(t('शेतकरी सक्रिय नाही','Farmer is inactive'),true);return;}feedQuickUI.centre=String(f.center_id);}state.feedTab='sales';void go('feed');};
 await feedLedgerLoad();
 if(typeof v529BindFeedSheet==='function')v529BindFeedSheet();
}
function v517SaleDiscard(){if(typeof v529DiscardFeedSheet==='function'&&!v529DiscardFeedSheet())return false;if($('#v517SaleEditForm')?.dataset.saving==='true')return false;return !$('#v517SaleEditForm')||confirm(t('जतन न केलेले बदल सोडायचे?','Discard unsaved changes?'));}
// v529: view and register stay separate from a single atomic sheet edit.
let v529FeedEditor=null;
const v529FeedPath='/api/v3/owner/term-ledger/feed/';
function v529FeedSheetEditing(){return !!v529FeedEditor?.host.isConnected;}
// All exit paths share an in-app confirmation; invalid text counts as unsaved too.
function v531GuardNavigation(continuation){
 const e=v529FeedSheetEditing()?v529FeedEditor:typeof v532Editor!=='undefined'&&v532Editor?.host.isConnected?v532Editor:null;
 if(!e)return false;
 if(e.busy)return true;
 if(!(e.dirty??e.changes.size)){e.reset();return false;}
 window.DairyAIEntryKeys?.close(true);
 showModal(t('बदल जतन करायचे?','Save changes?'),'<p>'+t('जतन न केलेले बदल आहेत.','You have unsaved changes.')+'</p>',
 '<button type="button" id="v531Continue" class="btn outline">'+t('संपादन सुरू ठेवा','Keep editing')+'</button><button type="button" id="v531Discard" class="btn outline">'+t('बदल सोडा','Discard changes')+'</button><button type="button" id="v531SaveLeave" class="btn primary">'+t('जतन व पुढे','Save & leave')+'</button>');
 const keep=$('#v531Continue'),discard=$('#v531Discard'),save=$('#v531SaveLeave');
 keep.onclick=closeModal;discard.onclick=()=>{closeModal();e.reset();continuation?.();};
 save.disabled=!e.canSave?.();save.onclick=()=>{closeModal();void e.save?.(continuation);};
 const buttons=[keep,discard,save];buttons.forEach((button,i)=>button.onkeydown=ev=>{if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(ev.key)){ev.preventDefault();const step=['ArrowLeft','ArrowUp'].includes(ev.key)?-1:1;for(let j=1;j<=buttons.length;j++){const next=buttons[(i+step*j+buttons.length*2)%buttons.length];if(!next.disabled){next.focus();break;}}}});
 keep.focus();return true;
}
function v529DiscardFeedSheet(){
 return !v531GuardNavigation(null);
}
function v531BindToolbarKeys(host){
 if(!host)return;
 host.addEventListener('keydown',event=>{
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'&&v529FeedSheetEditing()){event.preventDefault();void v529FeedEditor.save?.();return;}
  if(event.defaultPrevented||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key)||event.target.matches('select,textarea')||event.target.matches('input')&&!(event.altKey||event.key==='ArrowDown'||event.key==='ArrowUp'))return;
  const controls=[...host.querySelectorAll('button:not([hidden]):not(:disabled),input:not([hidden]):not(:disabled)')].filter(el=>!el.closest('[hidden]'));
  const i=controls.indexOf(event.target),next=controls[i+(['ArrowLeft','ArrowUp'].includes(event.key)?-1:1)];
  if(i>=0&&next){event.preventDefault();next.focus();}
 });
}
function v529BindFeedSheet(){
 const host=$('#feedLedgerRows'),edit=$('#v529FeedEdit'),save=$('#v529FeedSave'),cancel=$('#v529FeedCancel'),notice=$('#v529FeedNotice'),send=$('#v529FeedMessages'),search=$('#v529FeedSearch'),sheet=host?.closest('.v517-sale-sheet');
 if(!host||!edit)return;
 const scope=ownerOfflineScope(),alive=()=>host.isConnected&&scope===ownerOfflineScope();
 edit.hidden=state.session?.role!=='OWNER';
 const filter=()=>{const q=search.value.trim().toLowerCase();host.querySelectorAll('tr[data-feed-id]').forEach(tr=>{const row=state.feedRows.find(r=>r.item_id===Number(tr.dataset.feedId));tr.hidden=!!row&&!([row.code,row.name,row.product,row.date].join(' ').toLowerCase().includes(q));});};
 search.oninput=filter;v531BindToolbarKeys(search.closest('.v531-sale-toolbar'));
 let pending=null;
 const paintPending=result=>{if(!alive())return;pending=result;send.hidden=!result?.event_ids?.length;send.textContent=t('संदेश पाठवा','Send messages')+(result?.farmer_count?' ('+result.farmer_count+')':'');const ids=new Set(result?.sale_ids||[]),byId=new Map(state.feedRows.map(r=>[r.item_id,r]));for(const tr of host.querySelectorAll('tr[data-feed-id]')){const row=byId.get(Number(tr.dataset.feedId)),cell=tr.querySelector('[data-v529-status]');if(cell&&row){const waiting=ids.has(row.sale_id);cell.textContent=row.voided?'—':waiting||row.notice_state!=='SENT'?'◷':'✓✓';if(waiting)cell.title=t('बदलाचा संदेश बाकी','Correction message pending');else cell.removeAttribute('title');}}};
 const loadPending=async()=>{if(state.session?.role!=='OWNER')return;try{paintPending(await api(v529FeedPath+'correction-messages','GET',null,{fresh:true,persist:false}));}catch{/* No data changed; retry when history opens. */}};
 const showSend=(result,leave)=>{
  if(!result?.event_ids?.length)return;
  showModal(t('बदल जतन झाले','Changes saved'),'<p>'+t('बदलांचे संदेश पाठवायचे?','Send correction messages?')+' · '+result.farmer_count+' '+t('शेतकरी','farmers')+'</p><p id="v529SendError" role="status"></p>','<button type="button" class="btn outline" id="v529SendLater">'+t('नंतर','Later')+'</button> <button type="button" class="btn primary" id="v529SendAll">'+t('सर्व संदेश पाठवा','Send all messages')+'</button>');
  const yes=$('#v529SendAll');$('#v529SendLater').onclick=()=>{closeModal();leave?.();};yes.focus();
  yes.onclick=async()=>{if(yes.disabled)return;yes.disabled=true;try{for(let i=0;i<result.event_ids.length;i+=500)await api(v529FeedPath+'correction-messages/send','POST',{event_ids:result.event_ids.slice(i,i+500)},{fresh:true,persist:false});closeModal();toast(t('संदेश पाठवले','Messages sent'));await loadPending();leave?.();}catch(e){const n=$('#v529SendError');if(n)n.textContent=e.message;yes.disabled=false;}};
 };
 send.onclick=()=>showSend(pending);void loadPending();
 edit.onclick=async()=>{
  if(!alive()||v529FeedSheetEditing()||edit.disabled)return;
  edit.disabled=true;notice.textContent=t('नोंदी येत आहेत…','Loading entries…');
  try{
   // Load the complete selected worksheet before editing; do not lose drafts on paging.
   while(state.feedNext!=null&&alive()){
    if(state.feedNext>10000)throw Error(t('कमी कालावधी निवडा','Choose a shorter history range'));
    const next=state.feedNext;
    feedScrollObserver?.disconnect();
    await feedLedgerLoad(next);
    if(state.feedNext===next)throw Error(t('नोंदी पुन्हा उघडा','Reopen history and try again'));
   }
   if(!alive())return;
   feedScrollObserver?.disconnect();
   const rows=state.feedRows.filter(r=>r.editable&&!r.voided&&(!r.payment_mode||r.payment_mode==='BILL'));
   if(!rows.length){notice.textContent=t('बदलण्यायोग्य नोंदी नाहीत','No editable entries');return;}
   const byId=new Map(rows.map(r=>[r.item_id,r])),changes=new Map(),original=new Map(),draft=new Map(),rowElements=new Map([...host.querySelectorAll('tr[data-feed-id]')].map(tr=>[Number(tr.dataset.feedId),tr]));
   const baseTotal=state.feedRows.filter(r=>!r.voided).reduce((sum,r)=>sum+Number(r.line_total),0);
   const e={host,changes,dirty:false,busy:false,request:null,signature:null,reset:()=>{
    if(v529FeedEditor!==e)return;
    v529FeedEditor=null;host.oninput=host.onchange=host.onkeydown=host.onfocusin=host.onclick=null;window.DairyAIEntryKeys?.close(true);host.innerHTML=v517SaleRows(state.feedRows);sheet.classList.remove('v529-editing');edit.hidden=false;save.hidden=cancel.hidden=true;notice.textContent='';const total=$('#v517SaleTotal b');if(total)total.textContent=v529Money(baseTotal);filter();if(pending)paintPending(pending);
   }};
   v529FeedEditor=e;edit.hidden=true;save.hidden=cancel.hidden=false;save.disabled=true;sheet.classList.add('v529-editing');
   const pick=(field,options,value,name)=>'<select data-v529-field="'+field+'" aria-label="'+clean(name)+'">'+options.map(([id,label])=>'<option value="'+clean(id)+'" '+(String(id)===String(value)?'selected':'')+'>'+clean(label)+'</option>').join('')+'</select>';
   for(const r of rows){
    const tr=rowElements.get(r.item_id);if(!tr)continue;
    const currentFarmer=state.customers.find(c=>Number(c.id)===Number(r.farmer_id));
    const feedOptions=productOptions().filter(([id])=>String(id)===String(r.product_id)||state.products.find(p=>String(p.id)===String(id)&&p.active!==false&&Number(p.selling_price)>0));
    if(!feedOptions.some(([id])=>String(id)===String(r.product_id)))feedOptions.push([r.product_id,r.product]);
    const qty=String(Number(r.quantity)),roll=String(r.code??currentFarmer?.code??'');
    original.set(r.item_id,{roll,farmer:String(r.farmer_id),product:String(r.product_id),qty});draft.set(r.item_id,{...original.get(r.item_id)});
    tr.cells[0].innerHTML='<button type="button" class="v486-delete" data-v529-delete="'+r.item_id+'" aria-label="'+t('नोंद रद्द','Cancel receipt')+'">'+DairyAIRegister486.icon('trash')+'</button>';
    tr.cells[1].innerHTML='<input data-v529-field="roll" data-v531-caret inputmode="numeric" autocomplete="off" aria-label="'+t('रोल','Roll')+'" value="'+clean(roll)+'">';
    tr.cells[2].innerHTML='<span data-v531-farmer>'+clean(r.name)+'</span><small data-v531-centre>'+clean(currentFarmer?.center_id?centerLabel(currentFarmer.center_id):'')+'</small><small>'+clean(r.date.slice(8)+'/'+r.date.slice(5,7))+'</small><select data-v531-choice hidden aria-label="'+t('केंद्र निवडा','Choose centre')+'"></select>';
    tr.cells[3].innerHTML=pick('product',feedOptions,r.product_id,t('खाद्य','Feed'));
    tr.cells[4].innerHTML='<input data-v529-field="qty" data-v531-caret inputmode="decimal" autocomplete="off" aria-label="'+t('प्रमाण','Quantity')+'" value="'+clean(qty)+'">';
   }
   const fields=()=>[...host.querySelectorAll('tr:not([hidden]) [data-v529-field]')];
   const reveal=(el,pad)=>{const node=el._v513Focus?el.nextElementSibling:el;if(!node?.isConnected)return;if(pad){const top=sheet.getBoundingClientRect().top;sheet.style.setProperty('--v529-room',Math.max(90,pad.top-top-8)+'px');if(top+90>pad.top)window.scrollBy?.(0,top+90-pad.top+8);}node.scrollIntoView?.({block:'nearest',inline:'nearest'});if(pad&&node.getBoundingClientRect().bottom>pad.top-8)window.scrollBy?.(0,node.getBoundingClientRect().bottom-pad.top+12);};
   const nav=(el,key)=>{const cells=fields(),index=cells.indexOf(el);if(index<0)return;const col=index%3;const next=key==='up'?index-3:key==='previous'?index-1:key==='down'?index+3:key==='left'?index-Math.min(1,col):key==='right'?index+Math.min(1,2-col):index+1;const dest=cells[next];if(dest){if(dest._v513Focus)dest._v513Focus();else dest.focus({preventScroll:true});reveal(dest);}};
   const update=()=>{
    changes.clear();let valid=true,delta=0,dirty=false;
    for(const r of rows){const d=draft.get(r.item_id),o=original.get(r.item_id),tr=rowElements.get(r.item_id);if(!tr)continue;
     const changed=d.roll!==o.roll||d.farmer!==o.farmer||d.product!==o.product||d.qty!==o.qty;dirty||=changed;
     tr.classList.toggle('v529-dirty',changed);let price=Number(r.price),q=d.qty===o.qty?Number(r.quantity):Number(d.qty),p=state.products.find(x=>String(x.id)===d.product);
     if(changed){if(!p||!d.farmer||!d.roll||(d.product!==o.product&&Number(p.selling_price)<=0)||!(d.qty===o.qty||/^\d{1,11}(?:\.\d{1,3})?$/.test(d.qty))||q<=0){valid=false;continue;}price=d.product===o.product?Number(r.price):Number(p.selling_price);
      changes.set(r.item_id,{sale_id:r.sale_id,item_id:r.item_id,expected_farmer_id:r.farmer_id,expected_product_id:r.product_id,expected_quantity:r.quantity,expected_price:r.price,expected_sale_total:r.sale_total,farmer_id:Number(d.farmer),product_id:Number(d.product),quantity:d.qty===o.qty?r.quantity:d.qty,expected_catalog_price:p.selling_price});}
     const amount=changed?Math.round(q*price*100)/100:Number(r.line_total);
     tr.cells[5].textContent=v529Money(price);tr.cells[6].querySelector('b').textContent=v529Money(amount);delta+=amount-Number(r.line_total);
    }
    const total=$('#v517SaleTotal b');if(total&&valid)total.textContent=v529Money(baseTotal+delta);
    e.dirty=dirty;save.disabled=!valid||!changes.size||changes.size>500||e.busy;e.canSave=()=>!save.disabled;notice.textContent=!valid?t('प्रमाण तपासा','Check quantity'):changes.size>500?t('500 पर्यंत नोंदी बदला','Edit at most 500 rows per save'):changes.size?t('बदल बाकी','Unsaved changes')+' · '+changes.size+' · '+v529Money(baseTotal+delta):'';
   };
   const assignFarmer=(id,roll,farmer)=>{
    const sale=byId.get(id).sale_id;
    for(const r of rows.filter(r=>r.sale_id===sale)){
     const d=draft.get(r.item_id),tr=rowElements.get(r.item_id);d.roll=roll;d.farmer=farmer?String(farmer.id):'';
     const input=tr.querySelector('[data-v529-field="roll"]');if(input.value!==roll)input.value=roll;
     tr.querySelector('[data-v531-farmer]').textContent=farmer?.name||'—';
     tr.querySelector('[data-v531-centre]').textContent=farmer?.center_id?centerLabel(farmer.center_id):'';
     const choice=tr.querySelector('[data-v531-choice]');choice.hidden=true;
    }
   };
   const input=event=>{if(v529FeedEditor!==e)return;const el=event.target;if(!el.matches('[data-v529-field],[data-v531-choice]'))return;
    const tr=el.closest('tr'),id=Number(tr.dataset.feedId),d=draft.get(id),field=el.dataset.v529Field;
    if(el.matches('[data-v531-choice]')){const farmer=state.customers.find(c=>String(c.id)===el.value);if(farmer)assignFarmer(id,String(farmer.code),farmer);}
    else if(field==='roll'){
     const roll=el.value.trim(),matches=state.customers.filter(c=>c.active!==false&&String(c.code)===roll);
     const originalFarmer=matches.find(c=>String(c.id)===original.get(id).farmer);
     if(matches.length===1||roll===original.get(id).roll&&originalFarmer)assignFarmer(id,roll,matches.length===1?matches[0]:originalFarmer);
     else{assignFarmer(id,roll,null);const choice=tr.querySelector('[data-v531-choice]');if(matches.length>1){choice.innerHTML='<option value="">'+t('केंद्र निवडा','Choose centre')+'</option>'+matches.map(c=>'<option value="'+clean(c.id)+'">'+clean(c.name+' · '+centerLabel(c.center_id))+'</option>').join('');choice.hidden=false;}tr.querySelector('[data-v531-farmer]').textContent=matches.length>1?t('केंद्र निवडा','Choose centre'):t('शेतकरी सापडला नाही','Farmer not found');}
    }else d[field]=el.value;
    update();};
   host.oninput=input;host.onchange=input;
   host.onfocusin=event=>{if(event.target.matches('input[data-v529-field]')&&!event.target.matches('[data-v531-caret]'))event.target.select();};
   host.onkeydown=event=>{if(v529FeedEditor!==e)return;if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'){event.preventDefault();if(!save.disabled)save.click();return;}if(event.target.matches('select[data-v529-field]')&&event.key==='F2'){event.preventDefault();try{event.target.showPicker?.();}catch{}return;}if(!event.ctrlKey&&!event.metaKey&&event.target.matches('[data-v529-field]')&&['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Enter'].includes(event.key)&&(!event.target.matches('[data-v531-caret]')||event.altKey||!['ArrowLeft','ArrowRight'].includes(event.key))){event.preventDefault();nav(event.target,event.key==='Enter'?'next':event.key.slice(5).toLowerCase());}};
   if(window.DairyAIEntryKeys)window.DairyAIEntryKeys.bind(host,{fields,navigateKey:nav,reveal,nativeSelects:true,preserveCaret:true});
   host.onclick=event=>{const b=event.target.closest('[data-v529-delete]');if(!b||v529FeedEditor!==e)return;const id=Number(b.dataset.v529Delete);if(e.dirty){notice.textContent=t('आधी बदल जतन करा किंवा रद्द करा','Save or cancel edits first');return;}e.reset();void run(()=>voidTermFeed({dataset:{id}}));};
   cancel.onclick=()=>{if(!v531GuardNavigation(()=>edit.focus()))edit.focus();};
   e.save=async(leave)=>{if(save.disabled||!alive()||e.busy)return;const list=[...changes.values()],signature=JSON.stringify(list);if(signature!==e.signature){e.signature=signature;e.request=milkRequestId();}e.busy=true;save.disabled=true;cancel.disabled=true;host.querySelectorAll('input,select,button').forEach(x=>x.disabled=true);
    try{const result=await api(v529FeedPath+'revise-batch','POST',{request_id:e.request,changes:list},{fresh:true,persist:false});if(!alive())return;e.reset();try{await feedLedgerLoad();}catch{}if(result.event_ids?.length)paintPending(result);await loadPending();if(alive()&&result.event_ids?.length)showSend(result,leave);else{toast(t('बदल जतन झाले','Changes saved'));leave?.();}}
    catch(error){if(alive()){notice.textContent=error.message;save.disabled=false;host.querySelectorAll('input,select,button').forEach(x=>x.disabled=false);}}
    finally{e.busy=false;cancel.disabled=false;}
   };
   save.onclick=()=>void e.save();
   update();const first=fields()[0];if(first?._v513Focus)first._v513Focus();else first?.focus();
  }catch(error){if(alive()){if(v529FeedSheetEditing())v529FeedEditor.reset();notice.textContent=error.message;}}
  finally{if(alive())edit.disabled=false;}
 };
}
function v531RatesMarkup(){
 const rows=state.products.filter(p=>p.active!==false);
 return '<div class="v531-rates"><div class="v529-feed-tools"><input id="v531RateSearch" type="search" placeholder="'+t('खाद्य शोधा','Search feed')+'"><button class="btn outline" id="v531RateEdit">'+dairyNavIcon('pencil')+' Edit</button><button class="btn primary" id="v531RateSave" hidden>'+t('बदल जतन करा','Save changes')+'</button><button class="btn outline" id="v531RateCancel" hidden>'+t('रद्द','Cancel')+'</button><span id="v531RateNotice" role="status"></span></div><div class="v531-grid"><table class="v516-sheet"><thead><tr><th>'+t('खाद्य','Feed')+'</th><th>'+t('साठा','Stock')+'</th><th>'+t('खरेदी दर ₹','Purchase rate ₹')+'</th><th>'+t('विक्री दर ₹','Selling rate ₹')+'</th></tr></thead><tbody id="v531RatesBody">'+rows.map(p=>'<tr data-v531-product="'+p.id+'"><td>'+clean(p.product_name)+'</td><td>'+feedQuantity(p.available_quantity??p.stock_quantity)+' '+clean(feedUnit(p.unit))+'</td><td>'+money(p.purchase_price)+'</td><td data-v531-rate>'+ (Number(p.selling_price)>0?money(p.selling_price):'—')+'</td></tr>').join('')+'</tbody></table></div></div>';
}
function v531BindRates(){
 const host=$('#v531RatesBody'),edit=$('#v531RateEdit'),save=$('#v531RateSave'),cancel=$('#v531RateCancel'),notice=$('#v531RateNotice'),search=$('#v531RateSearch');
 if(!host)return;v531BindToolbarKeys(edit.parentElement);
 const scope=ownerOfflineScope(),alive=()=>host.isConnected&&scope===ownerOfflineScope(),tr=()=>[...host.querySelectorAll('[data-v531-product]')];
 search.oninput=()=>tr().forEach(row=>row.hidden=!row.cells[0].textContent.toLowerCase().includes(search.value.trim().toLowerCase()));
 edit.onclick=()=>{
  if(v529FeedSheetEditing())return;
  const changes=new Map(),original=new Map(state.products.map(p=>[Number(p.id),String(p.selling_price)]));
  const e={host,changes,dirty:false,busy:false,reset:()=>{
   if(v529FeedEditor!==e)return;v529FeedEditor=null;window.DairyAIEntryKeys?.close(true);
   tr().forEach(row=>{const p=state.products.find(p=>Number(p.id)===Number(row.dataset.v531Product));row.cells[3].textContent=Number(p?.selling_price)>0?money(p.selling_price):'—';});
   host.oninput=host.onkeydown=null;edit.hidden=false;save.hidden=cancel.hidden=true;notice.textContent='';
  }};v529FeedEditor=e;edit.hidden=true;save.hidden=cancel.hidden=false;
  tr().forEach(row=>{const p=original.get(Number(row.dataset.v531Product));row.cells[3].innerHTML='<input data-v531-caret data-v531-rate-input inputmode="decimal" autocomplete="off" aria-label="'+t('विक्री दर','Selling rate')+'" value="'+(Number(p)>0?clean(String(Number(p))):'')+'">';});
  const fields=()=>[...host.querySelectorAll('tr:not([hidden]) [data-v531-rate-input]')],nav=(el,k)=>{const a=fields(),i=a.indexOf(el),next=a[i+(['up','previous','left'].includes(k)?-1:1)];if(next){next.focus();next.scrollIntoView?.({block:'nearest',inline:'nearest'});}};
  const update=()=>{changes.clear();let valid=true,dirty=false;tr().forEach(row=>{const id=Number(row.dataset.v531Product),value=row.querySelector('input').value,prev=original.get(id);if((value===''&&Number(prev)===0)||(value!==''&&Number(value)===Number(prev)))return;dirty=true;if(!/^\d{1,10}(?:\.\d{1,2})?$/.test(value)||Number(value)<=0){valid=false;return;}changes.set(id,{product_id:id,expected_price:prev,selling_price:value});});e.dirty=dirty;save.disabled=!valid||!changes.size||e.busy;notice.textContent=!valid?t('दर तपासा','Check rates'):dirty?t('बदल बाकी','Unsaved changes'):'';};
  e.canSave=()=>!save.disabled;host.oninput=update;
  host.onkeydown=ev=>{if((ev.ctrlKey||ev.metaKey)&&ev.key.toLowerCase()==='s'){ev.preventDefault();if(!save.disabled)save.click();}};
  window.DairyAIEntryKeys?.bind(host,{fields,navigateKey:nav,preserveCaret:true,reveal:(el,pad)=>{el.scrollIntoView?.({block:'nearest',inline:'nearest'});if(pad&&el.getBoundingClientRect().bottom>pad.top-8)window.scrollBy?.(0,el.getBoundingClientRect().bottom-pad.top+12);}});
  e.save=async(leave)=>{if(e.busy||!e.canSave()||!alive())return;e.busy=true;save.disabled=true;cancel.disabled=true;host.querySelectorAll('input').forEach(x=>x.disabled=true);
    try{await api('/api/feed/selling-rates','PUT',{rates:[...changes.values()]},{fresh:true,persist:false});if(!alive())return;state.products=state.products.map(p=>changes.has(Number(p.id))?{...p,selling_price:changes.get(Number(p.id)).selling_price}:p);e.reset();void v523FeedRead('/api/feed/products');toast(t('दर जतन झाले','Rates saved'));leave?.();}
    catch(error){if(alive()){notice.textContent=error.message;host.querySelectorAll('input').forEach(x=>x.disabled=false);save.disabled=false;}}finally{e.busy=false;cancel.disabled=false;}
  };
  save.onclick=()=>void e.save();cancel.onclick=()=>{if(!v531GuardNavigation(()=>edit.focus()))edit.focus();};update();fields()[0]?.focus();
 };
}
function v517RestoreSaleRows(){
 const host=$('#feedLedgerRows');if(host)host.innerHTML=v517SaleRows(state.feedRows);
}
function v517EditDayFeed(button){
 const row=state.feedRows.find(r=>r.item_id===Number(button.dataset.id));if(!row||!row.editable||row.voided||state.session?.role!=='OWNER'||row.payment_mode&&row.payment_mode!=='BILL')return;
 if(!v517SaleDiscard())return;v517RestoreSaleRows();
 const tr=$('#feedLedgerRows [data-feed-id="'+row.item_id+'"]');if(!tr)return;
 // Existing financial correction contract: edit directly in the three cells;
 // the reason and one shared save action appear only while editing this row.
 tr.cells[2].innerHTML=select('feedEditCustomer',t('शेतकरी','Farmer'),customerOptions(),row.farmer_id);
 tr.cells[3].innerHTML=select('feedEditProduct',t('खाद्य','Feed'),productOptions(),row.product_id);
 tr.cells[4].innerHTML=input('feedEditQty',t('प्रमाण','Quantity'),row.quantity,'number','min="0.001" step="0.001" inputmode="decimal"');
 tr.cells[5].innerHTML='<span id="feedEditRate"></span>';tr.cells[6].innerHTML='<b id="feedEditAmount"></b>';
 tr.classList.add('v517-editing-row');
 tr.insertAdjacentHTML('afterend','<tr class="v517-sale-edit-row"><td colspan="8"><form id="v517SaleEditForm" class="v517-sale-edit"><div>'+input('feedEditReason',t('बदलाचे कारण','Reason'),'','text','maxlength="200" required')+'</div><div class="v516-stage-actions"><button type="button" class="btn outline" id="v517CancelEdit">'+t('रद्द','Cancel')+'</button><button class="btn primary" type="submit">'+t('बदल जतन करा','Save changes')+'</button></div></form></td></tr>');
 const form=$('#v517SaleEditForm');for(const id of ['feedEditCustomer','feedEditProduct','feedEditQty']){const el=$('#'+id);el.addEventListener('input',feedEditPreview);el.addEventListener('change',feedEditPreview);}
 $('#v517CancelEdit').onclick=v517RestoreSaleRows;
 form.onsubmit=e=>{e.preventDefault();if(form.dataset.saving==='true')return;form.dataset.saving='true';void run(async()=>{try{await confirmFeedRevision({dataset:{id:row.item_id}});}finally{form.dataset.saving='false';}});};
 feedEditPreview();$('#feedEditQty')?.focus();
}
function v517CancelDayFeed(button){if(!v517SaleDiscard())return;v517RestoreSaleRows();return voidTermFeed(button);}
function v509FeedHome(){
 const cards=[['saleHub',v517FeedSymbol('sale'),t('विक्री','Sales'),t('शेतकऱ्यांना खाद्य द्या','Record farmer sales')],['purchaseHub',v517FeedSymbol('purchase'),t('खरेदी व साठा','Purchase & stock'),t('खरेदी, साठा व व्यापारी','Purchases, stock and dealer payments')]];
 return '<div class="v509-feed-home">'+cards.map(([id,icon,label,sub])=>`<button type="button" class="v509-feed-card" data-action="feedTab" data-value="${id}"><span aria-hidden="true">${icon}</span><div><b>${label}</b><small>${sub}</small></div><span aria-hidden="true">›</span></button>`).join('')+'</div>';
}
function v509FeedHeader(tab){
 const link=(label,dest)=>btn(label,'feedTab','outline','data-value="'+dest+'"');
 if(tab==='sales')return '<div class="v517-feed-heading"><b>'+t('विक्री नोंदी','Sale entries')+'</b></div>';
 if(tab==='saleDay')return '<div class="v517-feed-heading"><b>'+t('पशुखाद्य विक्री','Feed sales')+'</b></div>';
 if(tab==='purchase'||tab==='purchaseSetup')return '<div class="v517-feed-heading" hidden><b>'+t('खरेदी नोंदी','Purchase entries')+'</b></div>';
 const title=({sellingRates:t('विक्री दर','Selling rates'),stock:t('पशुखाद्य साठा','Feed stock'),history:t('विक्री इतिहास','Sales history'),purchaseHistory:t('खरेदी इतिहास','Purchase history'),stockDetail:t('साठा','Stock'),accounts:t('व्यापारी हिशोब','Dealer accounts'),purchaseDates:t('पशुखाद्य खरेदी','Feed purchases'),purchaseDay:t('पशुखाद्य खरेदी','Feed purchases'),saleDates:t('पशुखाद्य विक्री','Feed sales')})[tab]||'';
 return '<div class="v517-feed-heading"><b>'+title+'</b>'+(tab==='accounts'?'<button type="button" class="btn outline" id="v519DealerAddTop">+ '+t('व्यापारी','Dealer')+'</button>':'')+'</div>';
}
// v520: read-only purchase hub. Keep the existing purchase register route and durable draft.
function v520PurchaseHub(){
 const range=termFor(dairyDay());let draft=null,error=false;try{const p=v516Purchase();if(v517HasPurchaseDraft(p))draft=p;}catch{error=true;}
 const date=draft?v517DraftDay(draft):dairyDay();
 const card=(dest,icon,label,value,sub,footer,extra='')=>'<button type="button" class="v520-hub-card '+extra+'" data-action="feedTab" data-value="'+dest+'"><span class="v520-card-header"><span class="v520-card-icon">'+dairyNavIcon(icon)+'</span><b>'+label+'</b><span aria-hidden="true" class="v520-chevron">›</span></span><strong class="v520-card-value">'+value+'</strong><small class="v521-card-caption">'+sub+'</small><span class="v521-card-lines">'+footer+'</span></button>';
 return '<section class="v520-purchase-hub v521-purchase-hub"><div class="v521-hub-heading"><b>'+t('पशुखाद्य खरेदी','Feed purchases')+'</b><small>'+clean(compactTermLabel(range))+'</small></div><div class="v520-hub-cards">'+[
 card('purchaseSetup','purchase-register',t('खरेदी नोंदी','Purchase entries'),draft?t('अपूर्ण खरेदी','Resume purchase'):t('नवीन खरेदी','New purchase'),error?t('मसुदा तपासा','Check draft'):draft?t('नोंदी ','Entries ')+num(draft.rows.length):t('तारीख व व्यापारी','Date & dealer'),'<span><small>'+t('तारीख','Date')+'</small><b>'+clean(v516DayLabel(date))+'</b></span>','v521-entry-card v520-hero-action'),
 card('purchaseHistory','receipt',t('खरेदी इतिहास','Purchase history'),'<span id="v520HubTotal">—</span>',t('चालू टर्म','Current term'),'<span><small id="v520HubHistory">—</small><small id="v520HubHistorySub"></small></span>'),
 card('accounts','advance',t('व्यापारी हिशोब','Dealer accounts'),'<span id="v520HubDue">—</span>',t('एकूण देणे बाकी','Total outstanding'),'<span id="v520HubDueSub">—</span><span id="v521HubDealers" class="v521-preview-lines"></span>'),
 card('stock','warehouse',t('साठा','Stock'),'<span id="v520HubStock">—</span>',t('साठ्याची किंमत','Stock value'),'<span id="v520HubStockSub">—</span><span id="v521HubStockItems" class="v521-preview-lines"></span>')
 ].join('')+'</div></section>';
}
async function v520BindPurchaseHub(current){
 const host=$('.v520-purchase-hub');if(!host)return;v520CardKeys(host.querySelector('.v520-hub-cards'),'.v520-hub-card');
 const range=termFor(dairyDay()),args={start:range.start,end:range.end>dairyDay()?dairyDay():range.end};
 const put=(id,val)=>{if(current()&&host.isConnected){const el=host.querySelector('#'+id);if(el)el.textContent=val;}};
 const lines=(id,rows)=>{if(!current()||!host.isConnected)return;const el=host.querySelector('#'+id);if(!el)return;el.replaceChildren(...rows.map(([name,amount])=>{const row=document.createElement('span'),label=document.createElement('small'),b=document.createElement('b');label.textContent=name;b.textContent=amount;row.append(label,b);return row;}));};
 const read=async(path,paint,failed)=>{try{const apply=data=>{if(current()&&host.isConnected)paint(data);};const data=await v523FeedRead(path,apply);apply(data);}catch(e){if(current()&&host.isConnected)failed();}};
 const unavailable=t('उपलब्ध नाही','Unavailable');
 await Promise.all([
  read('/api/feed/accounts?'+qs(args),d=>{put('v520HubDue',d.dealer_due==null?'—':v521HubMoney(d.dealer_due));const dealers=(d.dealers||[]).filter(x=>Number(x.balance)>0).sort((a,b)=>Number(b.balance)-Number(a.balance));put('v520HubDueSub',num(dealers.length)+' '+t('व्यापारी','dealers'));lines('v521HubDealers',dealers.slice(0,2).map(x=>[x.name,v521HubMoney(x.balance)]));},()=>put('v520HubDueSub',unavailable)),
  read('/api/feed/purchase-register/calendar?'+qs(args),d=>{put('v520HubTotal',d.total==null?'—':v521HubMoney(d.total));put('v520HubHistory',num(d.count??0)+' '+t('खरेदी','purchases'));const latest=[...(d.rows||[])].filter(r=>Number(r.count)>0).sort((a,b)=>String(b.date).localeCompare(String(a.date)))[0];if(latest)put('v520HubHistorySub',v516DayLabel(latest.date));},()=>put('v520HubHistorySub',unavailable)),
  read('/api/feed/dashboard',d=>{put('v520HubStock',d.total_inventory_value==null?'—':v521HubMoney(d.total_inventory_value));put('v520HubStockSub',num((d.products||[]).length)+' '+t('खाद्य प्रकार','feed types'));lines('v521HubStockItems',(d.products||[]).filter(x=>x.product_name&&x.available_quantity!=null).slice(0,2).map(x=>[x.product_name,feedQuantity(x.available_quantity)+' '+feedUnit(x.unit)]));},()=>put('v520HubStockSub',unavailable))
 ]);
}
function v521HubMoney(v){return v==null||v===''||!Number.isFinite(Number(v))?'—':'₹'+Number(v).toLocaleString('en-IN',{maximumFractionDigits:2});}
// The setup screen uses native date and select controls on mobile, and
// ordinary Up/Down/Enter keyboard movement on laptop. It never writes a receipt.
function v521PurchaseSetupMarkup(){
 const p=v516Purchase(),draft=v517HasPurchaseDraft(p),saved=p.rows[0]||p.pending?.lines?.[0]||feedQuickUI.stockRequest?.body||p.input||{};
 const day=draft?v517DraftDay(p):feedQuickUI.stockDay||p.input?.purchase_date||dairyDay();
 const dealer=String(draft?(saved.dealer_id||''):(p.input?.dealer_id||feedQuickUI.dealer||''));
 if(draft)return '<section class="v521-setup panel"><div class="v521-draft-info"><b>'+t('अपूर्ण खरेदी','Unfinished purchase')+'</b><span>'+clean(v516DayLabel(day))+' · '+clean(v516DealerName(dealer))+'</span><small>'+num(p.rows.length)+' '+t('नोंदी सुरक्षित आहेत','rows saved on device')+'</small></div><button type="button" id="v521ResumePurchase" class="btn primary">'+t('खरेदी पुढे चालू ठेवा','Resume purchase')+' →</button></section>';
 return '<form id="v521PurchaseSetup" class="panel v521-setup"><div class="v521-setup-fields"><div class="v521-setup-date">'+input('v521PurchaseDate',t('खरेदी तारीख','Purchase date'),day,'date','required max="'+dairyDay()+'"')+'</div><div class="v521-setup-dealer">'+select('v521PurchaseDealer',t('व्यापारी','Dealer'),[['',t('व्यापारी निवडा','Select dealer')],...feedQuickUI.dealers.map(d=>[d.id,d.name])],dealer)+'<button class="btn outline v521-new-dealer" type="button" id="v521AddDealer" aria-label="'+t('नवीन व्यापारी','New dealer')+'">'+dairyNavIcon('plus')+'</button></div></div><div id="v521SetupStatus" class="v519-duplicate" role="status" hidden></div><button type="submit" class="btn primary" id="v521OpenRegister">'+t('नोंदवही उघडा','Open register')+' →</button></form>';
}
function v521BindPurchaseSetup(){
 const resume=$('#v521ResumePurchase');if(resume){resume.onclick=()=>{feedQuickUI.v521Context=true;state.feedTab='purchase';void go('feed');};if(!window.matchMedia('(max-width:720px), (pointer:coarse)').matches)resume.focus({preventScroll:true});return;}
 const form=$('#v521PurchaseSetup');if(!form)return;
 const date=$('#v521PurchaseDate'),dealer=$('#v521PurchaseDealer'),status=$('#v521SetupStatus'),open=$('#v521OpenRegister'),scope=ownerOfflineScope();
 dealer.required=true;const reset=()=>{status.hidden=true;status.replaceChildren();};
 date.onchange=dealer.onchange=reset;
 date.onkeydown=e=>{if(e.isComposing||e.altKey||e.ctrlKey||e.metaKey)return;if(e.key==='Enter'){e.preventDefault();if(date.checkValidity())dealer.focus();}else if(['ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();const d=v500ShiftDay(date.value||dairyDay(),e.key==='ArrowUp'?-1:1);if(d<=dairyDay()){date.value=d;reset();}}};
 dealer.onkeydown=e=>{if(e.isComposing||e.altKey||e.ctrlKey||e.metaKey)return;if(e.key==='Enter'){e.preventDefault();form.requestSubmit();}else if(['ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();dealer.selectedIndex=Math.max(0,Math.min(dealer.options.length-1,dealer.selectedIndex+(e.key==='ArrowUp'?-1:1)));reset();}};
 $('#v521AddDealer').onclick=v513DealerDialog;
 form.onsubmit=e=>{e.preventDefault();void run(async()=>{
  if(open.disabled||!validCalendarDate(date.value)||date.value>dairyDay()||!dealer.value)return;
  const p=v516Purchase();if(v517HasPurchaseDraft(p))return;
  const day=date.value,id=Number(dealer.value);if(!feedQuickUI.dealers.some(d=>Number(d.id)===id))return;
  open.disabled=true;reset();
  try{
   let match=null;try{const data=await api('/api/feed/purchase-register/day?'+qs({day}),'GET',null,{fresh:navigator.onLine!==false});match=(data.receipts||[]).find(r=>!r.voided&&Number(r.dealer_id)===id);}catch(error){if(error.status===401||error.status===403)throw error;/* Existing server-side duplicate validation remains authoritative. */}
   if(!form.isConnected||state.page!=='feed'||state.feedTab!=='purchaseSetup'||scope!==ownerOfflineScope()||date.value!==day||Number(dealer.value)!==id)return;
   if(match){feedQuickUI.stockDay=day;feedQuickUI.dealer=String(id);status.hidden=false;status.textContent=t('या व्यापाऱ्याची खरेदी या दिवशी आधीच नोंदली आहे','Purchase already recorded for this dealer and date');const b=document.createElement('button');b.type='button';b.className='btn outline small';b.textContent=t('नोंद पहा','View receipt');b.onclick=()=>void run(()=>{if(match.receipt)return v516OpenReceipt(match.receipt);feedQuickUI.purchaseHistoryDay=day;state.feedTab='purchaseHistory';return go('feed');});status.append(b);return;}
   // Preserve prior product/rates, but never reassign a staged row or recovery request.
   if(v517HasPurchaseDraft(v516Purchase()))return;
   v516PatchPurchase({stage:'entry',returnDay:day,reviewPayment:null,fromHistory:false,input:{...p.input,purchase_date:day,dealer_id:id,quantity:''}});
   feedQuickUI.stockDay=day;feedQuickUI.dealer=String(id);feedQuickUI.v521Context=true;feedQuickUI.v521FocusProduct=true;state.feedTab='purchase';await go('feed');
  }finally{open.disabled=false;}
 });};
 if(!window.matchMedia('(max-width:720px), (pointer:coarse)').matches)date.focus({preventScroll:true});
}

function v509PurchaseHistory(){
 const range=termFor(feedQuickUI.purchaseHistoryDay||dairyDay()),mode=feedQuickUI.purchaseHistoryMode||'term';
 return '<div class="dai-shift-toggle v519-history-mode">'+[['term',t('टर्मनुसार','By term')],['dealer',t('व्यापाऱ्यानुसार','By dealer')]].map(([k,l])=>'<button type="button" data-v519-purchase-mode="'+k+'" class="'+(mode===k?'active':'')+'" aria-pressed="'+(mode===k)+'">'+l+'</button>').join('')+'</div>'+(mode==='term'?'<div class="v500-date-nav"><button type="button" data-v509-purchase-term="-1">‹</button><b>'+clean(compactTermLabel(range))+'</b><button type="button" data-v509-purchase-term="1" '+(range.end>=dairyDay()?'disabled':'')+'>›</button></div>':'')+(mode==='dealer'?'<div id="v519HistoryDealer" class="v520-dealer-filter"></div>':'')+'<div id="v513PurchaseTotal" class="v518-summary"></div><div id="v509PurchaseRows" class="v519-receipt-cards">'+loading()+'</div>';
}
// Native buttons retain Tab/Enter and tap behaviour; arrow navigation uses visible cards.
function v520CardKeys(host,selector){
 if(!host)return;
 host.onkeydown=e=>{
  const card=e.target.closest(selector);if(!card||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(e.key)||e.altKey||e.ctrlKey||e.metaKey)return;
  const cards=[...host.querySelectorAll(selector)].filter(b=>!b.disabled&&!b.closest('[hidden]')),i=cards.indexOf(card);if(i<0||!cards.length)return;
  let j=e.key==='Home'?0:e.key==='End'?cards.length-1:i+(['ArrowLeft','ArrowUp'].includes(e.key)?-1:1);
  if(e.key==='ArrowUp'||e.key==='ArrowDown'){
   const a=card.getBoundingClientRect(),down=e.key==='ArrowDown';
   const next=cards.map((b,k)=>({k,r:b.getBoundingClientRect()})).filter(x=>down?x.r.top>a.top+3:x.r.top<a.top-3).sort((x,y)=>Math.abs(x.r.top-a.top)-Math.abs(y.r.top-a.top)||Math.abs(x.r.left-a.left)-Math.abs(y.r.left-a.left))[0];
   if(next)j=next.k;
  }
  e.preventDefault();cards[(j+cards.length)%cards.length].focus();
 };
}
async function v509BindPurchaseHistory(){
 const host=$('#v509PurchaseRows'),range=termFor(feedQuickUI.purchaseHistoryDay||dairyDay()),scope=ownerOfflineScope(),end=range.end>dairyDay()?dairyDay():range.end;let seq=0,before=null,shown=[],total=0;
 const refresh=()=>{const panel=host.closest('.v509-feed-workspace');if(panel){panel.innerHTML=v509PurchaseHistory();void v509BindPurchaseHistory();}else void go('feed');};
 v520CardKeys($('.v519-history-mode'),'[data-v519-purchase-mode]');
 $$('[data-v519-purchase-mode]').forEach(b=>b.onclick=()=>{feedQuickUI.purchaseHistoryMode=b.dataset.v519PurchaseMode;feedQuickUI.v520FocusHistory=feedQuickUI.purchaseHistoryMode==='dealer';refresh();});
 $$('[data-v509-purchase-term]').forEach(b=>b.onclick=()=>{feedQuickUI.purchaseHistoryDay=Number(b.dataset.v509PurchaseTerm)<0?v500ShiftDay(range.start,-1):v500ShiftDay(range.end,1);refresh();});
 const dealerHost=$('#v519HistoryDealer');if(dealerHost){try{const dealers=await api('/api/feed/dealers');if(!host.isConnected||scope!==ownerOfflineScope())return;feedQuickUI.dealers=dealers;dealerHost.innerHTML=select('v519HistoryDealerSelect',t('व्यापारी','Dealer'),[['',t('व्यापारी निवडा','Select dealer')],...dealers.map(x=>[x.id,x.name])],feedQuickUI.historyDealer||'');const selector=$('#v519HistoryDealerSelect');selector.onchange=e=>{feedQuickUI.historyDealer=e.target.value;void load();};selector.onkeydown=e=>{if(e.key==='Enter'&&selector.value){const first=host.querySelector('.v519-receipt-card');if(first){e.preventDefault();first.focus();}}};if(feedQuickUI.v520FocusHistory){feedQuickUI.v520FocusHistory=false;selector.focus({preventScroll:true});}}catch(e){host.textContent=e.message;return;}}
 async function load(more=false){const id=++seq,dealerId=dealerHost?value('v519HistoryDealerSelect'):'';if(!more){before=null;shown=[];total=0;}if(dealerHost&&!dealerId){host.innerHTML=empty(t('व्यापारी निवडा','Select dealer'));$('#v513PurchaseTotal').textContent='';return;}
 try{const path=dealerId?'/api/feed/purchase-register/dealer-history?'+qs({dealer_id:dealerId,end:dairyDay(),...(before?{before}:{})}):'/api/feed/purchase-register/history?'+qs({start:range.start,end});const data=await api(path,'GET',null,{fresh:true});if(!host.isConnected||scope!==ownerOfflineScope()||seq!==id)return;shown.push(...(data.receipts||[]));total+=Math.round(Number(data.total||0)*100);before=data.next_before;
 $('#v513PurchaseTotal').innerHTML='<span>'+(dealerId?t('दाखवलेली खरेदी','Shown purchases'):t('एकूण खरेदी','Total purchases'))+'</span><b>'+money(total/100)+'</b>';
 host.innerHTML=shown.map(r=>'<button type="button" class="v519-receipt-card" '+(r.receipt?'data-v519-receipt="'+clean(r.receipt)+'"':'data-v519-legacy="'+Number(r.legacy_id)+'"')+'><span><b>'+clean(r.dealer_name||t('जुनी खरेदी','Legacy purchase'))+'</b><small>'+clean(v516DayLabel(r.purchase_date))+' · '+num(r.count)+' '+t('खाद्य','items')+(r.voided?' · '+t('रद्द','Voided'):'')+'</small></span><span><b>'+money(r.total)+'</b><small>'+t('बाकी','Due')+' '+money(r.due)+(Number(r.credit)?' · '+t('आगाऊ','Credit')+' '+money(r.credit):'')+'</small></span><span aria-hidden="true">›</span></button>').join('')||empty(t('खरेदी नाही','No purchases'));if(before)host.insertAdjacentHTML('beforeend','<button type="button" class="btn outline" data-v519-history-more>'+t('आणखी नोंदी','More entries')+'</button>');
 }catch(e){if(host.isConnected&&seq===id)host.textContent=e.message;}}
 v520CardKeys(host,'.v519-receipt-card');host.onclick=e=>{const more=e.target.closest('[data-v519-history-more]');if(more){more.disabled=true;void load(true);return;}const b=e.target.closest('[data-v519-receipt],[data-v519-legacy]');if(!b)return;if(b.dataset.v519Receipt){void run(()=>v516OpenReceipt(b.dataset.v519Receipt));return;}void run(async()=>{const r=await api('/api/feed/purchases/'+Number(b.dataset.v519Legacy));if(r)showModal(t('जुनी खरेदी','Legacy purchase'),'<p>'+clean(r.product_name)+' · '+feedQuantity(r.quantity)+' · '+money(v513LineTotal(r.quantity,r.purchase_rate))+'</p>'+(!r.voided&&state.session?.role==='OWNER'?'<button type="button" class="btn danger" id="v519LegacyVoid">'+t('रद्द करा','Cancel')+'</button>':''));if($('#v519LegacyVoid'))$('#v519LegacyVoid').onclick=()=>void run(async()=>{closeModal();await v513CancelPurchase(r.id);});});};
 await load();
}
function v509StockDetail(id){
 const p=state.products.find(p=>Number(p.id)===Number(id));if(!p)return empty(t('पशुखाद्य उपलब्ध नाही','Product unavailable'));return '<div class="v509-term-total">'+clean(p.product_name)+'<b>'+feedQuantity(p.available_quantity)+' '+clean(feedUnit(p.unit))+'</b></div><div class="v509-stock-rates"><span>'+t('खरेदी दर','Buy rate')+' <b>'+v519FeedMoney(p.purchase_price)+'</b></span><span>'+t('विक्री दर','Sell rate')+' <b>'+v519FeedMoney(p.selling_price)+'</b></span></div><div id="v509MovementRows"></div>'+btn(t('साठा दुरुस्ती','Stock adjustment'),'v509StockAdjust','outline','data-id="'+id+'"');
}
async function v509LoadMovements(id){const host=$('#v509MovementRows'),scope=ownerOfflineScope();if(!host)return;try{const rows=await api('/api/feed/movements?'+qs({product_id:id,limit:200}));if(!host.isConnected||scope!==ownerOfflineScope())return;host.innerHTML='<p class="small-muted">'+t('शेवटच्या २०० साठा नोंदी','Latest 200 stock movements')+'</p>'+table([t('तारीख','Date'),t('तपशील','Details'),t('आवक','In'),t('जावक','Out')],rows.map(r=>`<tr><td>${clean(r.created_at.slice(0,10))}</td><td>${clean(({PURCHASE:t('खरेदी','Purchase'),SALE:t('विक्री','Sale'),ADJUSTMENT:t('दुरुस्ती','Adjustment')})[r.movement_type]||r.movement_type)}${r.reason?' <small>'+clean(r.reason)+'</small>':''}</td><td>${Number(r.quantity_delta)>0?feedQuantity(r.quantity_delta):'—'}</td><td>${Number(r.quantity_delta)<0?feedQuantity(-Number(r.quantity_delta)):'—'}</td></tr>`).join(''));}catch(e){if(host.isConnected)host.textContent=e.message;}}
function v509StockAdjust(id){const p=state.products.find(p=>Number(p.id)===Number(id));if(!p)return;showModal(t('साठा दुरुस्ती','Stock adjustment')+' · '+clean(p.product_name),input('v509StockDelta',t('प्रमाण बदल (+ / −)','Quantity change (+ / −)'),'','number','step="0.001"')+input('v509StockReason',t('कारण','Reason'),'')+input('v509StockDate',t('तारीख','Date'),dairyDay(),'date'),btn(t('जतन करा','Save'),'v509SaveStockAdjust','primary','data-id="'+id+'"'));}
async function v509SaveStockAdjust(el){const qty=value('v509StockDelta'),note=value('v509StockReason').trim(),day=value('v509StockDate');if(!Number.isFinite(Number(qty))||!Number(qty)||!note||!validCalendarDate(day)||day>dairyDay())throw Error(t('प्रमाण, तारीख व कारण तपासा','Check quantity, date and reason'));const signature=JSON.stringify([el.dataset.id,qty,note,day]);if(feedQuickUI.adjustRequest?.sig!==signature)feedQuickUI.adjustRequest={sig:signature,id:milkRequestId()};el.disabled=true;try{await post('/api/feed/adjustments',{product_id:Number(el.dataset.id),quantity_delta:qty,reason:'physical_correction',note,adjustment_date:day,idempotency_key:feedQuickUI.adjustRequest.id});feedQuickUI.adjustRequest=null;closeModal();await go('feed');}finally{el.disabled=false;}}

function v513DealerDialog(){
 if($('#stockQuickDealer')?.disabled)return;
 showModal(t('नवीन व्यापारी','New dealer'),input('v513DealerName',t('व्यापारी नाव','Dealer name'),'','text','maxlength="160" required')+input('v513DealerOpening',t('जुनी देणे बाकी ₹ (आगाऊ असल्यास −)','Opening due ₹ (negative for credit)'),'0','number','step="0.01"')+input('v513DealerOpeningDate',t('बाकीची तारीख','Opening balance date'),dairyDay(),'date','max="'+dairyDay()+'"'),'<button type="button" class="btn primary" id="v513SaveDealer">'+t('जतन','Save')+'</button>');
 $('#v513SaveDealer').onclick=()=>void run(async()=>{const name=value('v513DealerName').trim();if(!name)throw Error(t('नाव भरा','Enter name'));const button=$('#v513SaveDealer');button.disabled=true;try{const d=await post('/api/feed/dealers',{name,opening_balance:value('v513DealerOpening')||'0',opening_date:value('v513DealerOpeningDate')||null});feedQuickUI.dealer=String(d.id);feedQuickUI.accountDealer=String(d.id);if(!feedQuickUI.dealers.some(x=>Number(x.id)===Number(d.id)))feedQuickUI.dealers.push(d);closeModal();if($('#v521PurchaseDealer')||$('#stockQuickDealer')){const el=$('#v521PurchaseDealer')||$('#stockQuickDealer');if(![...el.options].some(o=>o.value===String(d.id)))el.add(new Option(d.name,d.id));el.value=String(d.id);el.dispatchEvent(new Event('change',{bubbles:true}));if(el._v513Focus)el._v513Focus();else el.focus();}else{feedQuickUI.v520AccountOpen=true;await v513BindAccounts();}}finally{button.disabled=false;}});
}
function v513AccountsMarkup(){
 const range=termFor(feedQuickUI.accountsDay||dairyDay());
 return '<div class="v500-date-nav"><button type="button" data-accounts-term="-1">‹</button><b>'+clean(compactTermLabel(range))+'</b><button type="button" data-accounts-term="1" '+(range.end>=dairyDay()?'disabled':'')+'>›</button></div><div id="v513Accounts">'+loading()+'</div>';
}
async function v513BindAccounts(){
 const host=$('#v513Accounts');if(!host)return;const add=$('#v519DealerAddTop');if(add)add.onclick=()=>{if($('#v513DealerPayForm')?.dataset.saving!=='true')v513DealerDialog();};
 const scope=ownerOfflineScope(),term=termFor(feedQuickUI.accountsDay||dairyDay()),range={start:term.start,end:term.end>dairyDay()?dairyDay():term.end};
 $$('[data-accounts-term]').forEach(b=>b.onclick=()=>{if($('#v513DealerPayForm')?.dataset.saving==='true')return;feedQuickUI.v520AccountOpen=false;feedQuickUI.accountsDay=Number(b.dataset.accountsTerm)<0?v500ShiftDay(term.start,-1):v500ShiftDay(term.end,1);void go('feed');});
 const request=Symbol();host._v520AccountLoad=request;
 const current=()=>host.isConnected&&scope===ownerOfflineScope()&&host._v520AccountLoad===request;
 try{const d=await api('/api/feed/accounts?'+qs(range),'GET',null,{fresh:true});if(!current())return;
  const items=d.dealers||[],selection=items.find(x=>String(x.id)===String(feedQuickUI.accountDealer))?.id;
  const card=x=>{const credit=Number(x.balance)<0;
   return '<button type="button" class="v520-dealer-card" data-v520-dealer="'+Number(x.id)+'" aria-expanded="false" aria-controls="v520DealerDetail"><span class="v520-card-header"><span class="v520-card-icon">'+dairyNavIcon('users')+'</span><b>'+clean(x.name)+'</b><span class="v520-chevron" aria-hidden="true">›</span></span><span class="v520-dealer-metrics"><span><small>'+t('एकूण दिले','Total paid')+'</small><strong class="v520-paid">'+money(x.paid)+'</strong></span><span><small>'+(credit?t('आगाऊ','Credit'):t('देणे बाकी','Outstanding'))+'</small><strong class="'+(credit?'v520-paid':'v520-due')+'">'+money(Math.abs(Number(x.balance)))+'</strong></span></span><span class="v520-card-footer"><small>'+t('एकूण खरेदी','Total purchases')+'</small><b>'+money(x.purchases)+'</b></span></button>';};
  host.innerHTML='<div class="v520-account-total"><span>'+t('सर्व व्यापाऱ्यांचे देणे बाकी','All dealers outstanding')+'</span><b>'+money(d.dealer_due||0)+'</b></div><div class="v520-account-layout"><div id="v520DealerCards" class="v520-dealer-cards">'+(items.map(card).join('')||empty(t('व्यापारी नाहीत','No dealers')))+'</div><section id="v520DealerDetail" class="v520-dealer-detail" hidden></section></div>';
  const list=host.querySelector('#v520DealerCards'),out=host.querySelector('#v520DealerDetail'),layout=list.parentElement;
  v520CardKeys(list,'[data-v520-dealer]');
  const open=async(id,focus=true)=>{
   const x=items.find(y=>Number(y.id)===id);if(!x||!current())return;
   // Do not abandon an in-flight payment. Recovery keys/payloads remain unchanged.
   if(out.querySelector('#v513DealerPayForm')?.dataset.saving==='true')return;
   feedQuickUI.accountDealer=String(id);feedQuickUI.v520AccountOpen=true;layout.classList.add('is-open');out.hidden=false;out.innerHTML=loading();
   list.querySelectorAll('[data-v520-dealer]').forEach(b=>b.setAttribute('aria-expanded',String(Number(b.dataset.v520Dealer)===id)));
   const active=()=>current()&&!out.hidden&&feedQuickUI.v520AccountOpen&&String(feedQuickUI.accountDealer)===String(id);
   try{await v513DealerLedger(id,range,out,focus,active);if(active()&&typeof v521EnterOwnerRoute==='function')v521EnterOwnerRoute();}catch(e){if(active()){out.textContent=e.message;const retry=document.createElement('button');retry.type='button';retry.className='btn outline';retry.textContent=t('पुन्हा प्रयत्न करा','Retry');retry.onclick=()=>void open(id);out.appendChild(retry);}}
  };
  list.onclick=e=>{const b=e.target.closest('[data-v520-dealer]');if(b)void open(Number(b.dataset.v520Dealer));};
  if(selection&&feedQuickUI.v520AccountOpen)await open(Number(selection),false);
 }catch(e){if(current())host.textContent=e.message;}
}
async function v513DealerLedger(id,range,host,focus=true,current=()=>true){
 const scope=ownerOfflineScope(),request=Symbol();host._v520LedgerLoad=request;const stillHere=()=>host.isConnected&&scope===ownerOfflineScope()&&current()&&host._v520LedgerLoad===request;
 const data=await api('/api/feed/dealers/'+id+'/ledger?'+qs(range),'GET',null,{fresh:true});if(!stillHere())return;
 const d=data.dealer,rows=[...data.purchases.map(x=>({date:x.date,label:x.product+(x.voided?' · '+t('रद्द','Voided'):''),buy:x.voided?0:x.amount,paid:0})),...data.payments.map(x=>({date:x.date,label:t('पेमेंट','Payment')+' · '+x.method+(!x.purchase_id?' · '+t('खाते','Account'):''),buy:0,paid:x.amount}))].sort((a,b)=>a.date.localeCompare(b.date));
 const groups=new Map();for(const x of data.purchases){const key=x.receipt||'old-'+x.id;if(!groups.has(key))groups.set(key,[]);groups.get(key).push(x);}const receipts='<div class="v514-receipt-history">'+[...groups.values()].map(a=>'<details><summary>'+clean(a[0].date)+' · '+a.length+' '+t('खाद्य','products')+' <b>'+money(a.filter(x=>!x.voided).reduce((n,x)=>n+Number(x.amount),0))+'</b></summary>'+(a[0].receipt?'<button type="button" class="btn outline small" data-v522-receipt="'+clean(a[0].receipt)+'">'+t('खरेदी व पेमेंट पहा','View purchase and payments')+'</button>':'')+a.map(x=>'<div>'+clean(x.product)+' · '+feedQuantity(x.quantity)+' · '+money(x.amount)+(x.voided?' · '+t('रद्द','Voided'):'')+'</div>').join('')+'</details>').join('')+'</div>';
 const summary='<div class="v519-dealer-figures"><div><small>'+t('एकूण दिले','Total paid')+'</small><b>'+money(d.paid)+'</b></div><div><small>'+(Number(d.balance)<0?t('आगाऊ','Credit'):t('देणे बाकी','Outstanding'))+'</small><b class="'+(Number(d.balance)<0?'v520-paid':'v520-due')+'">'+money(Math.abs(Number(d.balance)))+'</b></div></div><div class="v513-account-line"><span>'+t('एकूण खरेदी','Total purchases')+'</span><b>'+money(d.purchases)+'</b></div><p class="small-muted">'+t('जुनी बाकी','Opening balance')+' '+money(d.opening_balance||0)+(d.opening_date?' · '+clean(d.opening_date):'')+'</p>';
 const transactions=receipts+table([t('तारीख','Date'),t('तपशील','Details'),t('खरेदी','Purchase'),t('दिले','Paid')],rows.filter(r=>r.paid).map(r=>'<tr><td>'+clean(r.date)+'</td><td>'+clean(r.label)+'</td><td>'+money(r.buy)+'</td><td>'+money(r.paid)+'</td></tr>').join(''));
 const payment=(state.session?.role==='OWNER'?'<form id="v513DealerPayForm">'+input('v513DealerPaidOn',t('पेमेंट तारीख','Payment date'),dairyDay(),'date','required max="'+dairyDay()+'"')+input('v513DealerAmount',t('रक्कम ₹','Amount ₹'),'','number','required min="0.01" step="0.01" inputmode="decimal"')+select('v513DealerMethod',t('प्रकार','Method'),[['CASH',t('रोख','Cash')],['UPI','UPI'],['BANK',t('बँक','Bank')]],'CASH')+'<button class="btn primary" type="submit">'+t('पेमेंट जतन','Save payment')+'</button></form>':'');
 host.innerHTML='<div class="v520-detail-head"><h3>'+clean(d.name)+'</h3><div class="v520-detail-actions"><button type="button" class="btn outline active" id="v520DealerTransactions" aria-pressed="true">'+dairyNavIcon('receipt')+t('नोंदी','Transactions')+'</button>'+(payment?'<button type="button" class="btn outline" id="v520DealerPayment" aria-pressed="false">'+dairyNavIcon('advance')+t('पेमेंट','Payment')+'</button>':'')+'</div></div>'+summary+'<div id="v520DealerRecords">'+transactions+'</div>'+(payment?'<div id="v520DealerPayPanel" hidden>'+payment+'</div>':'');
 const records=host.querySelector('#v520DealerRecords'),panel=host.querySelector('#v520DealerPayPanel'),transactionsButton=host.querySelector('#v520DealerTransactions'),paymentButton=host.querySelector('#v520DealerPayment');
 function togglePayment(open){if(!stillHere()||!panel)return;records.hidden=open;panel.hidden=!open;transactionsButton.setAttribute('aria-pressed',String(!open));paymentButton.setAttribute('aria-pressed',String(open));transactionsButton.classList.toggle('active',!open);paymentButton.classList.toggle('active',open);if(open&&!window.matchMedia('(max-width:720px)').matches)panel.querySelector('#v513DealerAmount')?.focus({preventScroll:true});}
 host.querySelectorAll('[data-v522-receipt]').forEach(b=>b.onclick=()=>void run(()=>v516OpenReceipt(b.dataset.v522Receipt)));
 transactionsButton.onclick=()=>togglePayment(false);if(paymentButton)paymentButton.onclick=()=>togglePayment(true);
 if(focus){transactionsButton.focus({preventScroll:true});if(window.matchMedia('(max-width:999px)').matches)host.scrollIntoView({block:'nearest',behavior:'instant'});}

 const form=host.querySelector('#v513DealerPayForm');if(form){
  const key='dairyai-v519-dealer-payment:'+scope+':'+id;
  let req=null;
  try{req=JSON.parse(localStorage.getItem(key)||'null');}catch(e){form.querySelector('button[type=submit]').disabled=true;toast(t('पेमेंटची जुनी विनंती वाचता आली नाही','Could not read payment recovery'),true);return;}
  const setLocked=(el,locked)=>{el.disabled=locked;const proxy=el.nextElementSibling;if(proxy?._v513Select===el){proxy.disabled=locked;proxy.textContent=(el.tagName==='SELECT'?el.selectedOptions[0]?.textContent:el.value.split('-').reverse().join('/'))||'—';}};
  const lock=()=>{if(!req)return;for(const [field,name] of [['v513DealerPaidOn','paid_on'],['v513DealerAmount','amount'],['v513DealerMethod','method']]){const el=host.querySelector('#'+field);el.value=req.body[name];setLocked(el,true);}form.querySelector('button[type=submit]').textContent=t('विनंती पुन्हा पाठवा','Retry payment');};
  lock();if(req)togglePayment(true);
  form.onsubmit=e=>{e.preventDefault();void run(async()=>{
   if(!stillHere())throw Error('Account changed');if(form.dataset.saving==='true'||form.querySelector('button[type=submit]').disabled)return;
   const body={paid_on:value('v513DealerPaidOn'),amount:value('v513DealerAmount'),method:value('v513DealerMethod')};
   if(!req){if(!validCalendarDate(body.paid_on)||body.paid_on>dairyDay()||!/^\d+(?:\.\d{1,2})?$/.test(body.amount)||Number(body.amount)<=0)throw Error(t('तारीख व रक्कम तपासा','Check payment date and amount'));
    const previous=localStorage.getItem(key);if(previous){req=JSON.parse(previous);lock();throw Error(t('आधीची पेमेंट विनंती पुन्हा पाठवा','Retry the already saved payment request'));}req={id:milkRequestId(),body};localStorage.setItem(key,JSON.stringify(req));if(localStorage.getItem(key)!==JSON.stringify(req))throw Error(t('पेमेंट विनंती सुरक्षित जतन झाली नाही','Payment recovery could not be saved'));lock();}
   const button=form.querySelector('button[type=submit]');if(button.disabled)return;button.disabled=true;form.dataset.saving='true';
   try{await post('/api/feed/dealers/'+id+'/allocated-payments',{...req.body,request_key:req.id});if(scope===ownerOfflineScope()){localStorage.removeItem(key);req=null;toast(t('पेमेंट जतन झाले','Payment saved'));if(stillHere())await v513BindAccounts();}}
   catch(err){if(v516Definite(err)){localStorage.removeItem(key);req=null;if(stillHere())for(const field of ['v513DealerPaidOn','v513DealerAmount','v513DealerMethod'])setLocked(host.querySelector('#'+field),false);button.textContent=t('पेमेंट जतन','Save payment');}throw err;}
   finally{button.disabled=false;delete form.dataset.saving;}
  });};
  window.DairyAIEntryKeys?.bind(form,{fields:()=>['#v513DealerPaidOn','#v513DealerAmount','#v513DealerMethod'].map($),save:()=>form.requestSubmit()});
 }
}
async function v513CancelPurchase(id){
 if(state.session?.role!=='OWNER')return;
 if(!confirm(t('खरेदी रद्द करायची? साठा कमी होईल. आधी दिलेले पैसे व्यापारी आगाऊ म्हणून राहतील.','Cancel purchase? Stock decreases. Recorded payments remain dealer credit.')))return;
 await post('/api/feed/purchases/'+id+'/void',{reason:'Incorrect purchase entry'});if($('#stockQuickForm')){await refreshProducts();await refreshStockQuick();}else await go('feed');
}

const v528FeedReview={scope:null,rows:[],count:0,total:null,next:null,seq:0,busy:false,fromHome:false};
function v528FeedReviewMarkup(){
 return '<section class="panel v528-feed-review"><div class="v528-review-head"><b>'+t('पशुखाद्य तपासणी','Feed review')+'</b><button type="button" class="btn outline" id="v528ReviewReload" aria-label="'+t('पुन्हा लोड करा','Refresh')+'">↻</button></div><div id="v528ReviewSummary" class="v518-summary"></div><div id="v528ReviewRows" role="region" aria-live="polite">'+loading()+'</div><div id="v528ReviewActions"></div></section>';
}
function v528PaintFeedReview(){
 const host=$('#v528ReviewRows');if(!host)return;
 const r=v528FeedReview;
 $('#v528ReviewSummary').textContent=t('तपासणी बाकी','Pending review')+' '+num(r.count)+' · '+(r.total==null?'—':money(r.total));
 host.innerHTML=r.rows.length?'<div class="v528-review-table">'+r.rows.map(x=>'<div class="v528-review-row"><span>'+(x.editable?'<button type="button" class="v486-delete" '+(x.payment_mode==='BILL'?'data-v486-delete="feed-pending"':'data-action="voidTermFeed"')+' data-id="'+Number(x.item_id)+'" data-record="'+Number(x.item_id)+'" aria-label="'+t('नोंद रद्द','Delete receipt')+'">'+DairyAIRegister486.icon('trash')+'</button>':'')+'</span><div><b>'+clean(x.code+' · '+x.name)+'</b><small>'+clean(x.date.split('-').reverse().join('/'))+' · '+clean(v513PayLabel(x.payment_mode))+'</small><small>'+x.items.map(i=>clean(i.product+' · '+feedQuantity(i.quantity)+' '+feedUnit(i.unit)+' · '+v519FeedMoney(i.price))).join(' / ')+'</small></div><strong>'+v519FeedMoney(x.sale_total)+'</strong><button type="button" class="btn outline v528-review-send" data-v528-approve="'+Number(x.sale_id)+'" aria-label="'+t('तपासा व पाठवा','Approve and send')+'">'+DairyAIRegister486.icon('send')+'</button></div>').join('')+'</div>':'<p class="small-muted">'+t('✓ तपासणी बाकी नाही','No pending feed receipts')+'</p>';
 $('#v528ReviewActions').innerHTML=(r.rows.length?'<button type="button" class="btn primary" id="v528ApproveShown">'+DairyAIRegister486.icon('send')+' '+t('दाखवलेल्या नोंदी तपासा व पाठवा','Approve and send displayed receipts')+' ('+num(r.rows.length)+')</button>':'')+(r.next!=null?'<button type="button" class="btn outline" id="v528ReviewMore">'+t('आणखी नोंदी','More entries')+'</button>':'');
 const send=async ids=>{if(r.busy||v528FeedDeleting)return;const scope=ownerOfflineScope();r.busy=true;const buttons=[...host.querySelectorAll('button'),...$('#v528ReviewActions').querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);try{for(let i=0;i<ids.length;i+=100)await post('/api/v3/register/feed/pending/send',{sale_ids:ids.slice(i,i+100)});if(scope!==ownerOfflineScope())return;r.rows=r.rows.filter(x=>!ids.includes(x.sale_id));r.count=Math.max(0,r.count-ids.length);r.total=null;v528ClearFeedWarning();v528PaintFeedReview();await v528LoadFeedReview().catch(()=>{});}catch(e){if(scope===ownerOfflineScope())alertError(e);}finally{r.busy=false;buttons.forEach(b=>b.disabled=false);}};
 host.querySelectorAll('[data-v528-approve]').forEach(b=>b.onclick=()=>void send([Number(b.dataset.v528Approve)]));
 const all=$('#v528ApproveShown');if(all)all.onclick=()=>void send(r.rows.map(x=>x.sale_id));
 const more=$('#v528ReviewMore');if(more)more.onclick=()=>void v528LoadFeedReview(true);
}
async function v528LoadFeedReview(more=false){
 const host=$('#v528ReviewRows');if(!host)return;
 const scope=ownerOfflineScope(),r=v528FeedReview,seq=++r.seq;
 if(r.scope!==scope){Object.assign(r,{scope,rows:[],count:0,total:null,next:null});more=false;}
 const current=()=>host.isConnected&&scope===ownerOfflineScope()&&seq===r.seq&&state.feedTab==='feedReview';
 $('#v528ReviewReload').onclick=()=>void v528LoadFeedReview();
 try{const data=await api('/api/v3/register/feed/pending?'+qs({limit:80,offset:more?r.next||0:0}),'GET',null,{fresh:true});if(!current())return;Object.assign(r,{rows:more?[...r.rows,...data.rows]:data.rows,count:data.count,total:data.total,next:data.next_offset});v528PaintFeedReview();}
 catch(e){if(current())host.textContent=t('नोंदी उपलब्ध नाहीत. पुन्हा लोड करा.','Records unavailable. Refresh to retry.');}
}


let feedPageSeq=0;
async function feedPage(){const direction=arguments[0];feedQuickScope();const seq=++feedPageSeq,scope=ownerOfflineScope(),tab=state.feedTab,mode=state.feedMode;const current=()=>seq===feedPageSeq&&scope===ownerOfflineScope()&&state.page==='feed'&&tab===state.feedTab&&mode===state.feedMode;
 const view=$('#view');const before=view.firstElementChild;
 const wait=setTimeout(()=>{if(current()&&view.firstElementChild===before){view.innerHTML=v509FeedHeader(tab)+'<section class="panel" data-v523-feed-wait role="status">'+loading()+'</section>';view.setAttribute('data-owner-page','feed');view.inert=false;}},350);
 const motion=()=>{clearTimeout(wait);if(current()){view.setAttribute('data-owner-page','feed');view.inert=false;view.dataset.v523FeedTab=tab;if(typeof v521EnterOwnerRoute==='function')v521EnterOwnerRoute(direction);}};
 if(tab==='landing'){$('#view').innerHTML=v509FeedHome();motion();return;}
 if(tab==='feedReview'){$('#view').innerHTML=v528FeedReviewMarkup();motion();await v528LoadFeedReview();return;}
 if(tab==='saleHub'){$('#view').innerHTML='<div class="v517-feed-heading"><b>'+t('पशुखाद्य विक्री','Feed sales')+'</b></div><div class="v524-hub v524-two v528-feed-sale-hub">'+[['saleDay','register-pen',t('विक्री नोंदी','Sale entries'),t('नवीन विक्री नोंद','Record sale')],['history','archive',t('विक्री इतिहास','Sales history'),t('टर्म व शेतकरी','Term and farmer')],...(state.session?.role==='OWNER'?[['feedReview','check',t('तपासणी','Checking'),t('संदेश बाकी','Messages pending')+' <strong id="v528FeedHubCount">—</strong>'],['sellingRates','pencil',t('विक्री दर','Selling rates'),t('खाद्याचे दर बदला','Set selling rates')]]:[])].map(([id,icon,label,sub])=>'<button type="button" class="v524-tile" data-action="feedTab" data-value="'+id+'"><span>'+dairyNavIcon(icon)+'</span><b>'+label+'</b><small>'+sub+'</small></button>').join('')+'</div>';motion();v520CardKeys($('.v524-hub'),'.v524-tile');if($('#v528FeedHubCount'))void api('/api/v3/register/today-counts','GET',null,{fresh:true}).then(d=>{if(current()&&$('#v528FeedHubCount'))$('#v528FeedHubCount').textContent=num(d.feed_pending??0);}).catch(()=>{});return;}
 if(tab==='purchaseSetup'){feedQuickUI.dealers=await v523FeedRead('/api/feed/dealers');if(!current())return;$('#view').innerHTML=v509FeedHeader(tab)+v521PurchaseSetupMarkup();motion();v521BindPurchaseSetup();return;}
 if(tab==='purchaseHub'){$('#view').innerHTML=v520PurchaseHub();motion();if(feedQuickUI.v520RouteFocus){feedQuickUI.v520RouteFocus=false;$('.v520-hero-action')?.focus({preventScroll:true});}await v520BindPurchaseHub(current);return;}
 if(tab==='purchaseHistory'||tab==='accounts'){$('#view').innerHTML=v509FeedHeader(tab)+'<section class="panel v509-feed-workspace feed-sales-register">'+(tab==='purchaseHistory'?v509PurchaseHistory():v513AccountsMarkup())+'</section>';motion();const focus=feedQuickUI.v520RouteFocus;feedQuickUI.v520RouteFocus=false;if(tab==='accounts'){await v513BindAccounts();if(focus&&current())$('[data-v520-dealer]')?.focus({preventScroll:true});}else{if(focus)$('[data-v519-purchase-mode].active')?.focus({preventScroll:true});await v509BindPurchaseHistory();}return;}
 if(['saleDates','purchaseDates','purchaseDay'].includes(tab)){const kind=tab==='saleDates'?'sale':'purchase';$('#view').innerHTML=v509FeedHeader(tab)+'<section class="panel v509-feed-workspace v517-workspace">'+(tab==='purchaseDay'?v517PurchaseDayMarkup():v517CalendarMarkup(kind))+'</section>';motion();if(tab==='purchaseDay')await v517BindPurchaseDay();else await v517BindCalendar(kind);return;}
 let productsAvailable=true;const refreshCatalog=fresh=>{if(!current()||!Array.isArray(fresh))return;state.products=fresh;for(const el of view.querySelectorAll('#stockQuickProduct,#feedQuickProduct'))el._v518UpdateProducts?.(fresh);};const cached=await v523FeedRead('/api/feed/products',refreshCatalog).then(value=>({value})).catch(e=>{if(e.status===401||e.status===403)throw e;return null;});if(!current())return;state.products=cached?.value||[];productsAvailable=!!cached;
 let section='';
 if(tab==='purchase'){feedQuickUI.dealers=await v523FeedRead('/api/feed/dealers');if(!current())return;if(v516Groups(v516Purchase().rows).length>1&&v516Purchase().stage==='entry')v516PatchPurchase({stage:'review'});section=stockQuickMarkup();}
 else if(tab==='stock'){const d=await v523FeedRead('/api/feed/dashboard').catch(e=>{if(e.status===401||e.status===403)throw e;return null});if(!current())return;section=d?feedStockMarkup(d):t('साठा उपलब्ध नाही','Stock unavailable');}
 else if(tab==='sellingRates'){if(state.session?.role!=='OWNER')throw Error('Owner permission required');section=v531RatesMarkup();}
 else if(tab==='stockDetail')section=v509StockDetail(feedQuickUI.stockDetailId);
 else if(tab==='sales'||tab==='history'||tab==='saleDay'){
  const [customers,centres]=await Promise.all([ownerDisplayRead('/api/customers',OWNER_MASTER_TTL),ownerDisplayRead('/api/v3/centers',OWNER_MASTER_TTL)]);if(!current())return;state.customers=customers.value||[];state.centers=centres.value.centers||[];
  section=tab==='sales'?feedQuickMarkup():tab==='saleDay'?v517SaleDayMarkup():v500FeedHistory();
 }
 if(!current())return;
 $('#view').innerHTML=v509FeedHeader(tab)+(!productsAvailable?'<p class="notice">पशुखाद्य यादी उपलब्ध नाही. इंटरनेट जोडून यादी मिळवा.</p>':'')+`<section class="panel v509-feed-workspace ${tab==='stock'?'feed-stock-register':'feed-sales-register'}">${section}</section>`;motion();
 if(tab==='sellingRates')v531BindRates();else if(tab==='sales')bindFeedQuick();else if(tab==='saleDay'){state.feedMode='date';state.feedDay=feedQuickUI.saleDay||dairyDay();state.feedSort='desc';state.feedShowVoided=false;await v517BindSaleDay();}else if(tab==='history'){if(!v500BindFeedHistory()){bindFeedLedger();await feedLedgerLoad().catch(e=>{if(e.status===401||e.status===403)throw e;if(current()&&$('#feedLedgerCount'))$('#feedLedgerCount').textContent=t('जुन्या विक्री उपलब्ध नाहीत','Historical sales unavailable');});}}
 else if(tab==='purchase'){bindStockQuick();if(feedQuickUI.v521FocusProduct){feedQuickUI.v521FocusProduct=false;const el=$('#stockQuickProduct');if(el?._v513Focus)el._v513Focus();else el?.focus({preventScroll:true});}}else if(tab==='stock'){v520CardKeys($('.v521-stock-grid'),'.v521-stock-card');}else if(tab==='stockDetail')await v509LoadMovements(feedQuickUI.stockDetailId);
}
// Product catalog stores only the identity. Prices belong to incoming-stock entries.
function newProductDialog(){showModal(t('नवीन पशुखाद्य','New feed product'),`<div class="formgrid">${input('fpName',t('पशुखाद्याचे नाव','Feed name'),'','','required maxlength="160"')}${select('fpUnit',t('एकक','Unit'),[['BAG',t('गोणी','Bag')],['KG',t('किलो','Kg')],['TON',t('टन','Ton')],['LITRE',t('लिटर','Litre')]])}</div>`,btn(t('पुढे · साठा आवक','Next · Stock arrival'),'saveProduct','primary'))}
async function saveProduct(){feedQuickScope();const name=value('fpName').trim();if(!name)throw Error(t('पशुखाद्याचे नाव भरा','Enter a feed name'));
 const created=await post('/api/feed/products',{product_name:name,unit:value('fpUnit')});
 closeModal();state.feedTab='purchase';feedQuickUI.stockProduct=String(created.id);v516PatchPurchase({stage:'entry',input:{...v516Purchase().input,product_id:created.id,purchase_rate:'',selling_price:''}});await go('feed');$('#stockQuickQty')?.focus();toast(t('प्रकार जोडला · साठा व दर भरा','Product added · now enter stock and prices'));}
function stockRow(productId=''){return `<div class="bulk-row formgrid" style="border-bottom:1px solid var(--line);padding:12px 0">${select('',t('पशुखाद्य','Feed'),productOptions(),productId).replace('<select id=""','<select class="stock-product"')}${input('',t('प्रमाण','Quantity'),'','number','min="0.001" step="0.001" required').replace('id=""','class="stock-quantity"')}${input('',t('खरेदी दर','Purchase rate'),'','number','min="0" step="0.01" required').replace('id=""','class="stock-buy"')}${input('',t('विक्री दर','Selling rate'),'','number','min="0" step="0.01" required').replace('id=""','class="stock-sell"')}<button class="btn danger" type="button" data-action="removeStockRow">× ${t('काढा','Remove')}</button></div>`}
function bulkStockDialog(productId=''){if(!v509FeedDiscard())return;feedQuickScope();state.feedTab=v517HasPurchaseDraft(v516Purchase())?'purchase':'purchaseSetup';if(productId){feedQuickUI.stockProduct=String(productId);v516PatchPurchase({input:{...v516Purchase().input,product_id:productId,purchase_rate:undefined,selling_price:undefined}});}return go('feed');}
function prefillStockRates(row){if(!row)return;const p=state.products.find(p=>Number(p.id)===Number(row.querySelector('.stock-product')?.value));
 // A new product has zero prices; never present 0 as if it were the agreed price.
 const buy=row.querySelector('.stock-buy'),sell=row.querySelector('.stock-sell');
 if(buy)buy.value=p&&Number(p.purchase_price)>0?String(Number(p.purchase_price)):'';
 if(sell)sell.value=p&&Number(p.selling_price)>0?String(p.selling_price):'';}

async function saveBulkStock(){const rows=$$('.bulk-row').map(row=>({product_id:Number(row.querySelector('.stock-product').value),quantity:row.querySelector('.stock-quantity').value,purchase_rate:row.querySelector('.stock-buy').value,
 selling_price:row.querySelector('.stock-sell').value===''?null:row.querySelector('.stock-sell').value}));
 if(rows.some(r=>!r.product_id||!r.quantity||Number(r.quantity)<=0||r.purchase_rate===''||Number(r.purchase_rate)<0||r.selling_price===''||Number(r.selling_price)<0))throw Error(t('प्रत्येक ओळीत पशुखाद्य, प्रमाण, खरेदी दर आणि विक्री दर भरा','Fill product, quantity, purchase rate and selling rate on every row'));
 await post('/api/v2/feed/stock/bulk',{purchase_date:value('stockDate'),idempotency_key:milkRequestId(),items:rows});closeModal();await go('feed')}
function manualSaleDialog(preserved={}){showModal(t('नवीन विक्री','New sale'),`<div class="formgrid compact-sale-form">
 <label class="field sale-picker-wide"><span>${t('रोल / नाव / केंद्र शोधा','Find roll, name or centre')}</span><input id="saleFarmerSearch" placeholder="${t('उदा. 12 किंवा शेतकऱ्याचे नाव','e.g. 12 or farmer name')}" autocomplete="off"></label>
 <input type="hidden" id="saleCustomer"><div id="saleMatches" class="sale-picker-wide sale-matches" hidden></div>
 <div id="saleChosenFarmer" class="notice sale-picker-wide" hidden></div>
 ${input('saleDate',t('तारीख','Date'),preserved.date||(state.feedMode==='date'?state.feedDay:dairyDay()),'date')}${select('saleProduct',t('पशुखाद्य','Feed'),productOptions(),preserved.product||'')}${input('saleQty',t('प्रमाण','Quantity'),'','number','min="0.001" step="0.001" inputmode="decimal"')}<div class="sale-price-summary"><small id="saleUnitPrice"></small><strong id="saleTotal" role="status">—</strong></div></div>`,
 `${btn(t('विक्री जतन करा','Save sale'),'saveSale','outline')}${btn(t('जतन व पुढील शेतकरी','Save & next farmer'),'saveSaleNext','primary')}`);
 DairyAIRegister486.productChoices($('#saleProduct'),state.products,t,{quantity:$('#saleQty')});
 bindSaleFarmerPicker('sale','saleProduct',c=>{if(c)$('#saleChosenFarmer').textContent=c.center_name||centerLabel(c.center_id);});
 const update=()=>{const p=state.products.find(p=>p.id===Number(value('saleProduct'))),q=Number(value('saleQty'));
 $('#saleUnitPrice').textContent=p?`${money(p.selling_price)} / ${p.unit||''}`:'';
 $('#saleTotal').textContent=p&&q>0?money(q*Number(p.selling_price)):'—';};
 $('#saleProduct').onchange=()=>{update();$('#saleQty').focus();};$('#saleQty').oninput=update;update();$('#saleFarmerSearch')?.focus();}
function bindSaleFarmerPicker(prefix='sale',next='saleProduct',onChoose=()=>{}){
 const search=$('#'+prefix+'FarmerSearch'),id=$('#'+prefix+'Customer'),list=$('#'+prefix+'Matches'),chosen=$('#'+prefix+'ChosenFarmer');
 let matches=[],active=0;
 const label=c=>`${c.code} · ${c.name} · ${c.center_name||centerLabel(c.center_id)}`;
 const choose=c=>{if(!c)return;id.value=c.id;search.value=label(c);chosen.textContent=label(c);chosen.hidden=false;list.hidden=true;onChoose(c);$('#'+next)?.focus();};
 const paint=()=>{list.innerHTML=matches.map((c,i)=>`<button type="button" class="sale-match ${i===active?'active':''}" data-match="${i}">${clean(label(c))}</button>`).join('')||`<p>${t('शेतकरी सापडला नाही','No matching farmer')}</p>`;};
 search.oninput=()=>{if(id.value&&state.customers.some(c=>String(c.id)===id.value&&label(c)===search.value))return;id.value='';chosen.hidden=true;onChoose(null);const q=search.value.trim().toLowerCase();matches=q?state.customers.filter(c=>label(c).toLowerCase().includes(q)).slice(0,40):[];active=0;list.hidden=!q;paint();};
 list.onclick=e=>{const b=e.target.closest('[data-match]');if(b)choose(matches[Number(b.dataset.match)]);};
 search.onkeydown=e=>{if(list.hidden)return;if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();active=Math.max(0,Math.min(matches.length-1,active+(e.key==='ArrowDown'?1:-1)));paint();list.querySelector('.active')?.scrollIntoView({block:'nearest'});}else if(e.key==='Enter'){e.preventDefault();choose(matches[active]);}else if(e.key==='Escape'){e.preventDefault();list.hidden=true;}};
}
async function saveSale(next=false){if(feedQuickUI.busy)return;const product=state.products.find(p=>p.id===Number(value('saleProduct')));if(!product)throw Error(t('पशुखाद्य निवडा','Select product'));
 const farmer=state.customers.find(c=>c.id===Number(value('saleCustomer')));if(!farmer)throw Error(t('शेतकरी निवडा','Select farmer'));
 const keep={product:product.id,date:value('saleDate')};
 if(!(Number(value('saleQty'))>0))throw Error(t('प्रमाण भरा','Enter a quantity'));
 const form=$('#saleQty'),scope=ownerOfflineScope(),payload={customer_id:farmer.id,sale_date:keep.date,items:[{product_id:product.id,quantity:value('saleQty'),expected_selling_price:String(product.selling_price)}]},sig=JSON.stringify(payload);
 if(form.dataset.saleSignature!==sig||!form.dataset.saleRequest){form.dataset.saleSignature=sig;form.dataset.saleRequest=milkRequestId();}
 feedQuickUI.busy=true;let saved;
 try{saved=await ownerDurablePost('/api/feed/sales',{...payload,idempotency_key:form.dataset.saleRequest});}finally{feedQuickUI.busy=false;}
 if(scope!==ownerOfflineScope()||!form.isConnected)return;
 closeModal();state.feedTab='sales';if(saved.error)toast(saved.error,true);
 if(state.feedMode==='date')state.feedDay=keep.date;
 if(next){if($('#feedLedgerRows')){if($('#feedListDay')){$('#feedListDay').value=state.feedDay;$('#feedNextTerm').disabled=state.feedDay>=dairyDay();}void feedLedgerLoad().catch(()=>{});}manualSaleDialog(keep);return;}await go('feed')}
function bulkSaleDialog(){showModal(t('अनेक शेतकऱ्यांची पशुखाद्य विक्री','Bulk feed sales'),`
 <div class="formgrid"><label class="field"><span>${t('विक्रीची तारीख','Sale date')}</span><input id="bulkSaleDate" type="date" value="${today()}"></label>
 <label class="field"><span>${t('रोल / नाव / केंद्र लिहा आणि Enter दाबा','Type roll / name / centre and press Enter')}</span><input id="bulkSaleSearch" autocomplete="off" placeholder="12 / ${t('नाव','Name')}"></label></div>
 <div id="bulkSaleMatches" class="bulk-feed-matches" role="listbox"></div>
 <p class="small-muted">${t('एकाच रोलचे वेगवेगळ्या केंद्रातील शेतकरी वेगळे दिसतील. २५० विक्री एकाचवेळी जतन होऊ शकतात.','Duplicate rolls are distinguished by centre. Up to 250 sales can be saved together.')}</p>
 <div id="bulkSaleLines" class="bulk-feed-lines"></div><p id="bulkSaleCount" class="small-muted">0 ${t('नोंदी','entries')}</p>`,
 btn('✓ '+t('सर्व विक्री एकत्र जतन करा','Save all sales'),'saveBulkSale','primary'));
 const search=$('#bulkSaleSearch'),matches=$('#bulkSaleMatches');const update=()=>{const q=search.value.trim().toLowerCase();
  const filtered=state.customers.filter(c=>`${c.code} ${c.name} ${centerLabel(c.center_id)}`.toLowerCase().includes(q)).slice(0,12);
  matches.innerHTML=filtered.map(c=>`<button type="button" data-id="${c.id}" class="bulk-feed-match">${clean(c.code)} · ${clean(c.name)} <small>${clean(centerLabel(c.center_id))}</small></button>`).join('');
  matches.querySelectorAll('[data-id]').forEach(b=>b.onclick=()=>bulkSaleAddFarmer(Number(b.dataset.id)));};
 search.oninput=update;search.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();const first=matches.querySelector('[data-id]');if(first)first.click();}};update();search.focus();}
function bulkSaleAddFarmer(id){const c=state.customers.find(x=>x.id===id),host=$('#bulkSaleLines');if(!c||!host)return;
 if(host.children.length>=250)throw Error(t('एका वेळी जास्तीत जास्त २५० विक्री','Maximum 250 sales per batch'));
 const last=host.lastElementChild?.querySelector('.bulk-feed-product')?.value||state.products[0]?.id;
 host.insertAdjacentHTML('beforeend',`<div class="bulk-feed-line" data-customer="${c.id}" data-request-id="${crypto.randomUUID()}"><div><b>${clean(c.code)} · ${clean(c.name)}</b><small>${clean(centerLabel(c.center_id))}</small></div>
 <select class="bulk-feed-product" aria-label="${t('पशुखाद्य','Feed')}">${state.products.map(p=>`<option value="${p.id}" ${Number(last)===p.id?'selected':''}>${clean(p.product_name)} · ${clean(p.unit)}</option>`).join('')}</select>
 <input class="bulk-feed-quantity" aria-label="${t('प्रमाण','Quantity')}" type="number" min="0.001" step="0.001" inputmode="decimal">
 <button type="button" class="btn outline small" aria-label="Remove">×</button></div>`);
 const newLine=host.lastElementChild;newLine.querySelector('button').onclick=()=>{newLine.remove();$('#bulkSaleCount').textContent=`${host.children.length} ${t('नोंदी','entries')}`;};
 $('#bulkSaleCount').textContent=`${host.children.length} ${t('नोंदी','entries')}`;$('#bulkSaleSearch').value='';
 DairyAIRegister486.productChoices(newLine.querySelector('.bulk-feed-product'),state.products,t,{quantity:newLine.querySelector('.bulk-feed-quantity')});newLine.querySelector('.bulk-feed-quantity').focus();newLine.querySelector('.bulk-feed-quantity').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();$('#bulkSaleSearch').focus();}};}
async function saveBulkSale(){const lines=$$('#bulkSaleLines .bulk-feed-line');if(!lines.length)throw Error(t('किमान एक शेतकरी जोडा','Add at least one farmer'));
 const day=value('bulkSaleDate');if(!/^\d{4}-\d{2}-\d{2}$/.test(day))throw Error(t('विक्री तारीख भरा','Enter sale date'));
 const sales=lines.map(r=>({customer_id:Number(r.dataset.customer),sale_date:day,idempotency_key:r.dataset.requestId,
  items:[{product_id:Number(r.querySelector('.bulk-feed-product').value),quantity:r.querySelector('.bulk-feed-quantity').value,expected_selling_price:String(state.products.find(p=>Number(p.id)===Number(r.querySelector('.bulk-feed-product').value))?.selling_price??0)}]}));
 if(sales.some(r=>!r.items[0].product_id||!(Number(r.items[0].quantity)>0)||!(Number(r.items[0].expected_selling_price)>0)))throw Error(t('प्रत्येक विक्रीचे पशुखाद्य आणि प्रमाण भरा','Select product and quantity for every sale'));
 const out=await ownerDurablePost('/api/feed/sales/bulk',{sales});closeModal();if(out.error)toast(out.error,true);state.feedTab='sales';await go('feed');}
function rateMatrix(chart){const entries=chart?.entries||[];
 if(chart?.chart_type==='FIXED_RATE')return `<div class="notice">${t('निश्चित दर','Fixed rate')} · ${money(chart.fixed_rate)}</div>`;
 const fats=[...new Set(entries.map(e=>String(e.fat_value)).filter(x=>x!=='null'))].sort((a,b)=>Number(a)-Number(b));
 const snfs=chart?.chart_type==='FAT_ONLY'?[]:[...new Set(entries.map(e=>String(e.snf_value)).filter(x=>x!=='null'))].sort((a,b)=>Number(a)-Number(b));
 const cols=snfs.length?snfs:['—'];
 return `<div class="matrixwrap"><table class="matrix"><thead><tr><th>FAT / SNF</th>${cols.map(x=>`<th>${clean(x)}</th>`).join('')}</tr></thead><tbody>
 ${fats.map(f=>`<tr><th>${clean(f)}</th>${cols.map(s=>{const v=entries.find(e=>String(e.fat_value)===f&&(s==='—'||String(e.snf_value)===s));return `<td>${v?money(v.rate):'—'}</td>`}).join('')}</tr>`).join('')}</tbody></table></div>`;
}
// V3.35 Rate Chart Studio: local edits are drafts; active chart rows are immutable.
const rateStudio={model:null,base:null,sourceId:null,charts:[],selected:null,loading:false,dirty:false,legacy:null,mobileMatrixOpen:true,zoom:100,ruleDraft:null,rulesOpen:false};
const studioKey=(fat,snf)=>`${chartCoordinate(fat)}|${chartCoordinate(snf)}`;
// Keep these limits aligned with MilkEntryCalculationIn (FAT <= 15, SNF <= 20).
const STUDIO_AXIS_MAX={fat:15,snf:20};
const studioAxisKey=(raw,max,label)=>{
 const val=String(raw??'').trim();
 if(!/^\d+(?:\.\d{1,4})?$/.test(val)||Number(val)<=0||Number(val)>max)
  throw Error(`${label}: ${val||'—'} · ${t('योग्य मूल्य भरा (४ दशांशापर्यंत)','Enter a valid value (up to 4 decimals)')}`);
 return chartCoordinate(val);
};
const studioRateValid=val=>/^\d{1,8}(?:\.\d{1,4})?$/.test(String(val).trim())&&Number(val)>=0;
const studioClone=m=>({fats:[...m.fats],snfs:[...m.snfs],rates:{...m.rates},name:m.name,milk_type:m.milk_type,purpose:m.purpose||'PURCHASE',
 effective_from:m.effective_from,match_policy:m.match_policy,sample:!!m.sample});
function studioNextDay(iso){const d=new Date(iso+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+1);return d.toISOString().slice(0,10)}
const defaultRateAxes=()=>({fats:Array.from({length:31},(_,i)=>chartCoordinate((20+i)/10)),snfs:Array.from({length:21},(_,i)=>chartCoordinate((70+i)/10))});
function studioEmpty(type){const axes=defaultRateAxes(),rates={};
 for(const f of axes.fats)for(const s of axes.snfs)rates[studioKey(f,s)]=(40+(Number(f)-3.5)*5+(Number(s)-8.5)*3).toFixed(2);
 return {name:t('नमुना दरपत्रक','Sample rate chart'),milk_type:type,purpose:state.ratePurpose,effective_from:today(),match_policy:'EXACT_MATCH',...axes,rates,sample:true};}
function studioFromChart(chart){
 const rates={},fats=new Set(),snfs=new Set();
 for(const e of chart.entries||[]){
  if(e.fat_value===null||e.snf_value===null)continue;
  const f=chartCoordinate(e.fat_value),s=chartCoordinate(e.snf_value);fats.add(f);snfs.add(s);
  rates[studioKey(f,s)]=String(Number(e.rate));
 }
 return {name:chart.name,milk_type:chart.milk_type,purpose:chart.purpose||'PURCHASE',effective_from:chart.effective_from,match_policy:chart.match_policy,
  fats:[...fats].sort((a,b)=>Number(a)-Number(b)),snfs:[...snfs].sort((a,b)=>Number(a)-Number(b)),rates};
}
function studioChooseVersion(chart){
 if(rateStudio.dirty&&!confirm(t('जतन न केलेले दर बदल आहेत. ते टाकून द्यायचे?','Discard unsaved rate edits?')))return false;
 rateStudio.sourceId=chart?.status==='DRAFT'?chart.id:null;
 rateStudio.legacy=chart?.chart_type!=='FAT_SNF_MATRIX'?chart:null;
 if(chart?.chart_type==='FAT_SNF_MATRIX'){
  const m=studioFromChart(chart);
  if(chart.status==='ACTIVE'){
   // Edit the current chart as a NEW immutable snapshot effective today.
   // The server retires same-day old versions without rewriting priced milk.
   m.effective_from=dairyDay();
  }
  rateStudio.model=m;
 }else rateStudio.model=studioEmpty(state.rateMilk);
 rateStudio.base=studioClone(rateStudio.model);rateStudio.selected=null;rateStudio.dirty=false;
 return true;
}
function studioRefreshDirty(){
 const m=rateStudio.model;if(!m)return;
 rateStudio.dirty=JSON.stringify(m)!==JSON.stringify(rateStudio.base);
 const count=m.fats.length*m.snfs.length;
 const missing=m.fats.flatMap(f=>m.snfs.filter(s=>!studioRateValid(m.rates[studioKey(f,s)]))).length;
 const banner=$('#studioCounts');if(banner)banner.textContent=missing?`${missing} ${t('चुकीचे / रिकामे','invalid / missing')}`:rateStudio.dirty?t('बदल बाकी','Unsaved changes'):'';
 const button=$('#studioSave');if(button)button.disabled=state.session?.role!=='OWNER'||rateStudio.loading||!count||missing>0||!m.name.trim()||!m.effective_from||(m.sample&&!$('#studioSampleReviewed')?.checked);
 const warning=$('#studioWarning');if(warning){warning.hidden=!missing;warning.textContent=`${missing} ${t('दर भरणे किंवा दुरुस्त करणे आवश्यक आहे','rates need values or corrections before saving')}`}
}
function studioNextAxis(kind){
 const values=kind==='fat'?rateStudio.model.fats:rateStudio.model.snfs;
 const max=STUDIO_AXIS_MAX[kind],fallback=kind==='fat'?2:7;
 if(!values.length)return chartCoordinate(fallback);
 const largest=Math.max(...values.map(Number));
 if(largest>=max)return '';
 // Whole ten-thousandths avoid the 3.80000001 / 8.79999999 artifacts.
 return chartCoordinate(Math.min(max,(Math.round(largest*10000)+1000)/10000));
}
function studioGridHtml(){
 const m=rateStudio.model;
 if(!m)return '';
 const nextFat=studioNextAxis('fat'),nextSnf=studioNextAxis('snf');
 const rowHtml=m.snfs.map((s,i)=>`<tr><th class="studio-axis" data-axis-snf="${clean(s)}" scope="row">${Number(s).toFixed(Math.max(1,(s.split('.')[1]||'').length))}</th>${m.fats.map((f,j)=>{
  const k=studioKey(f,s),val=m.rates[k]??'',bad=!studioRateValid(val),active=rateStudio.selected===k;
  const shade=bad?'':Number(val)<35?'low':Number(val)<40?'middle':Number(val)<45?'high':'highest';
  return `<td class="studio-cell ${shade} ${bad?'studio-unfilled':''} ${active?'studio-active':''}" data-cell-key="${clean(k)}"><input data-studio-rate data-row="${i}" data-col="${j}" data-fat="${clean(f)}" data-snf="${clean(s)}" inputmode="decimal" autocomplete="off" aria-label="FAT ${clean(f)} SNF ${clean(s)} ${t('दर रुपये','rate rupees')}" value="${clean(val)}" /></td>`;
 }).join('')}<td class="studio-axis-extension" aria-hidden="true"></td></tr>`).join('');
 return `<div class="studio-scroll" id="studioScroll" data-zoom="${rateStudio.zoom}" tabindex="0" aria-label="FAT SNF rate table">
 <table class="studio-grid"><thead><tr><th class="studio-axis studio-corner" scope="col">SNF ↓ / FAT →</th>${m.fats.map(f=>`<th scope="col" data-axis-fat="${clean(f)}">${Number(f).toFixed(Math.max(1,(f.split('.')[1]||'').length))}</th>`).join('')}
 <th scope="col" class="studio-axis-add-head"><span>FAT ${t('नवा स्तंभ','new column')} · ≤${STUDIO_AXIS_MAX.fat}</span><div class="studio-axis-inline">
 <input id="studioNewFat" data-studio-axis-input="fat" type="text" inputmode="decimal" maxlength="8" value="${clean(nextFat)}" placeholder="≤${STUDIO_AXIS_MAX.fat}" aria-label="${t('नवीन FAT मूल्य','New FAT value')}" />
 <button type="button" data-action="studioAddFat" aria-label="${t('FAT स्तंभ जोडा','Add FAT column')}" title="${t('FAT स्तंभ जोडा','Add FAT column')}">＋</button></div></th></tr></thead><tbody>${rowHtml}
 <tr class="studio-axis-add-row"><th scope="row" class="studio-axis studio-axis-add-head"><span>SNF ${t('नवी ओळ','new row')} · ≤${STUDIO_AXIS_MAX.snf}</span><div class="studio-axis-inline">
 <input id="studioNewSnf" data-studio-axis-input="snf" type="text" inputmode="decimal" maxlength="8" value="${clean(nextSnf)}" placeholder="≤${STUDIO_AXIS_MAX.snf}" aria-label="${t('नवीन SNF मूल्य','New SNF value')}" />
 <button type="button" data-action="studioAddSnf" aria-label="${t('SNF ओळ जोडा','Add SNF row')}" title="${t('SNF ओळ जोडा','Add SNF row')}">＋</button></div></th>
 <td colspan="${m.fats.length+1}" class="studio-axis-add-note">${t('नवीन FAT स्तंभ किंवा SNF ओळ तक्त्यातच जोडा. नवीन दर रिकामे राहतील.','Add a FAT column or SNF row right here. New rates stay empty.')}</td></tr>
 </tbody></table></div>`;
}
function studioVersions(){
 const charts=rateStudio.charts||[];
 return `<select id="studioVersion" aria-label="${t('दरपत्रक आवृत्ती निवडा','Choose chart version')}">
 <option value="new" ${!rateStudio.sourceId?'selected':''}>${t('नवीन मसुदा (सक्रिय दरपत्रकाची प्रत)','New draft (copy active chart)')}</option>
 ${charts.map(c=>`<option value="${c.id}" ${c.id===rateStudio.sourceId?'selected':''}>v${c.version} · ${clean(c.status)} · ${clean(c.name)}</option>`).join('')}</select>`;
}
// Phone rate editor is a second presentation of the same draft model. The
// actual grid inputs remain mounted, so resize/rotation never loses an edit.
function studioMobileRateHtml(m){
 const [fat,snf]=(rateStudio.selected||'').split('|');
 const f=m.fats.includes(fat)?fat:m.fats[0],v=m.snfs.includes(snf)?snf:m.snfs[0];
 const options=(values,selected)=>values.map(x=>`<option value="${clean(x)}" ${x===selected?'selected':''}>${Number(x).toFixed(Math.max(1,(x.split('.')[1]||'').length))}</option>`).join('');
 return `<div class="owner-rate-quick v450-quick-rate"><h3>${t('एक दर शोधा व बदला','Find and edit a rate')}</h3>
 <div class="owner-rate-fields"><label>FAT<select id="ownerRateFat" aria-label="FAT">${options(m.fats,f)}</select></label>
 <label>SNF<select id="ownerRateSnf" aria-label="SNF">${options(m.snfs,v)}</select></label>
 <label>${t('दर ₹/लिटर','Rate ₹/litre')}<input id="ownerRateValue" inputmode="decimal" autocomplete="off" value="${clean(f&&v?m.rates[studioKey(f,v)]??'':'')}" ${f&&v?'':'disabled'}></label></div>

 </div>`;
}
function studioMobileRateSync(){
 const f=$('#ownerRateFat'),s=$('#ownerRateSnf'),v=$('#ownerRateValue'),m=rateStudio.model;
 if(!f||!s||!v||!m)return;
 const [fat,snf]=(rateStudio.selected||'').split('|');
 if(m.fats.includes(fat)&&m.snfs.includes(snf)){f.value=fat;s.value=snf;}
 const rate=f.value&&s.value?m.rates[studioKey(f.value,s.value)]??'':'';
 if(v.value!==rate)v.value=rate;
}
function studioMobileRateCell(){
 const f=value('ownerRateFat'),s=value('ownerRateSnf');
 return $$('[data-studio-rate]').find(el=>el.dataset.fat===f&&el.dataset.snf===s);
}
function studioRender(){
 const m=rateStudio.model;if(!m)return;
 const userIsOwner=state.session?.role==='OWNER';
 const active=rateStudio.charts.find(c=>c.status==='ACTIVE');
 if(!rateStudio.selected){const f=chartCoordinate(state.rateMilk==='cow'?3.5:6),snf=chartCoordinate(state.rateMilk==='cow'?8.5:9);if(m.fats.includes(f)&&m.snfs.includes(snf))rateStudio.selected=studioKey(f,snf);}
 const legacy=rateStudio.legacy;
 $('#view').innerHTML=`
 ${milkTabs('rates')}<div class="studio-page">
 <nav class="tabs studio-purpose" aria-label="${t('दर प्रकार','Rate purpose')}">${[['PURCHASE',t('खरेदी दर','Purchase rates')],['SALE',t('विक्री दर','Selling rates')]].map(([v,l])=>`<button type="button" class="tab ${state.ratePurpose===v?'active':''}" aria-pressed="${state.ratePurpose===v}" data-action="studioPurpose" data-value="${v}">${l}</button>`).join('')}</nav>
 <div class="studio-topline v450-studio-context"><label>${t('दूध प्रकार','Milk type')}<select id="studioMilkType">${[['cow',t('गाय','Cow')],['buffalo',t('म्हैस','Buffalo')]].map(([v,l])=>`<option value="${v}" ${state.rateMilk===v?'selected':''}>${l}</option>`).join('')}</select></label><div class="v450-chart-state"><span>${active?t('लागू तारीख','Active from'):t('सक्रिय दरपत्रक नाही','No active chart')}</span>${active?`<strong>${clean(active.effective_from.split('-').reverse().join('-'))}</strong>`:''}</div></div>
 ${userIsOwner?btn(t('मूळ दर व दरफरक ठरवा','Set base rate & increments'),'studioGenerate','outline'):''}
 <div class="studio-meta-line"><span id="studioCounts" role="status"></span></div>
 <details class="studio-settings compact-disclosure"><summary>${t('दरपत्रक तपशील','Chart settings')}</summary><div class="studio-config">
  <label>${t('दरपत्रक नाव','Chart name')}<input id="studioName" value="${clean(m.name)}" maxlength="120" /></label>
  <label>${t('लागू तारीख','Effective from')}<input id="studioDate" type="date" value="${clean(m.effective_from)}" /></label>
  <label>${t('दर जुळवणी नियम','Matching policy')}<select id="studioPolicy">${[['EXACT_MATCH',t('तंतोतंत','Exact')],['NEAREST_LOWER',t('खालचा जवळचा','Nearest lower')],['NEAREST',t('जवळचा','Nearest')],['BILINEAR_INTERPOLATION',t('इंटरपोलेशन','Interpolation')]].map(([k,l])=>`<option value="${k}" ${m.match_policy===k?'selected':''}>${l}</option>`).join('')}</select></label>
 </div><div class="v450-chart-tools">${btn(t('FAT स्तंभ जोडा','Add FAT column'),'studioJumpAxis','outline','data-kind="fat"')}${btn(t('SNF ओळ जोडा','Add SNF row'),'studioJumpAxis','outline','data-kind="snf"')}${btn(t('बदल रद्द करा','Reset changes'),'studioUndo','outline')}${btn(t('नवीन नमुना तक्ता','New sample chart'),'studioBlank','outline')}</div></details>
 ${legacy?`<div class="notice warn studio-legacy">${t('निवडलेले जुने दरपत्रक FAT/SNF मॅट्रिक्स नाही. ते बदललेले नाही. येथे नवीन मॅट्रिक्स मसुदा तयार करा.','Selected legacy chart is not a FAT/SNF matrix; it stays unchanged. Create a new matrix draft here.')} ${clean(legacy.name)}</div>`:''}
 <div class="studio-columns">
 <section class="studio-main ${rateStudio.mobileMatrixOpen?'owner-matrix-open':''}">

  ${m.sample?`<div class="notice warn">${t('हे फक्त नमुना दर आहेत. प्रत्यक्ष डेअरी दर तपासल्याशिवाय सक्रिय करू नका.','Illustrative rates only. Verify actual dairy prices before activation.')}</div><label class="studio-review"><input type="checkbox" id="studioSampleReviewed">${t('मी सर्व प्रत्यक्ष दर तपासले आहेत','I have verified all actual rates')}</label>`:''}
  <div class="studio-grid-header"><span>₹ / ${t('लिटर','litre')}</span><small>${t('दर बदलण्यासाठी सेल निवडा','Tap a cell to edit')}</small></div>
  ${studioGridHtml()}
  ${studioMobileRateHtml(m)}
  <div class="studio-footer"><span id="studioWarning" class="studio-warning" hidden></span></div>
 </section></div>
 <div class="studio-savebar v450-studio-save"><div class="actions">${btn(t('Excel कॉपी','Copy to Excel'),'studioCopy','outline')}<button id="studioSave" class="btn primary" data-action="studioSave" ${userIsOwner?'':'disabled'}>${t('जतन करा व सक्रिय करा','Save & activate')}</button></div></div>
 </div>`;
 studioRefreshDirty();studioShowSelected();studioMobileRateSync();requestAnimationFrame(ownerKeepFocusedVisible);
 const initial=studioMobileRateCell();if(initial)studioPickInput(initial);
 const scrollCell=cell=>{const host=$('#studioScroll');if(!host||!cell?.isConnected)return;const box=host.getBoundingClientRect(),r=cell.getBoundingClientRect();host.scrollLeft+=r.left-box.left-(host.clientWidth-r.width)/2;host.scrollTop+=r.top-box.top-(host.clientHeight-r.height)/2;};
 if(initial)requestAnimationFrame(()=>scrollCell(initial));
 const selectRate=()=>{const cell=studioMobileRateCell();if(cell){studioPickInput(cell);scrollCell(cell);}};
 $('#studioMilkType').onchange=event=>{const target=event.target;if(!studioChangeMilkType(target.value))target.value=state.rateMilk;};
 if($('#studioSampleReviewed'))$('#studioSampleReviewed').onchange=studioRefreshDirty;
 if($('#ownerRateFat'))$('#ownerRateFat').onchange=selectRate;
 if($('#ownerRateSnf'))$('#ownerRateSnf').onchange=selectRate;
 const mobileRate=$('#ownerRateValue');if(mobileRate)mobileRate.oninput=()=>{
  const cell=studioMobileRateCell();if(!cell)return;
  cell.value=mobileRate.value;rateStudio.selected=studioKey(cell.dataset.fat,cell.dataset.snf);
  studioWriteCell(cell);
 };
}
function studioShowSelected(){
 const el=$('#studioSelected'),m=rateStudio.model,k=rateStudio.selected;if(!el||!m)return;
 if(!k){el.innerHTML=`<p class="small-muted">${t('बदल करण्यासाठी कोणताही सेल निवडा','Click any cell to edit its rate')}</p>`;return}
 const [f,s]=k.split('|');el.innerHTML=`<div class="studio-chosen">FAT <b>${clean(f)}</b> · SNF <b>${clean(s)}</b></div><div class="studio-chosen-rate">₹${clean(m.rates[k]??'—')} / L</div>`;
}
function studioWriteCell(input){
 const m=rateStudio.model,k=studioKey(input.dataset.fat,input.dataset.snf);m.rates[k]=input.value.trim();
 input.closest('td')?.classList.toggle('studio-unfilled',!studioRateValid(input.value));
 studioRefreshDirty();studioShowSelected();studioMobileRateSync();
}
function studioPickInput(input){
 if(!input||!rateStudio.model)return;
 $$('.studio-active').forEach(e=>e.classList.remove('studio-active'));
 rateStudio.selected=studioKey(input.dataset.fat,input.dataset.snf);
 input.closest('td')?.classList.add('studio-active');$$('.studio-axis-selected').forEach(e=>e.classList.remove('studio-axis-selected'));$$('[data-axis-fat],[data-axis-snf]').filter(e=>e.dataset.axisFat===input.dataset.fat||e.dataset.axisSnf===input.dataset.snf).forEach(e=>e.classList.add('studio-axis-selected'));studioShowSelected();studioMobileRateSync();
}
function studioStep(kind){
 const m=rateStudio.model,axis=kind==='fat'?m.fats:m.snfs,id=kind==='fat'?'studioNewFat':'studioNewSnf';
 const max=STUDIO_AXIS_MAX[kind],raw=value(id).trim();
 const candidate=raw||studioNextAxis(kind);
 if(!candidate)throw Error(t(`${kind.toUpperCase()} ची कमाल मर्यादा ${max} आहे. नवीन मूल्य लिहा.`,`${kind.toUpperCase()} maximum is ${max}. Enter a different value within the range.`));
 const added=studioAxisKey(candidate,max,kind.toUpperCase());
 if(axis.includes(added))throw Error(t('हे मूल्य आधीच आहे','That coordinate already exists'));
 if((kind==='fat'?m.snfs.length:m.fats.length)*(axis.length+1)>5000)throw Error(t('५००० दर सेल मर्यादा','5000 cell limit'));
 axis.push(added);axis.sort((a,b)=>Number(a)-Number(b));
 rateStudio.selected=kind==='fat'?studioKey(added,m.snfs[0]):studioKey(m.fats[0],added);
 studioRender();const focus=$(`[data-studio-rate][data-fat="${kind==='fat'?added:m.fats[0]}"][data-snf="${kind==='fat'?m.snfs[0]:added}"]`);focus?.focus();focus?.select();
}
function studioCopyGrid(){
 const m=rateStudio.model,table=['SNF / FAT\t'+m.fats.join('\t'),...m.snfs.map(s=>s+'\t'+m.fats.map(f=>m.rates[studioKey(f,s)]??'').join('\t'))].join('\n');
 if(navigator.clipboard?.writeText)return navigator.clipboard.writeText(table).then(()=>toast(t('Excel साठी कॉपी झाले','Copied for Excel')));
 throw Error(t('ब्राउझर क्लिपबोर्ड उपलब्ध नाही','Clipboard unavailable; use HTTPS or localhost'));
}
async function studioSave(){
 const m=rateStudio.model;if(!m||rateStudio.loading||rateStudio.rulesOpen||state.session?.role!=='OWNER'||!$('#studioSave'))return;
 if(m.sample&&!$('#studioSampleReviewed')?.checked)throw Error(t('प्रत्यक्ष दर तपासा','Verify actual rates first'));
 const entries=[];
 if(!m.name.trim()||!m.effective_from)throw Error(t('नाव आणि तारीख आवश्यक','Name and date required'));
 for(const s of m.snfs)for(const f of m.fats){
  const k=studioKey(f,s),rate=m.rates[k];
  if(!studioRateValid(rate))throw Error(`FAT ${f} / SNF ${s}: ${t('दर भरा','Enter valid rate')}`);
  entries.push({fat_value:f,snf_value:s,rate:String(rate).trim()});
 }
 const payload={name:m.name.trim(),milk_type:m.milk_type,purpose:m.purpose||state.ratePurpose,effective_from:m.effective_from,chart_type:'FAT_SNF_MATRIX',match_policy:m.match_policy,entries};
 rateStudio.loading=true;studioRefreshDirty();
 try{
  const existing=m.effective_from===dairyDay()?state.currentChart:(await api(`/api/rate-charts/current?${qs({milk_type:m.milk_type,purpose:payload.purpose,on:m.effective_from})}`)).chart;
  if((existing?.id??null)!==(state.currentChart?.id??null)&&!confirm(t('निवडलेल्या तारखेला वेगळे दरपत्रक आहे. हे नवीन दर लागू करायचे?','A different chart applies on the selected date. Replace it with these rates?')))return;
  payload.expected_active_id=existing?.id??null;
  if(!confirm(t('सर्व FAT/SNF दर तपासले? ','Have you reviewed every rate? ')+termFor(m.effective_from).start+' – '+termFor(m.effective_from).end+'\n'+t('या कालावधीतील सर्व दूध दर नव्याने मोजले जातील.','All entries in this billing term will be recalculated.')))return;
  const saved=await api('/api/rate-charts/current','PUT',{...payload,reprice_term:true});
  rateStudio.dirty=false;state.studioPreferredId=saved.id;
  await ratesPage();toast(t('✓ दरपत्रक जतन झाले आणि सक्रिय झाले.','✓ Rate chart saved and activated.'));
 }finally{rateStudio.loading=false;studioRefreshDirty()}
}
function studioChangeVersion(value){
 if(value==='new'){
  const active=rateStudio.charts.find(c=>c.status==='ACTIVE'&&c.chart_type==='FAT_SNF_MATRIX');
  if(!studioChooseVersion(active||null)){studioRender();return}
 }else{
  const chart=rateStudio.charts.find(c=>c.id===Number(value));
  if(!chart)return;
  if(!studioChooseVersion(chart)){studioRender();return}
 }
 studioRender();
}
function studioActivate(){
 if(!rateStudio.sourceId)throw Error(t('सर्वप्रथम मसुदा जतन करा','Save a draft first'));
 if(rateStudio.dirty)throw Error(t('जतन न केलेले बदल आधी जतन करा','Save changes before activation'));
 return activateChart(rateStudio.sourceId);
}
function studioPaste(event){
 const target=event.target;if(!target.matches('[data-studio-rate]'))return;
 const text=event.clipboardData?.getData('text/plain')||'';
 if(!/[\t\n\r]/.test(text))return;
 event.preventDefault();
 const lines=text.trim().split(/\r?\n/).map(x=>x.split('\t').map(v=>v.trim()));
 const m=rateStudio.model,ri=Number(target.dataset.row),ci=Number(target.dataset.col);
 if(lines.some((cells,r)=>cells.some((v,c)=>!studioRateValid(v)||!m.snfs[ri+r]||!m.fats[ci+c])))throw Error(t('पेस्टमध्ये चुकीचा दर किंवा तक्त्याबाहेरील सेल आहे','Invalid rate or cells outside the grid in pasted data'));
 for(let r=0;r<lines.length;r++)for(let c=0;c<lines[r].length;c++)m.rates[studioKey(m.fats[ci+c],m.snfs[ri+r])]=lines[r][c];
 studioRender();const next=$(`[data-studio-rate][data-row="${ri}"][data-col="${ci}"]`);next?.focus();toast(t('Excel मधून दर पेस्ट झाले','Pasted Excel rates'));
}
function studioGridKeydown(event){
 const el=event.target;
 if(el.matches('[data-studio-axis-input]')&&event.key==='Enter'){
  event.preventDefault();void run(()=>studioStep(el.dataset.studioAxisInput));return;
 }
 if(!el.matches('[data-studio-rate]'))return;
 if(event.ctrlKey||event.metaKey||event.altKey)return;
 const moves={ArrowRight:[0,1],ArrowLeft:[0,-1],ArrowDown:[1,0],ArrowUp:[-1,0],Enter:[0,1]};
 if(!(event.key in moves))return;
 // Arrow keys navigate the grid, F2 allows changing the text cursor inside a cell.
 if(el.dataset.editCaret==='yes'&&event.key!=='Enter')return;
 event.preventDefault();
 const [dr,dc]=moves[event.key],m=rateStudio.model;
 let row=Math.min(m.snfs.length-1,Math.max(0,Number(el.dataset.row)+dr)),
 col=Math.min(m.fats.length-1,Math.max(0,Number(el.dataset.col)+dc));
 if(event.key==='Enter'&&Number(el.dataset.col)===m.fats.length-1){row=Math.min(row+1,m.snfs.length-1);col=0}
 const next=$(`[data-studio-rate][data-row="${row}"][data-col="${col}"]`);
 next?.focus();next?.select();
}

async function ratesPage(){
 if(rateStudio.rulesOpen&&rateStudio.model){studioGeneratorDialog();return;}
 const scope=ownerOfflineScope(),milk=state.rateMilk,purpose=state.ratePurpose;
 const {chart:current}=await api(`/api/rate-charts/current?milk_type=${encodeURIComponent(state.rateMilk)}&on=${dairyDay()}&purpose=${encodeURIComponent(state.ratePurpose)}`);
 if(scope!==ownerOfflineScope()||milk!==state.rateMilk||purpose!==state.ratePurpose||state.page!=='rates')return;
 const charts=current?[current]:[]; // Do not transfer/read hundreds of old matrix revisions.
 state.rateCharts=charts;state.currentChart=current;
 rateStudio.charts=charts;
 const chosen=charts.find(c=>c.id===state.studioPreferredId)
    ||charts.find(c=>c.status==='ACTIVE')
    ||charts.find(c=>c.status==='DRAFT')||null;
 state.studioPreferredId=null;
 if(state.studioIncoming){
   const d=state.studioIncoming;state.studioIncoming=null;
   const rates={};for(const c of d.cells||[]){if(c.fat_value&&c.snf_value)rates[studioKey(c.fat_value,c.snf_value)]=String(c.rate??'')}
   rateStudio.model={name:d.name||'Scanned rate chart',milk_type:state.rateMilk,purpose:state.ratePurpose,effective_from:d.effective_from||today(),
    match_policy:'EXACT_MATCH',fats:(d.fats||[]).map(chartCoordinate).sort((a,b)=>Number(a)-Number(b)),
    snfs:(d.snfs||[]).map(chartCoordinate).sort((a,b)=>Number(a)-Number(b)),rates};
   rateStudio.legacy=null;rateStudio.sourceId=null;rateStudio.selected=null;
   rateStudio.base=studioClone(rateStudio.model);rateStudio.dirty=false;
 }else if(!rateStudio.model || rateStudio.model.milk_type!==state.rateMilk || rateStudio.model.purpose!==state.ratePurpose || !rateStudio.dirty){
   studioChooseVersion(chosen);
 }
 studioRender();
}

// Work in integer tenths (axes) and ten-thousandths of a rupee (rate).
// Shared band boundaries describe one transition, never two increments.
function generateRateMatrix(baseFat,baseSnf,baseRate,fatRanges,snfRanges){
 const axis=(v,max)=>{const s=String(v).trim();if(!/^\d+(?:\.\d)?$/.test(s)||Number(s)<=0||Number(s)>max)throw Error('FAT/SNF: use one decimal and a valid positive value');return Math.round(Number(s)*10)};
 const rupees=v=>{if(!/^(?:\d{1,8}(?:\.\d{1,4})?|\.\d{1,4})$/.test(String(v).trim()))throw Error('Enter a valid nonnegative rate');return Math.round(Number(v)*10000)};
 function steps(ranges,base,max){
  if(!ranges.length)throw Error('Add at least one range');
  const bands=ranges.map(r=>({from:axis(r.from,max),to:axis(r.to,max),step:rupees(r.step)})).sort((a,b)=>a.from-b.from);
  const min=bands[0].from,maxValue=bands.at(-1).to;
  if(base<min||base>maxValue)throw Error('Base value must be inside the ranges');
  const increments=new Map();
  bands.forEach((band,i)=>{
   if(band.from>=band.to|| (i&&bands[i-1].to!==band.from))throw Error('Ranges must be continuous without overlaps or gaps');
   for(let j=band.from;j<band.to;j++)increments.set(j,band.step);
  });
  const values=new Map([[base,0]]);
  for(let j=base;j<maxValue;j++)values.set(j+1,values.get(j)+increments.get(j));
  for(let j=base-1;j>=min;j--)values.set(j,values.get(j+1)-increments.get(j));
  return [...values].sort((a,b)=>a[0]-b[0]);
 }
 const f=steps(fatRanges,axis(baseFat,15),15),s=steps(snfRanges,axis(baseSnf,20),20),base=rupees(baseRate),rates={};
 if(f.length*s.length>5000)throw Error('Maximum 5000 rate cells');
 for(const [fat,df] of f)for(const [snf,ds] of s){const rate=base+df+ds;if(rate<0||rate>=1e12)throw Error('Generated rate is outside the supported range');rates[studioKey(fat/10,snf/10)]=(rate/10000).toFixed(4);}
 return {fats:f.map(x=>chartCoordinate(x[0]/10)),snfs:s.map(x=>chartCoordinate(x[0]/10)),rates};
}
function studioRangeRow(from='',to='',step=''){
 return `<div class="studio-range-row"><input aria-label="${t('पासून','From')}" data-range="from" inputmode="decimal" value="${clean(from)}"><input aria-label="${t('पर्यंत','To')}" data-range="to" inputmode="decimal" value="${clean(to)}"><input aria-label="${t('दर फरक','Rate step')}" data-range="step" inputmode="decimal" value="${clean(step)}"><button type="button" class="btn outline" data-action="studioRangeRemove" aria-label="${t('ओळ काढा','Remove range')}">×</button></div>`;
}
function studioResetRules(){rateStudio.ruleDraft=null;rateStudio.rulesOpen=false;}
function studioChangeMilkType(kind){
 if(kind===state.rateMilk)return true;
 if(rateStudio.loading||!studioConfirmDiscard())return false;
 studioResetRules();rateStudio.model=null;rateStudio.dirty=false;state.rateMilk=kind;void go('rates');return true;
}
function studioInitialRules(m){
 const cow=state.rateMilk==='cow',preferredFat=chartCoordinate(cow?3.5:6),preferredSnf=chartCoordinate(cow?8.5:9);
 const f=m.fats.includes(preferredFat)?preferredFat:m.fats[0],s=m.snfs.includes(preferredSnf)?preferredSnf:m.snfs[0];
 const baseFat=m.sample?preferredFat:f,baseSnf=m.sample?preferredSnf:s;
 const rows=(axis,base,fallback)=>{
  const min=axis[0],max=axis.at(-1);
  if(m.sample||!min||!max||min===max||!/^\d+(\.\d)?$/.test(min)||!/^\d+(\.\d)?$/.test(max))return fallback.map(([from,to])=>({from,to,step:''}));
  return (Number(base)>Number(min)&&Number(base)<Number(max)?[[min,base],[base,max]]:[[min,max]]).map(([from,to])=>({from,to,step:''}));
 };
 return {baseFat,baseSnf,baseRate:m.sample?'':m.rates[studioKey(baseFat,baseSnf)]||'',
  fatRanges:rows(m.fats,baseFat,cow?[['2.5','3.5'],['3.5','4.0'],['4.0','6.0']]:[['4.0','6.0'],['6.0','9.0']]),
  snfRanges:rows(m.snfs,baseSnf,cow?[['7.0','8.5'],['8.5','9.0']]:[['8.0','9.0'],['9.0','10.0']])};
}
function studioReadRuleForm(){
 const ranges=kind=>[...$('#studioRange'+kind).querySelectorAll('.studio-range-row')].map(row=>Object.fromEntries([...row.querySelectorAll('[data-range]')].map(input=>[input.dataset.range,input.value])));
 return {baseFat:value('generatorFat'),baseSnf:value('generatorSnf'),baseRate:value('generatorRate'),fatRanges:ranges('Fat'),snfRanges:ranges('Snf')};
}
function studioRulePreview(){
 const draft=studioReadRuleForm();rateStudio.ruleDraft=draft;
 const host=$('#studioRulePreview'),error=$('#studioRuleError'),submit=$('#studioRuleApply');
 try{
  const {baseFat,baseSnf,baseRate,fatRanges,snfRanges}=draft;
  const generated=generateRateMatrix(baseFat,baseSnf,baseRate,fatRanges,snfRanges);
  const f=Number(baseFat),s=Number(baseSnf);
  const examples=[[f,s],[f-.1,s],[f+.1,s],[f,s+.1],[f,s-.1]].map(([fat,snf])=>[fat.toFixed(1),snf.toFixed(1)]).filter(([fat,snf])=>generated.rates[studioKey(fat,snf)]!=null).slice(0,4);
  host.innerHTML=`<table><thead><tr><th>FAT</th><th>SNF</th><th>${t('दर ₹/लि.','Rate ₹/L')}</th></tr></thead><tbody>${examples.map(([fat,snf])=>`<tr><td>${fat}</td><td>${snf}</td><td><b>${money(generated.rates[studioKey(fat,snf)])}</b></td></tr>`).join('')}</tbody></table><small>${num(generated.fats.length*generated.snfs.length)} ${t('दर तयार होतील','rates will be generated')}</small>`;
  error.hidden=true;submit.disabled=false;return generated;
 }catch(e){
  const incomplete=[draft.baseFat,draft.baseSnf,draft.baseRate,...[...draft.fatRanges,...draft.snfRanges].flatMap(r=>[r.from,r.to,r.step])].some(v=>!String(v).trim());
  const messages={'FAT/SNF: use one decimal and a valid positive value':t('FAT / SNF एक दशांशापर्यंत व मर्यादेत भरा.','Use one decimal and a valid FAT/SNF value.'),'Enter a valid nonnegative rate':t('योग्य शून्य किंवा धन दरफरक भरा.','Enter a valid nonnegative rate or increment.'),'Add at least one range':t('किमान एक मर्यादा जोडा.','Add at least one range.'),'Base value must be inside the ranges':t('मूळ FAT / SNF दिलेल्या मर्यादेत असावे.','Base FAT/SNF must be inside the ranges.'),'Ranges must be continuous without overlaps or gaps':t('सलग मर्यादा भरा. पुढील ओळ मागील ओळीच्या शेवटापासून सुरू करा.','Ranges must be continuous. Start the next range at the end of the previous one.'),'Maximum 5000 rate cells':t('जास्तीत जास्त ५००० दर. मर्यादा कमी करा.','Maximum 5000 rates. Reduce the range.'),'Generated rate is outside the supported range':t('काही दर शून्याखाली किंवा मर्यादेबाहेर जात आहेत.','Some generated rates are negative or outside the supported range.')};
  host.innerHTML=`<small>${t('उदाहरण: मूळ दर ₹40.00 आणि FAT दरफरक ₹0.30 असल्यास, FAT 3.5 वरून 3.6 झाल्यावर ₹40.30; 3.4 झाल्यावर ₹39.70 (SNF समान).','Example only: base ₹40.00 and FAT increment ₹0.30 means FAT 3.5 → 3.6 gives ₹40.30; 3.4 gives ₹39.70 (same SNF).')}</small>`;
  error.hidden=incomplete;error.textContent=messages[e.message]||e.message;submit.disabled=true;return null;
 }
}
function studioGeneratorDialog(){
 const m=rateStudio.model;if(!m||rateStudio.loading||state.session?.role!=='OWNER')return;
 rateStudio.rulesOpen=true;
 const d=rateStudio.ruleDraft||studioInitialRules(m);
 const range=(kind,label,rows)=>`<section class="v450-rule-section"><div class="v450-rule-title"><strong>${label} ${t('दरफरक','increments')}</strong><small>${t('प्रत्येक 0.1 वाढीसाठी ₹ दरफरक','₹ per 0.1 increase')}</small></div><div class="studio-range-head"><span>${t('पासून','From')}</span><span>${t('पर्यंत','To')}</span><span>${t('दरफरक ₹','Increment ₹')}</span><span></span></div><div class="studio-range-body" id="studioRange${kind}">${rows.map(row=>studioRangeRow(row.from,row.to,row.step)).join('')}</div>${btn(t('＋ मर्यादा जोडा','+ Add range'),'studioRangeAdd','outline','data-kind="'+kind+'"')}</section>`;
 $('#view').innerHTML=`<div class="studio-generator v450-rules"><div class="v450-form-head"><button type="button" class="btn outline v450-back" data-action="studioRulesBack">← ${t('मागे','Back')}</button><strong>${t('मूळ दर व दरफरक','Base rate & increments')}</strong></div>
 <div class="v450-rule-context">${state.ratePurpose==='SALE'?t('विक्री दर','Selling rates'):t('खरेदी दर','Purchase rates')} · ${state.rateMilk==='cow'?t('गाय','Cow'):t('म्हैस','Buffalo')}</div>
 <section class="v450-rule-section"><strong>${t('मूळ दर','Base rate')}</strong><div class="v449-sale-metrics"><label>FAT<input id="generatorFat" inputmode="decimal" value="${clean(d.baseFat)}"></label><label>SNF<input id="generatorSnf" inputmode="decimal" value="${clean(d.baseSnf)}"></label><label>${t('दर ₹/लि.','Rate ₹/L')}<input id="generatorRate" inputmode="decimal" value="${clean(d.baseRate)}"></label></div></section>
 ${range('Fat','FAT',d.fatRanges)}
 ${range('Snf','SNF',d.snfRanges)}
 <section class="v450-rule-section v450-rule-examples"><strong>${t('दर कसे बदलतील?','Rate preview')}</strong><div id="studioRulePreview" aria-live="polite"></div><p id="studioRuleError" class="notice warn" hidden></p></section>
 <button id="studioRuleApply" type="button" class="btn primary" data-action="studioGenerateApply" disabled>${t('दरपत्रक तयार करा व पहा','Generate & review chart')}</button></div>`;
 $('.v450-rules').addEventListener('input',studioRulePreview);
 studioRulePreview();window.scrollTo({top:0,behavior:'instant'});
}
function studioRangeAdd(el){
 const host=$('#studioRange'+el.dataset.kind),prev=host.lastElementChild;
 host.insertAdjacentHTML('beforeend',studioRangeRow(prev?.querySelector('[data-range="to"]')?.value||'','',''));studioRulePreview();
}
function studioRangeRemove(el){
 const host=el.closest('.studio-range-body');if(host.children.length>1){el.closest('.studio-range-row').remove();studioRulePreview();}
}
function studioRulesBack(){
 if(!rateStudio.rulesOpen)return;
 rateStudio.ruleDraft=studioReadRuleForm();rateStudio.rulesOpen=false;studioRender();
}
function studioGenerateApply(){
 const generated=studioRulePreview();if(!generated)return;
 if(rateStudio.dirty&&!confirm(t('सध्याचा मसुदा बदलायचा?','Replace current draft?')))return;
 const {baseFat,baseSnf}=rateStudio.ruleDraft;
 rateStudio.model={...rateStudio.model,...generated,sample:false,name:rateStudio.model.sample?t('दूध दरपत्रक','Milk rate chart'):rateStudio.model.name};
 rateStudio.selected=studioKey(baseFat,baseSnf);rateStudio.dirty=true;rateStudio.rulesOpen=false;
 studioRender();window.scrollTo({top:0,behavior:'instant'});
}

function readVal(x){const v=x&&typeof x==='object'&&'value' in x?x.value:x;return v===null||v===undefined?'':String(v)}
function chartFromScan(batch){const s=batch.structured_extraction||{};
 const fats=(s.fat_values||[]).map(readVal).filter(Boolean);
 const snfs=(s.snf_values||[]).map(readVal).filter(Boolean);
 const cells=(s.matrix_cells||[]).map(c=>({fat_value:readVal(c.fat_value),snf_value:readVal(c.snf_value),rate:readVal(c.rate),confidence:c.rate?.confidence??0}));
 return {fats:[...new Set(fats.length?fats:cells.map(c=>c.fat_value).filter(Boolean))].sort((a,b)=>Number(a)-Number(b)),
         snfs:[...new Set(snfs.length?snfs:cells.map(c=>c.snf_value).filter(Boolean))].sort((a,b)=>Number(a)-Number(b)),
         cells,milk_type:['cow','buffalo'].includes(readVal(s.milk_type).toLowerCase())?readVal(s.milk_type).toLowerCase():state.rateMilk,
         effective_from:readVal(s.effective_date)||today(), name:`${t('फोटोवरून दरपत्रक','Scanned chart')} ${today()}`};
}
function chartImportReview(batch){state.chartDraft=chartFromScan(batch);
 return `<div class="notice warn" style="margin-bottom:14px">${t('AI दरपत्रकातील सर्व दर पूर्ण-स्क्रीन तक्त्यात तपासा. अंदाजित मूल्ये प्रत्यक्ष फोटोशी जुळवा.','Review AI-extracted rates in the full-size studio against the original photo.')}</div>${btn('▦ '+t('पूर्ण दरपत्रक संपादक उघडा','Open full Rate Chart Studio'),'studioOpenScan','primary')}`}
// Coordinates are decimal numbers, not strings: 3.5000 and 3.5 are the same FAT.
const chartCoordinate=x=>String(Number(x));
function chartAxis(raw,label,max){
 const values=String(raw||'').split(/[,;\s]+/).filter(Boolean);
 if(!values.length)throw Error(t(`${label} चे किमान एक मूल्य भरा`,`Enter at least one ${label} value`));
 const unique=new Map();
 for(const v of values){
  if(!/^\d+(\.\d{1,4})?$/.test(v)||!Number.isFinite(Number(v))||Number(v)<=0||Number(v)>max)
   throw Error(t(`${label}: ${v} अयोग्य मूल्य आहे (0 ते ${max}; जास्तीत जास्त चार दशांश).`,`${label} value ${v} is invalid (0–${max}, max four decimal places).`));
  unique.set(chartCoordinate(v),Number(v));
 }
 return [...unique.values()].sort((a,b)=>a-b).map(chartCoordinate);
}
function chartRateGrid(d){
 const lookup=new Map((d.cells||[]).map(c=>[chartCoordinate(c.fat_value)+'|'+chartCoordinate(c.snf_value),c]));
 return `<div class="matrixwrap" id="chartEditMatrix"><table class="matrix"><thead><tr><th>FAT / SNF</th>${d.snfs.map(s=>`<th>${clean(s)}</th>`).join('')}</tr></thead><tbody>${d.fats.map(f=>`<tr><th>${clean(f)}</th>${d.snfs.map(s=>{const c=lookup.get(chartCoordinate(f)+'|'+chartCoordinate(s)),v=c?.rate??'';return `<td><input class="matrix-rate ${v===''||Number(c?.confidence)<.7?'danger-cell':''}" type="number" step="0.0001" min="0" data-fat="${clean(f)}" data-snf="${clean(s)}" value="${clean(v)}" aria-label="FAT ${clean(f)}, SNF ${clean(s)}"></td>`}).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function chartEditorHtml(data){
 const d={...data, fats:data.fats||[],snfs:data.snfs||[]};
 return `<div class="formgrid">${input('newChartName',t('दरपत्रक नाव','Chart name'),d.name||'Milk rate chart')}${select('newChartType',t('दुधाचा प्रकार','Milk type'),[['cow',t('गाय','Cow')],['buffalo',t('म्हैस','Buffalo')]],d.milk_type||'cow')}${input('newChartDate',t('लागू तारीख','Effective from'),d.effective_from||today(),'date')}${select('newChartPolicy',t('मधल्या मूल्यांसाठी नियम','Between-values policy'),[['EXACT_MATCH',t('जुळणारा दरच','Exact match')],['NEAREST_LOWER',t('खालचा दर','Nearest lower')],['NEAREST',t('जवळचा दर','Nearest')],['BILINEAR_INTERPOLATION',t('गणिती सरासरी','Interpolate')]],d.match_policy||'EXACT_MATCH')}</div>
 <section class="chart-axes"><h3>${t('FAT व SNF श्रेणी · ओळी/स्तंभ वाढवा','FAT and SNF axes · Add rows/columns')}</h3>
 <p class="small-muted">${t('उदा. FAT: 3.5, 3.6, 3.8, 4.5 आणि SNF: 8.4, 8.5, 8.6, 9.0. मूल्ये बदलून “तक्ता अद्ययावत करा” दाबा.','e.g. FAT: 3.5, 3.6, 3.8, 4.5 and SNF: 8.4, 8.5, 8.6, 9.0. Edit either list, then update grid.')}</p>
 <div class="formgrid">${input('chartFats','FAT %',d.fats.join(', '),'text','autocomplete="off"')}${input('chartSnfs','SNF %',d.snfs.join(', '),'text','autocomplete="off"')}</div>
 <div class="chart-axes-actions"><label>${t('FAT ओळ जोडा','Add FAT row')}<input id="chartAddFatValue" type="number" step="0.0001" min="0.0001" max="15" placeholder="3.8"></label>${btn('＋ FAT','chartAddFat','outline')}
 <label>${t('SNF स्तंभ जोडा','Add SNF column')}<input id="chartAddSnfValue" type="number" step="0.0001" min="0.0001" max="20" placeholder="9.0"></label>${btn('＋ SNF','chartAddSnf','outline')}
 ${btn(t('↻ तक्ता अद्ययावत करा','↻ Update grid'),'rebuildGrid','primary')}</div></section>
 <div class="small-muted chart-grid-note">${t('जुने दर कायम राहतील. नवीन सेलमधील दर भरल्याशिवाय मसुदा जतन होणार नाही.','Existing rates are preserved. Enter rates for new cells before saving.')}</div>
 ${chartRateGrid(d)}
 <div class="actions" style="margin-top:17px">${btn('✓ '+t('दरपत्रक मसुदा जतन करा','Save chart draft'),'saveChartDraft','primary')}</div>
 <div class="small-muted" style="margin-top:10px">${t('सक्रिय दरपत्रक थेट बदलत नाही; नवीन आवृत्ती तयार करून स्वतंत्रपणे सक्रिय करा.','Active charts are not overwritten. Save a new version and activate it separately.')}</div>`;
}
function editChartDialog(){const c=state.currentChart;const data=c?{fats:[...new Set(c.entries.map(e=>String(e.fat_value)))].sort((a,b)=>Number(a)-Number(b)),
 snfs:[...new Set(c.entries.map(e=>String(e.snf_value)))].sort((a,b)=>Number(a)-Number(b)),
 cells:c.entries.map(e=>({...e,confidence:1})),name:`${c.name} · ${t('नवीन आवृत्ती','New version')}`,milk_type:c.milk_type,
 effective_from:today(),match_policy:c.match_policy}:{...defaultRateAxes(),cells:[],name:'Milk rate chart',milk_type:state.rateMilk,effective_from:today()};
 state.chartDraft=data;showModal(t('दरपत्रक संपादित करा','Edit rate chart'),chartEditorHtml(data));}
function rebuildGrid(){const d=state.chartDraft||{};if(!d)return;
 // Validate before touching the visible table so invalid input cannot erase edits.
 const fats=chartAxis(value('chartFats'),'FAT',15),snfs=chartAxis(value('chartSnfs'),'SNF',20);
 if(fats.length*snfs.length>5000)throw Error(t('तक्त्यात ५००० पेक्षा जास्त सेल नकोत','Rate chart supports up to 5000 cells'));
 const existing=$$('.matrix-rate').map(e=>({fat_value:e.dataset.fat,snf_value:e.dataset.snf,rate:e.value,confidence:1}));
 const old=[...(d.cells||[]),...existing],mapping=new Map(old.map(c=>[chartCoordinate(c.fat_value)+'|'+chartCoordinate(c.snf_value),c]));
 d.fats=fats;d.snfs=snfs;d.cells=[];
 for(const f of fats)for(const snf of snfs){const c=mapping.get(f+'|'+snf);if(c)d.cells.push({...c,fat_value:f,snf_value:snf});}
 $('#chartEditMatrix').outerHTML=chartRateGrid(d);
 $('#chartFats').value=fats.join(', ');$('#chartSnfs').value=snfs.join(', ');
}
function addChartAxis(kind){
 const id=kind==='fat'?'chartAddFatValue':'chartAddSnfValue',target=kind==='fat'?'chartFats':'chartSnfs';
 const raw=value(id).trim();if(!raw)throw Error(t('नवीन मूल्य भरा','Enter a new coordinate'));
 const existing=value(target).trim();$('#'+target).value=(existing?existing+', ':'')+raw;
 rebuildGrid();$('#'+id).value='';$('#'+id).focus();
}
async function saveChartDraft(){rebuildGrid();
 const entries=$$('.matrix-rate').map(e=>({fat_value:e.dataset.fat,snf_value:e.dataset.snf,rate:e.value}));
 if(!entries.length||entries.some(e=>e.rate===''||!Number.isFinite(Number(e.rate))||Number(e.rate)<0))throw Error(t('प्रत्येक सेलमध्ये योग्य दर भरा','Fill every matrix cell with a valid rate'));
 const body={name:value('newChartName'),milk_type:value('newChartType'),purpose:state.ratePurpose,chart_type:'FAT_SNF_MATRIX',effective_from:value('newChartDate'),match_policy:value('newChartPolicy'),entries};
 if(!confirm(t('या कालावधीतील सर्व दूध दर नव्याने मोजायचे?','Recalculate all entries in this billing term?')))return;
 const chart=await api('/api/rate-charts/current','PUT',{...body,expected_active_id:state.currentChart?.id??null,reprice_term:true});if($('#dialog').open)closeModal();state.scan=null;state.rateMilk=chart.milk_type;
 await go('rates');toast(t('दरपत्रक जतन व सक्रिय झाले','Chart saved & activated'))}
async function activateChart(id){if(!confirm(t('हे दरपत्रक सक्रिय करायचे?','Activate this chart version?')))return;
 await post(`/api/rate-charts/${id}/activate`,{});toast(t('दरपत्रक सक्रिय झाले','Chart activated'));await go('rates')}
async function previewRate(){const result=await post('/api/rate-charts/preview',{milk_type:state.rateMilk,collection_date:value('rateDate'),quantity:value('rateLitres'),fat:value('rateFat')||null,snf:value('rateSnf')||null});
 $('#rateResult').innerHTML=`<div class="notice">${t('दर / लिटर','Rate / L')}: <b>${money(result.rate_per_litre)}</b> · ${t('रक्कम','Total')}: <b>${money(result.amount)}</b></div>`}
// Full-width, keyboard-first master register. The existing compact farmer
// creation dialog and detail/profile/bank editing flows are preserved.
function farmerDirectoryMatch(row,search){
 const q=String(search||'').trim().replace(/[०-९]/g,c=>String(c.charCodeAt(0)-0x966)).toLowerCase();
 return /^\d+$/.test(q)?String(row.code)===q:[row.code,row.name,row.center_name,row.village].some(v=>String(v||'').toLowerCase().includes(q));
}
const farmerRegister = {rows:[],total:0,next:null,q:'',center:'',bakshis:'',seq:0,selected:0,ruleColumns:null};
function farmerRegisterCells(f){
 const cell=(v,cls='')=>`<td class="${cls}" title="${clean(v??'—')}">${clean(v??'—')}</td>`;
 const number=x=>money(x||0);
 const category={COW1:t('गाय','Cow'),COW2:t('गाय','Cow'),BUFFALO:t('म्हैस','Buffalo')}[f.milk_category]||f.milk_category;
 return `<tr tabindex="0" class="farmer-register-row" data-action="customerDetail" data-id="${f.id}" aria-label="${clean(f.code+' '+f.name)}">
 <td class="farmer-register-sticky-roll"><b>${clean(f.code)}</b></td>
 <td class="farmer-register-sticky-name"><b>${clean(f.name)}</b></td>
 ${cell(f.center_name||'—')}${cell(f.phone||'—')}${cell(f.whatsapp_phone||'—')}${cell(f.village||'—')}
 ${cell(category)}${cell(number(f.bachat_per_litre))}${cell((Number(f.difference_per_litre)>0?'+':'')+String(f.difference_per_litre??'0')+' ₹/L')}${cell(f.term_interest_rate==null?'—':f.term_interest_rate+'%')}
 ${cell(number(f.advance_outstanding),'numeric')}${cell(number(f.advance_installment),'numeric')}
 ${cell(number(f.anamat_balance),'numeric')}${cell(number(f.ledger_balance),'numeric')}
 ${cell(f.government_farmer_id||'—')}${cell((f.cow_ids||[]).join(', ')||'—')}
 ${cell(f.pan_configured?t('सुरक्षित','Saved'):'—')}${cell(f.aadhaar_last4?'•••• '+f.aadhaar_last4:'—')}
 ${cell(f.bank_name||'—')}${cell(f.branch_name||'—')}
 ${cell(f.bank_unavailable?t('कळ उपलब्ध नाही','Key unavailable'):(f.masked_account||'—'))}
 ${cell(f.ifsc||'—')}${cell(f.account_type||'—')}${cell(f.payout_method==='CASH'?t('रोख','Cash'):(f.payment_mode||t('बँक','Bank')))}
 ${cell(f.beneficiary_name||'—')}
 <td>${f.verified?pill(t('पडताळले','Verified')):pill(t('बाकी','Pending'),'warn')}</td>

 </tr>`;
}
// Keep all financial fields plus roll and direct invitation, on mobile and desktop.
function bakshisModeLabel(mode){return ({IMMEDIATE:t('बक्षीस: नियमित बिल','Bonus: regular bill'),DEFERRED:t('बक्षीस: दिवाळी','Bonus: Diwali'),NONE:t('बक्षीस लागू नाही','No bonus')})[mode]||'';}
function farmerRegisterRow(f,selectedCentre){
 const decimal=v=>{if(v==null)return '—';const raw=String(v);return (raw.startsWith('-')?'-'+milkDecimal(raw.slice(1)):milkDecimal(raw)).replace(/\.0$/,'');};
 const difference=f.difference_per_litre==null?'—':(Number(f.difference_per_litre)>0?'+':'')+decimal(f.difference_per_litre);
 const interest=f.term_interest_rate===undefined?'—':f.term_interest_rate===null?t('डेअरी दर','Dairy rate'):decimal(f.term_interest_rate)+'%';
 return `<tr class="farmer-register-row clickable" tabindex="0" data-action="customerDetail" data-id="${Number(f.id)}">
 <td class="v469-farmer-roll"><b>${clean(f.code)}</b></td><td class="farmer-directory-name"><b>${clean(f.name)}</b>${selectedCentre?'':`<small>${clean(f.center_name||'—')}</small>`}${!farmerRegister.ruleColumns&&f.bakshis_mode?`<small class="v482-directory-bakshis">${bakshisModeLabel(f.bakshis_mode)}${f.bakshis_effective_from>today()?' · '+clean(f.bakshis_effective_from):''}</small>`:''}</td>
 ${farmerRegister.ruleColumns?farmerRegister.ruleColumns.map(c=>`<td class="numeric v489-rule-cell ${c.mobile?'':'v489-desktop-only'} ${c.mobile_only?'v490-mobile-only':''}" title="${clean(f.rule_values?.[c.key]||'—')}">${clean(f.rule_values?.[c.key]||'—')}</td>`).join(''):`<td class="numeric">${clean(decimal(f.bachat_per_litre))}</td><td class="numeric">${clean(difference)}</td><td class="numeric">${clean(interest)}</td>`}
 <td class="v469-farmer-share">${/^[6-9]\d{9}$/.test(String(f.phone||'').trim())?btn(dairyNavIcon('send'),'shareAccount','v469-share-icon',`data-id="${Number(f.id)}" title="${t('WhatsApp लिंक पाठवा','Send WhatsApp link')}" aria-label="${t('WhatsApp लिंक पाठवा','Send WhatsApp link')} · ${clean(f.name)}"`):btn('＋','customerDetail','v469-share-icon v469-missing-phone',`data-id="${Number(f.id)}" title="${t('मोबाईल जोडा','Add phone')}" aria-label="${t('मोबाईल जोडा','Add phone')} · ${clean(f.name)}"`)}</td>
 </tr>`;
}
function renderFarmerRegisterRows(){
 const tbody=$('#farmerRegisterBody');if(!tbody)return;
 const columns=farmerRegister.ruleColumns;
 if(columns){
  const table=tbody.closest('table');table.classList.add('v489-dynamic-directory');
  table.querySelector('colgroup')?.remove();
  table.querySelector('thead tr').innerHTML=`<th class="v489-roll">${t('क्र.','Roll')}</th><th class="v489-name">${t('शेतकरी','Farmer')}</th>${columns.map(c=>`<th scope="col" class="numeric v489-rule-cell ${c.mobile?'':'v489-desktop-only'} ${c.mobile_only?'v490-mobile-only':''}">${clean(c.label)}</th>`).join('')}<th class="v469-farmer-share" aria-label="${t('WhatsApp लिंक','WhatsApp link')}">${dairyNavIcon('send')}</th>`;
  table.style.setProperty('--v489-columns',columns.length);
  table.style.setProperty('--v489-mobile-columns',columns.filter(c=>c.mobile).length);
 }
 tbody.innerHTML=farmerRegister.rows.map(f=>farmerRegisterRow(f,farmerRegister.center)).join('')||`<tr><td colspan="${columns?columns.length+3:6}">${empty()}</td></tr>`;
 if(window.matchMedia?.('(min-width:900px)').matches&&typeof v532BindGrid==='function')v532BindGrid(tbody.closest('table').parentElement,{readOnly:true});
 const count=$('#farmerRegisterCount');if(count)count.textContent=farmerRegister.total===farmerRegister.rows.length?t(`${farmerRegister.total} शेतकरी`,`${farmerRegister.total} farmers`):t(`${farmerRegister.total} शेतकरी · ${farmerRegister.offset+1}–${farmerRegister.offset+farmerRegister.rows.length}`,`${farmerRegister.offset+1}–${farmerRegister.offset+farmerRegister.rows.length} of ${farmerRegister.total} farmers`);
 const more=$('#farmerRegisterMore');if(more)more.hidden=farmerRegister.next==null||typeof IntersectionObserver!=='undefined';const prev=$('#farmerRegisterPrev');if(prev)prev.hidden=true;
}
async function loadFarmerRegister(append=false){
 const continuing=append===true&&farmerRegister.next!=null; if(append===true&&(!continuing||farmerRegister.loading))return;
 const offset=typeof append==='number'?Math.max(0,append):continuing?farmerRegister.next:0;
 const seq=++farmerRegister.seq,scope=ownerOfflineScope(),query=[farmerRegister.q,farmerRegister.center,farmerRegister.bakshis].join('|');farmerRegister.loading=true;const sameQuery=farmerRegister.loadedQuery===query;const keep=continuing||sameQuery;const pageSize=continuing?30:Math.max(30,Math.min(250,sameQuery?farmerRegister.rows.length:30));if(!continuing)farmerRegister.next=null;
 const params=new URLSearchParams({compact:'true',limit:String(pageSize),offset:String(offset)});
 if(farmerRegister.q)params.set('q',farmerRegister.q);
 if(farmerRegister.center)params.set('center_id',farmerRegister.center);
 if(farmerRegister.bakshis)params.set('bakshis_mode',farmerRegister.bakshis);
 const status=$('#farmerRegisterStatus');if(status)status.textContent=t('माहिती येत आहे…','Loading…');
 try{
  const data=await api('/api/v3/owner/farmer-register?'+params);
  if(seq!==farmerRegister.seq||state.page!=='customers'||scope!==ownerOfflineScope()||query!==[farmerRegister.q,farmerRegister.center,farmerRegister.bakshis].join('|'))return;
  farmerRegister.rows=continuing?[...new Map([...farmerRegister.rows,...data.rows].map(r=>[r.id,r])).values()]:data.rows;farmerRegister.offset=continuing?0:offset;farmerRegister.ruleColumns=Array.isArray(data.rule_columns)?data.rule_columns:null;
  farmerRegister.total=data.total;farmerRegister.next=data.next_offset;farmerRegister.loadedQuery=query;
  const bonusFilter=$('#farmerRegisterBakshis');
  if(bonusFilter&&farmerRegister.ruleColumns){const visible=farmerRegister.ruleColumns.some(c=>c.key==='bonus');bonusFilter.closest('label').hidden=!visible;if(!visible&&farmerRegister.bakshis){farmerRegister.bakshis='';bonusFilter.value='';return loadFarmerRegister(false);}}
  const scroll=$('.farmer-register-scroll'),left=scroll?.scrollLeft||0,top=scroll?.scrollTop||0,focused=document.activeElement?.closest('.farmer-register-row')?.dataset.id;renderFarmerRegisterRows();if(keep&&focused)$('#farmerRegisterBody [data-id="'+Number(focused)+'"]')?.focus({preventScroll:true});if(keep&&scroll){scroll.scrollLeft=left;scroll.scrollTop=top;}else if(scroll){scroll.scrollTop=0;}if(status)status.textContent='';
 }catch(err){if(seq===farmerRegister.seq&&status){status.textContent=err.message;if(continuing&&$('#farmerRegisterMore'))$('#farmerRegisterMore').hidden=false;}}finally{if(seq===farmerRegister.seq)farmerRegister.loading=false;}
}
// v532: one shared Excel focus/reveal routine. Frozen identity columns and
// footers reserve their space; a mobile keypad never covers the active cell.
let v532Editor=null;
function v532RevealCell(el,pad){
 if(!el?.isConnected)return;
 const cell=el.closest('td,th')||el,table=cell.closest('table'),sheet=table?.parentElement;
 if(!table||!sheet)return;
 const head=table.tHead,foot=table.tFoot;
 if(pad){const r=sheet.getBoundingClientRect(),height=Math.max(118,pad.top-r.top-10);sheet.style.setProperty('--v532-room',height+'px');
  const top=sheet.getBoundingClientRect().top;if(top+118>pad.top)window.scrollBy?.(0,top+118-pad.top+10);}
 else if(!document.documentElement.classList.contains('v513-keypad-open'))sheet.style.removeProperty('--v532-room');
 const r=el.getBoundingClientRect(),box=sheet.getBoundingClientRect(),h=head?.getBoundingClientRect(),f=foot?.getBoundingClientRect();
 const frozen=[...cell.parentElement.querySelectorAll('.v532-frozen')];
 const left=frozen.length?Math.max(box.left,...frozen.map(n=>n.getBoundingClientRect().right)):box.left;
 if(!cell.classList.contains('v532-frozen')){
  if(r.left<left+4)sheet.scrollLeft+=r.left-left-4;
  else if(r.right>box.right-5)sheet.scrollLeft+=r.right-box.right+5;
 }
 const top=Math.max(box.top,h?.bottom||box.top),bottom=Math.min(box.bottom-(f?.height||0),pad?.top??Infinity);
 if(r.top<top+4)sheet.scrollTop+=r.top-top-4;else if(r.bottom>bottom-4)sheet.scrollTop+=r.bottom-bottom+4;
 // Also keep the grid (not just its own scroll viewport) inside the visible page.
 const rr=el.getBoundingClientRect(),viewport=window.visualViewport,ceiling=Math.max(viewport?.offsetTop||0,$('#shell .topbar')?.getBoundingClientRect().bottom||0),floor=Math.min(pad?.top??Infinity,(viewport?.offsetTop||0)+(viewport?.height||window.innerHeight));
 if(rr.bottom>floor-8)window.scrollBy?.(0,rr.bottom-floor+8);else if(rr.top<ceiling+4)window.scrollBy?.(0,rr.top-ceiling-4);
}
function v532BindGrid(sheet,{editable='input[data-v532-field]',save=null,readOnly=false}={}){
 if(!sheet)return;
 const fields=()=>[...sheet.querySelectorAll('tbody tr:not([hidden]) '+editable)].filter(e=>!e.disabled&&!e.closest('[hidden]'));
 const rows=()=>[...sheet.querySelectorAll('tbody tr:not([hidden])')];
 const all=()=>readOnly?rows().flatMap(tr=>[...tr.cells].filter(c=>!c.hidden&&c.getClientRects().length).map(c=>c.querySelector('button:not(:disabled)')||c)):fields();
 const move=(el,key)=>{
  const list=all(),i=list.indexOf(el);if(i<0)return;
  const cell=el.closest('td,th'),row=cell?.parentElement;
  if(!cell)return;
  let next;
  if(key==='left'||key==='right'||key==='next'||key==='previous'){
   const delta=['left','previous'].includes(key)?-1:1;
   next=list[i+delta];if(['left','right'].includes(key)&&next?.closest('tr')!==row)next=null;
  }else{
   const r=rows(),other=r[r.indexOf(row)+(key==='up'?-1:1)];
   if(other){next=list.find(e=>e.closest('tr')===other&&e.closest('td,th')?.cellIndex===cell.cellIndex);}
  }
  if(next){next.focus({preventScroll:true});v532RevealCell(next);}

 };
 if(readOnly){for(const e of all())if(e.tagName!=='BUTTON')e.tabIndex=0;}
 sheet.onfocusin=e=>{if(!all().includes(e.target))return;if(!readOnly&&e.target.tagName==='INPUT')e.target.select?.();v532RevealCell(e.target);};
 sheet.onkeydown=e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'&&save){e.preventDefault();save();return;}
  if(e.defaultPrevented||e.ctrlKey||e.metaKey||!all().includes(e.target))return;
  if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Enter'].includes(e.key)||readOnly&&e.key==='Enter')return;
  e.preventDefault();move(e.target,e.key==='Enter'?(e.shiftKey?'previous':'next'):e.key.slice(5).toLowerCase());
 };
 if(!readOnly)window.DairyAIEntryKeys?.bind(sheet,{fields,navigateKey:move,reveal:v532RevealCell});
 return {fields,move};
}
const v532Format=(n,d=1)=>n==null||n===''||!Number.isFinite(Number(n))?'—':Number(n).toLocaleString('en-IN',{maximumFractionDigits:d,minimumFractionDigits:0});
const v532Money=n=>n==null||n===''?'—':'₹'+v532Format(n);
const v532Total=(rows,k)=>rows.some(r=>r[k]==null)?null:rows.reduce((n,r)=>n+Math.round(Number(r[k])*100),0)/100;
const v532FieldNames=()=>({anamat:t('अनामत ₹/लि.','Savings ₹/L'),difference:t('फरक ₹/लि.','Difference ₹/L'),annual_interest_rate:t('व्याज % / वर्ष','Interest % / year'),installment_total:t('अॅडव्हान्स हप्ता ₹ / बिल','Advance installment ₹ / bill')});
function v532Filter(r,q,center){
 const x=String(q||'').trim().replace(/[०-९]/g,c=>String(c.charCodeAt(0)-0x966)).toLowerCase();
 return (!center||String(r.center_id)===String(center))&&(!x||(/^\d+$/.test(x)?String(r.code)===x:[r.code,r.name,r.center_name,r.village].some(v=>String(v||'').toLowerCase().includes(x))));
}
function v532Summary(items){return '<div class="v532-summary">'+items.map(([name,value])=>'<div><small>'+clean(name)+'</small><b>'+clean(value)+'</b></div>').join('')+'</div>';}
function v532Grid(head,rows,footer='',cls=''){return '<div class="v532-scroll '+cls+'" tabindex="0"><table class="v532-sheet"><thead><tr>'+head.map(([v,c])=>'<th scope="col" class="'+(c||'')+'">'+clean(v)+'</th>').join('')+'</tr></thead><tbody>'+rows+'</tbody>'+(footer?'<tfoot><tr>'+footer+'</tr></tfoot>':'')+'</table></div>';}
function v532Identity(r,click=false){
 return '<td class="v532-frozen v532-roll">'+clean(r.code)+'</td><td class="v532-frozen v532-name">'+(click?'<button type="button" data-v532-farmer="'+Number(r.customer_id??r.id)+'">'+clean(r.name)+'</button>':'<b>'+clean(r.name)+'</b>')+'<small>'+clean(r.center_name||'')+'</small></td>';
}
function v532AgreementEditor(host,rows,paint,endpoint,reload,fields){
 const scope=ownerOfflineScope(),changes=new Map(),byId=new Map(rows.map(r=>[Number(r.customer_id??r.id),r]));
 const labels=v532FieldNames();let invalid=false;
 const e={host,changes,dirty:false,busy:false,canSave:()=>changes.size>0&&!invalid&&!e.busy,
  reset(){if(v532Editor===e)v532Editor=null;window.DairyAIEntryKeys?.close(true);if(host.isConnected){host.querySelectorAll('[data-v532-field]').forEach(el=>el.readOnly=true);}},
  async save(continuation){
   if(!e.canSave())return;e.busy=true;sync();
   const req=[...changes].map(([id,values])=>({customer_id:id,expected:byId.get(id).settings.expected,...values}));
   try{await api(endpoint,'PUT',{changes:req},{fresh:true,persist:false});if(!host.isConnected||scope!==ownerOfflineScope())return;
    e.dirty=false;changes.clear();if(v532Editor===e)v532Editor=null;window.DairyAIEntryKeys?.close(true);toast(t('बदल जतन झाले','Changes saved'));if(continuation)continuation();else await reload();
   }catch(err){if(host.isConnected){const status=host.querySelector('[data-v532-status]');if(status)status.textContent=err.message;}}
   finally{e.busy=false;if(host.isConnected&&v532Editor===e)sync(false);}
  },
  cell(r,key){
   const opt=r.settings,id=Number(r.customer_id??r.id);
   if(!opt)return '<td>—</td>';
   const raw=changes.get(id)?.[key]??opt.values[key],allow=opt.allowed.includes(key);
   const display=key==='annual_interest_rate'?(opt.interest_basis==='PER_TERM'&&raw==null?(opt.interest_rate==null?t('मिश्र दर','Mixed rates'):v532Format(opt.interest_rate,4)+'% / '+t('बिल','term')):'—'):raw==null?'—':v532Money(raw);
   if(!allow)return '<td>'+clean(key==='annual_interest_rate'&&raw!=null?v532Format(raw,4)+'%':display)+'</td>';
   const value=raw==null?'':String(Number(raw));
   return '<td class="v532-edit-cell"><input data-v532-field="'+key+'" data-v532-id="'+id+'" inputmode="decimal" type="text" autocomplete="off" aria-label="'+clean(r.name+' · '+labels[key])+'" value="'+clean(changes.get(id)?.[key]??value)+'" placeholder="'+clean(key==='annual_interest_rate'&&raw==null?display:'')+'"></td>';
  },
  bind(){
   const sheet=host.querySelector('.v532-scroll');if(!sheet)return;
   const controls=v532BindGrid(sheet,{save:()=>void e.save()});
   host.onkeydown=ev=>{if(!ev.defaultPrevented&&(ev.ctrlKey||ev.metaKey)&&ev.key.toLowerCase()==='s'){ev.preventDefault();void e.save();}};
   sheet.oninput=ev=>{
    const el=ev.target;if(!el.matches('[data-v532-field]'))return;
    const id=Number(el.dataset.v532Id),k=el.dataset.v532Field,r=byId.get(id),raw=el.value,old=r.settings.values[k],edit=changes.get(id)||{};
    if(raw===''&&old==null||raw!==''&&Number(raw)===Number(old)&&old!=null)delete edit[k];else edit[k]=raw;
    if(Object.keys(edit).length)changes.set(id,edit);else changes.delete(id);sync();
   };
   const save=host.querySelector('[data-v532-save]'),cancel=host.querySelector('[data-v532-cancel]');
   if(save)save.onclick=()=>void e.save();
   if(cancel)cancel.onclick=()=>{if(!v531GuardNavigation(()=>{void reload();})){e.reset();void reload();}};
   sync();return controls;
  }
 };
 function sync(updateStatus=true){
  invalid=[...changes].some(([id,c])=>Object.entries(c).some(([key,v])=>v===''||!/^[-]?\d{1,12}(?:\.\d{1,4})?$/.test(v)||!Number.isFinite(Number(v))||(key!=='difference'&&Number(v)<0)||(['annual_interest_rate','anamat'].includes(key)&&Number(v)>100)||(key==='difference'&&Math.abs(Number(v))>100)||(key==='installment_total'&&(!/^\d{1,10}(?:\.\d{1,2})?$/.test(v)))||(['anamat','difference'].includes(key)&&!/^-?\d{1,3}(?:\.\d{1,3})?$/.test(v))));
  e.dirty=changes.size>0;
  const save=host.querySelector('[data-v532-save]');if(save)save.disabled=!e.canSave();
  const status=host.querySelector('[data-v532-status]');if(updateStatus&&status)status.textContent=invalid?t('मूल्य तपासा','Check values'):e.dirty?t('बदल बाकी','Unsaved changes')+' · '+changes.size:'';
  host.querySelectorAll('[data-v532-field]').forEach(el=>el.disabled=e.busy);
 }
 v532Editor=e;return e;
}
function v532AgreementButtons(editing,allowed){
 return editing?'<button type="button" class="btn outline" data-v532-cancel>'+t('रद्द करा','Cancel')+'</button><button type="button" class="btn primary" data-v532-save disabled>'+t('बदल जतन करा','Save changes')+'</button>':allowed?'<button type="button" class="btn outline" data-v532-edit>'+dairyNavIcon('pencil')+' Edit</button>':'';
}
async function v532FarmerEdit(){
 if(state.session?.role!=='OWNER')return;
 const scope=ownerOfflineScope(),view=$('#view'),marker=view.firstElementChild;
 const active=()=>state.page==='customers'&&scope===ownerOfflineScope()&&view.firstElementChild===marker;
 const status=$('#farmerRegisterStatus');if(status)status.textContent=t('माहिती येत आहे…','Loading…');
 let data,rows=[],offset=0,columns=null;
 do{data=await api('/api/v3/owner/farmer-register?'+qs({compact:true,edit_values:true,offset,limit:250}),'GET',null,{fresh:true,persist:false});if(!active())return;rows.push(...data.rows);columns=data.rule_columns||columns||[];offset=data.next_offset;}while(offset!=null);
 const idMap={anamat:'anamat',difference:'difference',interest:'annual_interest_rate',advance:'installment_total'};
 const labels=v532FieldNames(),visible=columns.filter(c=>!c.mobile_only),fields=visible.map(c=>idMap[c.key]).filter(Boolean);
 view.innerHTML='<section class="v532-workspace" id="v532FarmerSheet"><div class="v532-toolbar"><b>'+rows.length+' '+t('शेतकरी','Farmers')+'</b><div class="v532-tools"><span id="v532EditorButtons"></span></div></div><div class="v532-toolbar"><input id="v532FarmerSearch" type="search" placeholder="'+t('रोल / नाव / केंद्र शोधा','Roll / name / centre')+'" value="'+clean(farmerRegister.q)+'"><select id="v532FarmerCenter"><option value="">'+t('सर्व केंद्रे','All centres')+'</option>'+state.centers.map(c=>'<option value="'+c.id+'" '+(String(c.id)===farmerRegister.center?'selected':'')+'>'+clean(c.name)+'</option>').join('')+'</select><span data-v532-status role="status"></span></div><div id="v532FarmerGrid"></div></section>';
 const host=$('#v532FarmerSheet'),grid=$('#v532FarmerGrid'),tools=$('#v532EditorButtons'),search=$('#v532FarmerSearch'),center=$('#v532FarmerCenter');
 const reload=()=>go('customers');
 function paint(e){
  if(!e){void reload();return;}
  const filtered=rows.filter(r=>v532Filter(r,search.value,center.value));
  tools.innerHTML=v532AgreementButtons(true,true);
  const headers=[[t('रोल','Roll'),'v532-frozen v532-roll'],[t('शेतकरी','Farmer'),'v532-frozen v532-name'],...visible.map(c=>[labels[idMap[c.key]]||c.label,''])];
  grid.innerHTML=v532Grid(headers,filtered.map(r=>'<tr>'+v532Identity(r)+visible.map(c=>idMap[c.key]?e.cell(r,idMap[c.key]):'<td>'+clean(r.rule_values?.[c.key]??'—')+'</td>').join('')+'</tr>').join(''),'','v532-directory-edit');
  e.bind();
 }
 const e=v532AgreementEditor(host,rows,paint,'/api/v3/owner/farmer-register/agreements',reload,fields);
 search.oninput=()=>paint(e);center.onchange=()=>paint(e);
 paint(e);host.querySelector('[data-v532-field]')?.focus();
}

async function customersPage(){
 const scope=ownerOfflineScope();
 const current=()=>state.page==='customers'&&ownerOfflineScope()===scope;

 // OPERATOR retains the original restricted management view. The complete
 // bank-aware register is OWNER/MANAGER only, enforced by the backend.
 if(!['OWNER','MANAGER'].includes(state.session?.role)){
  await refreshCustomers();if(!current())return;const items=state.customers;
  $('#view').innerHTML=`<div class="sectionline"><span class="small-muted">${t('शेतकऱ्यांची यादी','Farmers')}</span>${btn('＋ '+t('शेतकरी जोडा','Add farmer'),'newCustomer','primary')}</div>${panel(t('शेतकरी','Farmers'),`<div class="filterbar"><input class="search" id="customerSearch" placeholder="${t('नाव किंवा क्रमांक शोधा','Find name or roll')}"></div><div id="customerList">${customersTable(items)}</div>`)}`;
  $('#customerSearch').oninput=()=>{$('#customerList').innerHTML=customersTable(items.filter(x=>farmerDirectoryMatch(x,value('customerSearch'))))};
  return;
 }
 let centers=[];try{centers=(await api('/api/v3/centers')).centers||[];}catch{}
 if(!current())return;state.centers=centers;farmerRegister.ruleColumns=null;
 $('#view').innerHTML=`<div class="farmer-register-page">

 <section class="panel farmer-register-panel"><div class="directory-compact-head"><div class="directory-count small-muted" id="farmerRegisterCount"></div><div class="v532-tools">${state.session?.role==='OWNER'?'<button type="button" class="btn outline" id="v532FarmerEdit">'+dairyNavIcon('pencil')+' Edit</button>':''}${btn(dairyNavIcon('plus')+t('शेतकरी जोडा','Add farmer'),'newCustomer','primary v470-add-farmer')}</div></div>
 <div class="farmer-register-toolbar compact-directory-tools"><label class="directory-search"><input id="customerSearch" type="search" placeholder="${t('रोल / नाव / केंद्र शोधा','Roll / name / centre')}" value="${clean(farmerRegister.q)}" autocomplete="off"></label><label class="directory-centre"><select id="farmerRegisterCenter" aria-label="${t('केंद्र','Centre')}"><option value="">${t('सर्व केंद्रे','All centers')}</option>${state.centers.map(c=>`<option value="${c.id}" ${String(c.id)===farmerRegister.center?'selected':''}>${clean(c.name)}</option>`).join('')}</select></label></div>
 <div id="farmerRegisterStatus" role="status" class="small-muted"></div>
 <div class="farmer-register-scroll farmer-financial-register" tabindex="0" aria-label="${t('शेतकरी नोंदवही','Farmer register')}">
 <table class="farmer-register-table compact-directory-table"><colgroup><col class="v469-roll-col"><col class="farmer-name-col"><col class="v469-fin-col"><col class="v469-fin-col"><col class="v469-interest-col"><col class="v469-share-col"></colgroup><thead><tr>
 <th scope="col">${t('क्र.','Roll')}</th><th scope="col">${t('शेतकरी','Farmer')}</th><th scope="col" class="numeric">${t('अनामत','Savings')}<small>${t('₹/लि.','₹/L')}</small></th><th scope="col" class="numeric">${t('फरक','Difference')}<small>${t('₹/लि.','₹/L')}</small></th><th scope="col" class="numeric">${t('व्याज','Interest')}<small>${t('% / टर्म','% / term')}</small></th><th scope="col" class="v469-farmer-share" aria-label="${t('WhatsApp लिंक','WhatsApp link')}">${dairyNavIcon('send')}</th></tr></thead><tbody id="farmerRegisterBody"></tbody></table><div id="v523FarmerSentinel" aria-hidden="true" style="height:1px"></div></div>
 <div class="farmer-register-footer v471-pager"><button id="farmerRegisterPrev" class="btn outline" hidden>‹ ${t('मागे','Previous')}</button><button id="farmerRegisterMore" class="btn outline" hidden>${t('पुढे','Next')} ↓</button></div></section></div>`;
 if($('#v532FarmerEdit'))$('#v532FarmerEdit').onclick=()=>void run(v532FarmerEdit);
 let timer;$('#customerSearch').addEventListener('input',e=>{clearTimeout(timer);farmerRegister.q=e.target.value.trim();farmerRegister.next=null;timer=setTimeout(()=>loadFarmerRegister(),150)});
 $('#farmerRegisterCenter').onchange=e=>{farmerRegister.center=e.target.value;farmerRegister.next=null;loadFarmerRegister()};
 farmerRegister.bakshis='';
 $('#farmerRegisterMore').onclick=()=>loadFarmerRegister(true);
 const sc=$('.farmer-register-scroll'),sentinel=$('#v523FarmerSentinel');
 const more=()=>{if(current()&&sc.isConnected&&farmerRegister.next!=null&&!farmerRegister.loading)void loadFarmerRegister(true);};
 sc.addEventListener('scroll',()=>{if(sc.scrollHeight-sc.scrollTop-sc.clientHeight<220)more();},{passive:true});
 if(typeof IntersectionObserver!=='undefined'){const observer=new IntersectionObserver(items=>{if(!sentinel.isConnected){observer.disconnect();return;}if(items.some(x=>x.isIntersecting)&&(sc.scrollHeight-sc.scrollTop-sc.clientHeight<220||!(/auto|scroll/.test(getComputedStyle(sc).overflowY))))more();},{rootMargin:'160px'});observer.observe(sentinel);}
 $('#farmerRegisterPrev').onclick=()=>loadFarmerRegister(Math.max(0,(farmerRegister.offset||0)-7));
 $('#customerSearch').addEventListener('keydown',e=>{if(e.key==='ArrowDown'){$('.farmer-register-row')?.focus();e.preventDefault();}});
 $('.farmer-register-scroll').addEventListener('keydown',e=>{
  if(e.target.closest('td,th')){if(e.key==='Enter'&&!e.target.closest('button')){e.preventDefault();customerDetail(e.target.closest('tr').dataset.id);}return;}const rows=$$('.farmer-register-row');if(!rows.length)return;
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){
   e.preventDefault();const idx=rows.indexOf(document.activeElement);
   if(e.key==='ArrowDown'&&idx===rows.length-1&&farmerRegister.next!=null&&!farmerRegister.loading){void loadFarmerRegister(true).then(()=>$('.farmer-register-row[data-id="'+Number(rows.at(-1).dataset.id)+'"]')?.nextElementSibling?.focus());return;}rows[Math.min(rows.length-1,Math.max(0,idx+(e.key==='ArrowDown'?1:-1)))]?.focus();
  }else if(e.key==='Enter'){
   const row=document.activeElement.closest('.farmer-register-row');if(row&&document.activeElement===row){e.preventDefault();customerDetail(row.dataset.id)}
  }
 });
 await loadFarmerRegister();
}
function customersTable(list){return `<div class="desktop-table">${table([t('क्रमांक','Code'),t('नाव','Name'),t('गाव','Village'),t('खाते बाकी','Balance'),''],list.map(c=>`<tr class="clickable" data-action="customerDetail" data-id="${c.id}"><td class="namecell">${clean(c.code)}</td><td>${clean(c.name)}</td><td>${clean(c.village||'—')}</td><td class="numeric ${amountColor(c.balance)}">${money(c.balance)}</td><td>›</td></tr>`).join(''))}</div><div class="mobile-card-list">${list.map(c=>`<button class="record-card" data-action="customerDetail" data-id="${c.id}"><span><b>${clean(c.name)} · ${clean(c.code)}</b><small>${clean(c.village||'')}</small></span><span class="card-numbers"><strong>${money(c.balance)}</strong></span><span class="chevron">›</span></button>`).join('')||empty()}</div>`}
function farmerContact(el){
 const f=farmerRegister.rows.find(x=>x.id===Number(el.dataset.id));if(!f)return;
 state.contactFarmer=f.id;
 showModal(`${clean(f.code)} · ${clean(f.name)} · ${t('संपर्क','Contact')}`,
 `<div class="formgrid">${input('fcPhone',t('फोन','Phone'),f.phone||'','tel','maxlength="20"')}${input('fcWhatsapp',t('WhatsApp नंबर (वेगळा असल्यास)','WhatsApp number (if different)'),f.whatsapp_phone||'','tel','maxlength="20"')}${input('fcVillage',t('गाव','Village'),f.village||'','text','maxlength="100"')}</div><p class="small-muted">${t('मोबाईल आणि WhatsApp वेगवेगळे असू शकतात. आधीचे नोंदवलेले नंबर आपोआप बदलत नाहीत.','Phone and WhatsApp can differ.')}</p>`,btn(t('संपर्क जतन','Save contact'),'saveFarmerContact','primary'));
}
async function saveFarmerContact(){
 const id=state.contactFarmer;if(!id)return;
 await put(`/api/v3/owner/farmers/${id}/contact`,{phone:value('fcPhone'),whatsapp_phone:value('fcWhatsapp')||null,village:value('fcVillage')});
 closeModal();await loadFarmerRegister();toast(t('संपर्क जतन झाला','Contact saved'));
}
function payoutChoice(id,existing='BANK'){return select(id,t('पैसे देण्याची पद्धत','Payout method'),[['CASH',t('रोख रक्कम','Cash')],['BANK',t('बँकेत जमा','Bank transfer')]],existing)}
function farmerSections(prefix,basic,bank,financial,share=''){
 return `<div class="farmer-profile" data-farmer-profile="${prefix}"><nav class="farmer-profile-tabs" role="tablist">${[t('माहिती','Information'),t('बँक खाते','Bank account'),t('दर व कपात','Rates & deductions')].map((label,i)=>`<button type="button" role="tab" aria-selected="${i===0}" aria-controls="${prefix}Section${i}" data-profile-tab="${i}">${label}</button>`).join('')}</nav>${[basic,bank,financial].map((html,i)=>`<section id="${prefix}Section${i}" role="tabpanel" class="profile-section" ${i?'hidden':''}>${i===0?share:''}${html}</section>`).join('')}</div>`;
}
// Only the dairy-selected basic controls are visible. Legacy financial values
// stay in the form unchanged, even when a rule is not selected for display.
function v489CompactFarmerRules(prefix,farmerId){
 const section=$('#'+prefix+'Section2'),basic=$('#'+prefix+'Section0');if(!section||!basic||state.session?.role!=='OWNER')return;
 const tab=$('#dialog [data-profile-tab="2"]');if(tab)tab.textContent=t('कपात','Deductions');
 const edit=prefix==='edit',p=edit?'fe':'c';
 const category=$('#'+p+'Category')?.closest('.field');if(category)basic.querySelector('.formgrid')?.append(category);
 const host=document.createElement('div');host.id='v489FarmerTypes';host.className='v490-profile-rules';section.append(host);
 const mapping={anamat:[p+'Bachat'],interest:[p+'Interest'],difference:[edit?'farmerDifferenceRate':'cDifference'],bonus:[p+'Bakshis'],quantity:[p+'GhasaraBase',p+'GhasaraDeduction']};
 const identify=id=>$('#'+id)?.closest('.v472-bakshis-mode,.v469-ghasara,.field');
 const hide=id=>{const el=$('#'+id);const node=el?.closest('.v478-anamat-start,.v469-effective-row,.field')||el;if(node)node.hidden=true;};
 hide(p+'Effective');hide('feAnamatStart');
 if($('#feAnamatStart'))$('#feAnamatStart').value='NEXT';
 section.querySelectorAll('.v469-scheduled-rule,.v478-anamat-start,.v469-effective-row').forEach(el=>el.hidden=true);
 host.textContent=t('कपात येत आहेत…','Loading deductions…');section.dataset.kapatLoading='true';
 void api(farmerId?'/api/v2/rules/farmers/'+farmerId:'/api/v2/rules/profile-options').then(data=>{
  if(!host.isConnected)return;
  const sp=('current' in (data.kapat||{})?data.kapat.current:data.kapat?.definition),chosen=new Set(sp?.enabled||Object.keys(data.basic_rules||{}));
  for(const [key,ids] of Object.entries(mapping))for(const id of ids){const node=identify(id);if(node)node.hidden=!chosen.has(key);}
  if(sp){
   const a=$('#'+p+'Bachat'),bonus=$('#'+p+'Bakshis');
   if(a&&chosen.has('anamat')&&!edit){a.value='0';}
   if(a&&data.farmer_current_anamat_rate!=null&&edit)a.value=data.farmer_current_anamat_rate;
   if(a)section.dataset.anamatInitial=a.value;
   if(edit&&a&&data.farmer_current_anamat_inherited)section.dataset.anamatInherited='true';
   if(a&&chosen.has('anamat'))a.addEventListener('input',()=>{section.dataset.anamatInherited='false';section.dataset.anamatChanged='true';});
   if(chosen.has('bonus')&&bonus){
    if(sp.bonus_mode!=='MANUAL'){
     const wrapper=identify(p+'Bakshis');wrapper.hidden=true;
     const row=document.createElement('div');row.className='br-example-row v490-auto-bonus';wrapper.after(row);
     const update=()=>{const deferred=sp.bonus_mode==='ALL_DEFERRED'||(sp.bonus_mode==='AUTO_ANAMAT'&&chosen.has('anamat')&&Number(a?.value)>0);row.innerHTML='<div><b>'+t('बक्षीस','Bonus')+'</b><small>'+money(sp.bonus_rate)+' / '+t('लि. · गाय दूध','L · cow milk')+'</small></div><span>'+clean(deferred?t('दिवाळीला','Diwali'):t('नियमित दूध दरात','In regular milk rate'))+'</span>';};update();a?.addEventListener('input',update);
     section.dataset.autoBonus='true';
    }else{
     const wrapper=identify(p+'Bakshis');wrapper.querySelectorAll('small,.v483-bonus-setup').forEach(el=>el.remove());
     wrapper.insertAdjacentHTML('beforeend','<small>'+money(sp.bonus_rate)+' / '+t('लि.','L')+'</small>');
    }
   }
   section.dataset.managed='true';section.dataset.enabled=sp.enabled.join(',');
  }
  const interest=identify(p+'Interest'),info=data.term_kapat?.dairy_interest||data.kapat?.interest_current,terms=data.term_kapat||{};
  if(interest){
   interest.hidden=!chosen.has('interest');
   if(chosen.has('interest')){
    const field=$('#'+p+'Interest');const oldRates=edit&&!terms.use_dairy_interest&&terms.annual_interest_rate==null?(terms.legacy_term_rates||[]):[];const annual=edit?(terms.annual_interest_rate??(!oldRates.length&&info?.basis==='ANNUAL'?info.rate:'')):'';
    field.value=annual;field.min='0';field.max='100';field.step='0.0001';field.placeholder=t('वार्षिक दर','Annual rate');
    interest.querySelector('label').textContent=t('अॅडव्हान्स व्याज % / वर्ष','Advance interest % / year');
    section.dataset.interestInitial=String(annual);
    // A legacy per-term agreement has no unique annual equivalent. Do not
    // reinterpret its number as an annual rate on a cosmetic UI change.
    if(oldRates.length||info?.basis!=='ANNUAL'){
     const note=document.createElement('small');note.className='small-muted';
     note.textContent=oldRates.length?t('जुना करार','Existing agreement')+': '+oldRates.join(', ')+'% / '+t('बिल · वार्षिक बदल भरू शकता','term · enter an annual rate to replace'):t('जुना प्रति-बिल करार कायम; बदल केल्यास वार्षिक दर लागू.','Legacy per-term agreement retained until changed to an annual rate.');
     interest.append(note);
    }
    field.addEventListener('input',()=>section.dataset.interestReset=String(field.value===''));

   }
  }
  if(edit){
   const a=$('#'+p+'Bachat');if(a&&section.dataset.anamatInitial===undefined){if(data.farmer_current_anamat_rate!=null)a.value=data.farmer_current_anamat_rate;section.dataset.anamatInitial=a.value;}
   if(chosen.has('advance')){
    const row=document.createElement('div');row.className='field v499-installment';row.innerHTML=input('feInstallment',t('अॅडव्हान्स हप्ता ₹ / बिल','Advance instalment ₹ / bill'),terms.installment_total??'0','number','min="0" step="0.01" inputmode="decimal"')+'<small>'+t('अॅडव्हान्स बाकी','Outstanding advance')+' '+money(terms.outstanding||0)+'</small>';
    const grid=section.querySelector('.formgrid');(grid||section).append(row);section.dataset.installmentInitial=value('feInstallment');
   }
   if(terms.difference!=null&&$('#farmerDifferenceRate')){$('#farmerDifferenceRate').value=terms.difference;state.farmerDifferenceInitial=terms.difference;}
   if(terms.ghasara&&$('#feGhasaraBase')){$('#feGhasaraBase').value=terms.ghasara.base_litres;$('#feGhasaraDeduction').value=terms.ghasara.deduction_litres;section.dataset.ghasaraInitial=JSON.stringify(terms.ghasara);}
  }
  if(!sp){const wrapper=identify(p+'Bakshis');if(wrapper)wrapper.hidden=true;section.dataset.autoBonus='true';}
  const ruleDay=data.open_start;
  const effectiveRules=new Map();for(const r of (data.rules||[]).filter(r=>r.status==='ACTIVE'&&r.effective_from<=ruleDay).sort((a,b)=>a.effective_from.localeCompare(b.effective_from)||a.revision-b.revision))effectiveRules.set(r.rule_key,r);
  if([...effectiveRules.values()].some(r=>r.definition.enabled&&r.definition.kind==='RATE')&&!sp?.enabled.includes('bonus')){const node=identify(p+'Bakshis');if(node)node.hidden=true;section.dataset.autoBonus='true';}
  const note=document.createElement('small');note.className='small-muted v490-next-term';note.textContent=t('बदल चालू उघड्या बिलापासून लागू. अंतिम बिले बदलणार नाहीत.','Changes apply to the current open bill. Finalized bills remain unchanged.');section.append(note);
  section.classList.add('v499-kapat');
  const grid=section.querySelector('.v469-rates-grid')||section.querySelector('.formgrid');
  if(grid){
   for(const id of [p+'Bachat',edit?'farmerDifferenceRate':'cDifference',p+'Interest','feInstallment']){
    const node=identify(id);if(node&&grid.contains(node)){const direct=node.closest('.v499-installment')||node;grid.append(direct);}
   }
   const bonus=grid.querySelector('.v490-auto-bonus');if(bonus)section.querySelector('.v469-ghasara')?.after(bonus);
  }
  void window.DairyAIRules.farmer(host,{api,farmerId,embedded:true,data});section.dataset.kapatLoading='false';
 }).catch(e=>{if(host.isConnected){host.textContent=e.message;section.dataset.kapatLoading='error';}});
}
function selectFarmerSection(index){
 const profile=$('#dialog [data-farmer-profile]');if(!profile)return;
 const tab=profile.querySelector(`[data-profile-tab="${index}"]`);if(!tab||tab.disabled)return;
 profile.querySelectorAll('[data-profile-tab]').forEach(b=>b.setAttribute('aria-selected',String(b===tab)));
 profile.querySelectorAll('[role=tabpanel]').forEach((p,i)=>p.hidden=i!==Number(index));
 $('#dialog').scrollTop=0;
}
function bakshisChoices(id,mode,rate,effectiveDate=null,preferenceDate=null){
 const configured=Number(rate)>0;
 return `<div class="v483-bakshis-choice" role="group" aria-labelledby="${id}Label"><div class="v483-bonus-head"><b id="${id}Label">${t('बक्षीस वाटप','Bonus payment')}</b><span class="v483-bonus-rate ${configured?'':'unset'}">${configured?money(rate)+' / '+t('लि.','L'):t('दर सेट नाही','Rate not set')}</span></div><input type="hidden" id="${id}" value="${clean(mode||'NONE')}">
  <div class="v483-bonus-options">${[['IMMEDIATE',t('नियमित बिल','Regular bill'),t('दूध दरात समाविष्ट','Included in milk rate')],['DEFERRED',t('दिवाळीला','At Diwali'),t('दिवाळीला स्वतंत्र वाटप','Separate Diwali payout')],['NONE',t('लागू नाही','Not applicable'),t('मूळ दूध दर','Base milk rate')]].map(([m,label,detail])=>`<label class="v483-bonus-option ${(mode||'NONE')===m?'is-selected':''}"><input type="checkbox" data-bakshis-choice="${id}" value="${m}" ${(mode||'NONE')===m?'checked':''}><span><b>${label}</b><small>${detail}</small></span></label>`).join('')}</div>
  <small>${t('एकच पर्याय निवडा.','Choose one option.')}</small>
  ${configured&&effectiveDate&&effectiveDate>today()?`<small>${t('दर लागू तारीख','Rate effective from')}: ${clean(effectiveDate)}</small>`:''}
  ${preferenceDate?`<small>${t('नियम लागू तारीख','Preference from')}: ${clean(preferenceDate)}</small>`:''}
  ${!configured?`<div class="v483-bonus-setup"><small>${t('पर्याय जतन होईल. दर ठरवल्यावर लागू होईल.','Save the preference now; the premium applies once configured.')}</small><button type="button" class="v483-bonus-link" data-action="openBakshisSettings">${t('दर सेट करा','Set rate')} ${dairyNavIcon('chevron-right')}</button></div>`:''}</div>`;
}
function compactProfileBakshis(id,mode,rate,effectiveDate=null,preferenceDate=null){
 const configured=Number(rate)>0;
 return select(id,t('बक्षीस प्रकार','Bonus type'),[['IMMEDIATE',t('नियमित बिल','Regular bill')],['DEFERRED',t('दिवाळीला','Diwali')],['NONE',t('लागू नाही','Not applicable')]],mode||'NONE')+
 `<small class="small-muted">${configured?money(rate)+' / '+t('लि.','L'):t('दर सेट नाही','Rate not set')}${effectiveDate&&effectiveDate>today()?' · '+clean(effectiveDate):''}${preferenceDate?' · '+clean(preferenceDate):''}</small>`;
}
function bindBakshisChoice(id){
 const input=$('#'+id);if(!input)return;
 const choices=$$('[data-bakshis-choice="'+id+'"]');
 choices.forEach(box=>box.onchange=()=>{if(box.checked)choices.forEach(other=>{if(other!==box)other.checked=false;});if(!choices.some(b=>b.checked))choices.find(b=>b.value==='NONE').checked=true;input.value=choices.find(b=>b.checked)?.value||'NONE';choices.forEach(b=>b.closest('label')?.classList.toggle('is-selected',b.checked));});
}
async function openBakshisSettings(){
 if($('#dialog [data-farmer-profile]')?.dataset.dirty==='true'){
  toast(t('आधी शेतकऱ्याचे बदल जतन करा, नंतर दर सेट करा.','Save the farmer changes first, then configure the rate.'),true);return;
 }
 closeModal();await go('rebates');const details=$('.v472-bakshis-panel details');if(details){details.open=true;details.scrollIntoView({block:'start'});}
}
function bindFarmerSections(payoutId,phoneId,whatsappId){
 const profile=$('#dialog [data-farmer-profile]');if(!profile)return;
 profile.addEventListener('input',()=>profile.dataset.dirty='true');profile.addEventListener('change',()=>profile.dataset.dirty='true');
 $('#dialog').classList.add('farmer-profile-dialog');
 profile.querySelectorAll('[data-profile-tab]').forEach(b=>b.onclick=()=>selectFarmerSection(Number(b.dataset.profileTab)));
 const payout=$('#'+payoutId),phone=$('#'+phoneId),wa=$('#'+whatsappId);
 payout.closest('.field')?.classList.add('v475-payout-field');
 const updateBank=()=>{const tab=profile.querySelector('[data-profile-tab="1"]');tab.disabled=payout.value==='CASH';if(tab.disabled&&tab.getAttribute('aria-selected')==='true')selectFarmerSection(0);};
 payout.addEventListener('change',updateBank);updateBank();
 const field=wa.closest('.field');
 const details=document.createElement('details');details.className='v469-whatsapp-extra';
 const summary=document.createElement('summary');summary.textContent=t('वेगळा WhatsApp नंबर','Different WhatsApp number');
 details.append(summary);field.before(details);details.append(field);
 if(wa.value&&wa.value!==phone.value)details.open=true;
 const share=profile.querySelector('[data-action="shareAccount"]');
 if(share){const phoneField=phone.closest('.field');const wrap=document.createElement('div');wrap.className='v469-phone-share';phoneField.before(wrap);wrap.append(phoneField,share);}

}
function profileFocus(id){
 // Canonical branch inputs stay private to the form; errors focus the visible picker.
 const branch=id.match(/^(newBank|editBank)(Bank|Branch|Ifsc)$/);
 if(branch)id=branch[1]+'BankQuery';
 const el=$('#'+id),section=el?.closest?.('[role=tabpanel]');
 if(section)selectFarmerSection(Number(section.id.slice(-1)));
 for(let parent=el?.parentElement;parent;parent=parent.parentElement)
  if(parent.tagName==='DETAILS')parent.open=true;
 const editor=el?.closest?.('[data-bank-account-editor],[data-bank-holder-editor]');
 if(editor){editor.hidden=false;const bank=editor.closest('[data-profile-bank]');if(editor.hasAttribute('data-bank-account-editor')&&bank)bank.querySelector('[data-bank-mask]').hidden=true;}
 el?.focus();el?.scrollIntoView?.({block:'nearest'});
}
function ensureProfileBankSelection(prefix){
 const host=$('#'+prefix+'Picker');
 if(!host)return;
 if(host.dataset.draftOpen==='true'){
  profileFocus(prefix+'DraftBank');
  throw Error(t('नवीन शाखा निवडा किंवा रद्द करा','Select or cancel the new branch'));
 }
 if(host.dataset.searchPending==='true'){
  profileFocus(prefix+'BankQuery');
  throw Error(t('शाखा निवडा किंवा शोध रद्द करा','Select a branch or cancel the search'));
 }
}
function validateProfileBank(prefix,required){
 ensureProfileBankSelection(prefix);
 const normalize=v=>v.replace(/[ -]/g,'').trim().toUpperCase();
 if(['newBank','editBank'].includes(prefix)&&(!value(prefix+'Bank').trim()||!value(prefix+'Branch').trim())){profileFocus(prefix+'BankQuery');throw Error(t('बँक व शाखा निवडा किंवा नवीन जोडा','Select or add a bank and branch'));}
 const number=normalize(value(prefix+'Number')),confirmation=normalize(value(prefix+'Confirm'));
 if(!required&&!number&&!confirmation)return null;
 if(!/^[A-Z0-9]{6,24}$/.test(number)){profileFocus(prefix+'Number');throw Error(t('खाते क्रमांक ६–२४ अक्षरे किंवा अंक असावा','Account number must be 6–24 letters or digits'));}
 if(!confirmation||number!==confirmation){profileFocus(prefix+'Number');throw Error(t('खाते क्रमांक व पुष्टी जुळणे आवश्यक','Enter matching account numbers'));}
 try{validateBankIfsc(prefix)}catch(e){profileFocus(prefix+'Ifsc');throw e;}
 if(!value(prefix+'Name').trim()){profileFocus(prefix+'Name');throw Error(t('खातेदाराचे नाव भरा','Enter beneficiary name'));}
 return readBankFields(prefix);
}
function profileEffectiveField(id){
 return `<div class="v469-effective-row">${input(id,t('लागू तारीख','Effective date'),'','date',`min="${today()}"`)}<small>${t('रिकामे = आपोआप','Blank = automatic')}</small></div>`;
}
function ghasaraFields(prefix,g={}){
 return `<div class="v469-ghasara"><h3>${t('लिटर घट','Litre deduction')}</h3><div class="formgrid">
 ${input(prefix+'GhasaraBase',t('प्रति (लिटर)','Per litres'),g.base_litres||'100','number','min="0.001" step="0.001"')}
 ${input(prefix+'GhasaraDeduction',t('घट (लिटर)','Deduct litres'),g.enabled?g.deduction_litres:'0','number','min="0" step="0.001"')}</div></div>`;
}
function readGhasaraFields(prefix,old={}){
 if(!$('#'+prefix+'GhasaraDeduction'))return null;
 const raw=value(prefix+'GhasaraDeduction'),base=value(prefix+'GhasaraBase')||'100',deduction=raw===''?'0':raw;
 const enabled=Number(deduction)>0;
 if(!Number.isFinite(Number(deduction))||Number(deduction)<0||(enabled&&(!(Number(base)>0)||Number(deduction)>=Number(base)))){profileFocus(prefix+'GhasaraDeduction');throw Error(t('घट मूळ लिटरपेक्षा कमी असावी','Deduction must be nonnegative and smaller than base litres'));}
 if(enabled===Boolean(old?.enabled)&&(!enabled||(Number(base)===Number(old?.base_litres)&&Number(deduction)===Number(old?.deduction_litres))))return null;
 return {enabled,base_litres:enabled?base:(old?.base_litres||'100'),deduction_litres:enabled?deduction:'0'};
}
function readProfileDifference(id,dateId,old='0'){
 if(!$('#'+id))return null;
 const raw=value(id),amount=raw===''?'0':raw;
 if(!Number.isFinite(Number(amount))||Math.abs(Number(amount))>100){profileFocus(id);throw Error(t('योग्य फरक भरा','Enter a valid difference'));}
 if(Number(amount)===Number(old||0))return null;
 const date=value(dateId);
 return {per_litre:amount,...(date?{effective_from:date}:{})};
}
function customerDialog(){if(typeof v532Editor!=='undefined'&&v532Editor?.host.isConnected&&v531GuardNavigation(()=>customerDialog()))return;
 const basic=`<div class="formgrid">${select('cCenter',t('दूध संकलन केंद्र','Collection centre'),[['',t('केंद्र निवडा','Select centre')],...state.centers.map(c=>[c.id,c.name]),['new',t('＋ नवीन केंद्र जोडा','＋ New centre')]],state.centers.length===1?state.centers[0].id:state.centers.length?'':'new')}<div id="cCentreDraft" class="v469-centre-draft" hidden>${input('cNewCenterName',t('केंद्राचे नाव','Centre name'),'','text','maxlength="120"')}</div><div class="field"><label>${t('शेतकरी रोल क्रमांक','Farmer roll number')}</label><div id="cRollPreview" class="notice" aria-live="polite">${t('केंद्र निवडल्यावर क्रमांक दिसेल','Select centre to see the next roll')}</div></div>${input('cName',t('पूर्ण नाव','Full name'),'','','required autofocus autocomplete="off" data-marathi-suggestions="off"')}${input('cPhone',t('मोबाईल (१० अंक)','Mobile (10 digits)'),'','tel','required pattern="[6-9][0-9]{9}" maxlength="10" inputmode="numeric" data-marathi-phonetic="off"')}${input('cVillage',t('गाव','Village'))} ${input('cWhatsapp',t('WhatsApp फोन (ऐच्छिक)','WhatsApp phone (optional)'),'','tel','maxlength="20"')}
 ${payoutChoice('cPayout')}</div>
`+ `<details class="profile-more"><summary>${t('अधिक माहिती','Additional information')}</summary><div class="formgrid"> ${input('cGovernmentId',t('शासकीय Farmer ID','Government Farmer ID'))}
 ${input('cCowIds',t('Cow IDs (असल्यास, स्वल्पविरामाने वेगळे)','Official Cow IDs (if available)'))}
 ${input('cPan',t('PAN (ऐच्छिक, सुरक्षित)','PAN (optional)'),'','text','maxlength="10" autocapitalize="characters" autocomplete="off"')}
 ${input('cAadhaar',t('आधार क्रमांक (ऐच्छिक, १२ अंक)','Aadhaar (optional, 12 digits)'),'','text','maxlength="14" inputmode="numeric" autocomplete="off" data-marathi-phonetic="off" placeholder="१२ अंक"')}
 <label class="farmer-aadhaar-consent"><input id="cAadhaarConsent" type="checkbox"> ${t('शेतकऱ्याने ऐच्छिक आधार साठवण्यास संमती दिली आहे','Farmer consents to optional Aadhaar storage')}</label>
</div></details>`;
 const bank=profileBankFields('newBank');
 const financial=`<div class="formgrid v469-rates-grid">
 ${select('cCategory',t('दूध / बचत वर्ग','Milk savings category'),[['COW1',t('गाय','Cow')],['BUFFALO',t('म्हैस','Buffalo')]],'COW1')}
 ${input('cBachat',t('अनामत (बचत) ₹/लिटर','Anamat / savings per litre'),'0','number','min="0" max="100" step="0.001"')}${state.session?.role==='OWNER'?'<div id="cBakshisSlot" class="v472-bakshis-mode">'+compactProfileBakshis('cBakshis','NONE',null)+'</div>':''}
 ${input('cInterest',t('अॅडव्हान्स व्याज % / टर्म','Advance interest % per term'),'','number',`min="0" max="100" step="0.0001" placeholder="${t('डेअरीचा दर','Dairy rate')}"`)}
${state.session?.role==='OWNER'?input('cDifference',t('फरक ₹/लि.','Difference ₹/L'),'0','number','min="-100" max="100" step="0.0001"'):''}
</div>${state.session?.role==='OWNER'?ghasaraFields('c'):''}${profileEffectiveField('cEffective')}`;
 showModal(t('नवीन शेतकरी','Add farmer'),farmerSections('new',basic,bank,financial),btn(t('शेतकरी जतन करा','Save farmer'),'saveCustomer','primary'));
 bindFarmerSections('cPayout','cPhone','cWhatsapp');v489CompactFarmerRules('new',null);attachSavedBankPicker('newBank','cName');$('#cCenter').onchange=previewFarmerRoll;previewFarmerRoll();
 const bonusSlot=$('#cBakshisSlot');bindBakshisChoice('cBakshis');
 $('#cName')?.focus();
}
function togglePayoutBank(inputId,detailsId){const bank=$('#'+detailsId);if(bank){bank.hidden=value(inputId)==='CASH';if(bank.hidden)bank.open=false;}}

async function previewFarmerRoll(){const selected=value('cCenter'),host=$('#cRollPreview');if(!host)return;
 const draft=$('#cCentreDraft');if(draft){draft.hidden=selected!=='new';if(draft.hidden)$('#cNewCenterName').value='';}
 if(selected==='new'){host.textContent=t('जतन करताना रोल दिला जाईल','Roll will be assigned when saved');return;}
 if(!selected){host.textContent=t('प्रथम केंद्र निवडा','Select a centre first');return;}
 host.textContent=t('क्रमांक शोधत आहे…','Finding next roll…');
 try{const result=await api(`/api/v3/centers/${Number(selected)}/next-roll`);if(value('cCenter')===selected&&$('#cRollPreview'))host.textContent=`#${result.roll} · ${t('तात्पुरता','Provisional')}`;}
 catch(e){if(value('cCenter')===selected&&$('#cRollPreview'))host.textContent=t('जतन करताना रोल दिला जाईल','Roll will be assigned when saved');}}

function bankAccountFields(prefix,existing={}){return `<div class="formgrid" style="margin-top:13px">
 ${input(prefix+'Name',t('बँक खात्यावरील नाव','Account holder name'),existing.beneficiary_name||'','text','autocomplete="off" data-marathi-phonetic="on" data-marathi-suggestions="off"')}
 ${input(prefix+'Bank',t('बँकेचे नाव','Bank name'),existing.bank_name||'','text','autocomplete="off" data-marathi-phonetic="off" data-marathi-suggestions="off"')}
 ${input(prefix+'Branch',t('शाखा / गाव','Branch / village'),existing.branch_name||'','text','autocomplete="off" data-marathi-phonetic="off" data-marathi-suggestions="off"')}
 ${input(prefix+'Ifsc','IFSC',existing.ifsc||'','text','maxlength="11" autocapitalize="characters" autocomplete="off" data-marathi-phonetic="off" inputmode="text"')}
 ${input(prefix+'Number',t('खाते क्रमांक','Account number'),'','text','autocapitalize="characters" autocomplete="off" data-marathi-phonetic="off" inputmode="numeric"')}
 ${input(prefix+'Confirm',t('खाते क्रमांक पुन्हा लिहा','Confirm account number'),'','text','autocapitalize="characters" autocomplete="off" data-marathi-phonetic="off" inputmode="numeric"')}
 ${select(prefix+'Type',t('खात्याचा प्रकार','Account type'),[['',t('निवडा','Select')],['SAVINGS','Savings'],['CURRENT','Current']],existing.account_type||'')}
 ${prefix!=='bankDairy'?select(prefix+'PaymentMode',t('पेमेंट प्रकार','Payment mode'),[['NEFT','NEFT'],['FT','FT (bank transfer)'],['RTGS','RTGS']],existing.payment_mode||'NEFT'):''}
 </div><p class="small-muted">${t('खाते क्रमांक सुरक्षित साठवला जातो; फक्त शेवटचे चार अंक दाखवले जातात.','Account number is encrypted and only the last four digits are shown later.')}</p>`}
// Farmer-profile bank view uses the same canonical IDs and server payload as
// bankAccountFields; manual branch drafts have independent inputs.
function profileBankFields(prefix,existing={}){
 const configured=!!existing.configured||!!existing.masked_account;
 const bank=existing.bank_name||'',branch=existing.branch_name||'',ifsc=existing.ifsc||'';
 const title=[bank,branch].filter(Boolean).join(' — ')||ifsc;
 return `<div class="v468-profile-bank" data-profile-bank="${prefix}" data-configured="${configured}">
 <div id="${prefix}Picker" class="v468-bank-picker field" data-draft-open="false" data-search-pending="false">
 <label for="${prefix}BankQuery">${t('बँक व शाखा','Bank and branch')}</label>
 <div class="v468-bank-search"><input type="search" id="${prefix}BankQuery" value="${clean(title)}" autocomplete="off" data-marathi-phonetic="off" placeholder="${t('जतन केलेली बँक शोधा','Search saved banks')}" aria-controls="${prefix}BankOptions" aria-expanded="false"><button type="button" class="v468-bank-dropdown" data-bank-dropdown aria-label="${t('जतन केलेल्या शाखा','Saved branches')}">▾</button></div>
 <div id="${prefix}BankOptions" class="v466-bank-options" role="group" aria-label="${t('जतन केलेल्या बँका','Saved banks')}" hidden></div>
 <button type="button" class="v468-bank-link" data-bank-cancel-search hidden>${t('शोध रद्द करा','Cancel search')}</button>
 <input type="hidden" id="${prefix}Bank" value="${clean(bank)}"><input type="hidden" id="${prefix}Branch" value="${clean(branch)}"><input type="hidden" id="${prefix}Ifsc" value="${clean(ifsc)}">
 <div class="v468-bank-ifsc" data-bank-ifsc-card ${ifsc?'':'hidden'}><span>IFSC <b data-bank-ifsc>${clean(ifsc)}</b></span><small data-bank-branch-status>${t('जतन केलेली शाखा','Saved branch')}</small></div>
 <button type="button" class="v468-bank-link" data-bank-add>${t('＋ नवीन बँक / शाखा','＋ New bank / branch')}</button>
 <div data-bank-draft class="v468-bank-draft" hidden>
 <div class="v468-bank-row"><h3>${t('नवीन बँक / शाखा','New bank / branch')}</h3><button type="button" class="v468-bank-link" data-bank-cancel-draft>${t('← परत','← Back')}</button></div>
 <div class="formgrid">
 ${input(prefix+'DraftBank',t('बँकेचे नाव','Bank name'),'','text','autocomplete="off" data-marathi-phonetic="off" data-marathi-suggestions="off" maxlength="120"')}
 ${input(prefix+'DraftBranch',t('शाखा / गाव','Branch / village'),'','text','autocomplete="off" data-marathi-phonetic="off" data-marathi-suggestions="off" maxlength="120"')}
 ${input(prefix+'DraftIfsc','IFSC','','text','maxlength="11" autocapitalize="characters" autocomplete="off" data-marathi-phonetic="off"')}
 </div><p class="v468-bank-error" data-bank-draft-error role="alert" hidden></p>
 <div class="v468-bank-row"><button type="button" class="btn outline" data-bank-cancel-draft>${t('रद्द करा','Cancel')}</button><button type="button" class="btn primary" data-bank-select-draft>${t('शाखा निवडा','Select branch')}</button></div>
 </div>
 </div>
 <div class="v468-bank-divider" data-bank-account>
 <div data-bank-mask class="v468-bank-mask" ${configured?'':'hidden'}><span><small>${t('खाते क्रमांक','Account number')}</small><b>${clean(existing.masked_account||t('जतन केलेले खाते','Saved account'))}</b></span><button type="button" class="v468-bank-link" data-bank-change-account>${t('खाते बदला','Change account')}</button></div>
 <div data-bank-account-editor ${configured?'hidden':''}>
 <div class="v468-bank-row"><h3>${t('खाते क्रमांक','Account number')}</h3>${configured?`<button type="button" class="v468-bank-link" data-bank-cancel-account>${t('रद्द करा','Cancel')}</button>`:''}</div>
 <div class="formgrid">
 ${input(prefix+'Number',t('खाते क्रमांक','Account number'),'','text','autocapitalize="characters" autocomplete="off" data-marathi-phonetic="off" inputmode="numeric"')}
 ${input(prefix+'Confirm',t('खाते क्रमांक पुन्हा लिहा','Confirm account number'),'','text','autocapitalize="characters" autocomplete="off" data-marathi-phonetic="off" inputmode="numeric"')}
 </div></div>
 <div class="v468-bank-row v468-bank-holder"><span>${t('खातेदार','Account holder')}: <b data-bank-holder-text>${clean(existing.beneficiary_name||'—')}</b></span><button type="button" class="v468-bank-link" data-bank-change-holder>${t('बदला','Change')}</button></div>
 <div data-bank-holder-editor hidden>${input(prefix+'Name',t('खातेदाराचे नाव','Account holder name'),existing.beneficiary_name||'','text','autocomplete="off" data-marathi-phonetic="on" data-marathi-suggestions="off"')}</div>
 </div>
 <details class="profile-more v468-bank-extra"><summary>${t('इतर बँक तपशील','Other bank details')}</summary><div class="formgrid">
 ${select(prefix+'Type',t('खात्याचा प्रकार','Account type'),[['',t('निवडा','Select')],['SAVINGS',t('बचत खाते','Savings')],['CURRENT',t('चालू खाते','Current')]],existing.account_type||(!configured?'SAVINGS':''))}
 ${select(prefix+'PaymentMode',t('पेमेंट प्रकार','Payment mode'),[['NEFT','NEFT'],['FT','FT'],['RTGS','RTGS']],existing.payment_mode||'NEFT')}
 </div></details></div>`;
}
function readBankFields(prefix){return {...($('#'+prefix+'Ifsc')?.dataset.savedBranchIfsc?{saved_branch_ifsc:$('#'+prefix+'Ifsc').dataset.savedBranchIfsc}:{}),beneficiary_name:value(prefix+'Name'),ifsc:value(prefix+'Ifsc').trim().toUpperCase(),account_number:value(prefix+'Number'),confirm_account_number:value(prefix+'Confirm'),bank_name:value(prefix+'Bank'),branch_name:value(prefix+'Branch'),account_type:value(prefix+'Type'),payment_mode:prefix==='bankDairy'?'NEFT':value(prefix+'PaymentMode')}}
function validateBankIfsc(prefix){
 const el=$('#'+prefix+'Ifsc');if(!el)return;
 const code=el.value.toUpperCase().replace(/\s/g,'');el.value=code;
 let error='';
 if(code.length!==11)error=t('IFSC नेमका ११ अक्षरांचा असावा','IFSC must have exactly 11 characters');
 else if(!/^[A-Z]{4}$/.test(code.slice(0,4)))error=t('IFSC ची पहिली ४ अक्षरे इंग्रजी असावीत','First 4 IFSC characters must be English letters');
 else if(code[4]!=='0')error=t('IFSC मधील पाचवे अक्षर शून्य (0) असावे','The fifth IFSC character must be zero (0)');
 else if(!/^[A-Z0-9]{6}$/.test(code.slice(5)))error=t('शेवटची ६ चिन्हे इंग्रजी अक्षरे किंवा अंक असावीत','Last 6 IFSC characters must be letters or digits');
 el.setAttribute('aria-invalid',String(Boolean(error)));
 if(error){el.focus();throw Error(error)}
}
function readAadhaar(prefix){
 const raw=value(prefix).trim();if(!raw)return null;
 const number=raw.replace(/[ -]/g,'');
 if(!/^\d{12}$/.test(number)){profileFocus(prefix);throw Error(t('आधार क्रमांक १२ अंकांचा असावा','Aadhaar must contain 12 digits'))}
 if(!check(prefix+'Consent')){profileFocus(prefix+'Consent');throw Error(t('आधार साठवण्यासाठी शेतकऱ्याची संमती आवश्यक','Farmer consent is required to store Aadhaar'))}
 return number;
}
function farmerWhatsappShareLink(record){
 // The invite token is created by the backend, never in the browser.
 if(!/^[6-9]\d{9}$/.test(String(record.phone||''))||!/^https:\/\//.test(record.url||''))
  throw Error(t('योग्य मोबाइल किंवा सार्वजनिक HTTPS लिंक आवश्यक','A valid phone and public HTTPS link are required'));
 const message=`नमस्कार ${record.name||''}, माझी डेअरी अॅप सक्रिय करण्यासाठी ही वैयक्तिक लिंक उघडा: ${record.url} (२४ तास वैध). ही लिंक कोणालाही फॉरवर्ड करू नका.`;
 return `https://wa.me/91${record.phone}?text=${encodeURIComponent(message)}`;
}
async function ownerInviteFarmerById(id){
 const tab=window.DairyAIWhatsApp?.reserveShare();
 try{
 const result=await post(`/api/v3/onboarding/staff/farmers/${Number(id)}/invite`,{});
 const share=farmerWhatsappShareLink(result);
 if(window.DairyAIWhatsApp?.launchShare(tab,share))return;
 window.DairyAIWhatsApp?.cancelShare(tab);
 showModal(t('WhatsApp निमंत्रण तयार','WhatsApp invitation ready'),
 `<p class="notice">${t('लिंक तयार आहे. खालील बटणावर टॅप करा आणि WhatsApp मध्ये Send दाबा.','Tap the link below, then press Send in WhatsApp.')}</p>
 <a class="btn primary dai-whatsapp" href="${clean(share)}" target="_blank" rel="noopener noreferrer">${dairyNavIcon('messages')} ${t('WhatsApp वर पाठवा','Send via WhatsApp')}</a>
 <p class="small-muted">${clean(result.name)} · ${clean(result.phone)} · ${t('२४ तास वैध','24-hour link')}</p>`);
 }catch(error){window.DairyAIWhatsApp?.cancelShare(tab);throw error;}
}
async function ownerRetryFarmerInvite(){if(state.justCreatedFarmerId)await ownerInviteFarmerById(state.justCreatedFarmerId);}
async function saveCustomer(){
 if(!value('cName').trim()){profileFocus('cName');throw Error(t('पूर्ण नाव भरा','Enter farmer name'));}
 if(!/^[6-9]\d{9}$/.test(value('cPhone'))){profileFocus('cPhone');throw Error(t('योग्य १० अंकी मोबाइल भरा','Enter a valid 10-digit mobile number'));}
 if(!value('cCenter')||(value('cCenter')==='new'&&value('cNewCenterName').trim().length<2)){profileFocus(value('cCenter')==='new'?'cNewCenterName':'cCenter');throw Error(t('केंद्र निवडा किंवा नाव भरा','Select a centre or enter its name'));}
 const bank=value('cPayout')==='BANK'?validateProfileBank('newBank',true):null;
 const aadhaar_number=readAadhaar('cAadhaar');
 const payload={name:value('cName').trim(),phone:value('cPhone'),whatsapp_phone:value('cWhatsapp')||null,village:value('cVillage'),
 ...(value('cCenter')==='new'?{new_center_name:value('cNewCenterName').trim()}:{center_id:value('cCenter')?Number(value('cCenter')):null}),
 government_farmer_id:value('cGovernmentId').trim(),milk_category:value('cCategory')||'COW1',
 bachat_per_litre:value('cBachat')||'0',term_interest_rate:value('cInterest')||null,
  ...(value('cEffective')?{financial_effective_from:value('cEffective')}:{auto_financial_effective:true}),cow_ids:value('cCowIds').split(',').map(x=>x.trim()).filter(Boolean),
 pan:value('cPan')||null,aadhaar_number,aadhaar_consent:!!aadhaar_number,verified:false,bank_details:bank,
 payout_method:value('cPayout')};
 if(!/^[6-9]\d{9}$/.test(payload.phone))throw Error(t('WhatsApp लिंकसाठी योग्य १० अंकी मोबाइल भरा','Enter a valid 10-digit mobile number'));
 if(!payload.center_id&&!payload.new_center_name)throw Error(t('शेतकऱ्यासाठी संकलन केंद्र निवडा','Select a collection centre for this farmer'));
 if(state.session?.role==='OWNER'){const g=readGhasaraFields('c');if(g)payload.ghasara=g;const d=readProfileDifference('cDifference','cEffective');if(d)payload.difference=d;}
 if($('#cBakshis')&&value('cBakshis')!=='NONE'&&$('#newSection2')?.dataset?.autoBonus!=='true')payload.bakshis_mode=value('cBakshis');
 if(state.session?.role==='OWNER'&&['true','error'].includes($('#newSection2')?.dataset?.kapatLoading))throw Error(t('कपात माहिती पुन्हा लोड करा','Reload deduction settings before saving'));
 if(state.session?.role==='OWNER'){
  payload.rule_changes=$('#v489FarmerTypes')?.collectRuleChanges?.()||[];
  payload.current_term_kapat=true;delete payload.auto_financial_effective;delete payload.financial_effective_from;
  payload.term_interest_rate=null;
  if(value('cInterest')!==''&&!$('#cInterest').closest('.field').hidden){if(!$('#cInterest').checkValidity())throw Error(t('योग्य वार्षिक व्याज दर भरा','Enter a valid annual interest rate'));payload.term_changes={annual_interest_rate:value('cInterest')};}
 }
 const scope=ownerOfflineScope(),created=await post('/api/v3/owner/farmers',payload);
 await rememberSavedBankLocally(scope,bank);
 state.justCreatedFarmerId=created.id;
 // The account has already been committed. A failed list refresh must not
 // look like a failed creation (which can cause the owner to add duplicates).
 closeModal();
 try{await refreshCustomers();await go('customers');}
 catch(e){toast(t('शेतकरी जतन झाला. यादी तात्पुरती रिफ्रेश झाली नाही.','Farmer saved. The list could not be refreshed yet.'));}
 showModal(t('शेतकरी जतन झाला','Farmer saved'),`<p class="notice">${t('शेतकरी जोडला आहे','Farmer created')} · ${clean(created.code||payload.name)}</p>`,btn(dairyNavIcon('messages')+' '+t('WhatsApp लिंक पाठवा','Send WhatsApp link'),'ownerRetryFarmerInvite','primary'));

}

const BANK_DIRECTORY_PATH='/api/v3/banks/directory', BANK_DIRECTORY_TTL=300000;
function bankMatchKey(value,isBank=false){
 const normalized=String(value||'').normalize('NFKC').toLowerCase().replace(/[.,]/g,' ').replace(/\s+/g,' ').trim();
 return isBank?normalized.replace(/\s+(?:limited|ltd)$/u,'').replace(/\s+(?:bank|बँक)$/u,''):normalized;
}
function uniqueBankBranch(directory,name,village){
 if(!directory?.complete||!bankMatchKey(name,true)||!bankMatchKey(village))return null;
 const matches=(directory.branches||[]).filter(item=>bankMatchKey(item.bank_name,true)===bankMatchKey(name,true)&&bankMatchKey(item.branch_name)===bankMatchKey(village)&&/^[A-Z]{4}0[A-Z0-9]{6}$/.test(item.ifsc));
 return matches.length===1?matches[0]:null;
}
async function bankDirectory(scope){
 const snapshot=await ownerSnapshot(scope,BANK_DIRECTORY_PATH);
 if(scope!==ownerOfflineScope())return null;
 if(ownerSnapshotFresh(snapshot,BANK_DIRECTORY_TTL))return snapshot.value;
 if(navigator.onLine===false)return snapshot&&!snapshot.dirty?snapshot.value:null;
 // Fresh network response is preferred to a stale routing suggestion.
 try{return await api(BANK_DIRECTORY_PATH,'GET',null,{fresh:true})}
 catch(e){if(ownerTemporaryReadError(e)&&snapshot&&!snapshot.dirty)return snapshot.value;return null}
}
const bankRefreshes=new Map();
function bankSearchKey(v){return String(v||'').normalize('NFKC').toLowerCase().replace(/[.,]/g,' ').replace(/\s+/g,' ').trim();}
function bankSearchLabel(row){
 const key=bankSearchKey(row.bank_name);
 return key+' '+bankSearchKey(row.branch_name)+' '+row.ifsc.toLowerCase()+
  (/^(state bank of india|sbi|स्टेट बँक|स्टेट बँक ऑफ इंडिया)/u.test(key)?' sbi state bank स्टेट बँक':'');
}
function bankDirectoryMatches(directory,q,recent=[]){
 const terms=bankSearchKey(q).split(' ').filter(Boolean),rank=r=>recent.includes(r.ifsc)?recent.indexOf(r.ifsc):9999;
 return (directory?.branches||[]).filter(r=>r.bank_name&&r.branch_name&&/^[A-Z]{4}0[A-Z0-9]{6}$/.test(r.ifsc)&&terms.every(term=>bankSearchLabel(r).includes(term)))
  .sort((a,b)=>rank(a)-rank(b)||a.bank_name.localeCompare(b.bank_name)||a.branch_name.localeCompare(b.branch_name));
}
function attachSavedBankPicker(prefix,farmerNameId){
 const root=$('#dialog [data-profile-bank="'+prefix+'"]'),host=$('#'+prefix+'Picker');
 if(!root||!host)return;
 const find=s=>root.querySelector(s),bank=$('#'+prefix+'Bank'),branch=$('#'+prefix+'Branch'),ifsc=$('#'+prefix+'Ifsc');
 const scope=ownerOfflineScope(),token=state.token,query=$('#'+prefix+'BankQuery'),list=find('.v466-bank-options'),
  draft=find('[data-bank-draft]'),add=find('[data-bank-add]'),dropdown=find('[data-bank-dropdown]'),
  cancelSearch=find('[data-bank-cancel-search]'),mask=find('[data-bank-mask]'),accountEditor=find('[data-bank-account-editor]'),
  account=$('#'+prefix+'Number'),confirmation=$('#'+prefix+'Confirm'),holder=$('#'+prefix+'Name'),
  holderEditor=find('[data-bank-holder-editor]'),holderText=find('[data-bank-holder-text]'),
  draftError=find('[data-bank-draft-error]');
 const configured=root.dataset.configured==='true',farmerName=$('#'+farmerNameId);
 const initial={bank_name:bank.value,branch_name:branch.value,ifsc:ifsc.value};
 let selected={...initial},directory=null,opened=false,holderEdited=!!holder.value;
 const current=()=>scope===ownerOfflineScope()&&token===state.token&&host.isConnected;
 const recentKey='bank-recent:'+scope;
 let recent=[];try{recent=JSON.parse(storageRead(localStorage,recentKey)||'[]');if(!Array.isArray(recent))recent=[];}catch(_){}
 const label=r=>[r.bank_name,r.branch_name].filter(Boolean).join(' — ')||r.ifsc||'';
 const sameBranch=(a,b)=>['bank_name','branch_name','ifsc'].every(k=>a[k]===b[k]);
 const otherBankChanged=()=>configured&&['Name','Type','PaymentMode'].some(k=>value(prefix+k)!==(state.bankEditInitial?.[k]??value(prefix+k)));
 function hideList(){opened=false;list.hidden=true;query.setAttribute('aria-expanded','false');}
 function setSearchPending(pending){host.dataset.searchPending=String(pending);cancelSearch.hidden=!pending;}
 function showAccount(){mask.hidden=true;accountEditor.hidden=false;}
 function clearAccount(){account.value='';confirmation.value='';}
 function restoreSearch(){query.value=label(selected);setSearchPending(false);hideList();}
 function applyBranch(record,source){
  const next={bank_name:record.bank_name,branch_name:record.branch_name,ifsc:record.ifsc};
  const switched=!sameBranch(next,selected);selected=next;
  bank.value=next.bank_name;branch.value=next.branch_name;ifsc.value=next.ifsc;
  if(source==='saved')ifsc.dataset.savedBranchIfsc=next.ifsc;
  else delete ifsc.dataset.savedBranchIfsc;
  find('[data-bank-ifsc]').textContent=next.ifsc;
  find('[data-bank-ifsc-card]').hidden=!next.ifsc;
  find('[data-bank-branch-status]').textContent=source==='manual'?t('जतन करणे बाकी','Pending save'):t('जतन केलेली शाखा','Saved branch');
  restoreSearch();
  // An account number entered for a different branch must never be silently
  // reused. The existing backend validation still requires both numbers.
  if(switched){
   clearAccount();
   if(!configured||!sameBranch(next,initial)||otherBankChanged())showAccount();
   else{accountEditor.hidden=true;mask.hidden=false;}
  }
 }
 function paint(){
  if(!current()||!opened||host.dataset.draftOpen==='true')return;
  list.hidden=false;query.setAttribute('aria-expanded','true');
  const rows=bankDirectoryMatches(directory,host.dataset.searchPending==='true'?query.value:'',recent).slice(0,30);
  list.replaceChildren();
  for(const r of rows){
   const b=document.createElement('button');b.type='button';b.className='v466-bank-choice';
   const title=document.createElement('b'),detail=document.createElement('small');title.textContent=r.bank_name+' — '+r.branch_name;detail.textContent=r.ifsc;b.append(title,detail);
   b.onclick=()=>{if(!current())return;applyBranch(r,'saved');recent=[r.ifsc,...recent.filter(v=>v!==r.ifsc)].slice(0,30);storageWrite(localStorage,recentKey,JSON.stringify(recent));};
   list.append(b);
  }
  if(!rows.length){const p=document.createElement('small');p.textContent=directory?t('बँक सापडली नाही. नवीन शाखा जोडा.','No saved match. Add a branch.') : t('बँक यादी उपलब्ध होत आहे…','Loading saved banks…');list.append(p);}
 }
 function openList(){if(host.dataset.draftOpen==='true'||!current())return;opened=true;paint();}
 function draftMode(open){
  host.dataset.draftOpen=String(open);draft.hidden=!open;add.hidden=open;query.readOnly=open;dropdown.disabled=open;draftError.hidden=true;
  restoreSearch();
 }
 function resetDraft(){for(const suffix of ['DraftBank','DraftBranch','DraftIfsc'])$('#'+prefix+suffix).value='';}
 query.onfocus=()=>openList();
 query.oninput=()=>{setSearchPending(query.value!==label(selected));openList();};
 query.onkeydown=e=>{if(e.key==='Escape'&&host.dataset.draftOpen!=='true'){e.preventDefault();e.stopPropagation();restoreSearch();}};
 dropdown.onclick=()=>{if(opened)restoreSearch();else openList();};
 cancelSearch.onclick=restoreSearch;
 add.onclick=()=>{if(!current())return;resetDraft();draftMode(true);$('#'+prefix+'DraftBank').focus();};
 root.querySelectorAll('[data-bank-cancel-draft]').forEach(button=>button.onclick=()=>{resetDraft();draftMode(false);});
 find('[data-bank-select-draft]').onclick=()=>{
  if(!current())return;
  const record={bank_name:value(prefix+'DraftBank').trim(),branch_name:value(prefix+'DraftBranch').trim(),ifsc:value(prefix+'DraftIfsc').trim().toUpperCase().replace(/\s/g,'')};
  if(!record.bank_name||!record.branch_name||!/^[A-Z]{4}0[A-Z0-9]{6}$/.test(record.ifsc)){
   draftError.textContent=t('बँक, शाखा व योग्य ११ अक्षरांचा IFSC भरा.','Enter a bank, branch and valid 11-character IFSC.');draftError.hidden=false;return;
  }
  // A known IFSC must keep its canonical branch identity. Do not replace
  // another farmer's shared branch metadata by a mistaken manual duplicate.
  const canonical=(directory?.branches||[]).find(r=>r.ifsc===record.ifsc);
  if(canonical&&!sameBranch(record,canonical)){
   draftError.textContent=t('हा IFSC आधीच जतन आहे. यादीतून ती शाखा निवडा.','This IFSC is already saved. Select its branch from the list.');draftError.hidden=false;return;
  }
  resetDraft();draftMode(false);applyBranch(canonical||record,canonical?'saved':'manual');
 };
 host.addEventListener('focusout',()=>setTimeout(()=>{if(!host.contains(document.activeElement))hideList();},0));
 root.querySelector('[data-bank-change-account]').onclick=()=>{showAccount();account.focus();};
 const cancelAccount=find('[data-bank-cancel-account]');
 if(cancelAccount)cancelAccount.onclick=()=>{
  clearAccount();
  if(!sameBranch(selected,initial))applyBranch(initial,'original');
  // Other changes (holder, account type or transfer mode) still need
  // confirmation of the actual account. Never suppress that validation.
  if(otherBankChanged())showAccount();else{accountEditor.hidden=true;mask.hidden=false;}
 };
 function paintHolder(){holderText.textContent=holder.value||'—';}
 find('[data-bank-change-holder]').onclick=()=>{holderEditor.hidden=!holderEditor.hidden;if(!holderEditor.hidden)holder.focus();};
 holder.addEventListener('input',()=>{holderEdited=true;paintHolder();if(configured&&otherBankChanged())showAccount();});
 if(!configured&&!holderEdited&&farmerName){
  holder.value=farmerName.value;
  farmerName.addEventListener('input',()=>{if(!holderEdited){holder.value=farmerName.value;paintHolder();}});
 }
 paintHolder();
 for(const suffix of ['Type','PaymentMode'])$('#'+prefix+suffix).addEventListener('change',()=>{if(configured&&otherBankChanged())showAccount();});
 // Cached directory appears before the network refresh. Searches never call
 // the server. Requests remain scoped/de-duplicated as in v467.
 (async()=>{
  const snap=await ownerSnapshot(scope,BANK_DIRECTORY_PATH);if(!current())return;
  if(snap?.value){directory=snap.value;paint();}
  if(navigator.onLine===false||ownerSnapshotFresh(snap,BANK_DIRECTORY_TTL)){if(!directory){directory={branches:[]};paint();}return;}
  let pending=bankRefreshes.get(scope);
  if(!pending){pending=bankDirectory(scope);bankRefreshes.set(scope,pending);pending.finally(()=>{if(bankRefreshes.get(scope)===pending)bankRefreshes.delete(scope);}).catch(()=>{});}
  const data=await pending;if(current()){directory=data||directory||{branches:[]};paint();}
 })().catch(()=>{if(current()&&!directory){directory={branches:[]};paint();}});
}
async function rememberSavedBankLocally(scope,details){
 if(!details?.bank_name||!details?.branch_name||!details?.ifsc||scope!==ownerOfflineScope())return;
 const store=window.DairyAIOwnerOffline;if(!store)return;
 try{
  const revision=await store.revision(scope),snap=await store.getSnapshot(scope,BANK_DIRECTORY_PATH);
  if(!snap?.value?.complete)return;
  const {bank_name,branch_name,ifsc}=details;
  await store.put(scope,BANK_DIRECTORY_PATH,{...snap.value,branches:[...(snap.value.branches||[]).filter(x=>x.ifsc!==ifsc),{bank_name,branch_name,ifsc}]},revision);
 }catch(_){}
}
function attachLegacyBankSuggestions(prefix){
 const bank=$('#'+prefix+'Bank'),branch=$('#'+prefix+'Branch'),ifsc=$('#'+prefix+'Ifsc');
 if(!bank||!branch||!ifsc)return;
 let seq=0,selectedIfsc=ifsc.value,manualRevision=0;
 const scope=ownerOfflineScope(), token=state.token;
 // No floating suggestion list. Fill only a unique complete bank + branch
 // after the user finishes a field. A manually entered IFSC always wins.
 const changed=()=>{seq++;if(selectedIfsc&&ifsc.value===selectedIfsc){ifsc.value='';selectedIfsc=''}};
 const refresh=async()=>{
  const name=bank.value.trim(),village=branch.value.trim(),mine=++seq,manual=manualRevision;
  if(!name||!village||ifsc.value||!scope)return;
  const directory=await bankDirectory(scope);
  if(mine!==seq||manual!==manualRevision||scope!==ownerOfflineScope()||token!==state.token||!bank.isConnected||bank.value.trim()!==name||branch.value.trim()!==village||ifsc.value)return;
  const item=uniqueBankBranch(directory,name,village);
  if(item){bank.value=item.bank_name;branch.value=item.branch_name;ifsc.value=item.ifsc;selectedIfsc=item.ifsc;ifsc.setAttribute('aria-invalid','false')}
 };
 bank.addEventListener('input',changed);branch.addEventListener('input',changed);
 bank.addEventListener('blur',()=>void refresh());branch.addEventListener('blur',()=>void refresh());
 ifsc.addEventListener('input',()=>{manualRevision++;selectedIfsc=''});
}

function farmerCenterDialog(el){
 const farmer=farmerRegister.rows.find(x=>x.id===Number(el.dataset.id));if(!farmer)return;
 if(!state.centers.length)throw Error(t('प्रथम Admin पानातून केंद्र तयार करा','Create a center in Admin first'));
 showModal(`${clean(farmer.name)} · ${t('केंद्र बदला','Change center')}`,
  `${select('moveCenter',t('नवीन केंद्र','New center'),state.centers.map(c=>[c.id,c.name]),farmer.center_id||state.centers[0].id)}<p class="notice">${t('मागील दूध नोंदींना बदल नाही. पुढील संकलन नवीन केंद्रात दिसेल.','Previous milk history stays unchanged. Future entries will be at the selected center.')}</p>`,
  btn(t('केंद्र जतन करा','Save center'),'saveFarmerCenter','primary',`data-id="${farmer.id}"`));
}
async function saveFarmerCenter(el){
 await put(`/api/v3/centers/${Number(value('moveCenter'))}/farmers/${Number(el.dataset.id)}`,{});
 closeModal();await loadFarmerRegister();toast(t('नवीन केंद्र जतन झाले','Center changed'));
}

async function customerDetail(id){if(typeof v532Editor!=='undefined'&&v532Editor?.host.isConnected&&v531GuardNavigation(()=>customerDetail(id)))return;
 // Existing OPERATOR customers are read-only; management fields remain OWNER/MANAGER-only.
 if(!['OWNER','MANAGER'].includes(state.session?.role)){
  const d=await api(`/api/customers/${id}`);
  showModal(`${clean(d.customer.code)} · ${clean(d.customer.name)}`,`<div class="formgrid">${input('readOnlyName',t('नाव','Name'),d.customer.name,'text','readonly')}${input('readOnlyPhone',t('मोबाईल','Phone'),d.customer.phone||'','text','readonly')}${input('readOnlyVillage',t('गाव','Village'),d.customer.village||'','text','readonly')}</div><p class="notice">${t('संपादनासाठी मालक किंवा व्यवस्थापक प्रवेश आवश्यक','Owner or manager access required for editing')}</p>`);
  return;
 }
 const profileScope=ownerOfflineScope();const [bank,profile,difference]=await Promise.all([api(`/api/v2/bank/customers/${id}`),api(`/api/v3/farmer-profiles/${id}`),api(`/api/v2/finance/farmers/${id}/difference`)]);
 if(profileScope!==ownerOfflineScope())return;
 state.customerProfile=profile;state.bankCustomerId=id;
 const farmer=farmerRegister.rows.find(x=>x.id===Number(id))||{};
 const d={customer:{...farmer,...profile}};
 const currentDifference=(difference.rules||[]).find(r=>r.effective_from<=today())||null;
 const scheduledDifference=(difference.rules||[]).find(r=>r.effective_from>today());
 const editDifference=scheduledDifference||currentDifference;
 state.farmerDifferenceInitial=String(editDifference?.per_litre??'0');
 const basic=`<div class="formgrid">
 ${input('feName',t('पूर्ण नाव','Full name'),d.customer.name,'text','required maxlength="120" autocomplete="off" data-marathi-suggestions="off"')}
 ${input('fePhone',t('मोबाईल','Phone'),d.customer.phone||'','tel','maxlength="20"')}
 ${input('feWhatsapp',t('WhatsApp नंबर','WhatsApp number'),profile.whatsapp_phone??farmer.whatsapp_phone??'','tel','maxlength="20"')}
 ${input('feVillage',t('गाव','Village'),d.customer.village||'','text','maxlength="100"')}
 ${select('feCenter',t('संकलन केंद्र','Collection center'),[['',t('विद्यमान केंद्र तसेच ठेवा','Keep existing center')],...state.centers.map(c=>[c.id,c.name])],profile.center_id||farmer.center_id||'')}
 ${payoutChoice('fePayout',profile.payout_method||farmer.payout_method||'BANK')}
</div><details class="profile-more"><summary>${t('अधिक माहिती','Additional information')}</summary><div class="formgrid"> ${input('feGovId',t('शासकीय Farmer ID','Government Farmer ID'),profile.government_farmer_id||'','text','maxlength="70"')}
 ${input('feCowIds',t('Cow IDs (स्वल्पविरामाने)','Official Cow IDs (comma-separated)'),(profile.cow_ids||[]).join(', '))}
 ${input('fePan',t('PAN (फक्त बदलण्यासाठी)','PAN (only to replace)'),'','text','maxlength="10" autocomplete="off"')}
 ${input('feAadhaar',t('आधार (नवीन / बदलण्यासाठी १२ अंक)','Aadhaar (12 digits; new or replace)'),'','text','maxlength="14" inputmode="numeric" autocomplete="off" data-marathi-phonetic="off"')}
 <label class="farmer-aadhaar-consent"><input id="feAadhaarConsent" type="checkbox"> ${t('शेतकऱ्याची ऐच्छिक संमती मिळाली आहे','Farmer has provided voluntary consent')}</label>
 </div><div class="farmer-private-note">PAN: ${clean(profile.pan_status||t('जतन नाही','Not saved'))} · ${t('आधार शेवटचे अंक','Aadhaar ending')}: ${clean(profile.aadhaar_last4||'—')} · ${t('पूर्ण क्रमांक पुन्हा दाखवला जात नाही','Full number is never displayed again.')}</div>
 <label class="farmer-verified"><input id="feVerified" type="checkbox" ${profile.verified?'checked':''}> ${t('मालक पडताळणी पूर्ण','Owner verification complete')}</label></details>`;
 const bankSection=`<div id="inlineFarmerBank">${profileBankFields('editBank',bank||{})}</div>`;
 const ghasara=profile.ghasara||{enabled:false,base_litres:'100',deduction_litres:'0'};
 const owner=state.session?.role==='OWNER';
 const finances=`<div class="formgrid v469-rates-grid">
 ${select('feCategory',t('दूध प्रकार','Milk type'),[[profile.milk_category==='COW2'?'COW2':'COW1',t('गाय','Cow')],['BUFFALO',t('म्हैस','Buffalo')]],profile.milk_category)}
 ${input('feBachat',t('अनामत ₹/लि.','Anamat ₹/L'),profile.bachat_per_litre||'0','number','min="0" max="100" step="0.001"')}
 ${owner?`<div class="v478-anamat-start">${select('feAnamatStart',t('अनामत लागू','Anamat starts'),[['NEXT',t('पुढील बिलापासून','Next billing term')],['CURRENT',t('चालू बिलाच्या पहिल्या दिवसापासून','Start of current term (agreed)')]],'NEXT')}${profile.anamat_scheduled_from?`<small>${t('नियोजित तारीख','Scheduled from')}: ${clean(profile.anamat_scheduled_from)} · ${t('सध्याचा दर','Current rate')}: ${clean(profile.anamat_current_rate??t('पूर्वीचा नियम','Previous rule'))}</small>`:''}</div>`:''}
 ${input('feInterest',t('अॅडव्हान्स व्याज % / टर्म','Advance interest % per term'),profile.term_interest_rate??'','number',`min="0" max="100" step="0.0001" placeholder="${t('डेअरीचा दर','Dairy rate')}"`)}
 ${owner?`<div class="v472-bakshis-mode">${compactProfileBakshis('feBakshis',profile.bakshis_mode||'NONE',profile.bakshis_rate,profile.bakshis_policy_effective_from,profile.bakshis_effective_from)}</div>`:''}
 ${input('farmerDifferenceRate',t('फरक ₹/लि.','Difference ₹/L'),editDifference?.per_litre??'0','number',`step="0.0001" min="-100" max="100" ${owner?'':'readonly'}`)}
 ${profileEffectiveField('feEffective')}</div>${owner?ghasaraFields('fe',ghasara):`<p class="small-muted">${t('लिटर घट','Litre deduction')}: ${ghasara.enabled?clean(ghasara.deduction_litres)+' / '+clean(ghasara.base_litres):'—'}</p>`}
 ${scheduledDifference?`<small class="v469-scheduled-rule">${t('सध्याचा फरक','Current difference')}: ${clean(currentDifference?.per_litre??'0')} ₹/L · ${t('नियोजित तारीख','Scheduled date')}: ${clean(scheduledDifference.effective_from)}</small>`:''}`;
 showModal(`${clean(d.customer.code)} · ${clean(d.customer.name)}`,farmerSections('edit',basic+'<div id="v486Supply"></div>',bankSection,finances,
 btn(dairyNavIcon('messages')+' '+t('पाठवा','Send'),'shareAccount','outline v469-profile-send',`data-id="${id}"`)),btn(t('बदल जतन करा','Save changes'),'saveCompleteFarmer','primary'));
 bindFarmerSections('fePayout','fePhone','feWhatsapp');bindBakshisChoice('feBakshis');void v486Supply(id);
 if(owner)v489CompactFarmerRules('edit',Number(id));
 state.farmerBankConfigured=!!bank?.configured||!!bank?.masked_account;state.farmerOriginalPayout=value('fePayout');
 state.bankEditInitial=Object.fromEntries(['Name','Bank','Branch','Ifsc','Type','PaymentMode'].map(suffix=>[suffix,value('editBank'+suffix)]));

 attachSavedBankPicker('editBank','feName');
}
async function saveCompleteFarmer(){
 const p=state.customerProfile;if(!p)return;
 const id=p.id;
 if(value('fePayout')==='BANK')ensureProfileBankSelection('editBank');
 const aadhaar_number=readAadhaar('feAadhaar');
 const account=value('editBankNumber'),confirmation=value('editBankConfirm');
 const bankChanged=(state.farmerBankConfigured?['Name','Bank','Branch','Ifsc','Type','PaymentMode']:['Bank','Branch','Ifsc']).some(suffix=>value('editBank'+suffix)!==(state.bankEditInitial?.[suffix]??''));
 if(value('fePayout')==='BANK'&&(account||confirmation||bankChanged)&&(!account||!confirmation)){
  profileFocus('editBankNumber');throw Error(t('बँक तपशील बदलण्यासाठी खाते क्रमांक व पुष्टी दोन्ही भरा','To change bank details, enter and confirm the account number'));
 }
 const bank_details=value('fePayout')==='BANK'&&account?validateProfileBank('editBank',true):null;
 const payload={expected_version:p.version||1,name:value('feName').trim(),phone:value('fePhone').trim(),whatsapp_phone:value('feWhatsapp').trim()||null,
 payout_method:value('fePayout'),
 village:value('feVillage').trim(),center_id:value('feCenter')?Number(value('feCenter')):null,
 government_farmer_id:value('feGovId').trim(),milk_category:value('feCategory'),bachat_per_litre:value('feBachat')||'0',
 term_interest_rate:p.term_interest_rate??null,
 cow_ids:value('feCowIds').split(',').map(x=>x.trim()).filter(Boolean),
 pan:value('fePan').trim()||null,aadhaar_number,aadhaar_consent:!!aadhaar_number,
 verified:check('feVerified'),bank_details};
 const financeChanged=Number(payload.bachat_per_litre)!==Number(p.bachat_per_litre||0)||String(payload.term_interest_rate??'')!==String(p.term_interest_rate??'')&&
  (payload.term_interest_rate==null||p.term_interest_rate==null||Number(payload.term_interest_rate)!==Number(p.term_interest_rate))||payload.milk_category!==p.milk_category;
 if(financeChanged){if(value('feEffective'))payload.financial_effective_from=value('feEffective');else payload.auto_financial_effective=true;}
 if(state.session?.role==='OWNER'){
  if(['true','error'].includes($('#editSection2')?.dataset?.kapatLoading))throw Error(t('कपात माहिती पुन्हा लोड करा','Reload deduction settings before saving'));
  const section=$('#editSection2'),ds=section.dataset;
  const enabled=k=>!ds.managed||ds.enabled.split(',').includes(k);
  const anamatChanged=enabled('anamat')&&ds.anamatInitial!==undefined&&Number(payload.bachat_per_litre)!==Number(ds.anamatInitial);
  if(!anamatChanged)payload.bachat_per_litre=p.bachat_per_litre||'0';
  else{payload.anamat_override_changed=true;payload.anamat_apply_current_term=true;}
  payload.rule_changes=$('#v489FarmerTypes')?.collectRuleChanges?.()||[];
  if(enabled('bonus')&&$('#feBakshis')&&ds.autoBonus!=='true'&&value('feBakshis')!==(p.bakshis_mode||'NONE'))payload.bakshis_mode=value('feBakshis');
  const g=enabled('quantity')?readGhasaraFields('fe',ds.ghasaraInitial?JSON.parse(ds.ghasaraInitial):p.ghasara):null;if(g)payload.ghasara=g;
  const d=enabled('difference')?readProfileDifference('farmerDifferenceRate','feEffective',state.farmerDifferenceInitial):null;if(d)payload.difference=d;
  const terms={};
  if(enabled('interest')&&(ds.interestReset==='true'||(ds.interestInitial!==undefined&&value('feInterest')!==ds.interestInitial))){if(ds.interestReset!=='true'&&(value('feInterest')===''||!$('#feInterest').checkValidity()))throw Error(t('योग्य वार्षिक व्याज दर भरा','Enter a valid annual interest rate'));terms.annual_interest_rate=ds.interestReset==='true'?null:value('feInterest');}
  if(enabled('advance')&&$('#feInstallment')&&ds.installmentInitial!==value('feInstallment')){if(value('feInstallment')===''||!$('#feInstallment').checkValidity())throw Error(t('योग्य हप्ता भरा','Enter a valid instalment'));terms.installment_total=value('feInstallment');}
  if(Object.keys(terms).length)payload.term_changes=terms;
  if(anamatChanged||g||d||payload.bakshis_mode||payload.rule_changes.length||payload.term_changes){payload.current_term_kapat=true;delete payload.financial_effective_from;delete payload.auto_financial_effective;}

 }
 if(!payload.name){profileFocus('feName');throw Error(t('शेतकऱ्याचे नाव भरा','Farmer name is required'));}
 if(payload.payout_method==='BANK'&&state.farmerOriginalPayout!=='BANK'&&!state.farmerBankConfigured&&!bank_details){profileFocus('editBankNumber');throw Error(t('बँक खाते भरा किंवा रोख निवडा','Enter bank details or select cash'));}
 const bankScope=ownerOfflineScope();await put(`/api/v3/owner/farmers/${id}/complete`,payload);await rememberSavedBankLocally(bankScope,bank_details);
 closeModal();await refreshCustomers();await loadFarmerRegister();toast(t('शेतकऱ्याची संपूर्ण माहिती जतन झाली','All farmer details saved'));
}
async function saveInlineFarmerBank(){
 const id=state.bankCustomerId;if(!id)return;
 if(!value('editBankNumber')||!value('editBankConfirm'))throw Error(t('बँक खाते क्रमांक आणि पुष्टी दोन्ही भरा','Enter and confirm both bank account fields'));
 const saved=await put(`/api/v2/bank/customers/${id}`,readBankFields('editBank'));
 for(const suffix of ['Number','Confirm'])$('#editBank'+suffix).value='';
 const summary=$('#inlineFarmerBank summary');if(summary)summary.textContent=t('बँक खाते · सुरक्षित संपादन','Bank account · secure editing')+' · '+(saved.masked_account||'');
 toast(t('बँक तपशील सुरक्षित जतन झाले · बाकी फॉर्ममध्ये केलेले बदल कायम आहेत','Bank saved; other unsaved form changes are preserved'));
 await loadFarmerRegister();
}

async function editFarmerProfile(el){
 const p=await api('/api/v3/farmer-profiles/'+el.dataset.id);state.customerProfile=p;
 showModal(t('शेतकरी तपशील','Farmer profile'),`<div class="formgrid">
 ${input('pGovId','शासकीय Farmer ID',p.government_farmer_id||'')}
 ${select('pCategory','दूध बचत वर्ग',[[p.milk_category==='COW2'?'COW2':'COW1','गाय'],['BUFFALO','म्हैस']],p.milk_category)}
 ${input('pBachat','बचत ₹ / लिटर',p.bachat_per_litre,'number','min="0" max="100" step="0.001"')}
 ${input('pInterest','अॅडव्हान्स व्याज % / टर्म (रिकामे = डेअरी दर)',p.term_interest_rate??'','number','min="0" max="100" step="0.0001"')}
 ${input('pEffective','हे दर लागू होण्याची तारीख',p.financial_effective_from||today(),'date')}
 ${input('pCowIds','Cow IDs (वेगळे, स्वल्पविरामाने)',(p.cow_ids||[]).join(', '))}
 ${input('pPan','PAN (फक्त नवीन / बदल)', '','text','maxlength="10" autocomplete="off"')}
 ${input('pAadhaar',t('आधार बदल (१२ अंक)','Replace Aadhaar (12 digits)'),'','text','maxlength="14" inputmode="numeric" autocomplete="off" data-marathi-phonetic="off"')}
 <label class="farmer-aadhaar-consent"><input id="pAadhaarConsent" type="checkbox"> ${t('शेतकऱ्याची ऐच्छिक संमती आहे','Farmer consent obtained')}</label><p class="small-muted">${t('आधीचे आधार शेवटचे ४ अंक','Existing Aadhaar ends')}: ${clean(p.aadhaar_last4||'—')}</p>
 </div><label class="field"><span>मालक पडताळणी</span><input type="checkbox" id="pVerified" ${p.verified?'checked':''}></label>`,btn(t('बदल जतन करा','Save changes'),'saveFarmerProfile','primary'));
}
async function saveFarmerProfile(){const p=state.customerProfile;if(!p)return;
 const aadhaar_number=readAadhaar('pAadhaar');
 await put(`/api/v3/farmer-profiles/${p.id}`,{
 government_farmer_id:value('pGovId'),milk_category:value('pCategory'),bachat_per_litre:value('pBachat')||'0',
 term_interest_rate:value('pInterest')||null,financial_effective_from:value('pEffective')||null,
 cow_ids:value('pCowIds').split(',').map(s=>s.trim()).filter(Boolean),
 pan:value('pPan')||null,aadhaar_number,aadhaar_consent:!!aadhaar_number,verified:check('pVerified')});
 closeModal();toast(t('शेतकरी तपशील जतन झाले','Farmer details saved'));await customerDetail(p.id)}

function financialFarmerPicker(prefix){return `<label class="field sale-picker-wide"><span>${t('रोल / नाव / केंद्र शोधा','Find roll, name or centre')}</span><input id="${prefix}FarmerSearch" autocomplete="off" data-marathi-phonetic="off"></label><input type="hidden" id="${prefix}Customer"><div id="${prefix}Matches" class="sale-picker-wide sale-matches" hidden></div><div id="${prefix}ChosenFarmer" class="notice sale-picker-wide" hidden></div>`;}
async function loadFinancialFarmers(){await refreshCustomers();const data=await api('/api/v3/centers');state.centers=data.centers||[];}
function financialSearch(id){const el=$('#'+id);el.oninput=()=>{const q=el.value.trim().toLowerCase();$$('[data-financial-search]').forEach(row=>row.hidden=!row.dataset.financialSearch.includes(q));};}
const v532AdvanceState={scope:null,mode:'farmer',day:null,fid:null,q:'',transactions:false,returnTo:null};
function v532AdvanceBack(){
 const a=v532AdvanceState,u=v500Advance;
 if(u.tab!=='history'&&a.returnTo){if(v500AdvanceDirty()&&!confirm(t('अपूर्ण नोंद सोडायची?','Discard unfinished entry?')))return true;if(u.busy)return true;v500AdvanceReset();u.tab='history';a.returnTo=null;void run(advancesPage);return true;}
 if(u.tab==='history'&&(a.fid||a.transactions)){if(a.transactions)a.transactions=false;else a.fid=null;void run(advancesPage);return true;}
 return false;
}
function v532AdvanceRegister(){
 const a=v532AdvanceState,u=v500Advance;
 showModal(t('नोंदवही','Register'),'<div class="v532-tools"><button class="btn primary" id="v532Issue">'+t('अॅडव्हान्स द्या','Give advance')+'</button><button class="btn outline" id="v532Repay">'+t('परतफेड जमा','Record repayment')+'</button></div>');
 const open=tab=>{closeModal();const next=()=>{a.returnTo=true;u.tab=tab;u.day=dairyDay();v500AdvanceReset();const farmer=a.person;if(a.fid&&farmer){u.roll=String(farmer.code);u.centre=String(farmer.center_id||'');}void run(advancesPage);};if(!v531GuardNavigation(next))next();};
 $('#v532Issue').onclick=()=>open('issue');$('#v532Repay').onclick=()=>open('repay');
}
async function v532AdvancePage(){
 const a=v532AdvanceState,u=v500Advance,scope=ownerOfflineScope();
 if(a.scope!==scope){Object.assign(a,{scope,mode:'farmer',day:dairyDay(),fid:null,q:'',transactions:false,returnTo:null});}
 const mode=a.fid?'detail':a.mode,day=a.transactions||mode==='term'?a.day||dairyDay():dairyDay(),range=termFor(day);
 const seq=++u.seq,view=$('#view');
 view.innerHTML='<section class="v532-workspace" id="v532AdvanceSheet">'+loading()+'</section>';
 const host=$('#v532AdvanceSheet'),active=()=>host.isConnected&&u.seq===seq&&scope===ownerOfflineScope()&&state.page==='advances';
 const data=await api('/api/v2/advances/worksheet?'+qs({day,mode,...(a.fid?{customer_id:a.fid}:{})}),'GET',null,{fresh:true,persist:false});
 if(!active())return;
 const allRows=data.rows,person=mode==='detail'?allRows[0]:null;a.person=person;
 const rows=mode==='farmer'&&!a.transactions?allRows.filter(r=>Number(r.balance)>0):mode==='term'&&!a.transactions?allRows.filter(r=>!r.reconciled||['opening','issued','cash_repaid','bill_repaid','balance','projected_repaid','projected_interest'].some(k=>Number(r[k])>0)):allRows;
 const totals=keys=>v532Summary(keys.map(([k,l])=>[l,v532Money(v532Total(mode==='detail'?rows.slice(0,1):rows,k))]));
 const termCols=[['opening',t('सुरुवातीची बाकी','Opening')],['issued',t('दिलेले अॅडव्हान्स','Given')],['cash_repaid',t('रोख परतफेड','Cash repaid')],['bill_repaid',t('बिल कपात','Bill deduction')],['actual_due',t('हप्ता देय','Installment due')],['actual_interest',t('व्याज (प्रत्यक्ष)','Interest actual')],['balance',t('बाकी अॅडव्हान्स','Outstanding')],['projected_due',t('हप्ता देय (अंदाज)','Installment due (estimate)')],['projected_repaid',t('कपात (अंदाज)','Deduction (estimate)')],['projected_interest',t('व्याज (अंदाज)','Interest (estimate)')],['projected_balance',t('बाकी (अंदाज)','Balance (estimate)')]];
 const register='<button type="button" class="btn outline" id="v532Register">'+dairyNavIcon('register-pen')+' '+t('नोंदवही','Register')+'</button>';
 const nav='<div class="v532-date"><button type="button" class="btn outline" data-v532-step="-1" aria-label="'+t('मागील टर्म','Previous term')+'">‹</button><b>'+clean(compactTermLabel(range))+'</b><button type="button" class="btn outline" data-v532-step="1" '+(range.end>=dairyDay()?'disabled':'')+' aria-label="'+t('पुढील टर्म','Next term')+'">›</button></div>';
 host.innerHTML='<div class="v532-toolbar"><h3>'+ (person?clean(person.code+' · '+person.name):t('सर्व अॅडव्हान्स','All advances'))+'</h3><div class="v532-tools">'+register+'<span id="v532AdvanceButtons"></span></div></div><div class="v532-toolbar">'+(!person?'<div class="v532-tabs"><button type="button" data-v532-mode="farmer" class="btn '+(mode==='farmer'?'primary':'outline')+'">'+v524FilterIcon('farmer')+t('शेतकऱ्यानुसार','By farmer')+'</button><button type="button" data-v532-mode="term" class="btn '+(mode==='term'?'primary':'outline')+'">'+v524FilterIcon('term')+t('टर्मनुसार','By term')+'</button></div>':'')+((mode==='term'||a.transactions)?nav:'')+'<button type="button" class="btn outline" id="v532Transactions">'+(a.transactions?t('हिशोब','Summary'):t('व्यवहार','Transactions'))+'</button>'+(!person?'<input type="search" id="v532AdvanceSearch" placeholder="'+t('रोल / नाव','Roll / name')+'" value="'+clean(a.q)+'">':'')+'<span data-v532-status></span></div><div id="v532AdvanceTotals"></div><div id="v532AdvanceGrid"></div>';
 const grid=$('#v532AdvanceGrid'),buttons=$('#v532AdvanceButtons'),summary=$('#v532AdvanceTotals');
 const change=fn=>{const next=()=>{fn();void run(advancesPage);};if(!v531GuardNavigation(next))next();};
 host.querySelectorAll('[data-v532-mode]').forEach(b=>b.onclick=()=>change(()=>{a.mode=b.dataset.v532Mode;a.fid=null;a.transactions=false;}));
 host.querySelectorAll('[data-v532-step]').forEach(b=>b.onclick=()=>change(()=>{const n=Number(b.dataset.v532Step);a.day=v500ShiftDay(n<0?range.start:range.end,n);}));
 $('#v532Register').onclick=v532AdvanceRegister;
 $('#v532Transactions').onclick=()=>change(()=>{a.transactions=!a.transactions;});
 const search=$('#v532AdvanceSearch');
 if(a.transactions){
   const tx=await api('/api/v2/advances/register?'+qs({...range,...(a.fid?{customer_id:a.fid}:{})}),'GET',null,{fresh:true,persist:false});if(!active())return;
   const names=new Map(rows.map(r=>[Number(r.customer_id),r])),list=tx.rows;
   let editing=false;
   function paintTx(){const filtered=list.filter(r=>!search||v532Filter(names.get(Number(r.customer_id))||{},search.value,''));buttons.innerHTML=v532AgreementButtons(false,!editing&&filtered.some(r=>r.editable));buttons.querySelector('[data-v532-edit]')?.addEventListener('click',()=>{editing=true;paintTx();});if(editing)buttons.innerHTML='<button type="button" class="btn outline" id="v532StopEdit">'+t('पूर्ण','Done')+'</button>';
    buttons.querySelector('#v532StopEdit')?.addEventListener('click',()=>{editing=false;paintTx();});
    grid.innerHTML=v532Grid([[t('दिनांक','Date'),''],[t('रोल','Roll'),''],[t('शेतकरी','Farmer'),''],[t('अॅडव्हान्स ₹','Given ₹'),''],[t('रोख परतफेड ₹','Cash repayment ₹'),''],[t('बिल कपात ₹','Bill deduction ₹'),''],['','']],filtered.map(r=>{const f=names.get(Number(r.customer_id));return '<tr><td>'+clean(r.date.slice(8)+'/'+r.date.slice(5,7))+'</td><td>'+clean(f?.code||'')+'</td><td>'+clean(f?.name||r.customer_id)+'</td>'+['issue','repay','bill'].map(k=>'<td>'+ (r.kind===k?v532Money(r.amount):'—')+'</td>').join('')+'<td>'+(editing&&r.editable?'<button type="button" class="btn outline" data-v532-correct="'+list.indexOf(r)+'">✎</button>':r.editable?'':'🔒')+'</td></tr>';}).join(''));
    grid.querySelectorAll('[data-v532-correct]').forEach(b=>b.onclick=()=>v500CorrectAdvance(list[Number(b.dataset.v532Correct)],()=>run(advancesPage)));v532BindGrid(grid.querySelector('.v532-scroll'),{readOnly:true});
   }
   summary.innerHTML=v532Summary([['अॅडव्हान्स बाकी',v532Money(tx.outstanding)]]);if(search)search.oninput=()=>{a.q=search.value;paintTx();};paintTx();return;
 }
 let editor=null;
 function paint(e){
  const filtered=rows.filter(r=>person||v532Filter(r,a.q,''));
  const settingsFields=['installment_total','annual_interest_rate'];
  const labels=v532FieldNames(),allowed=state.session?.role==='OWNER'&&mode==='farmer'&&rows.some(r=>r.settings.allowed.some(k=>settingsFields.includes(k)));
  buttons.innerHTML=v532AgreementButtons(!!e,allowed);
  buttons.querySelector('[data-v532-edit]')?.addEventListener('click',()=>{editor=v532AgreementEditor(host,rows,paint,'/api/v2/advances/worksheet/agreements',()=>run(advancesPage),settingsFields);paint(editor);host.querySelector('[data-v532-field]')?.focus();});
  const identity=[[t('रोल','Roll'),'v532-frozen v532-roll'],[t('शेतकरी','Farmer'),'v532-frozen v532-name']];
  const read=(r,key)=>{const v=r.settings.values[key];return '<td>'+clean(key==='annual_interest_rate'?(r.settings.interest_basis==='PER_TERM'?(r.settings.interest_rate==null?'—':v532Format(r.settings.interest_rate,4)+'% / '+t('बिल','term')):v==null?'—':v532Format(v,4)+'%'):v532Money(v))+'</td>';};
  if(mode==='farmer'){
   const cols=[['balance',t('बाकी अॅडव्हान्स ₹','Outstanding ₹')],['projected_repaid',t('कपात (अंदाज)','Deduction estimate')],['projected_interest',t('व्याज (अंदाज)','Interest estimate')]];
   summary.innerHTML=totals(cols);
   grid.innerHTML=v532Grid([...identity,[cols[0][1],''],...settingsFields.map(k=>[labels[k],'']),...cols.slice(1).map(c=>[c[1],''])],filtered.map(r=>'<tr>'+v532Identity(r,true)+'<td>'+v532Money(r.balance)+'</td>'+settingsFields.map(k=>e?e.cell(r,k):read(r,k)).join('')+cols.slice(1).map(([k])=>'<td>'+v532Money(r[k])+'</td>').join('')+'</tr>').join(''),'<th colspan="2">'+t('एकूण','Total')+'</th><td>'+v532Money(v532Total(filtered,'balance'))+'</td><td></td><td></td>'+cols.slice(1).map(([k])=>'<td>'+v532Money(v532Total(filtered,k))+'</td>').join(''));
  }else{
   summary.innerHTML=mode==='term'?totals(termCols.filter(([k])=>['opening','issued','cash_repaid','bill_repaid','balance'].includes(k))):v532Summary([[t('बाकी अॅडव्हान्स','Outstanding'),v532Money(person?.balance)],[labels.installment_total,v532Money(person?.settings.values.installment_total)],[labels.annual_interest_rate,person?.settings.interest_rate==null?'—':v532Format(person.settings.interest_rate,4)+'% / '+(person.settings.interest_basis==='PER_TERM'?t('बिल','term'):t('वर्ष','year'))]]);
   grid.innerHTML=v532Grid([...(person?[[t('टर्म','Term'),'v532-frozen v532-period']]:identity),...termCols.map(c=>[c[1],'']),[t('स्थिती','Status'),'']],filtered.map(r=>'<tr>'+(person?'<td class="v532-frozen v532-period">'+clean(compactTermLabel(r))+'</td>':v532Identity(r,true))+termCols.map(([k])=>'<td>'+v532Money(r[k])+'</td>').join('')+'<td>'+clean(r.status==='FINALIZED'?t('अंतिम','Finalized'):r.status==='ESTIMATE'?t('अंदाज','Estimate'):t('चालू','Open'))+(!r.reconciled?' · '+t('तपासा','Review'):'')+'</td></tr>').join(''),person?'':'<th colspan="2">'+t('एकूण','Total')+'</th>'+termCols.map(([k])=>'<td>'+v532Money(v532Total(filtered,k))+'</td>').join('')+'<td></td>');
  }
  if(data.projection_partial)summary.insertAdjacentHTML('beforeend','<p class="small-muted">'+t('काही बिलांचे अंदाज उपलब्ध नाहीत.','Some bill estimates unavailable.')+'</p>');
  if(!filtered.length)grid.insertAdjacentHTML('beforeend','<p class="small-muted">'+t('नोंदी नाहीत','No matching records')+'</p>');
  grid.querySelectorAll('[data-v532-farmer]').forEach(b=>b.onclick=()=>change(()=>{a.fid=Number(b.dataset.v532Farmer);a.transactions=false;}));
  if(e)e.bind();else v532BindGrid(grid.querySelector('.v532-scroll'),{readOnly:true});
 }
 if(search)search.oninput=()=>{a.q=search.value;paint(editor);};
 paint(null);
}

const v500Advance={scope:null,tab:'hub',day:null,centre:'',farmer:'',roll:'',amount:'',installment:'',request:null,seq:0,history:'term',busy:false,quote:null};
function v500ShiftDay(day,delta){const d=new Date(day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+delta);return d.toISOString().slice(0,10);}
function v500DateNav(day,id,nextDisabled=false){return `<div class="v500-date-nav"><button type="button" data-${id}="-1" aria-label="${t('मागील दिवस','Previous day')}">‹</button><strong>${clean(day.split('-').reverse().join('/'))}</strong><button type="button" data-${id}="1" aria-label="${t('पुढील दिवस','Next day')}" ${nextDisabled?'disabled':''}>›</button></div>`;}
function v500AdvanceDirty(){return !!(v500Advance.scope===ownerOfflineScope()&&(v500Advance.amount||v500Advance.installment||v500Advance.busy));}
function v500AdvanceReset(){Object.assign(v500Advance,{farmer:'',roll:'',amount:'',installment:'',request:null,quote:null});}
function v500AdvanceRate(rate){return rate?clean(rate.rate)+'% / '+(rate.basis==='ANNUAL'?t('वर्ष','year'):t('बिल (जुना)','term (legacy)')):'—';}
async function advancesPage(){
 const u=v500Advance,scope=ownerOfflineScope();if(u.scope!==scope){v500AdvanceReset();Object.assign(u,{scope,tab:'hub',day:dairyDay(),centre:'',history:'term'});}
 if(u.tab==='hub'){
  $('#view').innerHTML='<div class="v524-hub v524-three">'+[['issue','advance',t('अॅडव्हान्स द्या','Give advance')],['repay','receipt',t('परतफेड जमा','Record repayment')],['history','archive',t('सर्व अॅडव्हान्स','All advances')]].map(([id,icon,label])=>'<button type="button" data-advance-tab="'+id+'" class="v524-tile"><span>'+dairyNavIcon(icon)+'</span><b>'+label+'</b></button>').join('')+'</div>';
  $$('[data-advance-tab]').forEach(b=>b.onclick=()=>{u.tab=b.dataset.advanceTab;u.day=dairyDay();v500AdvanceReset();void go('advances');});v520CardKeys($('.v524-hub'),'.v524-tile');return;
 }
 if(u.tab==='history')return v532AdvancePage();
 const seq=++u.seq,initialDay=u.day,history=u.tab==='history',range=history?termFor(initialDay):{start:initialDay,end:initialDay};let day=initialDay;
 const active=()=>scope===ownerOfflineScope()&&seq===u.seq&&state.page==='advances';
 await loadFinancialFarmers();if(!active())return;
 const people=state.customers.filter(f=>f.active!==false),farmer=id=>people.find(f=>String(f.id)===String(id));
 if(state.centers.length===1)u.centre=String(state.centers[0].id);
 const tabs=[['issue',t('अॅडव्हान्स दिली','Advance given')],['repay',t('परतफेड जमा','Repayment received')],['history',t('सर्व अॅडव्हान्स','All advances')]];
 const fields=u.tab==='issue'?input('v500Installment',t('हप्ता ₹ / बिल','Installment per bill'),u.installment,'number','min="0" step="0.01" inputmode="decimal"'):'';
 $('#view').innerHTML=`<section class="panel finance-compact v500-advance v524-advance v532-advance-entry"><h3 class="v524-subtitle">${tabs.find(([id])=>id===u.tab)?.[1]||''}</h3>${history?`<div class="tabs"><button type="button" class="tab ${u.history==='term'?'active':''}" data-advance-mode="term">${v524FilterIcon('term')}${t('टर्मनुसार','By term')}</button><button type="button" class="tab ${u.history==='farmer'?'active':''}" data-advance-mode="farmer">${v524FilterIcon('farmer')}${t('शेतकऱ्यानुसार','By farmer')}</button></div><div class="v500-date-nav"><button type="button" data-advance-term="-1">‹</button><b>${clean(range.start.split('-').reverse().join('/'))} — ${clean(range.end.split('-').reverse().join('/'))}</b><button type="button" data-advance-term="1" ${range.end>=dairyDay()?'disabled':''}>›</button></div>`:'<div class="v500-date-nav"><b>'+clean(compactTermLabel(termFor(day)))+'</b></div>'}
 ${history?'':`<div id="v513AdvanceCount" class="v513-register-count"></div><div class="v500-balance"><span>${t('एकूण बाकी अॅडव्हान्स','Total outstanding')}</span><strong id="v500AdvanceTotal">—</strong></div>`}
 ${!history||u.history==='farmer'?`<form id="v500AdvanceForm" class="v500-register-form">${!history?input('v500AdvanceDay',t('तारीख','Date'),day,'date','required max="'+dairyDay()+'"'):''}<div class="v500-roll-line">${input('v500AdvanceRoll',t('रोल नंबर','Roll number'),u.roll,'text','inputmode="numeric" autocomplete="off" enterkeyhint="next" data-marathi-phonetic="off"')}${state.centers.length>1?select('v500AdvanceCentre',t('केंद्र','Centre'),[['',t('सर्व केंद्रे','All centres')],...state.centers.map(c=>[c.id,c.name])],u.centre):''}</div><div class="v500-roll-name" id="v500AdvanceName" aria-live="polite"></div>${!history?`<div class="v500-form-pair">${input('v500AdvanceAmount',u.tab==='issue'?t('अॅडव्हान्स रक्कम ₹','Advance amount ₹'):t('जमा रक्कम ₹','Repayment amount ₹'),u.amount,'number','min="0.01" step="0.01" inputmode="decimal" required')}${fields}</div><div id="v500AdvanceQuote" class="v500-quote" aria-live="polite"></div><button class="btn primary v500-save" type="submit">${t('जतन व पाठवा','Save & send')}</button>`:''}</form>`:''}<div id="v500AdvanceRows">${loading()}</div></section>`;
 const host=$('#v500AdvanceRows'),form=$('#v500AdvanceForm'),roll=$('#v500AdvanceRoll');
 let quoteSeq=0;
 const refresh=async()=>{
  const fid=history&&u.history==='farmer'?u.farmer:'';
  if(history&&u.history==='farmer'&&!fid){host.innerHTML='<p class="small-muted">'+t('रोल नंबर भरा','Enter roll number')+'</p>';return;}
  try{const data=await api('/api/v2/advances/register?'+qs({...range,...(fid?{customer_id:fid}:{})}),'GET',null,{fresh:true,persist:false});
   if(!active()||!host.isConnected||fid!==(history&&u.history==='farmer'?u.farmer:''))return;if($('#v500AdvanceTotal'))$('#v500AdvanceTotal').textContent=money(data.outstanding);
   const rows=data.rows.filter(r=>history||r.kind===u.tab);
   if(history){
    const totals={issue:0,repay:0,bill:0};for(const r of rows)if(r.kind in totals)totals[r.kind]+=Math.round(Number(r.amount)*100);
    const byFarmer=u.history==='farmer',label=r=>r.kind==='issue'?t('अॅडव्हान्स दिली','Advance given'):r.kind==='bill'?t('बिलातून कपात','Bill deduction'):t('परतफेड जमा','Cash repayment');
    host.innerHTML=`<div class="v512-advance-totals"><div><small>${t('या टर्ममध्ये अॅडव्हान्स दिली','Advances this term')}</small><b>${money(totals.issue/100)}</b></div><div><small>${t('या टर्ममध्ये परतफेड','Cash repaid this term')}</small><b>${money(totals.repay/100)}</b></div>${totals.bill?`<div><small>${t('बिलातून कपात (रोख नाही)','Bill deductions (non-cash)')}</small><b>${money(totals.bill/100)}</b></div>`:''}</div><table class="v512-advance-table"><colgroup><col style="width:54px"><col><col style="width:23%"><col style="width:23%"><col style="width:28px"></colgroup><thead><tr><th>${t('दिनांक','Date')}</th><th>${byFarmer?t('तपशील','Details'):t('रोल · शेतकरी','Roll · Farmer')}</th><th>${t('अॅडव्हान्स ₹','Given ₹')}</th><th>${t('परतफेड ₹','Repaid ₹')}</th><th aria-label="${t('दुरुस्ती','Edit')}">✎</th></tr></thead><tbody>${rows.slice().sort((a,b)=>a.date.localeCompare(b.date)||a.id-b.id).map(r=>{const f=farmer(r.customer_id),i=rows.indexOf(r);return `<tr><td>${clean(r.date.slice(8)+'/'+r.date.slice(5,7))}</td><td>${byFarmer?clean(label(r)):`<b>${clean(f?f.code+' · '+f.name:r.customer_id)}</b><small>${clean(label(r))}</small>`}</td><td class="v500-debit">${r.kind==='issue'?money(r.amount):'—'}</td><td class="v500-credit">${r.kind!=='issue'?money(r.amount):'—'}</td><td>${r.editable?`<button type="button" class="v500-icon" data-correct-advance="${i}" aria-label="${t('दुरुस्ती','Edit')}">✎</button>`:'🔒'}</td></tr>`;}).join('')}</tbody><tfoot><tr><th colspan="2">${t('एकूण','Total')}</th><th>${money(totals.issue/100)}</th><th title="${t('रोख आणि बिलातून कपात','Cash and bill deductions')}">${money((totals.repay+totals.bill)/100)}</th><th></th></tr></tfoot></table>${rows.length?'':`<p class="small-muted">${t('या टर्ममध्ये व्यवहार नाहीत','No transactions in this term')}</p>`}`;
    host.querySelectorAll('[data-new-advance]').forEach(b=>b.onclick=()=>{u.tab=b.dataset.newAdvance;u.day=dairyDay();u.amount='';u.installment='';u.request=null;void run(advancesPage);});
   }else host.innerHTML=rows.length?rows.map((r,i)=>{const f=farmer(r.customer_id);return `<div class="v500-transaction"><div><b>${clean(f?f.code+' · '+f.name:r.customer_id)}</b><small>${clean(r.date.split('-').reverse().join('/'))} · ${clean(f?centerLabel(f.center_id):'')}</small></div><strong class="${r.kind==='issue'?'v500-debit':'v500-credit'}">${money(r.amount)}</strong>${r.editable?'<button type="button" class="v500-icon" data-correct-advance="'+i+'" aria-label="'+t('दुरुस्ती','Edit')+'">✎</button>':''}</div>`;}).join(''):`<p class="small-muted v500-empty">${t('नोंदी नाहीत','No entries')}</p>`;
   host.querySelectorAll('[data-correct-advance]').forEach(b=>b.onclick=()=>v500CorrectAdvance(rows[Number(b.dataset.correctAdvance)],refresh));

  }catch(e){if(active()&&host.isConnected){host.innerHTML='<p class="small-muted">'+t('माहिती मिळाली नाही.','Could not load entries.')+' <button type="button" class="btn outline">'+t('पुन्हा प्रयत्न करा','Retry')+'</button></p>';host.querySelector('button').onclick=refresh;}}
 };
 const resolve=async()=>{
  if(!roll)return;u.roll=roll.value;u.centre=value('v500AdvanceCentre')||u.centre;
  if($('#v500AdvanceCentre'))u.centre=value('v500AdvanceCentre');
  const matches=DairyAIRegister486.rollMatches(people,u.roll,u.centre);
  const f=matches.length===1?matches[0]:null;u.farmer=f?String(f.id):'';u.quote=null;
  const name=$('#v500AdvanceName'),out=$('#v500AdvanceQuote'),n=++quoteSeq;
  name.textContent=f?f.name+' · '+centerLabel(f.center_id):matches.length>1?t('केंद्र निवडा','Choose centre'):u.roll?t('रोल तपासा','Check roll'):'';
  if(out){out.textContent='';out._paint=null;}if(history){await refresh();return;}if(!f)return;
  try{const q=await api('/api/v2/advances/register/quote?'+qs({customer_id:f.id,day}),'GET',null,{fresh:true,persist:false});
    if(!active()||n!==quoteSeq||!out.isConnected)return;u.quote=q;
    const paint=()=>{out.innerHTML=u.tab==='issue'?`<span>${t('अॅडव्हान्स व्याज','Advance interest')}</span><b>${v500AdvanceRate(q.interest)}</b>`:`<span>${t('बाकी अॅडव्हान्स','Outstanding principal')} <b>${money(q.outstanding)}</b></span><span>${t('जमा केल्यावर बाकी','After repayment')} <b>${money(Math.max(0,Number(q.outstanding)-Number(u.amount||0)))}</b></span>`;};out._paint=paint;paint();
  }catch(e){if(active()&&n===quoteSeq&&out.isConnected){out.textContent=t('हिशोब मिळाला नाही · पुन्हा प्रयत्न करा','Could not load calculation · retry');}}
 };
 if(form){
  let timer;roll.oninput=()=>{u.roll=roll.value;u.farmer='';u.quote=null;quoteSeq++;if(history)host.innerHTML='<p class="small-muted">'+t('रोल नंबर भरा','Enter roll number')+'</p>';clearTimeout(timer);const matches=DairyAIRegister486.rollMatches(people,u.roll,value('v500AdvanceCentre')||u.centre);$('#v500AdvanceName').textContent=matches.length===1?matches[0].name:matches.length>1?t('केंद्र निवडा','Choose centre'):'';timer=setTimeout(resolve,180);};
  roll.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(timer);void resolve().then(()=>{if(!u.farmer)return;if(!history)$('#v500AdvanceAmount')?.focus();});}};
  if($('#v500AdvanceCentre'))$('#v500AdvanceCentre').onchange=()=>{clearTimeout(timer);void resolve();};
  form.oninput=e=>{if(e.target.id==='v500AdvanceAmount'){u.amount=e.target.value;$('#v500AdvanceQuote')?._paint?.();}if(e.target.id==='v500Installment')u.installment=e.target.value;};
  form.onsubmit=e=>{e.preventDefault();void run(async()=>{
   if(u.busy)return;clearTimeout(timer);const f=DairyAIRegister486.rollMatches(people,roll.value,$('#v500AdvanceCentre')?value('v500AdvanceCentre'):u.centre);
   if(f.length!==1)throw Error(t('रोल व केंद्र तपासा','Check roll and centre'));u.farmer=String(f[0].id);
   if(history){await refresh();return;}
   if(!(Number(u.amount)>0)||!form.reportValidity())throw Error(t('रक्कम तपासा','Check amount'));
   const body=u.tab==='issue'?{customer_id:f[0].id,advance_date:day,principal:u.amount,installment:u.installment||'0',note:'',term_interest_rate:null}:{customer_id:f[0].id,paid_on:day,amount:u.amount};
   const sig=JSON.stringify([u.tab,body]);if(u.request?.sig!==sig)u.request={sig,id:milkRequestId()};
   u.busy=true;const controls=[...form.elements];controls.forEach(el=>el.disabled=true);
   try{await post('/api/v2/advances/register/'+u.tab,{...body,request_id:u.request.id});if(!active())return;v500AdvanceReset();roll.value='';$('#v500AdvanceAmount').value='';if($('#v500Installment'))$('#v500Installment').value='';$('#v500AdvanceName').textContent='';$('#v500AdvanceQuote').textContent='';toast(t('नोंद जतन झाली · संदेश रांगेत','Saved · message queued'));void v486TodayCount($('#v513AdvanceCount'),u.tab==='issue'?'advance':'repay',api);void refresh();}
   finally{u.busy=false;controls.forEach(el=>el.disabled=false);if(active()&&!u.amount)roll.focus();}
  });};
  if(!history){
 const dateField=$('#v500AdvanceDay');dateField.onchange=()=>{if(!validCalendarDate(dateField.value)||dateField.value>dairyDay()){dateField.value=day;return;}day=u.day=dateField.value;range.start=range.end=day;void resolve();void refresh();};
 window.DairyAIEntryKeys?.bind(form,{fields:()=>['#v500AdvanceRoll',...($('#v500AdvanceCentre')&&(!value('v500AdvanceCentre')||document.activeElement?._v513Select?.id==='v500AdvanceCentre')?['#v500AdvanceCentre']:[]),'#v500AdvanceAmount',...($('#v500Installment')?['#v500Installment']:[])].map($),validate:el=>el===roll?!!DairyAIRegister486.rollMatches(people,roll.value,$('#v500AdvanceCentre')?value('v500AdvanceCentre'):u.centre).length:el.reportValidity(),save:()=>form.requestSubmit()});
 }
 if(u.roll)void resolve();
 }
 const change=(fn,retainFarmer=false)=>{if(u.busy)return;if(v500AdvanceDirty()&&!confirm(t('अपूर्ण नोंद सोडायची?','Discard the unfinished entry?')))return;const roll=u.roll;v500AdvanceReset();if(retainFarmer)u.roll=roll;fn();void run(advancesPage);};
 $$('[data-advance-tab]').forEach(b=>b.onclick=()=>change(()=>{u.tab=b.dataset.advanceTab;}));
 $$('[data-advance-mode]').forEach(b=>b.onclick=()=>change(()=>{u.history=b.dataset.advanceMode;}));
 $$('[data-advance-day]').forEach(b=>b.onclick=()=>change(()=>{u.day=v500ShiftDay(day,Number(b.dataset.advanceDay));}));
 $$('[data-advance-term]').forEach(b=>b.onclick=()=>change(()=>{u.day=Number(b.dataset.advanceTerm)<0?v500ShiftDay(range.start,-1):v500ShiftDay(range.end,1);},u.history==='farmer'));
 if(!history)void v486TodayCount($('#v513AdvanceCount'),u.tab==='issue'?'advance':'repay',api);await refresh();
}
function v500CorrectAdvance(row,refresh){
 let request=null;
 showModal(t('अॅडव्हान्स नोंद दुरुस्ती','Correct advance entry'),input('v500CorrectAmount',t('रक्कम ₹','Amount ₹'),row.amount,'number','min="0.01" step="0.01"')+(row.kind==='issue'?input('v500CorrectInstallment',t('हप्ता ₹ / बिल','Installment per bill'),row.installment,'number','min="0" step="0.01"'):'')+'<p class="small-muted">'+t('दुरुस्तीचा संदेश शेतकऱ्याला पाठवला जाईल.','The farmer will receive a correction message.')+'</p>',`<button class="btn primary" type="button" id="v500CorrectSave">${t('जतन व पाठवा','Save & send')}</button>`);
 $('#v500CorrectSave').onclick=()=>void run(async()=>{const b=$('#v500CorrectSave'),amount=value('v500CorrectAmount'),installment=row.kind==='issue'?value('v500CorrectInstallment'):null;if(!(Number(amount)>0)||installment!==null&&(installment===''||Number(installment)<0))throw Error(t('रक्कम तपासा','Check amount'));const body={expected_amount:row.amount,expected_installment:row.kind==='issue'?row.installment:null,amount,installment},sig=JSON.stringify(body);if(request?.sig!==sig)request={sig,id:milkRequestId()};b.disabled=true;v500Advance.busy=true;try{await post('/api/v2/advances/register/'+row.kind+'/'+row.id+'/correct',{...body,request_id:request.id});closeModal();toast(t('दुरुस्ती जतन झाली','Correction saved'));await refresh();}finally{v500Advance.busy=false;b.disabled=false;}});
}
let advanceRequestId=null,advanceSaving=false,advanceFarmer=null;
async function advanceDialog(){const [,interest]=await Promise.all([loadFinancialFarmers(),api('/api/v2/advances/interest-rate')]);advanceRequestId=milkRequestId();advanceFarmer=null;showModal(t('नवीन अॅडव्हान्स','New advance'),`<div class="formgrid">${financialFarmerPicker('a')}${input('aAmount',t('अॅडव्हान्स रक्कम','Advance amount'),'','number','step="0.01" min="0.01"')}${input('aInstallment',t('दर १० दिवसांनी कपात','Repayment per term'),'','number','step="0.01" min="0"')}${input('aDate',t('तारीख','Date'),today(),'date')}${input('aNote',t('तपशील (ऐच्छिक)','Notes'))}</div><div class="moneyline"><b>${t('अॅडव्हान्स व्याज दर','Advance interest rate')}</b><span>${clean(interest.current.rate)}% / ${t(interest.current.basis==='ANNUAL'?'वर्ष':'बिल (जुना)',interest.current.basis==='ANNUAL'?'year':'term (legacy)')}</span></div>${JSON.stringify(interest.current)!==JSON.stringify(interest.next)?`<small>${t('पुढील बिलापासून','From next bill')}: ${clean(interest.next.rate)}% / ${t(interest.next.basis==='ANNUAL'?'वर्ष':'बिल',interest.next.basis==='ANNUAL'?'year':'term')} · ${clean(interest.next_start)}</small>`:''}`,btn(t('अॅडव्हान्स जतन','Save advance'),'saveAdvance','primary'));bindSaleFarmerPicker('a','aAmount',c=>{advanceFarmer=c;});$('#aFarmerSearch').focus();}
async function saveAdvance(){if(advanceSaving)return;if(!advanceFarmer||String(advanceFarmer.id)!==value('aCustomer'))throw Error(t('शोधातून शेतकरी निवडा','Select a farmer from the search results'));if(!Number.isFinite(Number(value('aAmount')))||!(Number(value('aAmount'))>0))throw Error(t('अॅडव्हान्स रक्कम भरा','Enter a positive advance amount'));if(value('aInstallment')===''||Number(value('aInstallment'))<0)throw Error(t('प्रति टर्म हप्ता भरा (शून्य असल्यास ०)','Enter repayment per term (0 if none)'));if(!value('aDate'))throw Error(t('तारीख निवडा','Select date'));if(!confirm(t('अॅडव्हान्स नोंदवायचा?','Record this advance?')))return;advanceSaving=true;try{await post('/api/v2/advances',{request_id:advanceRequestId||(advanceRequestId=milkRequestId()),customer_id:Number(advanceFarmer.id),principal:value('aAmount'),installment:value('aInstallment'),advance_date:value('aDate'),note:value('aNote'),term_interest_rate:null});closeModal();toast(t('अॅडव्हान्स जतन झाला','Advance recorded'));await go('advances')}finally{advanceSaving=false}}
async function saveFarmerDifference(el){
 const id=Number(el.dataset.id);
 const per_litre=value('farmerDifferenceRate'),effective_from=value('farmerDifferenceFrom'),note=value('farmerDifferenceNote').trim();
 if(!Number.isFinite(Number(per_litre))||Number(per_litre)<-100||Number(per_litre)>100)throw Error(t('योग्य फरक भरा','Enter a valid difference'));
 if(!effective_from||effective_from<today()||note.length<3)throw Error(t('लागू तारीख व कारण तपासा','Check effective date and reason'));
 await put(`/api/v2/finance/farmers/${id}/difference`,{per_litre,effective_from,note});
 toast(t('फरक नियम जतन झाला','Difference saved'));
 const title=$('#farmerDifferenceTitle'),current=$('#farmerDifferenceCurrent');
 if(title)title.textContent=t('दूध दर फरक','Milk rate difference')+' · '+per_litre+' ₹/L';
 if(current)current.textContent=t('जतन केलेला नियम','Saved rule')+': '+per_litre+' ₹/L · '+effective_from;
}
async function messagesPage(){
 if(!['OWNER','MANAGER'].includes(state.session?.role))throw Error('Owner / manager permission required');
 await refreshCustomers();
 const centers=state.centers?.length?state.centers:(await api('/api/v3/centers')).centers;
 state.centers=centers;
 $('#view').innerHTML=`<section class="panel" style="max-width:660px"><div class="panelhead"><h2>${t('शेतकऱ्यांना एकच संदेश','One message to farmers')}</h2></div>
 <p class="small-muted">${t('दिवाळी, सण किंवा सामान्य माहिती. शब्द बदलून एकदाच जतन करा. सर्व शेतकऱ्यांच्या अ‍ॅपमध्ये संदेश दिसेल.','Edit a single message for Diwali, festivals or updates. Farmers see it in their app.')}</p>
 <div class="actions" style="margin-bottom:12px"><button class="btn outline" data-action="messageTemplate" data-text="दिवाळीच्या हार्दिक शुभेच्छा! 🪔">🪔 ${t('दिवाळी','Diwali')}</button><button class="btn outline" data-action="messageTemplate" data-text="नवीन सूचना: ">✉ ${t('सूचना','Notice')}</button><button class="btn outline" data-action="messageTemplate" data-text="सर्व दूध उत्पादकांना मनःपूर्वक शुभेच्छा!">🎉 ${t('शुभेच्छा','Greetings')}</button></div>
 <div class="field"><label>${t('संदेश (इथेच बदला)','Your message — edit here')}</label><textarea id="singleMessage" rows="5" maxlength="1000" placeholder="${t('शेतकऱ्यांना संदेश लिहा…','Write a message…')}"></textarea></div>
 ${select('messageCenter',t('कोणाला पाठवायचा?','Recipients'),[['',t('सर्व शेतकरी','All farmers')],...centers.map(c=>[c.id,c.name])],'')}
 <p id="messageCounter" class="small-muted">0 / 1000</p>
 <div class="actions">${btn(t('सर्वांच्या अ‍ॅपमध्ये पाठवा','Send in app'),'sendSingleMessage','primary')}</div>
 <details style="margin-top:14px"><summary>${t('WhatsApp वर एका शेतकऱ्याला पाठवा','Send to one farmer on WhatsApp')}</summary>
 ${select('oneWhatsappFarmer',t('शेतकरी निवडा','Select farmer'),[['',t('शेतकरी निवडा','Select farmer')],...state.customers.map(c=>[c.id,`${c.code} · ${c.name}`])],'')}
 ${btn('WhatsApp वर उघडा · Send तुम्ही दाबा','openSingleWhatsapp','outline')}</details>
 <p class="notice">${t('हे अ‍ॅपमधील संदेश आहेत. शेतकऱ्याचे अ‍ॅप उघडे असेल तर नवीन संदेश काही सेकंदात दिसतो. अ‍ॅप बंद असताना Web Push उपलब्ध नाही. WhatsApp/SMS पाठवले जात नाही.','In-app delivery; open farmer apps refresh within seconds. Background Web Push is not configured. No automatic WhatsApp/SMS.')}</p></section>`;
 $('#singleMessage').oninput=e=>$('#messageCounter').textContent=`${e.target.value.length} / 1000`;
}
function messageTemplate(el){const area=$('#singleMessage');if(!area)return;area.value=el.dataset.text;area.dispatchEvent(new Event('input'));area.focus()}
async function sendSingleMessage(){const message=value('singleMessage').trim();if(!message)throw Error(t('संदेश लिहा','Enter a message'));
 if(!confirm(t('हा संदेश निवडलेल्या शेतकऱ्यांच्या अ‍ॅपमध्ये पाठवायचा?','Send this message to the selected farmers in-app?')))return;
 const result=await post('/api/v3/messages/send',{message,center_id:value('messageCenter')?Number(value('messageCenter')):null});
 toast(`${result.recipients} ${t('शेतकऱ्यांना संदेश पाठवला; उघड्या अ‍ॅपमध्ये काही सेकंदांत दिसेल','farmer messages saved; visible in open app shortly')}`);$('#singleMessage').value='';$('#messageCounter').textContent='0 / 1000';}

function openSingleWhatsapp(){
 const message=value('singleMessage').trim();if(!message)throw Error(t('संदेश लिहा','Write a message'));
 const farmer=state.customers.find(c=>c.id===Number(value('oneWhatsappFarmer')));
 if(!farmer)throw Error(t('शेतकरी निवडा','Select farmer'));
 const digits=String(farmer.whatsapp_phone||farmer.phone||'').replace(/\D/g,'');
 const phone=digits.length===10?'91'+digits:digits;
 if(!/^91[6-9]\d{9}$/.test(phone))throw Error(t('शेतकऱ्याचा WhatsApp नंबर तपासा','Check farmer WhatsApp number'));
 location.href=`https://wa.me/${phone}?text=${encodeURIComponent(message)}`;
}

async function anamatPage(){
 const scope=ownerOfflineScope(),history=await api('/api/v2/billing/history'),open=billingOpenWindow(dairyDay(),history);if(state.page!=='anamat'||scope!==ownerOfflineScope())return;
 const before=billingNextDate(open.start,-1),from=state.v495SourceStart||before.slice(0,4)+'-01-01',to=state.v495SourceEnd||before;
 $('#view').innerHTML='<section class="panel v495-distribution"><h2>'+t('अनामत व बक्षीस वाटप','Anamat & Bakshis distribution')+'</h2><p class="small-muted">'+t('या बिलात जमा','Credit to bill')+' · '+clean(compactTermLabel(open))+'</p><div class="formgrid">'+input('v495SourceStart',t('जमा पासून','Accumulated from'),from,'date','max="'+before+'"')+input('v495SourceEnd',t('जमा पर्यंत','Accumulated through'),to,'date','max="'+before+'"')+'</div><button id="v495LoadDistribution" class="btn outline">'+t('पात्र दूध व रक्कम पहा','View eligible milk & amounts')+'</button><div id="v495DistributionRows"></div></section>';decorateWorkspace('payments');
 const host=$('#v495DistributionRows');let seq=0;
 const load=async(initial=false)=>{const serial=++seq,a=value('v495SourceStart'),b=value('v495SourceEnd');if(!a||!b||a>b||b>before)throw Error(t('अंतिम बिलापर्यंतची तारीख निवडा','Select dates before the open bill'));host.textContent=t('हिशोब येत आहे…','Loading balances…');
 const data=await api('/api/v2/combined-distribution?start='+open.start+'&end='+open.end+'&source_start='+a+'&source_end='+b,'GET',null,{fresh:true,persist:false});if(!host.isConnected||serial!==seq||scope!==ownerOfflineScope())return;
 if(initial&&data.saved_source_start&&(data.saved_source_start!==a||data.saved_source_end!==b)){$('#v495SourceStart').value=data.saved_source_start;$('#v495SourceEnd').value=data.saved_source_end;return load(false);}
 state.v495SourceStart=a;state.v495SourceEnd=b;
 host.innerHTML='<p class="small-muted">'+t('फक्त अंतिम बिलात जमा झालेली रक्कम. बक्षीस मूळ जमा दराने; आजच्या दराने नाही.','Only finalized funded balances; Bakshis uses the original accrued amount.')+'</p>'+(data.rows.some(r=>r.has_saved&&!r.selected)?'<p class="notice warn">'+t('पूर्वीचे वाटप आहे. जतन केल्यावर निवड बदलली जाईल.','Existing scheduled distribution will be replaced on save.')+'</p>':'')+'<input id="v495DistSearch" type="search" placeholder="'+t('रोल / नाव शोधा','Search roll / name')+'"><label><input type="checkbox" id="v495DistAll"> '+t('सर्व निवडा','Select all')+'</label><div class="scrolltable"><table class="v495-distribution-table"><thead><tr><th>'+t('शेतकरी','Farmer')+'</th><th>'+t('पात्र दूध','Eligible L')+'</th><th>'+t('अनामत','Anamat')+'</th><th>'+t('बक्षीस','Bakshis')+'</th><th></th></tr></thead><tbody>'+data.rows.map(r=>'<tr data-dist-row="'+r.id+'"><td>'+clean(r.code)+' · '+clean(r.name)+'</td><td>'+ (r.eligible_litres==null?'—':milkDecimal(r.eligible_litres))+'<small>'+t('बक्षीस','Bonus')+': '+(r.bonus_litres==null?'—':milkDecimal(r.bonus_litres))+'</small></td><td>'+money(r.anamat)+'</td><td>'+money(r.bakshis)+'</td><td><input type="checkbox" aria-label="'+clean(r.name)+'" '+(r.selected?'checked':'')+' '+(Number(r.anamat)+Number(r.bakshis)<=0?'disabled':'')+'></td></tr>').join('')+'</tbody></table></div><div class="moneyline"><span>'+t('एकूण जमा','Total credit')+'</span><b id="v495DistTotal"></b></div><button class="btn primary" id="v495DistSave">'+t('बिलात जमा करा','Credit to bill')+'</button>';
 const selected=()=>data.rows.filter(r=>host.querySelector('[data-dist-row="'+r.id+'"] input')?.checked).map(r=>({farmer_id:r.id,anamat:r.anamat,bakshis:r.bakshis}));
 const update=()=>{$('#v495DistTotal').textContent=money(selected().reduce((sum,r)=>sum+Math.round(Number(r.anamat)*100)+Math.round(Number(r.bakshis)*100),0)/100);$('#v495DistSave').disabled=!selected().length&&!data.rows.some(r=>r.has_saved);};
 host.querySelectorAll('[data-dist-row] input').forEach(c=>c.onchange=update);
 $('#v495DistAll').onchange=e=>{host.querySelectorAll('[data-dist-row] input:not(:disabled)').forEach(c=>{if(!c.closest('tr').hidden)c.checked=e.target.checked;});update();};
 $('#v495DistSearch').oninput=e=>{host.querySelectorAll('[data-dist-row]').forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(e.target.value.toLowerCase()));};
 $('#v495DistSave').onclick=()=>run(async()=>{if(value('v495SourceStart')!==a||value('v495SourceEnd')!==b)throw Error(t('पुन्हा तपासा','Refresh eligible amounts'));if(!confirm(t('निवडलेले वाटप या बिलात जमा करायचे?','Credit the selected balances to this bill?')))return;const button=$('#v495DistSave');button.disabled=true;try{await post('/api/v2/combined-distribution',{start:open.start,end:open.end,source_start:a,source_end:b,rows:selected()});Object.assign(state,open);toast(t('बिलासाठी जतन केले','Saved for bill'));await go('billing');}finally{if(button.isConnected)update();}});
 update();};
 $('#v495LoadDistribution').onclick=()=>run(()=>load());if(open.start>open.end){host.textContent=t('चालू उघडे बिल उपलब्ध नाही','No open bill');$('#v495LoadDistribution').disabled=true;}else await load(true);
}
async function settlementCreditsPage(kind){
 const current=termFor(dairyDay());
 if(state.start>=current.start&&state.end<=current.end){
  const scope=ownerOfflineScope(),page=state.page;
  const history=await api('/api/v2/billing/history').catch(e=>{if(cached?.status==='FINALIZED'&&ownerTemporaryReadError(e))return [{id:cached.period_id,start,end,status:'FINALIZED'}];throw e;});
  if(scope!==ownerOfflineScope()||page!==state.page)return;
  const closing=billingOpenWindow(dairyDay(),history);if(closing.start<=closing.end)Object.assign(state,closing);
 }
 const start=state.start,end=state.end,rebate=kind==='REBATE',scope=ownerOfflineScope();
 const data=await api(`/api/v2/settlement-credits/${kind}?start=${start}&end=${end}`);
 if(scope!==ownerOfflineScope()||state.page!==(rebate?'rebates':'anamat')||start!==state.start||end!==state.end)return;
 const rows=data.rows,byId=new Map(rows.map(f=>[Number(f.id),f]));
 $('#view').innerHTML=`<section class="panel finance-compact credit-register">
 <div class="credit-heading"><small>${t('या बिलात जमा','Credit to this bill')}: ${clean(settlementLabel({start,end}))}</small></div>
 ${rebate?`<label class="credit-rate-common">${t('सर्वांसाठी दर ₹/लि.','Rate for all ₹/L')} <input id="creditCommon" type="number" min="0" max="100" step="0.0001" value="0" inputmode="decimal"></label><small class="small-muted">${t('० = या वेळी बक्षीस नाही · फक्त बाकी पात्र दूध','0 = skip this distribution · only unpaid eligible milk')}</small>`:''}
 <input type="search" class="search" id="creditSearch" placeholder="${t('रोल / नाव शोधा','Roll / name')}" aria-label="${t('रोल / नाव शोधा','Roll / name')}">
 ${rows.length?`<table class="credit-table ${rebate?'rebate-table':'anamat-table'}"><thead><tr><th>${t('रोल / शेतकरी','Roll / farmer')}</th><th>${rebate?t('पात्र दूध (लि.)','Eligible L'):t('जमा अनामत','Anamat held')}</th>${rebate?`<th>${t('दर ₹/लि.','₹/L')}</th><th>${t('बक्षीस ₹','Rebate ₹')}</th>`:`<th><label class="credit-select-all"><input type="checkbox" id="creditAll"> ${t('सर्व','All')}</label></th>`}</tr></thead><tbody>${rows.map(f=>`<tr data-credit-id="${f.id}"><td><b>${clean(f.code)}</b> · ${clean(f.name)}${rebate&&f.center_name?`<small class="v473-credit-center">${clean(f.center_name)}</small>`:""}</td><td>${rebate?num(f.available):money(f.available)}${rebate&&Number(f.deferred_amount)>0?`<small class="v473-credit-center">${t('राखीव','Held')} ${money(f.deferred_amount)}</small>`:''}</td>${rebate?`<td><input aria-label="${clean(f.name)} ${t('दर','Rate')}" type="number" min="0" max="100" step="0.0001" inputmode="decimal" value="${clean(Number(f.available)>0?f.value??'0':'0')}" ${Number(f.available)<=0?'disabled':''}></td><td data-credit-result></td>`:`<td><input type="checkbox" aria-label="${clean(f.name)}" ${Number(f.value)>0?'checked':''} ${Number(f.available)<=0?'disabled':''}></td>`}</tr>`).join('')}</tbody></table>`:empty(t('वितरणासाठी रक्कम उपलब्ध नाही','No eligible balance'))}
 <div class="credit-footer"><div>${t('एकूण जमा','Total credit')} <b id="creditTotal"></b></div><button type="button" class="btn primary" id="creditSave" disabled>${rebate?t('बिलात बक्षीस जमा करा','Credit rebate to bill'):t('पूर्ण अनामत बिलात जमा करा','Credit full anamat to bill')}</button></div></section>`;
 const controls=()=>$$('[data-credit-id]'),save=$('#creditSave'),all=$('#creditAll'),existing=rows.some(f=>f.value!==null&&f.value!==undefined&&Number(f.value)>0);let busy=false;
 function update(){
  let cents=0,selected=0,invalid=false;
  for(const tr of controls()){
   const f=byId.get(Number(tr.dataset.creditId)),el=tr.querySelector('input');
   if(rebate){if(el.disabled){tr.querySelector('[data-credit-result]').textContent=money(0);continue;}if(!el.checkValidity()||el.value===''){invalid=true;tr.querySelector('[data-credit-result]').textContent='—';continue;}
    const amount=Math.round((Number(f.available)*Number(el.value)+Number.EPSILON)*100);cents+=amount;if(amount>0)selected++;tr.querySelector('[data-credit-result]').textContent=money(amount/100);
   }else if(el.checked&&!el.disabled){cents+=Math.round(Number(f.available)*100);selected++;}
  }
  if(all){const eligible=controls().filter(tr=>!tr.querySelector('input').disabled&&!tr.hidden);const checked=eligible.filter(tr=>tr.querySelector('input').checked).length;all.checked=eligible.length>0&&checked===eligible.length;all.indeterminate=checked>0&&checked!==eligible.length;}
  $('#creditTotal').textContent=money(cents/100);save.disabled=busy||invalid||(!selected&&!existing)||(!rows.length);
 }
 controls().forEach(tr=>tr.querySelector('input').oninput=update);
 if(all)all.onchange=()=>{for(const tr of controls())if(!tr.hidden&&!tr.querySelector('input').disabled)tr.querySelector('input').checked=all.checked;update();};
 if(rebate)$('#creditCommon').oninput=e=>{if(e.target.value!==''&&e.target.checkValidity())controls().forEach(tr=>{if(!tr.querySelector('input').disabled)tr.querySelector('input').value=e.target.value;});update();};
 $('#creditSearch').oninput=e=>{const q=e.target.value.trim().toLowerCase().replace(/[०-९]/g,c=>String('०१२३४५६७८९'.indexOf(c)));controls().forEach(tr=>{const f=byId.get(Number(tr.dataset.creditId));tr.hidden=/^\d+$/.test(q)?String(f.code)!==q:!tr.textContent.toLowerCase().includes(q);});update();};
 save.onclick=()=>run(async()=>{
  if(busy||save.disabled)return;
  const payload=controls().filter(tr=>rebate?(!tr.querySelector('input').disabled&&Number(tr.querySelector('input').value)>0):(tr.querySelector('input').checked&&!tr.querySelector('input').disabled)).map(tr=>({farmer_id:Number(tr.dataset.creditId),value:rebate?tr.querySelector('input').value:byId.get(Number(tr.dataset.creditId)).available,...(rebate?{expected_litres:byId.get(Number(tr.dataset.creditId)).available}:{})}));
  if(!confirm(rebate?t(`${payload.length} शेतकऱ्यांचे ${$('#creditTotal').textContent} बक्षीस या बिलात जमा करायचे?`,`Credit ${$('#creditTotal').textContent} for ${payload.length} farmers to this bill?`):t(`निवडलेली पूर्ण अनामत ${$('#creditTotal').textContent} बिलात जमा करायची?`,`Credit the full selected balance of ${$('#creditTotal').textContent} to this bill?`)))return;
  busy=true;update();
  try{await post(`/api/v2/settlement-credits/${kind}`,{start,end,rows:payload,full_balance:!rebate});toast(t('बिलासाठी जतन केले','Saved for the bill'));await go('billing');}
  finally{busy=false;if(save.isConnected)update();}
 });update();
}

async function anamatDialog(){await loadFinancialFarmers();const data=await api('/api/v2/anamat-register');const balances=new Map(data.rows.map(f=>[Number(f.id),f.balance]));showModal(t('अनामत वितरण','Pay anamat'),`<div class="formgrid">${financialFarmerPicker('an')}<div id="anAvailable" class="sale-picker-wide"></div>${input('anAmount',t('रक्कम','Amount'),'','number','min="0.01" step="0.01"')}${input('anDate',t('तारीख','Date'),today(),'date')}${input('anNote',t('तपशील','Notes'))}</div>`,btn(t('अनामत वितरण जतन','Record payout'),'saveAnamat','primary'));bindSaleFarmerPicker('an','anAmount',f=>{const balance=f?balances.get(Number(f.id)):null;$('#anAvailable').textContent=balance==null?'':t('उपलब्ध अनामत','Available balance')+': '+money(balance);$('#anAmount').value='';$('#anAmount').max=balance??'0';});}
async function saveAnamat(){const amount=Number(value('anAmount'));if(!Number(value('anCustomer'))||!(amount>0)||amount>Number($('#anAmount').max))throw Error(t('शेतकरी व उपलब्ध रक्कम तपासा','Check farmer and available balance'));if(!confirm(t('प्रत्यक्ष दिलेली अनामत नोंदवायची?','Record an anamat payment already made?')))return;await post('/api/v2/anamat/payout',{customer_id:Number(value('anCustomer')),amount:value('anAmount'),payout_date:value('anDate'),note:value('anNote')});closeModal();toast(t('अनामत दिली','Payout recorded'));await go('anamat');}
let settlementLoad=0;
function settlementLabel(p){const fmt=new Intl.DateTimeFormat(state.lang==='mr'?'mr-IN-u-nu-latn':'en-IN',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});return fmt.format(new Date(p.start+'T00:00:00Z'))+' — '+fmt.format(new Date(p.end+'T00:00:00Z'));}
// A single date label, with shared month/year written just once.
function compactTermLabel(p){
 if(p.start.slice(0,7)!==p.end.slice(0,7))return settlementLabel(p);
 const locale=state.lang==='mr'?'mr-IN-u-nu-latn':'en-IN';
 const day=new Intl.DateTimeFormat(locale,{day:'numeric',timeZone:'UTC'}).format(new Date(p.start+'T00:00:00Z'));
 const end=new Intl.DateTimeFormat(locale,{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}).format(new Date(p.end+'T00:00:00Z'));
 return day+'–'+end;
}
function settlementAdjacent(p,step){const [y,m,d]=(step<0?p.start:p.end).split('-').map(Number);const day=new Date(y,m-1,d+step,12);return termFor(`${day.getFullYear()}-${String(day.getMonth()+1).padStart(2,'0')}-${String(day.getDate()).padStart(2,'0')}`);}
function settlementIssueMarkup(issue,index){
 const anamat=issue.kind==='ANAMAT_SHORTFALL',canEdit=state.session.role==='OWNER'&&navigator.onLine!==false;
 const action=(choice,label)=>`<button type="button" class="btn outline v466-anamat-review" data-issue="${index}" data-choice="${choice}">${label}</button>`;
 return `<article class="v466-settlement-issue"><strong>${clean(issue.code)} · ${clean(issue.name)}</strong><small>${clean(issue.center_name||'')}</small>
 <b>${anamat?t('अनामत रक्कम तपासा','Review Anamat distribution'):t('हिशोब तपासा','Review settlement')}</b>
 ${anamat?`<div class="moneyline"><span>${t('निवडलेली रक्कम','Scheduled')}</span><b>${money(issue.requested)}</b></div><div class="moneyline"><span>${t('उपलब्ध अनामत','Available')}</span><b>${money(issue.available)}</b></div><div class="moneyline"><span>${t('फरक','Shortfall')}</span><b>${money(issue.shortfall)}</b></div>${canEdit?`<div class="actions">${Number(issue.available)>0?action('available',t('उपलब्ध रक्कम वाटप करा','Use available amount')):''}${action('clear',t('या बिलातील वाटप रद्द करा','Remove this term distribution'))}</div>`:''}`:`<p>${clean(issue.message)}</p>`}</article>`;
}
async function resolveAnamatIssue(issue,choice,start,end){
 if(!issue||issue.kind!=='ANAMAT_SHORTFALL'||state.start!==start||state.end!==end)return;
 const amount=choice==='available'?issue.available:'0';
 if(!confirm(t(`या शेतकऱ्याचे वाटप ${money(amount)} करायचे?`,`Change this farmer's scheduled distribution to ${money(amount)}?`)))return;
 await post('/api/v2/billing/anamat-review',{start,end,customer_id:issue.customer_id,expected_value:issue.requested,value:amount});
 await go('billing');
}
// Read-only short-term billing rehearsal. Settings live in this dialog only.
async function openTrialBill(){
 const scope=ownerOfflineScope(),options=await api('/api/v2/billing/trial/options','GET',null,{fresh:true,persist:false});
 if(scope!==ownerOfflineScope()||state.page!=='billing')return;
 const farmers=options.farmers, modes=[['KEEP',t('जसे आहे','As recorded')],['NONE',t('बक्षीस नाही','No bonus')],['DEFERRED',t('दिवाळीला','Diwali')],['IMMEDIATE',t('दरात जमा','In rate')]];
 showModal(t('नमुना बिल','Trial bill'),`<section class="trial-billing">
 <p class="notice warn">${t('फक्त पाहण्यासाठी. खरे बिल, बँक व्यवहार किंवा संदेश तयार होणार नाहीत.','For demonstration only. No real bills, bank payments or messages.')}</p>
 <div class="formgrid">
 ${input('trialStart',t('पासून','From'),options.start,'date','readonly')}
 ${input('trialEnd',t('पर्यंत','To'),options.end,'date',`min="${options.start}" max="${options.end}"`)}
 ${input('trialBonus',t('बक्षीस ₹/लि.','Premium ₹/L'),options.bonus_per_litre,'number','min="0" max="100" step="0.0001"')}
 ${select('trialBasis',t('दरपत्रक','Chart basis'),[['BASE',t('मूळ दर (उदा. 42)','Base rate (e.g. 42)')],['GROSS',t('पूर्ण दर (उदा. 43.50)','Full rate (e.g. 43.50)')]],options.chart_basis)}
 </div>
 <div class="trial-tools"><button id="trialSaved" type="button" class="btn outline">${t('जतन केलेले नियम वापरा','Use saved rules')}</button><button id="trialGroups" type="button" class="btn outline">${t('जुने गाय १/२ गट','Old Cow 1/2 groups')}</button></div>
 <p class="small-muted">${t('फक्त नमुन्यासाठी निवड बदला. रिकामा दर = मूळ नियम. फरक स्वतंत्र दाखवला जाईल.','Change settings for the trial only. Blank rate = original rule. Difference is separate.')}</p>
 <input id="trialSearch" placeholder="${t('रोल / नाव / केंद्र शोधा','Search roll / name / centre')}" aria-label="${t('शेतकरी शोधा','Search farmer')}">
 <div id="trialFarmers" class="trial-farmer-list">${farmers.map(f=>`<article data-trial-farmer="${Number(f.id)}"><div><b>${clean(f.code)} · ${clean(f.name)}</b><small>${clean(f.center)}</small></div><div class="trial-fields"><label>${t('बक्षीस','Bonus')}<select data-mode aria-label="${t('बक्षीस','Bonus')}">${modes.map(([v,l])=>`<option value="${v}">${clean(l)}</option>`).join('')}</select></label>
 <label>${t('अनामत ₹/लि.','Anamat ₹/L')}<input data-anamat type="number" min="0" max="100" step="0.001" inputmode="decimal" placeholder="${clean(f.saved_anamat)}"></label>
 <label>${t('फरक ₹/लि.','Difference ₹/L')}<input data-difference type="number" min="-100" max="100" step="0.0001" inputmode="decimal" placeholder="${clean(f.saved_difference)}"></label></div></article>`).join('')}</div>
 <div id="trialResult" aria-live="polite"></div></section>`,
 `<button id="trialGenerate" class="btn primary">${t('नमुना बिल पहा','Generate trial bills')}</button>`);
 const host=$('.trial-billing'),root=host.querySelector('#trialFarmers'),result=host.querySelector('#trialResult'),generate=$('#trialGenerate');
 let revision=0,printing=false;
 function invalidate(){revision++;result.innerHTML='';}
 function rows(){return [...root.querySelectorAll('[data-trial-farmer]')];}
 const farmerMap=new Map(farmers.map(f=>[Number(f.id),f]));
 host.querySelector('#trialSearch').oninput=e=>{const q=e.target.value.trim().toLocaleLowerCase();for(const row of rows()){const f=farmerMap.get(Number(row.dataset.trialFarmer));row.hidden=!!q&&!(/^\d+$/.test(q)?String(f.code)===q:[f.code,f.name,f.center].join(' ').toLocaleLowerCase().includes(q));}};
 for(const el of host.querySelectorAll('input:not(#trialSearch),select'))el.oninput=invalidate;
 host.querySelector('#trialSaved').onclick=()=>{for(const row of rows()){const f=farmerMap.get(Number(row.dataset.trialFarmer));row.querySelector('[data-mode]').value=f.saved_bakshis;row.querySelector('[data-anamat]').value=f.saved_anamat;row.querySelector('[data-difference]').value=f.saved_difference;}invalidate();};
 host.querySelector('#trialGroups').onclick=()=>{if(!confirm(t('नमुन्यात गाय १ = दिवाळी बक्षीस व ₹२ अनामत, गाय २ = दरात बक्षीस व ₹० अनामत. तपासून बदलू शकता.','For this trial, Cow 1 = Diwali bonus and ₹2 Anamat; Cow 2 = immediate bonus and ₹0 Anamat. Review and edit as needed.')))return;
 for(const row of rows()){const f=farmerMap.get(Number(row.dataset.trialFarmer));if(!['COW1','COW2'].includes(f.category))continue;row.querySelector('[data-mode]').value=f.category==='COW1'?'DEFERRED':'IMMEDIATE';row.querySelector('[data-anamat]').value=f.category==='COW1'?'2':'0';}invalidate();};
 function payload(){
  for(const el of host.querySelectorAll('input[type=number],input[type=date]'))if(!el.checkValidity())throw Error(t('योग्य दर आणि तारीख भरा','Enter valid rates and dates'));
  const changes=rows().map(row=>({farmer_id:Number(row.dataset.trialFarmer),bakshis_mode:row.querySelector('[data-mode]').value,
   anamat_per_litre:row.querySelector('[data-anamat]').value||null,difference_per_litre:row.querySelector('[data-difference]').value||null})).filter(r=>r.bakshis_mode!=='KEEP'||r.anamat_per_litre!==null||r.difference_per_litre!==null);
  if(value('trialBonus')==='')throw Error(t('बक्षीस दर भरा','Enter bonus rate'));
  return {start:value('trialStart'),end:value('trialEnd'),bonus_per_litre:value('trialBonus'),chart_basis:value('trialBasis'),rows:changes};
 }
 async function requestTrial(body,format){
  const pending=await ownerBillingReadiness(body.end);
  if(ownerPendingCount(pending))throw Error(ownerPendingLabel(pending)+' · '+t('फोनमधील नोंदी तपासा','Review Records on this phone'));
  if(navigator.onLine===false||scope!==ownerOfflineScope())throw Error(t('इंटरनेट व तेच खाते आवश्यक','Internet and same account required'));
  const token=state.token;
  const response=await fetch('/api/v2/billing/trial?format='+format,{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store',signal:AbortSignal.timeout?AbortSignal.timeout(120000):undefined});
  if(scope!==ownerOfflineScope()||state.token!==token)throw Error('Account changed');
  if(!response.ok){const e=await response.json().catch(()=>({detail:'HTTP '+response.status}));throw Error(typeof e.detail==='string'?e.detail:JSON.stringify(e.detail));}
  if(format==='json')return response.json();
  if(!response.headers.get('content-type')?.includes(format==='pdf'?'application/pdf':'spreadsheetml'))throw Error('Invalid trial report');
  return response.blob();
 }
 generate.onclick=()=>run(async()=>{
  const body=payload(),seq=++revision;
  generate.disabled=true;result.textContent=t('हिशोब तयार होत आहे…','Calculating trial…');
  try{
   const data=await requestTrial(body,'json');if(!host.isConnected||!$('#dialog').open||seq!==revision)return;
   result.innerHTML=`<h3>${t('नमुना हिशोब','Trial calculation')} · ${clean(data.start)} – ${clean(data.end)}</h3>
   <div class="trial-totals"><span>${t('दूध','Milk')} <b>${money(data.totals.milk_amount)}</b></span><span>${t('अनामत','Anamat')} <b>${money(data.totals.anamat_amount)}</b></span><span>${t('फरक','Difference')} <b>${money(data.totals.difference_amount)}</b></span><span>${t('निव्वळ देय','Trial payable')} <b>${money(data.totals.payable)}</b></span></div>
   ${data.pending_count||data.issues.length?`<p class="notice warn">${num(data.pending_count)} ${t('नोंदी तपासणे बाकी','pending records')}; ${num(data.issues.length)} ${t('हिशोबातील त्रुटी','settlement issues')}. ${t('तपासणी पूर्ण करून पुन्हा पहा','Finish review and regenerate.')}</p>${data.issues.map(i=>`<p>${clean(i.code)} · ${clean(i.name)} — ${clean(i.message)}</p>`).join('')}`:''}
   <div class="trial-results">${data.bills.map(b=>`<article><b>${clean(b.code)} · ${clean(b.name)}</b><div>${milkDecimal(b.litres)} L · ${t('दूध','Milk')} ${money(b.milk_amount)}${Number(b.trial_milk_price_change)?` <small>(${t('मूळ','Original')} ${money(b.trial_original_milk_amount)})</small>`:''}</div><div>${t('अनामत','Anamat')} ${money(b.anamat_amount)} · ${t('फरक','Difference')} ${money(b.difference_amount)}</div><strong>${t('नमुना देय','Trial payable')} ${money(b.payable)}</strong></article>`).join('')}</div>
   <div class="trial-tools"><button class="btn outline" id="trialPDF" ${data.can_export?'':'disabled'}>PDF</button><button class="btn outline" id="trialExcel" ${data.can_export?'':'disabled'}>Excel</button></div>`;
   for(const [id,format] of [['trialPDF','pdf'],['trialExcel','xlsx']]){
    const button=result.querySelector('#'+id);
    button.onclick=()=>run(async()=>{if(printing||seq!==revision)return;printing=true;button.disabled=true;
     try{const blob=await requestTrial({...body,expected_digest:data.digest},format);if(!host.isConnected||!$('#dialog').open||seq!==revision)return;
      const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=`DairyAI_TRIAL_${body.start}_${body.end}.${format}`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
     }finally{printing=false;if(button.isConnected)button.disabled=false;}});
   }
   result.scrollIntoView({block:'start',behavior:'smooth'});
  }catch(e){if(seq===revision)result.textContent='';throw e;}finally{if(generate.isConnected)generate.disabled=false;}
 });
}

function billingNextDate(day,step=1){const d=new Date(day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+step);return d.toISOString().slice(0,10)}
function billingOpenWindow(day,history){const span=termFor(day);let start=span.start;
 for(const p of history.filter(x=>x.status==='FINALIZED'&&x.start<=span.end&&x.end>=span.start).sort((a,b)=>a.start.localeCompare(b.start))){
  if(p.start>start)break;if(p.end>=start)start=billingNextDate(p.end);}
 return {start,end:span.end};
}
function v479Button(label,fn,primary=false){
 const el=document.createElement('button');el.type='button';el.className='btn '+(primary?'primary':'outline');el.textContent=label;
 el.onclick=()=>run(async()=>{el.disabled=true;try{await fn()}finally{if(el.isConnected)el.disabled=false}});return el;
}
function v479Line(host,title,detail,action){
 const row=document.createElement('div');row.className='moneyline';
 const span=document.createElement('span'),name=document.createElement('b'),sub=document.createElement('small');
 name.textContent=title;sub.textContent=detail;span.append(name,sub);row.append(span);if(action)row.append(action);host.append(row);
}
function renderV479BillingControls(preview,open,selection){
 const host=$('#v479BillingControls');if(!host||state.session.role!=='OWNER'||navigator.onLine===false)return;
 const {start,end,finalized,isEarly}=selection;
 if(!finalized&&start===open.start&&open.start<=dairyDay()){
  const actions=document.createElement('div');actions.className='actions';
  if(open.start<open.end&&open.start<=dairyDay()){const date=document.createElement('input');date.type='date';date.min=open.start;date.max=[dairyDay(),billingNextDate(open.end,-1)].sort()[0];date.value=isEarly?end:date.max;date.setAttribute('aria-label',t('अंतिम बिलाची शेवटची तारीख','Early settlement end date'));date.id='v484EarlyEnd';
   const label=document.createElement('label');label.textContent=t('या तारखेपर्यंतचे खरे बिल','Actual bill through date');label.append(date);actions.append(label,v479Button(t('बिल तपासा','Preview actual bill'),async()=>{if(!date.value||!date.checkValidity())throw Error(t('तारीख तपासा','Check the settlement date'));state.start=open.start;state.end=date.value;await go('billing',{billingSubview:'main'})},true));}
  if(actions.childElementCount){const details=document.createElement('details');details.className='compact-disclosure';details.open=isEarly;details.innerHTML='<summary>'+t('लवकर बिल बंद करा','Close bill early')+'</summary>';details.append(actions);host.append(details);}
 }
 if(isEarly){const p=document.createElement('p');p.className='notice warn';p.textContent=t('हा कायमचा हिशोब आहे. पुढील बिल: ','Permanent settlement. Next bill: ')+billingNextDate(end)+' – '+open.end+'. '+t('टर्मचे हप्ते व स्थिर शुल्क शेवटच्या बिलात.','Regular installments and fixed fees are due in the closing bill.');host.append(p);}
 if(preview.platform_bank_blocked){const p=document.createElement('p');p.className='notice warn';p.textContent=t('प्लॅटफॉर्मचे बँक खाते आवश्यक आहे. अॅडमिनशी संपर्क करा.','Platform beneficiary account is required. Ask the platform administrator to configure it.');host.append(p);}
 if(preview.bank_issues?.length&&!['bank','main'].includes(state.billingSubview)){
  const panel=document.createElement('div');panel.className='notice warn v479-bank-list';
  const p=document.createElement('p');p.textContent=preview.bank_issues.length+' '+t('बँक माहिती अपूर्ण · बिले पाठवता येतील; बँक Excel साठी माहिती पूर्ण करा.','bank details needed. Bills can be sent; complete accounts before bank Excel.');panel.append(p);

  panel.append(v479Button(t('पेमेंट Excel मध्ये तपासा','Review payment Excel'),()=>go('billing',{billingSubview:'bank'}),true));
  host.append(panel);
 }
}
async function bulkBankAccounts(){
 showModal(t('Excel मधून बँक खाती','Import bank accounts'),'<div class="stack" id="bulkBankHost"><p></p><input id="bulkBankFile" type="file" accept=".xlsx,.xls,.csv"><div id="bulkBankMap"></div><div id="bulkBankActions"></div><div id="bulkBankRows"></div></div>');
 const host=$('#bulkBankHost'),file=$('#bulkBankFile'),mapping=$('#bulkBankMap'),rows=$('#bulkBankRows');
 host.querySelector('p').textContent=t('जुनी Excel फाईल निवडा. रोल, नाव, खाते क्रमांक आणि IFSC जुळवले जातील. आधीची खाती बदलली जाणार नाहीत.','Select the original workbook. Roll, name, account and IFSC are matched. Existing accounts are never overwritten.');
 let last=null,lastFile=null;const map=()=>Object.fromEntries([...mapping.querySelectorAll('select')].filter(s=>s.value).map(s=>[s.dataset.source,Number(s.value)]));
 const submit=async commit=>{if(!file.files[0])throw Error(t('Excel निवडा','Select workbook'));if(commit&&(lastFile!==file.files[0]||!last))throw Error('Preview again');
  const data=new FormData();data.append('file',file.files[0]);data.append('mapping',JSON.stringify(map()));data.append('commit',String(commit));if(commit)data.append('expected_digest',last.digest);
  return api('/api/v2/bank/customers/import-accounts','POST',data,{persist:false});};
 file.onchange=()=>{last=null;rows.replaceChildren();mapping.replaceChildren()};mapping.onchange=()=>{last=null;rows.replaceChildren()};
 $('#bulkBankActions').append(v479Button(t('तपासा','Preview'),async()=>{
  const r=await submit(false);if(!host.isConnected)return;
  last=r;lastFile=file.files[0];const selected=map();mapping.replaceChildren();rows.replaceChildren();
  for(const k of r.source_centers){const label=document.createElement('label'),select=document.createElement('select');label.textContent=t('Excel केंद्र','Workbook center')+' '+(k||'—');select.dataset.source=k;select.add(new Option(t('नावाने जुळवा','Match by name'),''));for(const c of r.centers)select.add(new Option(c.name,c.id,false,selected[k]===c.id));label.append(select);mapping.append(label);}
  const count=document.createElement('b');count.textContent=r.ready+' '+t('खाती तयार','accounts ready');rows.append(count);
  const list=document.createElement('div');list.className='v479-bank-list';rows.append(list);
  for(const a of r.rows)v479Line(list,a.roll+' · '+a.name,a.reason||a.masked_account+' · '+a.ifsc,document.createTextNode(a.status));
  if(r.ready)rows.append(v479Button(t('जुळलेली खाती जतन करा','Save matched accounts'),async()=>{
   if(!last||!confirm(t('जुळलेली खाती आणि मूळ पासबुक तपासले आहेत?','Have you verified the matched accounts against the source bank records?')))return;
   const saved=await submit(true);closeModal();toast(saved.saved+' '+t('खाती जतन झाली','accounts saved'));await go('billing');
  },true));
 },true));
}
async function applyOpenBakshis(){
 showModal(t('चालू टर्म दूध दर दुरुस्ती','Correct open-term milk rates'),'<div class="stack" id="openBakshisHost"><p></p><label></label><input id="openBakshisDate" type="date"><div id="openBakshisActions"></div><div id="openBakshisRows"></div></div>');
 const host=$('#openBakshisHost'),date=$('#openBakshisDate'),rows=$('#openBakshisRows');
 host.querySelector('p').textContent=t('जतन केलेले बक्षीस नियम वापरून चालू टर्मचे दर तपासा. आधी पाठवलेले दर वाढल्यास दुरुस्तीचा संदेश जाईल.','Review saved Bakshis settings for the open term. Previously sent entries with changed prices or deductions receive a correction message.');
 host.querySelector('label').textContent=t('जतन केलेल्या नियमांची तारीख','Saved settings date');date.value=billingNextDate(dairyDay());date.min=dairyDay();date.max=billingNextDate(dairyDay());
 date.onchange=()=>rows.replaceChildren();
 $('#openBakshisActions').append(v479Button(t('दर तपासा','Preview corrections'),async()=>{
  const settings_date=date.value,r=await post('/api/v2/billing/apply-saved-bakshis',{settings_date});if(!host.isConnected||date.value!==settings_date)return;
  rows.replaceChildren();const p=document.createElement('p');p.textContent=r.start+' – '+r.end+' · '+r.rows+' '+t('नोंदी','entries')+' · +'+money(r.increase);rows.append(p);
  for(const f of r.farmers)v479Line(rows,f.code+' · '+f.name,f.count+' '+t('नोंदी','entries')+' · '+t('दूध रक्कम फरक','Gross change')+' '+money(f.gross_increase??f.increase)+' · '+t('दिवाळी बक्षीस राखीव फरक','Deferred change')+' '+money(f.held_increase??0),document.createTextNode('+'+money(f.increase)));
  rows.append(v479Button(t('दर लागू करा व दुरुस्ती पाठवा','Apply rates and send corrections'),async()=>{
   if(!confirm(t('शेतकऱ्यांशी ठरलेले दर चालू टर्मला लागू करायचे?','Apply the agreed farmer rates to this open term and notify affected farmers?')))return;
   await post('/api/v2/billing/apply-saved-bakshis',{settings_date,expected_digest:r.digest});closeModal();toast(t('दर लागू झाले','Rates applied'));await go('billing');
  },true));
 },true));
}

// v495 documents are a read-only view of the selected term/month. Drafts
// never reach the bank or official PDF endpoints.
function v495ViewTitle(kind,payroll){return kind==='deductions'?t('कपात बदल','Adjust deductions'):kind==='bank'?t('पेमेंट Excel','Payment Excel'):kind==='pdf'?(payroll?t('पगार पावती PDF','Payslip PDF'):t('दूध बिल PDF','Bill PDF')):t('पगार नोंदी','Salary adjustments');}
function v495PaymentCards(finalized,payroll){
 const owner=state.session?.role==='OWNER';
 return '<div class="v495-payment-cards v499-payment-cards">'+[...(owner?['bank']:[]),'pdf',...(owner&&!payroll&&!finalized?['deductions']:[])].map(kind=>{
 const action=payroll?'v495SalaryView':'v495BillView';
 const sub=kind==='deductions'?t('खाद्य व अॅडव्हान्स हप्ता','Feed and advance installment'):kind==='pdf'?(finalized?t('अंतिम बिले पहा व डाउनलोड','View and download finalized bills'):t('तपासा व अंतिम करा','Review and finalize')):(finalized?t('बँक देयके पहा व डाउनलोड','View and download bank payments'):t('अंतिम केल्यावर डाउनलोड','Download after finalization'));
 return '<article class="v495-payment-card v499-card-'+kind+'"><button type="button" class="v495-card-open" data-action="'+action+'" data-kind="'+kind+'"><span class="v495-doc-icon '+kind+'" aria-hidden="true">'+dairyNavIcon(kind==='bank'?'grid':kind==='deductions'?'advance':'receipt')+'</span><span class="v499-card-text"><strong>'+v495ViewTitle(kind,payroll)+'</strong><small>'+sub+'</small></span><span aria-hidden="true">›</span></button></article>';
 }).join('')+'</div>';
}
// In-memory review state only: do not persist bank details or payment tables.
const v502RegisterPositions=new Map();
function v502LegacyCells(r,day){
 return ['PAB_VENDOR',r.mode,r.debit_account_masked,r.name,r.beneficiary_account_masked,r.ifsc,Number(r.amount).toFixed(2),'','',r.mobile_masked,'','',day?.split('-').reverse().join('-'),'','','','','',''];
}
function v502DraftDate(day,format){
 const [y,m,d]=String(day||'').split('-');if(!d)return '';
 return format==='YYYY-MM-DD'?day:format==='DDMMYYYY'?d+m+y:format==='DD/MM/YYYY'?d+'/'+m+'/'+y:d+'-'+m+'-'+y;
}
function v499BankPager(host,rows,selectedDate,options={}){
 const root=host.querySelector('[data-v499-bank]');if(!root)return;
 const shared=window.DairyAIPayouts,kind=options.kind||'FARMER',scope=ownerOfflineScope(),key=scope+'|'+kind+'|'+(kind==='SALARY'?staffUI.run?.id:state.start+'|'+state.end),position=v502RegisterPositions.get(key)||{page:0,query:'',left:0,top:0,expanded:options.draft?false:shared.desktopColumns()};
 if(v502RegisterPositions.size>=8&&!v502RegisterPositions.has(key))v502RegisterPositions.delete(v502RegisterPositions.keys().next().value);
 v502RegisterPositions.set(key,position);
 const pageSize=25;let sequence=0;
 rows=shared.prioritize(rows,options.warning);const warnings=rows.filter(r=>options.warning?.(r)?.warning).length;
 root.innerHTML='<div class="v499-bank-tools"><input type="search" inputmode="numeric" autocomplete="off" placeholder="'+t('रोल नं.','Roll no.')+'" aria-label="'+t('रोल नंबर शोधा','Search roll number')+'">'+(warnings?'<span class="v504-review-label">⚠ '+t('तपासा','Review')+' · '+warnings+'</span>':'')+shared.columnsButton(t)+'</div><div id="bankExcelTable"></div><div class="v496-pdf-picker v499-pagination"><button type="button" class="btn outline" data-prev aria-label="'+t('मागील पान','Previous page')+'">‹</button><span aria-live="polite"></span><button type="button" class="btn outline" data-next aria-label="'+t('पुढील पान','Next page')+'">›</button></div><p class="v502-payment-hint" data-column-note hidden></p>';
 const search=root.querySelector('input'),toggle=root.querySelector('[data-p-more]'),table=root.querySelector('#bankExcelTable'),prev=root.querySelector('[data-prev]'),next=root.querySelector('[data-next]'),note=root.querySelector('[data-column-note]');
 search.value=position.query;
 const opt={t,money,kind,draft:!!options.draft,warning:options.warning,detail:r=>{position.farmer=String(r.customer_id||r.farmer_id||r.line_id);position.restoreFocus=true;return options.detail?.(r);},get expanded(){return position.expanded;}};
 const reviewHeaders=options.draft?(kind==='SALARY'?[[t('मूळ ₹','Base ₹'),'review_base'],[t('भत्ता ₹','Allowance ₹'),'review_allowance'],[t('कपात ₹','Deduction ₹'),'review_deduction']]:[[t('लिटर','Litres'),'review_litres'],[t('जमा ₹','Credits ₹'),'review_gross'],[t('कपात ₹','Deductions ₹'),'review_deduction'],[t('अनामत ₹','Deposit ₹'),'review_anamat'],[t('अॅडव्हान्स ₹','Advance ₹'),'review_advance'],[t('खाद्य ₹','Feed ₹'),'review_feed']]):[];
 const reviewCells=r=>kind==='SALARY'?[r.base,r.allowance,r.deductions].map(x=>x==null?'—':money(x)):[r.litres==null?'—':String(r.litres),...[r.gross,r.deductions,r.anamat,r.advance,r.feed].map(x=>x==null?'—':money(x))];
 if(options.draft){const totals=[...reviewHeaders.map((h,i)=>[h[0],rows.reduce((a,r)=>a+(Number((kind==='SALARY'?[r.base,r.allowance,r.deductions]:[r.litres,r.gross,r.deductions,r.anamat,r.advance,r.feed])[i])||0),0),h[1]]),[t('देय','Payable'),rows.reduce((a,r)=>a+(Number(r.amount)||0),0),'amount']];root.insertAdjacentHTML('afterbegin','<div class="v522-excel-totals">'+totals.map(([label,n,key])=>'<span><small>'+clean(label)+'</small><b>'+(key==='review_litres'?Number(n).toLocaleString('en-IN',{maximumFractionDigits:1}):money(n))+'</b></span>').join('')+'</div>');}
 const paint=async()=>{
  const seq=++sequence,matched=rows.filter(r=>shared.matches(r,search.value));if(position.restoreFocus&&position.farmer){const target=matched.findIndex(r=>String(r.customer_id||r.farmer_id||r.line_id)===position.farmer);if(target>=0)position.page=Math.floor(target/pageSize);}position.page=Math.min(position.page,Math.max(0,Math.ceil(matched.length/pageSize)-1));const first=position.page*pageSize,shown=matched.slice(first,first+pageSize);
  let columns=options.draft?reviewHeaders:ICICI_PREVIEW_HEADERS.map(h=>[h]),visible=shown.map(r=>({...r,file_cells:options.draft?reviewCells(r):r.excluded?[]:v502LegacyCells(r,selectedDate())}));
  const render=()=>{const restore=position.restoreFocus||!!table.querySelector(':focus');table.innerHTML=visible.length?shared.table(visible,columns,opt):empty(t('नोंदी नाहीत','No records'));shared.wireTable(table,visible,opt);const scroll=table.querySelector('.v502-payment-scroll');if(scroll){shared.setColumns(scroll,toggle,position.expanded);scroll.scrollLeft=position.expanded?position.left:0;scroll.scrollTop=position.top||0;scroll.onscroll=()=>{position.left=scroll.scrollLeft;position.top=scroll.scrollTop;};if(restore&&position.farmer){const i=visible.findIndex(r=>String(r.customer_id||r.farmer_id||r.line_id)===position.farmer);if(i>=0){const el=table.querySelector('[data-detail="'+i+'"]');el?.focus({preventScroll:true});el?.scrollIntoView({block:"nearest",inline:"nearest"});}}position.restoreFocus=false;}toggle.disabled=!visible.length||(!columns.length&&!options.draft);};
  render();
  root.querySelector('.v499-pagination span').textContent=matched.length?(first+1)+'–'+(first+shown.length)+' / '+matched.length:'0 / 0';prev.disabled=!position.page;next.disabled=first+pageSize>=matched.length;
  note.hidden=!position.expanded;note.textContent=options.draft?t('हिशोब आणि बँक स्तंभ · फाईलमध्ये फक्त बँकेचे स्तंभ','Accounting and bank columns · only bank columns are exported'):t('खाते क्रमांक झाकलेले · रोल व नाव स्थिर','Accounts masked · roll and name stay fixed');
  if(options.draft&&position.expanded&&shown.length&&!options.skipFields){
   if(navigator.onLine===false){note.textContent=t('ऑफलाइन · बँक स्तंभांसाठी इंटरनेट जोडा','Offline · connect to view bank columns');return;}
   const ids=shown.filter(r=>!r.excluded).map(r=>kind==='SALARY'?r.worker_id:r.customer_id).filter(Boolean);
   if(!ids.length)return;
   try{
    const out=await api('/api/v2/payouts/draft-columns?'+qs({kind,ids:ids.join(',')}),'GET',null,{fresh:true,persist:false});
    if(seq!==sequence||!root.isConnected||scope!==ownerOfflineScope())return;
    columns=[...reviewHeaders,...out.columns];
    visible=shown.map(r=>({...r,file_cells:[...reviewCells(r),...out.columns.map((c,j)=>r.excluded?'':c[1]==='amount'?Number(r.amount).toFixed(2):c[1]==='payment_date'?v502DraftDate(selectedDate(),out.date_format):out.rows[String(kind==='SALARY'?r.worker_id:r.customer_id)]?.[j]||'')]}));
    render();
   }catch(e){if(seq===sequence&&root.isConnected)note.textContent=t('बँक स्तंभ मिळाले नाहीत. पुन्हा पान उघडा.','Bank columns unavailable. Reopen this page.');}
  }
 };
 let timer;search.oninput=()=>{position.query=search.value;position.page=0;position.left=0;position.top=0;clearTimeout(timer);timer=setTimeout(()=>void paint(),120);};search.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(timer);void paint();}};prev.onclick=()=>{clearTimeout(timer);position.page--;position.top=0;void paint();};next.onclick=()=>{clearTimeout(timer);position.page++;position.top=0;void paint();};toggle.onclick=()=>{position.expanded=!position.expanded;position.left=0;void paint();};void paint();return paint;
}
const v502WarningIndex=new WeakMap();
function v502FarmerWarning(r){
 const preview=state.billing;if(!preview)return null;
 if(!v502WarningIndex.has(preview))v502WarningIndex.set(preview,new Map((preview.bills||[]).map(b=>[Number(b.customer_id),v498BillDifference(b,preview.comparison)])));
 return v502WarningIndex.get(preview).get(Number(r.customer_id||r.farmer_id));
}
function v502SalaryWarning(r){
 const run=staffUI.run;if(!run)return null;
 if(!v502WarningIndex.has(run))v502WarningIndex.set(run,new Map(run.lines.map(l=>[Number(l.id),v498AccountingDiff({net:l.net,gross:Number(l.base)+Number(l.allowance),deductions:l.deduction},run.comparison?.rows?.[String(l.worker_id)])])));
 return v502WarningIndex.get(run).get(Number(r.line_id));
}
function v504FarmerAccount(){return v496DrillActive()&&v496Drill.account||null;}
function v504AccountDrafts(id){return termUI.scope===ownerOfflineScope()&&[...termUI.drafts.values()].some(d=>String(d.farmer_id)===String(id)&&d.date>=state.ledgerStart&&d.date<=state.ledgerEnd);}
function v502FarmerDetail(r){
 const id=Number(r.customer_id||r.farmer_id);if(!id)return;
 if(state.billing?.status==='FINALIZED'||state.session?.role!=='OWNER')return run(()=>billDetail(id));
 const b=(state.billing?.bills||[]).find(b=>Number(b.customer_id)===id)||r;
 v496StartDrill('check');if(!v496Drill)return;
 v496Drill.account={id,code:b.code||r.code||'',name:b.name||r.name||'',tab:'milk'};
 state.workflowStage='TERM';state.ledgerStart=state.start;state.ledgerEnd=state.end;
 state.termOpenEntry={farmer:String(id),center:String(b.center_id||''),day:dairyDay()<state.start?state.start:dairyDay()>state.end?state.end:dairyDay(),shift:'morning'};
 return go('check');
}
function v504AccountHeader(){
 const a=v504FarmerAccount(),f=termUI.masterById?.get(a.id);if(f){a.code=f.code;a.name=f.name;}
 return '<section class="v504-account-head"><button class="btn outline" data-action="ownerPageBack" aria-label="'+t('बिलाकडे परत','Back to payment Excel')+'">‹</button><b>'+clean(a.code+' · '+a.name)+'</b><small>'+clean(compactTermLabel({start:state.ledgerStart,end:state.ledgerEnd}))+'</small></section><div class="v487-feed-tabs v504-account-tabs"><button data-account-tab="milk" class="active">'+t('दूध नोंदी','Milk entries')+'</button><button data-account-tab="other">'+t('खाद्य व अॅडव्हान्स','Feed & advance')+'</button></div>';
}
function v504MountAccount(){
 const a=v504FarmerAccount(),panel=$('.compact-term-panel');if(!a||!panel)return;
 panel.insertAdjacentHTML('afterend','<section class="panel v504-account-other" id="v504AccountOther" hidden></section>');
 const switchTab=tab=>{if(termUI.saving)return;if(tab!=='milk'&&v504AccountDrafts(a.id)){toast(t('दूध नोंदी आधी जतन करा','Save milk entries first'),true);return;}a.tab=tab;panel.hidden=tab!=='milk';$('#v504AccountOther').hidden=tab==='milk';$$('[data-account-tab]').forEach(b=>b.classList.toggle('active',b.dataset.accountTab===tab));if(tab==='other')void v504RefreshAccountOther();};
 $$('[data-account-tab]').forEach(b=>b.onclick=()=>switchTab(b.dataset.accountTab));
}
async function v504RefreshAccountOther(offset=0){
 const a=v504FarmerAccount(),host=$('#v504AccountOther');if(!a||!host)return;
 const seq=a.seq=(a.seq||0)+1,active=()=>host.isConnected&&v504FarmerAccount()===a&&a.seq===seq;
 const range={start:state.ledgerStart,end:state.ledgerEnd};host.textContent=t('नोंदी येत आहेत…','Loading entries…');
 try{
 const [feed,adv]=await Promise.all([api('/api/v3/owner/term-ledger/feed?'+qs({...range,farmer_id:a.id,limit:50,offset}),'GET',null,{fresh:true,persist:false}),offset&&a.adv?Promise.resolve(a.adv):api('/api/v2/advances/register?'+qs({...range,customer_id:a.id}),'GET',null,{fresh:true,persist:false})]);if(!active())return;
 a.adv=adv;state.feedRows=feed.rows;
 const emptyRow='<p class="small-muted">'+t('नोंदी नाहीत','No entries')+'</p>';
 host.innerHTML='<h3>'+t('पशुखाद्य','Feed')+'</h3><div class="v504-account-list">'+(feed.rows.map(r=>'<div class="v500-transaction"><div><b>'+clean(r.product)+'</b><small>'+clean(r.date)+' · '+feedQuantity(r.quantity)+' '+clean(feedUnit(r.unit))+'</small></div><strong>'+money(r.line_total)+'</strong>'+(r.editable?'<button type="button" class="v500-icon" data-action="editTermFeed" data-id="'+r.item_id+'" aria-label="'+t('दुरुस्ती','Edit')+'">✎</button>':'')+'</div>').join('')||emptyRow)+'</div><div class="v504-account-pager"><button class="btn outline" data-feed-prev '+(!offset?'disabled':'')+'>‹</button><button class="btn outline" data-feed-next '+(feed.next_offset==null?'disabled':'')+'>›</button></div><h3>'+t('अॅडव्हान्स व परतफेड','Advance & repayment')+'</h3><div class="moneyline"><b>'+t('बाकी अॅडव्हान्स','Outstanding advance')+'</b><strong>'+money(adv.outstanding)+'</strong></div><div class="v504-account-list">'+(adv.rows.map((r,i)=>'<div class="v500-transaction"><div><b>'+t(r.kind==='issue'?'अॅडव्हान्स':r.kind==='bill'?'बिलातून कपात':'परतफेड',r.kind==='issue'?'Advance':r.kind==='bill'?'Bill repayment':'Repayment')+'</b><small>'+clean(r.date)+'</small></div><strong>'+money(r.amount)+'</strong>'+(r.editable?'<button class="v500-icon" data-advance-edit="'+i+'" aria-label="'+t('दुरुस्ती','Edit')+'">✎</button>':'')+'</div>').join('')||emptyRow)+'</div>';
 host.querySelector('[data-feed-prev]').onclick=()=>v504RefreshAccountOther(Math.max(0,offset-50));host.querySelector('[data-feed-next]').onclick=()=>v504RefreshAccountOther(feed.next_offset);
 host.querySelectorAll('[data-advance-edit]').forEach(b=>b.onclick=()=>v500CorrectAdvance(adv.rows[Number(b.dataset.advanceEdit)],()=>v504RefreshAccountOther(offset)));
 }catch(e){if(active())host.textContent=e.message;}
}
function v502SalaryDetail(r){
 const payroll=staffUI.run,line=payroll?.lines.find(l=>Number(l.id)===Number(r.line_id));if(!line)return;
 const diff=v502SalaryWarning(r),editable=payroll.status==='DRAFT'&&state.session.role==='OWNER';
 showModal(clean(line.employee_code+' · '+line.name),'<div class="receipt">'+[ ['मूळ पगार','Base',line.base],...(!editable?[['भत्ता','Allowance',line.allowance],['कपात','Deduction',line.deduction]]:[]),['निव्वळ पगार','Net salary',line.net]].map(([mr,en,v])=>'<div class="moneyline"><span>'+t(mr,en)+'</span><b>'+money(v)+'</b></div>').join('')+'</div>'+(editable?'<div class="formgrid">'+input('v504SalaryAllowance',t('भत्ता','Allowance'),line.allowance,'number','min="0" step="0.01"')+input('v504SalaryDeduction',t('कपात','Deduction'),line.deduction,'number','min="0" step="0.01"')+'</div>':'')+(diff?.warning?v498DifferenceMarkup(diff,payroll.comparison,staffUI.salaryMonth):''),payroll.status==='FINALIZED'?btn(t('PDF डाउनलोड','Download PDF'),'v495SalaryPdf','primary','data-id="'+line.id+'"'):editable?'<button class="btn primary" id="v504SalarySave">'+t('जतन करा','Save')+'</button>':'');
 const save=$('#v504SalarySave');if(save)save.onclick=()=>run(async()=>{const allowance=value('v504SalaryAllowance'),deduction=value('v504SalaryDeduction');if([allowance,deduction].some(v=>v===''||!Number.isFinite(Number(v))||Number(v)<0))throw Error(t('रक्कम तपासा','Check amount'));save.disabled=true;try{await put('/api/v2/payroll/runs/'+payroll.id+'/lines/'+line.id,{expected_version:line.version,allowance,deduction,reason:'Owner confirmed monthly payroll adjustment'});closeModal();await salaryOpen(payroll.id);}finally{save.disabled=false;}});
}
function v499MiniPager(root,rows,markup){
 if(!root)return;
 let page=0;const size=25;
 root.innerHTML='<div data-mini-items></div><div class="v496-pdf-picker v499-pagination"><button class="btn outline" data-mini-prev aria-label="'+t('मागील पान','Previous page')+'">‹</button><span aria-live="polite"></span><button class="btn outline" data-mini-next aria-label="'+t('पुढील पान','Next page')+'">›</button></div>';
 const prev=root.querySelector('[data-mini-prev]'),next=root.querySelector('[data-mini-next]');
 const paint=()=>{const first=page*size,shown=rows.slice(first,first+size);root.querySelector('[data-mini-items]').innerHTML=shown.map(markup).join('');root.querySelector('.v499-pagination span').textContent=(first+1)+'–'+(first+shown.length)+' / '+rows.length;prev.disabled=page===0;next.disabled=first+size>=rows.length;};
 prev.onclick=()=>{page--;paint();};next.onclick=()=>{page++;paint();};paint();
}
function v499BankIssueMarkup(m){return '<div class="moneyline"><span>'+clean(m.code)+' · '+clean(m.name)+'<small>'+clean(m.reason)+'</small></span>'+(m.customer_id?btn('✎','customerBank','outline','data-id="'+Number(m.customer_id)+'"'):btn(t('खाते','Account'),m.code==='DAIRY'?'dairyBank':'goBankSettings','outline'))+'</div>';}
function v495CompactBills(root,rows){
 const activity=rows.filter(b=>b.has_activity||Number(b.payable)||Number(b.outstanding_total));
 root.innerHTML='<div class="v495-list-tools"><input id="v495BillSearch" type="search" placeholder="'+t('रोल / नाव शोधा','Search roll / name')+'"><label><input id="v495AllBills" type="checkbox"> '+t('सर्व','All')+'</label></div><div id="v495BillList"></div>';
 const render=()=>{const q=value('v495BillSearch').toLowerCase();const subset=(check('v495AllBills')?rows:activity).filter(b=>[b.code,b.name,b.center_name].join(' ').toLowerCase().includes(q));$('#v495BillList').innerHTML=subset.map(b=>'<button type="button" class="v495-record" data-action="billDetail" data-id="'+Number(b.customer_id)+'"><span><b>'+clean(b.code)+' · '+clean(b.name)+'</b><small>'+clean(b.center_name||'')+' · '+num(b.litres||0)+' '+t('लि.','L')+'</small></span><strong class="'+amountColor(b.payable)+'">'+money(b.payable)+'</strong><span aria-hidden="true">›</span></button>').join('')||empty(t('नोंदी नाहीत','No records'));};
 $('#v495BillSearch').oninput=render;$('#v495AllBills').onchange=render;render();
}
async function v495BillingDocument(kind,preview,full){
 const host=$('#v495DocumentView'),scope=ownerOfflineScope(),finalized=preview.status==='FINALIZED';if(!host)return;
 if(!full){host.textContent=t('पूर्ण माहिती उपलब्ध नाही. इंटरनेट जोडून पुन्हा पहा.','Full records unavailable. Reopen online.');return;}
 if(kind==='bank'){
  if(state.session.role!=='OWNER')return;
  if(!finalized){
   const rows=preview.bills.filter(b=>b.has_activity||Number(b.payout??b.payable)>0||v498BillDifference(b,preview.comparison)?.warning).map(b=>({code:b.code,name:b.name,customer_id:b.customer_id,litres:b.litres,gross:b.total_earnings,deductions:b.total_deductions,anamat:b.anamat_amount,advance:b.advance_principal,feed:b.feed_amount,amount:b.payout??b.payable,excluded:b.payout_method==='CASH'||Number(b.payout??b.payable)<=0}));
   const bank=rows.filter(r=>!r.excluded).reduce((sum,r)=>sum+Math.round(Number(r.amount)*100),0)/100,cash=preview.bills.filter(b=>b.payout_method==='CASH').reduce((sum,b)=>sum+Math.max(0,Math.round(Number(b.payout??b.payable)*100)),0)/100;
   host.innerHTML='<div class="v502-total"><span>'+t('बँक देय','Bank due')+'</span><b>'+money(bank)+'</b></div>'+(cash?'<p class="v502-payment-hint">'+t('रोख देय (वेगळे)','Cash due (separate)')+' · '+money(cash)+'</p>':'')+((preview.bank_issues||[]).length?'<details class="notice warn"><summary>'+preview.bank_issues.length+' '+t('खाते अपूर्ण','Missing bank details')+'</summary><div data-v499-issues></div></details>':'')+'<div data-v499-bank></div>';
   v499BankPager(host,rows,()=>dairyDay(),{draft:true,warning:v502FarmerWarning,detail:v502FarmerDetail});v499MiniPager(host.querySelector('[data-v499-issues]'),preview.bank_issues||[],v499BankIssueMarkup);return;
  }
  const fallback=target=>{if(!target)return;const rows=preview.bills.filter(b=>Number(b.payout??b.payable)>0||v498BillDifference(b,preview.comparison)?.warning).map(b=>({code:b.code,name:b.name,customer_id:b.customer_id,litres:b.litres,gross:b.total_earnings,deductions:b.total_deductions,anamat:b.anamat_amount,advance:b.advance_principal,feed:b.feed_amount,amount:b.payout??b.payable,excluded:b.payout_method==='CASH'||Number(b.payout??b.payable)<=0}));target.innerHTML='<p class="v502-payment-hint">'+t('अंतिम बिलांची रक्कम · बँक फाईल उपलब्ध नाही','Finalized bill amounts · bank file unavailable')+'</p><div data-v499-bank></div>';v499BankPager(target,rows,()=>dairyDay(),{draft:true,skipFields:true,warning:v502FarmerWarning,detail:v502FarmerDetail});};
  if(navigator.onLine===false){fallback(host);return;}
  host.textContent=t('पेमेंट तपशील लोड होत आहेत…','Loading payment details…');
  if(window.DairyAIPayouts&&await window.DairyAIPayouts.mountOwner(host,{api,t,money,kind:'FARMER',id:preview.period_id,date:dairyDay,token:()=>state.token,valid:()=>scope===ownerOfflineScope()&&state.billing===preview,fixCustomer:id=>customerBankDialog({dataset:{id}}),fixDairy:dairyBankDialog,warning:v502FarmerWarning,detail:v502FarmerDetail,unavailable:fallback}))return;
  if(!host.isConnected||scope!==ownerOfflineScope()||state.billing!==preview)return;
  const result=await api('/api/v2/bank/billing/'+preview.period_id+'/preview?all_rows=true','GET',null,{fresh:true,persist:false});if(!host.isConnected||scope!==ownerOfflineScope()||state.billing!==preview)return;
  state.bankPreview=result;state.bankPeriod=preview.period_id;
  host.innerHTML='<div class="v502-total"><span>'+t('बँक देय','Bank due')+'</span><b>'+money(result.total)+'</b></div>'+(Number(result.cash_total)>0?'<p class="v502-payment-hint">'+t('रोख देय','Cash due')+' · '+money(result.cash_total)+'</p>':'')+input('bankPaymentDate',t('पेमेंट तारीख','Payment date'),dairyDay(),'date')+
  (result.exported_before?'<p class="notice warn">'+t('Excel आधी डाउनलोड झाली आहे. दुबार पेमेंट टाळा.','Previously exported. Avoid duplicate payments.')+'</p>':'')+
  (Number(result.subscription_due)>0?'<p class="notice">'+t('सदस्यत्व भरणा','Subscription included')+': '+money(result.subscription_due)+'</p>':'')+
  (result.missing.length?'<details class="notice warn" open><summary>'+result.missing.length+' '+t('खाते अपूर्ण','Missing bank details')+'</summary><div data-v499-issues></div></details>':'<p class="notice ok">'+t('बँक तपशील तयार','Bank details ready')+'</p>')+
  ((result.cash||[]).length?'<details class="v496-corrections"><summary>'+t('रोख देयके','Cash payouts')+' · '+result.cash.length+'</summary><div data-v499-cash></div></details>':'')+
  '<div data-v499-bank></div><div class="v496-final-dock"><small>'+t('पूर्ण 19 स्तंभ · डाउनलोड म्हणजे पेमेंट नाही','All 19 columns · downloading does not transfer money')+'</small>'+btn('↓ '+t('Excel डाउनलोड व बँक उघडा','Download Excel & open bank'),'v502LegacyFarmerHandoff','primary',result.can_export?'':'disabled')+'<a class="vp-portal" href="https://nextcbi.icici.bank.in/" target="_blank" rel="noopener noreferrer">'+t('बँक उघडा','Open bank')+'</a>'+'</div>';
  const paint=v499BankPager(host,result.preview_rows||[],()=>value('bankPaymentDate'),{warning:v502FarmerWarning,detail:v502FarmerDetail});
  v499MiniPager(host.querySelector('[data-v499-issues]'),result.missing,v499BankIssueMarkup);
  v499MiniPager(host.querySelector('[data-v499-cash]'),result.cash||[],r=>'<div class="moneyline"><span>'+clean(r.code)+' · '+clean(r.name)+'</span><b>'+money(r.amount)+'</b></div>');
  $('#bankPaymentDate').onchange=paint;return;
 }
 const bills=[...preview.bills.filter(b=>b.has_activity||Number(b.payable)||Number(b.outstanding_total)||finalized)].sort((a,b)=>String(a.code).localeCompare(String(b.code),undefined,{numeric:true})||String(a.name).localeCompare(String(b.name)));
 v496DocumentViewer(host,bills,{finalized,label:b=>[b.code,b.name,b.center_name].filter(Boolean).join(' · '),
   key:b=>b.customer_id,restore:v496BillingReviewState(),warning:b=>v498BillDifference(b,preview.comparison),
   difference:b=>v498ShowBillDifference(b),render:async b=>v496ReceiptMarkup(await v496FullBill(b,preview)),
   download:()=>printFinalizedBills(null,preview.period_id),one:b=>printFinalizedBills(Number(b.customer_id),preview.period_id),
   countLabel:t('सर्व बिले PDF डाउनलोड','Download all bills PDF')});
 // PDF stays a dedicated reader; return to choose a different document.
}
const v496SearchText=v=>String(v??'').normalize('NFKC').toLowerCase().replace(/[०-९]/g,x=>'०१२३४५६७८९'.indexOf(x)).trim();
async function v496FullBill(row,preview=state.billing){
 if(row?.bill_breakdown)return row;
 const scope=ownerOfflineScope(),finalized=preview.status==='FINALIZED';
 if(finalized){
  const saved=await window.DairyAIFinalizedBills?.bill(scope,preview.start,preview.end,row.customer_id).catch(()=>null);
  if(saved&&scope===ownerOfflineScope())return saved;
 }
 if(navigator.onLine===false)throw Error(t('हे बिल या फोनवर उपलब्ध नाही','This bill is not cached on this device'));
 const path=finalized?'/api/v2/billing/'+Number(preview.period_id)+'/bill/'+Number(row.customer_id):'/api/v2/billing/draft/bill?'+qs({start:preview.start,end:preview.end,customer_id:row.customer_id});
 const full=await api(path,'GET',null,{fresh:true,persist:false});
 if(scope!==ownerOfflineScope()||state.billing!==preview)throw Error('Billing selection changed');
 if(finalized)void window.DairyAIFinalizedBills?.putBill(scope,preview.start,preview.end,full).catch(()=>{});
 return full;
}
function v496DocumentViewer(host,rows,opt){
 const scope=ownerOfflineScope(),view=state.page;
 let index=0,items=rows,seq=0,onlyWarnings=!!opt.restore?.onlyWarnings,busy=false,queued=false,searchTimer;
 const differences=new Map(rows.map(r=>[r,opt.warning?.(r)]).filter(([,d])=>d?.warning));
 host.innerHTML='<div class="v498-difference-notice" data-v499-warnings></div><div class="v496-pdf-tools"><input type="search" id="v496PdfSearch" autocomplete="off" placeholder="'+t('रोल / नाव / केंद्र शोधा','Search roll / name / centre')+'"><div class="v496-pdf-picker"><button class="btn outline" id="v496PdfPrev" aria-label="'+t('मागील बिल','Previous bill')+'">‹</button><span id="v496PdfPosition" aria-live="polite"></span><button class="btn outline" id="v496PdfNext" aria-label="'+t('पुढील बिल','Next bill')+'">›</button></div></div><div data-v499-difference></div><div class="v496-receipt-host" id="v496Receipt"></div><div class="v496-final-dock">'+(!opt.finalized?'<small>'+t('मसुदा · अंतिम केल्यावर PDF डाउनलोड','Draft · PDF download after finalization')+'</small>':'')+'<button class="btn primary" id="v496PdfAll" '+(opt.finalized&&rows.length&&navigator.onLine!==false?'':'disabled')+'>'+opt.countLabel+' ('+rows.length+')</button>'+(opt.finalized?'<button class="btn outline" id="v496PdfOne">'+t('हे बिल डाउनलोड','Download this bill')+'</button>':'')+'</div>';
 const pos=host.querySelector('#v496PdfPosition'),body=host.querySelector('#v496Receipt'),prev=host.querySelector('#v496PdfPrev'),next=host.querySelector('#v496PdfNext'),one=host.querySelector('#v496PdfOne'),search=host.querySelector('#v496PdfSearch'),warn=host.querySelector('[data-v499-warnings]'),detail=host.querySelector('[data-v499-difference]');
 const key=opt.key||((r)=>r.id);
 const current=()=>host.isConnected&&scope===ownerOfflineScope()&&view===state.page;
 const paint=async()=>{
  const n=++seq,row=items[index];prev.disabled=index===0||!row;next.disabled=!row||index>=items.length-1;if(one)one.disabled=!row||navigator.onLine===false;
  pos.textContent=row?(index+1)+' / '+items.length+' · '+opt.label(row):t('बिल नाही','No bill');
  const diff=differences.get(row);
  detail.innerHTML=diff?'<button type="button" class="v498-warning-link">⚠ '+v498SignedMoney(diff.delta)+' · '+t('फरक तपासा','Review difference')+' ›</button>':'';
  if(diff)detail.querySelector('button').onclick=()=>opt.difference?.(row);
  body.classList.toggle('v499-warn-bill',!!diff);body.innerHTML=row?loading():empty(t('जुळणारे बिल नाही','No matching bill'));
  if(!row)return;
  // Coalesce quick paging/search while a request is running. At most one
  // detailed bill request per viewer, never prefetch the entire term.
  if(busy){queued=true;return;}busy=true;
  try{const markup=await opt.render(row);if(n===seq&&current())body.innerHTML=(opt.finalized?'':'<p class="notice warn">'+t('मसुदा बिल','Draft bill')+'</p>')+markup;}catch(e){if(n===seq&&current()){body.textContent=e.message;const retry=document.createElement('button');retry.className='btn outline';retry.textContent=t('पुन्हा प्रयत्न करा','Retry');retry.onclick=()=>void paint();body.append(retry);}}
  finally{busy=false;if(queued){queued=false;if(current())void paint();}}
 };
 const filter=(restoreKey)=>{const q=v496SearchText(search.value);items=rows.filter(r=>(!onlyWarnings||differences.has(r))&&v496SearchText(opt.label(r)).includes(q));index=Math.max(0,items.findIndex(r=>key(r)===restoreKey));void paint();};
 const warningUI=()=>{warn.hidden=!differences.size;warn.classList.toggle('has-warnings',differences.size>0);warn.innerHTML=differences.size?'<b>'+differences.size+' '+t('नोंदी तपासा','Records to review')+'</b><button class="btn outline" type="button">'+(onlyWarnings?t('सर्व बिले','All bills'):t('फक्त या पहा','Review flagged'))+'</button>':'';warn.querySelector('button')?.addEventListener('click',()=>{onlyWarnings=!onlyWarnings;warningUI();filter();});};
 if(!differences.size)onlyWarnings=false;
 search.value=opt.restore?.search||'';warningUI();
 search.oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{if(current())filter();},200);};
 prev.onclick=()=>{if(index>0){index--;void paint();}};next.onclick=()=>{if(index+1<items.length){index++;void paint();}};
 host.querySelector('#v496PdfAll').onclick=()=>run(opt.download);if(one)one.onclick=()=>items[index]&&run(()=>opt.one(items[index]));
 host._v496Snapshot=()=>({search:search.value,onlyWarnings,key:items[index]?key(items[index]):null,scroll:window.scrollY});
 filter(opt.restore?.key);if(opt.restore?.scroll)requestAnimationFrame(()=>window.scrollTo(0,opt.restore.scroll));
}
async function v495BankDownload(){
 const id=state.billing?.period_id,scope=ownerOfflineScope();if(!id||state.billing.status!=='FINALIZED')throw Error(t('बिले अंतिम करा','Finalize bills first'));
 const tracking=await api('/api/v2/payouts/FARMER/'+id+'/review','GET',null,{fresh:true,persist:false}).catch(()=>({managed:true}));if(scope!==ownerOfflineScope()||id!==state.billing?.period_id)return;
 if(tracking.managed)return go('billing',{billingSubview:'bank'});
 const data=await api('/api/v2/bank/billing/'+id+'/preview','GET',null,{fresh:true,persist:false});if(scope!==ownerOfflineScope()||id!==state.billing?.period_id)return;
 state.bankPreview=data;state.bankPeriod=id;
 if(!data.can_export)return go('billing',{billingSubview:'bank'});
 await downloadBankExcel();
}
async function v495PdfDownload(el){
 const id=state.billing?.period_id;if(!id||state.billing.status!=='FINALIZED')throw Error('Finalize bills first');
 if(el?.dataset.selected){const ids=$$('[data-pdf-id]:checked').map(c=>Number(c.dataset.pdfId));if(!ids.length)throw Error(t('शेतकरी निवडा','Select farmers'));return salaryFile('/api/v2/billing/'+id+'/bills.pdf?customer_ids='+ids.join(','),'DairyAI_Bills_'+state.start+'_'+state.end+'_Selected.pdf');}
 return printFinalizedBills(Number(el?.dataset.id)||null,id);
}
function v495SettlementDownload(){
 if(state.billing?.status==='FINALIZED')return downloadSettlementExcel();
 return salaryFile('/api/v2/billing/draft/settlement.xlsx?start='+state.start+'&end='+state.end,'DairyAI_DRAFT_'+state.start+'_'+state.end+'.xlsx');
}
async function v495PayrollDocument(kind,run){
 const host=$('#v495SalaryDocument'),finalized=run.status==='FINALIZED';if(!host)return;
 if(kind==='bank'){
  const scope=ownerOfflineScope();
  if(finalized&&window.DairyAIPayouts&&navigator.onLine!==false&&await window.DairyAIPayouts.mountOwner(host,{api,t,money,kind:'SALARY',id:run.id,date:dairyDay,token:()=>state.token,valid:()=>scope===ownerOfflineScope()&&staffUI.run?.id===run.id,fixWorker:id=>workerBankDialog({dataset:{id}}),fixDairy:dairyBankDialog,warning:v502SalaryWarning,detail:v502SalaryDetail}))return;
  if(!host.isConnected||scope!==ownerOfflineScope())return;
  const status=finalized?t('अंतिम · डाउनलोड म्हणजे पेमेंट नाही.','Finalized · download does not transfer money.'):t('मसुदा · पगार अंतिम झाल्यावर डाउनलोड.','Draft · finalize payroll to download.');
  const rows=run.lines.filter(r=>Number(r.net)>0),preview=run.lines.filter(r=>Number(r.net)>0||v502SalaryWarning({line_id:r.id})?.warning).map(r=>({code:r.employee_code,name:r.bank.beneficiary_name||r.name,farmer_name:r.name,line_id:r.id,worker_id:r.worker_id,mode:r.bank.configured?r.bank.payment_mode||'NEFT':'—',debit_account_masked:run.debit_account_masked||'—',beneficiary_account_masked:r.bank.masked_account,ifsc:r.bank.ifsc,amount:r.net,excluded:Number(r.net)<=0}));
  host.innerHTML=(run.exported_before?'<p class="notice warn">'+t('Excel आधी डाउनलोड झाली. दुबार पेमेंट टाळा.','Previously exported. Avoid duplicate payments.')+'</p>':'')+'<div class="v502-total"><span>'+t('एकूण पगार','Total salary')+' · '+rows.length+'</span><b>'+money(run.total)+'</b></div>'+(!run.debit_account_masked?'<p class="notice warn">'+t('डेअरी बँक खाते तपासा','Check dairy debit account')+'</p>':'')+(rows.some(r=>!r.bank.configured)?'<details class="notice warn"><summary>'+rows.filter(r=>!r.bank.configured).length+' '+t('बँक खाते बाकी','Bank accounts missing')+'</summary><div data-v499-issues></div></details>':'')+'<div data-v499-bank></div>'+(finalized?'<div class="v496-final-dock">'+btn('↓ '+t('Excel डाउनलोड व बँक उघडा','Download Excel & open bank'),'v502LegacySalaryHandoff','primary',navigator.onLine!==false&&run.debit_account_masked&&rows.length&&rows.every(r=>r.bank.configured)?'':'disabled')+'<a class="vp-portal" href="https://nextcbi.icici.bank.in/" target="_blank" rel="noopener noreferrer">'+t('बँक उघडा','Open bank')+'</a>'+'</div>':'');
  staffUI.bankPaint=v499BankPager(host,preview,()=>$('#salaryPaymentDate')?.value||run.payment_date||staffUI.paymentDate||dairyDay(),{kind:'SALARY',draft:!finalized,warning:v502SalaryWarning,detail:v502SalaryDetail});
  v499MiniPager(host.querySelector('[data-v499-issues]'),rows.filter(r=>!r.bank.configured),r=>'<div class="moneyline"><span>'+clean(r.employee_code+' · '+r.name)+'</span>'+btn(t('खाते','Account'),'workerBank','outline','data-id="'+r.worker_id+'"')+'</div>');return;
 }
 const restore=staffUI.pdfRestore?.scope===ownerOfflineScope()&&staffUI.pdfRestore?.run===run.id?staffUI.pdfRestore.snapshot:null;staffUI.pdfRestore=null;
 v496DocumentViewer(host,run.lines,{finalized,label:r=>r.employee_code+' · '+r.name,restore,
   warning:r=>v498AccountingDiff({net:r.net,gross:Number(r.base)+Number(r.allowance),deductions:r.deduction},run.comparison?.rows?.[String(r.worker_id)]),
   difference:r=>{const d=v498AccountingDiff({net:r.net,gross:Number(r.base)+Number(r.allowance),deductions:r.deduction},run.comparison?.rows?.[String(r.worker_id)]);if(d)showModal(clean(r.name),v498DifferenceMarkup(d,run.comparison,staffUI.salaryMonth),btn(t('समजले','Understood'),'close','primary'));},
   countLabel:t('सर्व पगार पावत्या PDF','Download all payslips PDF'),
   render:async r=>'<div class="receipt v496-payroll-receipt"><h2>'+clean(state.session.dairy.name)+'</h2><p>'+clean(staffUI.salaryMonth)+'</p><h3>'+clean(r.employee_code)+' · '+clean(r.name)+'</h3>'+[['मूळ पगार','Base',r.base],['भत्ता','Allowance',r.allowance],['कपात','Deduction',r.deduction],['निव्वळ पगार','Net salary',r.net]].map(([mr,en,v])=>'<div class="moneyline"><span>'+t(mr,en)+'</span><b>'+money(v)+'</b></div>').join('')+'</div>',
   download:()=>v495SalaryPdf(null),one:r=>v495SalaryPdf({dataset:{id:r.id}})});

}
function v495SalaryPdf(el){
 const r=staffUI.run;if(!r||r.status!=='FINALIZED')throw Error('Finalize payroll first');
 const ids=el?.dataset.selected?$$('[data-salary-pdf]:checked').map(i=>Number(i.dataset.salaryPdf)):el?.dataset.id?[Number(el.dataset.id)]:[];
 if(el?.dataset.selected&&!ids.length)throw Error(t('कर्मचारी निवडा','Select employees'));
 return salaryFile('/api/v2/payroll/runs/'+r.id+'/slips.pdf'+(ids.length?'?line_ids='+ids.join(','):''),'DairyAI_Payslips_'+r.year+'_'+r.month+'.pdf');
}
// v505: render document navigation immediately; the expensive term preview is
// requested only when the owner opens Excel or PDF.
async function v505BillingLanding(request,scope,start,end){
 const current=()=>request===settlementLoad&&state.page==='billing'&&(!state.billingSubview||state.billingSubview==='main')&&scope===ownerOfflineScope()&&start===state.start&&end===state.end;
 const host=$('#view');
 const render=(history=[],known=false)=>{
  if(!current())return;
  const exact=history.find(p=>p.status==='FINALIZED'&&p.start===start&&p.end===end),open=billingOpenWindow(dairyDay(),history);
  state.bankHistory=history.filter(p=>p.status==='FINALIZED');
  const choices=[...new Map([{start,end},...state.bankHistory,...(open.start<=open.end?[open]:[])].map(p=>[p.start+'|'+p.end,p])).values()].sort((a,b)=>b.start.localeCompare(a.start));
  host.innerHTML='<section class="panel settlement-workspace v505-billing-landing"><div class="settlement-picker"><button class="btn outline" id="settlementOlder" aria-label="'+t('मागील टर्म','Previous term')+'">‹</button><select id="settlementTerm" aria-label="'+t('कालावधी','Term')+'">'+choices.map(p=>'<option value="'+p.start+'|'+p.end+'" '+(p.start===start&&p.end===end?'selected':'')+'>'+clean(compactTermLabel(p))+'</option>').join('')+'</select><button class="btn outline" id="settlementNewer" '+(end>=termFor(dairyDay()).end?'disabled':'')+' aria-label="'+t('पुढील टर्म','Next term')+'">›</button></div>'+v495PaymentCards(!!exact,false)+(known?'<div id="v479BillingControls"></div>':'')+'</section>';
  if(!known)host.querySelectorAll('.v499-card-text small').forEach(el=>el.textContent=t('पहा','View'));
  const select=p=>{if(p&&p.start<=dairyDay()&&p.start>='2000-01-01'){Object.assign(state,{start:p.start,end:p.end});return go('billing');}};
  const adjacent=step=>{const d=billingNextDate(step<0?start:end,step);return history.find(p=>p.status==='FINALIZED'&&p.start<=d&&p.end>=d)||billingOpenWindow(d,history);};
  $('#settlementOlder').onclick=()=>select(adjacent(-1));$('#settlementNewer').onclick=()=>select(adjacent(1));$('#settlementTerm').onchange=e=>{const [start,end]=e.target.value.split('|');select({start,end});};
  if(known)renderV479BillingControls({},open,{start,end,finalized:!!exact,isEarly:!exact&&start===open.start&&end<open.end&&end<=dairyDay()});
  decorateWorkspace('payments');
 };
 render();
 try{const history=await api('/api/v2/billing/history');if(!current())return;render(history,true);}
 catch(e){if(current())host.querySelector('.v505-billing-landing').insertAdjacentHTML('beforeend','<small class="small-muted">'+t('बिल इतिहास ऑनलाइन पाहता येईल','Bill history available online')+'</small>');}
}
// v522: a term-scoped worksheet; the server returns the very same recovery used by billing.
function v529Number(n){return new Intl.NumberFormat('en-IN',{minimumFractionDigits:0,maximumFractionDigits:3}).format(Number(n||0));}
function v529Money(n){return '₹'+new Intl.NumberFormat('en-IN',{minimumFractionDigits:0,maximumFractionDigits:2}).format(Number(n||0));}
function v529DeductionProjection(r,c){
 const cents=n=>Math.round(Number(n||0)*100),p=r.projection;
 let available=cents(p.available),recovered={};
 for(const cat of p.priority){
  let due=cents(p.dues[cat]),cap=Infinity;
  if(cat==='feed'&&c.feed!=null)cap=cents(c.feed);
  if(cat==='advance_principal'){
   due=cents(p.advance_default);
   if(c.advance!=null){cap=cents(c.advance);if(p.advance_boost)due=Math.min(cents(r.advance_max),Math.max(due,cap));}
  }
  const paid=Math.min(due,available,cap);recovered[cat]=paid;available-=paid;
 }
 const feed=recovered.feed||0,advance=recovered.advance_principal||0;
 return {...r,feed_recovered:feed/100,advance_recovered:advance/100,feed_remaining:(cents(r.feed_due)-feed)/100,advance_remaining:(cents(r.advance_open)-advance)/100,anamat:(recovered.anamat||0)/100,interest:(recovered.advance_interest||0)/100,payable:available/100};
}
async function v522DeductionPage(request,scope,start,end){
 const path='/api/v2/billing/deductions',data=await api(path+'?'+qs({start,end}),'GET',null,{fresh:true,persist:false});
 const active=()=>request===settlementLoad&&scope===ownerOfflineScope()&&state.page==='billing'&&state.billingSubview==='deductions'&&state.start===start&&state.end===end;
 if(!active())return;
 const columns=[['litres',t('लिटर','Litres')],['gross',t('एकूण रक्कम ₹','Total amount ₹')],['advance_remaining',t('अॅडव्हान्स बाकी ₹','Advance balance ₹')],['advance_recovered',t('अॅडव्हान्स कपात ₹','Advance deduction ₹')],['feed_remaining',t('खाद्य बाकी ₹','Feed balance ₹')],['feed_recovered',t('खाद्य कपात ₹','Feed deduction ₹')],['payable',t('एकूण देय ₹','Total payable ₹')]];
 let revision=data.revision,base=new Map(data.rows.map(r=>[r.customer_id,r])),changes=new Map(),busy=false;
 v522DeductionGuard=()=>!busy&&(!changes.size||confirm(t('न जतन केलेले कपात बदल सोडायचे?','Discard unsaved deduction changes?')));
 const editing={feed_recovered:'feed',advance_recovered:'advance'},display=(k,n)=>(k==='litres'?'':'₹')+new Intl.NumberFormat('en-IN',{maximumFractionDigits:1}).format(Number(n||0));
 const initial=(r,k,key)=>String(Number(Number(r[key+'_limit']??r[k]).toFixed(1)));
 const cell=(r,k,l)=>{const key=editing[k];return '<td '+(key?'class="v523-deduction-edit" ':'')+'data-label="'+clean(l)+'" '+(!key?'data-v522-value="'+k+'"':'')+'>'+(key?'<input type="text" inputmode="decimal" autocomplete="off" aria-label="'+clean(r.name+' · '+l)+'" data-v522-deduct="'+key+'" value="'+initial(r,k,key)+'" placeholder="'+String(Number(Number(r[k]).toFixed(1)))+'">':display(k,r[k]))+'</td>';};
 const rows=data.rows.map(r=>'<tr data-v522-farmer="'+r.customer_id+'"><th scope="row"><b>'+clean(r.code)+' · '+clean(r.name)+'</b><small>'+clean(r.center_name||'')+'</small></th>'+columns.map(([k,l])=>cell(r,k,l)).join('')+'</tr>').join('');
 $('#view').innerHTML='<section class="panel v522-deductions"><div class="v522-deduction-head"><h2>'+t('कपात बदल','Adjust term deductions')+'</h2><span>'+clean(compactTermLabel({start,end}))+'</span></div><p class="small-muted">'+t('फक्त अॅडव्हान्स व खाद्य कपातीची कमाल रक्कम बदला. 0 = पुढील टर्मला बाकी. रिकामे = नेहमीची कपात.','Edit only maximum advance and feed deductions. 0 = carry forward. Blank = default recovery.')+'</p><div class="v523-deduction-totals">'+[['feed_recovered',t('खाद्य कपात','Feed deduction')],['advance_recovered',t('अॅडव्हान्स हप्ता','Advance installment')],['anamat',t('अनामत','Deposit')]].map(([k,l])=>'<div><small>'+clean(l)+'</small><b data-v523-deduct-total="'+k+'">'+display(k,data.totals[k])+'</b></div>').join('')+'</div><div class="v522-deduction-tools"><input id="v522DeductSearch" type="search" autocomplete="off" placeholder="'+t('रोल / नाव','Roll / name')+'"><span id="v522DeductStatus" role="status">'+(data.partial?t('काही बिले तपासणे बाकी','Some bills need review'):'')+'</span><button id="v522DeductSave" class="btn primary" disabled>'+t('बदल जतन करा','Save changes')+'</button></div><div class="v522-deduction-scroll"><table class="v522-deduction-table"><thead><tr><th>'+t('रोल · शेतकरी','Roll · farmer')+'</th>'+columns.map(([k,l])=>'<th class="'+(editing[k]?'v522-editable':'')+'">'+clean(l)+'</th>').join('')+'</tr></thead><tbody>'+rows+'</tbody><tfoot><tr><th>'+t('एकूण','Totals')+'</th>'+columns.map(([k,l])=>'<td data-label="'+clean(l)+'" data-v522-total="'+k+'">'+display(k,data.totals[k])+'</td>').join('')+'</tr></tfoot></table></div></section>';
 const host=$('.v522-deductions'),save=$('#v522DeductSave'),status=$('#v522DeductStatus');
 const cells=()=>[...host.querySelectorAll('tr[data-v522-farmer]:not([hidden]) input[data-v522-deduct]')];
 const paint=out=>{for(const r of out.rows){const tr=host.querySelector('[data-v522-farmer="'+r.customer_id+'"]');if(!tr)continue;for(const [k] of columns){const el=tr.querySelector('[data-v522-value="'+k+'"]');if(el)el.textContent=display(k,r[k]);}}for(const k of [...columns.map(([k])=>k),'anamat']){const foot=host.querySelector('[data-v522-total="'+k+'"]'),top=host.querySelector('[data-v523-deduct-total="'+k+'"]');if(foot)foot.textContent=display(k,out.totals[k]);if(top)top.textContent=display(k,out.totals[k]);}};
 const body=()=>({start,end,revision,changes:[...changes].map(([customer_id,c])=>({customer_id,...c}))});
 const valid=()=>[...host.querySelectorAll('[data-v522-deduct]')].every(el=>{const r=base.get(Number(el.closest('tr').dataset.v522Farmer)),key=el.dataset.v522Deduct,k=key==='feed'?'feed_recovered':'advance_recovered';if(el.value===initial(r,k,key))return true;return el.value===''||/^\d{1,12}(?:\.\d{1})?$/.test(el.value)&&Number(el.value)<=Number(key==='feed'?r.feed_due:r.advance_max);});
 function track(el){
  const id=Number(el.closest('[data-v522-farmer]').dataset.v522Farmer),r=base.get(id),tr=el.closest('tr'),c={};
  for(const [k,key] of Object.entries(editing)){const value=tr.querySelector('[data-v522-deduct="'+key+'"]').value;c[key]=value===initial(r,k,key)?r[key+'_limit']??null:value===''?null:value;}
  if(c.feed===(r.feed_limit??null)&&c.advance===(r.advance_limit??null))changes.delete(id);else changes.set(id,c);
  save.disabled=true;if(!valid()){status.textContent=t('रक्कम तपासा','Check amount');return;}
  const rows=[...base.values()].map(r=>changes.has(r.customer_id)?v529DeductionProjection(r,changes.get(r.customer_id)):r);
  const totals=Object.fromEntries([...columns.map(([k])=>k),'anamat'].map(k=>[k,rows.reduce((n,r)=>n+Number(r[k]||0),0)]));
  paint({rows,totals});status.textContent=changes.size?t('बदल बाकी','Unsaved changes'):'';
  save.disabled=!changes.size;
 }
 host.addEventListener('input',e=>{if(e.target.matches('[data-v522-deduct]'))track(e.target);});
 const sheet=host.querySelector('.v522-deduction-scroll');
 function revealCell(el,pad){
  if(!el?.isConnected)return;
  if(!pad&&!document.documentElement.classList.contains('v513-keypad-open'))sheet.style.removeProperty('--v523-sheet-room');
  if(pad){const top=sheet.getBoundingClientRect().top;sheet.style.setProperty('--v523-sheet-room',Math.max(112,pad.top-top-8)+'px');if(top+112>pad.top)window.scrollBy?.(0,top+112-pad.top+8);}
  const r=el.getBoundingClientRect(),box=sheet.getBoundingClientRect(),head=sheet.querySelector('thead').getBoundingClientRect(),foot=sheet.querySelector('tfoot').getBoundingClientRect(),left=el.closest('tr').querySelector('th').getBoundingClientRect().right;
  if(r.left<left+5)sheet.scrollLeft+=r.left-left-5;else if(r.right>box.right-5)sheet.scrollLeft+=r.right-box.right+5;
  const bottom=Math.min(box.bottom-foot.height,pad?.top??Infinity);
  if(r.top<head.bottom+5)sheet.scrollTop+=r.top-head.bottom-5;else if(r.bottom>bottom-5)sheet.scrollTop+=r.bottom-bottom+5;
 }
 function navigateCell(el,key){const all=cells(),i=all.indexOf(el);if(i<0)return;let next=i;if(key==='up')next=i-2;else if(key==='down')next=i+2;else if(key==='left')next=i-i%2;else if(key==='right')next=i+(1-i%2);else if(key==='next')next=i+2;else if(key==='previous')next=i-2;const dest=all[next];if(dest){dest.focus({preventScroll:true});revealCell(dest);}}
 host.addEventListener('focusin',e=>{if(e.target.matches('[data-v522-deduct]')){e.target.dataset.before=e.target.value;e.target.select();revealCell(e.target);}});
 host.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();if(!save.disabled)save.click();return;}const el=e.target;if(!el.matches('[data-v522-deduct]'))return;if(!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Enter'].includes(e.key))return;e.preventDefault();navigateCell(el,e.key==='Enter'?(e.shiftKey?'previous':'next'):e.key.slice(5).toLowerCase());});
 window.DairyAIEntryKeys?.bind(host,{fields:cells,navigateKey:navigateCell,reveal:revealCell});
 $('#v522DeductSearch').oninput=e=>{const q=e.target.value.trim().toLowerCase();host.querySelectorAll('[data-v522-farmer]').forEach(tr=>tr.hidden=!tr.querySelector('th').textContent.toLowerCase().includes(q));};
 save.onclick=()=>void run(async()=>{if(busy||!changes.size||!valid())return;busy=true;save.disabled=true;host.querySelectorAll('[data-v522-deduct]').forEach(el=>el.disabled=true);try{const result=await api(path,'PUT',body(),{fresh:true,persist:false});if(!active())return;revision=result.revision;base=new Map(result.rows.map(r=>[r.customer_id,r]));changes.clear();paint(result);for(const r of result.rows)for(const [k,key] of Object.entries(editing)){const el=host.querySelector('[data-v522-farmer="'+r.customer_id+'"] [data-v522-deduct="'+key+'"]');if(el){el.value=initial(r,k,key);el.placeholder=Number(r[k]).toFixed(1);}}status.textContent=t('कपात जतन झाली','Deductions saved');toast(status.textContent);}catch(e){if(active()){status.textContent=e.message;save.disabled=false;}}finally{busy=false;if(active())host.querySelectorAll('[data-v522-deduct]').forEach(el=>el.disabled=false);}});
}
async function billingPage(){
 const request=++settlementLoad,scope=ownerOfflineScope(),start=state.start,end=state.end;
 state.billing=null;state.bankPeriod=null;state.bankPreview=null;
 if(state.billingSubview==='deductions')return v522DeductionPage(request,scope,start,end);
 if((state.billingSubview||'main')==='main')return v505BillingLanding(request,scope,start,end);
 const oldPath=`/api/v2/billing/preview?start=${start}&end=${end}`;
 const path=oldPath+'&compact=true';
 const cache=window.DairyAIOwnerOffline;
 const archive=window.DairyAIFinalizedBills;
 const historyRead=api('/api/v2/billing/history').then(value=>({value}),error=>({error}));
 const [archived,compactCached,legacyCached]=await Promise.all([scope&&archive?archive.term(scope,start,end).catch(()=>null):null,scope&&cache?cache.get(scope,path).catch(()=>null):null,scope&&cache?cache.get(scope,oldPath).catch(()=>null):null]);
 const cached=archived||compactCached||legacyCached;
 let fullPreviewAvailable=true,staleDraft=false;
 const readPreview=async()=>{try{return cached?.status==='FINALIZED'?cached:await api(path,'GET',null,{fresh:navigator.onLine!==false,persist:true});}
 catch(e){if(!scope||!cache||!ownerTemporaryReadError(e))throw e;
  if(cached?.bills?.length){fullPreviewAvailable=true;staleDraft=true;return cached;}
  const summary=await cache.get(scope,oldPath+'&summary=true').catch(()=>null);if(!summary)throw e;
  fullPreviewAvailable=false;return summary;}};
 const previewRead=readPreview().then(value=>({value}),error=>({error}));
 const historyResult=await historyRead;
 const history=historyResult.error?(cached?.status==='FINALIZED'&&ownerTemporaryReadError(historyResult.error)?[{id:cached.period_id,start,end,status:'FINALIZED'}]:(()=>{throw historyResult.error})()):historyResult.value;
 if(request!==settlementLoad||state.page!=='billing'||scope!==ownerOfflineScope()||start!==state.start||end!==state.end)return;
 const exact=history.some(p=>p.status==='FINALIZED'&&p.start===start&&p.end===end);
 if(!exact&&history.some(p=>p.status==='FINALIZED'&&p.start<=end&&p.end>=start)){
  const open=billingOpenWindow(start,history);const span=termFor(start);
  const target=open.start<=open.end?open:history.find(p=>p.status==='FINALIZED'&&p.start<=span.end&&p.end>=span.end);
  if(target&&(target.start!==start||target.end!==end)){Object.assign(state,{start:target.start,end:target.end});return billingPage();}
 }
 const [preview,pendingFees,margin]=await Promise.all([
 previewRead.then(r=>{if(r.error)throw r.error;return r.value;}),
state.billingSubview==='bank'&&state.session.role==='OWNER'&&navigator.onLine!==false?api('/api/v2/finance/platform-fees/pending').catch(()=>null):Promise.resolve(null),
 state.billingSubview==='pdf'?Promise.resolve(cached?.v496Margin||null):cached?.status==='FINALIZED'&&cached.v496Margin?.complete?Promise.resolve(cached.v496Margin):api('/api/v2/billing/milk-margin?'+qs({start,end}),'GET',null,{fresh:navigator.onLine!==false}).catch(()=>null)]);
 if(request!==settlementLoad||state.page!=='billing'||scope!==ownerOfflineScope()||start!==state.start||end!==state.end)return;
 state.billing=preview;state.pendingFees=pendingFees;state.billingMargin=margin;
 if(preview.status==='FINALIZED'&&!preview.v496Archived&&fullPreviewAvailable)void archive?.putIndex(scope,{...preview,...(margin?{v496Margin:margin}:{})}).catch(()=>{});
 if(request!==settlementLoad||scope!==ownerOfflineScope()||state.page!=='billing'||start!==state.start||end!==state.end)return;
 const finalized=preview.status==='FINALIZED';state.bankHistory=history.filter(p=>p.status==='FINALIZED');
 if(finalized&&!state.bankHistory.some(p=>p.id===preview.period_id))state.bankHistory.push({id:preview.period_id,start,end,status:'FINALIZED',count:preview.bill_count});
 state.bankPeriod=finalized?preview.period_id:null;
 const openPeriod=end>dairyDay(),blockedRows=Number(preview.unreconciled_v3_count||0)+Number(preview.pending_scan_count||0);
 const issues=preview.settlement_issues||[],partial=issues.length>0||preview.totals_partial;
 const canFinalize=!staleDraft&&margin!==null&&!Number(margin.pending_sales||0)&&!preview.platform_bank_blocked&&!partial&&fullPreviewAvailable&&state.session.role==='OWNER'&&!finalized&&!openPeriod&&!blockedRows&&navigator.onLine!==false&&pendingFees!==null;
 const totals=preview.totals,sub=state.billingSubview||'main';
 const status=finalized?t('अंतिम हिशोब तयार','Finalized'):openPeriod?t('कालावधी सुरू आहे · अंदाजित हिशोब','Current term · preview'):blockedRows?t('तपासणी बाकी','Review required'):t('अंतिम करण्यासाठी तयार','Ready for finalization');
 const current=termFor(dairyDay()),open=billingOpenWindow(dairyDay(),history);
 const isEarly=!finalized&&start===open.start&&end<open.end&&end<=dairyDay();
 const choices=[{start,end},...state.bankHistory];if(open.start<=open.end)choices.push(open);
 const terms=[...new Map(choices.map(p=>[p.start+'|'+p.end,p])).values()].sort((a,b)=>b.start.localeCompare(a.start));
 $('#view').innerHTML=`<section class="panel settlement-workspace">
 <div class="settlement-picker v505-document-picker"><button type="button" class="btn outline" data-action="ownerPageBack" aria-label="${t('मागे','Back')}">←</button><button class="btn outline" id="settlementOlder" ${start<='2000-01-01'?'disabled':''} aria-label="${t('मागील टर्म','Previous term')}">‹</button><select id="settlementTerm" aria-label="${t('कालावधी','Term')}">${terms.map(p=>`<option value="${p.start}|${p.end}" ${p.start===start&&p.end===end?'selected':''}>${clean(compactTermLabel(p))}</option>`).join('')}</select><button class="btn outline" id="settlementNewer" aria-label="${t('पुढील टर्म','Next term')}" ${end>=current.end?'disabled':''}>›</button></div>
 ${!blockedRows&&!partial?`<div class="settlement-status" role="status">${clean(status)}</div>`:''}
 ${sub==='bank'&&!finalized&&preview.platform_bank_blocked?'<p class="notice warn">'+t('प्लॅटफॉर्मचे बँक खाते आवश्यक आहे. अॅडमिनशी संपर्क करा.','Platform beneficiary account is required. Contact the administrator.')+'</p>':''}
 ${sub==='bank'&&!finalized&&preview.v3_issue_counts?.RATE_MISMATCH?'<div class="notice warn">'+t('दूध दरात फरक आहे. दूध तपासणीमध्ये नोंदी तपासा.','Milk rate mismatch. Review milk records before finalizing.')+'</div>':''}
 ${sub==='bank'&&!finalized&&Number(margin?.pending_sales||0)>0?`<div class="notice warn"><b>${num(margin.pending_sales)} ${t('विक्री तपासणी बाकी','sales need review')}</b> ${btn(t('तपासणी करा','Review'),'v496ReviewSales','outline')}</div>`:''}
 ${sub==='bank'&&!finalized&&blockedRows?`<div class="notice warn"><b>${num(blockedRows)} ${t('नोंदी तपासणे बाकी','records need review')}</b> ${btn(t('तपासणी करा','Review'),'reviewBillingV3','outline')}</div>`:''}
 ${sub==='bank'&&!finalized&&state.session.role==='OWNER'&&pendingFees===null&&navigator.onLine!==false?`<p class="notice warn">${t('शुल्क माहिती उपलब्ध नाही. पुन्हा पान उघडा.','Fee information unavailable. Reopen this page before finalizing.')}</p>`:''}
 ${!finalized&&(staleDraft||navigator.onLine===false)?`<p class="notice warn">${t('जतन केलेला अंदाज · अंतिम करण्यापूर्वी ताजा हिशोब उघडा','Cached preview · refresh online before finalizing')}</p>`:''}
 ${sub==='bank'&&partial?`<div class="notice warn"><b>${num(issues.length)} ${t('शेतकऱ्यांचा हिशोब तपासा','Farmers need settlement review')}</b><p>${t('खालील एकूण रक्कम फक्त योग्य बिलांची आहे. सर्व त्रुटी सोडवल्यावरच अंतिम करा.','Totals below exclude blocked bills. Resolve every issue before finalizing.')}</p></div>${issues.map((issue,i)=>settlementIssueMarkup(issue,i)).join('')}`:''}
 ${sub==='bank'?'<div class="v502-total"><span>'+t('टर्मचा दूध नफा','Term milk margin')+'</span><b>'+(margin?.margin==null?'—':money(margin.margin))+'</b></div>':''}
 ${sub!=='main'?'<div id="v495DocumentView"></div>':''}
 ${sub==='bank'&&!finalized&&state.session.role==='OWNER'?'<div class="settlement-actions v496-final-dock">'+btn(t('सर्व बिले अंतिम करा','Finalize all bills'),'finalizeBills','primary',canFinalize?'data-v496-ready="true"':'disabled')+'</div>':''}</section>

 ${sub==='bank'&&state.session.role==='OWNER'&&(pendingFees&&(pendingFees.dairy_pricing.length||pendingFees.farmer_overrides.length))?panel('नवीन प्लॅटफॉर्म शुल्क — मालक मंजुरी',`<div class="notice warn">आपल्या मंजुरीशिवाय कोणतेही नवीन प्लॅटफॉर्म शुल्क आकारले जाणार नाही.</div>${pendingFees.dairy_pricing.map(p=>`<div class="moneyline"><span>${p.effective_from}: प्रति शेतकरी ₹${p.farmer_term_fee} · डेअरी ₹${p.owner_term_fee} · ${p.collection_cycle==='YEARLY'?'वार्षिक':p.collection_cycle==='MONTHLY'?'मासिक':'टर्म'}</span></div>`).join('')}${pendingFees.farmer_overrides.map(p=>`<div class="moneyline"><span>${clean(p.code)} · ${clean(p.name)} · ${p.effective_from}: ₹${p.fee}</span></div>`).join('')}${btn('सर्व दाखविलेले शुल्क मान्य करा','acceptPlatformFees','primary')}`):''}`;
 for(const el of $$('.v466-anamat-review'))el.onclick=()=>run(()=>resolveAnamatIssue(issues[Number(el.dataset.issue)],el.dataset.choice,start,end));
 const selectPeriod=p=>{if(!p||p.start>dairyDay()||p.start<'2000-01-01')return;Object.assign(state,{start:p.start,end:p.end});return go('billing',{billingSubview:sub});};
 if($('#openTrialBilling'))$('#openTrialBilling').onclick=()=>run(openTrialBill);
 renderV479BillingControls(preview,open,{start,end,finalized,isEarly});
 const adjacent=(step)=>{const day=billingNextDate(step<0?start:end,step),stored=history.find(p=>p.status==='FINALIZED'&&p.start<=day&&p.end>=day);return stored||billingOpenWindow(day,history)};
 $('#settlementOlder').onclick=()=>selectPeriod(adjacent(-1));
 $('#settlementNewer').onclick=()=>selectPeriod(adjacent(1));
 $('#settlementTerm').onchange=e=>{const [start,end]=e.target.value.split('|');selectPeriod({start,end});};
 if(sub==='main'){
  const count=(preview.bills||[]).filter(b=>v498BillDifference(b,preview.comparison)?.warning).length;
  if(count)$('#view .settlement-workspace').insertAdjacentHTML('beforeend','<div class="notice warn">'+count+' '+t('नोंदी · ₹5,000 किंवा अधिक फरक','records · ₹5,000 or greater difference')+' '+btn(t('बिलामध्ये तपासा','Review bills'),'v495BillView','outline','data-kind="pdf"')+'</div>');
  decorateWorkspace('payments');return;
 }
 await v495BillingDocument(sub,preview,fullPreviewAvailable);

}
// v498 warnings are advisory; never change a bill or its finalization eligibility.
function v498MoneyNumber(value){return value==null||value===''||!Number.isFinite(Number(value))?null:Number(value);}
function v498AccountingDiff(current,prior){
 if(!prior)return null;
 const keys=['net','gross','deductions'],a={},b={};
 for(const k of keys){a[k]=v498MoneyNumber(current[k]);b[k]=v498MoneyNumber(prior[k]);if(a[k]===null||b[k]===null)return null;}
 const delta=(Math.round(a.net*100)-Math.round(b.net*100))/100;
 return {current:a,prior:b,delta,warning:Math.abs(delta)>=5000};
}
function v498SignedMoney(n){return (n<0?'−':n>0?'+':'')+money(Math.abs(n));}
function v498DifferenceMarkup(diff,period,nowLabel){
 const row=(mr,en,k)=>'<tr><td>'+t(mr,en)+'</td><td>'+money(diff.prior[k])+'</td><td>'+money(diff.current[k])+'</td></tr>';
 const explain=(key,mr,en)=>{const n=Math.round((diff.current[key]-diff.prior[key])*100)/100;return n?'<p>'+t(mr,en)+' <b>'+v498SignedMoney(n)+'</b></p>':'';};
 return '<p class="small-muted">'+clean(period.start+' — '+period.end)+' · '+clean(nowLabel)+'</p><div class="v498-difference-hero"><span>'+t('निव्वळ रकमेत फरक','Net payable difference')+'</span><strong>'+v498SignedMoney(diff.delta)+'</strong></div><div class="scrolltable"><table class="v498-compare-table"><thead><tr><th>'+t('तपशील','Details')+'</th><th>'+t('मागील','Previous')+'</th><th>'+t('चालू','Current')+'</th></tr></thead><tbody>'+row('एकूण जमा','Gross credits','gross')+row('एकूण कपात','Deductions','deductions')+row('निव्वळ देय','Net payable','net')+'</tbody></table></div><div class="v498-difference-explain">'+explain('gross','एकूण जमा बदल','Change in credits')+explain('deductions','एकूण कपात बदल','Change in deductions')+'</div><p class="small-muted">'+t('हा फरक योग्यही असू शकतो. ही सूचना अंतिम करण्यास अडथळा नाही.','This may be a valid difference. The warning does not block finalization.')+'</p>';
}
function v498BillDifference(b,comparison=state.billing?.comparison){
 return v498AccountingDiff({net:b.payable,gross:b.total_earnings,deductions:b.total_deductions},comparison?.rows?.[String(b.customer_id)]);
}
function v498ShowBillDifference(b){
 const period=state.billing?.comparison,diff=v498BillDifference(b,period);if(!diff?.warning)return;
 showModal(clean(b.name+' · '+b.code),v498DifferenceMarkup(diff,period,state.start+' — '+state.end),
   state.billing?.status==='FINALIZED'?btn(t('समजले','Understood'),'close','primary'):
    [['milk','दूध खरेदी','Milk purchase'],['sale','दूध विक्री','Milk sales'],['feed','पशुखाद्य','Feed']].map(([k,mr,en])=>btn(t(mr,en),'v498ReviewDifference','outline','data-kind="'+k+'"')).join('')+btn(t('समजले','Understood'),'close','primary'));
}
function v498DifferenceNotice(count,comparable,enabled,buttonId){
 const note=count?'<span>⚠ '+t('मोठा फरक','Large difference')+' · '+count+' '+t('नोंदी','records')+'</span><button type="button" class="btn outline" id="'+buttonId+'" aria-pressed="'+enabled+'">'+(enabled?t('सर्व पहा','Show all'):t('फक्त या पहा','Warnings only'))+'</button>':
   '<span class="small-muted">'+(comparable?t('₹५,००० किंवा अधिक फरक नाही','No differences of ₹5,000 or more'):t('तुलनेसाठी मागील समान अंतिम कालावधी उपलब्ध नाही','No comparable previous finalized period'))+'</span>';
 return note;
}
function renderSettlementRegister(root,rows){
 const columns=[['code','रोल नं.','Roll'],['name','शेतकरी','Farmer'],['center_name','केंद्र','Centre'],['bank_transfer','बँक भरणा','Bank transfer'],['cash_transfer','रोख भरणा','Cash payout'],['carry_forward','थकीत कपात','Unpaid deductions'],['litres','दूध (लि.)','Litres'],['milk_amount','दूध रक्कम','Milk earnings'],['difference_amount','दर फरक (देय)','Rate difference due'],['rate_difference_recovered','दर फरक कपात','Rate deduction recovered'],['rebate_amount','बक्षीस / रिबेट','Rebate'],['anamat_distribution','अनामत वितरण','Anamat return'],['anamat_amount','अनामत','Anamat'],['feed_amount','पशुखाद्य','Feed'],['advance_principal','अॅडव्हान्स हप्ता','Advance'],['advance_interest','व्याज','Interest'],['application_charges','डिजिटल सेवा शुल्क','App fee'],['management_deduction','व्यवस्थापन खर्च','Management'],['ghasara_litres','लिटर घट','Ghasara litres'],['ghasara_amount','लिटर घट कपात','Ghasara deduction'],['other_deductions','इतर कपात','Other deductions'],['legacy_recovered','जुनी बाकी वसुली','Legacy recovered'],['opening_carry_forward','मागील देय','Opening overdue'],['outstanding_total','एकूण येणे बाकी','Total outstanding'],['feed_purchase_amount','पशुखाद्य खरेदी','Feed purchases'],['total_earnings','एकूण जमा','Total credits'],['total_deductions','एकूण कपात','Total deductions'],['payable','निव्वळ देय','Net payable'],['payout','द्यायची रक्कम','Payout'],['advance_outstanding_after','अॅडव्हान्स बाकी','Advance balance']];
 if(rows.some(b=>b.billable_litres!=null))columns.push(['billable_litres','देय दूध','Billable litres'],['custom_rule_credit_total','नियम जमा','Rule credits'],['custom_rule_recovered','नियम कपात','Rule deductions'],['custom_rule_outstanding','नियम बाकी','Rule outstanding']);
 const label=c=>t(c[1],c[2]);const val=(b,k)=>k==='legacy_recovered'?(b.recovery?.version===458?b.recovery.categories.legacy.recovered:undefined):k==='other_deductions'?(b.recovery?.version===458?Number(b.recovery.categories.other.recovered):Number(b.other_deductions||0)-Number(b.opening_carry_forward||0)-Math.max(0,-Number(b.difference_amount||0))):b[k]??(k==='application_charges'?b.platform_fee_collected:k.startsWith('ghasara_')?0:undefined);const numeric=(b,k)=>{const v=val(b,k);return v==null||v===''||!Number.isFinite(Number(v))?null:Number(v);};
 const litreColumn=k=>['litres','ghasara_litres','billable_litres'].includes(k);const litreValue=v=>new Intl.NumberFormat(state.lang==='mr'?'mr-IN-u-nu-latn':'en-IN',{minimumFractionDigits:0,maximumFractionDigits:3}).format(v);
 const display=(b,c,i)=>i<3?clean(val(b,c[0])??'—'):numeric(b,c[0])===null?'—':litreColumn(c[0])?litreValue(numeric(b,c[0])):money(numeric(b,c[0]));
 let sort=0,dir=1,matches=[];const collator=new Intl.Collator(state.lang==='mr'?'mr-IN':'en-IN',{numeric:true,sensitivity:'base'});
 root.innerHTML=`<div class="settlement-register-tools"><input id="settlementSearch" placeholder="${t('रोल / नाव / केंद्र शोधा','Search roll / name / centre')}" aria-label="${t('शेतकरी शोधा','Search farmers')}"><button type="button" class="btn outline" id="settlementExpand" aria-expanded="false" aria-label="${t('पूर्ण स्क्रीन','Full screen')}"><span aria-hidden="true">⤢</span></button><button type="button" class="btn outline" id="settlementColumns" aria-pressed="false">${t('सर्व स्तंभ','All columns')}</button><details class="compact-tools settlement-options"><summary aria-label="${t('हिशोब पर्याय','Register options')}">⋮</summary><div class="compact-menu-items"><button class="btn outline" id="settlementCopy">${t('Excel मध्ये कॉपी','Copy to Excel')}</button><span id="settlementCount" role="status"></span></div></details></div><div class="settlement-register-scroll" tabindex="0" aria-label="${t('शेतकरी हिशोब नोंदवही','Settlement register')}"><table class="settlement-register"><thead><tr>${columns.map((c,i)=>`<th scope="col" data-col="${i}" data-column-key="${c[0]}"><button type="button">${label(c)}</button></th>`).join('')}</tr></thead><tbody></tbody><tfoot></tfoot></table></div><p class="small-muted">${t('','')}</p>`;
 const table=root.querySelector('table');
 const comparison=state.billing?.comparison, compared=rows.map(b=>[Number(b.customer_id),v498BillDifference(b,comparison)]).filter(([,v])=>v), warnings=new Map(compared.filter(([,v])=>v.warning));
 let onlyWarnings=false;
 const warningHost=document.createElement('div');warningHost.className='v498-difference-notice';root.prepend(warningHost);
 const paintWarnings=()=>{warningHost.classList.toggle('has-warnings',warnings.size>0);warningHost.innerHTML=v498DifferenceNotice(warnings.size,compared.length>0,onlyWarnings,'v498FilterBills');warningHost.querySelector('button')?.addEventListener('click',()=>{onlyWarnings=!onlyWarnings;paintWarnings();render();});};
 const saved=v496BillingReviewState();if(saved?.onlyWarnings&&warnings.size)onlyWarnings=true;if(saved){root.querySelector('#settlementSearch').value=saved.search||'';sort=saved.sort||0;dir=saved.dir||1;}
 const toggle=root.querySelector('#settlementColumns'),expand=root.querySelector('#settlementExpand');
 const setColumns=all=>{table.dataset.columns=all?'all':'main';toggle.setAttribute('aria-pressed',String(all));toggle.textContent=all?t('मुख्य स्तंभ','Main columns'):t('सर्व स्तंभ','All columns');};
 setColumns(!!saved?.all);
 toggle.onclick=()=>setColumns(table.dataset.columns!=='all');
 const setExpanded=open=>{
  root.classList.toggle('settlement-expanded',open);expand.setAttribute('aria-expanded',String(open));expand.textContent=open?'×':'⤢';expand.setAttribute('aria-label',open?t('बंद करा','Close full screen'):t('पूर्ण स्क्रीन','Full screen'));
  if(open){root.setAttribute('role','dialog');root.setAttribute('aria-modal','true');root.setAttribute('aria-label',t('शेतकरी हिशोब','Farmer register'));}
  else{root.removeAttribute('role');root.removeAttribute('aria-modal');root.removeAttribute('aria-label');}
  expand.focus({preventScroll:true});
 };
 expand.onclick=()=>setExpanded(!root.classList.contains('settlement-expanded'));
 root.addEventListener('keydown',e=>{
  if(!root.classList.contains('settlement-expanded'))return;
  if(e.key==='Escape'){e.preventDefault();e.stopPropagation();setExpanded(false);}
  if(e.key==='Tab'){
   const controls=[...root.querySelectorAll('button:not(:disabled),input:not(:disabled),[tabindex="0"]')].filter(el=>el.getClientRects().length);
   const first=controls[0],last=controls.at(-1);
   if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}
   if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}
  }
 });
 const adjacent=(cell,step)=>{let next=cell;do{next=step<0?next.previousElementSibling:next.nextElementSibling;}while(next&&!next.getClientRects().length);return next;};
 const render=()=>{const q=root.querySelector('input').value.trim().toLowerCase().replace(/[०-९]/g,x=>'०१२३४५६७८९'.indexOf(x));matches=rows.filter(b=>(!onlyWarnings||warnings.has(Number(b.customer_id)))&&`${b.code} ${b.name} ${b.center_name||''}`.toLowerCase().replace(/[०-९]/g,x=>'०१२३४५६७८९'.indexOf(x)).includes(q)).sort((a,b)=>{const k=columns[sort][0];return dir*(sort<3?collator.compare(String(val(a,k)??''),String(val(b,k)??'')):(numeric(a,k)??0)-(numeric(b,k)??0));});
 table.querySelectorAll('th').forEach((h,i)=>{h.setAttribute('aria-sort',i===sort?(dir===1?'ascending':'descending'):'none');h.querySelector('button').textContent=label(columns[i])+(i===sort?(dir===1?' ↑':' ↓'):'');});
 table.tBodies[0].innerHTML=matches.map(b=>`<tr class="${warnings.has(Number(b.customer_id))?'v496-vague-row v498-money-warning':''}">${columns.map((c,i)=>`<td tabindex="0" data-column-key="${c[0]}" data-farmer="${Number(b.customer_id)}" class="${i>=3?'numeric ':''}${c[0]==='payable'?amountColor(b.payable):c[0]==='bank_transfer'?'bank-transfer-cell':''}">${c[0]==='bank_transfer'&&b.bank_issue?t('तपशील अपूर्ण','Missing details'):display(b,c,i)}${c[0]==='name'&&warnings.has(Number(b.customer_id))?'<button type="button" class="v498-warning-link" data-v498-bill-diff="'+Number(b.customer_id)+'">⚠ '+v498SignedMoney(warnings.get(Number(b.customer_id)).delta)+' ›</button>':''}</td>`).join('')}</tr>`).join('');
 table.tFoot.innerHTML=`<tr>${columns.map((c,i)=>{if(i===0)return `<td data-column-key="${c[0]}">${t('एकूण','Total')}</td>`;if(i<3)return `<td data-column-key="${c[0]}"></td>`;const values=matches.map(b=>numeric(b,c[0]));const complete=values.length&&values.every(v=>v!==null);const total=complete?values.reduce((a,b)=>a+Math.round(b*(litreColumn(c[0])?1000:100)),0)/(litreColumn(c[0])?1000:100):null;return `<td data-column-key="${c[0]}">${total===null?'—':litreColumn(c[0])?litreValue(total):money(total)}</td>`;}).join('')}</tr>`;
 root.querySelector('#settlementCount').textContent=`${matches.length} / ${rows.length}`;};
 root.querySelector('input').oninput=render;table.tHead.onclick=e=>{const h=e.target.closest('th');if(!h)return;const i=Number(h.dataset.col);dir=sort===i?-dir:1;sort=i;render();};
 table.tBodies[0].onclick=e=>{const warning=e.target.closest('[data-v498-bill-diff]');if(warning){v498ShowBillDifference(rows.find(r=>Number(r.customer_id)===Number(warning.dataset.v498BillDiff)));return;}const cell=e.target.closest('td[data-farmer]');if(cell)billDetail(cell.dataset.farmer);};
 table.tBodies[0].onkeydown=e=>{if(e.target.closest('[data-v498-bill-diff]'))return;const cell=e.target.closest('td');if(!cell)return;const row=cell.parentElement;const moves={ArrowLeft:()=>adjacent(cell,-1),ArrowRight:()=>adjacent(cell,1),ArrowUp:()=>row.previousElementSibling?.cells[cell.cellIndex],ArrowDown:()=>row.nextElementSibling?.cells[cell.cellIndex]};if(moves[e.key]){e.preventDefault();e.stopPropagation();moves[e.key]()?.focus();}else if(e.key==='Enter'){e.preventDefault();e.stopPropagation();billDetail(cell.dataset.farmer);}};
 root._v496Snapshot=()=>({search:root.querySelector('#settlementSearch').value,all:table.dataset.columns==='all',onlyWarnings,sort,dir,x:root.querySelector('.settlement-register-scroll').scrollLeft,y:root.querySelector('.settlement-register-scroll').scrollTop,scroll:window.scrollY});
 root.querySelector('#settlementCopy').onclick=async()=>{const safe=v=>{const x=String(v??'').replace(/[\t\r\n]/g,' ');return /^[=+@-]/.test(x)?"'"+x:x;};const text=[columns.map(label).join('\t'),...matches.map(b=>columns.map((c,i)=>i<3?safe(val(b,c[0])):numeric(b,c[0])??'').join('\t'))].join('\n');try{await navigator.clipboard.writeText(text);toast(t('हिशोब कॉपी झाला','Settlement copied'));}catch(e){alertError(e);}};paintWarnings();render();if(saved){const sc=root.querySelector('.settlement-register-scroll');sc.scrollLeft=saved.x||0;sc.scrollTop=saved.y||0;requestAnimationFrame(()=>window.scrollTo({top:saved.scroll||0,behavior:'instant'}));}
}

function v496ReceiptMarkup(internal){
 if(!internal)throw Error(t('बिल उपलब्ध नाही','Bill unavailable'));
 const bill=internal.farmer_receipt||internal;
 const detail=bill.bill_breakdown;
 if(!detail)throw Error(t('बिलाचा तपशील मिळाला नाही. इंटरनेट जोडून पुन्हा उघडा.','Bill details unavailable. Reopen while online.'));
 const b=detail, layout=DairyAIBillLayout;
 const feed=b.feed_register||[];
 const payable=Number(b.payable);
 return `<div class="receipt v458-owner-receipt"><div class="receipt-head"><strong>${clean(bill.name)} · ${clean(bill.code)}</strong><small>${clean(bill.dairy_name||state.session.dairy.name)}</small><p>${clean(bill.start)} — ${clean(bill.end)}</p></div>


 ${layout.milkTable(bill.milk_lines,bill.start,bill.end)}
 <div class="moneyline"><span>एकूण दूध</span><b>${layout.compact(bill.litres,true)} लि.</b></div>
 ${bill.billable_litres!=null&&Number(bill.billable_litres)!==Number(bill.litres)?`<div class="moneyline"><span>देय दूध</span><b>${layout.compact(bill.billable_litres,true)} लि.</b></div>`:''}

 ${feed.length?`<table class="v458-finance-table v458-feed-table"><thead><tr><th>दि.</th><th>पशुखाद्य</th><th>प्रमाण</th><th>खरेदी ₹</th></tr></thead><tbody>${feed.map(r=>`<tr><td>${clean(r.date||'—')}</td><td>${clean(r.product)}</td><td>${r.quantity==null?'—':clean(layout.compact(r.quantity)+' '+(r.unit||''))}</td><td>${layout.number(r.amount)}</td></tr>`).join('')}</tbody></table>`:''}
 ${layout.financeTable(b,bill,false)}
</div>`;
}
async function billDetail(id){
 const internal=state.billing?.bills.find(b=>b.customer_id===Number(id));if(!internal)return;
 const preview=state.billing,scope=ownerOfflineScope(),full=await v496FullBill(internal,preview);
 if(preview!==state.billing||scope!==ownerOfflineScope())return;
 state.billToShare=full.farmer_receipt||full;
 const diff=v498BillDifference(internal,preview.comparison);
 showModal(t('दूध बिल','Milk bill'),(diff?.warning?v498DifferenceMarkup(diff,preview.comparison,preview.start+' — '+preview.end):'')+v496ReceiptMarkup(full),preview.status==='FINALIZED'?btn(t('PDF डाउनलोड','Download PDF'),'v495PdfDownload','primary','data-id="'+Number(id)+'"'):btn(t('नोंदी बदला','Correct entries'),'v502CorrectBill','outline')+btn('WhatsApp','shareBill','primary'));
}

async function reviewHomeV3(el){
 state.workflowStage='TERM';
 state.ledgerStart=el.dataset.date;
 state.ledgerEnd=el.dataset.date;
 return go('check');
}
async function reviewBillingV3(){
 state.workflowCenter='';state.workflowSearch='';state.reviewTerm={start:state.start,end:state.end};state.reviewFilter=null;
 const issues=state.billing?.v3_issues||[];
 const target=issues.find(x=>x.reason==='NEEDS_APPROVAL'||x.reason==='NEEDS_SENDING')||issues[0];
 if(!target&&Number(state.billing?.pending_scan_count||0)>0){state.scan=null;v496StartDrill('scan');return go('scan');}
 if(!target){const pending=await api('/api/v3/owner/workflow/pending-days?'+qs(state.reviewTerm));const first=pending.days[0];if(first){state.entryDay=first.date;state.entryShift=first.shift;state.workflowStage=first.check?'CHECK':'READY';v496StartDrill('check');return go('check');}}
 if(target?.reason==='RATE_MISMATCH'){toast(t('चालू टर्म बक्षीस दर तपासा','Review current-term Bakshis rate'),true);return;}
 v496StartDrill('check');
 if(target?.date)state.entryDay=target.date;
 if(target?.shift)state.entryShift=target.shift;
 if(target?.reason==='NEEDS_SENDING')state.workflowStage='READY';
 else if(target?.reason==='DUPLICATE_V2_V3'){
  state.workflowStage='TERM';state.ledgerStart=state.start;state.ledgerEnd=state.end;
  return go('check');
 } else state.workflowStage='CHECK';
 await go('check');
}
async function finalizeBills(){
 if(!state.billing)throw Error('No preview');
 if(state.billing.totals_partial||state.billing.settlement_issues?.length)throw Error(t('हिशोबातील त्रुटी सोडवा','Resolve settlement issues first'));
 const scope=ownerOfflineScope(),start=state.start,end=state.end,token=state.token;
 const same=()=>scope===ownerOfflineScope()&&token===state.token&&start===state.start&&end===state.end;
 if(navigator.onLine===false)throw Error(t('इंटरनेट आवश्यक','Internet required'));
 const ready=async()=>{const p=await ownerBillingReadiness(end);if(!same())throw Error('Billing selection changed');if(ownerPendingCount(p)){await openOwnerPending(end);return false;}return true;};
 if(!await ready())return;
 if(state.end>dairyDay())throw Error(t('हा टर्म अजून संपला नाही. मागील पूर्ण १० दिवस निवडा.','This term has not ended. Choose the previous completed term.'));
 if(Number(state.billing.unreconciled_v3_count||0)+Number(state.billing.pending_scan_count||0)>0)
   throw Error(t('अपूर्ण दूध नोंदी तपासणी/Send मध्ये पूर्ण करा; त्यानंतर बिल अंतिम करता येईल.','Finish pending milk checks, Send and duplicate review before finalizing.'));
 const normal=termFor(state.start),early_close=state.end<normal.end&&normal.start===termFor(dairyDay()).start;
 const rows=state.billing.bills||[],bank=rows.filter(b=>b.payout_method!=='CASH').reduce((sum,b)=>sum+Math.max(0,Math.round(Number(b.payout??b.payable)*100)),0)/100,cash=rows.filter(b=>b.payout_method==='CASH').reduce((sum,b)=>sum+Math.max(0,Math.round(Number(b.payout??b.payable)*100)),0)/100;
 if(!confirm(t('एकूण बिले','Total bills')+': '+(state.billing.bill_count??rows.length)+'\n'+t('बँक देय (शेतकरी)','Farmer bank due')+': '+money(bank)+'\n'+t('रोख देय','Cash due')+': '+money(cash)+'\n'+t('निव्वळ देय','Net payable')+': '+money(state.billing.totals?.payable||0)+'\n\n'+t('सर्व बिलं अंतिम करून शेतकऱ्यांना पाठवायची? सर्व संकलकांच्या ऑफलाइन नोंदी Sync केल्या आहेत? नंतर थेट बदलता येणार नाहीत.','Finalize and send all bills? Confirm that all collectors have synced. Finalized bills cannot be directly edited.')+(early_close?'\n'+t('पुढील बिल','Next bill')+' '+billingNextDate(state.end)+' – '+normal.end:'')))return;
 if(!await ready())return;
 const result=await post('/api/v2/billing/finalize',{start,end,early_close});if(!same())return;toast(result.already_finalized?t('आधीच अंतिम झाले','Already finalized'):t('बिलं अंतिम झाली','Bills finalized'));await go('billing',{billingSubview:state.billingSubview==='bank'?'bank':'main'})}
async function acceptPlatformFees(){const p=state.pendingFees;if(!p)return;const ok=confirm('दाखविलेले सर्व नवीन शेतकरी व डेअरी टर्म शुल्क मंजूर करायचे?');if(!ok)return;await post('/api/v2/finance/platform-fees/accept',{pricing_ids:p.dairy_pricing.map(x=>x.id),farmer_override_ids:p.farmer_overrides.map(x=>x.id),acknowledge:'I_ACCEPT_PLATFORM_FEES',farmer_authorization_confirmed:confirm('शुल्क कपातीसाठी संबंधित शेतकऱ्यांची लेखी / नोंदवलेली मंजुरी घेतली आहे का?')});toast('नवीन शुल्क मंजूर झाले');await go('billing')}
function shareBill(){const b=state.billToShare;if(!b)return;
 const phone=b.phone?.replace(/\D/g,'');if(!phone)throw Error(t('शेतकऱ्याचा मोबाईल क्रमांक नाही','Farmer phone number missing'));
 const detail=b.bill_breakdown;
 if(!detail)throw Error(t('बिलाचा तपशील मिळाला नाही','Bill details unavailable'));
 const format=DairyAIBillLayout.number;
 const {rows,outstanding}=DairyAIBillLayout.financeRows(detail,b);
 const text=[state.session.dairy.name,b.name+' ('+b.code+')',b.start+' — '+b.end,
   ...(detail.bakshis_notes||[]),
   ...detail.credits.map(([label,amount])=>label+': ₹'+format(amount)),
   'एकूण जमा: ₹'+format(detail.total_earnings),
   ...rows.map(row=>row.label+': कपात ₹'+format(row.recovered)+' · येणे बाकी ₹'+format(row.outstanding)),
   'एकूण कपात: ₹'+format(detail.total_deductions),'एकूण येणे बाकी: ₹'+format(outstanding),
   (Number(detail.payable)<0?'डेअरीला द्यायची रक्कम':'तुम्हाला मिळणारी रक्कम')+': ₹'+format(Math.abs(Number(detail.payable))),
   b.payable_in_words||''].join('\n');
 window.open(`https://wa.me/${phone.length===10?'91'+phone:phone}?text=${encodeURIComponent(text)}`,'_blank','noopener')}
async function shareAccount(id){if($('#dialog').open&&$('#dialog [data-farmer-profile][data-dirty=true]')&&!confirm(t('जतन न केलेले बदल सोडून लिंक पाठवायची?','Discard unsaved changes and send the app link?')))return;await ownerInviteFarmerById(id)}
let reportRange=null;
async function reportsPage(){
 const range=reportRange||{start:state.start,end:state.end},start=range.start,end=range.end,scope=ownerOfflineScope();
 const d=await api(`/api/v2/reports?start=${start}&end=${end}`,'GET',null,{fresh:navigator.onLine!==false});
 if(d.incomplete_milk_days===undefined){d.estimated_surplus=null;d.milk_margin=null;d.milk_purchase=null;d.milk_revenue=null;d.milk_cost=null;d.complete=false;d.daily=[];}
 if(state.page!=='reports'||scope!==ownerOfflineScope()||(reportRange&&(reportRange.start!==start||reportRange.end!==end)))return;
 const amount=v=>v==null?'—':money(v);
 $('#view').innerHTML=`<div class="filterbar auto-range"><div class="field"><label for="reportFrom">${t('पासून','From')}</label><input id="reportFrom" type="date" value="${clean(start)}"></div><div class="field"><label for="reportTo">${t('पर्यंत','To')}</label><input id="reportTo" type="date" value="${clean(end)}"></div><button class="btn outline" id="reportTerm">${t('सध्याचा हिशोब','Current term')}</button><p class="date-range-error" id="reportError" hidden></p></div>
 <div class="stats">${stat(t('दूध खरेदी','Milk purchase'),amount(d.milk_purchase??d.milk_cost),'','◉')}${stat(t('दूध विक्री','Milk sales'),amount(d.milk_revenue),'','↗')}${stat(t('पशुखाद्य नफा','Feed margin'),money(d.feed_margin),'','▣')}${stat(t('खर्च','Expenses'),money(d.expenses),'','₹')}</div>
 ${panel(t('व्यवसायाचा अंदाजे नफा','Estimated operating surplus'),`<div class="statvalue ${Number(d.estimated_surplus)<0?'v473-negative':''}">${amount(d.estimated_surplus)}</div>${d.custom_rules_pending_days?`<p class="small-muted">${t('बिल नियमांचा अंतिम खर्च बिल मंजूर झाल्यावर दिसेल.','Rule adjustments appear after bill finalization.')}</p>`: ''}
 <div class="v473-report-breakdown"><span>${t('दूध नफा','Milk margin')} <b>${amount(d.milk_margin)}</b></span><span>${t('बक्षीस','Annual bonus')} <b>${money(d.annual_bonus||0)}</b></span><span>${t('बिलासाठी बक्षीस','Planned bonus')} <b>${money(d.scheduled_bonus||0)}</b></span><span>${t('दर फरक','Rate difference')} <b>${money(d.difference||0)}</b></span><span>${t('नियमित बक्षीस','Regular bonus')} <b>${money(d.immediate_bakshis||0)}</b></span><span>${t('राखीव बक्षीस','Deferred bonus')} <b>${money(d.deferred_bakshis||0)}</b></span><span>${t('निकाली राखीव','Deferred settled')} <b>${money(d.deferred_settled||0)}</b></span><span>${t('वाटप फरक / अतिरिक्त बक्षीस','Payout variance / extra bonus')} <b>${money(d.bonus_payout_variance||0)}</b></span>${Number(d.custom_rule_adjustment)?`<span>${t('बिल नियम खर्च बदल','Settlement rule cost adjustment')} <b>${money(d.custom_rule_adjustment)}</b></span>`:''}<span>${t('अनामत देय','Anamat due')} <b>${money(d.anamat_due||0)}</b></span><span>${t('अनामत जमा','Anamat collected')} <b>${money(d.anamat_collected||0)}</b></span></div>
 <p class="small-muted">${d.complete?t('अंदाजित नफा · सर्व विक्री व खर्च नोंदवा.','Estimated surplus · record all sales and expenses.'):t('खरेदी व विक्री तपासणी, बाकी दर किंवा बक्षीस तपासा.','Review purchase and sales approvals, pending rates or bonuses.')}</p><div class="notice warn">${t('अनामत आणि अॅडव्हान्स नफा नाहीत. जुने बक्षीस वाटप पुन्हा खर्चात मोजलेले नाही.','Anamat and advance balances are not profit. Previously withheld bonus releases are not a new expense.')}</div>`)}
 ${panel(t('दिवसनिहाय हिशोब','Daily breakdown'),`<div class="v473-daily-list">${(d.daily||[]).slice().reverse().map(r=>`<article><header><b>${clean(r.date.split('-').reverse().join('/'))}</b><strong class="${Number(r.estimated_surplus)<0?'v473-negative':''}">${t('निव्वळ','Net')}: ${amount(r.estimated_surplus)}</strong></header><div class="v473-day-metrics"><span>${t('खरेदी','Purchase')}<b>${amount(r.milk_purchase)}</b></span><span>${t('विक्री','Sales')}<b>${amount(r.milk_revenue)}</b></span><span>${t('दूध नफा','Milk margin')}<b>${amount(r.milk_margin)}</b></span><span>${t('बक्षीस','Bonus')}<b>${money(Number(r.annual_bonus)+Number(r.scheduled_bonus))}</b></span></div>${r.pending_prices?`<small>${t('दर बाकी','Pending prices')}</small>`:''}</article>`).join('')}</div>`)}
 ${panel(t('खर्च','Expenses'),`<div class="actions">${btn('＋ '+t('खर्च भरा','Add expense'),'newExpense')}</div>`)}`;
 const apply=()=>{const start=value('reportFrom'),end=value('reportTo'),gap=(Date.parse(end)-Date.parse(start))/86400000;
  if(!start||!end||!Number.isFinite(gap)||gap<0||gap>34){$('#reportError').textContent=t('जास्तीत जास्त ३५ दिवस निवडा.','Choose up to 35 days.');$('#reportError').hidden=false;return;}
  reportRange={start,end};void run(reportsPage);};
 $('#reportFrom').onchange=apply;$('#reportTo').onchange=apply;
 $('#reportTerm').onclick=()=>{reportRange=termFor(dairyDay());void run(reportsPage);};
}

function dispatchDialog(){showModal(t('दूध विक्री नोंद','Record milk dispatch'),`<div class="formgrid">${input('dDate',t('तारीख','Date'),today(),'date')}${input('dLitres',t('विकलेले लिटर','Litres sold'),'','number','min="0.001" step="0.001"')}${input('dAmount',t('विक्रीची एकूण रक्कम','Total revenue'),'','number','min="0" step="0.01"')}${input('dBuyer',t('खरेदीदार','Buyer'))}</div>`,btn(t('जतन करा','Save dispatch'),'saveDispatch','primary'))}
async function saveDispatch(){await post('/api/v2/dispatch',{dispatch_date:value('dDate'),litres:value('dLitres'),amount:value('dAmount'),buyer:value('dBuyer')});closeModal();toast(t('दूध विक्री जतन झाली','Dispatch saved'));await go('reports')}
function expenseDialog(){showModal(t('खर्च भरा','Record expense'),`<div class="formgrid">${input('eDate',t('तारीख','Date'),today(),'date')}${select('eCategory',t('खर्च प्रकार','Category'),[['transport',t('वाहतूक','Transport')],['electricity',t('वीज','Electricity')],['labour',t('कामगार','Labour')],['maintenance',t('दुरुस्ती','Maintenance')],['other',t('इतर','Other')]])}${input('eAmount',t('रक्कम','Amount'),'','number','min="0.01" step="0.01"')}${input('eNote',t('तपशील','Notes'))}</div>`,btn(t('जतन करा','Save expense'),'saveExpense','primary'))}
async function saveExpense(){await post('/api/v2/expenses',{expense_date:value('eDate'),category:value('eCategory'),amount:value('eAmount'),note:value('eNote')});closeModal();toast(t('खर्च जतन झाला','Expense saved'));await go('reports')}
const recoveryLabels={
 legacy:['जुनी बाकी (तपशील उपलब्ध नाही)','Legacy unclassified dues'],
 feed:['पशुखाद्य','Cattle feed'],advance_interest:['अॅडव्हान्सचे व्याज','Advance interest'],
 advance_principal:['अॅडव्हान्स हप्ता','Advance installment'],anamat:['अनामत','Anamat'],
 ghasara:['लिटर घट','Litre ghasara'],platform_fee:['ॲप शुल्क','App charges'],
 management:['व्यवस्थापन खर्च','Management expense'],rate_difference:['दर फरक कपात','Rate difference'],
 other:['इतर कपात','Other deductions']
};
function renderRecoveryPriority(){
 const target=$('#recoveryPriority');if(!target)return;
 const rows=state.recoveryPriority;
 if(!Array.isArray(rows)){target.textContent=t('वसुली क्रम मिळाला नाही. पुन्हा प्रयत्न करा.','Recovery priority could not be loaded. Reopen settings.');return;}
 target.innerHTML=`<p class="small-muted">${t('वरची कपात आधी होईल. प्रत्येक प्रकारात जुनी बाकी आधी वसूल होईल.','First category is recovered first; oldest dues first within each category.')}</p><ol class="recovery-priority-list">${rows.map((key,i)=>`<li><span class="priority-index">${i+1}</span><span>${clean(t(...recoveryLabels[key]))}</span><button type="button" data-action="moveRecoveryPriority" data-index="${i}" data-step="-1" aria-label="${clean(t('वर हलवा','Move up'))}" ${i===0?'disabled':''}>↑</button><button type="button" data-action="moveRecoveryPriority" data-index="${i}" data-step="1" aria-label="${clean(t('खाली हलवा','Move down'))}" ${i===rows.length-1?'disabled':''}>↓</button></li>`).join('')}</ol>${btn(t('वसुली क्रम जतन करा','Save recovery priority'),'saveRecoveryPriority','primary')}`;
}
function moveRecoveryPriority(el){
 if(state.recoveryPrioritySaving)return;
 const list=state.recoveryPriority,i=Number(el.dataset.index),j=i+Number(el.dataset.step);
 if(!Array.isArray(list)||!Number.isInteger(i)||!Number.isInteger(j)||i<0||i>=list.length||j<0||j>=list.length)return;
 [list[i],list[j]]=[list[j],list[i]];renderRecoveryPriority();
}
async function saveRecoveryPriority(){
 if(state.session.role!=='OWNER'||!Array.isArray(state.recoveryPriority)||state.recoveryPrioritySaving)return;
 state.recoveryPrioritySaving=true;
 try{
   const result=await put('/api/v2/billing/recovery-priority',{priority:state.recoveryPriority.slice()});
   state.recoveryPriority=result.priority;renderRecoveryPriority();toast(t('वसुली क्रम जतन झाला','Recovery priority saved'));
 }finally{state.recoveryPrioritySaving=false;}
}
function legacyFinancialPolicyPanel(p){return panel(t('डेअरी आर्थिक नियम','Dairy financial settings'),`<div class="formgrid">${input('pFrom',t('लागू तारीख','Effective from'),today(),'date')}
 ${input('pAnamat',t('अनामत ₹/लिटर','Anamat ₹ per litre'),p.anamat_rate||'1','number','min="0" step="0.01"')}
 ${input('pManagementDeduction',t('व्यवस्थापन / डिझेल कपात ₹ प्रति शेतकरी प्रति टर्म','Management / diesel deduction per farmer per term (₹)'),p.management_deduction||'0','number','min="0" step="0.01"')}
 ${input('pInterest',t('वार्षिक व्याज दर (%)','Annual interest (%)'),p.annual_interest_rate||'0','number','min="0" step="0.01"')}
 ${select('pInterestMethod',t('व्याज मोजणी','Interest method'),[['REDUCING_BALANCE',t('उर्वरित रकमेवर','Reducing balance')],['SIMPLE',t('मूळ रकमेवर','Simple principal')]],p.interest_method||'REDUCING_BALANCE')}
 ${select('pInterestPeriod',t('व्याज कालावधी','Interest period'),[['MONTHLY',t('महिन्याचे','Monthly')],['PER_BILLING_TERM',t('टर्मनुसार','Per term')]],p.interest_period||'MONTHLY')}
 ${select('pDayCount',t('वर्षातील दिवस','Day-count basis'),[['ACTUAL_365','365'],['ACTUAL_360','360']],p.day_count_convention||'ACTUAL_365')}
 </div>
 <div class="actions" style="margin-top:17px">${btn(t('नवीन नियम जतन करा','Save new policy version'),'savePolicy','primary')}</div>
 <div class="notice" style="margin-top:12px">${t('व्याज दर हा वार्षिक टक्केवारी आहे. प्रत्यक्ष दिवसांनुसार हिशोब होतो.','Interest is an annual percentage prorated by actual days.')}</div>`);}
async function settingsPage(){state.recoveryPriority=null;
 $('#view').innerHTML=`<div class="narrow"><p class="small-muted">${t('दर आणि नियम एकदाच सेट करा. नवीन नियम लागू तारखेनुसार चालतील.','Configure policies once for the dairy. Versions apply by date.')}</p>
 ${state.session.role==='OWNER'?panel(t('कपात','Deductions'),btn(t('कपात पहा','View deductions'),'openKapat','outline')):''}
 ${state.session.role==='OWNER'?panel(t('डेअरीचे पैसे जाणारे बँक खाते','Dairy debit bank account'),`<div class="moneyline"><span id="dairyBankStatus">${t('खाते तपासत आहे…','Loading bank account…')}</span><button class="iconbutton icon-edit" data-action="dairyBank" aria-label="${t('बँक खाते बदला','Edit dairy bank account')}" title="${t('बँक खाते बदला','Edit dairy bank account')}">✎</button></div><p class="small-muted">${t('शेतकऱ्यांना बँकेने पैसे देण्यासाठी हे खाते वापरले जाईल.','Account used as debit account in the payment Excel file.')}</p><div id="v501BankSetting" class="small-muted"></div><details id="v501PayoutHistory"><summary>${t('पेमेंट इतिहास','Payment history')}</summary><div id="v501PayoutHistoryHost"></div></details>`):''}
 ${state.session.role==='OWNER'?panel(t('ॲप सदस्यत्व','App subscription'),`<details id="subscriptionDetails"><summary>${t('शुल्क व भरणा तपशील','Fees and payment details')}</summary><div id="subscriptionHistory"></div></details>`):''}
 ${panel(t('इतर सेटिंग्ज','Other settings'),`<div class="moneyline"><span>${t('डेअरी','Dairy')}</span><b>${clean(state.session.dairy.name)}</b></div><div class="moneyline"><span>${t('तुमचा अधिकार','Your role')}</span><b>${clean(state.session.role)}</b></div><div class="moneyline"><span>${t('तुमची भाषा','Language')}</span><b>${state.lang==='mr'?'मराठी':'English'}</b></div><div class="actions" style="margin-top:10px">${btn(t('भाषा बदला','Change language'),'language')}${btn(t('प्रलंबित नोंदींचा बॅकअप','Back up pending records'),'ownerRecoveryBackup')}</div>`)}
 ${panel(t('ऑफलाइन साठवण','Offline storage'),'<div id="v496StorageStatus" class="small-muted"></div>')}
 ${panel(t('स्कॅन इंजिन','AI extraction'),`<div id="aiHealth">${loading()}</div>`)}</div>`;
 if(state.session.role==='OWNER'){const b=await run(()=>api('/api/v2/bank/dairy'));if($('#dairyBankStatus'))$('#dairyBankStatus').textContent=b?.configured?`${b.masked_account} · ${b.bank_name||b.ifsc}`:t('अजून खाते जोडलेले नाही','Debit account not configured');}
 const bankSetting=$('#v501BankSetting'),payoutHistory=$('#v501PayoutHistory'),payoutScope=ownerOfflineScope();if(bankSetting)void api('/api/v2/payouts/profile','GET',null,{fresh:true,persist:false}).then(p=>{if(bankSetting.isConnected&&payoutScope===ownerOfflineScope())bankSetting.textContent=p.enabled?p.bank+' · '+t('बँक पेमेंट सक्रिय','Bank payments active'):t('नवीन बँक पेमेंट सेटअप प्रशासकाकडे','Bank payment onboarding managed by admin');}).catch(()=>{});
 if(payoutHistory)payoutHistory.ontoggle=()=>{const host=$('#v501PayoutHistoryHost');if(payoutHistory.open&&host)void window.DairyAIPayouts?.mountOwner(host,{api,t,money,historyOnly:true,date:dairyDay,token:()=>state.token,valid:()=>payoutScope===ownerOfflineScope(),fixCustomer:id=>customerBankDialog({dataset:{id}}),fixDairy:dairyBankDialog});};
 const cacheStatus=$('#v496StorageStatus');if(cacheStatus){void Promise.all([navigator.storage?.estimate?.().catch(()=>null),window.DairyAIFinalizedBills?.usage().catch(()=>null)]).then(([storage,archive])=>{if(!cacheStatus.isConnected)return;const mb=n=>(n/1048576).toFixed(1)+' MiB';cacheStatus.textContent=(archive==null?'':t('जतन केलेली बिले','Cached bills')+': '+mb(archive)+' · ')+(storage?.usage==null?t('साठवण माहिती उपलब्ध नाही','Storage estimate unavailable'):t('ॲप साठवण','App storage')+': '+mb(storage.usage)+(storage.quota?' / '+mb(storage.quota):''));});}
 const subscriptionDetails=$('#subscriptionDetails');if(subscriptionDetails)subscriptionDetails.addEventListener('toggle',async()=>{if(!subscriptionDetails.open)return;const target=$('#subscriptionHistory');try{const data=await api('/api/v2/finance/platform-fees/remittances');target.innerHTML=(data.remittances||[]).map(r=>`<div class="moneyline"><span>${clean(r.period_start)} – ${clean(r.period_end)} · ${clean(r.status)}</span><b>${money(r.amount)}</b></div><small>${t('शेतकरी','Farmer')} ${money(r.farmer_amount)} · ${t('डेअरी','Dairy')} ${money(r.owner_amount)} · ${t('कालावधी समाप्ती','Cycle ends')} ${clean(r.cycle_end)}</small>`).join('')||t('अद्याप शुल्क नाही','No fees yet')}catch(e){target.textContent=e.message}});
 const result=await run(()=>api('/api/ai/health'));$('#aiHealth').innerHTML=result?`<div class="moneyline"><span>${clean(result.provider)}</span>${pill(result.connected?t('जोडलेले','Connected'):t('तपासा','Check'),result.connected?'':'warn')}</div><small>${clean(result.message||result.model||'')}</small>`:`<div class="notice warn">${t('AI सेवा तपासता आली नाही','AI provider unavailable')}</div>`;
}
async function refreshFcmStatus(){
 const target=$('#fcmHealth');if(!target)return;
 try{const data=await api('/api/v3/owner/push/status');
   const ready=data.web_configured&&data.service_credentials_available&&
     (data.delivery_mode==='inline'?data.inline_running:true);
   target.innerHTML=`<div class="notice ${ready?'ok':'warn'}">${ready?t('Firebase सेटअप तयार आहे.','Firebase configuration is ready.'):
     t('Firebase पूर्णपणे सेट नाही. Render Environment आणि background worker तपासा.','Firebase needs configuration or a running delivery worker.')}</div>
     <div class="moneyline"><span>${t('नोंदणीकृत फोन','Registered devices')}</span><b>${num(data.registered_devices)}</b></div>
     <div class="moneyline"><span>${t('सूचना रांगेत','Queued notifications')}</span><b>${num(data.pending_outbox)}</b></div>
     <div class="moneyline"><span>${t('वेब सेटिंग्ज','Web configuration')}</span><b>${data.web_configured?'✓':'✕'}</b></div>
     <div class="moneyline"><span>${t('सेवा खाते','Service credentials')}</span><b>${data.service_credentials_available?'✓':'✕'}</b></div>
     <div class="moneyline"><span>${t('पाठवणारा','Dispatcher')}</span><b>${clean(data.delivery_mode==='inline'?(data.inline_running?'Running':'Not running'):'External worker')}</b></div>
     <p class="small-muted">${t('सूचना मिळण्यासाठी फोनवर परवानगी द्या.','Allow notifications on the phone.')}</p>`;
 }catch(error){target.textContent=t('Firebase स्थिती मिळाली नाही.','Firebase diagnostics unavailable: ')+String(error.message||error)}
}
async function savePolicy(){const interest=Number(value('pInterest'));const anamat=Number(value('pAnamat'));const body={effective_from:value('pFrom'),
 anamat_enabled:anamat>0,anamat_rate:anamat,anamat_cow_rate:null,anamat_buffalo_rate:null,
 management_deduction:value('pManagementDeduction')||'0',
 interest_enabled:interest>0,annual_interest_rate:interest,interest_period:value('pInterestPeriod'),
 interest_method:value('pInterestMethod'),day_count_convention:value('pDayCount'),billing_term_days:10};
 await post('/api/settings/financial-policy',body);toast(t('नवीन नियम जतन झाले','Policy version saved'));await go('rules')}
function assistantPage(){$('#view').innerHTML=`<section class="panel narrow"><div class="panelhead"><h2>${t('मराठी सहाय्यक','Marathi assistant')}</h2>${pill('AI')}</div>
 <p class="small-muted">${t('उदा. D001 या शेतकऱ्याची बाकी किती?','Ask about a farmer’s milk, feed, advance or balance.')}</p>
 <div class="field"><label>${t('तुमचा प्रश्न','Your question')}</label><textarea id="assistantInput" rows="3" placeholder="${t('D001 ची बाकी किती आहे?','What is D001 balance?')}"></textarea></div>
 <div class="actions" style="margin-top:12px">${btn('🎙 '+t('बोला','Speak'),'voiceInput')}${btn(t('विचारा','Ask DairyAI'),'assistantAsk','primary')}</div><div id="assistantResponse" style="margin-top:16px"></div>
 <div class="notice" style="margin-top:17px">${t('AI ला फक्त विचारलेल्या खात्याची तपासलेली माहिती दिली जाते.','AI receives only the server-verified account facts needed for this question.')}</div></section>`}
async function askAssistant(){const q=value('assistantInput').trim();if(!q)throw Error(t('प्रश्न लिहा','Enter a question'));$('#assistantResponse').innerHTML=loading();const r=await post('/api/assistant',{query:q});$('#assistantResponse').innerHTML=`<div class="notice">${clean(r.answer)}</div>`}
function voiceInput(){const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;if(!Speech)throw Error(t('या ब्राउजरमध्ये आवाज सुविधा उपलब्ध नाही','Voice recognition not supported in this browser'));
 const recognizer=new Speech();recognizer.lang=state.lang==='mr'?'mr-IN':'en-IN';recognizer.onresult=e=>{$('#assistantInput').value=e.results[0][0].transcript};recognizer.onerror=e=>toast(String(e.error),true);recognizer.start()}

async function customerBankDialog(el){const id=Number(el.dataset.id);state.bankCustomerId=id;
 const current=await api(`/api/v2/bank/customers/${id}`);
 const customer=state.customers.find(c=>c.id===id);
 showModal(`${t('बँक खाते','Bank account')} · ${clean(customer?.name||id)}`,
 `<div class="notice">${current.configured?`${t('सध्याचे खाते','Current account')}: ${clean(current.masked_account)} · ${clean(current.ifsc)}`:t('खाते जोडलेले नाही','No bank account saved')}</div>${bankAccountFields('bankFarmer',current)}`,
 btn(t('सुरक्षितपणे जतन करा','Save securely'),'saveFarmerBank','primary'));attachLegacyBankSuggestions('bankFarmer')}
async function saveFarmerBank(){await put(`/api/v2/bank/customers/${state.bankCustomerId}`,readBankFields('bankFarmer'));closeModal();toast(t('बँक खाते जतन झाले','Bank account saved'));
 if(state.page==='billing'&&['bank','main'].includes(state.billingSubview))await go('billing',{billingSubview:'bank'});else if(state.bankPeriod)await bankPreviewDialog();else if(state.page==='billing')await go('billing');}
async function dairyBankDialog(){const current=await api('/api/v2/bank/dairy');showModal(t('डेअरी बँक खाते','Dairy debit bank account'),
 `<div class="notice">${current.configured?`${t('सध्याचे खाते','Current account')}: ${clean(current.masked_account)}`:t('बँक खाते जोडलेले नाही','No bank account saved')}</div>${bankAccountFields('bankDairy',current)}`,
 btn(t('सुरक्षितपणे जतन करा','Save securely'),'saveDairyBank','primary'));attachLegacyBankSuggestions('bankDairy')}
async function saveDairyBank(){await put('/api/v2/bank/dairy',readBankFields('bankDairy'));closeModal();toast(t('डेअरी खाते जतन झाले','Dairy bank account saved'));if(state.page==='billing'&&['bank','main'].includes(state.billingSubview))await go('billing',{billingSubview:'bank'});else if(state.page==='payroll')await go('payroll',{payrollSubview:state.payrollSubview});else if(state.bankPeriod)await bankPreviewDialog();else await go(state.page==='billing'?'billing':'settings')}
// Download a real PDF from immutable, tenant-checked finalized snapshots. This
// works in installed PWAs without a blocked popup or the browser print dialog.
// Bank details are never required or included in these farmer slips.
async function printFinalizedBills(customerId=null, requestedPeriod=null) {
 const period = requestedPeriod ? (state.bankHistory||[]).find(p => p.id===requestedPeriod && p.status==='FINALIZED')
   : (state.bankHistory||[]).find(p => p.status==='FINALIZED' && p.start===state.start && p.end===state.end);
 if (!period) throw Error(t('PDF साठी अंतिम टर्म निवडा.','Select a finalized term to download.'));
 const suffix=customerId===null?'_All_Farmers':`_${Number(customerId)}`;
 const path=`/api/v2/billing/${period.id}/bills.pdf${customerId===null?'':'?customer_id='+Number(customerId)}`;
 const response=await DairyAIReports.getReport(path,state.token,toast);
 if(!response.ok){let detail;try{detail=(await response.json()).detail}catch{detail=`HTTP ${response.status}`}
   throw Error(typeof detail==='string'?detail:JSON.stringify(detail));}
 if(!response.headers.get('content-type')?.includes('application/pdf'))throw Error('PDF सेवा उपलब्ध नाही. Backend अपडेट करा.');
 const blob=await response.blob();if(!blob.size)throw Error('PDF फाइल रिकामी आहे.');
 const url=URL.createObjectURL(blob),link=document.createElement('a');
 link.href=url;link.download=`DairyAI_Bills_${period.start}_${period.end}${suffix}.pdf`;
 link.hidden=true;document.body.append(link);link.click();link.remove();
 setTimeout(()=>URL.revokeObjectURL(url),60000);
 toast(customerId===null?t('सर्व शेतकऱ्यांची एकत्र PDF फाइल तयार झाली.','All farmer bills saved in one PDF.')
   :t('शेतकऱ्याचे PDF बिल तयार झाले.','Farmer bill downloaded.'));
}
async function openReceiptPDF(customerId,periodId){
 const compactPath=`/api/v2/billing/${periodId}/bills.pdf${customerId==null?'':'?customer_id='+Number(customerId)}`;
 const path=compactPath+(customerId==null?'':'&layout=detail');
 const res=await DairyAIReports.getReport(path,state.token,toast);
 if(!res.ok||!res.headers.get('content-type')?.includes('application/pdf'))throw Error(t('PDF उपलब्ध नाही','PDF unavailable'));
 const url=URL.createObjectURL(await res.blob());
 showModal(t('दूध बिल','Milk bill'),`<div class="receipt-pdf-preview"><iframe title="PDF" src="${url}"></iframe></div>`,`<a class="btn outline" href="${url}" target="_blank" rel="noopener">${customerId==null?t('PDF उघडा / छापा','Open PDF / print'):t('संपूर्ण बिल उघडा','Open detailed bill')}</a>${customerId==null?`<a class="btn primary" href="${url}" download="DairyAI_Bills.pdf">${t('PDF डाउनलोड','Download PDF')}</a>`:`<button type="button" class="btn primary" id="downloadCompactReceipt">${t('छपाईसाठी PDF','Print-ready PDF')}</button>`}`);
 const compactButton=document.getElementById('downloadCompactReceipt');
 if(compactButton)compactButton.onclick=async()=>{
   compactButton.disabled=true;
   try{
     const response=await DairyAIReports.getReport(compactPath,state.token,toast);
     if(!response.ok||!response.headers.get('content-type')?.includes('application/pdf'))throw Error(t('PDF उपलब्ध नाही','PDF unavailable'));
     const blob=await response.blob(),address=URL.createObjectURL(blob),link=document.createElement('a');
     link.href=address;link.download='DairyAI_Bill.pdf';link.hidden=true;document.body.append(link);link.click();link.remove();
     setTimeout(()=>URL.revokeObjectURL(address),60000);
   }catch(err){toast(err.message)}finally{compactButton.disabled=false}
 };
 $('#dialog').addEventListener('close',()=>setTimeout(()=>URL.revokeObjectURL(url),60000),{once:true});
}
function printTermBills(el){return openReceiptPDF(null,Number(el?.dataset?.id)||state.bankPeriod)}
function printBill(){return printFinalizedBills(state.billToShare?.customer_id||null)}

// Finalized settlement ledger Excel is deliberately different from an ICICI bank file:
// it includes unbanked/cash farmers and requires no debit/beneficiary accounts.
async function downloadSettlementExcel(el){
 const chosen=Number(el?.dataset?.id)||null;
 const period=chosen?(state.bankHistory||[]).find(p=>p.id===chosen&&p.status==='FINALIZED')
   :(state.bankHistory||[]).find(p=>p.status==='FINALIZED'&&p.start===state.start&&p.end===state.end);
 if(!period)throw Error(t('प्रथम अंतिम टर्म निवडा.','Select a finalized term first.'));
 const res=await DairyAIReports.getReport(`/api/v2/billing/${period.id}/settlement.xlsx`,state.token,toast);
 if(!res.ok){let detail;try{detail=(await res.json()).detail}catch{detail=`HTTP ${res.status}`};throw Error(typeof detail==='string'?detail:JSON.stringify(detail));}
 const url=URL.createObjectURL(await res.blob());
 try{const a=document.createElement('a');a.href=url;
   a.download=`DairyAI_Settlements_${period.start}_${period.end}.xlsx`;
   document.body.appendChild(a);a.click();a.remove();}
 finally{setTimeout(()=>URL.revokeObjectURL(url),5000);}
 toast(t('अंतिम शेतकरी हिशोब Excel डाउनलोड झाला.','Finalized settlement Excel downloaded.'));
}

// ICICI's exact 19-column upload order. Browser cells mask bank accounts;
// the downloadable XLSX contains the authorized full account numbers.
const ICICI_PREVIEW_HEADERS=['PYMT_PROD_TYPE_CODE','PYMT_MODE','DEBIT_ACC_NO','BNF_NAME',
 'BENE_ACC_NO','BENE_IFSC','AMOUNT','DEBIT_NARR','CREDIT_NARR','MOBILE_NUM',
 'EMAIL_ID','REMARK','PYMT_DATE','REF_NO','ADDL_INFO1','ADDL_INFO2','ADDL_INFO3','ADDL_INFO4','ADDL_INFO5'];
function bankPreviewTable(rows,paymentDate){
 const formatted=paymentDate?.split('-').reverse().join('-')||'';
 return `<div class="bank-preview-scroll"><table class="bank-preview-grid"><thead><tr>${ICICI_PREVIEW_HEADERS.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>{
 const cells=['PAB_VENDOR',r.mode,r.debit_account_masked,r.name,r.beneficiary_account_masked,r.ifsc,
  Number(r.amount).toFixed(2),' ',' ',r.mobile_masked||' ',' ',' ',formatted,' ',' ',' ',' ',' ',' '];
 return `<tr title="${clean(r.code)}">${cells.map((cell,i)=>`<td class="${i===6?'bank-money':''}">${clean(cell)}</td>`).join('')}</tr>`;
 }).join('')}</tbody></table></div>`;
}
async function bankPreviewDialog(periodId=null){
 if(state.page==='billing'&&['bank','main'].includes(state.billingSubview))return go('billing',{billingSubview:'bank'});
 if(state.session.role!=='OWNER')throw Error(t('फक्त मालकाला पेमेंट फाईल तयार करता येते','Only owners can generate bank files'));
 const periods=state.bankHistory||[];
 if(!periods.length){showModal(t('ICICI पेमेंट Excel','ICICI payment Excel'),
  `<div class="notice warn">${t('बँक फाईल तयार करण्यापूर्वी १० दिवसांचा हिशोब अंतिम करा.','Finalize a 10-day billing period before preparing the bank file.')}</div>`);return;}
 const id=periodId||state.bankPeriod||periods[0].id;
 if(!periods.some(p=>p.id===id))throw Error('Billing period not finalized');
 state.bankPeriod=id;
 const result=await api(`/api/v2/bank/billing/${id}/preview`);
 state.bankPreview=result;
 const issues=result.missing.map(m=>`<div class="moneyline bank-issue"><span><b>${clean(m.code)} · ${clean(m.name)}</b><small>${clean(m.reason)}</small></span>${m.customer_id?`<button class="iconbutton icon-edit" data-action="customerBank" data-id="${m.customer_id}" title="${t('खाते जोडा','Add bank account')}" aria-label="${t('खाते जोडा','Add bank account')}">✎</button>`:btn(t('खाते जोडा','Add account'),m.code==='DAIRY'?'dairyBank':'goBankSettings')}</div>`).join('');
 const shown=result.preview_rows||[];
 const cashRows=result.cash||[];
 showModal(t('शेतकरी पेमेंट · रोख / ICICI Excel','Farmer payouts · Cash / ICICI Excel'),`<div class="stack">
 <div class="notice">${t('ही निव्वळ झलक आहे; खाते क्रमांक झाकले आहेत. डाउनलोड झालेल्या Excel मध्ये पूर्ण क्रमांक असतील. फाईल डाउनलोड केल्याने पैसे पाठवले जात नाहीत.','This preview masks account numbers. The actual Excel contains full bank details. Download does NOT send money.')}</div>
 <div class="formgrid"><div class="field"><label for="bankTermSelect">${t('अंतिम टर्म','Finalized term')}</label><strong>${clean(result.start)} — ${clean(result.end)}</strong></div>
 <div class="field"><label for="bankPaymentDate">${t('पेमेंट तारीख','Payment date')}</label><input id="bankPaymentDate" type="date" value="${today()}" required></div></div>
 <div class="stats" style="grid-template-columns:repeat(2,minmax(0,1fr))">${stat(t('पेमेंटसाठी पात्र','Positive payouts'),num(result.eligible),'','♙')}${stat(t('बँक नोंदी','Bank-ready rows'),num(result.ready),'','₹')}</div>
 ${cashRows.length?`<section class="cash-settlement-list"><h3>${t('रोख व्यवहाराचा सारांश','Cash settlement summary')}</h3>
 <p><strong>${num(result.cash_count)} ${t('शेतकरी','farmers')} · ${money(result.cash_total)}</strong></p>
 <p class="small-muted">${t('टर्म अंतिम करतानाच रोख देयकांचा हिशोब आपोआप पूर्ण मानला जातो. स्वतंत्र बटण दाबण्याची गरज नाही.','Cash payouts are assumed settled automatically at finalization. No manual confirmation is needed.')}</p></section>`:''}
 ${Number(result.subscription_due)>0?`<div class="notice">${t('या फाईलमध्ये ॲप सदस्यत्व भरणा','Subscription payment included')}: ${money(result.subscription_due)}</div>`:''}
 ${result.exported_before?`<div class="notice warn">⚠ ${t('या टर्मची Excel आधी डाउनलोड केली होती. दुबार बँक पेमेंट होणार नाही याची खात्री करा.','A bank file has already been downloaded for this period. Avoid duplicate payments.')}</div>`:''}
 ${result.missing.length?`<div class="notice warn">${num(result.missing.length)} ${t('खाते अपूर्ण; संपूर्ण फाईल डाउनलोड करण्यापूर्वी दुरुस्त करा.','account issues; fix before a complete download.')}</div><div class="bank-preview-issues v479-bank-list">${issues}</div>`:''}
 <div class="moneyline"><span>${t('बँकेद्वारे पाठवायची रक्कम','Bank transfer total')}</span><b>${money(result.total)}</b></div>
 ${shown.length?`<div class="bank-view-tools"><button type="button" class="btn outline" id="bankColumns" aria-pressed="false">${t('सर्व स्तंभ','All columns')}</button></div><div id="bankExcelTable" data-columns="main">${bankPreviewTable(shown,today())}</div>`:''}
 <small>ICICI · PAB_VENDOR · 19 columns · ${t('NEFT / FT / RTGS पर्याय खात्यानुसार','NEFT / FT / RTGS as saved per farmer')}</small></div>`,
 `${result.can_export?btn('⬇ '+t('ICICI Excel डाउनलोड करा','Download ICICI Excel'),'downloadBankExcel','primary'):''}`);
 const columns=$('#bankColumns'),host=$('#bankExcelTable');
 if(columns&&host){
  const setColumns=all=>{host.dataset.columns=all?'all':'main';columns.setAttribute('aria-pressed',String(all));columns.textContent=all?t('मुख्य स्तंभ','Main columns'):t('सर्व स्तंभ','All columns');};
  setColumns(!window.matchMedia('(max-width: 720px)').matches);columns.onclick=()=>setColumns(host.dataset.columns!=='all');
 }
}
function goBankSettings(){closeModal();go('settings')}
async function downloadBankExcel(){
 const period=state.bankPeriod, preview=state.bankPreview,scope=ownerOfflineScope();
 if(!state.bankPreview?.can_export || period!==state.bankPreview.period_id)throw Error(t('फाईलसाठी बँक तपशील अपूर्ण आहेत','Bank details must be completed before export'));
 const fresh=await api('/api/v2/bank/billing/'+period+'/preview','GET',null,{fresh:true,persist:false});
 if(scope!==ownerOfflineScope()||period!==state.bankPeriod)return;
 if(!fresh.can_export||fresh.total!==preview.total||fresh.ready!==preview.ready||fresh.subscription_due!==preview.subscription_due)throw Error(t('बँक माहिती बदलली. पेमेंट Excel पुन्हा उघडा.','Bank details changed. Reopen Payment Excel to review.'));
 if((fresh.exported_before||preview.exported_before)&&!confirm(t('ही फाईल आधी डाउनलोड झाली आहे. दुबार पेमेंट टाळण्यासाठी आधीची फाईल तपासली?','This file was already downloaded. Have you checked prior bank payments to avoid duplicate payment?')))return;
 const paymentDate=value('bankPaymentDate')||dairyDay();
 if(!/^\d{4}-\d{2}-\d{2}$/.test(paymentDate))throw Error(t('पेमेंटची तारीख निवडा','Choose a valid payment date'));
 const subscription=state.bankPreview.subscription_due||'0.00';
 if(Number(subscription)>0&&!confirm(t('या बँक फाईलमध्ये ॲप सदस्यत्व भरणा समाविष्ट आहे: ','This bank file includes subscription payment: ')+money(subscription)))return;
 const res=await DairyAIReports.getReport(`/api/v2/bank/billing/${period}/export?payment_date=${encodeURIComponent(paymentDate)}&subscription_expected=${encodeURIComponent(subscription)}`,state.token,toast);
 if(!res.ok){let detail;try{detail=(await res.json()).detail}catch{detail=`HTTP ${res.status}`};throw Error(typeof detail==='string'?detail:JSON.stringify(detail))}
 const blob=await res.blob();const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;
 a.download=`ICICI_PAB_Payments_${preview.start}_${preview.end}_pay_${paymentDate}.xlsx`;
 document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),5000);
 preview.exported_before=true;if($('#dialog')?.open)closeModal();toast(t('Excel डाउनलोड झाले. बँकेत अपलोड करण्यापूर्वी सर्व माहिती पडताळा.','Excel downloaded. Verify every bank detail before upload.'));return true;
}

async function v502LegacyHandoff(download){
 const scope=ownerOfflineScope(),popup=window.open('','_blank');if(popup)try{popup.opener=null;}catch{}
 try{const completed=await download();if(completed===true&&scope===ownerOfflineScope()){if(popup)popup.location.href='https://nextcbi.icici.bank.in/';else toast(t('बँक उघडा लिंक वापरा','Use the Open bank link'));}else popup?.close();}
 catch(e){popup?.close();throw e;}
}

// V3.32 — owner-only employee payroll and annual Bakshis register.
// The employee bank file and salary slip are exports, never payment instructions.
function lastClosedPayrollMonth(){const d=dairyDay().split('-').map(Number);return d[1]===1?`${d[0]-1}-12`:`${d[0]}-${String(d[1]-1).padStart(2,'0')}`;}
const staffUI={workers:[],runs:[],run:null,salaryMonth:lastClosedPayrollMonth(),year:Math.max(2020,new Date().getFullYear()-1),
  rebateSearch:'',rebateRows:[],rebatePayout:termFor(today())};
async function peopleWorkersPage(){
 const scope=ownerOfflineScope();
 const [workersData,collectorData,centerData]=await Promise.all([api('/api/v2/payroll/workers'),api('/api/v3/owner/collectors'),api('/api/v3/centers')]);
 if(scope!==ownerOfflineScope()||state.page!=='peopleWorkers')return;
 staffUI.scope=scope;staffUI.workers=workersData.workers||[];staffUI.collectors=collectorData.collectors||[];
 state.centers=centerData.centers||[];
 const collectorById=new Map(staffUI.collectors.map(c=>[Number(c.user_id),c])),owner=state.session.role==='OWNER';
 const linked=new Set(staffUI.workers.map(w=>Number(w.collector_user_id)).filter(Boolean));
 const row=(w,c)=>{const search=[w.code,w.name,w.phone,c?.center_name].join(' ').toLowerCase();
 const action=w.id?`data-action="workerEdit" data-id="${w.id}"`:`data-action="workerLinkCollector" data-id="${c.user_id}"`;
 return `<button type="button" class="worker-directory-row" data-people-search="${clean(search)}" ${owner?action:'disabled'}><span class="worker-name"><b>${clean(w.name)}</b><small>${clean([c?.center_name,!w.active?t('बंद','Inactive'):''].filter(Boolean).join(' · '))}</small></span><span class="worker-pay">${w.id?money(w.monthly_salary):t('पगार जोडा','Add salary')}</span>${owner?'<span aria-hidden="true">›</span>':''}</button>`;};
 const collectors=staffUI.workers.filter(w=>w.collector_user_id).map(w=>row(w,collectorById.get(Number(w.collector_user_id)))).concat(staffUI.collectors.filter(c=>!linked.has(Number(c.user_id))).map(c=>row({name:c.name,phone:c.phone,active:true},c)));
 const workers=staffUI.workers.filter(w=>!w.collector_user_id).map(w=>row(w));
 $('#view').innerHTML=`<section class="panel worker-directory v469-staff-directory">
 <div class="worker-directory-tools"><input type="search" class="search" id="peopleWorkerSearch" placeholder="${t('नाव / फोन / केंद्र','Name / phone / centre')}" aria-label="${t('संकलक व कर्मचारी शोधा','Search staff')}"></div>
 ${[[t('संकलक','Collectors'),collectors,'peopleAddCollector'],[t('कर्मचारी','Employees'),workers,'workerAdd']].map(([label,rows,action])=>`<h3 class="v469-staff-heading v505-staff-heading">${label}${owner?btn('＋ '+t('जोडा','Add'),action,'outline small'):''}</h3><div class="worker-directory-list">${rows.join('')||empty(t('नोंद नाही','No records'))}</div>`).join('')}
 </section>`;
 $('#peopleWorkerSearch').oninput=e=>{const q=e.target.value.trim().toLowerCase();$$('[data-people-search]').forEach(row=>row.hidden=!row.dataset.peopleSearch.includes(q));};
}
async function ownerCollectorDirectory(){
 const data=await api('/api/v3/owner/collectors');
 const people=data.collectors||[];
 showModal(t('संकलक WhatsApp निमंत्रणे','Collector WhatsApp invitations'),
 `<p class="small-muted">${t('संकलक निवडा. त्याच्यासाठी वैयक्तिक, एकदाच वापरता येणारी लिंक तयार होईल. OTP लागत नाही.','Select a collector to prepare a private one-use link. No OTP is needed.')}</p>
 <div class="stack">${people.map(c=>`<div class="payroll-people-link"><div><b>${clean(c.name)}</b><small style="display:block">${clean(c.phone||'—')} · ${clean(c.center_name||'—')}</small></div>${btn(t('WhatsApp लिंक','WhatsApp link'),'ownerInviteCollector','primary small dai-whatsapp',`data-id="${c.user_id}"`)}</div>`).join('')||empty(t('आधी कर्मचारी पानावर दूध संकलक जोडा','Add a collector under Employees first'))}</div>`);
}
async function ownerInviteCollectorById(id){
 const userId=Number(id);if(!Number.isSafeInteger(userId)||userId<=0)throw Error('Invalid collector');
 const tab=window.DairyAIWhatsApp?.reserveShare();
 try{
 const result=await post(`/api/v3/owner/collectors/${userId}/invite`,{});
 if(!/^[6-9]\d{9}$/.test(String(result.phone||''))||!/^https:\/\//.test(result.url||''))
  throw Error(t('सार्वजनिक HTTPS लिंक किंवा संकलकाचा मोबाईल तपासा','Valid HTTPS link and collector phone required'));
 const message=result.message||`DairyAI संकलक खाते सक्रिय करा: ${result.url}`;
 const share=`https://wa.me/91${result.phone}?text=${encodeURIComponent(message)}`;
 showModal(t('संकलक निमंत्रण तयार','Collector invitation ready'),
 `<p class="notice">${t('लिंक तयार आहे. WhatsApp उघडा, प्राप्तकर्ता तपासा आणि Send दाबा.','Link ready. Open WhatsApp, verify the recipient, then press Send.')}</p>
 <a class="btn primary dai-whatsapp" href="${clean(share)}" target="_blank" rel="noopener noreferrer">${dairyNavIcon('messages')} ${t('WhatsApp वर पाठवा','Send via WhatsApp')}</a>
 <p class="small-muted">${clean(result.name)} · ${clean(result.phone)} · ${t('२४ तास वैध · एकदाच वापरता येईल','Valid 24 hours · one use only')}</p>`);
 if(!window.DairyAIWhatsApp?.launchShare(tab,share))window.DairyAIWhatsApp?.cancelShare(tab);
 }catch(error){window.DairyAIWhatsApp?.cancelShare(tab);throw error;}
}
async function ownerInviteCollector(el){if(el.closest('.worker-profile')?.dataset.dirty==='true'&&!confirm(t('जतन न केलेले बदल सोडून लिंक पाठवायची?','Discard unsaved changes and send link?')))return;return ownerInviteCollectorById(el.dataset.id)}
function peopleAddMenu(){showModal(t('काय नवीन जोडायचे?','What would you like to add?'),
 `<div class="people-create-list">${btn(t('शेतकरी जोडा','Add farmer'),'peopleAddFarmer','outline')}
 ${state.session.role==='OWNER'?btn(t('संकलक जोडा','Add collector'),'peopleAddCollector','outline')+btn(t('कर्मचारी जोडा','Add employee'),'peopleAddWorker','outline'):''}</div>`);}
function salaryMonthControls(){return `<div class="salary-month-controls">${btn('‹','salaryPrev','outline','aria-label="Previous month"')}<input id="salaryMonth" aria-label="Salary month" type="month" value="${clean(staffUI.salaryMonth)}">${btn('›','salaryNext','outline','aria-label="Next month"')}</div>`;}
function v495PayrollDiscard(){const grid=$('#salaryGrid');if(!grid)return true;const dirty=$$('#salaryGrid [data-salary-col]').some(e=>e.value!==e.defaultValue);return !dirty||confirm(t('जतन न केलेले पगार बदल सोडायचे?','Discard unsaved payroll adjustments?'));}
function bindSalaryMonth(){$('#salaryMonth').onchange=e=>{if(e.target.value&&!v495PayrollDiscard()){e.target.value=staffUI.salaryMonth;return;}if(e.target.value){staffUI.salaryMonth=e.target.value;void run(payrollPage);}};}
async function salaryMove(step){if(!v495PayrollDiscard())return;const [y,m]=staffUI.salaryMonth.split('-').map(Number),d=new Date(y,m-1+step,1);staffUI.salaryMonth=`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`;await payrollPage();}
async function payrollPage(){const r=await api('/api/v2/payroll/runs');staffUI.runs=r.runs||[];const [year,month]=staffUI.salaryMonth.split('-').map(Number);const existing=staffUI.runs.find(r=>Number(r.year)===year&&Number(r.month)===month);if(state.page!=='payroll')return;if(existing)return salaryOpen(existing.id);staffUI.run=null;$('#view').innerHTML=`<section class="panel finance-compact"><div class="sectionline"><h2>${t('कर्मचारी पगार','Employee payroll')}</h2>${salaryMonthControls()}${btn(t('पगार मसुदा तयार करा','Create salary draft'),'salaryCreate','primary')}</div>${empty(t('या महिन्याचे पगार पत्रक नाही','No payroll for this month'))}</section>`;bindSalaryMonth();decorateWorkspace('payments');}
function workerDialog(workerId=null, forceCollector=false, linkCollectorId=null){
 const linkedCollector=staffUI.collectors?.find(c=>Number(c.user_id)===Number(linkCollectorId));
 const w=staffUI.workers.find(w=>w.id===Number(workerId))||(linkedCollector?{name:linkedCollector.name,phone:linkedCollector.phone,collector_user_id:linkedCollector.user_id}:{});
 const collector=Boolean(forceCollector||w.collector_user_id||w.role==='MILK_COLLECTOR');
 const farmers=[['',t('स्वतंत्र कर्मचारी (शेतकरी नाही)','Not a registered farmer')],...state.customers.map(c=>[String(c.id),`${c.code} · ${c.name}`])];
 const bank=w.bank||{};
 showModal(w.id?`${clean(w.code)} · ${clean(w.name)}`:collector?t('नवीन संकलक','New collector'):t('नवीन कर्मचारी','New employee'),
 `<div class="farmer-profile worker-profile" data-farmer-profile="worker"><nav class="farmer-profile-tabs worker-profile-tabs" role="tablist"><button type="button" role="tab" aria-selected="true" data-profile-tab="0" aria-controls="workerSection0">${t('माहिती','Information')}</button><button type="button" role="tab" aria-selected="false" data-profile-tab="1" aria-controls="workerSection1">${t('बँक खाते','Bank account')}</button></nav>
 <section id="workerSection0" class="profile-section" role="tabpanel">
 ${w.collector_user_id?btn(dairyNavIcon('messages')+' '+t('WhatsApp लिंक पाठवा','Send WhatsApp link'),'ownerInviteCollector','primary profile-whatsapp dai-whatsapp',`data-id="${w.collector_user_id}"`):''}
 <div class="formgrid">
 <input type="hidden" id="workerKind" value="${collector?'COLLECTOR':'WORKER'}">
 ${input('workerName',t('पूर्ण नाव','Full name'),w.name||'','text','required autocomplete="off" data-marathi-suggestions="off"')}
 ${input('workerPhone',t('मोबाईल','Mobile'),w.phone||'','tel','data-marathi-phonetic="off"')}
 ${input('workerSalary',t('मासिक पगार ₹','Monthly salary ₹'),w.monthly_salary||'0','number','min="0" step="0.01" required')}
 <details class="worker-payroll-extra"><summary>${t('शेतकरी खाते लिंक (ऐच्छिक)','Link farmer account (optional)')}</summary>${select('workerFarmer',t('शेतकरी खाते लिंक (ऐच्छिक)','Link farmer account (optional)'),farmers,w.farmer_id||'')}</details>
 </div>
 <div id="workerCollectorOptions" class="worker-collector-options" ${collector?'':'hidden'}>
 <input type="hidden" id="workerCollector" value="${w.collector_user_id||''}">
 <label class="field"><span>${t('संकलन केंद्र','Collection centre')}</span><select id="workerCenter"><option value="">${t('केंद्र लोड होत आहे','Loading centres')}</option></select></label>
 <small id="workerCentreMoveNote" class="small-muted" hidden>${t('बदल नवीन नोंदींसाठी. जुन्या ऑफलाइन नोंदी आधी पाठवा.','New entries use the new centre. Sync old offline entries first.')}</small>
 <div id="workerCentreDraft" class="v469-centre-draft" hidden><div class="v469-centre-draft-head"><b>${t('नवीन केंद्र','New centre')}</b><button type="button" id="workerCentreCancel" class="btn outline small">${t('रद्द करा','Cancel')}</button></div>${input('workerNewCenterName',t('केंद्राचे नाव','Centre name'),'','text','maxlength="120" autocomplete="off"')}</div>
 </div>
 ${w.id?`<details class="profile-more"><summary>${t('इतर माहिती','Other details')}</summary><label class="worker-active"><input id="workerActive" type="checkbox" ${w.active?'checked':''}> ${t('सक्रिय कर्मचारी','Active employee')}</label></details>`:'<input id="workerActive" type="checkbox" checked hidden>'}
 </section><section id="workerSection1" class="profile-section" role="tabpanel" hidden>
 ${bank.configured?`<p>${t('सध्याचे खाते','Current account')}: <b>${clean(bank.masked_account)}</b></p>`:''}
 ${bankAccountFields('workerBank',bank)}
 </section></div>`,
 btn(t('कर्मचारी जतन करा','Save employee'),'workerSave','primary',`data-id="${w.id||''}"`));
 $('#dialog').classList.add('farmer-profile-dialog');
 const workerProfile=$('#dialog .worker-profile');workerProfile.addEventListener('input',()=>workerProfile.dataset.dirty='true');workerProfile.addEventListener('change',()=>workerProfile.dataset.dirty='true');
 $$('#dialog .worker-profile [data-profile-tab]').forEach(b=>b.onclick=()=>selectFarmerSection(Number(b.dataset.profileTab)));
 const bankFields=['Name','Bank','Branch','Ifsc','Type','PaymentMode'];
 staffUI.bankInitial=Object.fromEntries(bankFields.map(k=>[k,value('workerBank'+k)]));
 attachLegacyBankSuggestions('workerBank');
 const selectedId=w.collector_user_id||null,scope=ownerOfflineScope();
 (staffUI.scope===scope&&staffUI.collectors?Promise.resolve([{collectors:staffUI.collectors},{centers:state.centers}]):Promise.all([api('/api/v3/owner/collectors'),api('/api/v3/centers')])).then(([users,centres])=>{
   if(scope!==ownerOfflineScope()||!workerProfile.isConnected)return;
   const centreSelect=workerProfile.querySelector('#workerCenter');if(!centreSelect)return;
   const existing=(users.collectors||[]).find(c=>Number(c.user_id)===Number(selectedId));
   const options=centres.centers||[];state.centers=options;
   centreSelect.innerHTML='<option value="">'+t('केंद्र निवडा','Select centre')+'</option>'+options.map(c=>
     `<option value="${c.id}" ${Number(existing?.center_id)===Number(c.id)?'selected':''}>${clean(c.name)}</option>`).join('')+`<option value="new">${t('＋ नवीन केंद्र जोडा','＋ New centre')}</option>`;
   let committed=centreSelect.value;
   const draft=workerProfile.querySelector('#workerCentreDraft'),name=workerProfile.querySelector('#workerNewCenterName');
   const update=()=>{const isNew=centreSelect.value==='new';draft.hidden=!isNew;const note=workerProfile.querySelector('#workerCentreMoveNote');if(note)note.hidden=!existing?.center_id||!centreSelect.value||String(existing.center_id)===centreSelect.value;if(!isNew){committed=centreSelect.value;name.value='';}};
   centreSelect.onchange=update;
   workerProfile.querySelector('#workerCentreCancel').onclick=()=>{centreSelect.value=committed;update();};
   if(!options.length)centreSelect.value='new';update();
 }).catch(err=>{const el=workerProfile.querySelector('#workerCenter');if(workerProfile.isConnected&&scope===ownerOfflineScope()&&el)el.innerHTML='<option value="">'+clean(err.message)+'</option>'});
 $('#workerName')?.focus();
}
async function workerSave(el){
 const id=Number(el.dataset.id),isCollector=value('workerKind')==='COLLECTOR';
 const existing=staffUI.workers.find(w=>w.id===id);
 const payload={full_name:value('workerName').trim(),
 role:isCollector?'MILK_COLLECTOR':existing?.role&&existing.role!=='MILK_COLLECTOR'?existing.role:'WORKER',phone:value('workerPhone').trim()||null,
 farmer_id:Number(value('workerFarmer'))||null,
 collector_user_id:isCollector?(Number(value('workerCollector'))||null):null,
 monthly_salary:value('workerSalary'),active:check('workerActive')};
 const bankChanged=['Name','Bank','Branch','Ifsc','Type','PaymentMode'].some(k=>value('workerBank'+k)!==(staffUI.bankInitial?.[k]??''));
 if(value('workerBankNumber')||value('workerBankConfirm')||bankChanged)payload.bank_details=validateProfileBank('workerBank',true);
 if(payload.full_name.length<2)throw Error(t('पूर्ण नाव भरा','Enter full name'));
 if(isCollector){
   const choice=value('workerCenter'),center_id=Number(choice),new_center_name=choice==='new'?value('workerNewCenterName').trim():null;
   if(choice==='new'?(new_center_name.length<2):!center_id)throw Error(t('केंद्र निवडा किंवा नाव भरा','Select a centre or enter its name'));
   if(!payload.collector_user_id&&!/^[6-9]\d{9}$/.test(payload.phone||''))throw Error(t('नवीन संकलकाचा वैध मोबाईल आवश्यक','New collector needs a valid mobile number'));
   const endpoint=id?`/api/v2/payroll/collector-workers/${id}`:'/api/v2/payroll/collector-workers';
   const result=await api(endpoint,id?'PUT':'POST',{...payload,...(new_center_name?{new_center_name}:{center_id})});
 }else if(id){await put(`/api/v2/payroll/workers/${id}`,payload)}
 else await post('/api/v2/payroll/workers',payload);
 closeModal();toast(isCollector?t('संकलक जतन झाला','Collector saved'):t('कर्मचारी माहिती जतन झाली','Employee details saved'));
 await go(state.page==='peopleWorkers'?'peopleWorkers':'payroll');

}
function workerBankDialog(el){
 const worker=staffUI.workers.find(w=>w.id===Number(el.dataset.id));if(!worker)return;
 showModal(`${clean(worker.name)} · ${t('बँक तपशील','Bank details')}`,
 `${worker.bank.configured?`<p>${t('सध्याचे खाते','Current account')}: ${clean(worker.bank.masked_account)}</p>`:''}${bankAccountFields('wb',worker.bank)}`,
 btn(t('बँक खाते जतन','Save bank account'),'workerSaveBank','primary',`data-id="${worker.id}"`));
 attachLegacyBankSuggestions('wb');
}
async function workerSaveBank(el){
 const data=validateProfileBank('wb',true);
 await put(`/api/v2/payroll/workers/${el.dataset.id}/bank`,data);
 closeModal();toast(t('बँक तपशील सुरक्षितपणे जतन झाले','Bank details saved'));await go(state.page==='peopleWorkers'?'peopleWorkers':'payroll',{payrollSubview:state.payrollSubview});
}
async function salaryCreate(){
 const [year,month]=(value('salaryMonth')||'').split('-').map(Number);
 if(!year||!month)throw Error('पगार महिना निवडा');
 staffUI.salaryMonth=`${year}-${String(month).padStart(2,'0')}`;
 const existing=staffUI.runs.find(r=>Number(r.year)===year&&Number(r.month)===month);
 if(existing)return salaryOpen(existing.id);
 const created=await post('/api/v2/payroll/runs',{year,month});await salaryOpen(created.id);
}
async function salaryOpen(runId){
 const run=await api(`/api/v2/payroll/runs/${runId}`);if(state.page!=='payroll')return;staffUI.run=run;staffUI.bankPaint=null;staffUI.salaryMonth=`${run.year}-${String(run.month).padStart(2,'0')}`;
 const end=new Date(run.year,run.month,0).getDate(),periodEnd=run.period_end||`${run.year}-${String(run.month).padStart(2,'0')}-${String(end).padStart(2,'0')}`;
 const eligible=run.can_finalize===true,finalized=run.status==='FINALIZED',sub=state.payrollSubview||'main';const firstPayDate=run.earliest_payment_date||periodEnd;
 const suggestedPayDate=(run.server_today&&run.server_today>firstPayDate)?run.server_today:firstPayDate;staffUI.paymentDate=suggestedPayDate;
 $('#view').innerHTML=`<section class="panel finance-compact"><div class="sectionline"><h2>${t('कर्मचारी पगार','Employee payroll')}</h2>${salaryMonthControls()}<b>${run.status==='FINALIZED'?t('अंतिम','Finalized'):t('मसुदा','Draft')} · ${money(run.total)}</b>${sub==='main'?v495PaymentCards(finalized,true):sub==='bank'?'<button class="btn outline" data-action="v495SalaryView" data-kind="main">‹ '+t('पगार','Payroll')+'</button><h2>'+v495ViewTitle(sub,true)+'</h2>':'<button class="btn outline" data-action="v495SalaryView" data-kind="'+('main')+'">‹ '+t('पगार','Payroll')+'</button><h2>'+v495ViewTitle(sub,true)+'</h2>'}</div></section>
 ${sub==='main'?'':sub!=='edit'?'<section class="panel" id="v495SalaryDocument"></section>':`<section class="panel">${finalized&&state.session.role==='OWNER'?btn(t('बँक Excel','Bank Excel'),'v495SalaryView','primary','data-kind="bank"'):''}<div id="v498SalaryTotals" class="settlement-totals"></div><div id="v498SalaryWarning" class="v498-difference-notice"></div><div class="actions"><input id="v498SalarySearch" type="search" aria-label="${t('कर्मचारी शोधा','Search employees')}" placeholder="${t('रोल / नाव शोधा','Search roll / name')}"><button type="button" class="btn outline" id="v496SalaryColumns" aria-pressed="false">${t("सर्व स्तंभ","All columns")}</button></div><div class="scrolltable payroll-scroll"><table class="payroll-grid" id="salaryGrid" data-columns="main"><thead><tr><th>कर्मचारी</th><th>एकूण जमा</th><th data-extra>मूळ पगार</th><th data-extra>भत्ता</th><th>कपात</th><th>निव्वळ देय ₹</th><th data-extra>बँक भरणा</th><th>क्रिया</th></tr></thead><tbody>
 ${run.lines.map(r=>`<tr data-salary-row="${r.id}"><td><b>${clean(r.employee_code)}</b><small> · ${clean(r.name)}</small><button type="button" class="v498-warning-link" data-v498-salary-diff hidden></button></td><td class="numeric" data-salary-gross>${money(Number(r.base)+Number(r.allowance))}</td><td data-extra class="numeric">${money(r.base)}</td>
 <td data-extra><input aria-label="Allowances ${clean(r.name)}" type="number" step="0.01" min="0" data-salary-col="allowance" value="${clean(r.allowance)}" ${run.status==='FINALIZED'?'readonly':''}></td>
 <td><input aria-label="Deductions ${clean(r.name)}" type="number" step="0.01" min="0" data-salary-col="deduction" value="${clean(r.deduction)}" ${run.status==='FINALIZED'?'readonly':''}></td>
 <td class="numeric" data-salary-net="${r.id}">${money(r.net)}</td>
 <td data-extra>${Number(r.net)<=0?money(0):r.bank.configured?money(r.net):'<span class="invalid">माहिती बाकी</span>'}</td>
 <td>${run.status==='DRAFT'?btn('जतन','salarySaveLine','outline small',`data-id="${r.id}"`):btn('पगार पावती','salarySlip','outline small',`data-id="${r.id}"`)}</td></tr>`).join('')}</tbody></table></div>
 </section>
 ${run.status==='DRAFT'?`<section class="panel"><div class="formgrid">${input('salaryPaymentDate',t('बँक देय तारीख (पगार महिना नाही)','Bank payment date (not the salary month)'),suggestedPayDate,'date',`min="${clean(firstPayDate)}"`)}</div>
 <p class="notice ${eligible?'ok':'warn'}" role="status">${eligible
 ?t(`✓ ${run.year}-${String(run.month).padStart(2,'0')} चा पगार महिना पूर्ण आहे. बँक माहिती तपासून अंतिम करा.`,`✓ Salary month ${run.year}-${String(run.month).padStart(2,'0')} has ended. Verify bank details before finalizing.`)
 :t(`हा पगार मसुदा ${run.year}-${String(run.month).padStart(2,'0')} चा आहे; ${periodEnd} संपेपर्यंत अंतिम करता येणार नाही. देय तारीख बदलून महिना बदलत नाही. मागील महिन्याचे पत्रक उघडा.`,`This run is for ${run.year}-${String(run.month).padStart(2,'0')} (ends ${periodEnd}). Changing payment date will not change its month. Open the previous completed month's run.`)}</p>
 ${btn(t('पावत्या तपासा','Review payslips'),'v495SalaryView','primary','data-kind="pdf"')}
 </section>`:
 ''}`}`;
 bindSalaryMonth();
 if(sub==='main'){decorateWorkspace('payments');return;}
 if(sub!=='edit'){
  await v495PayrollDocument(sub,run);
  // Keep the bank preview separate from PDF.
  if(sub==='bank'&&!finalized){
   const host=$('#v495SalaryDocument');if(!host||staffUI.run!==run)return;host.insertAdjacentHTML('beforeend','<div class="v499-payroll-actions">'+btn(t('पगार नोंदी बदला','Edit salary entries'),'v495SalaryView','outline','data-kind="edit"')+input('salaryPaymentDate',t('बँक देय तारीख','Bank payment date'),suggestedPayDate,'date','min="'+clean(firstPayDate)+'"')+btn(t('सर्व पगार अंतिम करा','Finalize payroll'),'salaryFinalize','primary',eligible?'':'disabled')+'</div>');if(sub==='bank')$('#salaryPaymentDate').onchange=()=>staffUI.bankPaint?.();
  }
  return;
 }
 $('#v496SalaryColumns').onclick=()=>{const grid=$('#salaryGrid'),all=grid.dataset.columns!=='all';grid.dataset.columns=all?'all':'main';$('#v496SalaryColumns').setAttribute('aria-pressed',String(all));};
 let onlyWarnings=false;
 const payrollRows=$$('#salaryGrid [data-salary-row]'),lookup=new Map(run.lines.map(r=>[r.id,r])),salaryWarnings=new Map();
 const current=tr=>{const line=lookup.get(Number(tr.dataset.salaryRow)),allowance=Number(tr.querySelector('[data-salary-col="allowance"]').value||0),deductions=Number(tr.querySelector('[data-salary-col="deduction"]').value||0),gross=Number(line.base)+allowance;return {net:gross-deductions,gross,deductions};};
 const updateSalaryReview=()=>{
   salaryWarnings.clear();let gross=0,deductions=0,net=0,compared=0;
   for(const tr of payrollRows){const line=lookup.get(Number(tr.dataset.salaryRow)),v=current(tr),prior=run.comparison?.rows?.[String(line.worker_id)],diff=v498AccountingDiff(v,prior),warning=!!diff?.warning;
    gross+=v.gross;deductions+=v.deductions;net+=v.net;
    if(diff)compared++;if(warning)salaryWarnings.set(line.id,diff);
    tr.classList.toggle('v496-vague-row',warning);const b=tr.querySelector('[data-v498-salary-diff]');b.hidden=!warning;b.textContent=warning?'⚠ '+v498SignedMoney(diff.delta)+' ›':'';
   }
   if(!salaryWarnings.size)onlyWarnings=false;
   const host=$('#v498SalaryWarning');host.classList.toggle('has-warnings',salaryWarnings.size>0);host.innerHTML=v498DifferenceNotice(salaryWarnings.size,compared>0,onlyWarnings,'v498FilterSalary');
   host.querySelector('button')?.addEventListener('click',()=>{onlyWarnings=!onlyWarnings;updateSalaryReview();});
   const q=v496SearchText($('#v498SalarySearch').value);
   for(const tr of payrollRows){const line=lookup.get(Number(tr.dataset.salaryRow));tr.hidden=(onlyWarnings&&!salaryWarnings.has(line.id)&&!tr.contains(document.activeElement))||!v496SearchText(line.employee_code+' '+line.name).includes(q);}
   $('#v498SalaryTotals').innerHTML=stat(t('एकूण जमा','Total credits'),money(gross),'','')+stat(t('एकूण कपात','Total deductions'),money(deductions),'','')+stat(t('निव्वळ देय','Net payable'),money(net),'','');
 };
 $('#v498SalarySearch').oninput=updateSalaryReview;
 $('#salaryGrid').addEventListener('focusout',()=>setTimeout(()=>{if(state.page==='payroll'&&$('#v498SalaryWarning')&&$('#salaryGrid')?.contains(payrollRows[0]))updateSalaryReview();},0));
 for(const tr of payrollRows){tr.querySelector('[data-v498-salary-diff]').onclick=()=>{const line=lookup.get(Number(tr.dataset.salaryRow)),diff=salaryWarnings.get(line.id);if(diff)showModal(clean(line.name),v498DifferenceMarkup(diff,run.comparison,staffUI.salaryMonth),btn(t('समजले','Understood'),'close','primary'));};}
 $$('#salaryGrid [data-salary-col]').forEach(el=>el.oninput=()=>{
   const tr=el.closest('[data-salary-row]'),line=lookup.get(Number(tr.dataset.salaryRow)),v=current(tr);
   tr.querySelector('[data-salary-gross]').textContent=money(v.gross);
   tr.querySelector(`[data-salary-net="${line.id}"]`).textContent=money(v.net);
   updateSalaryReview();
 });
 updateSalaryReview();
 $('#salaryGrid').onkeydown=e=>{
   const target=e.target.closest('[data-salary-col]');if(!target)return;
   const fields=[...$('#salaryGrid').querySelectorAll('[data-salary-col]')].filter(el=>el.offsetParent!==null);let idx=fields.indexOf(target);
   if(e.key==='Enter'){e.preventDefault();fields[idx+1]?.focus();fields[idx+1]?.select()}
   if(e.key==='ArrowRight'&&e.ctrlKey){e.preventDefault();fields[idx+1]?.focus()}
   if(e.key==='ArrowLeft'&&e.ctrlKey){e.preventDefault();fields[idx-1]?.focus()}
   if(e.key.toLowerCase()==='s'&&e.ctrlKey){e.preventDefault();target.closest('tr').querySelector('[data-action="salarySaveLine"]')?.click()}
 };
 decorateWorkspace('payments');
}
// Salary detail is opened directly without a route change; retain the workspace tabs.
async function salarySaveLine(el){
 const id=Number(el.dataset.id),run=staffUI.run,line=run.lines.find(x=>x.id===id),tr=$(`[data-salary-row="${id}"]`);
 if(!line||!tr)return;const allowance=tr.querySelector('[data-salary-col="allowance"]').value,
 deduction=tr.querySelector('[data-salary-col="deduction"]').value;
 await put(`/api/v2/payroll/runs/${run.id}/lines/${id}`,{expected_version:line.version,allowance,deduction,reason:'Owner confirmed monthly payroll adjustment'});
 toast('पगार नोंद जतन झाली');await salaryOpen(run.id);
}
async function salaryFinalize(){
 const run=staffUI.run;if(!run)return;
 if($$('#salaryGrid [data-salary-col]').some(e=>e.value!==e.defaultValue))throw Error(t('पगार बदल आधी जतन करा','Save payroll adjustments first'));
 if(!run.can_finalize)throw Error(t('हा पगार महिना अजून पूर्ण झालेला नाही. देय तारीख बदलल्याने पगार महिना बदलत नाही.','Salary month is not yet complete. Changing payment date does not change the salary month.'));
 if(!confirm('महिन्याचा पगार लॉक करायचा? बँक माहिती तपासली आहे का?'))return;
 await post(`/api/v2/payroll/runs/${run.id}/finalize`,{payment_date:value('salaryPaymentDate')});
 toast('पगार अंतिम झाला');state.payrollSubview=state.payrollSubview==='bank'?'bank':'main';await salaryOpen(run.id);
}
async function salaryFile(path,name,htmlSlip=false){
 const popup=htmlSlip?window.open('about:blank','_blank'):null;
 try{
  const r=await DairyAIReports.getReport(path,state.token,toast);
  if(!r.ok){let data=await r.json().catch(()=>({}));throw Error(data.detail||`HTTP ${r.status}`)}
  const blob=await r.blob(),url=URL.createObjectURL(blob);
  if(htmlSlip){if(popup){popup.opener=null;popup.location.href=url}else{const a=document.createElement('a');a.href=url;a.download=name;a.click()}}
  else{const a=document.createElement('a');a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove()}
  setTimeout(()=>URL.revokeObjectURL(url),60000);
 }catch(e){popup?.close();throw e}
}
async function salaryExcel(){const r=staffUI.run,scope=ownerOfflineScope();if(!r||r.status!=='FINALIZED')throw Error('Finalize payroll first');const tracking=await api('/api/v2/payouts/SALARY/'+r.id+'/review','GET',null,{fresh:true,persist:false}).catch(()=>({managed:true}));if(scope!==ownerOfflineScope()||staffUI.run?.id!==r.id)return;if(tracking.managed)return go('payroll',{payrollSubview:'bank'});const fresh=await api('/api/v2/payroll/runs/'+r.id,'GET',null,{fresh:true,persist:false});if(scope!==ownerOfflineScope()||staffUI.run?.id!==r.id)return;if(fresh.exported_before&&!confirm(t('पगार Excel आधी डाउनलोड झाली आहे. दुबार पेमेंट टाळा. तरी डाउनलोड करायची?','Payroll was already exported. Avoid duplicate payments. Download again?')))return;await salaryFile(`/api/v2/payroll/runs/${r.id}/bank.xlsx`,`DairyAI_Salaries_${r.year}_${String(r.month).padStart(2,'0')}.xlsx`);r.exported_before=true;return true;}
function salarySlip(el){return salaryFile(`/api/v2/payroll/runs/${staffUI.run.id}/slips/${el.dataset.id}`,
 `Salary_Slip_${el.dataset.id}.html`,true)}

// Keep the displayed active rule independent of the earliest permitted new date.
function renderBakshisPolicyForm(policy){
 const ruleDate=day=>clean(day.split('-').reverse().join('/'));
 const rateLabel=value=>'₹'+Number(value).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:4})+'/'+t('लि.','L');
 const basisLabel=basis=>basis==='GROSS'?t('जुने पूर्ण दरपत्रक','Full rate chart'):t('मूळ दूध दर','Base rate chart');
 const active=policy.active_rule,openTerm=policy.open_term;
 let previous=active;
 const scheduled=(policy.scheduled_rules||[]).filter(rule=>{
   const changed=!previous||Number(previous.per_litre)!==Number(rule.per_litre)||previous.chart_basis!==rule.chart_basis;
   previous=rule;return changed;
 });
 const eligible=!!openTerm?.available;
 const status=(title,rule,cls)=>`<div class="v485-bakshis-status ${cls}"><div><small>${title}</small><strong>${rule?rateLabel(rule.per_litre):t('लागू नाही','Not active')}</strong>${rule?`<small>${basisLabel(rule.chart_basis)}</small>`:''}</div>${rule?`<div><small>${cls==='current'?t('सध्या लागू असलेली तारीख','Effective from'):t('नियोजित तारीख','Scheduled date')}</small><b>${ruleDate(rule.effective_from)}</b></div>`:''}</div>`;
 // Suggest the next planned change in this term, not an unrelated later term.
 const editorRule=scheduled.find(r=>openTerm?.available&&r.effective_from<=openTerm.end)||active||scheduled[0]||policy;
 const minDate=policy.next_allowed_from||dairyDay();
 const defaultDate=[editorRule.effective_from,minDate].sort().pop();
 return `<h3 class="v485-bakshis-title">${t('बक्षीस दर','Bakshis rate')}</h3>
  ${status(t('सध्या लागू असलेला दर','Currently effective rate'),active,'current')}
  ${scheduled.map(r=>status(t('नियोजित दर','Scheduled rate'),r,'scheduled')).join('')}
  <div class="formgrid v485-bakshis-edit">
   ${input('v472BonusRate',t('अतिरिक्त दर ₹/लि. (० = बंद)','Premium ₹/L (0 = off)'),editorRule.per_litre,'number','min="0" max="100" step="0.0001" autocomplete="off"')}
   ${select('v472BonusBasis',t('दरपत्रक','Rate chart'),[['BASE',t('मूळ दूध दर','Base rate chart')],['GROSS',t('जुने पूर्ण दरपत्रक','Full rate chart')]],editorRule.chart_basis)}
  </div>
  <fieldset class="v485-bakshis-from">
   <legend>${t('दर कधीपासून लागू करायचा?','Apply rate from')}</legend>
   ${eligible?`<label><input type="radio" name="v485BakshisStart" value="TERM" checked><span><b>${t('चालू टर्मच्या सुरुवातीपासून','Start of current open term')}</b><small>${ruleDate(openTerm.start)} – ${ruleDate(openTerm.end)}</small></span></label>`:''}
   <label><input type="radio" name="v485BakshisStart" value="FUTURE" ${eligible?'':'checked'}><span><b>${t('नवीन तारखेपासून','From a new date')}</b></span></label>
  </fieldset>
  <div id="v485BonusNewDate" ${eligible?'hidden':''}>${input('v472BonusFrom',t('नवीन दर लागू तारीख','New rate effective date'),defaultDate,'date',`min="${clean(minDate)}"`)}</div>
  <button class="btn primary v485-bakshis-submit" type="button" id="v472BonusSave">${eligible?t('दर तपासा','Preview rates'):t('नियम जतन करा','Save rule')}</button>`;
}
async function previewDirectBakshis(payload,scope){
 const path='/api/v2/bakshis-policy/apply-open-term';
 const r=await post(path,payload);
 if(scope!==ownerOfflineScope()||state.page!=='rebates')return;
 showModal(t('चालू टर्म दर तपासणी','Review current-term rates'),'<div id="v485BonusPreview" class="stack"></div>');
 const rows=$('#v485BonusPreview');
 v479Line(rows,r.start+' – '+r.term_end,t('या टर्मपासून लागू होणारा दर','Effective from this term')+' · ₹'+r.rate+'/'+t('लि.','L'));
 v479Line(rows,r.rows+' '+t('दूध नोंदी','milk entries'),t('शेतकरी दूध रकमेतील एकूण फरक','Total change in payable milk amount'),document.createTextNode(money(r.increase)));
 const note=document.createElement('p');note.className='small-muted';
 note.textContent=t('आज किंवा उद्यापासून लागू होणारे जतन केलेले शेतकरी पर्याय या टर्मला लागू होतील. अंतिम बिल बदलणार नाही.','Saved farmer options effective today or tomorrow will apply to this term. Finalized bills are unchanged.');
 rows.append(note);
 if(r.scheduled_dates_changed?.length){
  const scheduled=document.createElement('p');scheduled.className='small-muted';
  scheduled.textContent=t('या टर्ममधील नियोजित दरही बदलतील: ','Scheduled rates within this term will also change: ')+r.scheduled_dates_changed.join(', ');
  rows.append(scheduled);
 }
 for(const f of r.farmers)v479Line(rows,f.code+' · '+f.name,f.count+' '+t('नोंदी','entries')+' · '+t('दिवाळी बक्षीस राखीव फरक','Diwali reserve change')+' '+money(f.held_increase),document.createTextNode(money(f.increase)));
 const apply=v479Button(t('जतन करा व दर लागू करा','Save and apply rates'),async()=>{
  if(scope!==ownerOfflineScope()||state.page!=='rebates')throw Error(t('पुन्हा दर तपासा','Preview rates again'));
  if(!confirm(t('चालू टर्मच्या सुरुवातीपासून हे दर लागू करायचे? बदललेल्या पूर्वीच्या नोंदींसाठी दुरुस्ती संदेश जाईल.','Apply from the start of this open term? Changed previously sent milk entries will receive correction messages.')))return;
  await post(path,{...payload,expected_digest:r.digest});closeModal();toast(t('दर लागू झाले','Rates applied'));await go('rebates');
 },true);
 apply.id='v485BonusApply';rows.append(apply);
}

async function rebatesPage(){
 await settlementCreditsPage('REBATE');
 if(state.page!=='rebates'||state.session?.role!=='OWNER')return;
 const start=state.start,end=state.end,scope=ownerOfflineScope();
 const [policy,reserve]=await Promise.all([api('/api/v2/bakshis-policy').catch(()=>null),api('/api/v2/settlement-credits/BAKSHIS?'+qs({start,end})).catch(()=>null)]);
 if(!policy||state.page!=='rebates'||scope!==ownerOfflineScope()||start!==state.start||end!==state.end)return;
 const host=document.createElement('section');host.className='panel v472-bakshis-panel';
 host.innerHTML=`<div class="moneyline"><b>${t('बक्षीस दर','Bonus rate')}</b><span>${money(policy.per_litre)} / ${t('लि.','L')}</span></div><small>${t('दर बदलण्यासाठी प्रशासकाशी संपर्क करा.','Contact administrator to change the rule.')}</small>
 <button class="btn outline" id="v472BonusRelease" ${reserve&&!reserve.rows.length?'hidden':''}>${t('जुने जमा बक्षीस · पूर्ण रक्कम','Previous withheld bonus · full balance')} →</button><div id="v472BonusRegister"></div>
 <details id="v493CustomReserve" hidden><summary>${t('इतर नियम · बाकी / वाटप','Other rules · balances / payout')}</summary><div></div></details>`;
 $('#view').prepend(host);
 void api('/api/v2/rules').then(d=>{const details=host.querySelector('#v493CustomReserve');if(!details?.isConnected||!(d.rules||[]).some(r=>r.status==='ACTIVE'&&['RATE','RESERVE','RECOVERY'].includes(r.definition.kind)))return;details.hidden=false;details.addEventListener('toggle',()=>{if(details.open&&!details.dataset.loaded){details.dataset.loaded='true';void window.DairyAIRules.mount(details.lastElementChild,{api,initialTab:'accounts'});}});}).catch(()=>{});
 $('#v472BonusRelease').onclick=()=>run(async()=>{
   const start=state.start,end=state.end;
   const data=await api('/api/v2/settlement-credits/BAKSHIS?'+qs({start,end}));
   const box=$('#v472BonusRegister');if(!box)return;
   box.innerHTML=`<p><b>${clean(start)} – ${clean(end)}</b></p><div class="v472-release-rows">${data.rows.map(f=>`<label data-bonus-id="${Number(f.id)}"><input type="checkbox" ${Number(f.value)>0?'checked':''} ${Number(f.available)<=0?'disabled':''}><span>${clean(f.code)} · ${clean(f.name)}</span><b>${money(f.available)}</b></label>`).join('')||empty(t('जमा बक्षीस नाही','No accumulated bonus'))}</div><button class="btn primary" id="v472ReleaseSave">${t('निवडलेले बक्षीस बिलात जमा करा','Credit selected bonus to bill')}</button>`;
   $('#v472ReleaseSave').onclick=()=>run(async()=>{if(!confirm(t('निवडलेले बक्षीस या बिलात जमा करायचे?','Credit selected bonus to this bill?')))return;const ids=new Set([...box.querySelectorAll('[data-bonus-id]')].filter(el=>el.querySelector('input').checked).map(el=>Number(el.dataset.bonusId)));await post('/api/v2/settlement-credits/BAKSHIS',{start,end,rows:data.rows.filter(f=>ids.has(f.id)).map(f=>({farmer_id:f.id,value:f.available})),full_balance:true});await go('billing')});
 });
}

function rebatePayload(f){
 const year=staffUI.year,tr=$(`[data-rebate-row="${f.id}"]`);
 const per_litre=tr?.querySelector('[data-rebate-rate]')?.value;
 if(!per_litre||Number(per_litre)<=0||Number(per_litre)>100)throw Error('योग्य बक्षीस ₹/लिटर भरा');
 return {farmer_id:f.id,kind:'YEAR_END',description:`वार्षिक बक्षीस ${year}`,
  period_start:`${year}-01-01`,period_end:`${year}-12-31`,
  payout_start:value('rebatePayoutStart'),payout_end:value('rebatePayoutEnd'),per_litre};
}
async function rebateSaveDraft(el){
 const f=staffUI.rebateRows.find(f=>f.id===Number(el.dataset.id));if(!f)return;
 const body=rebatePayload(f);
 const preview=await post('/api/v2/bonus/preview',body);
 if(!preview.eligible_rows)throw Error('या वर्षात नवीन मंजूर दूध नाही');
 if(f.award?.status==='DRAFT')await put(`/api/v2/bonus/draft/${f.award.id}`,body);
 else await post('/api/v2/bonus/draft',body);
 toast(`${f.name} · ${milkDecimal(preview.eligible_litres)} L · ${money(preview.amount)} मसुदा जतन`);await rebatesPage();
}
async function rebateDispatch(el){
 const f=staffUI.rebateRows.find(f=>f.id===Number(el.dataset.id));if(!f||f.award?.status!=='DRAFT')return;
 if(!confirm(`${f.name}: बक्षीस मंजूर करायचे? यानंतर बदल करता येणार नाही; शेतकऱ्याला सूचना मिळेल.`))return;
 const result=await post(`/api/v2/bonus/${f.award.id}/approve`,{});
 toast(`${f.name}: ${money(result.amount)} मंजूर · सूचना दिली`);await rebatesPage();
}

// Keep tabs visible after ordinary refreshes, direct payroll saves and rebate edits.
const originalBillingPage=billingPage,originalPayrollPage=payrollPage,originalRebatesPage=rebatesPage;
const originalCustomersPage=customersPage,originalCentersPage=centersPage;
billingPage=async function(...args){await originalBillingPage(...args);if(state.page==='billing'&&(state.billingSubview||'main')==='main')decorateWorkspace('payments');};
payrollPage=async function(...args){await originalPayrollPage(...args);if(state.page==='payroll'&&(state.payrollSubview||'main')==='main')decorateWorkspace('payments');};
rebatesPage=async function(...args){await originalRebatesPage(...args);decorateWorkspace('payments');};
customersPage=async function(...args){await originalCustomersPage(...args);decorateWorkspace('people');};
centersPage=async function(...args){await originalCentersPage(...args);if(state.page==='centers')decorateWorkspace('people');};
const originalPeopleWorkersPage=peopleWorkersPage;
peopleWorkersPage=async function(...args){await originalPeopleWorkersPage(...args);if(state.page==='peopleWorkers')decorateWorkspace('people');};

// Daily workspace: no term report or farmer table on the homepage.
async function roleDailyHomePage(){
 const day=dairyDay(),scope=ownerOfflineScope();
 const view=$('#view');
 view.innerHTML=`<section class="daily-owner"><div class="daily-date">${clean(new Intl.DateTimeFormat(state.lang==='mr'?'mr-IN-u-nu-latn':'en-IN',{dateStyle:'long',timeZone:'Asia/Kolkata'}).format(new Date()))}</div>
 <section class="panel daily-totals">${[['total','आजचे एकूण दूध','Today'],['morning','सकाळचे दूध','Morning'],['evening','संध्याकाळचे दूध','Evening']].map(([k,m,e])=>`<div><span>${t(m,e)}</span><strong id="daily-${k}">—</strong></div>`).join('')}</section>
 <h2>${t('दैनंदिन कामकाज','Daily operations')}</h2><div class="daily-actions"><button data-page="milk"><b>${t('दूध नोंदी','Milk entries')}</b><small>${t('सकाळ / संध्याकाळ','Morning / evening')}</small><span aria-hidden="true">›</span></button><button data-page="feed"><b>${t('पशुखाद्य','Cattle feed')}</b><small>${t('विक्री व साठा','Sales and stock')}</small><span aria-hidden="true">›</span></button></div>
 <p id="daily-note" class="small-muted" role="status"></p><section id="daily-review" class="panel" hidden></section></section>`;
 const path=`/api/v3/owner/workflow/daily-summary?collection_date=${day}`;
 const paint=(d,cached)=>{if(state.page!=='home'||scope!==ownerOfflineScope()||!$('#daily-total'))return;
 for(const k of ['total','morning','evening'])$('#daily-'+k).textContent=num(d[k])+' लि.';
 $('#daily-note').textContent=cached?'फोनमध्ये जतन केलेली माहिती · अद्ययावत असण्याची खात्री नाही':'';
 const review=$('#daily-review');review.hidden=!d.check;review.innerHTML=d.check?`<button class="btn outline" data-action="openCheck">${t('तपासणीसाठी नोंदी','Review records')} · ${num(d.check)} ›</button>`:'';};
 const saved=await window.DairyAIOwnerOffline?.get(scope,path).catch(()=>undefined);if(saved)paint(saved,true);
 if(navigator.onLine===false){if(!saved&&$('#daily-note'))$('#daily-note').textContent='आजची माहिती फोनमध्ये उपलब्ध नाही.';return;}
 try{const d=await api(path);paint(d,!!d.__offlineCached);}catch(e){if(!saved&&state.page==='home'&&$('#daily-note'))$('#daily-note').textContent='आजची माहिती मिळाली नाही. दूध नोंदी किंवा पशुखाद्य उघडा.';}
};

document.addEventListener('click',v510DateClick);
const handlers={
 ownerPageBack,
 v498ReviewDifference:el=>{closeModal();return v496EditRecords(el);},
  installOwnerApp:()=>window.DairyAIInstall?.show(),
  checkAppUpdate:()=>window.DairyAIUpdate?.check(true),
  ownerRecoveryBackup:()=>ownerRecoveryBackup(),
  openOwnerPending:()=>openOwnerPending(),
  toggleMoreNav:()=>{state.moreNavOpen=!state.moreNavOpen;buildNav()},
  peopleGoWorkers:()=>go('peopleWorkers'),
  peopleAddMenu,peopleAddFarmer:()=>{closeModal();go('customers').then(()=>customerDialog())},
  peopleAddWorker:()=>{closeModal();go('peopleWorkers').then(()=>workerDialog())},
  peopleAddCollector:()=>{if($('#dialog').open)closeModal();go('peopleWorkers').then(()=>workerDialog(null,true))},
  peopleAddCenter:()=>{closeModal();ownerNewCenter()},
  workerAdd:()=>workerDialog(),workerEdit:el=>workerDialog(el.dataset.id),workerLinkCollector:el=>workerDialog(null,true,el.dataset.id),
  workerSave,workerBank:workerBankDialog,workerSaveBank,ownerRetryFarmerInvite,
  ownerCollectorDirectory,ownerInviteCollector,
  salaryPrev:()=>salaryMove(-1),salaryNext:()=>salaryMove(1),salaryCreate,salaryOpen:el=>salaryOpen(Number(el.dataset.id)),salaryBack:()=>go('payroll'),
  salarySaveLine,salaryFinalize,salaryExcel,salarySlip,
  rebateReload:()=>{staffUI.year=Number(value('rebateYear'));staffUI.rebatePayout={start:value('rebatePayoutStart'),end:value('rebatePayoutEnd')};return rebatesPage()},
  rebateSaveDraft,rebateDispatch,
  openOwnerSheet:()=>go('check'),
  quickNext:quickNextFarmer,
  quickExisting:()=>{const f=quickFarmer();if(!f)return;state.termOpenEntry={farmer:String(f.id),day:state.entryDay,shift:state.entryShift,center:String(f.center_id)};const range=termFor(state.entryDay);state.ledgerStart=range.start;state.ledgerEnd=range.end;state.workflowStage='TERM';return go('check')},
  openTermLedger:()=>{if(!ledgerConfirmDiscard())return;termUI.landing=true;termUI.landingPage=0;state.workflowStage='TERM';return go('check')},
  openFarmerSheet:()=>{storageWrite(sessionStorage,'dairyai-v3-token',state.token);location.href='/ecosystem/farmers.html'},
  openOnboarding:()=>{location.href='/platform-admin/'},
  ownerNewCenter,ownerSaveCenter,ownerCollectorDialog,ownerSaveCollector,ownerCentreDetail,ownerCentreFarmers,ownerCentreCollectors,ownerCentreBack,ownerCentreEdit,ownerCentreUpdate,
  openCollectorApp:()=>{location.href='/collector/'},
  openFarmerApp:()=>{location.href='/farmer/'},
 editFarmerProfile,saveFarmerProfile,
 scanGo:()=>{state.scanType='milk';state.scan=null;return go('milk',{entry:true})},milkGo:()=>go('milk',{entry:true}),milkRegisterBack:()=>{if($('#quickMilkForm')?.dataset?.saving!=='true'&&!state.reviewBusy&&ledgerConfirmDiscard())return go('milk',{landing:true});},milkEntryOpen:()=>{if(ledgerConfirmDiscard())return go('milk',{entry:true});},
 openScanArchive:()=>{state.scan=null;return go('scan')},
 quickMilkDialog,quickDialogSave,queueScanCheck,scanSelectEligible,scanSelectNone,sentFarmer,editSent,saveSent,prepareRow,reviewDetails,discardMilkReview,
 openBilling:()=>go('billing'),centerAdmin:()=>{storageWrite(sessionStorage,'dairyai-v3-token',state.token);location.href='/ecosystem/farmers.html'},
 workflowTab:el=>{if(!ledgerConfirmDiscard())return;state.workflowStage=el.dataset.value;state.workflowSearch="";return go("check")},
 ledgerApply,ledgerMore,saveTermMilk,feedLedgerApply,feedLedgerMore,saveTermFeed,editTermFeed,feedSaleDetails,confirmFeedRevision,voidTermFeed,
 termAddFarmer,termAddFarmerConfirm,
   workflowRefresh:()=>go('check'),workflowSend:sendReady,workflowSendEligible:sendEligibleReview,workflowMore,ownerTenDays:el=>showOwnerTenDay(Number(el.dataset.id)),
 v514CombinedReview,v514SaleReviewEdit,v528OpenFeedReview:()=>{v528FeedReview.fromHome=true;return go('feed',{feedTab:'feedReview'});},openCheck:openPendingCheck,
 openCenterCheck:el=>{state.workflowCenter=el.dataset.id;state.workflowStage='CHECK';return go('check')},
 entryShift:el=>{state.entryShift=el.dataset.value;state.manualKey=null;quickCheckDuplicate(true);$$('.entry-shifts [data-action="entryShift"]').forEach(b=>{const active=b.dataset.value===state.entryShift;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));});quickPrevious(true);quickPrice();void refreshQuickRegister();void refreshMilkCenterSummary();},
 manualMilk:quickMilkDialog,saveMilk,saveMilkCorrection,milkDetail:el=>{state.editReturnPage='milk';milkDetails(el.dataset.id)},homeFarmer,editHomeMilk,toggleAllFarmers:()=>{state.showAllFarmers=!state.showAllFarmers;return go('home')},
 scanType:el=>{state.scanType=el.dataset.value;if(el.dataset.value==='rate_chart')state.scanRatePurpose='PURCHASE';$$('#scanTypes .chip').forEach(x=>x.classList.toggle('active',x===el))},
 scanUpload,takeScanPhoto:()=>$('#scanCamera')?.click(),selectScanPhoto:()=>$('#scanFile')?.click(),openBatch:el=>openBatch(el.dataset.id),reviewRow:el=>scanRowDialog(el.dataset.id),saveScanRow,addScanRow:addScanRowDialog,saveNewRow,approveScan,
 homeFeedStock:()=>go('feed',{feedTab:'stock'}),
 feedQuickNew:()=>{state.feedTab='sales';return go('feed')},
 v517EditDayFeed,v517CancelDayFeed,
 feedTab:el=>{if(v531GuardNavigation(()=>el.click()))return;if(feedQuickUI.busy||!ledgerConfirmDiscard())return;if(state.feedTab==='purchase'&&el.dataset.value==='landing'&&v516PurchaseBack())return;if(!v509FeedDiscard())return;feedQuickUI.v520RouteFocus=['purchaseHub','purchaseSetup','accounts','purchaseHistory','stock'].includes(el.dataset.value)&&el.matches(':focus-visible');const next=el.dataset.value;if(next==='feedReview')v528FeedReview.fromHome=false;if(next==='history'){feedQuickUI.v525LegacyHistory=false;feedQuickUI.v525RegisterContext=null;}if(next==='saleDay'){state.feedMode='date';state.feedDay=feedQuickUI.saleDay||dairyDay();}if(next==='sales'&&state.feedTab==='saleHub'){feedQuickUI.saleDay=dairyDay();state.feedDay=feedQuickUI.saleDay;}if(next==='history'){state.feedMode='term';feedQuickUI.historyOpen=false;feedQuickUI.historyDay=feedQuickUI.saleDateTerm||dairyDay();}if(next==='purchaseHistory'){feedQuickUI.purchaseHistoryDay=feedQuickUI.purchaseDateTerm||dairyDay();feedQuickUI.purchaseHistoryMode='term';}if(next==='accounts')feedQuickUI.v520AccountOpen=false;return go('feed',{feedTab:next})},
 v509AddFeedDay:el=>$('#v487FeedBatch')?._v509AddDate?.(el.dataset.day),
 v509StockDetail:el=>{feedQuickUI.stockDetailId=Number(el.dataset.id);state.feedTab='stockDetail';return go('feed')},
 v509StockAdjust:el=>v509StockAdjust(Number(el.dataset.id)),v509SaveStockAdjust,
 v509RecentLocal:el=>{const id=el.dataset.id;showModal(t('फोनवरील नोंद','Queued entry'),'<p>'+t('अद्याप न पाठवलेली नोंद','Not yet sent')+'</p>',btn(t('नोंद हटवा','Remove entry'),'v509RemoveLocal','danger','data-id="'+clean(id)+'"'));},
 v509RemoveLocal:async el=>{await v486DeleteLocal(el.dataset.id);closeModal();},
 v510Recent:el=>{const kind=el.dataset.kind,r=v510RecentRows.get(kind+'|'+el.dataset.id);if(!r||v510RecentScope!==ownerOfflineScope())return;if(kind==='sale'&&canModifyMilkSale(saleFind(r.id))){return handlers.v509RecentMilkSale(el);}const body='<p>'+clean(r.date||r.dispatch_date||'')+' · '+clean(milkDecimal(r.litres))+' L · FAT '+clean(milkDecimal(r.fat))+' · SNF '+clean(milkDecimal(r.snf))+'</p><p>'+t('दर / लि.','Rate / L')+' '+v511ExactMoney(r.rate??r.rate_per_litre)+' · '+t('रक्कम','Amount')+' '+v511ExactMoney(r.amount)+'</p>';let footer=btn(t('बंद करा','Close'),'close','outline');if(kind==='milk'&&!r.local&&r.farmer_id&&r.date)footer+=btn(t('नोंद पहा / दुरुस्ती','View / edit entry'),'v510RecentOpenMilk','primary','data-id="'+Number(r.id)+'"');if(r.local&&r.canDelete)footer+=btn(t('नोंद हटवा','Delete entry'),'v510RecentDelete','danger','data-kind="local" data-id="'+clean(r.request_id)+'"');else if(kind==='milk'&&navigator.onLine!==false&&v486MilkPending(r))footer+=btn(t('नोंद हटवा','Delete entry'),'v510RecentDelete','danger','data-kind="milk" data-id="'+Number(r.id)+'" data-version="'+Number(r.version)+'"');showModal(clean([r.code,r.name||r.buyer].filter(Boolean).join(' · ')),body,footer);},
 v510RecentOpenMilk:el=>{const r=v510RecentRows.get('milk|'+el.dataset.id);if(!r||v510RecentScope!==ownerOfflineScope()||!ledgerConfirmDiscard())return;closeModal();state.termOpenEntry={farmer:String(r.farmer_id),day:r.date,shift:r.shift,center:String(r.center_id)};const range=termFor(r.date);state.ledgerStart=range.start;state.ledgerEnd=range.end;state.workflowStage='TERM';return go('check');},
 v510RecentDelete:async el=>{const {kind,id,version}=el.dataset;closeModal();if(kind==='local')return v486DeleteLocal(id);return v486DeleteMilk(id,version);},
 v509RecentMilkSale:el=>{const id=Number(el.dataset.id),r=saleFind(id);if(!canModifyMilkSale(r))return;showModal(clean(r.buyer||'—'),'<p>'+clean(r.dispatch_date)+' · '+saleShiftLabel(r.shift)+' · '+milkSaleQuantity(r.litres)+' '+t('लि.','L')+' · '+money(r.amount)+' · '+(r.rate_per_litre==null?'—':money(r.rate_per_litre)+'/L')+'</p>',btn(t('दुरुस्ती','Edit'),'v509EditRecentMilkSale','primary','data-id="'+id+'"')+btn(t('रद्द करा','Cancel sale'),'v509VoidRecentMilkSale','danger','data-id="'+id+'"')+(saleUI.review&&state.session?.role==='OWNER'&&!['APPROVED','LEGACY'].includes(r.approval_status)?btn(t('परत पाठवा','Return'),'v510ReturnSale','outline','data-id="'+id+'"'):''));},
 v510ReturnSale:async el=>{const r=saleFind(Number(el.dataset.id));if(!r||state.session?.role!=='OWNER'||saleUI.cached||saleUI.saving)return;const note=prompt(t('दुरुस्तीचा तपशील','Correction note'),'');if(note===null)return;saleUI.saving=true;try{await post('/api/v2/milk-sales/'+r.id+'/review',{expected_version:r.version,decision:'RETURNED',note:note.trim().slice(0,255)});closeModal();}finally{saleUI.saving=false;}await milkSaleCheck();},
 v509EditRecentMilkSale:el=>{closeModal();return editMilkSale(Number(el.dataset.id))},v509VoidRecentMilkSale:async el=>{if(!confirm(t('विक्री रद्द करायची?','Cancel this sale?')))return;closeModal();return milkSaleDeleteRow(Number(el.dataset.id))},
 v500QuickFeedEdit:el=>{state.feedRows=feedQuickUI.recentRows||[];return editTermFeed(el)},
 v513CancelRecentFeed:el=>voidTermFeed(el),
 v496FeedWarningFarmer:el=>{if(!ledgerConfirmDiscard())return;state.feedMode='farmer';feedQuickUI.historyOpen=true;feedQuickUI.historyReturnMode='farmer';state.feedFarmerId=Number(el.dataset.id);if(!feedQuickUI.v525LegacyHistory)state.feedStart=state.feedEnd=dairyDay();return go('feed');},
 feedLedgerMode:el=>{if(!ledgerConfirmDiscard()||!['date','farmer','term'].includes(el.dataset.value)||state.feedMode===el.dataset.value)return;state.feedMode=el.dataset.value;feedQuickUI.historyOpen=false;return go('feed')},
 feedScan:()=>{state.scan=null;state.scanType='feed';return go('scan')},
 manualSale:async()=>{await refreshCustomers();manualSaleDialog()},saveSale:()=>saveSale(false),saveSaleNext:()=>saveSale(true),bulkSale:async()=>{await refreshCustomers();bulkSaleDialog()},saveBulkSale,newProduct:newProductDialog,saveProduct,bulkStock:bulkStockDialog,saveBulkStock,
 addStockRow:()=>{$('#stockRows').insertAdjacentHTML('beforeend',stockRow())},
 removeStockRow:el=>{if($$('.bulk-row').length>1)el.closest('.bulk-row').remove();else toast(t('किमान एक ओळ हवी','Keep one stock row'))},
 chartScan:()=>{if(!studioConfirmDiscard())return;state.scan=null;state.scanRatePurpose=state.ratePurpose;state.scanType='rate_chart';return go('scan')},
 rateMilk:el=>{if(!studioConfirmDiscard())return;rateStudio.model=null;rateStudio.dirty=false;state.rateMilk=el.dataset.value;return go('rates')},editChart:()=>{rateStudio.model=null;return go('rates')},rebuildGrid,chartAddFat:()=>addChartAxis('fat'),chartAddSnf:()=>addChartAxis('snf'),saveChartDraft,
 studioPurpose:el=>{if(rateStudio.loading||el.dataset.value===state.ratePurpose||!studioConfirmDiscard())return;studioResetRules();rateStudio.model=null;rateStudio.dirty=false;state.ratePurpose=el.dataset.value;return go('rates')},
 studioGenerate:studioGeneratorDialog,studioGenerateApply,studioRulesBack,studioRangeAdd,studioRangeRemove,
 milkSaleSave,milkSaleCancel,milkSaleDaily,milkSaleCheck,openMilkSaleReview:async()=>{await go('milkSales');if(state.page==='milkSales')return milkSaleCheck();},milkSaleAll:openMilkSaleAll,milkSaleDeleteRow:el=>milkSaleDeleteRow(Number(el.dataset.id)),milkSaleEdit:el=>editMilkSale(Number(el.dataset.id)),milkSaleReload:loadMilkSaleHistory,
 milkSaleFormShift:el=>{if(saleUI.saving||!['morning','evening'].includes(el.dataset.value))return;const field=$('#milkSaleShift');if(!field)return;field.value=el.dataset.value;$$('#milkSaleForm [data-action="milkSaleFormShift"]').forEach(b=>{b.classList.toggle('active',b===el);b.setAttribute('aria-pressed',String(b===el));});field.dispatchEvent(new Event('input',{bubbles:true}));},
 studioMilkType:el=>studioChangeMilkType(el.dataset.value),
 studioBlank:()=>{if(!studioConfirmDiscard())return;studioResetRules();rateStudio.sourceId=null;rateStudio.legacy=null;rateStudio.model=studioEmpty(state.rateMilk);rateStudio.base=studioClone(rateStudio.model);rateStudio.selected=null;rateStudio.dirty=false;studioRender()},
 studioJumpAxis:el=>{const input=$('#'+(el.dataset.kind==='fat'?'studioNewFat':'studioNewSnf'));if(input){input.scrollIntoView({block:'nearest',inline:'center'});input.focus();input.select();}},studioAddFat:()=>studioStep('fat'),studioAddSnf:()=>studioStep('snf'),studioUndo:()=>{if(!rateStudio.dirty||confirm(t('सर्व बदल रद्द करायचे?','Discard all changes?'))){rateStudio.model=studioClone(rateStudio.base);rateStudio.dirty=false;studioRender()}},
 studioCopy:studioCopyGrid,studioSave,studioActivate,
 studioOpenScan:()=>{state.ratePurpose=state.scanRatePurpose||'PURCHASE';rateStudio.model=null;state.studioIncoming=state.chartDraft;state.scanRatePurpose=null;state.rateMilk=state.studioIncoming.milk_type||state.rateMilk;return go('rates')},
 activateChart:el=>activateChart(el.dataset.id),previewRate,
 newCustomer:customerDialog,saveCustomer,farmerContact,saveFarmerContact,saveCompleteFarmer,saveInlineFarmerBank,farmerCenter:farmerCenterDialog,saveFarmerCenter,customerDetail:el=>customerDetail(el.dataset.id),customerBank:customerBankDialog,saveFarmerBank,dairyBank:dairyBankDialog,saveDairyBank,bulkBankAccounts,goBankSettings,bankPreview:el=>bankPreviewDialog(Number(el?.dataset.id)||null),downloadBankExcel,downloadSettlementExcel,shareAccount:el=>shareAccount(el.dataset.id),
 newAdvance:advanceDialog,saveAdvance,saveFarmerDifference,openRebates:()=>go('rebates'),messageTemplate,sendSingleMessage,openSingleWhatsapp,anamatPayout:anamatDialog,saveAnamat,
 v502LegacyFarmerHandoff:()=>v502LegacyHandoff(downloadBankExcel),v502LegacySalaryHandoff:()=>v502LegacyHandoff(salaryExcel),v502CorrectBill:()=>{closeModal();return v496EditRecords({dataset:{kind:'milk'}});},v502SalaryEdit:()=>{closeModal();return go('payroll',{payrollSubview:'edit'});},v496EditRecords,v496ReviewSales, v495BillView:el=>go('billing',{billingSubview:el.dataset.kind}),v495SalaryView:el=>go('payroll',{payrollSubview:el.dataset.kind}),v495BankDownload,v495PdfDownload,v495SalaryPdf,v495SettlementDownload,
 billDetail:el=>billDetail(el.dataset.id),acceptPlatformFees,finalizeBills,reviewBillingV3,reviewHomeV3,printBill,printTermBills,shareBill,
 saveDispatch,newExpense:expenseDialog,saveExpense,openBakshisSettings,
 openKapat:()=>go('rules'),savePolicy,moveRecoveryPriority,saveRecoveryPriority,refreshFcmStatus,assistantAsk:askAssistant,voiceInput,
 previousCompletedTerm:()=>{Object.assign(state,previousCompletedTerm());return go('billing')},
 currentTerm:()=>{// Bounded and editable term ledgers. Filters survive a refresh, but unsaved values do not.
state.ledgerQ=''; state.ledgerStart=termFor(today()).start; state.ledgerEnd=termFor(today()).end;
state.ledgerOffset=0; state.ledgerRows=[]; state.ledgerNext=null;
state.ledgerActiveId=null;state.ledgerPreviewSeq=0;state.ledgerPreviewTimer=null;
state.feedStart=termFor(today()).start; state.feedEnd=today(); state.feedQ='';state.feedMode='date';state.feedDay=today();state.feedFarmerId=null;
state.feedSort='desc'; state.feedOffset=0; state.feedRows=[]; state.feedNext=null;state.feedShowVoided=false;
Object.assign(state,termFor(today()));return go(state.page)},
 changeTerm:()=>{scheduleAutoDateFilter('periodEnd')},
 close:closeModal,
 mobileMenu:()=>{if(matchMedia('(max-width:720px)').matches){if(!ledgerConfirmDiscard()||!studioConfirmDiscard()||!milkSaleConfirmDiscard())return;return go('management');}const menu=$('#mobileMoreDialog');if(menu&&!menu.open){
   if(['customers','peopleWorkers','centers','messages'].includes(state.page))state.moreCategory='people';
   else if(['feed','billing','payroll','rebates','rates','advances','reports','assistant'].includes(state.page))state.moreCategory='business';
   else if(state.page==='settings')state.moreCategory='system';
   buildNav();menu.showModal();}},
 mobileMoreCategory:el=>{if(['people','business','system'].includes(el.dataset.category)){
   state.moreCategory=el.dataset.category;buildNav();}},
 mobileMenuClose:()=>{$('#mobileMoreDialog')?.close()},
 authMode:()=>{registering=!registering;ownerUseFullLogin=false;authPage()},
 ownerSwitchAccount:()=>{ownerUseFullLogin=true;authPage();$('#identifier')?.focus()},
 ownerQuickLogin:()=>{ownerUseFullLogin=false;authPage();$('#password')?.focus()},
 language:()=>{if(feedQuickUI.busy||saleUI.saving||rateStudio.loading||!milkSaleConfirmDiscard())return;state.lang=state.lang==='mr'?'en':'mr';storageWrite(localStorage,'dairyai_language',state.lang);document.documentElement.lang=state.lang;return state.session?go(state.page):authPage()},
 logout:async()=>{if(feedQuickUI.busy||saleUI.saving||rateStudio.loading||!milkSaleConfirmDiscard()||!studioConfirmDiscard())return;if((await window.DairyAIOwnerOffline.queueList(ownerOfflineScope())).length){toast('प्रलंबित नोंदी आधी पाठवा किंवा तपासा',true);return;}recentOwnerCache.clear();const scope=ownerOfflineScope(),token=state.token;await window.DairyAISession?.logout();if(state.scanPhotoCache){URL.revokeObjectURL(state.scanPhotoCache.url);state.scanPhotoCache=null;}void window.DairyAIOwnerOffline?.clearScope(scope).catch(()=>{});void window.DairyAIOwnerOffline?.clearSession(token).catch(()=>{});state.token='';storageForget(sessionStorage,'dairyai_token');storageForget(sessionStorage,'dairyai-v3-token');registering=false;ownerUseFullLogin=false;authPage()}
};
document.addEventListener('pointerdown',e=>{if(e.target.closest('.milk-work-tabs button')&&document.activeElement?.matches('input,select,textarea'))e.preventDefault();});
document.addEventListener('click',event=>{const page=event.target.closest('[data-page]');if(page){if(page.closest('.milk-work-tabs'))document.activeElement?.blur();if(!ledgerConfirmDiscard()||!studioConfirmDiscard()||!milkSaleConfirmDiscard())return;const mobileMenu=$('#mobileMoreDialog');if(mobileMenu?.open)mobileMenu.close();go(page.dataset.page);return}
 const target=event.target.closest('[data-action]');if(!target)return;event.preventDefault();if(target.closest('.milk-work-tabs'))document.activeElement?.blur();if(target.closest('#mobileMoreDialog')&&!['mobileMenuClose','mobileMoreCategory'].includes(target.dataset.action))$('#mobileMoreDialog').close();const action=handlers[target.dataset.action];if(!action)return;
 if(target.disabled)return;target.disabled=true;Promise.resolve().then(()=>action(target)).catch(alertError).finally(()=>{if(target.isConnected)target.disabled=false})});
document.addEventListener('click',e=>{
 for(const menu of $$('.compact-tools[open]')){
  if(!menu.contains(e.target)||e.target.closest('.compact-menu-items button')){if(menu.contains(document.activeElement))menu.querySelector('summary')?.focus({preventScroll:true});menu.open=false;}
 }
});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'){for(const menu of $$('.compact-tools[open]')){e.preventDefault();menu.open=false;menu.querySelector('summary')?.focus();}}
});
function studioConfirmDiscard(){return state.page!=='rates'||!rateStudio.dirty&&!rateStudio.rulesOpen||confirm(t('दरपत्रकातील जतन न केलेले बदल टाकून द्यायचे?','Discard unsaved changes to this rate chart?'))}
// Keep the real rate/term input in the visible keyboard-resized viewport.
let compactEditFrame=0,ownerViewportHigh=0,ownerViewportWidth=0,ownerTermHadKeyboard=false;
function ownerKeepFocusedVisible(){
 const mobile=window.matchMedia('(max-width: 720px)').matches;
 const el=document.activeElement,shell=$('#shell');
 if(!shell)return;
 const term=!!el?.matches('#compactTermRows input[data-term-field]'),rate=!!el?.matches('#studioScroll input[data-studio-rate]');
 const viewport=window.visualViewport;
 const height=Math.floor(viewport?.height||window.innerHeight);
 const quick=!!el?.matches('#quickMilkForm input,#quickMilkForm select');
 const review=!!el?.matches('#checkRows input[data-cell]');
 const registerForm=!!el?.matches('#feedQuickForm input,#feedQuickForm select,#stockQuickForm input,#stockQuickForm select,.v450-sale-form input,.v450-sale-form select');
 const feedModal=!!el?.matches('#dialog .compact-sale-form input:not([type=hidden]),#dialog .compact-sale-form select');
 const compactForm=registerForm||feedModal||!!el?.matches('.v450-sale-form input,.v450-sale-form select,.v450-rules input,.v450-quick-rate input,.v450-quick-rate select,#feedSearch');
 const width=window.innerWidth||viewport?.width||0;
 if(width!==ownerViewportWidth){ownerViewportWidth=width;ownerViewportHigh=height;ownerTermHadKeyboard=false;}
 const searchEdit=mobile&&!!el?.matches('#compactTermSearch');
 if(!term&&!rate&&!quick&&!review&&!searchEdit&&!compactForm)ownerViewportHigh=Math.max(ownerViewportHigh,height);
 else if(height>ownerViewportHigh)ownerViewportHigh=height;
 const keyboardSized=height<=560||ownerViewportHigh-height>=100;
 // Focusing a term input is an explicit edit action: render the compact row
 // immediately, even if keyboard geometry is unavailable or delayed.
 if(!term||!mobile)ownerTermHadKeyboard=false;else if(keyboardSized)ownerTermHadKeyboard=true;
 const editing=mobile&&((term&&(!ownerTermHadKeyboard||keyboardSized))||review||((quick||rate||compactForm)&&keyboardSized));
 shell.classList.toggle('owner-term-search',searchEdit);
 if(term&&editing)termMarkActiveRow(el);
 shell.classList.toggle('owner-term-edit',term&&editing);
 shell.classList.toggle('owner-quick-edit',quick&&editing);
 shell.classList.toggle('owner-register-tight',(quick||term||review||registerForm)&&editing&&height<430);
 shell.classList.toggle('owner-register-tiny',(quick||term||review||registerForm)&&editing&&height<340);
 shell.classList.toggle('owner-register-minimal',(quick||term||review||registerForm)&&editing&&height<280);
 const typingContext=$('#quickMilkForm .v511-typing-context');if(typingContext)typingContext.textContent=(state.entryDay||dairyDay()).split('-').reverse().join('/')+' · '+(state.entryShift==='morning'?t('सकाळ','Morning'):t('संध्याकाळ','Evening'));
 shell.classList.toggle('owner-keyboard-edit',editing);
 shell.classList.toggle('owner-review-edit',review&&mobile);shell.classList.toggle('owner-register-form-edit',registerForm&&editing);
 const reviewRow=review&&mobile?el.closest('tr'):null;if(reviewRow){reviewRow.classList.add('review-active-row');reviewRow.parentElement.querySelectorAll('.review-active-row').forEach(r=>{if(r!==reviewRow)r.classList.remove('review-active-row');});}
 const reviewEdit=$('.v456-review-edit'),reviewHistory=$('#reviewRegisterHistory');if(reviewEdit)reviewEdit.hidden=!reviewRow;if(reviewHistory){reviewHistory.hidden=!reviewRow;const record=reviewRow?state.workflowRows.find(r=>r.id===Number(reviewRow.dataset.workflowRow)):null;const markup=record?flowingRegisterMarkup(reviewRegisterSaved.filter(r=>r.date===record.date&&r.shift===record.shift&&r.center_id===record.center_id).slice().reverse(),{kind:'review',animate:reviewRegisterSaved.at(-1)?.request_id}):'';if(reviewHistory.dataset.markup!==markup){reviewHistory.innerHTML=markup;reviewHistory.dataset.markup=markup;}}
 const termHistory=$('#termRegisterHistory'),single=$('#termSaveNext');if(!term&&!termUI.v472Register)$('.compact-term-panel')?.classList.remove('v471-active-editor');if(single)single.hidden=!(term||termUI.v472Register&&(termUI.activeKey||!termUI.q||$('.compact-term-panel')?.classList.contains('v476-single-pick')));if(termHistory){termHistory.hidden=!(termUI.v472Register||term&&editing||searchEdit);if(termUI.v472Register||term&&editing||searchEdit){const row=termUI.visible?.get(el?.closest('tr')?.dataset.termKey||termUI.activeKey);const historyRows=termRegisterHistory(row);const markup=historyRows?'<div class="v472-history-label">'+t('मागील दोन नोंदी','Previous two entries')+'</div>'+historyRows:'';if(termHistory.dataset.markup!==markup){termHistory.innerHTML=markup;termHistory.dataset.markup=markup;}}}
 shell.style.setProperty('--owner-visible-height',height+'px');
 const dialog=$('#dialog');if(dialog?.classList){dialog.classList.toggle('owner-feed-keyboard',feedModal&&editing);if(feedModal&&editing){dialog.style.setProperty('--owner-visible-height',height+'px');dialog.style.setProperty('--owner-visible-top',(viewport?.offsetTop||0)+'px');}}
 const nav=$('.term-keyboard-nav');if(nav)nav.hidden=!(term&&editing&&(!termUI.v472Register||termUI.mode==='farmer'));
 const heading=$('.term-edit-heading');if(heading)heading.hidden=!(termUI.v472Register&&termUI.activeKey||term&&editing);
 const context=$('#termEditContext');if(context){context.hidden=!(termUI.v472Register&&termUI.activeKey||term&&editing);if(termUI.v472Register&&termUI.activeKey||term&&editing){
  const row=termUI.visible?.get(el?.closest('tr')?.dataset.termKey||termUI.activeKey);
  if(row)context.textContent=(termUI.v472Register?(termUI.mode==='farmer'?row.day.split('-').reverse().join('-'):row.f.name+(!termUI.center?' · '+centerLabel(row.f.center_id):'')):row.f.code+' · '+row.f.name+' · '+centerLabel(row.f.center_id)+(termUI.mode==='farmer'?' · '+row.day.split('-').reverse().join('-'):''))+(row.showType?' · '+(row.type==='buffalo'?t('म्हैस','Buffalo'):t('गाय','Cow')):'');
  if(row)termUpdateOriginal(row);
 }}
 cancelAnimationFrame(compactEditFrame);
 if(!editing&&!searchEdit)return;
 compactEditFrame=requestAnimationFrame(()=>{
  if(document.activeElement!==el||!el.isConnected)return;
  const visualTop=viewport?.offsetTop||0,visibleBottom=visualTop+height;
  const bar=shell.querySelector?.('.topbar');
  // Sticky header is part of the visible viewport, not entry space.
  const headerBottom=bar?.getClientRects().length?bar.getBoundingClientRect().bottom:visualTop;
  const contentTop=Math.max(visualTop,Math.min(headerBottom,visibleBottom));
  const usableHeight=Math.max(0,visibleBottom-contentTop);
  if(searchEdit){
   const line=el.closest('.term-search-line'),area=line?.getBoundingClientRect(),top=contentTop;
   if(area&&(area.top<top+4||area.bottom>visibleBottom-4))line.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
   return;
  }
  if(review){const panel=el.closest('.review-register'),area=panel?.getBoundingClientRect(),rect=el.getBoundingClientRect(),top=contentTop;if(area&&area.height<=usableHeight-12&&(area.top<top+4||area.bottom>visibleBottom-6))panel.scrollIntoView({block:'center',behavior:'instant'});else if(rect.top<top+4||rect.bottom>visibleBottom-6)el.scrollIntoView({block:'center',behavior:'instant'});return;}
  if(compactForm){const rect=el.getBoundingClientRect(),top=contentTop,form=el.closest('.v456-register-form,.v450-sale-form'),area=form?.getBoundingClientRect();if(area&&area.height<=usableHeight-14&&(area.top<top+6||area.bottom>visibleBottom-8))form.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});else if(rect.top<top+6||rect.bottom>visibleBottom-8)el.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});return;}
  if(quick){const rect=el.getBoundingClientRect(),top=contentTop,bottom=visibleBottom;
   const form=el.closest('#quickMilkForm'),area=form?.getBoundingClientRect();
   if(area&&area.height<=usableHeight-14&&(area.top<top+6||area.bottom>bottom-8))form.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
   else if(rect.top<top+6||rect.bottom>bottom-8)el.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
   else {const save=form?.querySelector('button[type=submit]'),end=save?.getBoundingClientRect();if(end&&end.bottom>bottom-5&&end.bottom-rect.top<usableHeight-12)save.scrollIntoView({block:'end',inline:'nearest',behavior:'instant'});}return;}
  if(term){
   const panel=el.closest('.compact-term-panel'),area=panel?.getBoundingClientRect(),rect=el.getBoundingClientRect(),top=contentTop,bottom=visibleBottom;
   if(area&&area.height<=usableHeight-8&&(area.top<top+4||area.bottom>bottom-4))panel.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
   else if(rect.top<top+4||rect.bottom>bottom-4)el.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
   else if(termUI.v472Register&&height<430){
    const save=$('#termSaveNext'),end=save?.getBoundingClientRect();
    // Keep Save & Next available as well as the active numeric field, when
    // both can fit above the keyboard. The register remains vertically scrollable.
    if(end&&end.bottom>bottom-5&&end.bottom-rect.top<usableHeight-12)save.scrollIntoView({block:'end',inline:'nearest',behavior:'instant'});
   }
   return;
  }
  const scroll=el.closest('.studio-scroll');
  if(!scroll)return;
  const target=term?el.closest('tr'):el.closest('td'),box=target.getBoundingClientRect(),area=scroll.getBoundingClientRect();
  const header=scroll.querySelector('thead')?.getBoundingClientRect().height||0;
  if(box.top<area.top+header)scroll.scrollTop+=box.top-area.top-header;
  else if(box.bottom>area.bottom)scroll.scrollTop+=box.bottom-area.bottom;
  if(rate){const axis=scroll.querySelector('.studio-corner')?.getBoundingClientRect().width||0;
   if(box.left<area.left+axis)scroll.scrollLeft+=box.left-area.left-axis;else if(box.right>area.right)scroll.scrollLeft+=box.right-area.right;}
  const rect=el.getBoundingClientRect(),footer=term?$('.compact-term-footer'):$('.studio-savebar');
  const limit=Math.min(visibleBottom,footer?.getBoundingClientRect().top||visibleBottom);
  if(rect.bottom>limit||rect.top<0)el.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
 });
}
document.addEventListener('focusin',ownerKeepFocusedVisible);
document.addEventListener('focusout',()=>requestAnimationFrame(ownerKeepFocusedVisible));
window.addEventListener('resize',ownerKeepFocusedVisible);
window.visualViewport?.addEventListener('resize',ownerKeepFocusedVisible);
window.visualViewport?.addEventListener('scroll',ownerKeepFocusedVisible);
document.addEventListener('focusin',event=>{
 if(state.page==='rates'&&event.target.matches('[data-studio-rate]'))studioPickInput(event.target);
});
document.addEventListener('input',event=>{
 if(state.page!=='rates'||!rateStudio.model)return;
 if(event.target.matches('[data-studio-rate]'))studioWriteCell(event.target);
 else if(event.target.id==='studioName')rateStudio.model.name=event.target.value;
 else if(event.target.id==='studioDate')rateStudio.model.effective_from=event.target.value;
 else return;
 studioRefreshDirty();
});
document.addEventListener('change',event=>{
 if(event.target.matches('.stock-product')){prefillStockRates(event.target.closest('.bulk-row'));return;}
 if(state.page!=='rates'||!rateStudio.model)return;
 if(event.target.id==='studioVersion')studioChangeVersion(event.target.value);
 else if(event.target.id==='studioPolicy'){rateStudio.model.match_policy=event.target.value;studioRefreshDirty();}
});

// Auto-apply owner date filters. Invalid ranges remain visible for correction,
// with no request sent to the backend and no mutation of the last valid range.
const AUTO_DATE_FILTERS={
 periodStart:['periodStart','periodEnd','periodRangeError','changeTerm'],periodEnd:['periodStart','periodEnd','periodRangeError','changeTerm'],
 ledgerFrom:['ledgerFrom','ledgerTo','ledgerRangeError','ledgerApply'],ledgerTo:['ledgerFrom','ledgerTo','ledgerRangeError','ledgerApply'],
 feedFrom:['feedFrom','feedTo','feedRangeError','feedLedgerApply'],feedTo:['feedFrom','feedTo','feedRangeError','feedLedgerApply'],
 rebatePayoutStart:['rebatePayoutStart','rebatePayoutEnd','rebateRangeError','rebateReload'],rebatePayoutEnd:['rebatePayoutStart','rebatePayoutEnd','rebateRangeError','rebateReload'],
 rebateYear:['rebatePayoutStart','rebatePayoutEnd','rebateRangeError','rebateReload']
};
let autoDateTimer=null;
function validCalendarDate(value){if(!/^\d{4}-\d{2}-\d{2}$/.test(value||''))return false;
 const d=new Date(value+'T12:00:00Z');return !Number.isNaN(d.getTime())&&d.toISOString().slice(0,10)===value;}
function updateDateRangeMessage(startId,endId,errorId,message){const start=$('#'+startId),end=$('#'+endId),error=$('#'+errorId);
 if(!start||!end)return;
 const invalid=!!message;
 start.setAttribute('aria-invalid',String(invalid));end.setAttribute('aria-invalid',String(invalid));
 if(error){error.textContent=message||'';error.hidden=!invalid;}}
function scheduleAutoDateFilter(id){const fields=AUTO_DATE_FILTERS[id];if(!fields)return false;
 clearTimeout(autoDateTimer);
 const [startId,endId,errorId,action]=fields,start=value(startId),end=value(endId);
 let message='';
 if(!validCalendarDate(start)||!validCalendarDate(end))message=t('सुरुवात आणि शेवटची तारीख निवडा.','Select valid start and end dates.');
 else if(start>end)message=t('सुरुवातीची तारीख शेवटच्या तारखेपेक्षा मोठी आहे.','Start date cannot be after end date.');
 else if((action==='ledgerApply'&&termDates(start,end).length!==Math.floor((new Date(end)-new Date(start))/86400000)+1)||(action==='feedLedgerApply'&&new Date(end)-new Date(start)>34*86400000))
  message=t('एकावेळी १ ते ३५ दिवस निवडा.','Choose a range of 1–35 days.');
 if(!message&&action==='rebateReload'){const year=Number(value('rebateYear'));if(!Number.isInteger(year)||year<2020||year>2100)message=t('योग्य वर्ष निवडा.','Choose a valid year.');}
 updateDateRangeMessage(startId,endId,errorId,message);
 if(message)return true;
 autoDateTimer=setTimeout(()=>{
  if(!$('#'+startId)||!$('#'+endId)||value(startId)!==start||value(endId)!==end)return;
  if(action==='rebateReload'){staffUI.year=Number(value('rebateYear'));staffUI.rebatePayout={start,end};void run(rebatesPage);}
  else if(action==='ledgerApply')void run(ledgerApply);
  else if(action==='feedLedgerApply')void run(feedLedgerApply);
  else if(action==='changeTerm'){state.start=start;state.end=end;void run(()=>go(state.page));}
 },220);return true;}
document.addEventListener('change',event=>{if(event.target?.id in AUTO_DATE_FILTERS)scheduleAutoDateFilter(event.target.id);
 else if(['feedSort','feedShowVoided'].includes(event.target?.id))void run(feedLedgerApply);});

document.addEventListener('paste',event=>{
 if(state.page!=='rates'||!event.target.matches('[data-studio-rate]'))return;
 try{studioPaste(event)}catch(error){alertError(error)}
});
document.addEventListener('keydown',event=>{
 if(state.page!=='rates'||!event.target.matches('[data-studio-rate],[data-studio-axis-input]'))return;
 if(event.key==='F2'){event.target.dataset.editCaret='yes';return}
 if(event.key==='Escape'){delete event.target.dataset.editCaret;return}
 studioGridKeydown(event);
});
window.addEventListener('beforeunload',event=>{
 if(state.page==='rates'&&(rateStudio.dirty||rateStudio.rulesOpen)){event.preventDefault();event.returnValue=''}
});
document.addEventListener('keydown',event=>{
 if(state.page==='rates'&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'){
  event.preventDefault();if(!rateStudio.rulesOpen)run(studioSave);return;
 }
});
document.addEventListener('keydown',event=>{
 if(event.defaultPrevented)return;if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'&&['check','feed'].includes(state.page)){event.preventDefault();if(state.page==='feed'&&v529FeedSheetEditing()){const save=$('#v529FeedSave');if(save&&!save.disabled)save.click();return;}const el=document.activeElement?.closest('[data-workflow-row],[data-ledger-row]')?.querySelector('[data-action=prepareRow],[data-action=saveTermMilk],[data-action=saveTermFeed]');if(el)el.click();return;}
 if(event.defaultPrevented||event.ctrlKey||event.metaKey||event.altKey||event.shiftKey||$('#dialog')?.open)return;
 if(event.target.matches('input,textarea,select,[contenteditable="true"]')&&!event.target.matches('[data-cell]'))return;
 if(event.target.matches('[data-cell]')&&event.target.dataset.caret==='yes')return;
 if(event.key.toLowerCase()==='n'){
   event.preventDefault();if(state.page==='customers')customerDialog();else if(state.page==='peopleWorkers')workerDialog();else if(state.page==='centers')ownerNewCenter();else if(state.page==='milkSales'){if(!saleUI.form)void milkSaleDaily();else $('#milkSaleBuyer')?.focus();}else if(state.page!=='rates')quickMilkDialog();
 }else if(event.key.toLowerCase()==='f'){
   const target=state.page==='customers'?$('#customerSearch'):state.page==='milk'?$('#quickRoll'):state.page==='check'?(state.workflowStage==='TERM'?$('#ledgerSearch'):$('#checkSearch')):state.page==='feed'?($('#v529FeedSearch')||$('#feedSearch')):state.page==='billing'?$('#v522DeductSearch'):state.page==='home'?$('#sentTermSearch'):null;
   if(target){event.preventDefault();target.focus();target.select()}
 }
});
$('#dialog').addEventListener('click',event=>{if(event.target===$('#dialog'))closeModal()});
$('#dialog').addEventListener('change',event=>{
 if(event.target.id==='bankTermSelect'){
  run(()=>bankPreviewDialog(Number(event.target.value)));
 }else if(event.target.id==='bankPaymentDate' && state.bankPreview?.preview_rows && !event.target.closest('#v495DocumentView')){
  const table=$('#bankExcelTable');if(table)table.innerHTML=bankPreviewTable(state.bankPreview.preview_rows,event.target.value);
 }
});
$('#dialog').addEventListener('input',event=>{if(event.target.id?.startsWith('cm')){clearTimeout(cmPreviewTimer);cmPreviewTimer=setTimeout(previewCorrectedMilk,330)}});
if('serviceWorker' in navigator && (location.protocol==='https:'||location.hostname==='localhost')){
 navigator.serviceWorker.register('/service-worker.js',{updateViaCache:'none'}).catch(()=>{});
}
init();

async function referralsPage(){
 const data=await api('/api/owner/referrals');if(state.page!=='referrals')return;
 const link=data.url,completed=Math.max(0,Number(data.completed)||0);
 const message=t('मी DairyAI वापरत आहे. आपल्या डेअरीचा खर्च व वेळेची संभाव्य बचत स्वतः मोजा: ','I use DairyAI. Learn more for your dairy: ')+link;
 $('#view').innerHTML=`<section class="panel referral-workspace"><div class="referral-reward"><span>${t('२ यशस्वी शिफारसी','2 successful referrals')}</span><h2>₹100 ${t('/ महिना सवलत','/ month discount')}</h2></div>
 <div class="referral-progress"><strong>${num(completed)} / 2 ${t('पूर्ण','completed')}</strong><progress max="2" value="${Math.min(2,completed)}" aria-label="${t('पूर्ण शिफारसी','Completed referrals')}"></progress></div>
 <p class="small-muted">${data.discount_from?t('सवलत लागू तारीख: ','Discount effective: ')+clean(data.discount_from):t('नवीन डेअरी सुरू झाल्यावर प्रशासक शिफारस पूर्ण करेल.','Admin confirms after installation.')}</p>
 <a class="btn primary referral-share" target="_blank" rel="noopener noreferrer" href="https://wa.me/?text=${encodeURIComponent(message)}">WhatsApp ${t('वर लिंक पाठवा','share link')}</a>
 <div class="referral-secondary"><a class="btn outline" target="_blank" rel="noopener noreferrer" href="${clean(link)}">${t('लिंक कशी दिसेल?','Preview link')} ›</a><button class="btn outline" id="copyReferral">${t('लिंक कॉपी करा','Copy link')}</button></div>
 ${data.referrals.length?`<details class="referral-history"><summary>${t('माझ्या शिफारसी','My referrals')} (${data.referrals.length})</summary>${data.referrals.map(r=>`<div><span>${clean(r.name)}</span><b>${r.completed_on?t('पूर्ण','Completed')+' · '+clean(r.completed_on):t('बाकी','Pending')}</b></div>`).join('')}</details>`:''}</section>`;
 $('#copyReferral').onclick=async()=>{try{await navigator.clipboard.writeText(link);toast(t('लिंक कॉपी झाली','Link copied'))}catch(e){alertError(e)}};
}

// v486 enhancements. Existing owner send/approval handlers are deliberately unchanged.
function v486MilkPending(r){return !!r?.id&&!!r.version&&r.editable!==false&&!r.pending_action&&(r.stage||r.state)!=='SENT'&&r.state!=='CANCELLED';}
function v486DeleteButton(kind,id,version){return '<button type="button" class="v486-delete" data-v486-delete="'+kind+'" data-record="'+clean(id)+'" data-version="'+clean(version||'')+'" aria-label="'+t('नोंद हटवा','Delete entry')+'">'+DairyAIRegister486.icon('trash')+'</button>';}
function v486RecentDelete(r,kind){
 if(r.local&&r.canDelete)return v486DeleteButton('local',r.request_id);
 if(r.local&&kind==='milk')return '<button type="button" class="v486-delete" disabled aria-label="'+t('नोंद पाठवली जात आहे','Entry syncing')+'">'+DairyAIRegister486.icon('trash')+'</button>';
 if(kind==='milk'&&v486MilkPending({...r,editable:r.v515ServerEditable??r.editable}))return v486DeleteButton('milk',r.id,r.version);
 if(kind==='sale'&&r.canDelete)return v486DeleteButton('sale',r.id,r.version);
 if(kind==='feed'&&r.editable&&!r.voided&&state.session?.role==='OWNER')return '<div class="v500-quick-edit"><button type="button" class="v500-icon" data-action="v500QuickFeedEdit" data-id="'+Number(r.item_id)+'" aria-label="'+t('दुरुस्ती','Edit')+'">✎</button>'+(r.notice_state==='PENDING'?v486DeleteButton('feed-pending',r.item_id):'')+'</div>';
 return '';
}
let v486Deletion=false;
async function v486RefreshOwner(){
 recentOwnerCache.clear();quickRegisterCache=null;milkLookupCache.clear();termUI.selectionCache?.clear();
 if(state.page==='milk'){quickRegisterCache=null;quickCheckDuplicate(true);await refreshQuickRegister();}else if(state.page==='check'){if(state.workflowStage==='TERM'){if(document.activeElement?.matches('#compactTermRows input'))document.activeElement.blur();await Promise.allSettled([...termUI.writes.values()]);await termLoadSelection(true);}else await checkPage(true);}
 else if(state.page==='feed'){if(state.feedTab==='sales')await refreshFeedQuick();else if(['history','saleDay'].includes(state.feedTab)&&$('#feedLedgerRows'))await feedLedgerLoad();else await refreshStockQuick();}
 await refreshPendingCount(true);void ownerQueueStatus();
}
async function v486DeleteMilk(id,version){
 if(navigator.onLine===false)throw Error(t('नोंद हटवण्यासाठी इंटरनेट आवश्यक','Internet required to delete server entry'));
 if(v486Deletion||state.reviewBusy||termUI.saving)return;
 const scope=ownerOfflineScope();v486Deletion=true;
 try{
  const result=await api('/api/v3/register/milk/'+Number(id)+'?expected_version='+Number(version),'DELETE');
  await window.DairyAIOwnerOffline.progressDelete(scope,id,version).catch(()=>{});await window.DairyAIOwnerOffline.forgetMilkById(scope,id);milkLookupCache.clear();
  await window.DairyAIOwnerOffline.invalidateFinancial(scope).catch(()=>{});
  if(scope!==ownerOfflineScope())return;
  const drafts=[...termUI.drafts.values()].filter(d=>Number(d.record_id)===Number(id));
  const retire=[...termUI.acks].filter(([,r])=>Number(r.id)===Number(id));
  await window.DairyAIOwnerOffline.ackRetire(scope,retire.map(([,r])=>r.request_id).filter(Boolean));
  for(const [key] of retire)termUI.acks.delete(key);
  termUI.recentSaved=(termUI.recentSaved||[]).filter(r=>Number(r.id)!==Number(id)&&!retire.some(([key])=>key===r.key));
  termUI.rows=termUI.rows.filter(r=>Number(r.id)!==Number(id));
  for(const d of drafts){await window.DairyAIOwnerOffline.draftWrite(scope,d.key,null);termUI.drafts.delete(d.key);}
  DairyAIRegister486.undo(result,(...args)=>{if(scope!==ownerOfflineScope())throw Error('Account changed');return api(...args);},v486RefreshOwner,toast);
  toast(t('नोंद हटवली','Entry deleted'));await v486RefreshOwner();
 }finally{v486Deletion=false;}
}
async function v486DeleteLocal(id){
 const scope=ownerOfflineScope(),store=window.DairyAIOwnerOffline;
 const remove=async()=>{
  const row=(await store.queueList(scope)).find(x=>x.id===id);
  if(!row||ownerSubmitting.has(scope+'|'+id))return false;
  if(row.error&&!row.retry_exhausted)return store.archivePending(scope,'outbox',row);
  if(row.retry_count||row.sync_attempted)return false;
  await store.queueRemove(scope,id);return true;
 };
 const removed=navigator.locks?await navigator.locks.request('dairyai-owner-outbox:'+scope,{ifAvailable:true},lock=>lock?remove():false):await store.withSyncLock(scope,remove);
 if(!removed)throw Error(t('नोंद पाठवली जात आहे. अद्ययावत करा.','Record is syncing. Refresh first.'));
 if(scope===ownerOfflineScope()){termUI.recentSaved=(termUI.recentSaved||[]).filter(r=>r.request_id!==id);for(const [key,r] of termUI.queued)if(r.id===id)termUI.queued.delete(key);if(state.page==='feed'){v528ClearFeedWarning();await v486RefreshOwner().catch(()=>{});}else{toast(t('मसुदा हटवला','Queued entry removed'));await v486RefreshOwner();}}
}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-v486-delete]');if(!b||b.disabled)return;e.preventDefault();e.stopPropagation();
 const {v486Delete:kind,record:id,version}=b.dataset;b.disabled=true;
 void (async()=>{try{
  if(kind==='milk')await v486DeleteMilk(id,version);
  if(kind==='sale')await milkSaleDeleteRow(id);
  if(kind==='local')await v486DeleteLocal(id);
  if(kind==='feed'){await feedLedgerReadForCancel(Number(id));}
  if(kind==='feed-pending'){await v487DeleteFeed(Number(id));}
 }catch(ex){alertError(ex);}finally{b.disabled=false;}})();
},true);
async function feedLedgerReadForCancel(id){
 const day=value('feedQuickDay')||state.feedDay;
 const data=await api('/api/v3/owner/term-ledger/feed?'+qs({start:day,end:day,limit:100,include_voided:false}),'GET',null,{fresh:true});
 const row=(data.rows||[]).find(r=>r.item_id===id);if(!row)throw Error(t('नोंद अद्ययावत करा','Refresh the record'));
 state.feedRows=data.rows;await editTermFeed({dataset:{id}});
}
function v486OwnerProgress(host,params){
 if(!host||!params.start||!params.end)return;const scope=ownerOfflineScope();
 DairyAIRegister486.progress(host,{local:{scope:'owner:'+scope,read:key=>window.DairyAIOwnerOffline.get(scope,key),write:(key,data)=>window.DairyAIOwnerOffline.put(scope,key,data),changes:()=>window.DairyAIOwnerOffline.queueAndAcks(scope,true,params.start,5)},api:(...args)=>{if(scope!==ownerOfflineScope())throw Error('Account changed');return api(args[0],args[1]||'GET',args[2]||null,{fresh:true});},params,notify:toast,refresh:()=>v486OwnerProgress(host,params),
 jump:async r=>{await go('milk',{entry:true});if(!$('#quickMilkForm'))return;state.entryDay=r.date;state.entryShift=r.shift;state.quickDraft=null;await milkPage();const centre=$('#quickCenter'),roll=$('#quickRoll');if(centre){centre.value=String(r.center_id);centre.dispatchEvent(new Event('change',{bubbles:true}));}if(roll){roll.value=String(r.code);roll.dispatchEvent(new Event('input',{bubbles:true}));roll.focus();}void refreshQuickRegister();}});
}
function v486OwnerGrid(host){
 const list=[...termRowList('morning',true),...termRowList('evening',true)];termUI.visible=new Map(list.map(r=>[r.key,r]));const map=new Map();
 for(const row of list){
  const k=row.day+'|'+row.type;
  if(!map.has(k))map.set(k,{label:row.day.slice(8)+'/'+row.day.slice(5,7)+(row.showType?(row.type==='cow'?' गा':' म्ह'):'')});
  const d=termUI.drafts.get(row.key),record=row.record,source=d||row.ack||record||row.queue?.body||{};
  const baseline=record?.volume_baseline??v510MilkBaseline(termUI.rows,row.f.id,row.day,row.shift,row.type);
  const item={row,baseline,values:{litres:source.litres??source.quantity_litres??'',fat:source.fat??'',snf:source.snf??''},rate:d?null:source.rate,amount:d?null:source.amount,changed:!!d,editable:!row.locked&&!row.queue&&!row.ack&&(!record||record.editable)&&(!d||termDraftMatches(d,record)),deletable:!termUI.cached&&v486MilkPending(record)&&!row.locked&&!row.queue&&!row.ack,warning:workflowVague({volume_baseline:baseline},source.litres??source.quantity_litres)};
  map.get(k)[row.shift]=item;
 }
 const rows=[...map.entries()].sort(([a],[b])=>a.localeCompare(b)).map(([,r])=>r);
 const f=termMasters(true,true).find(f=>String(f.id)===String(termUI.farmer));if(!f){host.textContent=t('या शेतकऱ्याच्या नोंदी उपलब्ध नाहीत','Farmer records unavailable');return;}
 const account=v504FarmerAccount();
 const header=account?'':'<button type="button" class="btn outline" id="v486GridBack" aria-label="'+t('सर्व नोंदी','All records')+'">‹</button><small class="v504-grid-term">'+clean(compactTermLabel({start:state.ledgerStart,end:state.ledgerEnd}))+'</small><div class="v500-grid-roll"><input id="v500GridRoll" inputmode="numeric" autocomplete="off" aria-label="'+t('रोल नंबर','Roll number')+'" value="'+clean(f.code)+'"><b id="v500GridName">'+clean(f.name+' · '+centerLabel(f.center_id))+'</b></div>';
 DairyAIRegister486.grid(host,{rows,header,saveLabel:account?t('जतन व पाठवा','Save & send'):t('जतन करा','Save'),
 change:(item,field,v)=>termPersistDraft(item.row,field,v),
 localQuote:item=>ownerLocalQuote({farmer_id:f.id,milk_type:item.row.type,collection_date:item.row.day,...item.values},item.row.record?.quality_approved?(item.row.record.pricing_basis||null):undefined),
 quote:item=>item.row.record?.quality_approved?post('/api/v3/owner/term-ledger/milk/'+item.row.record.id+'/preview',{expected_version:item.row.record.version,...item.values}):post('/api/rate-charts/preview',{farmer_id:f.id,milk_type:item.row.type,collection_date:item.row.day,quantity:item.values.litres,fat:item.values.fat,snf:item.values.snf}),
 warning:(item,v,field)=>field==='litres'&&!!workflowVague({volume_baseline:item.baseline},v),
 save:async()=>{await Promise.allSettled([...termUI.writes.values()]);const ds=[...termUI.drafts.values()].filter(d=>String(d.farmer_id)===String(termUI.farmer)&&d.date>=state.ledgerStart&&d.date<=state.ledgerEnd);const eligible=new Set(termEligibleDrafts().map(d=>d.key));if(ds.some(d=>!eligible.has(d.key)))throw Error(t('अपूर्ण किंवा बदललेल्या नोंदी तपासा','Check incomplete or conflicting entries'));const saved=await termSaveComplete(null);if(saved&&account)toast(t('बदल जतन झाले; नवीन किंवा प्रलंबित नोंदी तपासणीत','Changes saved; new or pending entries go to review'));if(!v504AccountDrafts(f.id)){const roll=$('#v500GridRoll');roll?.focus();roll?.select();}},
 remove:item=>v486DeleteMilk(item.row.record.id,item.row.record.version),notify:toast});
 if(!account){const status=$('#v486TermProgress');if(status){status._v486seq=(status._v486seq||0)+1;status.classList.remove('v486-progress');status.innerHTML='<button type="button" class="btn outline v504-progress-toggle">'+t('बाकी नोंदी','Missing entries')+'</button>';status.querySelector('button').onclick=()=>v486OwnerProgress(status,{start:state.ledgerStart,end:state.ledgerEnd,farmer_id:Number(f.id)});}}
 if(account){host.querySelector('.v486-editor').insertAdjacentHTML('beforeend','<small class="small-muted">'+t('नवीन व प्रलंबित नोंदी तपासणीत जातील.','New and pending entries go to review.')+'</small>');return;}
 $('#v486GridBack').onclick=()=>$('#v471HistoryBack').click();
 const roll=$('#v500GridRoll'),name=$('#v500GridName'),grid=host.querySelector('.v486-grid-scroll'),editor=host.querySelector('.v486-editor');let timer;
 const candidates=()=>DairyAIRegister486.rollMatches(termMasters(true),roll.value);
 const pending=busy=>{grid.inert=busy;editor.inert=busy;host.classList.toggle('v504-roll-pending',busy);};
 const restore=()=>{roll.value=f.code;name.textContent=f.name+' · '+centerLabel(f.center_id);pending(false);};
 const open=()=>{if(!roll.isConnected||termUI.saving)return;const m=candidates();if(m.length!==1)return;
 if(String(m[0].id)===String(f.id)){restore();return;}if(v504AccountDrafts(f.id)){restore();toast(t('आधी नोंदी जतन करा','Save entries first'),true);return;}
 termUI.farmer=String(m[0].id);$('#compactTermFarmer').value=termUI.farmer;void termLoadSelection();};
 roll.oninput=()=>{clearTimeout(timer);const m=candidates(),same=m.length===1&&String(m[0].id)===String(f.id);pending(!same);name.textContent=same?f.name+' · '+centerLabel(f.center_id):m.length===1?m[0].name+' · '+centerLabel(m[0].center_id):m.length>1?t('सर्व नोंदीतून केंद्र निवडा','Choose centre in All records'):t('रोल तपासा','Check roll');if(m.length===1)timer=setTimeout(open,350);};
 roll.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(timer);open();}if(e.key==='Escape'){clearTimeout(timer);restore();}};
 roll.onblur=()=>{if(candidates().length!==1){clearTimeout(timer);restore();}};
}
function v486Advise(id,query){DairyAIRegister486.advise($('#'+id),query,api);}
function v486OwnerBatch(form,kind){
 if(!form||form.nextElementSibling?.classList.contains('v486-batch-host'))return;
 const host=document.createElement('div');host.className='v486-batch-host';form.after(host);
 const scope=ownerOfflineScope(),milk=kind==='sale',guard=()=>{if(scope!==ownerOfflineScope())throw Error('Account changed');};
 const body=r=>({dispatch_date:r.day,shift:r.shift,milk_type:r.type,buyer:r.person,litres:r.quantity,fat:r.fat,snf:r.snf});
 DairyAIRegister486.batch(host,{scope,kind,day:milk?saleUI.day:state.feedDay,today:dairyDay(),dateRows:state.feedMode==='farmer',people:state.customers.filter(f=>f.active!==false),products:state.products.map(p=>({id:p.id,name:p.product_name,unit:p.unit,price:Number(p.selling_price)})),notify:toast,
 quote:async r=>{guard();let quote=null;if(milk&&Number(r.fat)>0&&Number(r.snf)>0)quote=await post('/api/v2/milk-sales/preview',body(r));const w=await api('/api/v3/register/quantity-warning?'+DairyAIRegister486.qs({kind,day:r.day,quantity:r.quantity,buyer:milk?r.person:null,farmer_id:milk?null:r.person,product_id:milk?null:r.product,milk_type:milk?r.type:null}));return {warning:w.warning,price:quote?money(quote.rate_per_litre)+'/लि. · '+money(quote.amount):null};},
 save:async r=>{guard();if(milk){const b=body(r),p=await post('/api/v2/milk-sales/preview',b);await post('/api/v2/milk-sales',{...b,expected_chart_id:p.chart_id,request_id:r.id});}else{const res=await ownerDurablePost('/api/feed/sales',{customer_id:Number(r.person),sale_date:r.day,items:[{product_id:Number(r.product),quantity:r.quantity,expected_selling_price:String(state.products.find(p=>Number(p.id)===Number(r.product))?.selling_price??0)}],idempotency_key:r.id,auto_notify:true});if(res.error)throw Error(res.error);}},
 refresh:()=>milk?loadMilkSaleHistory():refreshFeedQuick()});
}
async function v486Supply(id){
 const host=$('#v486Supply'),scope=ownerOfflineScope();if(!host)return;
 try{
  const out=await api('/api/v3/register/supply/'+id,'GET',null,{fresh:true});if(!host.isConnected||scope!==ownerOfflineScope())return;
  const current=out.rules.find(r=>r.effective_from<=dairyDay())||{status:'ACTIVE',morning:true,evening:true};
  host.innerHTML='<details class="v486-batch"><summary>'+t('दूध पुरवठा','Milk supply')+'</summary><p class="small-muted">'+t('खाते व बाकी रक्कम कायम राहते. केवळ बाकी नोंदींची मोजणी बदलेल.','Account and dues remain; only expected collection counts change.')+'</p><label>'+t('स्थिती','Status')+'<select id="v486SupplyStatus"><option value="ACTIVE">चालू</option><option value="PAUSED">तात्पुरते बंद</option><option value="LEFT">डेअरी सोडली</option></select></label><label>'+t('लागू तारीख','Effective date')+'<input id="v486SupplyFrom" type="date" value="'+dairyDay()+'"></label><div class="actions"><label><input type="checkbox" id="v486SupplyAM" '+(current.morning?'checked':'')+'> सकाळ</label><label><input type="checkbox" id="v486SupplyPM" '+(current.evening?'checked':'')+'> संध्याकाळ</label></div><button type="button" class="btn outline" id="v486SupplySave">पुरवठा जतन करा</button><small>'+out.rules.map(r=>clean(r.effective_from+' · '+({ACTIVE:'चालू',PAUSED:'तात्पुरते बंद',LEFT:'सोडली'}[r.status]))).join(' / ')+'</small></details>';
  $('#v486SupplyStatus').value=current.status;
  $('#v486SupplySave').onclick=async e=>{const b=e.target;b.disabled=true;try{await put('/api/v3/register/supply/'+id,{effective_from:value('v486SupplyFrom'),status:value('v486SupplyStatus'),morning:check('v486SupplyAM'),evening:check('v486SupplyPM')});toast(t('पुरवठा जतन झाला','Supply status saved'));await v486Supply(id);}catch(ex){alertError(ex);}finally{b.disabled=false;}};
 }catch(e){if(host.isConnected)host.textContent=t('पुरवठा स्थिती उपलब्ध नाही','Supply status unavailable');}
}

async function v486TodayCount(host,kind,request){if(!host)return;try{const out=await request('/api/v3/register/today-counts','GET',null,{fresh:true});if(host.isConnected){host.classList?.add('v513-register-count');host.innerHTML='<span>'+t('आज नोंदी','Today entries')+' <b>'+num(out[kind]??0)+'</b></span>'+(out[kind+'_pending']!=null?'<button type="button" class="v513-count-link" aria-label="'+t('बाकी नोंदी पहा','View pending records')+'">'+t('तपासणी बाकी','Pending')+' <b>'+num(out[kind+'_pending'])+'</b></button>':'');const b=host.querySelector?.('button');if(b)b.onclick=()=>{if(kind==='feed'){if(!v509FeedDiscard())return;state.feedTab=state.session?.role==='OWNER'?'feedReview':'history';v528FeedReview.fromHome=false;state.feedMode='term';feedQuickUI.historyOpen=false;void go('feed');}else if(kind==='sales'){const tab=document.querySelector('[data-action=milkSaleCheck]');if(tab)tab.click();else void milkSaleCheck();}};}}catch(e){if(host.isConnected)host.textContent=t('आजच्या नोंदींची मोजणी उपलब्ध नाही','Today’s entry count unavailable');}}

// v487 unified feed history: selected range controls the register AND sends.
function v487OwnerFeedRegister(args){
 const host=$('#v487FeedBatch'),scope=ownerOfflineScope();if(!host)return;
 DairyAIRegister486.feedRegister(host,{scope,mode:state.feedMode,start:args.start,end:args.end,farmer:args.farmer_id,dateRows:state.feedMode==='farmer',
  people:state.customers.filter(f=>f.active!==false),products:state.products.filter(p=>p.active!==false&&Number(p.selling_price)>0).map(p=>({id:p.id,name:p.product_name,unit:p.unit,price:Number(p.selling_price),available:p.available_quantity,sales_count:p.sales_count})),t,notify:toast,
  quote:r=>api('/api/v3/register/quantity-warning?'+qs({kind:'feed',day:r.day,farmer_id:r.person,product_id:r.product,quantity:r.quantity})),
  save:async r=>{if(scope!==ownerOfflineScope())throw Error('Account changed');const p=state.products.find(x=>Number(x.id)===Number(r.product)),mode=r.payment_mode||'BILL';if(!p||Number(p.selling_price)<=0)throw Error(t('विक्री दर आधी भरा','Set the selling rate first'));const out=await ownerDurablePost('/api/feed/sales',{customer_id:Number(r.person),sale_date:r.day,items:[{product_id:Number(r.product),quantity:r.quantity,expected_selling_price:String(p.selling_price)}],idempotency_key:r.id,payment_mode:mode,received_amount:mode==='BILL'?null:v513LineTotal(r.quantity,p.selling_price),auto_notify:true});if(out.error&&!out.queued)throw Error(out.error);if(out.error)toast(out.error,true);},
  refresh:async()=>{if(scope!==ownerOfflineScope()||!host.isConnected)return;await feedLedgerLoad();if(state.feedMode==='farmer'){$('#feedSearch')?.focus();$('#feedSearch')?.select();}}});
}
async function v487OwnerFeedQueued(args){
 const host=$('#v487FeedQueued'),scope=ownerOfflineScope(),signature=qs(feedLedgerArgs());if(!host)return;
 const rows=await window.DairyAIOwnerOffline.queueList(scope).catch(()=>[]);
 if(!host.isConnected||scope!==ownerOfflineScope()||signature!==qs(feedLedgerArgs()))return;
 const posted=new Set((state.feedRows||[]).map(r=>r.client_request_id).filter(Boolean));const sales=rows.filter(r=>!posted.has(r.id)&&r.path==='/api/feed/sales'&&r.body.sale_date>=args.start&&r.body.sale_date<=args.end&&(!args.farmer_id||Number(r.body.customer_id)===Number(args.farmer_id)));
 host.innerHTML=sales.map(r=>{const f=state.customers.find(c=>Number(c.id)===Number(r.body.customer_id));return `<div class="v487-feed-record"><strong>${clean(f?.name||r.body.customer_id)}<small>${clean(r.body.sale_date)}</small></strong><span>${(r.body.items||[]).map(i=>clean(state.products.find(p=>Number(p.id)===Number(i.product_id))?.product_name||'')+' · '+clean(i.quantity)).join(', ')}</span><small>${r.error?t('तपासा','Review'):t('फोनवर जतन','Saved on phone')}</small>${!r.retry_count&&!r.error&&!r.sync_attempted?v486DeleteButton('local',r.id):''}</div>`;}).join('');
}
function v487FeedRowActions(r,editable){
 if(r.voided)return '';
 const owner=state.session?.role==='OWNER',pending=r.notice_state==='PENDING';
 return (pending?(owner?`<button type="button" class="v487-icon" data-action="feedTab" data-value="feedReview" aria-label="${t('तपासणी','Review')}" title="${t('तपासणी','Review')}">${DairyAIRegister486.icon('send')}</button>`:`<small>${t('संदेश बाकी','Message pending')}</small>`):`<span class="v487-sent" title="${t('संदेश नोंदला','Message recorded')}" aria-label="${t('संदेश नोंदला','Message recorded')}">${DairyAIRegister486.icon('check')}</span>`)+(editable&&pending?v486DeleteButton('feed-pending',r.item_id):'');
}
async function v487DeleteFeed(id){
 if(v525FeedSheet()&&!v517SaleDiscard()||v528FeedDeleting)return;
 const scope=ownerOfflineScope(),row=v528FeedRow(id);
 if(!row||row.notice_state!=='PENDING'||!row.editable)throw Error(t('नोंद अद्ययावत करा','Refresh the entry'));
 v528FeedDeleting=true;
 try{
  try{await post('/api/v3/register/feed/'+row.sale_id+'/delete-pending',{expected_farmer_id:row.farmer_id,expected_sale_total:row.sale_total});}
  catch(e){if(scope!==ownerOfflineScope())return;const status=await api('/api/v3/register/feed/'+row.sale_id+'/status','GET',null,{fresh:true}).catch(()=>null);if(!status?.voided||Number(status.farmer_id)!==Number(row.farmer_id)||Number(status.total)!==Number(row.sale_total))throw e;}
  await v528AfterFeedDelete(row,scope);
 }finally{v528FeedDeleting=false;}
}
let v487FeedSending=false;
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-v487-send-all],[data-v487-send-one]');if(!b||b.disabled)return;
 e.preventDefault();e.stopPropagation();
 if(v487FeedSending||$('#v517SaleEditForm')||document.querySelector('.v487-feed-editor[data-busy=true],.v487-feed-editor [data-save]:disabled'))return;
 const scope=ownerOfflineScope(),args=feedLedgerArgs(),sale_id=Number(b.dataset.v487SendOne)||null;
 if(!sale_id&&!confirm(t('या निवडलेल्या नोंदींचे बाकी संदेश पाठवायचे?','Send pending messages for this selected register?')))return;
 v487FeedSending=true;b.disabled=true;
 void(async()=>{try{const out=await post('/api/v3/register/feed/send',{start:args.start,end:args.end,farmer_id:args.farmer_id,sale_id});if(scope!==ownerOfflineScope())return;toast(out.sent+' '+t('संदेश पाठवण्यासाठी नोंदले','messages queued for delivery'));if(state.page==='feed'&&['history','saleDay'].includes(state.feedTab))await feedLedgerLoad();}catch(ex){alertError(ex);}finally{v487FeedSending=false;b.disabled=false;}})();
},true);

document.addEventListener('keydown',e=>{if(['Enter',' '].includes(e.key)&&e.target.matches('.v509-recent [data-action],.stock-register-table tr[data-action]')){e.preventDefault();e.target.click();}});

// v514: receive new collector records while the owner stays on home or review.
window.setInterval?.(()=>{if(document.hidden||!state.session||navigator.onLine===false||state.reviewBusy||ownerWriteInFlight)return;if(state.page==='home')void ownerSummaryPage(true).catch(()=>{});else if(state.page==='check'&&state.workflowStage!=='TERM'&&!$('#checkRows .review-dirty')&&!document.activeElement?.matches('#checkRows input')){const seq=state.workflowSeq,scope=ownerOfflineScope();void api('/api/v2/owner-summary?'+qs({day:dairyDay()}),'GET',null,{fresh:true}).then(d=>{if(state.page==='check'&&seq===state.workflowSeq&&scope===ownerOfflineScope()&&!state.reviewBusy&&!$('#checkRows .review-dirty')&&!document.activeElement?.matches('#checkRows input')&&(Number(d.pending_review_count)!==Number(state.pendingGlobalCount??state.pendingReviewCount)||(state.v514Combined&&Number(d.pending_sales_global_count)!==v514SalePendingRows.length)))return checkPage(true);}).catch(()=>{});}},15000);

document.addEventListener('keydown',e=>{
 if(e.key.toLowerCase()!=='d'||e.repeat||e.ctrlKey||e.altKey||e.metaKey||e.isComposing||state.page!=='feed'||state.feedTab!=='sales'||v528FeedDeleting||feedQuickUI.busy||$('#dialog')?.open)return;
 const el=e.target;if(el?.isContentEditable||el?.matches('textarea,[type=search],input:not(#feedQuickRoll):not(#feedQuickQty),select'))return;
 if(el?.matches('#feedQuickRoll')&&el.inputMode==='search')return;
 const row=[...$$('#feedQuickHistory .v513-feed-row:not(.v513-feed-head)')].at(-1);
 const del=row?.querySelector('button.v486-delete:not(:disabled)');if(del){e.preventDefault();del.click();}
},true);
