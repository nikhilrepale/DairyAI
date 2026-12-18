// Follow-up regression guard: invitation may be generated after initial onboarding.
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const collector=fs.readFileSync(path.resolve(__dirname,'../ecosystem/collector-fast.js'),'utf8');
const owner=fs.readFileSync(path.resolve(__dirname,'../app.js'),'utf8');
const sw=fs.readFileSync(path.resolve(__dirname,'../service-worker.js'),'utf8');
assert.match(collector, /data-share-farmer="\$\{Number\(r\.id\)\}"/);
assert.match(collector, /const share=e\.target\.closest\('\[data-share-farmer\]'\)/);
assert.match(collector, /state\.directory\.find\(f=>Number\(f\.id\)===id\)/);
assert.match(collector, /void collectorFarmerShare\(farmer\)\.finally/);
assert.match(collector, /if\(!navigator\.onLine\)return notification\('WhatsApp/);
assert.match(collector, /'POST',\{\}\)/);
assert.match(owner, /try\{await refreshCustomers\(\);await go\('customers'\);\}/);
assert.match(owner, /function ownerRetryFarmerInvite\(\)\{if\(state\.justCreatedFarmerId\)await ownerInviteFarmerById\(state\.justCreatedFarmerId\)/);
assert.match(owner, /'ownerRetryFarmerInvite','primary'/);
assert.match(sw,/dairyai-shell-v\d+/);
assert.match(sw,/"\/collector\/"/);
console.log('V361 collector invitation resend / owner refresh recovery passed');
