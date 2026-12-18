const {release,asset}=require('./release_contract.js');
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const front = path.join(__dirname, '..');
const read = file => fs.readFileSync(path.join(front, file), 'utf8');

function makeLoginHelper(storageEnabled = true) {
  const map = new Map();
  const localStorage = {
    getItem: k => { if (!storageEnabled) throw Error('blocked'); return map.get(k) ?? null; },
    setItem: (k, v) => { if (!storageEnabled) throw Error('blocked'); map.set(k, v); },
    removeItem: k => { if (!storageEnabled) throw Error('blocked'); map.delete(k); },
  };
  const window = { localStorage };
  vm.runInNewContext(read('remembered-login.js'), { window });
  return { helper: window.DairyAIRememberedLogin, map };
}

test('owner remembers only account metadata; never stores PIN, password, or token', () => {
  const { helper, map } = makeLoginHelper();
  assert.equal(helper.remember('owner', {
    identifier: 'nikhil@example.com', dairy_code: 'DC1', dairy_name: 'Dairy one',
    display_name: 'Nikhil', password: '4371', pin: '4371', access_token: 'jwt-secret',
  }), true);
  assert.equal(helper.get('owner').dairy_code, 'DC1');
  const serialized = [...map.values()].join(' ');
  for (const secret of ['4371', 'jwt-secret', 'password', 'access_token', 'pin'])
    assert.equal(serialized.includes(secret), false, `Must not persist ${secret}`);
  assert.equal(helper.hint('9876543210'), '98••••3210');
  assert.equal(helper.hint('nikhil@example.com'), 'n••••@example.com');
});

test('same person can have independent owner and collector accounts', () => {
  const { helper, map } = makeLoginHelper();
  helper.remember('owner', {identifier:'9876543210',dairy_code:'DAIRY_A'});
  helper.remember('collector', {identifier:'9876543210',dairy_code:'DAIRY_B'});
  assert.equal(helper.get('owner').dairy_code, 'DAIRY_A');
  assert.equal(helper.get('collector').dairy_code, 'DAIRY_B');
  helper.forget('collector');
  assert.equal(helper.get('collector'), null);
  assert.equal(helper.get('owner').dairy_code, 'DAIRY_A');
  assert.equal(map.size, 1);
});

test('invalid saved hints fall back safely while blocked storage can recover in memory', () => {
  const { helper, map } = makeLoginHelper();
  assert.equal(helper.remember('collector', {identifier:'123', dairy_code:'DC1'}), false);
  assert.equal(helper.get('collector'), null);
  map.set('dairyai-remembered-login-v1-collector', '{broken');
  assert.equal(helper.get('collector'), null);
  assert.equal(helper.get('admin'), null);
  const privateMode = makeLoginHelper(false).helper;
  // An HttpOnly device cookie can restore identity during this page even when
  // localStorage is blocked; PIN authentication is still required separately.
  assert.equal(privateMode.remember('owner', {identifier:'owner@example.com'}), false,
    'Do not store a partial owner account without its dairy code');
  assert.equal(privateMode.remember('owner', {identifier:'owner@example.com',dairy_code:'DC1'}), true);
  assert.equal(privateMode.get('owner').identifier, 'owner@example.com');
  assert.doesNotThrow(() => privateMode.forget('owner'));
  assert.equal(privateMode.get('owner'), null);
});

test('both installable roles offer PIN-only return login and change-account fallback', () => {
  const ownerHtml = read('index.html');
  const collectorHtml = read('ecosystem/collector.html');
  const owner = read('app.js');
  const collector = read('ecosystem/collector-fast.js');
  for (const html of [ownerHtml, collectorHtml]) {
    assert.match(html, asset('remembered-login.js'));
    assert.match(html, asset('remembered-login.css'));
  }
  assert.match(owner, /quickLogin\?remembered\.identifier/);
  assert.match(owner, /quickLogin\?remembered\.dairy_code/);
  assert.match(owner, /ownerSwitchAccount/);
  assert.match(owner, /ownerQuickLogin/);
  assert.doesNotMatch(owner, /ownerSwitchAccount:\(\)=>\{window\.DairyAIRememberedLogin\?\.forget\('owner'\)/);
  assert.match(owner, /post\('\/api\/auth\/login'/);
  assert.match(collector, /quickLogin\?remembered\.identifier/);
  assert.match(collector, /quickLogin\?remembered\.dairy_code/);
  assert.match(collector, /collectorSwitchAccount/);
  assert.match(collector, /DairyAIRememberedLogin\?\.forget\('collector'\)/);
  assert.match(collector, /\/api\/auth\/collector-otp\/password-login/);
});
