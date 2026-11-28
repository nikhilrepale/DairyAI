const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../..');
const read = name => fs.readFileSync(path.join(root, name), 'utf8');

test('Firebase payload uses DairyAI branding, scoped deep link, and the existing icon', () => {
  const sender = read('backend/app/services/fcm_push.py');
  assert.match(sender, /messaging\.WebpushNotification\(/);
  assert.match(sender, /icon=icon, badge=icon/);
  assert.match(sender, /title = 'माझी डेअरी · ' \+ title/);
  assert.match(sender, /tag=f'dairyai-farmer-\{note\.id\}'/);
  assert.match(sender, /data=\{'url': link, 'notice_id': str\(note\.id\)\}/);
  assert.match(sender, /messaging\.WebpushFCMOptions\(link=link\)/);
  assert.match(sender, /messaging\.send\(_farmer_push_message\(/);
});

test('foreground Firebase notifications use the service worker rather than Chrome Notification()', () => {
  const app = read('frontend/ecosystem/app.js');
  assert.match(app, /\.onMessage\(payload=>/);
  assert.match(app, /reg\.showNotification\(branded,/);
  assert.match(app, /icon:'\/icons\/icon-192\.png',badge:'\/icons\/icon-192\.png'/);
  assert.doesNotMatch(app, /new Notification\(/);
  assert.match(app, /state\.pendingNoticeId/);
  assert.match(app, /await openNoticeEntry\('n-'\+id\)/);
});

test('clicking a notification focuses the farmer PWA and carries the entry ID', async () => {
  const handlers = new Map();
  let focused = false, posted;
  const existing = {
    url: 'https://example.test/farmer/',
    async focus() { focused = true; },
    postMessage(message) { posted = message; }
  };
  const worker = {addEventListener(name, fn) {handlers.set(name, fn);}};
  const context = {
    self: worker, console: {warn() {}}, Promise,
    clients: {async matchAll() {return [existing];}, async openWindow() {throw Error('Should focus');}},
  };
  vm.runInNewContext(read('frontend/service-worker.js'), context);
  let pending;
  handlers.get('notificationclick')({
    notification: {data: {notice_id: '208'}, close() {}},
    waitUntil(promise) {pending = promise;}
  });
  await pending;
  assert.equal(focused, true);
  assert.equal(posted.type, 'DAIRYAI_OPEN_INBOX');
  assert.equal(posted.notice_id, '208');
});

test('notification click opens a scoped URL when app is closed and ignores invalid IDs', async () => {
  const handlers = new Map();
  let opened;
  const worker = {addEventListener(name, fn) {handlers.set(name, fn);}};
  vm.runInNewContext(read('frontend/service-worker.js'), {
    self: worker, console: {warn() {}}, Promise,
    clients: {async matchAll() {return [];}, async openWindow(url) {opened = url;}}
  });
  let pending;
  handlers.get('notificationclick')({
    notification: {data: {notice_id: '../../../evil'}, close() {}},
    waitUntil(promise) {pending = promise;}
  });
  await pending;
  assert.equal(opened, '/farmer/?inbox=1');
});
