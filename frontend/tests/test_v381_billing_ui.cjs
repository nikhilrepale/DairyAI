'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'../..');
const app=fs.readFileSync(path.join(root,'frontend/app.js'),'utf8');
const experience=fs.readFileSync(path.join(root,'backend/app/routes/experience.py'),'utf8');
const settle=fs.readFileSync(path.join(root,'backend/app/services/settlements.py'),'utf8');

test('billing has actionable V3 status instead of blanket denial',()=>{
 assert.match(app,/reviewBillingV3/);
 assert.match(app,/NEEDS_APPROVAL/);
 assert.match(app,/NEEDS_SENDING/);
 assert.match(app,/DUPLICATE_V2_V3/);
 assert.match(app,/v3_included_count/);
 assert.doesNotMatch(app,/या आवृत्तीतील V3 दूध नोंदी आर्थिक बिलात अद्याप जुळवलेल्या नाहीत/);
 assert.match(experience,/reconciliation\.blocked_count/);
 assert.match(settle,/self\.reconciliation\(start, end\)\.lines_by_farmer/);
});

test('review action opens the first blocking milk shift and the correct workflow',async()=>{
 const start=app.indexOf('async function reviewBillingV3(){');
 const end=app.indexOf('async function finalizeBills(){',start);
 const code=app.slice(start,end);
 const calls=[];
 const state={billing:{v3_issues:[{date:'2026-11-22',shift:'evening',reason:'NEEDS_SENDING'}]},
   entryDay:'',entryShift:'',workflowStage:''};
 const ctx={state,go:page=>calls.push(page)};
 vm.createContext(ctx);vm.runInContext(code,ctx);await ctx.reviewBillingV3();
 assert.equal(state.entryDay,'2026-11-22');
 assert.equal(state.entryShift,'evening');
 assert.equal(state.workflowStage,'READY');
 assert.deepEqual(calls,['check']);
});

test('approved V3 entries in owner home cannot be edited as legacy ScanRow IDs',()=>{
 assert.match(app,/r\.source==='V3'\?`<button class="iconbutton icon-edit" data-action="reviewHomeV3"/);
 assert.match(app,/reviewHomeV3/);
});
