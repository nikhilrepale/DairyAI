'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {IDBFactory,IDBKeyRange}=require('fake-indexeddb');
const root=path.resolve(__dirname,'..'),app=fs.readFileSync(path.join(root,'app.js'),'utf8'),offline=fs.readFileSync(path.join(root,'owner-offline.js'),'utf8');
const take=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const scope='d1:u5',identity={expected_farmer_id:12,collection_date:'2026-12-26',shift:'morning',milk_type:'cow'};
const record={id:98,farmer_id:12,date:identity.collection_date,shift:identity.shift,milk_type:identity.milk_type,litres:'5.0',fat:'3.5',snf:'8.5'};
const op=(id,body=identity)=>({id,path:'/api/v3/owner/workflow/manual',at:1,body:{...body,client_request_id:id}});
function store(db){const window={indexedDB:db};vm.runInNewContext(offline,{window,indexedDB:db,IDBKeyRange,TextEncoder,Date,Math,Promise});return window.DairyAIOwnerOffline;}
test('authoritative absence clears stale duplicates and survives reload, preserves drafts, keeps other tenant untouched',async()=>{
 const db=new IDBFactory(),s=store(db),path='/api/v3/owner/workflow/register-recent?center_id=1';
 await s.put(scope,path,{rows:[record]});await s.put('other',path,{rows:[record]});
 await s.draftWrite(scope,'draft-keep',{date:'2026-12-25',litres:'7.0'});
 await s.queueAcknowledgeMany(scope,[{operation:op('old'),record}]);
 assert.equal((await s.findMilk(scope,identity)).id,98);
 const previous=await s.revision(scope);
 await s.invalidateWrite(scope,'/api/v3/register/milk/98');await s.forgetMilkById(scope,98);
 assert.equal(await s.findMilk(scope,identity),null);
 assert.equal((await s.findMilk('other',identity)).id,98);
 assert.equal(await s.put(scope,path,{rows:[record]},previous),false,'late read does not resurrect deleted entry');
 const next=store(db);
 assert.equal(await next.findMilk(scope,identity),null,'legacy read and ack cannot revive tombstone');
 assert.equal(await next.enqueueMilk(scope,op('new')),null);
 assert.equal((await next.enqueueMilk(scope,op('duplicate'))).local,true,'atomic local duplicate guard');
 assert.equal((await next.queueList(scope)).length,1);
 assert.equal((await next.draftList(scope))[0].litres,'7.0');
 await next.queueAcknowledgeMany(scope,[{operation:op('new'),record:{...record,id:99}}]);
 assert.equal((await next.findMilk(scope,identity)).id,99);
});
test('server absence replaces an old cached collection but never clears a durable queued record',async()=>{
 const s=store(new IDBFactory());await s.rememberMilk(scope,identity,record);
 const ctx=vm.createContext({window:{DairyAIOwnerOffline:s},ownerDataRevision:0,ownerOfflineScope:()=>scope,navigator:{onLine:true},qs:o=>new URLSearchParams(o).toString(),api:async()=>({entry:null}),ownerTemporaryReadError:()=>true});
 vm.runInContext(take('const milkLookupCache=new Map()','async function ownerRecoveryBackup'),ctx);
 assert.equal(await ctx.ownerExistingMilk(scope,identity),null);
 assert.equal(await s.findMilk(scope,identity),null);
 await s.enqueueMilk(scope,op('queued'));
 assert.equal((await ctx.ownerExistingMilk(scope,identity)).local,true);
});
test('client outlier check uses recent same farmer, type, and shift even for an empty slot',()=>{
 const ctx=vm.createContext({});vm.runInContext(take('function v510MilkBaseline','function workflowVolumeBlur'),ctx);
 const rows=[{...record,date:'2026-12-25'},{...record,date:'2026-12-24',litres:7},{...record,shift:'evening',litres:200},{...record,date:'2026-12-27',litres:200},{...record,farmer_id:13,litres:200}];
 const baseline=ctx.v510MilkBaseline(rows,12,'2026-12-26','morning','cow');
 assert.equal(baseline,6);
 assert.equal(ctx.workflowVague({volume_baseline:baseline},8),null);
 assert.equal(ctx.workflowVague({volume_baseline:baseline},50).difference,44);
 assert.equal(ctx.workflowVague({},500).large,true,'large quantity is advisory, not a save limit');
});
test('read cache metadata keeps bounded read records without evicting outbox or drafts',async()=>{
 const s=store(new IDBFactory());await s.enqueueMilk(scope,op('pending'));await s.draftWrite(scope,'one',{litres:'3.0'});
 await s.put(scope,'/api/customers',[{id:12}]);
 for(let i=0;i<90;i++)await s.put(scope,'/api/test/'+i,{index:i});
 assert.equal((await s.get(scope,'/api/customers'))[0].id,12);
 let retained=0;for(let i=0;i<90;i++)if(await s.get(scope,'/api/test/'+i))retained++;
 assert.ok(retained<=79);assert.equal((await s.queueList(scope))[0].id,'pending');assert.equal((await s.draftList(scope))[0].litres,'3.0');
});
test('status ticks reflect server message state, not merely collection submission',()=>{
 const c=vm.createContext({t:(_m,en)=>en});vm.runInContext(take('function v510RowStatus','function v510MilkRecent'),c);
 assert.match(c.v510RowStatus({local:true},'milk'),/◷/);
 assert.doesNotMatch(c.v510RowStatus({stage:'READY'},'milk'),/double/);
 assert.match(c.v510RowStatus({stage:'SENT'},'milk'),/double/);
 assert.doesNotMatch(c.v510RowStatus({stage:'SENT',pending_action:'EDIT'},'milk'),/double/);
 assert.match(c.v510RowStatus({approval_status:'APPROVED'},'sale'),/Approved/);
});
