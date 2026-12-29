/* Run: npm install --no-save fake-indexeddb; node --test tests/owner_term_outbox_v430.test.cjs */
const {test}=require('node:test'), assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const {IDBFactory,IDBKeyRange}=require('fake-indexeddb');
const source=fs.readFileSync('frontend/owner-offline.js','utf8'), app=fs.readFileSync('frontend/app.js','utf8');
const indexedDB=new IDBFactory();
function load(){
  const window={indexedDB};
  vm.runInNewContext(source,{window,indexedDB,IDBKeyRange,TextEncoder,Date});
  return window.DairyAIOwnerOffline;
}
test('term drafts survive reload, are scoped and atomically promoted to the durable outbox',async()=>{
  let store=load();
  const scope='d1:u1:owner:device',other='d2:u1:owner:device';
  const key='42|2026-12-18|morning|cow';
  const draft={key,id:'stable-request-id',farmer_id:42,litres:'5',fat:'3.5',snf:'8.5'};
  await store.draftWrite(scope,key,draft);
  await store.draftWrite(other,key,{...draft,litres:'10'});
  await store.invalidateFinancial(scope); await store.clearScope(scope);
  store=load();
  assert.deepEqual(await store.draftList(scope),[draft]);
  assert.equal((await store.draftList(other))[0].litres,'10');
  await assert.rejects(store.queueWrite(scope,{id:draft.id,body:{uncloneable:()=>{}}},key));
  assert.equal((await store.draftList(scope)).length,1);
  assert.equal((await store.queueList(scope)).length,0);
  const operation={id:draft.id,path:'/api/v3/owner/workflow/manual',body:{client_request_id:draft.id,milk_type:'cow'},at:1};
  await store.queueWrite(scope,operation,key);
  store=load();
  assert.equal((await store.draftList(scope)).length,0);
  assert.deepEqual(await store.queueList(scope),[{...operation,scope,key:'outbox|'+scope+'|'+operation.id}]);
  await store.queueRemove(scope,draft.id);
  assert.equal((await store.queueList(scope)).length,0);
  assert.equal((await store.draftList(other)).length,1);
});

test('date-wise and farmer-wise mode refer to identical draft keys and never offer a finalized row for entry',()=>{
  const context=vm.createContext({window:{DairyAIOfflinePricing:require('../frontend/ecosystem/offline-pricing.js')},ownerPricing:null,state:{customers:[{id:42,center_id:1,code:'7',name:'Farmer',milk_category:'COW1'}],ledgerStart:'2026-12-11',ledgerEnd:'2026-12-20'},dairyDay:()=> '2026-12-18',centerLabel:()=> 'C1',termDates:()=>['2026-12-17','2026-12-18']});
  const start=app.indexOf('const termUI='),end=app.indexOf('function termRowMarkup');
  const quality=app.slice(app.indexOf('function v515QualityIssues('),app.indexOf('function v515QualityMessage('));
  vm.runInContext(quality+app.slice(start,end),context);
  vm.runInContext("termUI.day='2026-12-18';termUI.farmer='42';termUI.locked=[{start:'2026-12-17',end:'2026-12-17'}]",context);
  const day=vm.runInContext('termRowList()[0]',context);
  vm.runInContext("termUI.drafts.set(termRowList()[0].key,{litres:'5',fat:'3.5',snf:'8.5'});termUI.mode='farmer'",context);
  const farmer=vm.runInContext('termRowList()',context);
  assert.equal(day.key,farmer[1].key);
  assert.equal(farmer[1].draft.litres,'5');
  assert.equal(farmer[0].locked,true);
  assert.equal(vm.runInContext("termDraftComplete({litres:'5',fat:'3.5',snf:'8.5'})",context),true);
  assert.equal(vm.runInContext("termDraftComplete({litres:'5',fat:'3.5',snf:''})",context),false);
  assert.equal(vm.runInContext("termDraftReady({litres:'5',fat:'3.5',snf:''})",context),true);
  assert.equal(vm.runInContext("termDraftReady({litres:'5',fat:'20',snf:''})",context),false);
  assert.equal(vm.runInContext("termDraftReady({litres:'',fat:'3.5',snf:''})",context),false);
});
