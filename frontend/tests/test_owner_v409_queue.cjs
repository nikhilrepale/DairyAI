// Exercise actual owner outbox functions with a deterministic store and API.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const source=fs.readFileSync('frontend/app.js','utf8');
const rows=new Map(), requests=[]; let mode='ok';
let clock=Date.now();class Clock extends Date{static now(){return clock}};
const store={withSyncLock:async(_s,run)=>{await run();return true},queueWrite:async(s,r)=>rows.set(r.id,r),queueList:async()=>[...rows.values()],queueRemove:async(s,id)=>rows.delete(id),queueAcknowledgeMany:async(s,acks)=>acks.forEach(x=>rows.delete(x.operation.id))};
const ctx=vm.createContext({Date:Clock,setTimeout:(cb,ms)=>{if(ms<1000)cb();return 1},clearTimeout:()=>{},$:()=>null,window:{DairyAIOwnerOffline:store},navigator:{onLine:true},state:{token:'t',session:{},customers:[{id:7,center_id:1,code:'1'}]},ownerOfflineScope:()=> 'scope',ownerQueueStatus:async()=>{},toast:()=>{},api:async(p,m,b)=>{requests.push([p,b]);if(mode==='lost')throw Error('network');if(mode==='reject')throw Object.assign(Error('conflict'),{status:409});if(mode==='invalid')return {};return p.endsWith('/manual/batch')?{results:b.entries.map(e=>({client_request_id:e.client_request_id,state:'confirmed',record:{id:1}}))}:p.endsWith('/bulk')?{sales:b.sales.map((_,i)=>({id:i+1}))}:p.endsWith('/sales')?{sale:{id:1}}:{id:1};}});
vm.runInContext('let ownerSyncRunning=false,ownerFlushPromise=null;const ownerSubmitting=new Set();'+source.slice(source.indexOf('function ownerWriteAcknowledged('),source.indexOf("window.addEventListener('online',()=>{void ownerFlushQueue()")),ctx);
(async()=>{
 const milk={roll:'1',center_id:1,client_request_id:'milk-1',quantity_litres:'2'};
 ctx.navigator.onLine=false;
 assert.equal((await ctx.ownerDurablePost('/api/v3/owner/workflow/manual',milk)).queued,true);assert.equal(requests.length,0);assert.equal(rows.get('milk-1').body.expected_farmer_id,7);
 ctx.navigator.onLine=true;mode='lost';await ctx.ownerFlushQueue();assert.equal(rows.size,1);
 assert.ok(rows.get('milk-1').next_attempt_at>clock);
 await ctx.ownerFlushQueue();assert.equal(requests.length,1,'backoff must suppress immediate retries');
 clock+=600000;mode='ok';await ctx.ownerFlushQueue();assert.equal(rows.size,0);assert.equal(requests[0][1].entries[0].client_request_id,requests[1][1].entries[0].client_request_id);
 // 100 pending records are split into seven serial requests; no duplicate IDs.
 requests.length=0;
 ctx.navigator.onLine=false;
 for(let i=0;i<100;i++)await ctx.ownerDurablePost('/api/v3/owner/workflow/manual',{...milk,client_request_id:'backlog-'+i});
 assert.equal(rows.size,100);assert.equal(requests.length,0);
 ctx.navigator.onLine=true;await ctx.ownerFlushQueue();
 assert.equal(rows.size,0);
 assert.deepEqual(requests.map(r=>r[1].entries.length),[15,15,15,15,15,15,10]);
 assert.equal(new Set(requests.flatMap(r=>r[1].entries.map(e=>e.client_request_id))).size,100);
 const sale={idempotency_key:'sale-1',customer_id:7};mode='invalid';assert.equal((await ctx.ownerDurablePost('/api/feed/sales',sale)).queued,true);assert.equal(rows.size,1);
 clock+=600000;mode='ok';await ctx.ownerFlushQueue();assert.equal(rows.size,0);
 const bulk={sales:[{idempotency_key:'a'},{idempotency_key:'b'}]};assert.equal((await ctx.ownerDurablePost('/api/feed/sales/bulk',bulk)).queued,false);
 mode='reject';const rejected=await ctx.ownerDurablePost('/api/feed/sales',{idempotency_key:'bad'});assert.equal(rejected.error,'conflict');assert.equal(rows.size,1);
 console.log('Owner queue: offline, lost response, stable ID, invalid acknowledgement, bulk and conflict passed');
})().catch(e=>{console.error(e);process.exitCode=1});
