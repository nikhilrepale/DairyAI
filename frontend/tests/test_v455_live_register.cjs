'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'../owner-adaptive.css'),'utf8');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const t=(_mr,en)=>en,clean=v=>String(v??'').replace(/</g,'&lt;'),money=v=>'₹'+Number(v).toFixed(2),milkDecimal=v=>String(v).replace(/(\.\d*?)0+$/,'$1').replace(/\.$/,'');
const context={day:'2026-12-22',shift:'morning',center:1};
const queued=(id,over={})=>({id,path:'/api/v3/owner/workflow/manual',at:1,body:{collection_date:context.day,shift:context.shift,center_id:context.center,roll:'1',expected_farmer_id:1,quantity_litres:'2.500',fat:'3.5',snf:'8.5',...over}});
const server={rows:[{request_id:'ack',name:'Server',code:'2',litres:'10',fat:'3.5',snf:'8.5',rate:'40',amount:'400'}],count:31,litres:'120',priced_count:12,priced_amount:'1800'};
test('recent rows merge only the current centre/shift, never duplicate acknowledged IDs, and use an aligned register with rate, amount and status',()=>{
 const c=vm.createContext({state:{customers:[{id:1,name:'Farmer <1>'}]},ownerOfflineScope:()=> 'd1:u1',ownerPricing:null,t,clean,money,milkDecimal,DairyAIRegister486:(()=>{const w={};require('node:vm').runInNewContext(require('node:fs').readFileSync(require('node:path').join(__dirname,'../ecosystem/register-v486.js'),'utf8'),{window:w});return w.DairyAIRegister486;})(),v486RecentDelete:()=>'',workflowVague:()=>false});
 vm.runInContext(extract('let quickRegisterSeq=0','async function milkPage'),c);
 const queue=[queued('ack'),queued('local'),queued('evening',{shift:'evening'}),queued('other',{center_id:2}),{...queued('blocked'),at:2,error:'Conflict'}];
 const rows=c.registerRows(server,queue,context,c.state.customers);
 assert.deepEqual(Array.from(rows,r=>r.request_id),['blocked','local','ack']);
 assert.equal(rows[0].error,true);assert.equal(rows[1].amount,null);
 const host={innerHTML:''};c.paintQuickRegister(host,server,queue,context,false,'local');
 assert.doesNotMatch(host.innerHTML,/on server|Priced entries|Recent entries|columnheader|✓ Saved/);
 assert.match(host.innerHTML,/Farmer &lt;1>/);assert.match(host.innerHTML,/just-saved/);assert.match(host.innerHTML,/Review required/);assert.match(host.innerHTML,/v510-ledger-head/);assert.match(host.innerHTML,/₹\/लि\./);
 assert.doesNotMatch(host.innerHTML,/Saved locally/);assert.doesNotMatch(host.innerHTML,/evening|other/);
 // The last visible row is the newest, immediately above active inputs.
 assert.ok(host.innerHTML.lastIndexOf('data-id="blocked"')>host.innerHTML.indexOf('data-id="local"'));
});
test('local register stays usable offline without network requests and never invents server totals',async()=>{
 const host={innerHTML:'',isConnected:true},state={page:'milk',entryDay:context.day,entryShift:context.shift,customers:[{id:1,name:'Farmer'}]};
 const c=vm.createContext({state,ownerPricing:null,v510WarmQuickHistory:async()=>{},t,clean,money,milkDecimal,v486OwnerProgress:()=>{},DairyAIRegister486:(()=>{const w={};require('node:vm').runInNewContext(require('node:fs').readFileSync(require('node:path').join(__dirname,'../ecosystem/register-v486.js'),'utf8'),{window:w});return w.DairyAIRegister486;})(),v486RecentDelete:()=>'',workflowVague:()=>false,document:{activeElement:null},navigator:{onLine:false},
  $:()=>host,value:()=>1,ownerOfflineScope:()=> 'd1:u1',qs:o=>new URLSearchParams(o).toString(),ownerSnapshot:async()=>undefined,ownerSnapshotFresh:()=>false,ownerDataRevision:0,OWNER_CHECK_TTL:10000,
  window:{DairyAIOwnerOffline:{queueList:async()=>[queued('local')]}},api:()=>{throw Error('offline network call')}});
 vm.runInContext(extract('let quickRegisterSeq=0','async function milkPage'),c);
 await c.refreshQuickRegister();
 assert.match(host.innerHTML,/Full register unavailable/);assert.doesNotMatch(host.innerHTML,/Saved locally/);
});
test('register viewport has progressive disclosure and reduced-motion safety',()=>{
 assert.match(app,/owner-register-tight'.*height<430/);
 assert.match(app,/owner-register-tiny'.*height<340/);
 assert.match(css,/owner-register-tight #quickRegister \.dai-register-row\.recent-older\{display:none\}/);
 assert.match(css,/prefers-reduced-motion:reduce/);
 assert.match(css,/grid-template-columns:44px minmax\(0,1fr\)/);
 assert.doesNotMatch(extract('async function milkPage','async function saveQuickMilk'),/Cached farmer directory/);
});
test('quick-entry viewport keeps focused field visible and restores register rows when keyboard closes',()=>{
 const classes=new Set(),field={isConnected:true,matches:q=>q.includes('#quickMilkForm input'),closest:()=>({getBoundingClientRect:()=>({height:480,top:0,bottom:480})}),getBoundingClientRect:()=>({top:385,bottom:430}),scrollIntoView:()=>{scrolled=true}};
 let cb,scrolled=false;const document={activeElement:field},shell={classList:{toggle:(name,on)=>on?classes.add(name):classes.delete(name)},style:{setProperty(){}}};
 const c=vm.createContext({window:{matchMedia:()=>({matches:true}),innerHeight:800,innerWidth:360,visualViewport:{height:800,offsetTop:0,width:360}},document,
  termUI:{},$:q=>q==='#shell'?shell:null,requestAnimationFrame:fn=>{cb=fn;return 1},cancelAnimationFrame(){}});
 vm.runInContext(extract('let compactEditFrame=0',"document.addEventListener('focusin',ownerKeepFocusedVisible)"),c);
 c.ownerKeepFocusedVisible();assert.equal(classes.has('owner-quick-edit'),false);
 c.window.visualViewport.height=390;c.ownerKeepFocusedVisible();cb();
 assert.equal(classes.has('owner-quick-edit'),true);assert.equal(classes.has('owner-register-tight'),true);assert.equal(scrolled,true);
 c.window.visualViewport.height=305;c.ownerKeepFocusedVisible();assert.equal(classes.has('owner-register-tiny'),true);
 c.window.visualViewport.height=800;c.ownerKeepFocusedVisible();assert.equal(classes.has('owner-register-tight'),false);assert.equal(classes.has('owner-register-tiny'),false);
});
