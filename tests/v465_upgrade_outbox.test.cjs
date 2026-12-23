/* npm install --no-save fake-indexeddb
   DAIRYAI_PREVIOUS_SOURCES=/path/v458:/path/v459:/path/v464 node --test tests/v465_upgrade_outbox.test.cjs */
'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {IDBFactory,IDBKeyRange}=require('fake-indexeddb');
const {webcrypto,randomUUID}=require('node:crypto');
const root=path.resolve(__dirname,'..');
const sources=(process.env.DAIRYAI_PREVIOUS_SOURCES||'').split(path.delimiter).filter(Boolean);
function stores(source,db){
 const c={indexedDB:db,IDBKeyRange,TextEncoder,Date,crypto:webcrypto,navigator:{},console,setTimeout,clearTimeout,setInterval,clearInterval};
 c.window=c;
 for(const p of ['frontend/owner-offline.js','frontend/ecosystem/collector-offline.js','frontend/ecosystem/sync-policy.js'])
  vm.runInNewContext(fs.readFileSync(path.join(source,p),'utf8'),c);
 return {owner:c.DairyAIOwnerOffline,collector:c.DairyAICollectorOffline,policy:c.DairyAISyncPolicy};
}
const ownerScope='d1:u2:rOWNER:device:fixture',collectorScope='1:3:4',day='2026-11-14';
for(const source of sources.length?sources:[root])test('reopen actual old stores without rewriting saved payloads: '+path.basename(source),async()=>{
 const db=new IDBFactory(),old=stores(source,db);
 const milk={id:randomUUID(),path:'/api/v3/owner/workflow/manual',at:1,body:{
  expected_farmer_id:10,center_id:4,roll:'101',milk_type:'cow',collection_date:day,shift:'morning',
  quantity_litres:'8.125',fat:'3.525',snf:'8.625'}};
 milk.body.client_request_id=milk.id;
 const draft={key:'draft-key',farmer_id:11,litres:'5.125',fat:'3.5',snf:'8.5'};
 const feed={id:randomUUID(),path:'/api/feed/sales',at:2,body:{customer_id:10,sale_date:day,items:[{product_id:2,quantity:'2.125'}]}};
 feed.body.idempotency_key=feed.id;
 await old.owner.queueWrite(ownerScope,milk);await old.owner.queueWrite(ownerScope,feed);
 await old.owner.draftWrite(ownerScope,draft.key,draft);
 await old.owner.queueWrite('other',feed);
 const col={key:old.collector.rowKey(collectorScope,day,'morning',10),scope:collectorScope,farmer_id:10,
  collection_date:day,shift:'morning',milk_type:'cow',quantity_litres:'8.125',operation:'CORRECT',
  collection_id:123,expected_version:2,client_request_id:randomUUID(),status:'QUEUED',sync_attempted:true,sync_protocol:429};
 const colDraft={...col,key:old.collector.rowKey(collectorScope,day,'evening',11),farmer_id:11,shift:'evening',status:'DRAFT'};
 const colFeed={key:randomUUID(),scope:collectorScope,status:'QUEUED',payload:{customer_id:10,sale_date:day,items:[{product_id:2,quantity:'2'}]}};
 colFeed.payload.idempotency_key=colFeed.key;
 await old.collector.enqueue(col);await old.collector.put('drafts',colDraft);await old.collector.enqueueFeed(colFeed);
 await old.collector.enqueueFeed({...colFeed,key:'other-sale',scope:'9:9:9'});
 const current=stores(root,db);
 const before=await current.owner.recoverySnapshot(ownerScope),cb=await current.collector.recoverySnapshot(collectorScope);
 assert.equal(before.queue.length,2);assert.equal(before.drafts.length,1);
 assert.equal(cb.queue.length,1);assert.equal(cb.drafts.length,1);assert.equal(cb.feed.length,1);
 assert.deepEqual(before.queue.find(r=>r.id===milk.id).body,milk.body);assert.deepEqual(cb.feed[0].payload,colFeed.payload);
 const wire=current.policy.ownerWire(before.queue.find(r=>r.id===milk.id));assert.equal(wire.payload_schema_version,1);
 assert.equal(wire.client_request_id,milk.id);assert.equal(wire.quantity_litres,'8.125');assert.equal(wire.input_precision,undefined);
 assert.deepEqual((await current.owner.queueList(ownerScope))[0].body,milk.body);
 await current.owner.clearScope(ownerScope); // read-cache invalidation is not outbox deletion
 assert.equal((await current.owner.queueList(ownerScope)).length,2);
 assert.equal((await current.owner.draftList(ownerScope)).length,1);
 // Atomic acknowledgement after server confirmation; never touch the other account.
 await current.owner.queueAcknowledgeMany(ownerScope,[{operation:before.queue.find(r=>r.id===milk.id),record:{id:456,version:1,farmer_id:10,date:day,shift:'morning',milk_type:'cow'}}]);
 assert.equal((await current.owner.queueList(ownerScope)).length,1);
 assert.equal((await current.owner.queueList('other')).length,1);
 assert.equal((await current.collector.pending(collectorScope))[0].expected_version,2);
 assert.equal((await current.collector.feedPending('9:9:9')).length,1);
});
test('422 split isolates one invalid item without replaying on ambiguous network failure',async()=>{
 const {policy}=stores(root,new IDBFactory()),ids=['one','bad','three'],calls=[];
 const entries=ids.map(client_request_id=>({client_request_id}));
 const result=await policy.isolate422(async rows=>{calls.push(rows.map(x=>x.client_request_id));if(rows.some(x=>x.client_request_id==='bad'))throw Object.assign(Error('bad'),{status:422});return {results:rows.map(r=>({...r,state:'confirmed',record:{id:10}}))}},entries,'client_request_id');
 assert.deepEqual(Array.from(result.results,r=>r.state),['confirmed','invalid','confirmed']);
 assert.equal(entries[1].client_request_id,'bad');let attempts=0;
 await assert.rejects(policy.isolate422(async()=>{attempts++;throw Object.assign(Error('503'),{status:503})},entries,'client_request_id'));
 assert.equal(attempts,1);
 const unknown={payload_schema_version:17,path:'/api/v3/owner/workflow/manual',body:{client_request_id:'keep'}};
 assert.equal(policy.supported(unknown),false);assert.throws(()=>policy.ownerWire(unknown));assert.equal(unknown.body.client_request_id,'keep');
});
test('collector IDB v1 to v2 upgrade preserves both drafts and pending operations',async()=>{
 const db=new IDBFactory(),key=collectorScope+'|'+day+'|morning|10';
 const pending={key,scope:collectorScope,client_request_id:'legacy-id',quantity_litres:'6.125',status:'QUEUED'};
 await new Promise((resolve,reject)=>{
   const req=db.open('dairyai-collector-offline-v312',1);
   req.onupgradeneeded=()=>{
     for(const name of ['meta','snapshots','drafts','pending'])req.result.createObjectStore(name,{keyPath:'key'});
     req.transaction.objectStore('pending').put(pending);
     req.transaction.objectStore('drafts').put({...pending,status:'DRAFT'});
   };
   req.onsuccess=()=>{req.result.close();resolve();};req.onerror=()=>reject(req.error);
 });
 const cur=stores(root,db).collector;
 assert.deepEqual(await cur.pending(collectorScope),[pending]);
 assert.equal((await cur.allDrafts(collectorScope))[0].quantity_litres,'6.125');
 assert.equal((await cur.feedPending(collectorScope)).length,0);
});
