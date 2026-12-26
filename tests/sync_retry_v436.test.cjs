// Real IndexedDB plus actual client queue drain functions, with injected network responses.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {IDBFactory,IDBKeyRange}=require('fake-indexeddb');
const {webcrypto}=require('node:crypto');
const root=path.join(__dirname,'..');
const source=fs.readFileSync(path.join(root,'frontend/ecosystem/collector-fast.js'),'utf8');
const policySource=fs.readFileSync(path.join(root,'frontend/ecosystem/sync-policy.js'),'utf8');
const storeSource=fs.readFileSync(path.join(root,'frontend/ecosystem/collector-offline.js'),'utf8');
function clock(){
 let now=Date.now();
 return {Date:class extends Date{static now(){return now}},advance:ms=>now+=ms};
}
function context(db,c){
 const math=Object.create(Math);math.random=()=>0.5;
 const sb={Date:c.Date,Math:math,indexedDB:db,IDBKeyRange,crypto:webcrypto,Intl,navigator:{onLine:true},console,Promise,Error,
   setTimeout,clearTimeout};
 sb.window=sb;vm.runInNewContext(policySource,sb);vm.runInNewContext(storeSource,sb);
 return {store:sb.DairyAICollectorOffline,policy:{...sb.DairyAISyncPolicy,batchDelay:()=>0}};
}
const scope='1:2:3';
function milk(store,id=1){
 return {key:store.rowKey(scope,'2027-01-01','morning',id),scope,farmer_id:id,collection_date:'2027-01-01',shift:'morning',
   milk_type:'cow',quantity_litres:'8.125',client_request_id:'milk-'+id,operation:'CREATE',status:'QUEUED',
   created_at:'2027-01-01T00:00:00Z',retry_count:12};
}
function feed(id=1){
 return {key:'sale-'+id,scope,payload:{idempotency_key:'sale-'+id,customer_id:id,items:[{product_id:1,quantity:'2'}]},
   status:'QUEUED',created_at:'2027-01-01T00:00:00Z',retry_count:12};
}
function harness(db,c,api){
 const {store,policy}=context(db,c),state={scope,token:'t',authRequired:false,cacheAvailable:true,server:'online',date:'2027-01-01',
   shift:'morning',directory:[],rows:[],queueItems:[],queueMap:new Map(),draftMap:new Map(),feedQueue:[],view:'milk'};
 const frames=[],notices=[];
 // Extract the actual production functions; replace rendering with inert stubs.
 const code=source.slice(source.indexOf(' let feedTimer='),source.indexOf(' async function recoverBackup('));
 const sb={state,store,Date:c.Date,Math,window:{DairyAISyncPolicy:policy},navigator:{onLine:true},demo:false,api,console,
   setTimeout:(cb,ms)=>{if(ms===0){cb();return 1}frames.push(ms);return frames.length+1},clearTimeout:()=>{},
   $:()=>null,updateStats:()=>{},updateOnline:()=>{},renderToday:()=>{},renderRows:()=>{},paintStatus:()=>{},
   notification:(...v)=>notices.push(v),showReceipt:async()=>{},refreshToday:async()=>{},v486CollectorProgress:()=>{},pendingFor:r=>state.queueMap.get(r.id),
   refreshLocal:async()=>{state.queueItems=await store.pending(scope);state.queueMap=new Map(state.queueItems.map(x=>[x.farmer_id,x]));}};
 vm.runInNewContext(code+'\nthis.runMilk=syncQueue;this.runFeed=syncFeedQueue;',sb);
 return {store,state,frames,notices,runMilk:sb.runMilk,runFeed:sb.runFeed};
}
function busy(){return Object.assign(Error('503 should never reach UI'),{status:503,retryAfter:'3'});}

test('classify transient, auth, permanent; legacy recovery and capped retry do not discard',()=>{
 const c=clock(),{policy}=context(new IDBFactory(),c);
 for(const status of [0,408,425,429,500,502,503,504])assert.equal(policy.classify({status}),'retry');
 for(const status of [401,403])assert.equal(policy.classify({status}),'auth');
 for(const status of [400,404,409,422])assert.equal(policy.classify({status}),'review');
 const row={status:'QUEUED',retry_count:1000,client_request_id:'stable'};
 const next=policy.deferred(row,{status:503,retryAfter:'600'});
 assert.equal(next.client_request_id,'stable');assert.equal(next.next_attempt_at-c.Date.now(),600500);
 assert.equal(next.last_error,'');assert.equal(next.retry_exhausted,false);
 const legacy=policy.recover({...row,status:'REVIEW',retry_exhausted:true,error:'old'});
 assert.equal(legacy.status,'QUEUED');assert.equal(legacy.error,null);
 const conflict={status:'REVIEW',last_error:'conflict'};assert.equal(policy.recover(conflict),conflict);
});

