const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const read=p=>fs.readFileSync(path.join(root,p),'utf8');
const release=read('frontend/pwa-update.js').match(/const RELEASE='(\d+)'/)[1];
assert.match(read('backend/app/observability.py'),new RegExp('RELEASE = "'+release+'"'));
assert.match(read('backend/app/main.py'),/'pwa_release': RELEASE/);
assert.match(read('frontend/service-worker.js'),new RegExp('dairyai-shell-v'+release+'(?:-|")'));
assert.match(read('frontend/service-worker.js'),new RegExp('const RELEASE = "'+release+'";'));
function asset(name){return new RegExp(name.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'\\?v='+release+'(?=["&-])')}
module.exports={release,asset};
