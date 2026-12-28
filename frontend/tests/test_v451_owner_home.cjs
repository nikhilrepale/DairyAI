'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const source=app.slice(app.indexOf('const ownerDashboardNumber='),app.indexOf('function renderOwnerHome'));
const payload={milk_approval_complete:true,pending_sales_count:0,incoming_fat:'3.75',incoming_snf:'8.75',outgoing_fat:null,outgoing_snf:null,incoming_litres:68,incoming_amount:2670,outgoing_litres:0,outgoing_amount:0,
 advance_outstanding:10000,month_billed_interest:125,feed_sales_amount:2820,milk_margin:-2670,
 feed_sales_quantities:[{unit:'BAG',quantity:'2'},{unit:'KG',quantity:'5.5'}],
 pending_review_count:3,low_stock_count:1};
function harness({snapshot,online=true,fresh=true,data=payload,lang='en'}={}){
 const nodes=new Map(),calls=[];
 if(!data.operational)data={...data,operational:{...data,shifts:{morning:{...data,margin:data.milk_margin},evening:{incoming_litres:0,outgoing_litres:0,incoming_amount:0,outgoing_amount:0,margin:null}}}};
 const $=selector=>{if(!nodes.has(selector))nodes.set(selector,{innerHTML:'',insertAdjacentHTML(_p,x){this.innerHTML+=x;}});return nodes.get(selector);};
 const c=vm.createContext({$,t:(mr,en)=>lang==='mr'?mr:en,clean:x=>String(x),num:String,dairyNavIcon:name=>'<svg aria-hidden="true"><use href="/icons/ui.svg#'+name+'"/></svg>',
   milkSaleQuantity:String,feedQuantity:x=>String(Number(x)),feedUnit:u=>({BAG:'bags',KG:'kg'})[u],
   state:{session:{role:'OWNER'},page:'home',token:'t'},navigator:{onLine:online},
   ownerOfflineScope:()=> 'd1:u1',ownerDataRevision:0,dairyShift:()=> 'morning',saleShiftLabel:s=>s==='morning'?'Morning':'Evening',dairyDay:()=> '2026-12-21',
   qs:x=>new URLSearchParams(x).toString(),ownerSnapshot:async()=>snapshot,
   ownerSnapshotFresh:()=>fresh,OWNER_TERM_TTL:30000,api:async p=>{calls.push(p);return data;}});
 vm.runInContext(source,c);
 return {c,calls,html:()=>$('#view').innerHTML};
}
test('four clickable cards, mixed quantities, and action-only alerts',async()=>{
 const h=harness();await h.c.homePage();
 const html=h.html();
 assert.equal((html.match(/class="v451-home-card /g)||[]).length,4);
 assert.match(html,/data-page="milk" title="Milk entries">/);assert.match(html,/data-page="milkSales" title="Sales records">/);
 assert.match(html,/data-page="feed" title="Sales & stock">/);assert.match(html,/data-page="advances" title="Advance details · interest billed this month">/);
 assert.match(html,/₹2,820\.00/);assert.match(html,/2 bags · 5\.5 kg/);
 assert.match(html,/data-action="v514CombinedReview"[\s\S]*?3<\/b>/);
 assert.match(html,/data-action="homeFeedStock"[\s\S]*?1<\/b>/);
 assert.match(app,/homeFeedStock:\(\)=>go\('feed',\{feedTab:'stock'\}\)/);
 assert.match(app,/page==='feed'&&options\.feedTab\)state\.feedTab=options\.feedTab/);
 assert.equal(h.calls.length,1);assert.doesNotMatch(html,/businessToday|Business report/);
});
test('zero sales is real zero and zero alerts leave no empty panel',async()=>{
 const h=harness({data:{...payload,feed_sales_amount:0,feed_sales_quantities:[],low_stock_count:0,pending_review_count:0}});
 await h.c.homePage();
 assert.match(h.html(),/₹0\.00/);assert.match(h.html(),/Today’s sales/);assert.doesNotMatch(h.html(),/No sales today/);assert.match(h.html(),/FAT <b>3.8<\/b><\/span><span>SNF <b>8.8/);
 assert.doesNotMatch(h.html(),/v451-home-alerts|data-action="v514CombinedReview"|data-action="homeFeedStock"/);
});
test('fresh pre-v451 cache refreshes online but offline missing fields stay unknown',async()=>{
 const old={...payload};delete old.feed_sales_amount;delete old.feed_sales_quantities;delete old.low_stock_count;delete old.pending_review_count;
 let h=harness({snapshot:{value:old}});await h.c.homePage();
 assert.equal(h.calls.length,1);assert.match(h.html(),/₹2,820\.00/);
 h=harness({snapshot:{value:old},online:false});await h.c.homePage();
 assert.equal(h.calls.length,0);assert.match(h.html(),/Cached data/);
 assert.match(h.html(),/data-page="feed"[\s\S]*?<strong class="dai-metric-value">—<\/strong>[\s\S]*?Today’s sales/);
 assert.doesNotMatch(h.html(),/No sales today|v451-home-alerts/);
});
test('complete fresh cache is only a preview; authoritative counts refresh on navigation',async()=>{
 const h=harness({snapshot:{value:payload},data:{...payload,low_stock_count:0,pending_review_count:0}});
 await h.c.homePage();assert.equal(h.calls.length,1);assert.doesNotMatch(h.html(),/v451-home-alerts/);
 await h.c.homePage(true);assert.equal(h.calls.length,2);assert.doesNotMatch(h.html(),/v451-home-alerts/);
});

test('compact cards display familiar numerals, nonzero fractions and Marathi labels',async()=>{
 const h=harness({lang:'mr',data:{...payload,incoming_litres:'23.500',outgoing_litres:'0',incoming_amount:'2670.75',advance_outstanding:'12345678.56',pending_prices:2}});
 await h.c.homePage();const html=h.html();
 assert.match(html,/दूध खरेदी/);assert.match(html,/23\.5 <span class="dai-metric-unit">लि\.<\/span>/);
 assert.match(html,/0\.0 <span class="dai-metric-unit">लि\.<\/span>/);
 assert.match(html,/₹2,670\.75/);assert.match(html,/₹1,23,45,678\.56/);
 assert.match(html,/dai-value-long/);assert.match(html,/महिन्याचे व्याज/);assert.match(html,/या महिन्यातील बिलातील व्याज/);
 assert.match(html,/तपासणी पूर्ण करा · 3/);
 assert.doesNotMatch(html,/v450-home-route|v452-icon-tile/);
 assert.match(html,/ui\.svg#truck/);assert.match(html,/ui\.svg#chevron-right/);
});
test('unknown balances do not become zero and whole rupees are not abbreviated',async()=>{
 const h=harness({data:{...payload,incoming_litres:null,incoming_amount:null,advance_outstanding:10000,month_billed_interest:null}});
 await h.c.homePage();
 assert.match(h.html(),/data-page="milk"[\s\S]*?<strong class="dai-metric-value">—<\/strong>[\s\S]*?<b class="dai-metric-secondary">—<\/b>/);
 assert.match(h.html(),/₹10,000<\/strong>/);
 assert.doesNotMatch(h.html(),/₹10K/);
});

test('daily margin is signed, and pending values are not fabricated',async()=>{
 const h=harness({data:{...payload,outgoing_litres:68,outgoing_amount:0}});await h.c.homePage();assert.match(h.html(),/Milk margin/);assert.match(h.html(),/v464-margin-negative/);assert.match(h.html(),/2,670\.00/);
 const p=harness({data:{...payload,milk_margin:null,milk_approval_complete:false,pending_prices:1}});await p.c.homePage();assert.match(p.html(),/Milk margin[\s\S]*?Sales pending[\s\S]*?<strong>—/);
});

test('v514 live totals override approved-only totals; quality stays on milk cards, task counts stay outside',async()=>{
 const data={...payload,incoming_litres:0,incoming_amount:0,outgoing_amount:0,pending_sales_global_count:2,operational:{incoming_litres:10,outgoing_litres:10,incoming_amount:400,outgoing_amount:450,incoming_fat:3.5,incoming_snf:8.5,outgoing_fat:3.6,outgoing_snf:8.6,milk_margin:50,shifts:{morning:{margin:50,incoming_litres:10,outgoing_litres:10,incoming_amount:400,outgoing_amount:450,incoming_fat:3.5,incoming_snf:8.5,outgoing_fat:3.6,outgoing_snf:8.6},evening:{margin:null,incoming_litres:0,outgoing_litres:0}}}};
 const h=harness({data});await h.c.homePage();const html=h.html();
 assert.match(html,/Milk margin[\s\S]*?₹50\.00/);assert.match(html,/Morning[\s\S]*?₹50\.00/);
 assert.match(html,/Complete review · 5/);assert.match(html,/Sales approvals 2 · Messages pending 3/);
 for(const card of html.match(/<button[^>]*data-page="(?:milk|milkSales)"[\s\S]*?<\/button>/g)){assert.match(card,/FAT/);assert.match(card,/SNF/);assert.doesNotMatch(card,/Messages pending|entries pending|Complete review/);}
});
