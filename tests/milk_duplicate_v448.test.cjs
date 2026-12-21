const {test}=require('node:test'), assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const {IDBFactory,IDBKeyRange}=require('fake-indexeddb');
const source=fs.readFileSync('frontend/owner-offline.js','utf8');
const collectorSource=fs.readFileSync('frontend/ecosystem/collector-offline.js','utf8');
function storeLoader(source,indexedDB){
 const window={indexedDB};vm.runInNewContext(source,{window,indexedDB,IDBKeyRange,TextEncoder,Date,console,setTimeout,clearTimeout});
 return window.DairyAIOwnerOffline||window.DairyAICollectorOffline;
}
const body={expected_farmer_id:12,collection_date:'2026-12-21',shift:'morning',milk_type:'cow',quantity_litres:'23.5',fat:'3.5',snf:'8.5'};
const op=(id,b=body)=>({id,path:'/api/v3/owner/workflow/manual',body:b,at:1});
test('atomic competing tabs, reload, scoped keys, type and shift distinct, ack retirement still blocks',async()=>{
 const db=new IDBFactory(),a=storeLoader(source,db),b=storeLoader(source,db);
 const scope='d1:u1',res=await Promise.all([a.enqueueMilk(scope,op('first')),b.enqueueMilk(scope,op('second'))]);
 assert.equal(res.filter(Boolean).length,1);
 assert.equal((await a.queueList(scope)).length,1);
 const saved=(await a.queueList(scope))[0];
 assert.equal((await b.findMilk(scope,body)).quantity_litres,'23.5');
 await a.queueAcknowledgeMany(scope,[{operation:saved,record:{id:10,farmer_id:12,date:body.collection_date,shift:body.shift,milk_type:body.milk_type}}]);
 await a.ackRetire(scope,[saved.id]);
 assert.equal((await b.enqueueMilk(scope,op('third'))).id,10);
 assert.equal(await b.enqueueMilk(scope,op('evening',{...body,shift:'evening'})),null);
 assert.equal(await b.enqueueMilk(scope,op('buffalo',{...body,milk_type:'buffalo'})),null);
 assert.equal(await b.enqueueMilk('d2:u1',op('other')),null);
});
test('pre-upgrade queue record blocks new duplicate and existing server result blocks offline creation',async()=>{
 const store=storeLoader(source,new IDBFactory()),scope='d1:u1';
 await store.queueWrite(scope,op('old',{...body,milk_type:null}));
 assert.ok(await store.enqueueMilk(scope,op('new')));
 const future={...body,collection_date:'2026-12-22'};
 await store.rememberMilk(scope,future,{id:99,litres:'5',...future});
 assert.equal((await store.enqueueMilk(scope,op('server',future))).id,99);
});
test('collector cannot overwrite a different locally queued request or create over acknowledged entry',async()=>{
 const db=new IDBFactory(),store=storeLoader(collectorSource,db);const scope='1:2:3',day='2026-12-21',shift='morning';
 const record={key:store.rowKey(scope,day,shift,12),scope,farmer_id:12,collection_date:day,shift,milk_type:'cow',quantity_litres:'4',client_request_id:'first',status:'QUEUED',operation:'CREATE'};
 await store.enqueue(record);
 await assert.rejects(store.enqueue({...record,client_request_id:'second',quantity_litres:'8'}));
 assert.equal((await store.pending(scope))[0].quantity_litres,'4');
 await store.acknowledge(scope,record,{id:12,collection_id:45,version:1,litres:'4',status:'RECEIVED'});
 await assert.rejects(store.enqueue({...record,client_request_id:'third'}));
 await store.enqueue({...record,client_request_id:'correction',operation:'CORRECT',collection_id:45,expected_version:1,quantity_litres:'5'});
 assert.equal((await store.pending(scope))[0].operation,'CORRECT');
});
