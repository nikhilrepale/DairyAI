'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {JSDOM}=require('jsdom');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const collector=fs.readFileSync(path.join(__dirname,'../ecosystem/collector-fast.js'),'utf8');
const tick=()=>new Promise(r=>setTimeout(r,20));
for(const width of [390,1440])test('v528 '+width+'px: owner reviews receipt individually, then remaining displayed receipts, without draft fields',async()=>{
 const dom=new JSDOM('<main id="view"></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=dom.window,$=q=>w.document.querySelector(q);
 const receipt=(id)=>({sale_id:id,item_id:id,farmer_id:id,code:String(id),name:'Farmer '+id,date:'2026-12-27',sale_total:'400',payment_mode:'BILL',editable:true,notice_state:'PENDING',items:[{product:'Feed',quantity:'2',unit:'BAG',price:'200'}]});
 let pending=[receipt(1),receipt(2)],sent=[],scope='one';
 try{
  Object.defineProperty(w,'innerWidth',{value:width});Object.assign(w,{$,state:{page:'feed',feedTab:'feedReview'},t:(_m,e)=>e,num:String,money:n=>'₹'+n,clean:String,loading:()=> 'Loading',feedQuantity:String,feedUnit:String,v519FeedMoney:String,v513PayLabel:String,qs:x=>new URLSearchParams(x),ownerOfflineScope:()=>scope,v528FeedDeleting:false,v528ClearFeedWarning(){},alertError:e=>{throw e;},DairyAIRegister486:{icon:x=>'<svg data-icon="'+x+'"></svg>'},
    api:async()=>({rows:[...pending],count:pending.length,total:pending.length*400,next_offset:null}),post:async(p,b)=>{assert.equal(p,'/api/v3/register/feed/pending/send');sent.push([...b.sale_ids]);pending=pending.filter(x=>!b.sale_ids.includes(x.sale_id));return {sent:b.sale_ids.length};}});
  w.eval(app.slice(app.indexOf('const v528FeedReview='),app.indexOf('let feedPageSeq=')));
  $('#view').innerHTML=w.v528FeedReviewMarkup();await w.v528LoadFeedReview();
  assert.equal(w.document.querySelectorAll('.v528-review-row').length,2);assert.equal($('#view input'),null);
  assert.equal($('[data-v486-delete]').dataset.record,'1');
  $('[data-v528-approve="1"]').click();await tick();assert.deepEqual(sent,[[1]]);assert.equal(w.document.querySelectorAll('.v528-review-row').length,1);
  $('#v528ApproveShown').click();await tick();assert.deepEqual(sent,[[1],[2]]);assert.match($('#v528ReviewRows').textContent,/No pending feed receipts/);
  scope='other';pending=[receipt(8)];await w.v528LoadFeedReview();assert.match($('#v528ReviewRows').textContent,/Farmer 8/);assert.doesNotMatch($('#v528ReviewRows').textContent,/Farmer 1/);
 }finally{dom.window.close();}
});
test('collector receipt history is read-only; active own pending register has direct delete',()=>{
 const vm=require('node:vm'),context={state:{view:'feed'},v487Feed:{tab:'history',registerOpen:false},navigator:{onLine:true},DairyAIRegister486:{icon:()=>''},esc:String};
 vm.runInNewContext(collector.slice(collector.indexOf(' function v487FeedAction('),collector.indexOf(' function v509CollectorRecent(')),context);
 const r={id:8,farmer_id:9,total_amount:'400',can_delete:true};assert.equal(context.v487FeedAction(r),'');context.v487Feed.tab='quick';context.v487Feed.registerOpen=true;
 assert.match(context.v487FeedAction(r),/data-v487-feed-delete="8"/);
 assert.equal(context.v487FeedAction({...r,can_delete:false}), '');
 assert.match(context.v487FeedAction({...r,can_delete:false,can_request_cancel:true}),/data-v486-feed-request="8"/);
 assert.equal((collector.match(/start\(\)\.catch\(/g)||[]).length,1,'delete cannot reboot app');
});
