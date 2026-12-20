/* npm install --no-save fake-indexeddb; node --test tests/owner_cache_v434.test.cjs */
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {IDBFactory,IDBKeyRange}=require('fake-indexeddb');
const {webcrypto}=require('node:crypto');
const source=fs.readFileSync('frontend/owner-offline.js','utf8');
function setup(indexedDB=new IDBFactory()){
 const window={indexedDB};
 vm.runInNewContext(source,{window,indexedDB,IDBKeyRange,TextEncoder,crypto:webcrypto,Date,setInterval,clearInterval});
 return window.DairyAIOwnerOffline;
}
test('milk batch retains masters and marks mutable snapshots dirty; late GET cannot restore freshness',async()=>{
 const s=setup(),scope='d1:u2:rOWNER:device:x',other='d2:u3:rOWNER:device:z';
 const master='/api/customers',term='/api/v3/owner/term-ledger/milk?start=2026-12-18&end=2026-12-18';
 await s.put(scope,master,[{id:1}]);await s.put(scope,term,{rows:[]});await s.put(other,term,{rows:[{id:9}]});
 const generation=await s.revision(scope);
 await s.invalidateWrite(scope,'/api/v3/owner/workflow/manual/batch');
 assert.equal((await s.getSnapshot(scope,master)).dirty,false);
 assert.equal((await s.getSnapshot(scope,term)).dirty,true);
 assert.equal((await s.getSnapshot(other,term)).dirty,false);
 assert.equal(await s.put(scope,term,{rows:[{id:77}]},generation),false);
 assert.equal((await s.get(scope,term)).rows.length,0);
 await s.invalidateWrite(scope,'/api/v3/owner/workflow/pending-confirm');
 assert.equal((await s.getSnapshot(scope,master)).dirty,true,'customer list includes financial balances');
 const rev=await s.revision(scope);assert.equal(await s.put(scope,term,{rows:[{id:2}]},rev),true);
 assert.equal((await s.getSnapshot(scope,term)).dirty,false);
});
test('durable acknowledgement and queue removal are atomic and survive reopening',async()=>{
 const database=new IDBFactory(),s=setup(database),scope='one';
 const operation={id:'uuid-1',path:'/api/v3/owner/workflow/manual',body:{expected_farmer_id:1,quantity_litres:'10'},at:1};
 await s.queueWrite(scope,operation);
 const orphan={...operation,id:'uuid-2'};
 await s.queueWrite(scope,orphan);
 await s.queueAcknowledgeMany(scope,[{operation,record:{id:99,version:2,created:false,milk_type:'cow'}}]);
 const second=setup(database),state=await second.queueAndAcks(scope);
 assert.equal(state.queue.length,1);assert.equal(state.queue[0].id,'uuid-2');
 assert.equal(state.receipts.length,1);assert.equal(state.receipts[0].record.id,99);
 assert.equal((await second.queueAndAcks('other')).receipts.length,0);
 await second.ackRetire(scope,['uuid-1']);
 assert.equal((await second.queueAndAcks(scope)).receipts.length,0);
 assert.equal((await second.queueAndAcks(scope)).queue.length,1);
});
test('logout invalidates in-flight cache writes and removes receipts without deleting outbox',async()=>{
 const s=setup(),scope='one',path='/api/v3/centers';
 await s.put(scope,path,{centers:[]});
 const rev=await s.revision(scope);
 const op={id:'pending',body:{},at:1};await s.queueWrite(scope,op);
 await s.clearScope(scope);
 assert.equal(await s.get(scope,path),undefined);
 assert.equal(await s.put(scope,path,{centers:[{id:1}]},rev),false);
 assert.equal((await s.queueList(scope)).length,1);
});
test('replayed acknowledgement identifies actual server milk type and does not display old submitted values',()=>{
 const app=fs.readFileSync('frontend/app.js','utf8');
 const context={termKey:(id,date,shift,type)=>[id,date,shift,type].join('|'),termQueueKey:()=> 'fallback'};
 vm.runInNewContext(app.slice(app.indexOf('function termAckValue('),app.indexOf('function termQueueAcknowledged(')),context);
 const operation={id:'uuid',body:{quantity_litres:'10',milk_type:'cow'}};
 const result=context.termAckValue(operation,{id:123,version:4,stage:'SENT',created:false,farmer_id:9,date:'2026-12-18',shift:'morning',milk_type:'buffalo'});
 assert.equal(result.key,'9|2026-12-18|morning|buffalo');
 assert.equal(result.ack.quantity_litres,undefined);
 assert.equal(result.ack.version,4);
});

test('bank routing directory persists by account, survives milk writes, and refreshes on bank/master change',async()=>{
 const database=new IDBFactory(),scope='d1:u2:rOWNER:device:x',other='d2:u3:rOWNER:device:z';
 const path='/api/v3/banks/directory',directory={complete:true,branches:[{bank_name:'ICICI Bank',branch_name:'Satral',ifsc:'ICIC0123456'}]};
 const first=setup(database);
 await first.put(scope,path,directory);
 await first.invalidateWrite(scope,'/api/v3/owner/workflow/manual/batch');
 const second=setup(database);
 assert.equal((await second.getSnapshot(scope,path)).dirty,false);
 assert.equal((await second.get(scope,path)).branches[0].ifsc,'ICIC0123456');
 assert.equal(await second.get(other,path),undefined);
 await second.invalidateWrite(scope,'/api/v2/payroll/workers');
 assert.equal((await second.getSnapshot(scope,path)).dirty,true);
 await second.clearScope(scope);assert.equal(await second.get(scope,path),undefined);
});
