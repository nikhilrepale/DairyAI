'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'../owner-adaptive.css'),'utf8');
const extract=(a,b)=>{const start=app.indexOf(a),end=app.indexOf(b,start+1);assert(start>=0&&end>start);return app.slice(start,end)};
const t=(_mr,en)=>en;
const clean=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=x=>'₹'+x;
const row=(over={})=>({item_id:1,farmer_id:20,code:'7',name:'A <Farmer>',date:'2026-12-15',product:'Feed',unit:'BAG',quantity:'1',price:'1220',line_total:'1220',editable:true,voided:false,...over});

test('daily feed avoids repeated dates, farmer view shows date, and read-only sales cannot invoke edit',()=>{
 const c=vm.createContext({state:{session:{role:'OWNER'},feedMode:'date'},t,clean,money,pill:x=>x,DairyAIRegister486:(()=>{const w={};require('node:vm').runInNewContext(require('node:fs').readFileSync(require('node:path').join(__dirname,'../ecosystem/register-v486.js'),'utf8'),{window:w});return w.DairyAIRegister486;})()});
 vm.runInContext(extract('function v513PayLabel','function feedQuickMarkup')+extract('function v487FeedRowActions','async function v487DeleteFeed')+extract('function feedQuantity','let feedLedgerSeq'),c);
 const html=c.feedLedgerMarkup([row(),row({item_id:2}),row({item_id:3,date:'2026-12-14',editable:false}),row({item_id:4,date:'2026-12-14',voided:true})]);
 assert.equal((html.match(/class="feed-date-group"/g)||[]).length,0);
 assert.equal((html.match(/data-action="editTermFeed"/g)||[]).length,2);
 assert.equal((html.match(/data-action="feedSaleDetails"/g)||[]).length,2);
 assert.match(html,/A &lt;Farmer&gt;/);assert.match(html,/Locked/);assert.match(html,/Voided/);
 c.state.feedMode='farmer';assert.match(c.feedLedgerMarkup([row()]),/15\/12\/2026/);assert.doesNotMatch(c.feedLedgerMarkup([row()]),/A &lt;Farmer&gt;|feed-date-group/);
 c.state.session.role='MANAGER';assert.match(c.feedLedgerMarkup([row()]),/data-action="feedSaleDetails"/);
 assert.match(css,/\.owner-feed-ledger tr\{display:table-row/);
 assert.match(css,/\.owner-feed-ledger td\[data-owner-label\]::before\{display:none;content:none\}/);
});

test('stale feed filter responses cannot overwrite the current date/search',async()=>{
 const pending=[],host={isConnected:true,innerHTML:''},counter={textContent:''},more={hidden:false};
 const c=vm.createContext({feedQuickUI:{v525LegacyHistory:true},state:{page:'feed',feedTab:'history',feedMode:'date',feedDay:'2026-12-11',feedStart:'2026-12-11',feedEnd:'2026-12-20',feedQ:'',feedSort:'desc',session:{role:'OWNER'}},t,clean,money,DairyAIRegister486:(()=>{const w={};require('node:vm').runInNewContext(require('node:fs').readFileSync(require('node:path').join(__dirname,'../ecosystem/register-v486.js'),'utf8'),{window:w});return w.DairyAIRegister486;})(),dairyDay:()=> '2026-12-20',v487OwnerFeedRegister:()=>{},v487OwnerFeedQueued:async()=>{},v496Warnings:async()=>[],v496WarningNotice:()=>'',validCalendarDate:day=>/^2026-12-\d{2}$/.test(day),pill:x=>x,qs:x=>new URLSearchParams(x).toString(),api:()=>new Promise(resolve=>pending.push(resolve)),empty:x=>x,$:sel=>sel==='#feedLedgerRows'?host:sel==='#feedLedgerCount'?counter:more});
 vm.runInContext(extract('function v513PayLabel','function feedQuickMarkup')+extract('function v487FeedRowActions','async function v487DeleteFeed')+extract('function feedQuantity','function feedLedgerFilters'),c);
 const first=c.feedLedgerLoad();c.state.feedDay='2026-12-12';
 const second=c.feedLedgerLoad();
 pending[1]({rows:[row({name:'Current'})],next_offset:null});await second;
 pending[0]({rows:[row({name:'Stale'})],next_offset:null});await first;
 assert.match(host.innerHTML,/Current/);assert.doesNotMatch(host.innerHTML,/Stale/);
 assert.equal(c.state.feedRows[0].name,'Current');
});

test('billing lands immediately without loading a preview; Excel fetches once and review blocks finalization',async()=>{
 const {JSDOM}=require('jsdom'),dom=new JSDOM('<div id="view"></div>'),doc=dom.window.document;
 let paths=[],rendered=[],navigation=[];
 const preview={status:'DRAFT',bills:[{customer_id:1,code:'1',name:'Farmer',payable:80}],unreconciled_v3_count:2,totals:{total_earnings:100,total_deductions:20,payable:80}};
 const c=vm.createContext({state:{page:'billing',lang:'en',start:'2026-12-01',end:'2026-12-10',session:{role:'OWNER'}},t,clean,money,num:x=>x,
 window:{DairyAIOwnerOffline:null},navigator:{onLine:true},ownerOfflineScope:()=> 'tenant',today:()=> '2026-12-20',dairyDay:()=> '2026-12-20',
 $:x=>doc.querySelector(x),$$:x=>[...doc.querySelectorAll(x)],btn:(label,action,css,extra='')=>'<button data-action="'+action+'" '+extra+'>'+label+'</button>',
 dairyNavIcon:()=>'',decorateWorkspace:()=>{},stat:(k,v)=>k+v,panel:()=>'',go:(page,options)=>navigation.push([page,options]),qs:x=>new URLSearchParams(x).toString(),
 api:async p=>{paths.push(p);if(p.includes('/billing/preview'))return preview;if(p.includes('/billing/history'))return [];if(p.includes('platform-fees'))return {dairy_pricing:[],farmer_overrides:[]};if(p.includes('milk-margin'))return {margin:10};throw Error(p);}});
 vm.runInContext(app.split('\n').find(line=>line.startsWith('function termFor(iso)')),c);
 vm.runInContext(extract('let settlementLoad=0','function renderSettlementRegister'),c);
 // Document rendering and trial controls are independently exercised by the browser and v505 tests.
 c.renderV479BillingControls=()=>{};c.v495BillingDocument=async(kind,data)=>{rendered=data.bills;assert.equal(kind,'bank');};
 const landing=c.billingPage();
 assert.ok(doc.querySelector('[data-kind="bank"]'));assert.ok(doc.querySelector('[data-kind="pdf"]'));
 await landing;
 assert.deepEqual(paths,['/api/v2/billing/history']);
 c.state.billingSubview='bank';await c.billingPage();
 assert.equal(paths.filter(p=>p.includes('/billing/preview')).length,1);
 assert.equal(rendered[0].payable,80);
 assert.match(doc.querySelector('#view').textContent,/records need review/);
 assert.equal(doc.querySelector('[data-action="finalizeBills"]').disabled,true);
 doc.querySelector('#settlementOlder').click();
 assert.equal(c.state.start,'2026-11-21');assert.equal(c.state.end,'2026-11-30');
 assert.equal(navigation[0][0],'billing');assert.equal(navigation[0][1].billingSubview,'bank');
 dom.window.close();
});

test('keyboard-resized full term focuses the original row, exposes context, and restores chrome on blur',()=>{
 let frame,scrolled=false,property,marked=false;
 const context={hidden:true,textContent:''},nav={hidden:true},heading={hidden:true},classes=new Set();
 const panel={getBoundingClientRect:()=>({height:168,top:290,bottom:458}),scrollIntoView:()=>{scrolled=true}};
 const tr={dataset:{termKey:'test'}};
 const input={isConnected:true,matches:q=>q.includes('compactTermRows'),closest:q=>q==='tr'?tr:panel,getBoundingClientRect:()=>({top:420,bottom:460}),scrollIntoView:()=>{scrolled=true}};
 const doc={activeElement:input},shell={classList:{toggle:(k,v)=>v?classes.add(k):classes.delete(k)},style:{setProperty:(_k,v)=>property=v}};
 const c=vm.createContext({document:doc,window:{matchMedia:()=>({matches:true}),visualViewport:{height:390,offsetTop:0},innerHeight:800},
 $:q=>({'#shell':shell,'.term-keyboard-nav':nav,'#termEditContext':context,'.term-edit-heading':heading}[q]),
 termUI:{shift:'morning',mode:'day',visible:new Map([['test',{day:'2026-12-20',f:{code:'7',name:'Farmer'}}]])},t,
 centerLabel:()=> 'Centre',termMarkActiveRow:()=>{marked=true},termUpdateOriginal:()=>{},requestAnimationFrame:fn=>{frame=fn;return 1},cancelAnimationFrame:()=>{}});
 vm.runInContext(extract('let compactEditFrame=0',"document.addEventListener('focusin',ownerKeepFocusedVisible)"),c);
 c.window.visualViewport.height=800;c.ownerKeepFocusedVisible();
 assert.equal(classes.has('owner-term-edit'),true); // before keyboard resize
 c.window.visualViewport.height=610;c.ownerKeepFocusedVisible();
 assert.equal(classes.has('owner-term-edit'),true); // keyboard larger than old 560px threshold
 c.window.visualViewport.height=390;c.ownerKeepFocusedVisible();frame();
 assert.equal(classes.has('owner-term-edit'),true);assert.equal(property,'390px');assert.equal(nav.hidden,false);assert.equal(heading.hidden,false);
 assert.equal(context.textContent,'7 · Farmer · Centre');assert.equal(marked,true);assert.equal(scrolled,true);
 c.window.visualViewport.height=800;c.ownerKeepFocusedVisible();assert.equal(classes.has('owner-term-edit'),false);
 doc.activeElement={matches:()=>false};c.ownerKeepFocusedVisible();assert.equal(classes.has('owner-term-edit'),false);assert.equal(nav.hidden,true);assert.equal(heading.hidden,true);
});

test('rate chart opens with actual editable grid, hidden configuration and existing save/activation safeguards',()=>{
 const source=extract('function studioRender()','function studioShowSelected');
 assert.match(source,/<details class="studio-settings compact-disclosure">/);
 assert.match(source,/studioGridHtml\(\)/);assert.match(source,/studioMobileRateHtml\(m\)/);
 assert.match(source,/studioJumpAxis/);assert.match(source,/studioSampleReviewed/);
 assert.match(extract('async function studioSave()','function studioChangeVersion'),/expected_active_id/);
 assert.match(css,/--rate-width:42px;--rate-height:32px/);
 assert.match(css,/owner-keyboard-edit.*\.mobile-nav/);
});
