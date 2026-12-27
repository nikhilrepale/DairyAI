'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const app=fs.readFileSync('frontend/app.js','utf8'),html=fs.readFileSync('frontend/index.html','utf8');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const t=(_mr,en)=>en;
const farmers=[
 {id:1,code:'1',name:'दिलीप रेपाळे',center_id:1,milk_category:'COW1'},
 {id:2,code:'1',name:'कमल रेपाळे',center_id:2,milk_category:'BUFFALO'},
 {id:3,code:'101',name:'Rahul Gagare',center_id:1,milk_category:'COW1'},
 {id:4,code:'16',name:'Farmer Four',center_id:1,milk_category:'COW1'},
];
function fixture(){
 const c=vm.createContext({state:{customers:farmers,ledgerStart:'2026-12-11',ledgerEnd:'2026-12-20'},navigator:{onLine:true},
  dairyDay:()=> '2026-12-21',centerLabel:id=>id===1?'Nimbhere':'Kandgaon',termDates:()=>['2026-12-19','2026-12-20'],
  clean:v=>String(v??''),t,DairyAIRegister486:(()=>{const w={};require('node:vm').runInNewContext(require('node:fs').readFileSync(require('node:path').join(__dirname,'../ecosystem/register-v486.js'),'utf8'),{window:w});return w.DairyAIRegister486;})(),v486MilkPending:()=>false,v496WarningLabel:()=>''});
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext(extract('function milkDecimal','function quickFarmer')+extract('function workflowVague','function workflowVolumeBlur')+extract('const termUI=','function termUpdateShiftProgress'),c);
 const run=s=>vm.runInContext(s,c);
 run("termUI.day='2026-12-19';termUI.farmer='1';termUI.masterById=new Map(state.customers.map(f=>[f.id,f]));termUI.visible=new Map();");
 return run;
}
test('date-wise search is local, exact rolls only, Marathi digits work, duplicate roll is not guessed',()=>{
 const run=fixture();
 assert.equal(run("termMasters().length"),4);
 assert.equal(run("termUI.q='१';termMasters().map(f=>f.id).join(',')"),'1,2');
 assert.equal(run("termSearchExact(termMasters(true),'१').map(f=>f.id).join(',')"),'1,2');
 assert.equal(run("termSearchExact(termMasters(true),'10').length"),0);
 assert.equal(run("termUI.center='2';termSearchExact(termMasters(true),'1')[0].id"),2);
 assert.equal(run("termUI.center='';termUI.q=' कमल   रेपाळे ';termMasters().map(f=>f.id).join(',')"),'2');
 assert.equal(run("termUI.q='rahul gagare';termMasters()[0].id"),3);
 assert.equal(run("termUI.q='';termMasters().length"),4);
});
test('recorded milk type stays intact; only absent rows use the farmer default; both real types remain distinguishable',()=>{
 const run=fixture();
 assert.equal(run("termRowList().find(r=>r.f.id===2).type"),'buffalo');
 run("termUI.rows=[{id:10,version:2,farmer_id:2,date:'2026-12-19',shift:'morning',milk_type:'cow',litres:'9.125',fat:'3.5',snf:'8.5',editable:true}];");
 assert.equal(run("termRowList().filter(r=>r.f.id===2).map(r=>r.type).join(',')"),'cow');
 assert.equal(run("termRowList().find(r=>r.f.id===2).record.id"),10);
 run("termUI.rows.push({...termUI.rows[0],id:11,milk_type:'buffalo'});");
 assert.equal(run("termRowList().filter(r=>r.f.id===2).map(r=>r.type).join(',')"),'cow,buffalo');
 assert.equal(run("termRowList().filter(r=>r.f.id===2).every(r=>r.showType)"),true);
});
test('earlier editable records open with original precision and corrections display before values',()=>{
 const run=fixture();
 run("termUI.rows=[{id:10,version:3,farmer_id:1,date:'2026-12-19',shift:'morning',milk_type:'cow',litres:'9.125',fat:'3.500',snf:'8.500',editable:true,quality_approved:true}];");
 assert.match(run("termRowMarkup(termRowList()[0])"),/value="9.125"/);
 assert.match(run("termRowMarkup(termRowList()[0])"),/value="3.5"/);
 assert.equal(run("termOriginalText(termRowList()[0])"),'');
 run("const row=termRowList()[0];termUI.drafts.set(row.key,{key:row.key,record_id:10,expected_version:3,farmer_id:1,date:row.day,shift:'morning',litres:'10.5',fat:'3.5',snf:'8.5',priced:true});");
 assert.match(run("termRowMarkup(termRowList()[0])"),/value="10.5"/);
 assert.equal(run("termOriginalText(termRowList()[0])"),'Before: 9.125 L · FAT 3.5 · SNF 8.5');
 assert.equal(run("termEligibleDrafts()[0].record_id"),10);
 run("termUI.locked=[{start:'2026-12-11',end:'2026-12-20'}];");
 assert.doesNotMatch(run("termRowMarkup(termRowList()[0])"),/data-term-field/);
 assert.equal(run("termEligibleDrafts().length"),0);
});
test('older date picker reloads the correct term before editing; future dates cannot be selected',()=>{
 const termUI={mode:'day',day:'2026-12-21',loadedSelection:'old'},state={ledgerStart:'2026-12-21',ledgerEnd:'2026-12-31'};
 const calls=[],nodes={'#compactTermDay':{value:'2026-12-21'}};
 const c=vm.createContext({termUI,state,dairyDay:()=> '2026-12-21',validCalendarDate:d=>/^2026-12-\d\d$/.test(d),
  termFor:d=>Number(d.slice(-2))<=10?{start:'2026-12-01',end:'2026-12-10'}:{start:'2026-12-11',end:'2026-12-20'},
  go:x=>calls.push(x),termUpdateNav:()=>{},termLoadSelection:()=>calls.push('load'),$:q=>nodes[q]});
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext(extract('function termSelectDay','async function termLedgerPage'),c);
 assert.equal(c.termSelectDay('2026-12-22'),false);
 c.termMove(-1);
 assert.equal(termUI.day,'2026-12-20');assert.equal(state.ledgerStart,'2026-12-11');assert.equal(termUI.loadedSelection,null);
 assert.deepEqual(calls,['check']);
 assert.equal(c.termSelectDay('2026-12-12'),true);assert.equal(nodes['#compactTermDay'].value,'2026-12-12');
 assert.deepEqual(calls,['check','load']);
});
test('header, filter and write boundaries remain intentional',()=>{
 assert.doesNotMatch(html,/id="breadcrumb"/);
 assert.doesNotMatch(extract('async function termLedgerPage','function termCompactCorrect'),/compactTermType|Centre \/ type/);
 assert.match(app,/if\(!sameSelection\)\{[\s\S]*termUI.loading=true[\s\S]*host.innerHTML=/);
 assert.match(app,/sameSelection&&\(termUI.saving\|\|document.activeElement/);
 assert.match(app,/expected_version:d.expected_version/);
});
test('switching date disables stale rows immediately, before the asynchronous snapshot arrives',async()=>{
 let release;const snapshot=new Promise(resolve=>release=resolve);
 const host={isConnected:true,innerHTML:'old editable rows'};
 const termUI={scope:'owner',seq:0,mode:'day',day:'2026-12-20',loadedSelection:'previous',rows:[{id:1}],visible:new Map([['old',{}]])};
 const c=vm.createContext({termUI,state:{token:'test',page:'check',workflowStage:'TERM'},ownerDataRevision:0,
  $:()=>host,ownerOfflineScope:()=> 'owner',qs:x=>new URLSearchParams(x).toString(),t,
  ownerSnapshot:()=>snapshot,window:{DairyAIOwnerOffline:{queueAndAcks:async()=>null}},
  termUpdateFooter:()=>{},termUpdateShiftProgress:()=>{},document:{activeElement:null}});
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext(extract('async function termLoadSelection','function termChooseFarmerOptions'),c);
 const request=c.termLoadSelection();
 assert.equal(termUI.loading,true);assert.equal(termUI.rows.length,0);assert.equal(termUI.visible.size,0);
 assert.match(host.innerHTML,/Loading entries/);
 termUI.seq++;release(null);await request; // superseded read cannot paint
 assert.match(host.innerHTML,/Loading entries/);
});
test('same-selection refresh does not repaint a field that acquired focus during snapshot read',async()=>{
 const key='/api/v3/owner/term-ledger/milk?start=2026-12-20&end=2026-12-20&__local_complete=1';
 const host={isConnected:true,innerHTML:'current editable row'};
 let release;const snapshot=new Promise(resolve=>release=resolve),doc={activeElement:null};
 const termUI={scope:'owner',seq:0,mode:'day',day:'2026-12-20',loadedSelection:key,rows:[{id:1}],visible:new Map([['current',{}]])};
 let scheduled=0;
 const c=vm.createContext({termUI,state:{token:'test',page:'check',workflowStage:'TERM'},ownerDataRevision:0,
  $:()=>host,ownerOfflineScope:()=> 'owner',qs:x=>new URLSearchParams(x).toString(),t,
  ownerSnapshot:()=>snapshot,window:{DairyAIOwnerOffline:{queueAndAcks:async()=>null}},document:doc,
  schedulePendingRefresh:()=>scheduled++});
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext(extract('async function termLoadSelection','function termChooseFarmerOptions'),c);
 const request=c.termLoadSelection(true);
 doc.activeElement={matches:q=>q==='#compactTermRows input'};
 release(null);await request;
 assert.equal(host.innerHTML,'current editable row');assert.equal(termUI.rows.length,1);assert.equal(scheduled,1);
});
