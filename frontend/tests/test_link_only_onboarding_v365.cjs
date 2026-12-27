const {release,asset}=require('./release_contract.js');
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const read = relative => fs.readFileSync(path.join(root, relative), 'utf8');

test('farmers see one-use invitation and remembered session, never an OTP form', () => {
  const html = read('frontend/onboarding/join.html');
  const join = read('frontend/onboarding/join.js');
  const app = read('frontend/ecosystem/app.js');
  const routes = read('backend/app/routes/onboarding.py');
  assert.doesNotMatch(html, /id="(?:phoneForm|codeForm|code|phone)"/);
  assert.doesNotMatch(join, /\/otp\/(?:start|verify)/);
  assert.doesNotMatch(app, /\/otp\/(?:start|verify)/);
  assert.match(join, /DairyAIActivation\.invitation\('farmer',invite\)/);
  assert.match(read('frontend/install-flow.js'), /\/activate/);
  assert.match(app, /\/api\/v3\/onboarding\/session\/refresh/);
  assert.match(routes, /FARMER_MAGIC_LINK_ENABLED','1'/);
  assert.match(routes, /'mode': 'invite'/);
  assert.match(routes, /FARMER_SMS_OTP_ENABLED','0'/);
});

test('owner and collector activation only requires the private link and a PIN', () => {
  const html = read('frontend/onboarding/staff.html');
  const js = read('frontend/onboarding/staff.js');
  const routes = read('backend/app/routes/staff_activation.py');
  assert.doesNotMatch(html, /id="staff(?:Phone|Code)"/);
  assert.doesNotMatch(js, /staff(?:Phone|Code)/);
  assert.match(js, /DairyAIActivation\.invitation\(role,invite\)/);
  assert.match(read('frontend/install-flow.js'), /pin:pin\.value,confirm_pin:confirmation\.value/);
  const activateInput = routes.split('class ActivateIn(BaseModel):')[1].split('def valid_pin')[0];
  assert.match(activateInput, /invite: str/);
  assert.match(activateInput, /confirm_pin: str/);
  assert.doesNotMatch(activateInput, /phone:|code:/);
  assert.doesNotMatch(routes, /activation_code.*code/);
  assert.match(routes, /secrets\.token_urlsafe\(36\)/);
  assert.match(routes, /role=required_role/);
});

test('dairy owner can invite an existing collector with dairy-scoped authorization', () => {
  const routes = read('backend/app/routes/staff_activation.py');
  const main = read('backend/app/main.py');
  const owner = read('frontend/app.js');
  assert.match(routes, /@owner_router\.post\('\/collectors\/\{user_id\}\/invite'\)/);
  assert.match(routes, /context\.dairy\.id, user_id, context\.user\.id/);
  assert.match(routes, /required_role='COLLECTOR'/);
  assert.match(main, /app\.include_router\(staff_activation_owner\)/);
  assert.match(owner, /\/api\/v3\/owner\/collectors\/\$\{userId\}\/invite/);
  assert.match(owner, /https:\/\/wa\.me\/91/);
  assert.match(owner, /ownerCollectorDirectory,ownerInviteCollector/);
  assert.match(owner, /data-id="\$\{w.collector_user_id\}"/);
});

test('centre screen shows directory counts and allows owner details, not verification counters', () => {
  const source = read('frontend/app.js');
  const screen = source.split('async function centersPage(){')[1].split('function ownerNewCenter(){')[0];
  assert.match(screen, /owner\/centres-directory/);
  assert.match(screen, /ownerNewCenter/);
  assert.match(screen, /farmer_count/);
  assert.match(screen, /collector_count/);
  assert.match(screen, /ownerCentreDetail/);
  assert.doesNotMatch(screen, /workflow\/centers-summary/);
});

test('Cattle Feed opens independent purchase, sales and stock workspaces', () => {
  const source = read('frontend/app.js');
  assert.match(source, /feedTab:'landing'/);
  assert.match(source, /page==='feed'&&state\.page!=='feed'\)\{state\.feedTab='landing'/);
  assert.match(source, /feedTab:el=>\{[^\n]*state\.feedTab=el\.dataset\.value/);
  assert.match(source, /stock:'purchaseDates'/);
  assert.match(source, /\['purchaseDates',v517FeedSymbol\('purchase'\),t\('खरेदी व साठा'/);
});

test('service worker updates application assets without caching secret invitation URLs', () => {
  const sw = read('frontend/service-worker.js');
  assert.match(sw, new RegExp('dairyai-shell-v'+release+'-'));
  assert.match(sw, /"\/onboarding\/join\.js"/);
  assert.match(sw, /"\/onboarding\/staff\.js"/);
  const assets=sw.slice(0,sw.indexOf('self.addEventListener("install"'));
  assert.doesNotMatch(assets, /"\/onboarding\/join\.html"/);
  assert.doesNotMatch(assets, /"\/onboarding\/staff\.html"/);
});
