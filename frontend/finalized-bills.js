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
 // v499: store just the compact term index, then individual frozen bills
 // on demand. The v496 database/version and records remain compatible.
 async function archiveBudget(){
  let budget=64*MIB;
  try{const e=await navigator.storage?.estimate?.();if(e?.quota)budget=Math.min(budget,Math.max(0,(e.quota-(e.usage||0))*.25));}catch{}
  return budget;
 }
 async function archiveWrite(key,record,detail){
  const budget=await archiveBudget(),d=await db(),now=Date.now();
  if(record.bytes>budget)return false;
  return new Promise((resolve,reject)=>{
   const tx=d.transaction(STORE,'readwrite'),s=tx.objectStore(STORE);
   let accepted=false;
   const get=s.get('term|'+key);
   const erase=k=>{const c=s.index('term').openKeyCursor(IDBKeyRange.only(k));c.onsuccess=()=>{const row=c.result;if(row){s.delete(row.primaryKey);row.continue();}};};
   get.onsuccess=()=>{
    const original=get.result;
    if(!detail&&original){accepted=true;return;} // Never replace an existing archive or delete its details.
    if(detail&&(!original||!original.value.bills.some(b=>Number(b.customer_id)===Number(record.value.customer_id))))return;
    const previous=detail?s.get(record.key):null;
    const proceed=()=>{
     const prior=previous?.result,bytes=detail?original.bytes-(prior?size(prior.value):0)+record.bytes:record.bytes;
     if(bytes>budget)return;
     // Metadata scan uses a cursor, not getAll() (which clones entire term
     // summaries and could itself cause a memory spike).
     const terms=[],cursor=s.openCursor(IDBKeyRange.bound('term|','term|\uffff'));
     cursor.onsuccess=()=>{
      const c=cursor.result;
      if(c){const r=c.value;if(r.term!==key)terms.push({term:r.term,bytes:r.bytes,saved:r.saved});c.continue();return;}
      let used=bytes;
      for(const r of terms.sort((a,b)=>b.saved-a.saved)){
       if(now-r.saved>90*DAY||used+r.bytes>budget)erase(r.term);else used+=r.bytes;
      }
      if(detail){s.put({key:record.key,term:key,value:record.value});s.put({...original,bytes,saved:now});}
      else s.put({key:'term|'+key,term:key,value:record.value,bytes,saved:now});
      accepted=true;
     };
    };
    if(previous)previous.onsuccess=proceed;else proceed();
   };
   tx.oncomplete=()=>resolve(accepted);tx.onerror=tx.onabort=()=>reject(tx.error||Error('Archive write failed'));
  });
 }
 async function putIndex(scope,preview){
  if(!scope||preview.status!=='FINALIZED'||!Array.isArray(preview.bills)||preview.bills.length!==Number(preview.bill_count)||preview.v496Archived)return false;
  const key=termKey(scope,preview.start,preview.end);
  // Explicitly exclude heavy fields from old v498-style full responses.
  const keys=['customer_id','code','name','center_name','has_activity','payout','payout_method','litres','milk_amount','payable','total_deductions','total_earnings','outstanding_total'];
  const value={...preview,compact:true,bills:preview.bills.map(b=>Object.fromEntries(keys.filter(k=>k in b).map(k=>[k,b[k]])))};
  const bytes=size(value);if(bytes>4*MIB)return false;
  return archiveWrite(key,{value,bytes},false);
 }
 async function putBill(scope,start,end,value){
  if(!scope||!value?.customer_id||!value.bill_breakdown||value.start!==start||value.end!==end)return false;
  const key=termKey(scope,start,end),bytes=size(value);
  if(bytes>2*MIB)return false;
  return archiveWrite(key,{key:'bill|'+key+'|'+Number(value.customer_id),value,bytes},true);
 }
 async function usage(){
  const d=await db();return new Promise((resolve,reject)=>{
   let bytes=0;const req=d.transaction(STORE).objectStore(STORE).openCursor(IDBKeyRange.bound('term|','term|\uffff'));
   req.onsuccess=()=>{const c=req.result;if(c){bytes+=c.value.bytes;c.continue();}else resolve(bytes);};req.onerror=()=>reject(req.error);
  });
 }
 window.DairyAIFinalizedBills=Object.freeze({term,bill,put,putIndex,putBill,usage});
})();
