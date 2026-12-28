'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const extract=(a,b)=>{const start=app.indexOf(a),end=app.indexOf(b,start+1);assert(start>=0&&end>start);return app.slice(start,end)};
const t=(_mr,en)=>en;
const clean=v=>String(v??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
const money=v=>'₹'+Number(v).toFixed(2),num=v=>String(v);
const btn=(label,action,css,extra='')=>`<button data-action="${action}" ${extra}>${label}</button>`;
function context(extra={}){
 const nodes=new Map();
 const $=key=>{if(!nodes.has(key))nodes.set(key,{innerHTML:'',textContent:'',value:'',hidden:false,disabled:false,isConnected:true,insertAdjacentHTML(_pos,html){this.innerHTML+=html;},addEventListener(){}});return nodes.get(key);};
 const c=vm.createContext({t,clean,money,num,btn,$,state:{lang:'en',page:'home',session:{role:'OWNER'},token:'t',pendingReviewCount:0},
   navigator:{onLine:true},ownerOfflineScope:()=> 'd1:u1',ownerDataRevision:0,dairyDay:()=> '2026-12-21',dairyShift:()=> 'morning',saleShiftLabel:s=>s==='morning'?'Morning':'Evening',
   qs:x=>new URLSearchParams(x).toString(),OWNER_TERM_TTL:30000,ownerSnapshot:async()=>undefined,
   ownerSnapshotFresh:()=>false,validCalendarDate:day=>/^\d{4}-\d{2}-\d{2}$/.test(day),bindQualityInput:()=>{},milkDecimal:String,loading:()=> 'Loading',setTimeout,clearTimeout,confirm:()=>true,value:id=>$('#'+id).value,...extra});
 return c;
}
test('actual owner home resolver uses the four-card summary and no late override',async()=>{
 const calls=[];
 const c=context({dairyNavIcon:name=>'<svg><use href="/icons/ui.svg#'+name+'"/></svg>',api:async p=>{calls.push(p);return {milk_approval_complete:true,incoming_litres:'63.5',incoming_amount:2540,outgoing_litres:30,outgoing_amount:1305,advance_outstanding:10000,month_billed_interest:125,operational:{shifts:{morning:{incoming_litres:63.5,incoming_amount:2540,outgoing_litres:30,outgoing_amount:1305}}}};},milkSaleQuantity:x=>String(x),roleDailyHomePage:()=>{calls.push('collector');}});
 vm.runInContext(extract('const ownerDashboardNumber=','function renderOwnerHome'),c);
 await c.homePage();
 const html=c.$('#view').innerHTML;
 assert.match(html,/63\.5 <span class="dai-metric-unit">L<\/span>/);assert.match(html,/₹2,540\.00/);assert.match(html,/₹1,305\.00/);
 assert.match(html,/data-page="milk" title="Milk entries"/);assert.match(html,/data-page="milkSales" title="Sales records"/);
 assert.match(html,/Outstanding advance/);assert.match(html,/Billed interest this month/);assert.match(html,/data-page="feed"/);
 assert.deepEqual(calls,['/api/v2/owner-summary?day=2026-12-21']);
 assert.doesNotMatch(app,/\bhomePage\s*=\s*async/);
 c.state.session.role='OPERATOR';await c.homePage();assert.equal(calls.at(-1),'collector');
});
test('purchase/sale landing has three destinations; child workspaces have no repeated tabs',()=>{
 const c=context({dairyNavIcon:()=>''});
 vm.runInContext(extract('function milkTabs(active)','function milkCenterSummaryMarkup'),c);
 assert.equal(c.milkTabs('milk'),'');assert.equal(c.saleRegisterTabs(true),'');
 assert.equal((c.milkTabs('landing').match(/data-action=/g)||[]).length,3);
 const sale=c.milkRegisterTabs('sale','landing');
 assert.equal((sale.match(/data-action=/g)||[]).length,3);
 assert.match(sale,/Checking/);
 const rows=[{id:2,dispatch_date:'2026-12-21',buyer:'Morning <Buyer>',shift:'morning',milk_type:'cow',fat:3.5,snf:8.5,litres:12.5,amount:537.5,rate_per_litre:43}];
 const html=c.saleRecordTable(rows);
 assert.match(html,/<th>Date<\/th><th>Shift<\/th><th>Buyer<\/th><th>Type<\/th><th>Litres<\/th><th>FAT<\/th><th>SNF<\/th><th>Rate ₹\/L<\/th><th>Amount ₹<\/th>/);
 assert.match(html,/Morning &lt;Buyer&gt;/);assert.match(html,/₹537\.50/);
 assert.match(html,/data-action="milkSaleEdit"/);assert.match(html,/data-action="milkSaleDeleteRow"/);
 c.navigator.onLine=false;assert.doesNotMatch(c.saleRecordTable(rows),/data-action="milkSaleEdit"/);
});
test('rule inputs derive an actual chart draft, never publish directly, and start without implicit rate increments',()=>{
 const state={lang:'en',page:'rates',rateMilk:'cow',ratePurpose:'SALE',session:{role:'OWNER'}};
 const rateStudio={model:{fats:['2.5','3.5','6'],snfs:['7','8.5','9'],rates:{'3.5|8.5':'43.5'},name:'Sale',sample:false,purpose:'SALE'},dirty:false,rulesOpen:false};
 const c=context({state,rateStudio,studioKey:(f,s)=>Number(f)+'|'+Number(s),chartCoordinate:x=>String(Number(x)),studioRender:()=>{},window:{scrollTo(){}}});
 vm.runInContext(extract('function generateRateMatrix(','function readVal('),c);
 const draft=c.studioInitialRules(rateStudio.model);
 assert.equal(draft.baseRate,'43.5');
 assert.ok(draft.fatRanges.every(r=>r.step===''));assert.ok(draft.snfRanges.every(r=>r.step===''));
 const f=c.studioInitialRules({...rateStudio.model,sample:true});
 assert.equal(f.baseRate,'');
 // Feed validated draft through the actual generator apply action.
 const configured={...draft,fatRanges:draft.fatRanges.map(x=>({...x,step:'0.30'})),snfRanges:draft.snfRanges.map(x=>({...x,step:'0.20'}))};
 c.studioReadRuleForm=()=>configured;rateStudio.rulesOpen=true;
 c.studioRulePreview();
 assert.equal(c.$('#studioRuleApply').disabled,false);
 assert.match(c.$('#studioRulePreview').innerHTML,/43\.80/);
 c.studioGenerateApply();
 assert.equal(rateStudio.model.purpose,'SALE');assert.equal(rateStudio.model.rates['3.6|8.5'],'43.8000');
 assert.equal(rateStudio.rulesOpen,false);assert.equal(rateStudio.dirty,true);
 assert.doesNotMatch(extract('function studioGenerateApply()','function readVal('),/\b(?:api|post|put|studioSave)\(/);
 assert.doesNotMatch(extract('function studioRender()','function studioShowSelected'),/chartScan|studioFullScreen/);
 assert.doesNotMatch(extract('async function reportsPage()','function dispatchDialog'),/newDispatch/);
});
