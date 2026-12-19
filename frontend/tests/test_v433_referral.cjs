'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const src=fs.readFileSync(path.resolve(__dirname,'../ecosystem/benefits.js'),'utf8');
const sandbox={Intl};vm.runInNewContext(src,sandbox);
const {owner,farmer,mountReferralTabs}=sandbox.DairyAIBenefits;
test('published example matches the detailed annual costs and net savings',()=>{
 const x={farmers:250,paper:320,ink:.5,extra:50,repair:3000,repairPct:50,messages:2,rate:.1,digital:80,seconds:5,fee:300,apiRate:.115,markup:0,provider:0,tax:18};
 const r=owner(x);
 assert.equal(r.sheets,4500);assert.equal(r.paperCost,2880);assert.equal(r.inkCost,2250);
 assert.equal(Math.round(r.other),684);assert.equal(r.messaging,18250);assert.equal(r.repairSaved,1500);
 assert.equal(Math.round(r.printSaved+r.messageSaved+r.repairSaved-12*x.fee),17151);
 assert.equal(Math.round((r.printSaved+r.messageSaved+r.repairSaved-12*x.fee)/12),1429);
 const noMessages=owner({...x,messages:0});assert.equal(noMessages.messageSaved,0);
 assert.equal(farmer(100,40,365).amount,1460);
});
test('role tabs show only the selected audience, retaining both panels',()=>{
 const tabs=['owner','farmer'].map(role=>({dataset:{refTab:role},setAttribute(k,v){this[k]=v},addEventListener(_k,f){this.click=f}}));
 const panels=['owner','farmer'].map(role=>({dataset:{refPanel:role}}));
 mountReferralTabs({querySelectorAll:s=>s==='[data-ref-tab]'?tabs:panels});
 assert.deepEqual(panels.map(p=>p.hidden),[false,true]);tabs[1].click();
 assert.deepEqual(panels.map(p=>p.hidden),[true,false]);assert.equal(tabs[1]['aria-pressed'],'true');tabs[0].click();
 assert.deepEqual(panels.map(p=>p.hidden),[false,true]);
});
