const {release,asset}=require('./release_contract.js');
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
        classList:{toggle(){}},setAttribute(){},
        showModal(){this.open=true},close(){this.open=false},
      });
      return nodes.get(selector);
    },
    querySelectorAll() { return []; },
    addEventListener() {},
  };
  const storage = { getItem() { return null; }, setItem() {}, removeItem() {} };
  const context = vm.createContext({document,window:{addEventListener(){}},navigator:{},matchMedia:()=>({matches:!actions}),confirm:()=>true,location:{search:"",protocol:"https:"},localStorage:storage,sessionStorage:storage});
  let code = read('app.js');
  assert.match(code, /\ninit\(\);/);
  code = code.replace(/\ninit\(\);/, '\n');
  vm.runInContext(code, context);
  vm.runInContext(`state.session={role:${JSON.stringify(role)},dairy:{name:'Test dairy'}};state.page=${JSON.stringify(page)};buildNav()`, context);
  if (actions) vm.runInContext(actions, context);
  return nodes;
}

test('mobile navigation has Home, Accounts and Management', () => {
  const nodes = ownerNavigation();
  const nav = nodes.get('#mobileNav').innerHTML;
  assert.equal((nav.match(/<button /g)||[]).length, 3);
  for (const page of ['home','billing'])
    assert.match(nav, new RegExp(`data-page="${page}"`));
  assert.match(nav, /data-action="mobileMenu"/);
  assert.match(nav,/व्यवस्थापन/);
});

test('mobile More groups related tools instead of showing one cluttered menu', () => {
  const people=ownerNavigation('OWNER');
  const menu=people.get('#mobileMoreItems').innerHTML;
  for(const page of ['customers','peopleWorkers','advances','rates','messages','reports','settings','referrals'])
    assert.match(menu,new RegExp('data-page="'+page+'"'));
  assert.doesNotMatch(menu,/data-page="centers"/); assert.equal((menu.match(/class="management-group"/g)||[]).length,3);
  assert.doesNotMatch(menu,/data-page="(?:billing|payroll|rebates)"/);
  assert.equal(people.get('#mobileMoreCategories').hidden,true);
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
  assert.match(html, /id="mobileNav"/);
  assert.match(html, asset('owner-mobile-v364.css'));
  assert.match(html, /id="mobileMoreCategories"/);
  assert.match(css, /@media \(max-width:720px\)/);
  assert.match(css, /\.scrolltable/);
  assert.match(css, /overflow-x:auto/);
  assert.match(css, /\.studio-savebar,\.farmer-editor-save\{bottom:calc\(68px/);
  assert.match(sw, new RegExp('dairyai-shell-v'+release+'-'));
  assert.match(sw, /"\/owner-mobile-v364\.css"/);
  assert.match(sw, /"\/remembered-login\.js"/);
});
