const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const src=fs.readFileSync(require('node:path').join(__dirname,'../app.js'),'utf8');
const handler=src.slice(src.indexOf('function v517ReviewTarget('),src.indexOf('async function workflowMore('));
async function run(fail){
 let calls=0,removed=false;
 const row={dataset:{workflowRow:'1'},querySelector:sel=>({value:sel.includes('snf')?'8.5':'5'}),remove:()=>{removed=true}};
 const el={disabled:true,dataset:{row:'1'},closest:()=>row,setAttribute(){},removeAttribute(){}};
 const state={workflowRows:[{id:1,version:2}],workflowSeq:1,page:'check',pendingReviewCount:1};
 const ctx={document:{activeElement:null},state,workflowVague:()=>false,DairyAIRegister486:{quality:()=>false},reviewRegisterSaved:[],$:()=>({querySelectorAll:()=>removed?[]:[row]}),t:(a,b)=>b,clean:String,post:async()=>{calls++;if(fail)throw Error('server error')},updatePendingBadge(){},toast(){}};
 require('./v515-fixture-helpers.cjs').attachQuality(ctx);
 const fn=vm.runInNewContext(handler+'\nprepareRow',ctx);
 if(fail)await assert.rejects(fn(el),/server error/);else await fn(el);
 assert.equal(calls,1);assert.equal(removed,!fail);assert.equal(state.pendingReviewCount,fail?1:0);
}
(async()=>{await run(false);await run(true);console.log('2 confirmation regression cases passed')})().catch(e=>{console.error(e);process.exitCode=1});
