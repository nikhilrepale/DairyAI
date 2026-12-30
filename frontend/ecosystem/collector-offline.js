/* IndexedDB is the local source of truth for *pending* collector work.
   Server confirmation is authoritative for posted collections.
   No tokens, OTPs, or bank details are written here. */
(function (global) {
  'use strict';
  const directActor=(()=>{try{const key=global.sessionStorage?.getItem('dairyai-collector-token');const b=key.split('.')[1].replace(/-/g,'+').replace(/_/g,'/');return Number(JSON.parse(global.atob(b+'='.repeat((4-b.length%4)%4))).platform_actor)||null}catch{return null}})();
  const NAME = 'dairyai-collector-offline-v312'+(directActor?'-admin-'+directActor:'');
  const PREFIX = 'dairyai-offline-v312'+(directActor?'-admin-'+directActor:'');
  const SNAPSHOT_RETENTION_DAYS = 7;
  let opened;
  function open() {
    if (!global.indexedDB) return Promise.reject(Error('या फोनमध्ये सुरक्षित ऑफलाइन नोंदवही उपलब्ध नाही'));
    if (opened) return opened;
    opened = new Promise((resolve, reject) => {
      const request = indexedDB.open(NAME, 2);
      request.onupgradeneeded = () => {
        const db = request.result;
        ['meta', 'snapshots', 'drafts', 'pending', 'feed_pending'].forEach(name => {
          if (!db.objectStoreNames.contains(name)) db.createObjectStore(name, { keyPath: 'key' });
        });
        const pending = request.transaction.objectStore('pending');
        // A partially-created older store may already contain this index.
        if (!pending.indexNames.contains('scope')) {
          pending.createIndex('scope', 'scope', { unique: false });
        }
      };
      request.onsuccess = () => {
        const db = request.result;
        db.onversionchange = () => { db.close(); opened = null; };
        db.onclose = () => { opened = null; };
        resolve(db);
      };
      request.onblocked = () => { opened = null; reject(Error('दुसऱ्या टॅबमधील जुनी DairyAI नोंदवही बंद करून पुन्हा उघडा')); };
      request.onerror = () => { opened = null; reject(request.error || Error('डिव्हाइस स्टोरेज उघडता आले नाही')); };
      request.onabort = () => { opened = null; reject(request.error || Error('डेटाबेस अद्ययावत करणे रद्द झाले')); };
    });
    return opened.catch(error => { opened = null; throw error; });
  }
  async function transaction(name, mode, run) {
    const db = await open();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(name, mode);
      const store = tx.objectStore(name);
      let answer;
      tx.oncomplete = () => resolve(answer);
      tx.onerror = () => reject(tx.error || Error('फोनमध्ये नोंद जतन करता आली नाही'));
      tx.onabort = () => reject(tx.error || Error('फोनमध्ये नोंद जतन रद्द झाली'));
      try { run(store, value => { answer = value; }); } catch (e) { tx.abort(); reject(e); }
    });
  }
  const get = (name, key) => transaction(name, 'readonly', (s, done) => { const r = s.get(key); r.onsuccess = () => done(r.result || null); });
  const put = (name, record) => transaction(name, 'readwrite', s => { s.put(record); });
  const remove = (name, key) => transaction(name, 'readwrite', s => { s.delete(key); });
  function getPrefix(name, prefix) {
    return transaction(name, 'readonly', (s, done) => {
      const r = s.getAll(IDBKeyRange.bound(prefix, prefix + '\uffff'));
      r.onsuccess = () => done(r.result || []);
    });
  }
  function scopeId(device) { return `${device.dairy_id}:${device.user_id}:${device.center.id}`; }
  function rowKey(scope, day, shift, farmerId) { return `${scope}|${day}|${shift}|${farmerId}`; }
  function baseKey(scope, day, shift) { return `${scope}|${day}|${shift}|`; }
  function cleanRow(row) {
    return { id: row.id, code: row.code, name: row.name, milk_category: row.milk_category,
      collection_id: row.collection_id || null, version: row.version || null,
      litres: row.litres ?? null, collector_fat:row.collector_fat??null, collector_snf:row.collector_snf??null, status: row.status || 'EMPTY', editable: row.editable, fat:row.fat??null, snf:row.snf??null, rate:row.rate??null, amount:row.amount??null, milk_type:row.milk_type??null, created_at:row.created_at??null };
  }
  async function saveRows(scope, day, shift, rows) {
    await pruneSnapshots(scope).catch(() => {});
    const db = await open();
    return new Promise((resolve, reject) => {
      const tx = db.transaction('snapshots', 'readwrite'), store = tx.objectStore('snapshots');
      for (const row of rows) {
        const key=rowKey(scope,day,shift,row.id),existing=store.get(key);
        existing.onsuccess=()=>{
          const prior=existing.result;
          // A delayed register GET must not replace a newer approved/acknowledged
          // version of the same record. A different ID can represent a real replacement.
          if(prior?.collection_id&&prior.collection_id===row.collection_id&&
             (Number(prior.version||0)>Number(row.version||0)||
              (Number(prior.version||0)===Number(row.version||0)&&prior.editable===false&&row.editable!==false)))return;
          store.put({key,...cleanRow(row)});
        };
      }
      tx.oncomplete = resolve;
      tx.onerror = () => reject(tx.error || Error('नोंदी फोनमध्ये संग्रहित झाल्या नाहीत'));
      tx.onabort = () => reject(tx.error || Error('नोंदी फोनमध्ये संग्रहित झाल्या नाहीत'));
    });
  }
  const snapshots = (scope, day, shift) => getPrefix('snapshots', baseKey(scope, day, shift));
  const drafts = (scope, day, shift) => getPrefix('drafts', baseKey(scope, day, shift));
  const allDrafts = (scope) => transaction('drafts', 'readonly', (s, done) => {
    const r = s.getAll(); r.onsuccess = () => done((r.result || []).filter(x => x.scope === scope));
  });
  const pending = (scope) => transaction('pending', 'readonly', (s, done) => {
    const r = s.index('scope').getAll(scope); r.onsuccess = () => done(r.result || []);
  });
  const feedPending = scope => transaction('feed_pending', 'readonly', (s, done) => {
    const r = s.getAll(); r.onsuccess = () => done((r.result || []).filter(x => x.scope === scope));
  });
  const enqueueFeed = record => put('feed_pending', record);
  const enqueueNewFeed = record => transaction('feed_pending','readwrite',(s,done)=>{
    const q=s.getAll();q.onsuccess=()=>{
      const b=record.payload,duplicate=q.result.find(x=>x.scope===record.scope&&x.key!==record.key&&x.payload.sale_date===b.sale_date&&Number(x.payload.customer_id)===Number(b.customer_id)&&x.payload.items.some(i=>b.items.some(j=>Number(j.product_id)===Number(i.product_id))));
      if(!duplicate)s.put(record);done(duplicate||null);
    };
  });
  const removeFeed = key => remove('feed_pending', key);
  function dairyToday() {
    const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit'
    }).formatToParts(new Date()).filter(p => p.type !== 'literal').map(p => [p.type, p.value]));
    return `${parts.year}-${parts.month}-${parts.day}`;
  }
  async function pruneSnapshots(scope) {
    const today = dairyToday(), marker = `snapshots-pruned:${scope}`;
    const last = await get('meta', marker);
    if (last?.day === today) return;
    const cutoffDate = new Date(`${today}T00:00:00Z`);
    cutoffDate.setUTCDate(cutoffDate.getUTCDate() - SNAPSHOT_RETENTION_DAYS + 1);
    const cutoff = cutoffDate.toISOString().slice(0, 10);
    const database = await open(), prefix = `${scope}|`;
    await new Promise((resolve, reject) => {
      const tx = database.transaction(['snapshots', 'meta'], 'readwrite');
      const snapshots = tx.objectStore('snapshots');
      const cursor = snapshots.openCursor(IDBKeyRange.bound(prefix, `${prefix}\uffff`));
      cursor.onsuccess = () => {
        const entry = cursor.result;
        if (!entry) {
          tx.objectStore('meta').put({key: marker, day: today});
          return;
        }
        const key = String(entry.key), first = key.indexOf('|'), second = key.indexOf('|', first + 1);
        const savedDay = second > first ? key.slice(first + 1, second) : '';
        if (/^\d{4}-\d{2}-\d{2}$/.test(savedDay) && savedDay < cutoff) entry.delete();
        entry.continue();
      };
      tx.oncomplete = resolve;
      tx.onerror = () => reject(tx.error || Error('जुनी ऑफलाइन यादी साफ करता आली नाही'));
      tx.onabort = () => reject(tx.error || Error('जुनी ऑफलाइन यादी साफ करणे रद्द झाले'));
    });
  }
  async function enqueue(record) {
    const db = await open();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(['pending', 'drafts', 'snapshots'], 'readwrite');
      const queue = tx.objectStore('pending'), req = queue.get(record.key), known=tx.objectStore('snapshots').get(record.key);
      let failure;
      let waiting=2;
      const verify = () => {
        if(--waiting)return;
        if((req.result&&req.result.client_request_id!==record.client_request_id)||
           (known.result?.collection_id&&record.operation==='CREATE')){
          failure=Error('या दिवशी व पाळीत नोंद आधीच आहे');tx.abort();return;
        }
        if (req.result?.sync_attempted || req.result?.status === 'REVIEW') {
          failure = Error('ही नोंद सर्व्हरवरून पुष्टी होईपर्यंत बदलता येणार नाही');
          tx.abort(); return;
        }
        queue.put({...record, created_at:req.result?.created_at || record.created_at || record.updated_at});
        tx.objectStore('drafts').delete(record.key);
      };
      req.onsuccess=known.onsuccess=verify;
      tx.oncomplete = resolve;
      tx.onerror = tx.onabort = () => reject(failure || tx.error || Error('फोनवर सुरक्षित जतन झाले नाही'));
    });
  }
  // Mark before sending; another tab cannot replace the immutable request.
  async function markAttempt(scope, records) {
    const database = await open();
    return new Promise((resolve, reject) => {
      const tx = database.transaction(['pending','drafts'], 'readwrite'), queue = tx.objectStore('pending');
      const attempted = [];
      for (const record of records) {
        const req = queue.get(record.key);
        req.onsuccess = () => {
          const row = req.result;
          if (!row || row.scope !== scope || row.status !== 'QUEUED' ||
              row.client_request_id !== record.client_request_id) return;
          const draft = tx.objectStore('drafts').get(row.key);
          draft.onsuccess = () => {
            if (draft.result && !row.sync_attempted) return;
            const next = {...row, sync_attempted:true, sync_protocol:429,
              retry_count:(row.retry_count || 0)+1, last_attempt_at:new Date().toISOString()};
            queue.put(next); attempted.push(next);
          };
        };
      }
      tx.oncomplete = () => resolve(attempted);
      tx.onerror = tx.onabort = () => reject(tx.error || Error('Queue transaction failed'));
    });
  }
  async function acknowledge(scope, pending, row) {
    const database = await open();
    return new Promise((resolve, reject) => {
      const tx = database.transaction(['pending','snapshots','meta'], 'readwrite');
      const queue = tx.objectStore('pending'), snapshots = tx.objectStore('snapshots');
      const req = queue.get(pending.key); let removed = false;
      req.onsuccess = () => {
        if (req.result?.client_request_id !== pending.client_request_id || req.result?.scope !== scope) return;
        const key = rowKey(scope,pending.collection_date,pending.shift,pending.farmer_id);
        const existing = snapshots.get(key);
        existing.onsuccess = () => {
          // A replay can return an old acknowledgement; don't regress a newer cache.
          if (!existing.result || Number(existing.result.version||0) < Number(row.version||0) || (Number(existing.result.version||0) === Number(row.version||0) && existing.result.editable!==false && existing.result.status!=='PRICED'))
            snapshots.put({key,...cleanRow(row), acknowledged_request_id:pending.client_request_id});
          const meta=tx.objectStore('meta'),prefix='progress-ack:'+scope+'|';
          meta.put({key:prefix+pending.collection_date+'|'+pending.client_request_id,body:pending,record:{...row,id:row.collection_id,farmer_id:pending.farmer_id},savedAt:Date.now()});
          const old=meta.getAll(IDBKeyRange.bound(prefix,prefix+'\uffff'));old.onsuccess=()=>old.result.sort((a,b)=>b.savedAt-a.savedAt).filter((r,i)=>i>=5000||r.savedAt<Date.now()-7*86400000).forEach(r=>meta.delete(r.key));
          queue.delete(pending.key); removed = true;
        };
      };
      tx.oncomplete = () => resolve(removed);
      tx.onerror = tx.onabort = () => reject(tx.error || Error('Acknowledgement could not be stored'));
    });
  }
  async function progressChanges(scope,day,lookback=0) {
    const prior=day&&lookback?new Date(Date.parse(day+"T12:00:00Z")-lookback*86400000).toISOString().slice(0,10):day;
    const database=await open();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(['pending','meta'],'readonly'),prefix='progress-ack:'+scope+'|'+(day?day+'|':'');
      const queue=tx.objectStore('pending').getAll(),acks=tx.objectStore('meta').getAll(IDBKeyRange.bound(prior?'progress-ack:'+scope+'|'+prior+'|':prefix,prefix+'\uffff'));
      const dp='progress-deleted:'+scope+'|',deletes=tx.objectStore('meta').getAll(IDBKeyRange.bound(dp,dp+'\uffff'));
      tx.oncomplete=()=>resolve({queue:queue.result.filter(r=>r.scope===scope),receipts:acks.result,deletes:deletes.result});
      tx.onabort=tx.onerror=()=>reject(tx.error||Error('Progress read failed'));
    });
  }
  async function progressDelete(scope,id,version){
    const prefix='progress-deleted:'+scope+'|';
    await put('meta',{key:prefix+id,deleted_id:Number(id),version:Number(version),savedAt:Date.now()});
    const old=await getPrefix('meta',prefix);for(const r of old)if(r.savedAt<Date.now()-7*86400000)await remove('meta',r.key);
  }
  // Used only on browsers without Web Locks. Lease is renewed before each batch.
  async function lease(scope, owner, release=false) {
    const database = await open(), key = 'sync-lease:'+scope;
    return new Promise((resolve,reject)=>{
      const tx = database.transaction('meta','readwrite'), store = tx.objectStore('meta'), req = store.get(key);
      let acquired = false;
      req.onsuccess = () => {
        const current = req.result, now = Date.now();
        if (release) { if(current?.owner===owner) store.delete(key); return; }
        if (!current || current.owner===owner || current.expires<=now) {
          store.put({key,owner,expires:now+90000}); acquired=true;
        }
      };
      tx.oncomplete=()=>resolve(acquired);
      tx.onerror=tx.onabort=()=>reject(tx.error||Error('Sync lock unavailable'));
    });
  }
  async function withSyncLock(scope, run) {
    if (navigator.locks?.request)
      return navigator.locks.request('dairyai-collector-sync:'+scope,{ifAvailable:true}, lock=>lock ? run(async()=>true) : false);
    const owner = crypto.randomUUID?.() || String(Math.random())+Date.now();
    if (!await lease(scope,owner)) return false;
    try { return await run(()=>lease(scope,owner)); }
    finally { await lease(scope,owner,true).catch(()=>{}); }
  }
  function backupCell(value) {
    let text = String(value ?? '');
    // Spreadsheet formula injection mitigation for exported farmer names/rolls.
    if (/^[\s\t\r\n]*[=+@-]/.test(text)) text = "'" + text;
    return '"' + text.replace(/"/g, '""') + '"';
  }
  async function exportBackup(scope) {
    const queue = await pending(scope);
    const dirty = await allDrafts(scope);
    const newest = new Map(queue.map(r => [r.key, r]));
    for (const draft of dirty) newest.set(draft.key, draft);
    const ids = scope.split(':');
    const rows = [...newest.values()].map(r => [
      ...ids, r.status || 'DRAFT', r.code || '', r.name || '', r.farmer_id,
      r.collection_date, r.shift, r.milk_type, r.quantity_litres,
      r.client_request_id || '', r.collection_id || '', r.expected_version || '', r.collector_fat ?? '', r.collector_snf ?? ''
    ]);
    if (!rows.length) throw Error('बॅकअपसाठी प्रलंबित नोंदी नाहीत');
    const columns = ['dairy_id', 'collector_user_id', 'center_id', 'sync_status', 'roll', 'name', 'farmer_id', 'collection_date', 'shift',
      'milk_type', 'litres', 'client_request_id', 'collection_id', 'expected_version', 'collector_fat', 'collector_snf'];
    const csv = [columns, ...rows].map(line => line.map(backupCell).join(',')).join('\r\n');
    const blob = new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url; anchor.download = `DairyAI-${scope.replace(/[:]/g, '-')}-pending-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.append(anchor); anchor.click(); anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    return rows.length;
  }
  async function askForDurableStorage() {
    if (!navigator.storage?.persist) return false;
    return !!(await navigator.storage.persist());
  }
  // Preserve the entire rejected payload atomically with its removal. Reuse
  // meta storage to avoid a schema upgrade or deleting any old device data.
  async function archiveRejected(expected,reason){
    const database=await open();return new Promise((resolve,reject)=>{
      const tx=database.transaction(['pending','meta'],'readwrite'),pending=tx.objectStore('pending'),meta=tx.objectStore('meta'),req=pending.get(expected.key);
      let archived=false;
      req.onsuccess=()=>{const row=req.result;if(!row||row.scope!==expected.scope||row.client_request_id!==expected.client_request_id||JSON.stringify(row)!==JSON.stringify(expected))return;
        meta.put({key:'v515-rejected|'+row.scope+'|'+row.client_request_id,scope:row.scope,source:row,reason:String(reason),archived_at:new Date().toISOString()});
        pending.delete(row.key);archived=true;
      };
      tx.oncomplete=()=>resolve(archived);tx.onerror=tx.onabort=()=>reject(tx.error||Error('Recovery write failed'));
    });
  }
  async function recoverySnapshot(scope){
    if(!scope)throw Error('Missing account scope');
    const database=await open();
    return new Promise((resolve,reject)=>{
      const tx=database.transaction(['pending','drafts','feed_pending','meta'],'readonly');
      const prefix=IDBKeyRange.bound(scope+'|',scope+'|\uffff');
      const pending=tx.objectStore('pending').getAll(prefix),drafts=tx.objectStore('drafts').getAll(prefix);
      const feed=tx.objectStore('feed_pending').getAll(),archives=tx.objectStore('meta').getAll(IDBKeyRange.bound('v515-rejected|'+scope+'|','v515-rejected|'+scope+'|\uffff'));
      tx.oncomplete=()=>resolve({format:'dairyai-recovery-v1',scope,queue:pending.result,drafts:drafts.result,
        feed:feed.result.filter(row=>row.scope===scope),archives:archives.result,exported_at:new Date().toISOString()});
      tx.onerror=tx.onabort=()=>reject(tx.error||Error('Recovery read failed'));
    });
  }
  global.DairyAICollectorOffline = Object.freeze({ open, get, put, remove, scopeId, rowKey, baseKey,
    saveRows, snapshots, progressChanges, progressDelete, drafts, allDrafts, pending, enqueue, markAttempt, acknowledge, withSyncLock, feedPending, enqueueFeed, enqueueNewFeed, removeFeed, exportBackup, archiveRejected, recoverySnapshot, askForDurableStorage,
    snapshotRetentionDays: SNAPSHOT_RETENTION_DAYS });
})(window);
