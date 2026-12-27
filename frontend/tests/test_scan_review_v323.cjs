// Dependency-free Node smoke tests extracted from the real owner app functions.
'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(require('path').join(__dirname,'..','app.js'),'utf8');
function segment(from,to){const a=source.indexOf(from),b=source.indexOf(to,a+1);assert(a!==-1&&b>a,`missing ${from}`);return source.slice(a,b)}
const date='2026-11-14';
const rows=[
  {id:11,customer_id:1,quantity:8.2,fat:99,snf:8.5,confidence:.2,approval_status:'pending',warnings:[],extracted_code:'001'},
  {id:12,customer_id:2,quantity:9,fat:4.2,snf:8.5,confidence:.99,approval_status:'pending',warnings:[],extracted_code:'002'},
  {id:13,customer_id:3,quantity:7,fat:4,snf:8.5,confidence:.92,approval_status:'pending',warnings:[],extracted_code:'003'},
  {id:14,customer_id:null,quantity:7,fat:4,snf:8.5,confidence:.99,approval_status:'pending',warnings:[]},
  {id:15,customer_id:5,quantity:230,fat:4,snf:8.5,confidence:.99,approval_status:'pending',warnings:[]},
];
const sample={batch_id:25,register_type:'MILK_REGISTER',rows:rows};
const state={scan:sample,scanSelectedIds:new Set([11,12,13]),scanTransferDate:date,scanTransferShift:'morning',
  scanTransferReport:[],entryDay:date,entryShift:'morning',workflowRows:[],customers:rows.filter(r=>r.customer_id).map(r=>({id:r.customer_id,milk_category:'COW1'}))};
let posts=[],notices=[],destination=null;
const ctx=vm.createContext({state,Number,Set,Array,Math,Date,Error,String,console,
 t:(mr,en)=>en,clean:String,value:(id)=>forms[id],forms:{},ownerOfflineScope:()=> 'scope',defaultMilkType:()=> 'cow',window:{DairyAIOwnerOffline:{findMilk:async()=>null}},
 $:(sel)=>sel==='#scanCheckDate'?{value:date}:sel==='#scanCheckShift'?{value:'morning'}:sel==='#scanTransferProgress'?{textContent:''}:null,
 $$:()=>[],confirm:()=>true,toast:(msg)=>notices.push(msg),
 post:async(url,body)=>{posts.push(body);if(body.row_ids.includes(12)){const err=Error('Conflicting record');err.status=409;throw err;}return {queued:body.row_ids.length}},
 api:async()=>sample,go:async(where)=>{destination=where},
});
require('./v515-fixture-helpers.cjs').attachQuality(ctx);
vm.runInContext(segment('function scanCanSelect(r){','function scanReviewRow(r,type){'),ctx);
vm.runInContext(segment('function readScanField(', 'async function saveScanRow()'),ctx);
vm.runInContext(segment('async function queueScanCheck(){','async function approveScan(){'),ctx);
vm.runInContext(segment('async function prepareRow(el){','async function workflowMore(){'),ctx);
assert(!vm.runInContext('scanCanSelect(state.scan.rows[0])',ctx), 'invalid FAT cannot be selected');
rows[0].fat=4.2;
assert(vm.runInContext('scanCanSelect(state.scan.rows[0])',ctx));
rows[0].fat=99;
assert(!vm.runInContext('scanCanSelect(state.scan.rows[3])',ctx));
assert(vm.runInContext('scanCanSelect(state.scan.rows[4])',ctx), 'large positive quantity is allowed');
assert(vm.runInContext('scanQualityWarnings(state.scan.rows[4])',ctx).some(x=>x.includes('Large volume')), 'large quantities remain advisory');
assert(vm.runInContext('scanQualityWarnings(state.scan.rows[0])',ctx).some(x=>x.includes('FAT')));
const forms={reviewFat:'99'};ctx.forms=forms;
assert.equal(vm.runInContext("readScanField('reviewFat','FAT',15,99).changed",ctx),false);
forms.reviewFat='16';assert.throws(()=>vm.runInContext("readScanField('reviewFat','FAT',15,99)",ctx),/FAT/);
forms.reviewFat='4.2';assert.equal(vm.runInContext("readScanField('reviewFat','FAT',15,99).value",ctx),4.2);
(async()=>{
 // The Check-stage validation must catch impossible FAT before sending a request.
 const fieldValues={litres:'8.2',fat:'18',snf:'8.5'};
 const fieldInputs={};for(const name of Object.keys(fieldValues))fieldInputs[name]={value:fieldValues[name],style:{},focus:()=>{}};
 const checkRow={dataset:{workflowRow:'45'},querySelector:selector=>fieldInputs[(selector.match(/data-cell=\"?(litres|fat|snf)/)||[])[1]]};
 const fakeAction={dataset:{row:'45'},closest:()=>checkRow};
 state.workflowRows=[{id:45,code:'001',version:1}];
 ctx.fakeAction=fakeAction;await assert.rejects(()=>vm.runInContext('prepareRow(fakeAction)',ctx),/FAT/);
 assert.equal(posts.length,0);
 rows[0].fat=4.2;
 await vm.runInContext('queueScanCheck()',ctx);
 assert.equal(destination,'milk'); // partial transfer: remain on review page
 assert.equal(state.scanTransferReport.length,1);
 assert.equal(state.scanTransferReport[0].id,12);
 assert.deepEqual(posts.filter(x=>x.row_ids.length===1&&x.row_ids[0]!==12).map(x=>x.row_ids[0]),[11,13]);
 assert(posts.every(x=>JSON.stringify(x.row_ids)===JSON.stringify(x.reviewed_row_ids)));
 assert.equal(state.entryDay,date);
 console.log('PASS V3.23: row filtering, invalid FAT, human-reviewed transfer, partial error isolation');
})().catch(e=>{console.error(e);process.exit(1)});
