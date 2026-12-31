'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const src=app.slice(app.indexOf('let reportRange=null;'),app.indexOf('function dispatchDialog()'));
const sample={milk_status:'READY',milk_margin:'600',milk_purchase:'4200',milk_revenue:'4800',litres:'100',milk_sale_litres:'100',feed_margin:'180',feed_cost:'1500',feed_revenue:'1680',expenses:'100',report_net:'680',estimated_surplus:'680',incomplete_milk_days:0,complete:true,daily:[{date:'2026-12-21',milk_active:true,milk_purchase:'4200',milk_revenue:'4800',milk_margin:'600',feed_margin:'180',expenses:'100',estimated_surplus:'680'}]};
function harness(data=sample){
 const nodes={};const calls=[];const $=s=>nodes[s]??={innerHTML:'',value:'',hidden:true};
 const c=vm.createContext({$,t:(mr,en)=>mr,clean:String,money:v=>'₹'+Number(v).toLocaleString('en-IN',{maximumFractionDigits:1}),state:{lang:'mr',page:'reports',start:'2026-12-21',end:'2026-12-31'},ownerOfflineScope:()=> 'd1',navigator:{onLine:true},api:async p=>{calls.push(p);return {...data}},value:id=>$('#'+id).value,run:async fn=>fn(),termFor:()=>({start:'2026-12-21',end:'2026-12-31'}),dairyDay:()=> '2026-12-30'});
 vm.runInContext(src,c);return {c,nodes,calls,$};
}
test('both profit figures and feed captured cost are present in desktop and mobile report',()=>{
 const h=harness(),v=h.c.ownerBusinessReportView(sample,'2026-12-21','2026-12-31');
 assert.match(v,/data-report-profit="milk">₹600/);assert.match(v,/data-report-profit="feed">₹180/);
 assert.match(v,/data-report-profit="net">₹680/);assert.match(v,/₹1,500/);
 assert.match(v,/report-daily-desktop/);assert.match(v,/v473-daily-list report-daily-mobile/);
 assert.match(v,/दूध विक्री नफा/);assert.match(v,/पशुखाद्य विक्री नफा/);
});
test('incomplete milk displays unknown separately from valid feed margin; no false zero or negative',()=>{
 const d={...sample,milk_status:'REVIEW_PENDING',milk_margin:null,report_net:null,complete:false,incomplete_milk_days:3,pending_purchase_count:2,pending_sales_count:1};
 const h=harness(d),v=h.c.ownerBusinessReportView(d,'2026-12-21','2026-12-31');
 assert.match(v,/data-report-profit="milk">—/);assert.match(v,/data-report-profit="feed">₹180/);assert.match(v,/data-report-profit="net">—/);assert.match(v,/अपूर्ण दिवस.*3/);
});
test('dates are submitted together and do not mutate global billing date state',async()=>{
 const h=harness();await h.c.reportsPage();
 h.$('#reportFrom').value='2026-12-01';h.$('#reportTo').value='2026-12-15';
 h.$('#reportApply').onclick();await new Promise(r=>setImmediate(r));
 assert.equal(h.calls.at(-1),'/api/v2/reports?start=2026-12-01&end=2026-12-15');
 assert.equal(h.c.state.start,'2026-12-21');
 h.$('#reportFrom').value='2026-12-16';h.$('#reportTo').value='2026-12-15';
 h.$('#reportApply').onclick();assert.equal(h.$('#reportError').hidden,false);assert.equal(h.calls.length,2);
});
