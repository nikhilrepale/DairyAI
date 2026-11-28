/* Keep only the last successfully verified account for each installed app.
   This is a login hint, never an authentication credential or a PIN vault. */
(function (scope) {
  'use strict';
  const PREFIX = 'dairyai-remembered-login-v1-';
  const roles = new Set(['owner', 'collector']);
  const key = role => roles.has(role) ? PREFIX + role : null;
  const short = (value, limit) => String(value ?? '').trim().slice(0, limit);

  function normalize(role, value) {
    if (!value || typeof value !== 'object') return null;
    const identifier = short(value.identifier, 150);
    const dairy_code = short(value.dairy_code, 40).toUpperCase();
    if (!identifier || (role === 'collector' && (!/^[6-9]\d{9}$/.test(identifier) || !dairy_code))) return null;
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
    try { return normalize(role, JSON.parse(scope.localStorage.getItem(storageKey))); }
    catch { return null; } // Private browsing or disabled storage should still allow a full login.
  }

  function remember(role, account) {
    const storageKey = key(role);
    if (!storageKey) return false;
    const safe = normalize(role, account);
    if (!safe) return false;
    try { scope.localStorage.setItem(storageKey, JSON.stringify(safe)); return true; }
    catch { return false; }
  }

  function forget(role) {
    const storageKey = key(role);
    if (!storageKey) return;
    try { scope.localStorage.removeItem(storageKey); } catch { /* Login stays usable. */ }
  }

  function hint(identifier) {
    const value = short(identifier, 150);
    if (/^\d{10}$/.test(value)) return value.slice(0, 2) + '••••' + value.slice(-4);
    const at = value.indexOf('@');
    if (at > 0) return value.slice(0, 1) + '••••' + value.slice(at);
    return value.slice(0, 2) + '••••';
  }

  scope.DairyAIRememberedLogin = Object.freeze({get, remember, forget, hint});
})(window);
