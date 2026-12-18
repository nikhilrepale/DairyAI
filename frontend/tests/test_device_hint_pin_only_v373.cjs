const {release,asset}=require('./release_contract.js');
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '../..');
const read = relative => fs.readFileSync(path.join(root, relative), 'utf8');

function setup(remoteAccount, status = 200) {
  const entries = new Map(), calls = [];
  const window = {
    localStorage: {
      getItem: key => entries.get(key) || null,
      setItem: (key, value) => entries.set(key, value),
      removeItem: key => entries.delete(key),
    },
    fetch: async (url, options) => {
      calls.push({url, options});
      return {ok: status === 200, status, json: async () => remoteAccount};
    },
  };
  vm.runInNewContext(read('frontend/remembered-login.js'), {window});
  return {helper: window.DairyAIRememberedLogin, entries, calls};
}

test('fresh login restores a server-signed account hint and still needs PIN', async () => {
  const {helper, entries, calls} = setup({
    identifier: '9876543210', dairy_code: 'DC1', dairy_name: 'चाचणी',
    display_name: 'निखिल', pin: '1234', access_token: 'not-a-real-token',
  });
  assert.equal(helper.get('owner'), null);
  const recovered = await helper.restoreFromDevice('owner');
  assert.equal(recovered.identifier, '9876543210');
  assert.equal(recovered.dairy_code, 'DC1');
  assert.equal(calls[0].url, '/api/auth/device-hint?role=owner');
  assert.equal(calls[0].options.credentials, 'same-origin');
  assert.equal(calls[0].options.cache, 'no-store');
  const saved = [...entries.values()].join(' ');
  assert.ok(!saved.includes('1234') && !saved.includes('not-a-real-token'));
  assert.ok(!('password' in recovered));
});

test('no signed browser cookie reports missing account for explicit first-time setup', async () => {
  const {helper, entries} = setup(null, 404);
  assert.equal(await helper.restoreFromDevice('owner'), null);
  assert.equal(helper.get('owner'), null);
  assert.equal(entries.size, 0);
});

test('collector and owner never reuse one another\'s remembered identity', async () => {
  const {helper, calls} = setup({identifier: '9876543210', dairy_code: 'DC2'});
  const collector = await helper.restoreFromDevice('collector');
  assert.equal(collector.dairy_code, 'DC2');
  assert.equal(helper.get('owner'), null);
  helper.forget('collector');
  assert.equal(helper.get('collector'), null);
  assert.equal(calls[1].url, '/api/auth/device-hint?role=collector');
  assert.equal(calls[1].options.method, 'DELETE');
});

test('both apps restore account metadata without enabling passwordless authentication', () => {
  const owner = read('frontend/app.js');
  const collector = read('frontend/ecosystem/collector-fast.js');
  const auth = read('backend/app/routes/auth.py');
  const cookie = read('backend/app/services/staff_device_hint.py');
  assert.match(owner, /restoreFromDevice\?\.\('owner'\)/);
  assert.match(collector, /restoreFromDevice\?\.\('collector'\)/);
  assert.match(owner, /quickLogin\?remembered\.identifier/);
  assert.match(collector, /quickLogin\?remembered\.identifier/);
  assert.match(auth, /verify_staff_credential\(db, user, body\.password\)/);
  assert.match(cookie, /httponly=True, samesite='lax'/);
  assert.match(cookie, /hmac\.compare_digest\(_sign\(raw\), signature\)/);
  assert.doesNotMatch(auth.split("@router.get('/device-hint')")[1].split('@router.get("/me")')[0], /create_access_token/);
  assert.match(read('frontend/pwa-update.js'), new RegExp("RELEASE='"+release+"'"));
});
