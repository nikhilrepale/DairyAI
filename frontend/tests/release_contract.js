const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const read=p=>fs.readFileSync(path.join(root,p),'utf8');
const release=read('frontend/pwa-update.js').match(/const RELEASE='(\d+)'/)[1];
assert.match(read('backend/app/observability.py'),new RegExp('RELEASE = "'+release+'"'));
assert.match(read('backend/app/main.py'),/'pwa_release': RELEASE/);
assert.match(read('frontend/service-worker.js'),new RegExp('dairyai-shell-v'+release+'(?:-|")'));
assert.match(read('frontend/service-worker.js'),new RegExp('const RELEASE = "'+release+'";'));
const pages=['index.html','ecosystem/collector.html','ecosystem/farmer.html','ecosystem/entries.html','ecosystem/farmers.html','ecosystem/owner.html','onboarding/join.html','onboarding/staff.html','platform-admin/index.html'];
for(const page of pages){
  const versions=[...read('frontend/'+page).matchAll(/[?&]v=(\d+)(?=["'&#])/g)].map(m=>m[1]);
  assert.ok(versions.length,page+' missing versioned assets');
  assert.ok(versions.every(v=>v===release),page+' contains mismatched asset release');
}
// Production startup also checks the owner HTML meta marker; catch stale meta in Node CI.
const ownerMeta=read('frontend/index.html').match(/name="dairyai-release" content="v(\d+)(?:-|")/);
assert.ok(ownerMeta,'Owner page missing release meta marker');
assert.equal(ownerMeta[1],release,'Owner HTML release meta does not match runtime release');
for(const page of pages.slice(0,3))assert.ok(read('frontend/'+page).includes('/pwa-update.js?v='+release),page+' missing PWA release marker');
function asset(name){return new RegExp(name.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'\\?v='+release+'(?=["&-])')}
module.exports={release,asset};
