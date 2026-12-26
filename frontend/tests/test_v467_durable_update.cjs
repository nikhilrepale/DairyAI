'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const root=path.join(__dirname,'..');
const read=p=>fs.readFileSync(path.join(root,p),'utf8');
const owner=read('app.js'),collector=read('ecosystem/collector-fast.js');
const extract=(src,from,to)=>src.slice(src.indexOf(from),src.indexOf(to,src.indexOf(from)+1));
function ownerFixture(store,initialDrafts=[]){
 const state={page:'home',session:{},token:'token'},termUI={scope:'scope',drafts:new Map(initialDrafts.map(d=>[d.key,d])),writes:new Map(),errors:new Map()};
 let scope='scope';
 const ctx=vm.createContext({window:{DairyAIOwnerOffline:store},state,ownerOfflineScope:()=>scope,termUI,ownerWriteInFlight:0,ownerSyncRunning:false,ownerSubmitting:new Set(),saleUI:{},feedQuickUI:{},v500Advance:{scope:'scope',busy:false,amount:'',installment:''},rateStudio:{},t:(_mr,en)=>en});
 vm.runInContext(extract(owner,'function v500AdvanceDirty','function v500AdvanceReset'),ctx);
 vm.runInContext(extract(owner,'window.DairyAIUpdateGuard=','const post='),ctx);
 return {ctx,state,termUI,guard:ctx.window.DairyAIUpdateGuard,changeScope:()=>{scope='other';}};
}
test('owner with unsent, conflicted, and local draft records can update without a network call',async()=>{
 const draft={key:'row',id:'draft-A',litres:'8.5',fat:'',snf:'8.2'};
 const outbox=[{id:'request-A',error:'conflict',body:{litres:'8.5'}},{id:'request-B',body:{litres:'2.0'}}];
 const store={queueList:async()=>outbox,draftList:async()=>[draft]};
 const f=ownerFixture(store,[{...draft}]);
 assert.equal((await f.guard()).blocked,false);
 f.state.quickDraft={roll:'19',litres:'',fat:'',snf:''};assert.equal((await f.guard()).blocked,false);
 f.state.quickDraft.litres='4';assert.equal((await f.guard()).blocked,true);
 f.state.quickDraft=null;f.termUI.drafts.set('row',{...draft,litres:'9'});assert.equal((await f.guard()).blocked,true);
 f.termUI.drafts.set('row',draft);f.termUI.errors.set('failed-delete',true);assert.equal((await f.guard()).blocked,true);
 f.termUI.errors.clear();f.ctx.ownerSyncRunning=true;assert.equal((await f.guard()).blocked,true);
 f.ctx.ownerSyncRunning=false;f.termUI.writes.set('row',Promise.resolve());assert.equal((await f.guard()).blocked,true);
 f.termUI.writes.clear();assert.equal((await f.guard()).blocked,false);
 f.ctx.v500Advance.amount='1200';assert.equal((await f.guard()).blocked,true);
 f.ctx.v500Advance.amount='';f.ctx.v500Advance.busy=true;assert.equal((await f.guard()).blocked,true);
 f.ctx.v500Advance.busy=false;assert.equal((await f.guard()).blocked,false);
 assert.equal(outbox.length,2);assert.equal(outbox[0].error,'conflict');
});
test('owner storage failure and account switch are fail-closed',async()=>{
 const f=ownerFixture({queueList:async()=>{throw Error('unavailable')},draftList:async()=>[]});
 await assert.rejects(f.guard(),/unavailable/);
 const g=ownerFixture({queueList:async()=>{g.changeScope();return []},draftList:async()=>[]});
 assert.equal((await g.guard()).home,false);
});
function collectorFixture(store,rows=[]){
 const state={scope:'scope',token:'token',date:'2026-12-23',shift:'morning',view:'milk',rows,cacheAvailable:true,writes:new Map(),busy:new Map()};
 const collectorSale={};
 const ctx=vm.createContext({window:{},state,store,collectorSale,$:()=>({hidden:true}),rowIdentity:(r,d,s)=>['scope',d,s,r.id].join('|')});
 vm.runInContext(extract(collector,'window.DairyAIUpdateGuard=','if(\'serviceWorker\' in navigator)'),ctx);
 return {ctx,state,collectorSale,guard:ctx.window.DairyAIUpdateGuard};
}
test('collector accepts durable milk/feed queue and exact persisted drafts; rejects changed values or in-flight writes',async()=>{
 const row={id:4,dirty:true,draft:'8.5',draftFat:'3.5',draftSnf:'8.2',milk_category:'COW'};
 const draft={key:'scope|2026-12-23|morning|4',quantity_litres:'8.5',collector_fat:'3.5',collector_snf:'8.2',collection_id:null,expected_version:null,milk_type:'cow'};
 const f=collectorFixture({pending:async()=>[{client_request_id:'milk'}],feedPending:async()=>[{client_request_id:'feed'}],allDrafts:async()=>[draft]},[row]);
 assert.equal((await f.guard()).blocked,false);
 row.draft='9';assert.equal((await f.guard()).blocked,true);
 row.draft='8.5';f.state.writes.set(4,Promise.resolve());assert.equal((await f.guard()).blocked,true);
 f.state.writes.clear();assert.equal((await f.guard()).blocked,false);
 f.collectorSale.request={id:'unacknowledged-sale'};assert.equal((await f.guard()).blocked,true);
 delete f.collectorSale.request;assert.equal((await f.guard()).blocked,false);
 f.state.cacheAvailable=false;assert.equal((await f.guard()).blocked,true);
});
test('collector tracks only active draft writes, serializes same farmer and clears on completion',async()=>{
 const state={scope:'scope',date:'2026-12-23',shift:'morning',writes:new Map()};
 let resolvers=[];
 const ctx=vm.createContext({state,draftOnDevice:()=>new Promise(resolve=>resolvers.push(resolve))});
 vm.runInContext(extract(collector,'function trackDraftWrite','async function draftOnDevice'),ctx);
 const row={id:1};
 const a=ctx.trackDraftWrite(row),b=ctx.trackDraftWrite(row);
 await new Promise(resolve=>setImmediate(resolve));assert.equal(resolvers.length,1);assert.equal(state.writes.size,1);
 resolvers[0]();await a;await new Promise(resolve=>setImmediate(resolve));assert.equal(resolvers.length,2);assert.equal(state.writes.get(1),b);
 resolvers[1]();await b;assert.equal(state.writes.size,0);
});
test('real IndexedDB data from previous release stays byte-equivalent after reopen with v467 offline stores', {skip:!process.env.DAIRYAI_PREVIOUS_FRONTENDS},async()=>{
 const {IDBFactory,IDBKeyRange}=require('fake-indexeddb');
 for(const directory of process.env.DAIRYAI_PREVIOUS_FRONTENDS.split(path.delimiter)){
   const indexedDB=new IDBFactory();
   const load=(source,name)=>{const window={indexedDB};vm.runInNewContext(source,{window,indexedDB,IDBKeyRange,TextEncoder,Date,Math,Promise});return window[name];};
   const old=load(fs.readFileSync(path.join(directory,'owner-offline.js'),'utf8'),'DairyAIOwnerOffline');
   const op={id:'old-milk-1',at:Date.now(),path:'/api/v3/owner/workflow/manual',body:{client_request_id:'old-milk-1',litres:'8.5'},error:'review'};
   const draft={key:'d1',id:'old-draft',litres:'3.4'};
   await old.queueWrite('scope',op);await old.queueWrite('another-scope',{...op,id:'another'});
   await old.draftWrite('scope',draft.key,draft);
   const before=JSON.stringify([await old.queueList('scope'),await old.draftList('scope'),await old.queueList('another-scope')]);
   const fresh=load(read('owner-offline.js'),'DairyAIOwnerOffline');
   assert.equal((await ownerFixture(fresh,[draft]).guard()).blocked,false);
   assert.equal(JSON.stringify([await fresh.queueList('scope'),await fresh.draftList('scope'),await fresh.queueList('another-scope')]),before,directory);
   const oldCollector=load(fs.readFileSync(path.join(directory,'ecosystem/collector-offline.js'),'utf8'),'DairyAICollectorOffline');
   const pending={key:'scope|2026-12-23|morning|1',scope:'scope',client_request_id:'collector-old',quantity_litres:'8.5',status:'QUEUED'};
   const cDraft={...pending,key:'scope|2026-12-23|morning|2',status:'DRAFT'};
   await oldCollector.put('pending',pending);await oldCollector.put('drafts',cDraft);await oldCollector.put('feed_pending',{key:'feed',scope:'scope',client_request_id:'feed-old'});
   const cBefore=JSON.stringify([await oldCollector.pending('scope'),await oldCollector.allDrafts('scope'),await oldCollector.feedPending('scope')]);
   const newCollector=load(read('ecosystem/collector-offline.js'),'DairyAICollectorOffline');
   assert.equal((await collectorFixture(newCollector).guard()).blocked,false);
   assert.equal(JSON.stringify([await newCollector.pending('scope'),await newCollector.allDrafts('scope'),await newCollector.feedPending('scope')]),cBefore,directory);
 }
});
