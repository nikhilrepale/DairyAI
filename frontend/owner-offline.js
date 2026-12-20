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
      const request = store.getAll(IDBKeyRange.bound(prefix, `${prefix}\uffff`));
      request.onsuccess = () => {
        const essential = r => ['/api/customers','/api/v3/centers','/api/feed/products','/api/v3/banks/directory'].includes(r.path);
        const records = request.result.sort((a, b) => Number(essential(b))-Number(essential(a)) || b.savedAt - a.savedAt);
        let used = 0;
        records.forEach((record, index) => {
          used += record.bytes || 0;
          if (index >= MAX_RECORDS || used > MAX_SCOPE_BYTES) store.delete(record.key);
        });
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
      const rev=store.get('revision|'+scope);
      rev.onsuccess=()=>store.put({key:'revision|'+scope,revision:(rev.result?.revision||0)+1});
      const request = store.getAllKeys(IDBKeyRange.bound(prefix, `${prefix}\uffff`));
      request.onsuccess = () => request.result.forEach(key => store.delete(key));
      const ackPrefix='ack|'+scope+'|',acks=store.getAllKeys(IDBKeyRange.bound(ackPrefix,ackPrefix+'\uffff'));
      acks.onsuccess=()=>acks.result.forEach(key=>store.delete(key));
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
        store.delete('outbox|'+scope+'|'+operation.id);
      }
      const req=store.getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));
      req.onsuccess=()=>req.result.sort((a,b)=>b.savedAt-a.savedAt).slice(3000).forEach(r=>store.delete(r.key));
      tx.oncomplete=resolve;tx.onabort=tx.onerror=()=>reject(tx.error||Error('Acknowledgement write failed'));
    });
  }
  async function queueAndAcks(scope){
    const database=await db(),ackPrefix='ack|'+scope+'|',queuePrefix='outbox|'+scope+'|';
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(STORE,'readonly'),store=tx.objectStore(STORE);
      const acks=store.getAll(IDBKeyRange.bound(ackPrefix,ackPrefix+'\uffff'));
      const queue=store.getAll(IDBKeyRange.bound(queuePrefix,queuePrefix+'\uffff'));
      tx.oncomplete=()=>resolve({receipts:acks.result,queue:queue.result.sort((a,b)=>a.at-b.at)});
      tx.onabort=tx.onerror=()=>reject(tx.error);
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
  window.DairyAIOwnerOffline = Object.freeze({get, getSnapshot, revision, put, affectsRead, invalidateWrite, invalidateFinancial, queueAcknowledgeMany, queueAndAcks, ackRetire, getSession, putSession, clearScope, clearSession, queueWrite, queueList, queueRemove, draftWrite, draftList, withSyncLock});
})();
