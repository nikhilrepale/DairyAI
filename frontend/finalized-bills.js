/* Disposable finalized bill cache, separate from the durable owner outbox. */
(() => {
 'use strict';
 const NAME='dairyai-finalized-bills-v1', STORE='archive', DAY=86400000, MIB=1048576;
 let opening;
 const termKey=(scope,start,end)=>JSON.stringify([scope,start,end]);
 const size=value=>new TextEncoder().encode(JSON.stringify(value)).byteLength;
 function db(){
  if(!opening)opening=new Promise((resolve,reject)=>{
   const req=indexedDB.open(NAME,1);
   req.onupgradeneeded=()=>{const s=req.result.createObjectStore(STORE,{keyPath:'key'});s.createIndex('term','term');};
   req.onsuccess=()=>{const d=req.result;d.onversionchange=()=>{d.close();opening=null;};resolve(d);};
   req.onerror=()=>reject(req.error);req.onblocked=()=>reject(Error('Archive unavailable'));
  }).catch(e=>{opening=null;throw e;});
  return opening;
 }
 async function read(key){
  const d=await db();return new Promise((resolve,reject)=>{
   const req=d.transaction(STORE,'readonly').objectStore(STORE).get(key);
   req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);
  });
 }
 const summary=b=>{const {milk_lines,bill_breakdown,farmer_receipt,phone,...rest}=b;return rest;};
 async function term(scope,start,end){
  if(!scope)return null;
  const r=await read('term|'+termKey(scope,start,end));
  return r?.value?.status==='FINALIZED'?{...r.value,v496Archived:true}:null;
 }
 async function bill(scope,start,end,id){
  return scope?(await read('bill|'+termKey(scope,start,end)+'|'+Number(id)))?.value||null:null;
 }
 async function put(scope,preview){
  if(!scope||preview.status!=='FINALIZED'||!Array.isArray(preview.bills)||preview.bills.length!==Number(preview.bill_count)||preview.v496Archived)return false;
  const key=termKey(scope,preview.start,preview.end),now=Date.now(),bills=preview.bills.map(b=>({key:'bill|'+key+'|'+Number(b.customer_id),term:key,value:b}));
  const value={...preview,bills:preview.bills.map(summary)};
  const bytes=size(value)+bills.reduce((n,r)=>n+size(r.value),0);
  let budget=64*MIB;
  try{const e=await navigator.storage?.estimate?.();if(e?.quota)budget=Math.min(budget,Math.max(0,(e.quota-(e.usage||0))*.25));}catch{}
  if(bytes>budget)return false;
  const d=await db();
  return new Promise((resolve,reject)=>{
   const tx=d.transaction(STORE,'readwrite'),s=tx.objectStore(STORE),req=s.getAll(IDBKeyRange.bound('term|','term|\uffff'));
   const erase=k=>{const c=s.index('term').openKeyCursor(IDBKeyRange.only(k));c.onsuccess=()=>{const row=c.result;if(row){s.delete(row.primaryKey);row.continue();}};};
   req.onsuccess=()=>{
    const records=req.result.filter(r=>r.term!==key).sort((a,b)=>b.saved-a.saved);
    let used=bytes;
    for(const r of records){if(now-r.saved>90*DAY||used+r.bytes>budget)erase(r.term);else used+=r.bytes;}
    for(const b of bills)s.put(b);
    s.put({key:'term|'+key,term:key,value,bytes,saved:now});
   };
   tx.oncomplete=()=>resolve(true);tx.onerror=tx.onabort=()=>reject(tx.error||Error('Archive write failed'));
  });
 }
 async function usage(){
  const d=await db();return new Promise((resolve,reject)=>{
   const req=d.transaction(STORE).objectStore(STORE).getAll(IDBKeyRange.bound('term|','term|\uffff'));
   req.onsuccess=()=>resolve(req.result.reduce((n,r)=>n+r.bytes,0));req.onerror=()=>reject(req.error);
  });
 }
 window.DairyAIFinalizedBills=Object.freeze({term,bill,put,usage});
})();
