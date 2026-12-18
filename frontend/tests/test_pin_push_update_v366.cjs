const {release,asset}=require('./release_contract.js');
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'../..');
const read=file=>fs.readFileSync(path.join(root,file),'utf8');

test('private staff PIN setup remembers only account identity for first PIN-only sign in',()=>{
  const html=read('frontend/onboarding/staff.html');
  const js=read('frontend/onboarding/staff.js');
  const server=read('backend/app/routes/staff_activation.py');
  assert.match(html,/remembered-login\.js\?v=\d+/);
  assert.match(js,/DairyAIRememberedLogin\?\.remember\(role/);
  assert.match(js,/identifier:result\.phone,dairy_code:result\.dairy_code/);
  assert.doesNotMatch(js,/localStorage\.setItem\([^\n]*(?:pin|password|invite)/i);
  assert.match(server,/'phone': user\.phone, 'name': user\.name, 'dairy_name': dairy\.name/);
  for(const [app,role] of [['frontend/app.js','owner'],['frontend/ecosystem/collector-fast.js','collector']]){
    const source=read(app);
    assert.match(source,new RegExp(`DairyAIRememberedLogin\\?\\.get\\('${role}'\\)`));
    assert.match(source,/quickLogin/);
  }
});

test('the collector can change a PIN without being forced into an 8-character password',()=>{
  const ui=read('frontend/ecosystem/collector-fast.js');
  const backend=read('backend/app/routes/staff_access.py');
  assert.match(ui,/नवीन PIN \(४ किंवा ६ अंक\)/);
  assert.match(backend,/new_password:str=Field\(min_length=4/);
  assert.match(backend,/not valid_pin\(body\.new_password,user\.phone or ''\)/);
  assert.match(backend,/verify_staff_credential\(db,user,body\.current_password\)/);
});

test('Render single-process FCM can drain PostgreSQL outbox with documented opt-in',()=>{
  const main=read('backend/app/main.py');
  const sender=read('backend/app/services/fcm_push.py');
  const endpoints=read('backend/app/routes/ecosystem.py');
  assert.match(main,/DAIRYAI_FCM_INLINE_DISPATCH/);
  assert.match(main,/run_in_threadpool\(send_outbox_batch, 50\)/);
  assert.match(main,/asyncio\.sleep\(15\)/);
  assert.match(endpoints,/'inline_running': bool\(task and not task\.done\(\)\)/);
  assert.match(sender,/FIREBASE_SERVICE_ACCOUNT_JSON/);
  assert.match(sender,/os\.getenv\('PUBLIC_APP_BASE_URL'\)/);
  assert.match(sender,/public_url \+ '\/farmer\/\?'/);
});

test('owner broadcasts also queue Firebase push without duplicate farmer inbox cards',()=>{
  const messages=read('backend/app/routes/bonus_messages.py');
  const farmer=read('frontend/ecosystem/app.js');
  assert.match(messages,/V3Notification\(dairy_id=ctx\.dairy\.id,farmer_id=fid,kind='OWNER_MESSAGE'/);
  assert.match(messages,/V3OutboxEvent\(dairy_id=ctx\.dairy\.id,notification_id=notice\.id/);
  assert.match(messages,/text\[:297\]/); // V3 notification message column is 300 characters.
  assert.match(farmer,/filter\(n=>n\.kind!=='OWNER_MESSAGE'\)/);
});

test('all roles expose manual PWA update checks, and installed version is inspectable',()=>{
  const owner=read('frontend/app.js');
  const collector=read('frontend/ecosystem/collector-fast.js');
  const farmer=read('frontend/ecosystem/app.js');
  const update=read('frontend/pwa-update.js');
  const main=read('backend/app/main.py');
  const sw=read('frontend/service-worker.js');
  assert.match(owner,/data-action="checkAppUpdate"/);
  assert.match(collector,/id="collectorCheckUpdate"/);
  assert.match(farmer,/id="farmerCheckUpdate"/);
  assert.match(update,/window\.DairyAIUpdate=Object\.freeze\(\{check,version:RELEASE\}\)/);
  assert.match(update,/reg\.update\(\)/);
  assert.match(update,/pending\.postMessage\(\{type:'DAIRYAI_ACTIVATE_UPDATE'\}\)/);
  assert.match(update,/if\(!farmer&&!confirm\(/); // never reload offline drafts without consent
    assert.match(main,/'pwa_release': RELEASE/);
    assert.match(sw,new RegExp('dairyai-shell-v'+release+'-'));
  assert.match(sw,/"\/pwa-update\.js"/);
  assert.match(farmer,/get\('inbox'\)==='1'\?'messages':'home'/);
});
