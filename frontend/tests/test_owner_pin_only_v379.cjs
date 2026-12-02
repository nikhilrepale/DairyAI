const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const app = fs.readFileSync(path.join(__dirname, '..', 'app.js'), 'utf8');

function launch(remembered, search = '') {
  const nodes = new Map(), requests = [];
  function node(selector) {
    if (!nodes.has(selector)) nodes.set(selector, {
      hidden: false, value: '', innerHTML: '', textContent: '', disabled: false,
      focus() {}, removeAttribute() {}, setAttribute() {}, addEventListener() {},
      querySelector: () => ({disabled: false, textContent: ''}),
    });
    return nodes.get(selector);
  }
  const helper = {
    consumeHandoff() {}, get: () => remembered,
    restoreFromDevice: async () => null,
    hint: () => '98••••3210', remember() {},
  };
  const context = {
    document: {querySelector: node, querySelectorAll: () => [], addEventListener() {}},
    window: {DairyAIRememberedLogin: helper, addEventListener() {},
      matchMedia: () => ({matches: false})},
    localStorage: {getItem: () => null}, sessionStorage: {getItem: () => null},
    navigator: {}, location: {search, protocol: 'https:', hostname: 'example.test'},
    Intl, Date, URLSearchParams, FormData: class {}, setTimeout, clearTimeout,
    fetch: async (url, options) => {
      requests.push({url, options});
      return {ok: true, status: 200, headers: {get: () => ''}, json: async () => ({})};
    },
  };
  vm.runInNewContext(app, context);
  return {node, requests};
}

test('returning owner ignores a stale invitation dairy_code and sees only PIN', () => {
  const account = {identifier: '9876543210', dairy_code: 'DC42', dairy_name: 'My Dairy', display_name: 'Owner'};
  const {node} = launch(account, '?dairy_code=OLD_DAIRY&install=1');
  const html = node('#auth').innerHTML;
  assert.match(html, /तुमचा PIN टाका/);
  assert.match(html, /inputmode="numeric"/);
  assert.match(html, /id="password"/);
  assert.doesNotMatch(html, /id="identifier"|id="loginDairy"/);
});

test('returning owner can submit just PIN after local account storage is lost', async () => {
  const {node, requests} = launch(null, '?dairy_code=OLD_DAIRY');
  // RestoreFromDevice completes asynchronously; the empty hint is not an
  // automatic instruction to display the three-field form.
  await new Promise(resolve => setImmediate(resolve));
  const html = node('#auth').innerHTML;
  assert.match(html, /तुमचा PIN टाका/);
  assert.doesNotMatch(html, /id="identifier"|id="loginDairy"/);
  node('#password').value = '2580';
  await node('#authForm').onsubmit({preventDefault() {}, currentTarget: {querySelector: () =>
    ({disabled: false, textContent: ''})}});
  const sent = requests.find(request => request.url === '/api/auth/device-pin-login');
  assert.ok(sent, 'PIN-only endpoint is called with no mobile or dairy code');
  assert.equal(JSON.parse(sent.options.body).pin, '2580');
  assert.deepEqual(Object.keys(JSON.parse(sent.options.body)), ['pin']);
});
