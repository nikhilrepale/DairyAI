'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require('jsdom');
const app=fs.readFileSync(require.resolve('../app.js'),'utf8');
const source=fs.readFileSync(require.resolve('../ecosystem/register-v486.js'),'utf8');
const env=()=>new JSDOM('<main id="view"></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true});
test('v523 catalog skips used/inactive purchases, permits empty stock purchase, sale excludes empty stock and never changes typed draft to different product',()=>{
 const dom=env(),w=dom.window,d=w.document;
 try{
  w.eval(source);
  const items=[{id:1,product_name:'A',active:true,available_quantity:5,purchase_price:100},{id:2,product_name:'B',active:true,available_quantity:0,purchase_price:200},{id:3,product_name:'C',active:false,available_quantity:15},{id:4,product_name:'D',active:true,available_quantity:9,purchase_price:300}];
  d.querySelector('#view').innerHTML='<select id="buy"></select><input id="qty"><select id="sale"></select>';
  const buy=d.querySelector('#buy'),sale=d.querySelector('#sale'),qty=d.querySelector('#qty'),used=new Set([1]);
  w.DairyAIRegister486.productChoices(buy,items,undefined,{purchase:true,keyboard:true,compactMeta:true,filter:p=>!used.has(p.id)});
  assert.deepEqual([...buy.options].map(o=>o.value),['','2','4']);
  assert.ok(d.querySelector('.v523-product-meta').textContent.includes('200'));
  used.add(2);buy._v523RefreshCandidates();assert.equal(buy.value,'4');used.add(4);buy._v523RefreshCandidates();assert.equal(buy.value,'');
  w.DairyAIRegister486.productChoices(sale,items,undefined,{keyboard:true,quantity:qty});
  assert.deepEqual([...sale.options].map(o=>o.value),['','1','4']);sale.value='1';qty.value='3';
  sale._v518UpdateProducts(items.map(p=>p.id===1?{...p,available_quantity:0}:p));
  assert.equal(sale.value,'');assert.equal(qty.value,'3');
 }finally{dom.window.close();}
});
test('v523 milk progress displays scoped entries and actual litres; discards a stale shift response',async()=>{
 const dom=env(),w=dom.window,d=w.document;
 try{
  w.eval(source);const host=d.querySelector('#view');let release;
  const base={start:'2026-12-28',end:'2026-12-28',center_id:2};
  const morning=w.DairyAIRegister486.progress(host,{params:{...base,shift:'morning'},api:()=>new Promise(r=>{release=r;})});
  await w.DairyAIRegister486.progress(host,{params:{...base,shift:'evening'},api:async()=>({today_count:50,entry_count:3,remaining:8,total_litres:12.5})});
  release({today_count:99,entry_count:99,remaining:0,total_litres:900});await morning;
  assert.deepEqual([...host.querySelectorAll('b')].map(b=>b.textContent),['3','8 ›','12.5']);
 }finally{dom.window.close();}
});
test('v523 cache first only for clean tenant snapshots, refreshes expired reads, rejects account switch',async()=>{
 const dom=env(),w=dom.window;
 try{
  let scope='a',calls=[],snapshot={value:['cached'],dirty:false,savedAt:Date.now()},pending;
  Object.assign(w,{state:{token:'a'},ownerOfflineScope:()=>scope,ownerDataRevision:0,OWNER_MASTER_TTL:60000,OWNER_CHECK_TTL:10000,ownerSnapshot:()=>pending||Promise.resolve(snapshot),ownerSnapshotFresh:(s,ttl)=>Date.now()-s.savedAt<ttl,api:async(path,_method,_body,options)=>{calls.push([path,options]);return ['server'];}});
  w.eval(app.slice(app.indexOf('const v523FeedReadPaths='),app.indexOf('function ownerSnapshotFresh(')));
  assert.deepEqual(await w.v523FeedRead('/api/feed/products'),['cached']);assert.equal(calls.length,0);
  snapshot.dirty=true;assert.deepEqual(await w.v523FeedRead('/api/feed/products'),['server']);assert.equal(calls.length,1);
  snapshot.dirty=false;snapshot.savedAt=0;let refreshed;
  assert.deepEqual(await w.v523FeedRead('/api/feed/products',r=>refreshed=r),['cached']);await Promise.resolve();assert.deepEqual(refreshed,['server']);
  let release;pending=new Promise(r=>release=r);const read=w.v523FeedRead('/api/feed/products');scope='b';w.state.token='b';release(snapshot);
  await assert.rejects(read,/Account changed/);
 }finally{dom.window.close();}
});
test('v523 farmer list appends instead of replacing and search resets to first page',async()=>{
 const dom=env(),w=dom.window,d=w.document,$=s=>d.querySelector(s);
 try{
  $('#view').innerHTML='<div id="farmerRegisterStatus"></div><div class="farmer-register-scroll"><table><tbody id="farmerRegisterBody"></tbody></table></div>';
  let offsets=[];const fr={rows:[],q:'',center:'',bakshis:'',seq:0};
  Object.assign(w,{$,farmerRegister:fr,state:{page:'customers'},ownerOfflineScope:()=>'one',t:(_m,en)=>en,renderFarmerRegisterRows(){},api:async p=>{const q=new URLSearchParams(p.split('?')[1]),offset=Number(q.get('offset'));offsets.push(offset);return {rows:q.get('q')?[{id:80}]:Array.from({length:30},(_,i)=>({id:offset+i+1})),total:60,next_offset:q.get('q')||offset?null:30};}});
  w.eval(app.slice(app.indexOf('async function loadFarmerRegister('),app.indexOf('async function customersPage(')));
  await w.loadFarmerRegister();await w.loadFarmerRegister(true);assert.equal(fr.rows.length,60);assert.equal(fr.rows[0].id,1);assert.equal(fr.rows[59].id,60);fr.q='farmer 80';await w.loadFarmerRegister();assert.equal(fr.rows[0].id,80);assert.equal(fr.rows.length,1);assert.deepEqual(offsets,[0,30,0]);
 }finally{dom.window.close();}
});
