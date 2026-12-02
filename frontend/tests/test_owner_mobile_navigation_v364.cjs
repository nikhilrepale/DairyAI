const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const front = path.join(__dirname, '..');
const read = file => fs.readFileSync(path.join(front, file), 'utf8');

function ownerNavigation(role = 'OWNER', page = 'home', actions = '') {
  const nodes = new Map();
  const document = {
    querySelector(selector) {
      if (!nodes.has(selector)) nodes.set(selector, {
        innerHTML:'',textContent:'',hidden:false,open:false,addEventListener(){},
        showModal(){this.open=true},close(){this.open=false},
      });
      return nodes.get(selector);
    },
    querySelectorAll() { return []; },
    addEventListener() {},
  };
  const storage = { getItem() { return null; }, setItem() {}, removeItem() {} };
  const context = vm.createContext({document,window:{addEventListener(){}},navigator:{},localStorage:storage,sessionStorage:storage});
  let code = read('app.js');
  assert.match(code, /\ninit\(\);\s*$/);
  code = code.replace(/\ninit\(\);\s*$/, '\n');
  vm.runInContext(code, context);
  vm.runInContext(`state.session={role:${JSON.stringify(role)},dairy:{name:'Test dairy'}};state.page=${JSON.stringify(page)};buildNav()`, context);
  if (actions) vm.runInContext(actions, context);
  return nodes;
}

test('mobile owner navigation has three primary tabs with remaining tools in header menu', () => {
  const nodes = ownerNavigation();
  const nav = nodes.get('#mobileNav').innerHTML;
  assert.equal((nav.match(/<button /g)||[]).length, 3);
  for (const page of ['home','milk','billing'])
    assert.match(nav, new RegExp(`data-page="${page}"`));
  assert.doesNotMatch(nav, /data-action="mobileMenu"/);
  assert.match(read('index.html'), /id="ownerMoreTop"[^>]+data-action="mobileMenu"/);
});

test('mobile More groups related tools instead of showing one cluttered menu', () => {
  const people = ownerNavigation('OWNER');
  for (const page of ['customers','peopleWorkers','centers','messages'])
    assert.match(people.get('#mobileMoreItems').innerHTML, new RegExp(`data-page="${page}"`));
  assert.doesNotMatch(people.get('#mobileMoreItems').innerHTML, /data-page="rates"/);
  const business=ownerNavigation('OWNER','rates',`handlers.mobileMoreCategory({dataset:{category:'business'}})`);
  for(const page of ['feed','billing','payroll','rebates','rates','advances','reports','assistant'])
    assert.match(business.get('#mobileMoreItems').innerHTML,new RegExp(`data-page="${page}"`));
  assert.match(business.get('#mobileMoreItems').innerHTML,/aria-current="page"/);
  assert.doesNotMatch(business.get('#mobileNav').innerHTML,/aria-current="page"/);
  const system=ownerNavigation('OWNER','home',`handlers.mobileMoreCategory({dataset:{category:'system'}})`);
  assert.match(system.get('#mobileMoreItems').innerHTML,/data-page="settings"/);
  assert.match(system.get('#mobileMoreItems').innerHTML,/data-action="checkAppUpdate"/);
  assert.doesNotMatch(system.get('#mobileMoreItems').innerHTML,/data-page="payroll"/);
});

test('mobile More menu respects role-dependent access to owner messages', () => {
  const nodes = ownerNavigation('COLLECTOR');
  assert.doesNotMatch(nodes.get('#mobileMoreItems').innerHTML, /data-page="messages"/);
});

test('the mobile More controls open and close their own dialog', () => {
  const opened = ownerNavigation('OWNER','home','handlers.mobileMenu()');
  assert.equal(opened.get('#mobileMoreDialog').open, true);
  const closed = ownerNavigation('OWNER','home','handlers.mobileMenu();handlers.mobileMenuClose()');
  assert.equal(closed.get('#mobileMoreDialog').open, false);
});

test('mobile layout protects smaller screens, table scrolling and sticky actions', () => {
  const html = read('index.html');
  const css = read('owner-mobile-v364.css');
  const sw = read('service-worker.js');
  assert.match(html, /id="mobileMoreDialog"[^>]+aria-labelledby="ownerMoreTitle"/);
  assert.match(html, /id="ownerMoreTop"[^>]+data-action="mobileMenu"/);
  assert.match(html, /owner-mobile-v364\.css\?v=378/);
  assert.match(html, /id="mobileMoreCategories"/);
  assert.match(css, /@media \(max-width:720px\)/);
  assert.match(css, /\.scrolltable/);
  assert.match(css, /overflow-x:auto/);
  assert.match(css, /\.studio-savebar,\.farmer-editor-save\{bottom:calc\(68px/);
  assert.match(sw, /dairyai-shell-v382-owner-adaptive/);
  assert.match(sw, /"\/owner-mobile-v364\.css"/);
  assert.match(sw, /"\/remembered-login\.js"/);
});
