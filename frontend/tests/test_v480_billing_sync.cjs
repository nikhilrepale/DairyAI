'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8'),extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const incomplete={key:'10|2026-12-22|morning|cow',id:'draft10',farmer_id:10,center_id:4,roll:'1',date:'2026-12-22',shift:'morning',milk_type:'cow',litres:'10',fat:'',snf:''};
const complete={...incomplete,key:'11|2026-12-22|morning|cow',id:'valid11',farmer_id:11,fat:'3.5',snf:'8.5'};
const milk='/api/v3/owner/workflow/manual',feed='/api/feed/sales',end='2026-12-23';
const op=(date,id='milk')=>({id,at:1,path:milk,body:{collection_date:date,expected_farmer_id:10,center_id:4,roll:'1',shift:'morning',milk_type:'cow',quantity_litres:'10',fat:'3.5',snf:'8.5',client_request_id:id}});
const plain=x=>JSON.parse(JSON.stringify(x));
test('billing cutoff: unfinished draft blocks current bill, receipts and future data do not; unknown or mixed dates block safely',()=>{
 const c=vm.createContext({state:{}});vm.runInContext(extract('function ownerPendingForBilling','async function ownerBillingReadiness'),c);
 const snapshot={queue:[op('2026-12-24','future'),op('2026-12-12','earlier'),{id:'mixed',path:feed+'/bulk',body:{sales:[{sale_date:'2026-12-24'},{sale_date:'2026-12-23'}]}},{id:'unknown',path:feed,body:{}}],drafts:[incomplete,{...complete,date:'2026-12-24'}],receipts:[op('2026-12-12','receipt')],archives:[incomplete]};
 const result=c.ownerPendingForBilling(snapshot,end);
 assert.deepEqual(plain(result.queue.map(x=>x.id)),['earlier','mixed','unknown']);
 assert.deepEqual(plain(result.drafts),[incomplete]);assert.equal(c.ownerPendingCount(result),4);
 assert.equal(c.ownerPendingCount(c.ownerPendingForBilling({...snapshot,queue:[snapshot.queue[0]],drafts:[snapshot.drafts[1]]},end)),0);
 c.state.quickDraft={scope:'owner',day:end,roll:'1',litres:'10',fat:'',snf:''};assert.equal(c.ownerPendingCount(c.ownerPendingForBilling(c.ownerIncludeQuickDraft({queue:[],drafts:[]},'owner'),end)),1);
 assert.equal(c.ownerPendingCount(c.ownerPendingForBilling(c.ownerIncludeQuickDraft({queue:[],drafts:[]},'different'),end)),0);
});
test('a partial draft does not block saving another complete entry; no quality invention',()=>{
 const c=vm.createContext({state:{ledgerStart:'2026-12-21',ledgerEnd:'2026-12-31'},dairyDay:()=>end,navigator:{onLine:true},termUI:{drafts:new Map([[incomplete.key,incomplete],[complete.key,complete]]),errors:new Map(),queued:new Map(),acks:new Map(),locked:[],masterById:new Map([[10,{id:10,center_id:4,code:'1'}],[11,{id:11,center_id:4,code:'1'}]])}});
 vm.runInContext(extract('function termRangeLocked','// Match names and rolls locally')+extract('function termEligibleDrafts','function termUpdateShiftProgress'),c);
 assert.deepEqual(plain(c.termEligibleDrafts()),[complete]);assert.equal(c.termDraftComplete(incomplete),false);
 assert.equal(c.termDraftComplete({...complete,litres:'0',record_id:7}),true);
});
test('retry scheduling: postponed milk/feed do not block other milk; feed retains order',()=>{
 const c=vm.createContext({});vm.runInContext(extract('function ownerDrainCandidates','async function flushOwnerQueueOnce'),c);
 const f1={id:'feed1',path:feed,next_attempt_at:500},f2={id:'feed2',path:feed};
 const m1={...op(end,'milk1'),next_attempt_at:800},m2=op(end,'milk2');
 assert.deepEqual(plain(c.ownerDrainCandidates([f1,m1,f2,m2],200).map(x=>x.id)),['milk2']);
 assert.equal(c.ownerNextDrain([f1,m1,f2]),500);
 assert.deepEqual(plain(c.ownerDrainCandidates([f1,m1,f2,m2],500).map(x=>x.id)),['feed1','milk2']);
});
test('finalize opens the exact blocker and cannot post until it is resolved; checks again after confirmation',async()=>{
 let snapshot={queue:[],drafts:[incomplete],archives:[]},scope='owner',calls=[],opened=[],onConfirm=()=>true;
 const state={start:'2026-12-21',end,token:'token',billing:{}};
 const ctx=vm.createContext({state,navigator:{onLine:true},window:{DairyAIOwnerOffline:{pendingSnapshot:async()=>snapshot}},ownerOfflineScope:()=>scope,termUI:{scope:'owner',writes:new Map(),errors:new Map()},t:(a,b)=>b,money:v=>String(v||0),openOwnerPending:async e=>opened.push(e),dairyDay:()=>end,termFor:()=>({start:'2026-12-21',end:'2026-12-31'}),billingNextDate:()=> '2026-12-24',confirm:()=>onConfirm(),post:async(p,b)=>{calls.push([p,b]);return {}},toast(){},go:async()=>{}});
 vm.runInContext(extract('function ownerPendingForBilling','function ownerPendingLabel')+extract('async function finalizeBills','async function acceptPlatformFees'),ctx);
 await ctx.finalizeBills();assert.deepEqual(opened,[end]);assert.equal(calls.length,0);
 snapshot={queue:[op('2026-12-24','future')],drafts:[],archives:[incomplete]};
 onConfirm=()=>{snapshot={...snapshot,drafts:[complete]};return true};await ctx.finalizeBills();assert.equal(calls.length,0);
 snapshot.drafts=[];onConfirm=()=>true;await ctx.finalizeBills();
 assert.deepEqual(plain(calls),[['/api/v2/billing/finalize',{start:'2026-12-21',end,early_close:true}]]);
 ctx.termUI.errors.set('failed-write',true);await assert.rejects(ctx.finalizeBills(),/could not be saved/);
 ctx.termUI.errors.clear();ctx.window.DairyAIOwnerOffline.pendingSnapshot=async()=>{scope='other';return snapshot};
 await assert.rejects(ctx.finalizeBills(),/Account changed/);assert.equal(calls.length,1);
});
test('upgrade old IndexedDB stores, atomically preserve exact draft, replay same IDs, restore safely, retain receipts', {skip:!process.env.DAIRYAI_PREVIOUS_FRONTENDS},async()=>{
 const {IDBFactory,IDBKeyRange}=require('fake-indexeddb');
 for(const dir of process.env.DAIRYAI_PREVIOUS_FRONTENDS.split(path.delimiter)){
  const indexedDB=new IDBFactory(),scope='owner',other='other';
  const load=file=>{const window={indexedDB};vm.runInNewContext(fs.readFileSync(file,'utf8'),{window,indexedDB,IDBKeyRange,TextEncoder,Date,Math,Promise});return window.DairyAIOwnerOffline;};
  const old=load(path.join(dir,'owner-offline.js'));
  await old.draftWrite(scope,incomplete.key,incomplete);await old.draftWrite(other,incomplete.key,{...incomplete,id:'other'});
  const queued=op(end,'lost-ack');await old.queueWrite(scope,queued);
  if(old.queueAcknowledgeMany)await old.queueAcknowledgeMany(scope,[{operation:op('2026-12-12','receipt'),record:{id:70,farmer_id:9,date:'2026-12-12',shift:'morning',milk_type:'cow'}}]);
  const fresh=load(path.join(__dirname,'../owner-offline.js'));
  const before=await fresh.recoverySnapshot(scope);assert.deepEqual(plain(before.drafts[0].draft),incomplete);assert.equal(before.queue[0].id,queued.id);
  assert.equal(await fresh.archivePending(scope,'draft',{...incomplete,fat:'4.0'}),false);
  assert.equal(await fresh.archivePending(scope,'outbox',before.queue[0]),false,'unacknowledged valid submission cannot be set aside');
  assert.equal(await fresh.archivePending(scope,'draft',incomplete),true);
  let after=await fresh.recoverySnapshot(scope);
  assert.equal(after.drafts.length,0);assert.deepEqual(plain(after.archives[0].source.draft),incomplete);
  assert.deepEqual(plain(after.receipts),plain(before.receipts));assert.deepEqual(plain(after.queue),plain(before.queue));
  const archiveKey=after.archives[0].key;
  await fresh.draftWrite(scope,incomplete.key,{...incomplete,litres:'11'});
  assert.equal(await fresh.restoreDraft(scope,archiveKey),false,'no overwrite of new typing');
  await fresh.draftWrite(scope,incomplete.key,null);
  await assert.rejects(fresh.restoreDraft(other,archiveKey),/Invalid recovery/);
  assert.equal(await fresh.restoreDraft(scope,archiveKey),true);assert.deepEqual(plain(await fresh.draftList(scope)),[incomplete]);
  const conflict={...before.queue[0],error:'version conflict'};await fresh.queueWrite(scope,conflict);
  assert.equal(await fresh.retryPending(scope,{...conflict,error:'stale'}),false);
  assert.equal(await fresh.retryPending(scope,conflict),true);
  assert.equal((await fresh.queueList(scope))[0].id,queued.id);
  await fresh.queueAcknowledgeMany(scope,[{operation:queued,record:{id:101,farmer_id:10,date:end,shift:'morning',milk_type:'cow'}}]);
  assert.equal((await fresh.queueList(scope)).length,0);
  assert.equal((await fresh.draftList(other))[0].id,'other');
  after=await fresh.recoverySnapshot(scope);assert.equal(after.receipts.some(r=>r.operation.id===queued.id),true);
 }
});
