/* Small, user-scoped persistent read cache for the farmer PWA. */
(() => {
  'use strict';
  const DB_NAME = 'dairyai-farmer-offline';
  const STORE = 'reads';
  const MAX_RECORDS = 24;
  const MAX_RECORD_BYTES = 2 * 1024 * 1024;
  const MAX_SCOPE_BYTES = 8 * 1024 * 1024;
  let opening;

  function db() {
    if (!('indexedDB' in window)) return Promise.reject(new Error('IndexedDB unavailable'));
    if (!opening) opening = new Promise((resolve, reject) => {
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = () => {
        const database = request.result;
        if (!database.objectStoreNames.contains(STORE)) database.createObjectStore(STORE, {keyPath: 'key'});
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error || new Error('IndexedDB open failed'));
      request.onblocked = () => reject(new Error('IndexedDB upgrade blocked'));
    });
    return opening;
  }

  async function get(scope, path, maxAge=Infinity) {
    const database = await db();
    return new Promise((resolve, reject) => {
      const request = database.transaction(STORE, 'readonly').objectStore(STORE).get(`${scope}|${path}`);
      request.onsuccess = () => resolve(request.result && Date.now()-request.result.savedAt<=maxAge ? request.result.value : undefined);
      request.onerror = () => reject(request.error || new Error('IndexedDB read failed'));
    });
  }

  async function put(scope, path, value) {
    const serialized = JSON.stringify(value);
    if (serialized.length > MAX_RECORD_BYTES) return false;
    const database = await db();
    const prefix = `${scope}|`;
    return new Promise((resolve, reject) => {
      const transaction = database.transaction(STORE, 'readwrite');
      const store = transaction.objectStore(STORE);
      store.put({key: `${prefix}${path}`, value, savedAt: Date.now(), bytes: serialized.length});
      const range = IDBKeyRange.bound(prefix, `${prefix}\uffff`);
      const request = store.getAll(range);
      request.onsuccess = () => {
        const rows = request.result.sort((a, b) => b.savedAt - a.savedAt);
        let used = 0;
        rows.forEach((row, index) => {
          used += row.bytes || 0;
          if (index >= MAX_RECORDS || used > MAX_SCOPE_BYTES) store.delete(row.key);
        });
      };
      transaction.oncomplete = () => resolve(true);
      transaction.onerror = () => reject(transaction.error || new Error('IndexedDB write failed'));
      transaction.onabort = () => reject(transaction.error || new Error('IndexedDB write aborted'));
    });
  }

  async function clearScope(scope) {
    if (!scope) return;
    const database = await db();
    const prefix = `${scope}|`;
    return new Promise((resolve, reject) => {
      const transaction = database.transaction(STORE, 'readwrite');
      const store = transaction.objectStore(STORE);
      const request = store.getAllKeys(IDBKeyRange.bound(prefix, `${prefix}\uffff`));
      request.onsuccess = () => request.result.forEach(key => store.delete(key));
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error || new Error('IndexedDB clear failed'));
    });
  }

  window.DairyAIFarmerOffline = {get, getFresh:get, put, clearScope};
})();
