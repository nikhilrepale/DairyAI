'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const front=path.join(__dirname,'..'),read=p=>fs.readFileSync(path.join(front,p),'utf8');
const app=read('app.js'),collector=read('ecosystem/collector-fast.js');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const t=(_mr,en)=>en;

test('milk inputs are genuinely blank for new entries, without example placeholders',()=>{
 const quick=extract('async function milkPage','async function saveQuickMilk');
 for(const field of ['quickLitres','quickFat','quickSnf']){
  const tag=quick.match(new RegExp('<input id="'+field+'"[^>]*>'))?.[0];
  assert.ok(tag);assert.doesNotMatch(tag,/placeholder=|value=/);assert.match(tag,/required/);
 }
 for(const tag of collector.match(/<input[^>]+(?:data-litre|data-fat|data-snf)[^>]*>/g)||[])assert.doesNotMatch(tag,/placeholder=/);
 assert.doesNotMatch(read('ecosystem/owner-desktop.js'),/placeholder="(?:4\.2|8\.5)"/);
 const term=extract('function termRowMarkup','function termDisplayRows');
 assert.doesNotMatch(term,/placeholder=/);
 assert.match(term,/source\[field\]/,'existing readings remain visible');
});

test('normal owner queue rows stay silent, actionable conflicts and re-login stay accessible',async()=>{
 let rows=[],paused=false,storageError=false;
 function element(){return {dataset:{},children:[],hidden:false,open:false,_text:'',set textContent(v){this._text=v;this.children=[];},get textContent(){return this._text;},append(v){this.children.push(v)},querySelector(tag){return this.children.find(n=>n.tag===tag)}}}
 const box=element(),c=vm.createContext({$:()=>box,ownerOfflineScope:()=> 'scope',ownerSyncPaused:()=>paused,window:{DairyAIOwnerOffline:{queueList:async()=>{if(storageError)throw Error('disk');return rows}}},navigator:{onLine:true},document:{createElement:tag=>({...element(),tag,append:element().append})}});
 // define append/textContent as real element properties in mock
 c.document.createElement=tag=>Object.assign(element(),{tag});
 vm.runInContext(extract('async function ownerQueueStatus','let ownerPaused'),c);
 const base={id:'a',path:'/api/v3/owner/workflow/manual',body:{roll:'1',collection_date:'2026-12-22'}};
 rows=[base];await c.ownerQueueStatus();assert.equal(box.hidden,true);assert.equal(box.textContent,'');
 rows=[base,{...base,id:'b',error:'conflict'},{...base,id:'c',error:'retry',retry_exhausted:true}];
 await c.ownerQueueStatus();assert.equal(box.hidden,false);assert.equal(box.dataset.syncCritical,'true');
 const details=box.querySelector('details');assert.equal(details.children.filter(n=>n.tag==='p').length,1);assert.match(details.children.find(n=>n.tag==='p').textContent,/conflict/);
 rows=[base];paused=true;await c.ownerQueueStatus();assert.equal(box.hidden,false);assert.equal(box.children[0].textContent,'PIN टाका');
 paused=false;rows=[];await c.ownerQueueStatus();assert.equal(box.hidden,true);
 storageError=true;await c.ownerQueueStatus();assert.equal(box.hidden,false);assert.equal(box.dataset.syncCritical,'true');
});

test('manual feed sale saves directly, rejects bad quantity and double taps, reuses request after failure',async()=>{
 const fields={saleQty:'0',saleCustomer:'8',saleProduct:'4',saleDate:'2026-12-22'},form={dataset:{},isConnected:true};
 let fail=true,calls=[],closed=0,resolve;
 const c=vm.createContext({state:{customers:[{id:8}],products:[{id:4}],feedMode:'date'},feedQuickUI:{},value:k=>fields[k],$:()=>form,t,ownerOfflineScope:()=> 'scope',milkRequestId:()=> 'stable-id',ownerDurablePost:async(p,b)=>{calls.push(b);if(fail)throw Error('lost');return new Promise(r=>{resolve=r})},closeModal(){closed++},go:async()=>{},toast(){},confirm(){throw Error('Unexpected confirmation')}});
 vm.runInContext(extract('async function saveSale','function bulkSaleDialog'),c);
 await assert.rejects(c.saveSale(),/Enter a quantity/);assert.equal(calls.length,0);
 fields.saleQty='2';await assert.rejects(c.saveSale(),/lost/);assert.equal(closed,0);
 fail=false;const pending=c.saveSale();await c.saveSale(true);assert.equal(calls.length,2);assert.equal(calls[0].idempotency_key,calls[1].idempotency_key);
 resolve({queued:true});await pending;assert.equal(closed,1);assert.equal(calls[1].customer_id,8);
 const bulk=extract('async function saveBulkSale','function rateMatrix');assert.doesNotMatch(bulk,/confirm\(/);assert.match(bulk,/ownerDurablePost\('\/api\/feed\/sales\/bulk'/);
});

test('shared rounded controls load in all role shells and are part of the offline shell',()=>{
 const css=read('ecosystem/input-controls.css');
 assert.match(css,/--dai-input-radius:8px/);assert.match(css,/border-radius:var\(--dai-input-radius\)!important/);
 for(const type of ['hidden','checkbox','radio','range','file'])assert.match(css,new RegExp('\\[type='+type+'\\]'));
 for(const page of ['index.html','ecosystem/collector.html','ecosystem/farmer.html','ecosystem/owner.html','ecosystem/entries.html','ecosystem/farmers.html','onboarding/join.html','onboarding/staff.html','platform-admin/index.html'])assert.match(read(page),/\/ecosystem\/input-controls\.css\?v=477/);
 assert.equal((read('service-worker.js').match(/"\/ecosystem\/input-controls.css"/g)||[]).length,2);
 assert.doesNotMatch(read('owner-adaptive.css'),/compact-term-table input:not\(:focus\)[^}]*border-color:transparent/);
 assert.match(read('owner-adaptive.css'),/not\(\.workflow-volume-vague\)/);
});

test('collector farmer list uses actual milk quantities instead of sync states',()=>{
 const c=vm.createContext({editable:row=>row.editable!==false&&(!row.collection_id||row.status==='RECEIVED')});
 vm.runInContext(collector.slice(collector.indexOf(' function localLabel('),collector.indexOf(' async function initializeCache(')),c);
 for(const row of [{localState:'queued',draft:'7.2'},{localState:'syncing',draft:'7.2'},{collection_id:17,litres:'7.2',status:'RECEIVED'}]){
  assert.deepEqual(Array.from(c.localLabel(row)),['7.2 लि.','recorded']);
 }
 assert.equal(c.localLabel({localState:'review'})[1],'err');
 assert.equal(c.localLabel({localState:'draft'})[1],'draft');
 assert.equal(c.localLabel({collection_id:17,status:'PRICED'})[0],'');
 assert.equal(c.localLabel({})[0],'');
});
