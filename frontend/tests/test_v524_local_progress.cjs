'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require('jsdom');
const source=fs.readFileSync(require.resolve('../ecosystem/register-v486.js'),'utf8');
const day='2026-12-28',scope='owner:fixture';
const slot=f=>({farmer_id:f,date:day,shift:'morning',center_id:2,name:'Farmer '+f,code:String(f)});
const params={start:day,end:day,shift:'morning',center_id:2};
const base={entry_count:1,total_litres:5,remaining:3,projection:{records:[{...slot(1),source:'v3',id:11,milk_type:'cow',litres:5,version:1,request_id:'server'}],expected_slots:[1,2,3,4,5].map(slot),filled_slots:[slot(1)],skipped_slots:[slot(5)]}};
const body=(fid,quantity=7)=>({expected_farmer_id:fid,center_id:2,collection_date:day,shift:'morning',milk_type:'cow',quantity_litres:quantity});
const queue=(id,fid,qty)=>({id,body:body(fid,qty)});
const setup=()=>{const dom=new JSDOM('<div id="progress"></div>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true});dom.window.eval(source);return {dom,w:dom.window,host:dom.window.document.querySelector('#progress'),R:dom.window.DairyAIRegister486};};
test('daily projection merges pending and acknowledged rows once, scopes by centre and shift, excludes conflicts',()=>{
 const {dom,R}=setup();try{
  const changes={queue:[queue('new',2,7),queue('duplicate',1,99),{...queue('rejected',3,88),status:'REVIEW'},{...queue('wrong-shift',4,99),body:{...body(4,99),shift:'evening'}},{...queue('wrong-centre',4,100),body:{...body(4,100),center_id:9}}],
  receipts:[{savedAt:20,operation:{id:'new',body:body(2,7)},record:{id:22,version:1,litres:7}},{savedAt:9,operation:{id:'old',body:body(3,99)},record:{id:33,version:1,litres:99}}]};
  let out=R.projectProgress(base,changes,params,10);assert.equal(out.entry_count,2);assert.equal(out.total_litres,12);assert.equal(out.remaining,2);assert.equal(out.no_milk,1);
  const corrected={id:'correct',body:{...body(1,9),operation:'CORRECT',collection_id:11,expected_version:1}};
  out=R.projectProgress(base,{queue:[corrected]},params,10);assert.equal(out.entry_count,1);assert.equal(out.total_litres,9);
  out=R.projectProgress(base,{queue:[]},params,10);assert.equal(out.total_litres,5);
  const legacy={...base,projection:{...base.projection,records:[{...slot(1),source:'legacy',id:11,milk_type:null,litres:5}]}};
  out=R.projectProgress(legacy,{queue:[queue('same-legacy',1,99)]},params);assert.equal(out.entry_count,1);assert.equal(out.total_litres,5);
 }finally{dom.window.close();}
});
for(const width of [390,1440])test('register '+width+'px: counts update after durable save, ACK and deletion without entry GETs',async()=>{
 const {dom,w,host,R}=setup();try{
  Object.defineProperty(w,'innerWidth',{value:width});
  let calls=0,changes={queue:[],receipts:[]};const disk=new Map();
  const opts={params,local:{scope,read:async k=>disk.get(k),write:async(k,v)=>disk.set(k,v),changes:async()=>changes},api:async path=>{calls++;assert.match(path,/projection=true/);return base;},notify(){},jump(){}};
  const values=()=>[...host.querySelectorAll('b')].map(b=>b.textContent);
  await R.progress(host,opts);assert.equal(calls,1);assert.deepEqual(values(),['1','3 ›','5.0']);
  changes.queue=[queue('new',2,7)];await R.progress(host,opts);assert.deepEqual(values(),['2','2 ›','12.0']);assert.equal(calls,1);
  changes={queue:[],receipts:[{savedAt:Date.now(),operation:{id:'new',body:body(2)},record:{id:22,version:1,litres:7}}]};
  await R.progress(host,opts);assert.deepEqual(values(),['2','2 ›','12.0']);assert.equal(calls,1);
  // An unsent local entry is removed from the durable queue.
  changes.queue=[queue('third',3,8)];await R.progress(host,opts);assert.deepEqual(values(),['3','1 ›','20.0']);
  changes.queue=[];await R.progress(host,opts);assert.deepEqual(values(),['2','2 ›','12.0']);assert.equal(calls,1);
  host.querySelector('button').click();assert.match(w.document.querySelector('.v486-dialog').textContent,/Farmer 3/);assert.equal(calls,1);
 }finally{dom.window.close();}
});
test('cold offline: no invented totals, retries throttled, stale scope is not displayed',async()=>{
 const {dom,host,R}=setup();try{let calls=0;
 const opts={params,local:{scope,read:async()=>null,write:async()=>{},changes:async()=>({queue:[queue('new',2,7)]})},api:async()=>{calls++;throw Error('offline');}};
 await R.progress(host,opts);await R.progress(host,opts);assert.equal(calls,1);
 assert.deepEqual([...host.querySelectorAll('b')].map(b=>b.textContent),['—','—','—']);assert.ok(host.querySelector('button').disabled);
 }finally{dom.window.close();}
});
test('server-deleted row does not reappear from an older cached acknowledgement; newer undo version wins',()=>{
 const {dom,R}=setup();try{
  const tombstone={deleted_id:11,version:1,savedAt:20};
  const out=R.projectProgress(base,{deletes:[tombstone]},params,10);
  assert.equal(out.entry_count,0);assert.equal(out.total_litres,0);assert.equal(out.remaining,4);
  const reverted={...base,projection:{...base.projection,records:[{...base.projection.records[0],version:3}]}};
  assert.equal(R.projectProgress(reverted,{deletes:[tombstone]},params,10).entry_count,1);
 }finally{dom.window.close();}
});
test('durable owner progress receipts survive billing receipt retirement, reload and separate scope',async()=>{
 const {IDBFactory,IDBKeyRange}=require('fake-indexeddb'),vm=require('node:vm');
 const file=fs.readFileSync(require.resolve('../owner-offline.js'),'utf8'),indexedDB=new IDBFactory();
 const open=()=>{const window={indexedDB};vm.runInNewContext(file,{window,indexedDB,IDBKeyRange,TextEncoder,Date,Math,Promise});return window.DairyAIOwnerOffline;};
 const o=open(),operation={...queue('new',2,7),path:'/api/v3/owner/workflow/manual',at:1};
 await o.queueWrite(scope,operation);
 await o.queueAcknowledgeMany(scope,[{operation,record:{id:22,farmer_id:2,date:day,shift:'morning',milk_type:'cow',litres:7,version:1}}]);
 await o.ackRetire(scope,['new']);const after=open();
 const state=await after.queueAndAcks(scope,true,day);
 assert.equal(state.queue.length,0);assert.equal(state.receipts.length,1);
 assert.equal((await after.queueAndAcks('another',true,day)).receipts.length,0);
 assert.equal((await after.queueAndAcks(scope,true,'2026-12-27')).receipts.length,0);
 await after.progressDelete(scope,22,1);
 assert.equal((await after.queueAndAcks(scope,true,day)).deletes[0].deleted_id,22);
});

test('v525: five completed days, cross-shift reactivation, local delete and centre isolation',()=>{
 const {dom,R}=setup();
 try{
  const prior={...slot(1),date:'2026-12-23',source:'v3',id:101,milk_type:'cow',litres:5,version:1};
  const stale={...slot(2),date:'2026-12-22',source:'v3',id:102,milk_type:'cow',litres:9,version:1};
  const snap={projection:{records:[],expected_slots:[slot(1),slot(3),slot(5)],filled_slots:[],skipped_slots:[slot(5)],scheduled_slots:[1,2,3,4,5].map(slot),grace_farmer_ids:[3],supply_records:[prior,stale],all_skipped_slots:[slot(5)]}};
  let out=R.projectProgress(snap,{},params,10);assert.equal(out.expected,3);assert.deepEqual(Array.from(out.missing,r=>r.farmer_id),[1,3]);
  const returning={id:'return',body:{...body(2),shift:'evening'}};
  out=R.projectProgress(snap,{queue:[returning,{id:'wrong',body:{...body(4),center_id:99}}]},params,10);
  assert.equal(out.entry_count,0);assert.equal(out.expected,4);assert.deepEqual(Array.from(out.missing,r=>r.farmer_id),[1,2,3]);
  out=R.projectProgress(snap,{deletes:[{deleted_id:101,version:1,savedAt:20}]},params,10);
  assert.deepEqual(Array.from(out.missing,r=>r.farmer_id),[3]);
  out=R.projectProgress(snap,{receipts:[{savedAt:20,operation:{id:'prior',body:{...body(4),collection_date:'2026-12-24'}},record:{id:104,version:1,litres:7}}]},params,10);
  assert.deepEqual(Array.from(out.missing,r=>r.farmer_id),[1,3,4]);
 }finally{dom.window.close();}
});
