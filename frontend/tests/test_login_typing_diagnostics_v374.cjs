const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '../..');
const source = name => fs.readFileSync(path.join(root, name), 'utf8');

test('PIN-only owner account recovers without localStorage using the signed server hint', async () => {
  const calls = [];
  const win = {
    localStorage: {getItem() {throw Error('disabled')}, setItem() {throw Error('disabled')}, removeItem() {}},
    fetch: async (url, options) => {
      calls.push({url, options});
      return {ok:true, json: async () => ({identifier:'9876543210', dairy_code:'DC1', display_name:'निखिल'})};
    },
  };
  vm.runInNewContext(source('frontend/remembered-login.js'), {window:win});
  const helper = win.DairyAIRememberedLogin;
  assert.equal(helper.get('owner'), null);
  const remembered = await helper.restoreFromDevice('owner');
  assert.equal(remembered.identifier, '9876543210');
  assert.equal(helper.get('owner').dairy_code, 'DC1');
  assert.equal(calls[0].url, '/api/auth/device-hint?role=owner');
  assert.equal(calls[0].options.credentials, 'same-origin');
  assert.ok(!('pin' in remembered));
});

test('actual owner login UI renders only PIN after server recovery, even without localStorage', async()=>{
  const elements=new Map();
  const element=selector=>{
    if(!elements.has(selector))elements.set(selector,{innerHTML:'',hidden:false,
      focus(){},addEventListener(){},querySelector(){return null}});
    return elements.get(selector);
  };
  const storage={getItem(){throw Error('disabled')},setItem(){throw Error('disabled')}};
  const win={localStorage:storage, matchMedia:()=>({matches:true}),addEventListener(){},
    fetch:async()=>({ok:true,json:async()=>({identifier:'9876543210',dairy_code:'DC1',display_name:'निखिल'})})};
  vm.runInNewContext(source('frontend/remembered-login.js'),{window:win,URLSearchParams});
  const context={document:{querySelector:element,querySelectorAll:()=>[],addEventListener(){}},
    window:win,localStorage:storage,sessionStorage:{getItem:()=>null},
    Intl,Date,URLSearchParams,location:{search:'',protocol:'https:',hostname:'example.test'},
    navigator:{},crypto:{},setTimeout,clearTimeout};
  vm.runInNewContext(source('frontend/app.js'),context);
  await new Promise(resolve=>setImmediate(resolve));
  const html=element('#auth').innerHTML;
  assert.match(html,/तुमचा PIN टाका/);
  assert.match(html,/id="password"/);
  assert.doesNotMatch(html,/id="identifier"|id="loginDairy"/);
});

function typingApi(configured, status = 200) {
  const calls=[];
  const context = {
    localStorage: {getItem:()=>null},
    sessionStorage: {getItem:key=>key==='dairyai_token'?'owner-session':null},
    module: {exports:{}},
    fetch: async (url,options) => {
      calls.push({url,options});
      if (url.endsWith('/status')) return {status,ok:status===200,json:async()=>({configured})};
      return {ok:true,json:async()=>({marathi:'सरिता',source:'azure'})};
    },
  };
  vm.runInNewContext(source('frontend/ecosystem/marathi-typing.js'),context);
  return {api:context.module.exports,calls};
}

test('missing Azure key is detected once and offline typing continues without failed POST calls', async()=>{
  const {api,calls}=typingApi(false);
  assert.equal(await api.suggestRemote('sarita'),null);
  assert.equal(await api.suggestRemote('sarit'),null);
  assert.equal(calls.length,1);
  assert.equal(calls[0].url,'/api/v3/transliteration/status');
  assert.equal(api.wordToMarathi('Sarika'),'सारिका');
});

test('configured Azure path still retrieves and caches online Marathi names', async()=>{
  const {api,calls}=typingApi(true);
  assert.equal(await api.suggestRemote('sarita'),'सरिता');
  assert.equal(await api.suggestRemote('sarita'),'सरिता');
  assert.equal(calls.filter(c=>c.url.includes('/mr')).length,1);
  assert.equal(calls[1].options.headers.Authorization,'Bearer owner-session');
});

test('existing authenticated owner sessions refresh their PIN-only account cookie',()=>{
  const auth=source('backend/app/routes/auth.py');
  const route=source('backend/app/routes/transliteration.py');
  assert.match(auth, /def current_session\(context: TenantDep, response: Response, db: Session=Depends\(get_db\)\):/);
  assert.match(auth, /set_device_hint\(response, 'collector' if context\.membership\.role/);
  assert.match(route, /@router\.get\('\/transliteration\/status'\)/);
  assert.match(route, /'missing_azure_translator_key'/);
  assert.doesNotMatch(source('frontend/ecosystem/marathi-typing.js'), /Ocp-Apim-Subscription-Key/);
});