test('milk 503 beyond 12 attempts stays quiet, survives restart and confirms same UUID',async()=>{
 const c=clock(),db=new IDBFactory(),requests=[];
 let h=harness(db,c,async(_p,_m,b)=>{requests.push(b.entries[0].client_request_id);throw busy()});
 const row=milk(h.store);
 await h.store.enqueue(row);await h.runMilk();
 const [pending]=await h.store.pending(scope);
 assert.equal(pending.retry_count,13);assert.equal(pending.status,'QUEUED');assert.equal(pending.last_error,'');
 assert.ok(pending.next_attempt_at>c.Date.now());assert.equal(h.state.server,'online');assert.equal(h.notices.length,0);
 await h.runMilk();assert.equal(requests.length,1);
 c.advance(301000);
 h=harness(db,c,async(_p,_m,b)=>{requests.push(b.entries[0].client_request_id);return {results:[{client_request_id:'milk-1',state:'confirmed',record:{id:55,version:1,litres:'8.125'}}]}});
 await h.runMilk();
 assert.deepEqual(requests,['milk-1','milk-1']);assert.equal((await h.store.pending(scope)).length,0);
 assert.equal((await h.store.snapshots(scope,'2027-01-01','morning'))[0].collection_id,55);
});

test('milk invalid 422 requires review; auth pauses without deleting',async()=>{
 const c=clock(),db=new IDBFactory();
 let status=422;
 let h=harness(db,c,async()=>{throw Object.assign(Error('failure'),{status})});
 await h.store.enqueue(milk(h.store));await h.runMilk();
 assert.equal((await h.store.pending(scope))[0].status,'REVIEW');
 status=401;await h.store.enqueue(milk(h.store,2));await h.runMilk();
 assert.equal(h.state.authRequired,true);
 assert.equal((await h.store.pending(scope)).find(r=>r.farmer_id===2).status,'QUEUED');
 h=harness(db,c,async()=>({results:[{client_request_id:'milk-2',state:'confirmed',record:{id:56,version:1,litres:'8.125'}}]}));
 await h.runMilk();
 assert.equal((await h.store.pending(scope)).length,1); // real conflict remains
});

test('feed partial ack and 503 persist only unresolved sales; same key after restart',async()=>{
 const c=clock(),db=new IDBFactory(),requests=[];
 let h=harness(db,c,async(_p,_m,b)=>{requests.push(b.sales.map(x=>x.idempotency_key));return {results:[
   {idempotency_key:'sale-1',state:'confirmed',sale_id:55},
   {idempotency_key:'sale-2',state:'invalid',status_code:503,error:'temporary'}]};});
 await h.store.enqueueFeed(feed(1));await h.store.enqueueFeed(feed(2));await h.runFeed();
 let pending=await h.store.feedPending(scope);
 assert.equal(pending.length,1);assert.equal(pending[0].key,'sale-2');assert.equal(pending[0].status,'QUEUED');
 assert.equal(pending[0].retry_count,13);assert.equal(pending[0].last_error,'');assert.ok(h.frames.length);
 await h.runFeed();assert.equal(requests.length,1);
 c.advance(301000);
 h=harness(db,c,async(_p,_m,b)=>{requests.push(b.sales.map(x=>x.idempotency_key));return {results:[{idempotency_key:'sale-2',state:'confirmed',sale_id:56}]}});
 await h.runFeed();assert.deepEqual(requests.map(x=>Array.from(x)),[['sale-1','sale-2'],['sale-2']]);assert.equal((await h.store.feedPending(scope)).length,0);
});

test('feed missing sale ID is not ack; explicit conflict is review; 503 queue persists',async()=>{
 const c=clock(),db=new IDBFactory();
 let h=harness(db,c,async()=>({results:[{idempotency_key:'sale-1',state:'confirmed'},
   {idempotency_key:'sale-2',state:'conflict',status_code:409,error:'stock conflict'}]}));
 await h.store.enqueueFeed(feed(1));await h.store.enqueueFeed(feed(2));await h.runFeed();
 let pending=await h.store.feedPending(scope);
 assert.equal(pending.length,2);assert.equal(pending.find(r=>r.key==='sale-1').status,'QUEUED');assert.equal(pending.find(r=>r.key==='sale-2').status,'REVIEW');
 c.advance(301000);h=harness(db,c,async()=>{throw busy()});await h.runFeed();
 pending=await h.store.feedPending(scope);assert.equal(pending.length,2);assert.equal(pending.find(r=>r.key==='sale-1').last_error,'');
});

test('milk batch partially acknowledges a later row and retries only the transient item',async()=>{
 const c=clock(),db=new IDBFactory();
 const h=harness(db,c,async()=>({results:[
  {client_request_id:'milk-1',state:'invalid',status_code:503},
  {client_request_id:'milk-2',state:'confirmed',record:{id:56,version:1,litres:'8.125'}}
 ]}));
 await h.store.enqueue(milk(h.store));await h.store.enqueue(milk(h.store,2));await h.runMilk();
 const pending=await h.store.pending(scope);
 assert.equal(pending.length,1);assert.equal(pending[0].client_request_id,'milk-1');assert.equal(pending[0].status,'QUEUED');
 assert.equal(pending[0].last_error,'');assert.ok(pending[0].next_attempt_at>c.Date.now());
});
