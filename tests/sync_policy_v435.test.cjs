const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
test('v435 sync policy paces batches and respects server retry hint',()=>{
 const sandbox={Math:Object.create(Math),Date,Number,window:{}};
 sandbox.Math.random=()=>0.5;
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../frontend/ecosystem/sync-policy.js'),'utf8'),sandbox);
 const p=sandbox.window.DairyAISyncPolicy;
 assert.equal(p.batchSize,15);
 assert.equal(p.batchDelay(),1650);
 assert.equal(p.reconnectDelay(),1500);
 assert.equal(p.retryDelay('5',1),5500);
 assert.equal(p.retryDelay('1',4),16500);
 assert.ok(p.retryDelay(null,100)<=301000);
});
