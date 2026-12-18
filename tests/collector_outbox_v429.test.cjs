/* Run with npm install --no-save fake-indexeddb, then node --test. */
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const {IDBFactory, IDBKeyRange}=require('fake-indexeddb');
const {webcrypto}=require('node:crypto');
const script=fs.readFileSync(require('node:path').join(__dirname,'../frontend/ecosystem/collector-offline.js'),'utf8');
function context(indexedDB){
 const sandbox={indexedDB,IDBKeyRange,crypto:webcrypto,navigator:{},console,setTimeout,Promise,Date,Error,Math,Intl};
 sandbox.window=sandbox;vm.runInNewContext(script,sandbox);
 return sandbox.DairyAICollectorOffline;
}
const day='2026-12-18',scope='1:2:3';
function row(store,overrides={}){
 return {key:store.rowKey(scope,day,'morning',1),scope,farmer_id:1,collection_date:day,shift:'morning',
 milk_type:'cow',quantity_litres:'8.100',client_request_id:'uuid-1',status:'QUEUED',updated_at:new Date().toISOString(),...overrides};
}
test('durable pending row survives a new JS context; queue and draft are atomic',async()=>{
 const db=new IDBFactory(),a=context(db),b=context(db),r=row(a);
 await a.put('drafts',{...r,status:'DRAFT'});await a.enqueue(r);
 assert.equal((await b.drafts(scope,day,'morning')).length,0);
 assert.equal((await b.pending(scope)).length,1);
 assert.equal((await b.pending('9:9:9')).length,0);
 const marked=await a.markAttempt(scope,[r]);assert.equal(marked[0].retry_count,1);
 await assert.rejects(b.enqueue({...r,quantity_litres:'9'}));
 assert.equal((await b.pending(scope))[0].quantity_litres,'8.100');
 assert.equal(await b.acknowledge(scope,r,{id:1,collection_id:77,version:1,litres:'8.100',status:'RECEIVED'}),true);
 assert.equal((await a.pending(scope)).length,0);
 assert.equal((await a.snapshots(scope,day,'morning'))[0].collection_id,77);
});
test('two tabs cannot concurrently acquire fallback lease',async()=>{
 const db=new IDBFactory(),a=context(db),b=context(db);let release,entered;
 const waiting=new Promise(r=>entered=r);
 const first=a.withSyncLock(scope,async()=>{entered();await new Promise(r=>release=r);return true;});
 await waiting;
 assert.equal(await b.withSyncLock(scope,async()=>{throw Error('overlap')}),false);
 release();assert.equal(await first,true);
 assert.equal(await b.withSyncLock(scope,async()=>true),true);
});
test('stale acknowledgement cannot regress a newer cached collection',async()=>{
 const a=context(new IDBFactory()),r=row(a);
 await a.enqueue(r);
 await a.saveRows(scope,day,'morning',[{id:1,collection_id:77,version:3,litres:'10.000',status:'PRICED'}]);
 await a.acknowledge(scope,r,{id:1,collection_id:77,version:1,litres:'8.100',status:'RECEIVED'});
 assert.equal((await a.snapshots(scope,day,'morning'))[0].version,3);
});
test('missing IndexedDB rejects rather than claiming persistence',async()=>{
 const a=context(null);await assert.rejects(a.enqueue(row(a)));
});
