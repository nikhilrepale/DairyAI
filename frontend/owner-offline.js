/* User-scoped, bounded IndexedDB read cache for the owner workspace. */
(() => {
  'use strict';
  const DB_NAME = 'dairyai-owner-offline-v1';
  const STORE = 'records';
  const MAX_RECORDS = 80;
  const MAX_RECORD_BYTES = 2 * 1024 * 1024;
  const MAX_SCOPE_BYTES = 20 * 1024 * 1024;
  let opening;

  function db() {
    if (!('indexedDB' in window)) return Promise.reject(new Error('IndexedDB unavailable'));
    if (!opening) opening = new Promise((resolve, reject) => {
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = () => {
        if (!request.result.objectStoreNames.contains(STORE)) {
          request.result.createObjectStore(STORE, {keyPath: 'key'});
        }
      };
      request.onsuccess = () => {
        const database = request.result;
        database.onversionchange = () => { database.close(); opening = null; };
        resolve(database);
      };
      request.onerror = () => {opening=null;reject(request.error || new Error('IndexedDB open failed'));};
      request.onblocked = () => {opening=null;reject(new Error('IndexedDB upgrade blocked'));};
    });
    return opening;
  }

  function keyFor(scope, path) { return `read|${scope}|${path}`; }
  async function getSnapshot(scope, path) {
    if (!scope) return undefined;
    const database = await db();
    return new Promise((resolve, reject) => {
      const request = database.transaction(STORE, 'readonly').objectStore(STORE).get(keyFor(scope, path));
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error || new Error('IndexedDB read failed'));
    });
  }

  async function get(scope, path) { return (await getSnapshot(scope,path))?.value; }

  async function revision(scope) {
    if(!scope)return 0;
    const database=await db();
    return new Promise((resolve,reject)=>{
      const req=database.transaction(STORE,'readonly').objectStore(STORE).get('revision|'+scope);
      req.onsuccess=()=>resolve(req.result?.revision||0);req.onerror=()=>reject(req.error);
    });
  }

  async function put(scope, path, value, expectedRevision) {
    if (!scope) return false;
    let serialized;
    try { serialized = JSON.stringify(value); } catch (_) { return false; }
    const bytes = new TextEncoder().encode(serialized).byteLength;
    if (bytes > MAX_RECORD_BYTES) return false;
    const database = await db();
    const prefix = `read|${scope}|`;
    return new Promise((resolve, reject) => {
      const transaction = database.transaction(STORE, 'readwrite');
      const store = transaction.objectStore(STORE);
      let saved=false;
      const check=store.get('revision|'+scope);
      check.onsuccess=()=>{
      if(expectedRevision!==undefined&&(check.result?.revision||0)!==expectedRevision)return;
      saved=true;
      store.put({key: keyFor(scope, path), kind: 'read', scope, path, value, bytes, savedAt: Date.now(), dirty:false});
      if(path.startsWith('/api/v3/owner/workflow/')||path.startsWith('/api/v3/owner/term-ledger/')){
        for(const entry of [...(Array.isArray(value?.rows)?value.rows:[]),...(value?.entry?[value.entry]:[])]){
          if(entry.id&&entry.milk_type&&milkIdentity(entry))store.put({key:'milk-known|'+scope+'|'+milkIdentity(entry),entry,savedAt:Date.now()});
        }
      }
      // Maintain lightweight metadata so every small GET does not clone up
      // to 20 MB of cached invoices into memory. One migration read on upgrade.
      const indexKey='read-meta|'+scope,index=store.get(indexKey);
      const prune=records=>{
        const fresh={key:keyFor(scope,path),path,bytes,savedAt:Date.now()};
        const essential=r=>['/api/customers','/api/v3/centers','/api/feed/products','/api/v3/banks/directory','/api/v2/milk-sales/buyers'].includes(r.path);
        const sorted=[...records.filter(r=>r.key!==fresh.key),fresh].sort((a,b)=>Number(essential(b))-Number(essential(a))||b.savedAt-a.savedAt);
        let used=0;const retained=[];
        sorted.forEach((r,i)=>{used+=r.bytes||0;if(i>=MAX_RECORDS||used>MAX_SCOPE_BYTES)store.delete(r.key);else retained.push({key:r.key,path:r.path,bytes:r.bytes,savedAt:r.savedAt});});
        store.put({key:indexKey,records:retained});
      };
      index.onsuccess=()=>{
        const keys=store.getAllKeys(IDBKeyRange.bound(prefix,prefix+'\uffff'));
        keys.onsuccess=()=>{
          const meta=index.result?.records;
          const expected=new Set([...(meta||[]).map(r=>r.key),keyFor(scope,path)]);
          if(meta&&keys.result.length===expected.size&&keys.result.every(k=>expected.has(k)))prune(meta);
          else{const records=store.getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));records.onsuccess=()=>prune(records.result);}
        };
      };
      };
      transaction.oncomplete = () => resolve(saved);
      transaction.onerror = () => reject(transaction.error || new Error('IndexedDB write failed'));
      transaction.onabort = () => reject(transaction.error || new Error('IndexedDB write aborted'));
    });
  }

  // Keep snapshots available during outages; mark affected data stale instead of
  // deleting it. Master lists are unaffected by routine milk writes.
  function affectsRead(write, read) {
    if(write.includes('/preview')||write.startsWith('/api/auth/'))return false;
    if(read==='/api/v3/banks/directory'&&/^\/api\/(?:v3\/owner\/(?:workflow|term-ledger)|v3\/collector\/collections|feed\/(?:sales|purchases))(?:\/|$)/.test(write))return false;
    // Buyer choices change only on sale writes (including the legacy dispatch path).
    if(read==='/api/v2/milk-sales/buyers')return /^\/api\/v2\/(?:milk-sales|dispatch)(?:\/|$)/.test(write);
    const master=['/api/customers','/api/v3/centers','/api/feed/products'].includes(read);
    // Manual creation stages a milk record for review and does not post a
    // ledger entry. /api/customers DOES include balances, so other milk
    // mutations (confirmation/correction) must invalidate it.
    if(['/api/v3/owner/workflow/manual','/api/v3/owner/workflow/manual/batch'].includes(write)){
      if(master||read.startsWith('/api/v3/owner/workflow/term?')||read.startsWith('/api/v3/owner/workflow/term/farmer/'))return false;
      return true;
    }
    if(/^\/api\/(?:v3\/owner\/(?:workflow|term-ledger\/milk)|v3\/collector\/collections)(?:\/|$)/.test(write)){
      if(read==='/api/v3/centers'||read==='/api/feed/products')return false;
      return true;
    }
    if(/^\/api\/feed\/(?:sales|purchases)(?:\/|$)/.test(write)&&master)return read!=='/api/v3/centers';
    return true; // unfamiliar mutations: conservative invalidation
  }
  async function invalidateWrite(scope,write) {
    if (!scope) return;
    const database = await db(), prefix = 'read|'+scope+'|';
    return new Promise((resolve, reject) => {
      const tx = database.transaction(STORE, 'readwrite'), store = tx.objectStore(STORE);
      const key='revision|'+scope, version=store.get(key);
      version.onsuccess=()=>store.put({key,revision:(version.result?.revision||0)+1});
      const req = store.openCursor(IDBKeyRange.bound(prefix, prefix+'\uffff'));
      req.onsuccess = () => {
        const cursor = req.result;
        if (!cursor) return;
        const r = cursor.value;
        if (!r.dirty&&affectsRead(write,r.path))cursor.update({...r,dirty:true});
        cursor.continue();
      };
      tx.oncomplete = resolve; tx.onerror = () => reject(tx.error); tx.onabort = () => reject(tx.error);
    });
  }
  const invalidateFinancial=scope=>invalidateWrite(scope,'/api/v3/owner/workflow/manual/batch');

  async function tokenKey(token) {
    if (!token || !globalThis.crypto?.subtle || !globalThis.TextEncoder) return '';
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token));
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
  }

  async function getSession(token) {
    const fingerprint = await tokenKey(token);
    if (!fingerprint) return undefined;
    const database = await db();
    return new Promise((resolve, reject) => {
      const request = database.transaction(STORE, 'readonly').objectStore(STORE).get(`session|${fingerprint}`);
      request.onsuccess = () => resolve(request.result?.value);
      request.onerror = () => reject(request.error || new Error('IndexedDB session read failed'));
    });
  }

  async function putSession(token, value) {
    const fingerprint = await tokenKey(token);
    if (!fingerprint) return false;
    const database = await db();
    return new Promise((resolve, reject) => {
      const transaction = database.transaction(STORE, 'readwrite');
      transaction.objectStore(STORE).put({key: `session|${fingerprint}`, kind: 'session', value, savedAt: Date.now()});
      transaction.oncomplete = () => resolve(true);
      transaction.onerror = () => reject(transaction.error || new Error('IndexedDB session write failed'));
      transaction.onabort = () => reject(transaction.error || new Error('IndexedDB session write aborted'));
    });
  }

  async function clearScope(scope) {
    if (!scope) return;
    const database = await db();
    const prefix = `read|${scope}|`;
    return new Promise((resolve, reject) => {
      const transaction = database.transaction(STORE, 'readwrite');
      const store = transaction.objectStore(STORE);
      store.delete('read-meta|'+scope);warmedMilkScopes.delete(scope);
      const rev=store.get('revision|'+scope);
      rev.onsuccess=()=>store.put({key:'revision|'+scope,revision:(rev.result?.revision||0)+1});
      const request = store.getAllKeys(IDBKeyRange.bound(prefix, `${prefix}\uffff`));
      request.onsuccess = () => request.result.forEach(key => store.delete(key));
      const ackPrefix='ack|'+scope+'|',acks=store.getAllKeys(IDBKeyRange.bound(ackPrefix,ackPrefix+'\uffff'));
      acks.onsuccess=()=>acks.result.forEach(key=>store.delete(key));
      const pp='progress-ack|'+scope+'|',pr=store.getAllKeys(IDBKeyRange.bound(pp,pp+'\uffff'));pr.onsuccess=()=>pr.result.forEach(key=>store.delete(key));
      const dp='progress-deleted|'+scope+'|',dr=store.getAllKeys(IDBKeyRange.bound(dp,dp+'\uffff'));dr.onsuccess=()=>dr.result.forEach(key=>store.delete(key));
      const knownPrefix='milk-known|'+scope+'|',known=store.getAllKeys(IDBKeyRange.bound(knownPrefix,knownPrefix+'\uffff'));
      known.onsuccess=()=>known.result.forEach(key=>store.delete(key));
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error || new Error('IndexedDB clear failed'));
    });
  }

  async function clearSession(token) {
    const fingerprint = await tokenKey(token);
    if (!fingerprint) return;
    const database = await db();
    return new Promise((resolve, reject) => {
      const transaction = database.transaction(STORE, 'readwrite');
      transaction.objectStore(STORE).delete(`session|${fingerprint}`);
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error || new Error('IndexedDB session clear failed'));
    });
  }

  // Outbox records have a separate prefix and are never evicted by read-cache limits.
  async function queueWrite(scope, operation, draftKey = null) {
    if (!scope || !operation.id) throw new Error('Missing account or operation ID');
    const database = await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite');
      const store=tx.objectStore(STORE);
      store.put({...operation,key:`outbox|${scope}|${operation.id}`,scope});
      if(draftKey)store.delete(`draft|${scope}|${draftKey}`);
      tx.oncomplete=()=>resolve();tx.onabort=tx.onerror=()=>reject(tx.error||new Error('Outbox write failed'));
    });
  }
  async function enqueueFeed(scope, operation, draftKey=null) {
    const database=await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),s=tx.objectStore(STORE),prefix='outbox|'+scope+'|';
      let duplicate=null;
      const q=s.getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));
      const sales=x=>x.path==='/api/feed/sales'?[x.body]:x.path==='/api/feed/sales/bulk'?x.body.sales||[]:[];
      q.onsuccess=()=>{
        const current=sales(operation);
        duplicate=q.result.find(x=>x.id!==operation.id&&sales(x).some(a=>current.some(b=>a.sale_date===b.sale_date&&Number(a.customer_id)===Number(b.customer_id)&&a.items.some(i=>b.items.some(j=>Number(i.product_id)===Number(j.product_id))))));
        if(!duplicate){s.put({...operation,key:prefix+operation.id,scope});if(draftKey)s.delete('draft|'+scope+'|'+draftKey);}
      };
      tx.oncomplete=()=>resolve(duplicate||null);tx.onabort=tx.onerror=()=>reject(tx.error||Error('Feed save failed'));
    });
  }
  // Atomic natural-key guard for new entries across tabs.
  const milkIdentity = b => b && (b.expected_farmer_id??b.farmer_id) && (b.collection_date??b.date) && b.shift ?
    [Number(b.expected_farmer_id??b.farmer_id), b.collection_date??b.date, b.shift, b.milk_type||''].join('|') : null;
  const sameMilk = (a,b) => {
    const x=milkIdentity(a),y=milkIdentity(b);
    return !!(x&&y&&(x===y||(!a.milk_type||!b.milk_type)&&x.split('|').slice(0,3).join('|')===y.split('|').slice(0,3).join('|')));
  };
  function existingMilk(store,scope,body,done){
    const prefix=kind=>kind+'|'+scope+'|';
    const queue=store.getAll(IDBKeyRange.bound(prefix('outbox'),prefix('outbox')+'\uffff'));
    const known=store.get(prefix('milk-known')+milkIdentity(body));
    let pending=2;
    const finish=()=>{
      if(--pending)return;
      const queued=queue.result.find(r=>r.path?.endsWith('/manual')&&sameMilk(r.body,body));
      done(queued?{...queued.body,local:true,error:queued.error||null}:known.result?.entry||null);
    };
    [queue,known].forEach(r=>r.onsuccess=finish);
  }
  const warmedMilkScopes=new Map();
  function warmMilkIndex(scope){
    if(!warmedMilkScopes.has(scope)){
      const work=db().then(database=>new Promise((resolve,reject)=>{
        const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE);
        const prefix='read|'+scope+'|',req=store.getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));
        const ackPrefix='ack|'+scope+'|',acks=store.getAll(IDBKeyRange.bound(ackPrefix,ackPrefix+'\uffff'));
        acks.onsuccess=()=>{for(const ack of acks.result){const entry={...ack.operation?.body,...ack.record};if(entry.state==='CANCELLED'||entry.cancelled)continue;if(entry.milk_type&&milkIdentity(entry)){const key='milk-known|'+scope+'|'+milkIdentity(entry),existing=store.get(key);existing.onsuccess=()=>{if(!existing.result)store.put({key,entry,savedAt:ack.savedAt});};}}};
        req.onsuccess=()=>{
          for(const snapshot of req.result.sort((a,b)=>a.savedAt-b.savedAt)){
            if(snapshot.dirty||!/^\/api\/v3\/owner\/(workflow|term-ledger)\//.test(snapshot.path))continue;
            const value=snapshot.value;
            for(const entry of [...(Array.isArray(value?.rows)?value.rows:[]),...(value?.entry?[value.entry]:[])]){
              if(entry.id&&entry.milk_type&&milkIdentity(entry)){
                const key='milk-known|'+scope+'|'+milkIdentity(entry),existing=store.get(key);
                existing.onsuccess=()=>{if(!existing.result)store.put({key,entry,savedAt:snapshot.savedAt});};
              }
            }
          }
        };
        tx.oncomplete=resolve;tx.onerror=tx.onabort=()=>reject(tx.error||Error('Milk cache migration failed'));
      })).catch(error=>{warmedMilkScopes.delete(scope);throw error;});
      warmedMilkScopes.set(scope,work);
    }
    return warmedMilkScopes.get(scope);
  }
  async function findMilk(scope,body){
    await warmMilkIndex(scope);
    const database=await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readonly');let found;
      existingMilk(tx.objectStore(STORE),scope,body,entry=>found=entry);
      tx.oncomplete=()=>resolve(found);tx.onerror=tx.onabort=()=>reject(tx.error||Error('Milk lookup failed'));
    });
  }
  // Authoritative absence is a tombstone, not a missing cache entry. A
  // legacy snapshot or receipt must never resurrect a deleted collection.
  async function rememberMilk(scope,body,entry,expectedRevision){
    if(!milkIdentity(body))return;
    const database=await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE);
      const check=store.get('revision|'+scope);
      check.onsuccess=()=>{
        if(expectedRevision!==undefined&&(check.result?.revision||0)!==expectedRevision)return;
        store.put({key:'milk-known|'+scope+'|'+milkIdentity(body),entry:entry||null,savedAt:Date.now()});
      };
      tx.oncomplete=resolve;tx.onerror=tx.onabort=()=>reject(tx.error||Error('Milk cache failed'));
    });
  }
  async function forgetMilkById(scope,id){
    if(!scope||!id)return;
    await warmMilkIndex(scope);
    const database=await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE);
      const version=store.get('revision|'+scope);
      version.onsuccess=()=>store.put({key:'revision|'+scope,revision:(version.result?.revision||0)+1});
      for(const kind of ['milk-known','ack']){
        const prefix=kind+'|'+scope+'|',req=store.openCursor(IDBKeyRange.bound(prefix,prefix+'\uffff'));
        req.onsuccess=()=>{const cur=req.result;if(!cur)return;const item=cur.value;
          if(Number((kind==='ack'?item.record:item.entry)?.id)===Number(id)){
            if(kind==='ack')cur.delete();else cur.update({...item,entry:null,savedAt:Date.now()});
          }cur.continue();
        };
      }
      tx.oncomplete=resolve;tx.onerror=tx.onabort=()=>reject(tx.error||Error('Milk cache invalidation failed'));
    });
  }
  async function enqueueMilk(scope,operation,draftKey){
    if(!scope||!operation.id||!milkIdentity(operation.body)||!operation.body.milk_type)throw Error('Missing milk identity');
    await warmMilkIndex(scope);
    const database=await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE);
      let duplicate;
      existingMilk(store,scope,operation.body,entry=>{
        if(entry){duplicate=entry;return;}
        store.put({...operation,key:'outbox|'+scope+'|'+operation.id,scope});
        if(draftKey)store.delete('draft|'+scope+'|'+draftKey);
      });
      tx.oncomplete=()=>resolve(duplicate||null);
      tx.onerror=tx.onabort=()=>reject(tx.error||Error('Milk save failed'));
    });
  }
  // Drafts use their own prefix so read cache eviction never discards them.
  async function draftWrite(scope,key,draft){
    if(!scope||!key)throw Error('Missing draft scope or key');
    const database=await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE),address=`draft|${scope}|${key}`;
      if(draft)store.put({key:address,scope,draft});else store.delete(address);
      tx.oncomplete=resolve;tx.onabort=tx.onerror=()=>reject(tx.error||Error('Draft write failed'));
    });
  }
  async function draftList(scope){
    if(!scope)return [];
    const database=await db(),prefix=`draft|${scope}|`;
    return new Promise((resolve,reject)=>{
      const req=database.transaction(STORE,'readonly').objectStore(STORE).getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));
      req.onsuccess=()=>resolve(req.result.map(r=>r.draft));req.onerror=()=>reject(req.error);
    });
  }
  async function queueList(scope) {
    if(!scope)return [];
    const database=await db(), prefix=`outbox|${scope}|`;
    return new Promise((resolve,reject)=>{
      const req=database.transaction(STORE,'readonly').objectStore(STORE).getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));
      req.onsuccess=()=>resolve(req.result.sort((a,b)=>a.at-b.at));req.onerror=()=>reject(req.error);
    });
  }
  async function queueRemove(scope,id) {
    const database=await db();return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite');tx.objectStore(STORE).delete(`outbox|${scope}|${id}`);
      tx.oncomplete=()=>resolve();tx.onabort=tx.onerror=()=>reject(tx.error);
    });
  }
  // Atomically persist a server receipt and remove its local outbox record.
  // Receipts are a display cache, not a second pending queue.
  async function queueAcknowledgeMany(scope,acknowledgements) {
    const database=await db(),prefix='ack|'+scope+'|';
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE);
      for(const {operation,record} of acknowledgements){
        // Do not retain retry metadata or unnecessary payload fields.
        store.put({key:prefix+operation.id,operation:{id:operation.id,body:operation.body},record,savedAt:Date.now()});
        if(operation.path?.endsWith('/manual')||operation.body?.collection_date&&operation.body?.milk_type)store.put({key:'progress-ack|'+scope+'|'+operation.body.collection_date+'|'+operation.id,operation:{id:operation.id,body:operation.body},record,savedAt:Date.now()});
        if(record?.id&&milkIdentity({...operation.body,...record}))store.put({key:'milk-known|'+scope+'|'+milkIdentity({...operation.body,...record}),entry:record.state==='CANCELLED'||record.cancelled?null:{...operation.body,...record},savedAt:Date.now()});
        store.delete('outbox|'+scope+'|'+operation.id);
      }
      const progressPrefix='progress-ack|'+scope+'|',progressReq=store.getAll(IDBKeyRange.bound(progressPrefix,progressPrefix+'\uffff'));
      progressReq.onsuccess=()=>progressReq.result.sort((a,b)=>b.savedAt-a.savedAt).filter((r,i)=>i>=5000||r.savedAt<Date.now()-7*86400000).forEach(r=>store.delete(r.key));
      const req=store.getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));
      req.onsuccess=()=>req.result.sort((a,b)=>b.savedAt-a.savedAt).slice(3000).forEach(r=>store.delete(r.key));
      tx.oncomplete=resolve;tx.onabort=tx.onerror=()=>reject(tx.error||Error('Acknowledgement write failed'));
    });
  }
  async function queueAndAcks(scope,progress=false,day,lookback=0){
    const prior=day&&lookback?new Date(Date.parse(day+"T12:00:00Z")-lookback*86400000).toISOString().slice(0,10):day;
    const database=await db(),ackPrefix=(progress?'progress-ack|':'ack|')+scope+'|'+(progress&&day?day+'|':''),queuePrefix='outbox|'+scope+'|';
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readonly'),store=tx.objectStore(STORE);
      const acks=store.getAll(IDBKeyRange.bound(progress&&prior?'progress-ack|'+scope+'|'+prior+'|':ackPrefix,ackPrefix+'\uffff'));
      const queue=store.getAll(IDBKeyRange.bound(queuePrefix,queuePrefix+'\uffff'));
      const dp='progress-deleted|'+scope+'|',deletes=progress?store.getAll(IDBKeyRange.bound(dp,dp+'\uffff')):null;
      tx.oncomplete=()=>resolve({receipts:acks.result,queue:queue.result.sort((a,b)=>a.at-b.at),...(deletes?{deletes:deletes.result}:{})});
      tx.onabort=tx.onerror=()=>reject(tx.error);
    });
  }
  async function progressDelete(scope,id,version){
    const database=await db(),prefix='progress-deleted|'+scope+'|';
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE);
      store.put({key:prefix+id,deleted_id:Number(id),version:Number(version),savedAt:Date.now()});
      const old=store.getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));old.onsuccess=()=>old.result.filter(r=>r.savedAt<Date.now()-7*86400000).forEach(r=>store.delete(r.key));
      tx.oncomplete=resolve;tx.onabort=tx.onerror=()=>reject(tx.error);
    });
  }
  async function ackRetire(scope,ids){
    if(!ids.length)return;
    const database=await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE);
      for(const id of ids)store.delete('ack|'+scope+'|'+id);
      tx.oncomplete=resolve;tx.onabort=tx.onerror=()=>reject(tx.error);
    });
  }
  // Older browsers without Web Locks use an atomic renewable IDB lease.
  async function withSyncLock(scope, run) {
    const database=await db(), key='outbox-lock|'+scope, owner=String(Date.now())+Math.random();
    const update=(release=false)=>new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'), store=tx.objectStore(STORE), req=store.get(key);
      let ok=false;
      req.onsuccess=()=>{
        const value=req.result;
        if(release){if(value?.owner===owner)store.delete(key);return;}
        if(!value||value.owner===owner||value.expires<Date.now()){store.put({key,owner,expires:Date.now()+90000});ok=true;}
      };
      tx.oncomplete=()=>resolve(ok);tx.onerror=tx.onabort=()=>reject(tx.error||Error('Queue lock failed'));
    });
    if(!await update())return false;
    const timer=setInterval(()=>{void update().catch(()=>{})},15000);
    try{await run();return true;}finally{clearInterval(timer);await update(true).catch(()=>{});}
  }
  // A saved typing draft is not a submitted outbox operation. Read both atomically.
  async function pendingSnapshot(scope){
    if(!scope)throw Error('Missing account scope');
    const database=await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readonly'),store=tx.objectStore(STORE);
      const rows=kind=>store.getAll(IDBKeyRange.bound(kind+'|'+scope+'|',kind+'|'+scope+'|\uffff'));
      const queue=rows('outbox'),drafts=rows('draft'),archives=rows('archive');
      tx.oncomplete=()=>resolve({queue:queue.result,drafts:drafts.result.map(r=>r.draft),archives:archives.result});
      tx.onabort=tx.onerror=()=>reject(tx.error||Error('Pending records read failed'));
    });
  }
  // Compare the exact payload shown to the owner, move atomically, and retain every field.
  // Never discard a submitted operation that has not reached a definitive review state.
  async function archivePending(scope,kind,expected){
    if(!scope||!['draft','outbox'].includes(kind)||!expected)throw Error('Invalid recovery request');
    const id=kind==='draft'?expected.key:expected.id;
    if(!id)throw Error('Missing recovery record');
    const database=await db(),key=kind+'|'+scope+'|'+id;
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE),req=store.get(key);
      let archived=false;
      req.onsuccess=()=>{
        const row=req.result;
        if(!row||JSON.stringify(kind==='draft'?row.draft:row)!==JSON.stringify(expected))return;
        if(kind==='outbox'&&(!row.error||row.retry_exhausted))return;
        const archiveKey='archive|'+scope+'|'+Date.now()+'|'+Math.random()+'|'+kind+'|'+id;
        store.put({key:archiveKey,scope,kind,source:row,archived_at:new Date().toISOString()});
        store.delete(key);archived=true;
      };
      tx.oncomplete=()=>resolve(archived);tx.onerror=tx.onabort=()=>reject(tx.error||Error('Could not preserve record'));
    });
  }
  async function retryPending(scope,expected){
    if(!scope||!expected?.id)throw Error('Invalid retry');
    const database=await db(),key='outbox|'+scope+'|'+expected.id;
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE),req=store.get(key);
      let updated=false;
      req.onsuccess=()=>{const row=req.result;if(!row?.error||JSON.stringify(row)!==JSON.stringify(expected))return;
        store.put({...row,error:null,retry_exhausted:false,next_attempt_at:0});updated=true;};
      tx.oncomplete=()=>resolve(updated);tx.onerror=tx.onabort=()=>reject(tx.error||Error('Retry failed'));
    });
  }
  async function restoreDraft(scope,archiveKey){
    if(!scope||!archiveKey.startsWith('archive|'+scope+'|'))throw Error('Invalid recovery record');
    const database=await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readwrite'),store=tx.objectStore(STORE),req=store.get(archiveKey);
      let restored=false;
      req.onsuccess=()=>{
        const row=req.result,source=row?.source;
        if(row?.kind!=='draft'||!source?.key?.startsWith('draft|'+scope+'|'))return;
        const current=store.get(source.key);
        current.onsuccess=()=>{if(current.result)return;store.put(source);store.delete(archiveKey);restored=true;};
      };
      tx.oncomplete=()=>resolve(restored);tx.onerror=tx.onabort=()=>reject(tx.error||Error('Restore failed'));
    });
  }
  async function recoverySnapshot(scope){
    if(!scope)throw Error('Missing account scope');
    const database=await db();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readonly'),store=tx.objectStore(STORE);
      const rows=kind=>store.getAll(IDBKeyRange.bound(kind+'|'+scope+'|',kind+'|'+scope+'|\uffff'));
      const queue=rows('outbox'),drafts=rows('draft'),receipts=rows('ack'),archives=rows('archive');
      tx.oncomplete=()=>resolve({format:'dairyai-recovery-v1',scope,
        queue:queue.result,drafts:drafts.result,receipts:receipts.result,archives:archives.result,exported_at:new Date().toISOString()});
      tx.onerror=tx.onabort=()=>reject(tx.error||Error('Recovery read failed'));
    });
  }
  async function askForDurableStorage(){
    return navigator.storage?.persist ? !!(await navigator.storage.persist()) : false;
  }
  window.DairyAIOwnerOffline = Object.freeze({get, getSnapshot, revision, put, affectsRead, invalidateWrite, invalidateFinancial, queueAcknowledgeMany, queueAndAcks, progressDelete, ackRetire, getSession, putSession, clearScope, clearSession, queueWrite, enqueueFeed, enqueueMilk, findMilk, rememberMilk, forgetMilkById, queueList, queueRemove, draftWrite, draftList, withSyncLock, pendingSnapshot, archivePending, retryPending, restoreDraft, recoverySnapshot, askForDurableStorage});
})();
