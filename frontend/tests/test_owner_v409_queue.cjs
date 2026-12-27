// Exercise actual owner outbox functions with a deterministic store and API.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const source=fs.readFileSync('frontend/app.js','utf8');
const rows=new Map(), requests=[]; let mode='ok';
let clock=Date.now();class Clock extends Date{static now(){return clock}};
const store={withSyncLock:async(_s,run)=>{await run();return true},queueWrite:async(s,r)=>rows.set(r.id,r),findMilk:async()=>null,enqueueMilk:async(s,r)=>{rows.set(r.id,r);return null},queueList:async()=>[...rows.values()],queueRemove:async(s,id)=>rows.delete(id),queueAcknowledgeMany:async(s,acks)=>acks.forEach(x=>rows.delete(x.operation.id))};
const ctx=vm.createContext({t:(m,e)=>e,defaultMilkType:()=> 'cow',qs:o=>new URLSearchParams(o).toString(),Date:Clock,setTimeout:(cb,ms)=>{if(ms<1000)cb();return 1},clearTimeout:()=>{},$:()=>null,window:{DairyAIOwnerOffline:store,DairyAISyncPolicy:{batchDelay:()=>0,summarize:()=>({})}},navigator:{onLine:true},state:{token:'t',session:{},customers:[{id:7,center_id:1,code:'1'}]},ownerOfflineScope:()=> 'scope',ownerQueueStatus:async()=>{},toast:()=>{},api:async(p,m,b)=>{requests.push([p,b]);if(mode==='lost')throw Error('network');if(mode==='busy')throw Object.assign(Error('Busy'),{status:503});if(mode==='auth')throw Object.assign(Error('PIN'),{status:401});if(mode==='reject')throw Object.assign(Error('conflict'),{status:409});if(mode==='invalid')return {};return p.endsWith('/manual/batch')?{results:b.entries.map(e=>({client_request_id:e.client_request_id,state:'confirmed',record:{id:1}}))}:p.endsWith('/bulk')?{sales:b.sales.map((_,i)=>({id:i+1}))}:p.endsWith('/sales')?{sale:{id:1}}:{id:1};}});
require('./v515-fixture-helpers.cjs').attachQuality(ctx);
vm.runInContext(fs.readFileSync('frontend/ecosystem/sync-policy.js','utf8'),ctx);
ctx.window.DairyAISyncPolicy={...ctx.window.DairyAISyncPolicy,batchDelay:()=>0};
require('./v515-fixture-helpers.cjs').attachQuality(ctx);
vm.runInContext('let ownerSyncRunning=false,ownerFlushPromise=null;const ownerSubmitting=new Set();'+source.slice(source.indexOf('let ownerPaused=null'),source.indexOf("window.addEventListener('online',()=>{scheduleOwnerFlush(")),ctx);
(async()=>{
 const milk={roll:'1',center_id:1,client_request_id:'milk-1',quantity_litres:'2',fat:'3.5',snf:'8.5',collection_date:'2026-12-01',shift:'morning'};
 ctx.navigator.onLine=false;
 assert.equal((await ctx.ownerDurablePost('/api/v3/owner/workflow/manual',milk)).queued,true);assert.equal(requests.length,0);assert.equal(rows.get('milk-1').body.expected_farmer_id,7);
 ctx.navigator.onLine=true;mode='lost';await ctx.ownerFlushQueue();assert.equal(rows.size,1);
 assert.ok(rows.get('milk-1').next_attempt_at>clock);
 await ctx.ownerFlushQueue();assert.equal(requests.length,1,'backoff must suppress immediate retries');
 clock+=600000;mode='ok';await ctx.ownerFlushQueue();assert.equal(rows.size,0);assert.equal(requests[0][1].entries[0].client_request_id,requests[1][1].entries[0].client_request_id);
 // 100 pending records are split into seven serial requests; no duplicate IDs.
 requests.length=0;
 ctx.navigator.onLine=false;
 for(let i=0;i<100;i++)await ctx.ownerDurablePost('/api/v3/owner/workflow/manual',{...milk,collection_date:new Date(Date.UTC(2026,0,i+1)).toISOString().slice(0,10),client_request_id:'backlog-'+i});
 assert.equal(rows.size,100);assert.equal(requests.length,0);
 ctx.navigator.onLine=true;await ctx.ownerFlushQueue();
 assert.equal(rows.size,0);
 assert.deepEqual(requests.map(r=>r[1].entries.length),[15,15,15,15,15,15,10]);
 assert.equal(new Set(requests.flatMap(r=>r[1].entries.map(e=>e.client_request_id))).size,100);
 const sale={idempotency_key:'sale-1',customer_id:7};mode='invalid';assert.equal((await ctx.ownerDurablePost('/api/feed/sales',sale)).queued,true);assert.equal(rows.size,1);
 clock+=600000;mode='ok';await ctx.ownerFlushQueue();assert.equal(rows.size,0);
 const bulk={sales:[{idempotency_key:'a'},{idempotency_key:'b'}]};assert.equal((await ctx.ownerDurablePost('/api/feed/sales/bulk',bulk)).queued,false);
 mode='reject';const rejected=await ctx.ownerDurablePost('/api/feed/sales',{idempotency_key:'bad'});assert.equal(rejected.error,'conflict');assert.equal(rows.size,1);
 // Older exhausted retry records silently rejoin the remaining queue.
 ctx.navigator.onLine=false;
 await ctx.ownerDurablePost('/api/feed/sales',{idempotency_key:'retry-13'});
 Object.assign(rows.get('retry-13'),{retry_count:12,error:'retry exhausted',retry_exhausted:true});
 ctx.navigator.onLine=true;mode='busy';await ctx.ownerFlushQueue();
 assert.equal(rows.get('retry-13').retry_count,13);assert.equal(rows.get('retry-13').error,null);
 assert.equal(rows.get('retry-13').body.idempotency_key,'retry-13');
 clock+=600000;mode='auth';await ctx.ownerFlushQueue();
 assert.ok(ctx.ownerSyncPaused());assert.ok(rows.has('retry-13'));
 const beforeAuth=requests.length;await ctx.ownerFlushQueue();assert.equal(requests.length,beforeAuth);
 ctx.state.token='new-token';mode='ok';await ctx.ownerFlushQueue();assert.ok(!rows.has('retry-13'));
 console.log('Owner queue: offline, lost response, stable ID, invalid acknowledgement, bulk and conflict passed');
})().catch(e=>{console.error(e);process.exitCode=1});
