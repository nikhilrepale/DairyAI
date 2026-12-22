/* Keep only the last successfully verified account for each installed app.
   This is a login hint, never an authentication credential or a PIN vault. */
(function (scope) {
  'use strict';
  const PREFIX = 'dairyai-remembered-login-v1-';
  const roles = new Set(['owner', 'collector', 'farmer']);
  const key = role => roles.has(role) ? PREFIX + role : null;
  const short = (value, limit) => String(value ?? '').trim().slice(0, limit);
  const inFlight = Object.create(null);
  const inMemory = Object.create(null);

  function normalize(role, value) {
    if (!value || typeof value !== 'object') return null;
    const identifier = short(value.identifier, 150);
    const dairy_code = short(value.dairy_code, 40).toUpperCase();
    // An owner shortcut without a dairy code breaks on the next launch when
    // the owner belongs to more than one dairy. Recover from the signed cookie
    // instead of saving an incomplete shortcut.
    if (!identifier || !dairy_code || (role === 'collector' && !/^[6-9]\d{9}$/.test(identifier))) return null;
    return {
      identifier,
      dairy_code,
      dairy_name: short(value.dairy_name, 100),
      display_name: short(value.display_name, 100),
    };
  }

  function get(role) {
    const storageKey = key(role);
    if (!storageKey) return null;
    try {
      const stored = normalize(role, JSON.parse(scope.localStorage.getItem(storageKey)));
      if (stored) return stored;
    } catch { /* Browser storage may be disabled; signed device cookie still works. */ }
    return inMemory[role] || null;
  }

  function remember(role, account) {
    const storageKey = key(role);
    if (!storageKey) return false;
    const safe = normalize(role, account);
    if (!safe) return false;
    // The server-signed HttpOnly device cookie provides persistence on browsers
    // where localStorage is unavailable. Memory lasts only for this page.
    inMemory[role] = safe;
    try { scope.localStorage.setItem(storageKey, JSON.stringify(safe)); }
    catch { /* PIN login remains usable in browsers that disable local storage. */ }
    return true;
  }

  function forget(role) {
    const storageKey = key(role);
    if (!storageKey) return;
    delete inMemory[role];
    try { scope.localStorage.removeItem(storageKey); } catch { /* Login stays usable. */ }
    // Switching accounts also clears the HttpOnly server hint, so the old
    // account is not offered again at the next restart on a shared device.
    if (typeof scope.fetch === 'function') {
      scope.fetch('/api/auth/device-hint?role=' + role,
        {method: 'DELETE', credentials: 'same-origin', cache: 'no-store'}).catch(() => {});
    }
  }

  async function restoreFromDevice(role) {
    if (!key(role)) return null;
    const saved = get(role);
    if (saved) return saved;
    if (typeof scope.fetch !== 'function') return null;
    if (inFlight[role]) return inFlight[role];
    inFlight[role] = (async () => {
      // A signed HttpOnly cookie was created during PIN activation / login.
      // The server returns only account details. The PIN is ALWAYS required.
      const controller = typeof scope.AbortController === 'function' ? new scope.AbortController() : null;
      const timeout = controller ? scope.setTimeout(() => controller.abort(), 4500) : null;
      try {
        const response = await scope.fetch('/api/auth/device-hint?role=' + role,
          {credentials: 'same-origin', cache: 'no-store', signal: controller?.signal});
        if (!response.ok) return null;
        const account = normalize(role, await response.json());
        return account && remember(role, account) ? get(role) : null;
      } catch { return null; }
      finally { if (timeout !== null) scope.clearTimeout(timeout); }
    })();
    try { return await inFlight[role]; }
    finally { delete inFlight[role]; }
  }

  function hint(identifier) {
    const value = short(identifier, 150);
    if (/^\d{10}$/.test(value)) return value.slice(0, 2) + '••••' + value.slice(-4);
    const at = value.indexOf('@');
    if (at > 0) return value.slice(0, 1) + '••••' + value.slice(at);
    return value.slice(0, 2) + '••••';
  }

  // A private, non-secret identity hint can travel from WhatsApp activation to
  // the installed PWA. It never contains the PIN, invite token or access token.
  // A different app/browser storage partition can then recover PIN-only login.
  function handoff(role, account) {
    const safe = normalize(role, account);
    return safe ? 'dairyai_account=' + encodeURIComponent(JSON.stringify({role, ...safe})) : '';
  }
  function consumeHandoff(role) {
    const fragment = String(scope.location?.hash || '').replace(/^#/, '');
    if (!fragment || fragment.length > 1024 || !fragment.includes('dairyai_account=')) return null;
    // Remove private account details from the URL as soon as they are received.
    try { scope.history?.replaceState(null, '', scope.location.pathname + scope.location.search); }
    catch { /* Navigation still works if history is restricted. */ }
    try {
      const parsed = JSON.parse(new URLSearchParams(fragment).get('dairyai_account'));
      if (parsed?.role !== role) return null;
      return remember(role, parsed) ? get(role) : null;
    } catch { return null; }
  }

  scope.DairyAIRememberedLogin = Object.freeze({get, remember, forget, restoreFromDevice, hint, handoff, consumeHandoff});
})(window);
