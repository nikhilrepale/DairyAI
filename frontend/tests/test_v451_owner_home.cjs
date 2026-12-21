'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const source=app.slice(app.indexOf('let ownerHomeSeq=0;'),app.indexOf('function renderOwnerHome'));
const payload={incoming_litres:68,incoming_amount:2670,outgoing_litres:0,outgoing_amount:0,
 advance_outstanding:10000,month_billed_interest:125,feed_sales_amount:2820,
 feed_sales_quantities:[{unit:'BAG',quantity:'2'},{unit:'KG',quantity:'5.5'}],
 pending_review_count:3,low_stock_count:1};
function harness({snapshot,online=true,fresh=true,data=payload}={}){
 const nodes=new Map(),calls=[];
 const $=selector=>{if(!nodes.has(selector))nodes.set(selector,{innerHTML:'',insertAdjacentHTML(_p,x){this.innerHTML+=x;}});return nodes.get(selector);};
 const c=vm.createContext({$,t:(_mr,en)=>en,clean:x=>String(x),money:x=>'₹'+Number(x).toFixed(2),num:String,
   milkSaleQuantity:String,feedQuantity:x=>String(Number(x)),feedUnit:u=>({BAG:'bags',KG:'kg'})[u],
   state:{session:{role:'OWNER'},page:'home',token:'t'},navigator:{onLine:online},
   ownerOfflineScope:()=> 'd1:u1',ownerDataRevision:0,dairyDay:()=> '2026-12-21',
   qs:x=>new URLSearchParams(x).toString(),ownerSnapshot:async()=>snapshot,
   ownerSnapshotFresh:()=>fresh,OWNER_TERM_TTL:30000,api:async p=>{calls.push(p);return data;}});
 vm.runInContext(source,c);
 return {c,calls,html:()=>$('#view').innerHTML};
}
test('four clickable cards, mixed quantities, and action-only alerts',async()=>{
 const h=harness();await h.c.homePage();
 const html=h.html();
 assert.equal((html.match(/class="v451-home-card /g)||[]).length,4);
 assert.match(html,/data-page="milk">/);assert.match(html,/data-page="milkSales">/);
 assert.match(html,/data-page="feed">/);assert.match(html,/data-page="advances">/);
 assert.match(html,/₹2820\.00/);assert.match(html,/2 bags · 5\.5 kg/);
 assert.match(html,/data-action="openCheck"[\s\S]*?3 ›/);
 assert.match(html,/data-action="homeFeedStock"[\s\S]*?1 ›/);
 assert.match(app,/homeFeedStock:\(\)=>go\('feed',\{feedTab:'stock'\}\)/);
 assert.match(app,/page==='feed'&&options\.feedTab==='stock'\)state\.feedTab='stock'/);
 assert.equal(h.calls.length,1);
});
test('zero sales is real zero and zero alerts leave no empty panel',async()=>{
 const h=harness({data:{...payload,feed_sales_amount:0,feed_sales_quantities:[],low_stock_count:0,pending_review_count:0}});
 await h.c.homePage();
 assert.match(h.html(),/₹0\.00/);assert.match(h.html(),/No sales today/);
 assert.doesNotMatch(h.html(),/v451-home-alerts|data-action="openCheck"|data-action="homeFeedStock"/);
});
test('fresh pre-v451 cache refreshes online but offline missing fields stay unknown',async()=>{
 const old={...payload};delete old.feed_sales_amount;delete old.feed_sales_quantities;delete old.low_stock_count;delete old.pending_review_count;
 let h=harness({snapshot:{value:old}});await h.c.homePage();
 assert.equal(h.calls.length,1);assert.match(h.html(),/₹2820\.00/);
 h=harness({snapshot:{value:old},online:false});await h.c.homePage();
 assert.equal(h.calls.length,0);assert.match(h.html(),/Cached data/);
 assert.match(h.html(),/Today’s sales<\/small><strong>—<\/strong><span class="v451-feed-qty">—/);
 assert.doesNotMatch(h.html(),/No sales today|v451-home-alerts/);
});
test('complete fresh cache avoids extra reads; a forced refresh loads new counts',async()=>{
 const h=harness({snapshot:{value:payload},data:{...payload,low_stock_count:0,pending_review_count:0}});
 await h.c.homePage();assert.equal(h.calls.length,0);assert.match(h.html(),/v451-home-alerts/);
 await h.c.homePage(true);assert.equal(h.calls.length,1);assert.doesNotMatch(h.html(),/v451-home-alerts/);
});
