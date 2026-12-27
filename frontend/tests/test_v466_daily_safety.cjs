'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
test('branch picker searches local saved branch metadata by alias and recent use',()=>{
 const ctx=vm.createContext({});vm.runInContext(extract('function bankSearchKey','function attachSavedBankPicker'),ctx);
 const branches=[{bank_name:'State Bank of India',branch_name:'Satral',ifsc:'SBIN0001234'}, {bank_name:'State Bank of India',branch_name:'Rahuri',ifsc:'SBIN0005678'}, {bank_name:'Other Bank',branch_name:'Satral',ifsc:'OTHR0000001'}];
 const directory={complete:true,branches};
 assert.equal(ctx.bankDirectoryMatches(directory,'sbi satral')[0].ifsc,'SBIN0001234');
 assert.equal(ctx.bankDirectoryMatches(directory,'स्टेट बँक').length,2);
 assert.equal(ctx.bankDirectoryMatches(directory,'SBIN',['SBIN0005678'])[0].ifsc,'SBIN0005678');
 assert.equal(ctx.bankDirectoryMatches(directory,'unknown').length,0);
 assert.doesNotMatch(extract('query.onfocus=','host.addEventListener(\'focusout\''),/\bapi\(|fetch\(/);
});
test('new manual v2 envelope preserves declared intent and old rows remain v1',()=>{
 const ctx=vm.createContext({window:{}});vm.runInContext(fs.readFileSync(path.join(__dirname,'../ecosystem/sync-policy.js'),'utf8'),ctx);
 const p=ctx.window.DairyAISyncPolicy,old={path:'/api/v3/owner/workflow/manual',body:{client_request_id:'old'}},fresh={...old,payload_schema_version:2,body:{client_request_id:'new',submission_mode:'REVIEW'}};
 assert.equal(p.ownerWire(old).payload_schema_version,1);assert.equal(p.ownerWire(old).submission_mode,undefined);
 assert.equal(p.ownerWire(fresh).payload_schema_version,2);assert.equal(p.ownerWire(fresh).submission_mode,'REVIEW');
 assert.equal(p.supported({...fresh,path:'/api/feed/sales'}),false);assert.equal(p.supported({...fresh,body:old.body}),false);
});
test('all review pages are sent in one action, dirty and stale revisions are left pending',async()=>{
 let calls=[],confirmText='',reloads=0;
 const row=(id,version=1)=>({id,version,litres:8,fat:3.5,snf:8.5});
 const shown=[row(1),row(2),row(3)],all=[...shown.slice(0,2),row(3,2),...Array.from({length:85},(_,i)=>row(i+4)),{...row(89),litres:55,volume_baseline:5}];
 const toolbar={disabled:false,isConnected:true};
 const ctx=vm.createContext({state:{page:'check',workflowSeq:1,workflowRows:shown,pendingReviewCount:all.length},navigator:{onLine:true},ownerOfflineScope:()=> 'tenant',
  $:s=>s.includes('toolbar')?toolbar:s.includes('data-workflow-row')?{querySelector:q=>({value:q.includes('litres')?(s.includes('"2"')?9:8):q.includes('fat')?3.5:8.5}),remove(){}}:null,$$:()=>[],
  workflowVague:(row,qty)=>row.volume_baseline!=null&&Math.abs(qty-row.volume_baseline)>=10,DairyAIRegister486:{quality:()=>false},t:(_m,en)=>en,pendingPath:cursor=>'pending'+(cursor||''),api:async p=>p==='pending'?{rows:all.slice(0,80),next_cursor:80}:{rows:all.slice(80),next_cursor:null},
  post:async(p,b)=>{calls.push(b.entries);return {confirmed_ids:Object.keys(b.entries).map(Number),skipped_ids:[]};},confirm:s=>{confirmText=s;return true;},toast(){},updatePendingBadge(){},schedulePendingRefresh(){reloads++;}});
 require('./v515-fixture-helpers.cjs').attachQuality(ctx);
 vm.runInContext(extract('async function sendEligibleReview()','// Shared spreadsheet navigation'),ctx);
 await ctx.sendEligibleReview();assert.equal(calls.length,2);assert.ok(!('2' in calls[0])&&!('3' in calls[0]));assert.equal(Object.keys(calls[0]).length+Object.keys(calls[1]).length,86);
 assert.equal(confirmText,'','ready rows send directly, without a second confirmation');assert.equal(reloads,1);assert.equal(toolbar.disabled,false);
});
test('sale mobile cards and desktop table use business day, with accessible controls only for today',()=>{
 const ctx=vm.createContext({navigator:{onLine:true},saleUI:{cached:false},state:{lang:'en'},t:(_m,en)=>en,clean:String,dairyDay:()=> '2026-12-23',money:String,btn:(l,a,c,e)=>`<button data-action="${a}" ${e}>${l}</button>`,milkSaleQuantity:String});
 require('./v515-fixture-helpers.cjs').attachQuality(ctx);
 vm.runInContext(extract('function saleShiftLabel','function saleTotalsMarkup'),ctx);
 const base={buyer:'Buyer',shift:'morning',milk_type:'cow',litres:10,amount:440,fat:3.5,snf:8.5,rate_per_litre:44};
 const html=ctx.saleRecordTable([{...base,id:1,dispatch_date:'2026-12-22'},{...base,id:2,dispatch_date:'2026-12-23'}]);
 assert.match(html,/v466-sale-cards/);assert.match(html,/v466-sale-desktop/);assert.doesNotMatch(html,/data-id="1"/);assert.match(html,/data-id="2"/);
 ctx.navigator.onLine=false;assert.doesNotMatch(ctx.saleRecordTable([{...base,id:2,dispatch_date:'2026-12-23'}]),/data-action="milkSaleEdit"/);
 const css=fs.readFileSync(path.join(__dirname,'../owner-adaptive.css'),'utf8');assert.match(css,/\.v466-sale-desktop\{display:none!important\}/);
});
