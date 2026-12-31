const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {JSDOM}=require('jsdom');
const source=fs.readFileSync(path.join(__dirname,'../ecosystem/business-rules.js'),'utf8');
const spec={enabled:[],bonus_rate:0,bonus_mode:'AUTO_ANAMAT',chart_basis:'BASE',interest_rate:0,interest_basis:'ANNUAL',interest_method:'REDUCING_BALANCE',day_count:'ACTUAL_365'};
const labels={anamat:'अनामत',difference:'फरक',interest:'व्याज',bonus:'बक्षीस',quantity:'लिटर घट',advance:'अॅडव्हान्स हप्ता',digital:'शुल्क'};
const baseData={today:'2026-12-29',open_start:'2026-12-21',rules:[],farmers:[],groups:[],centers:[],charts:[],basic_rules:labels};
const tick=()=>new Promise(r=>setTimeout(r,15));
function screen(width){
 const dom=new JSDOM('<main id="screen"></main>',{runScripts:'outside-only',url:'https://test.invalid/'});
 const w=dom.window;Object.defineProperty(w,'innerWidth',{value:width});w.confirm=()=>true;w.eval(source);
 return {w,host:w.document.querySelector('#screen'),close:()=>w.close()};
}
for(const width of [390,1440]){
 test('v541 '+width+'px: approve a newly created dairy with no deductions and no chart',async()=>{
  const {w,host,close}=screen(width);let payload,approved;
  const d={...baseData,kapat:{pending:true,next_start:'2026-12-21',current:null,definition:null}};
  try{
   await w.DairyAIRules.adminSetup(host,{base:'/rules',api:async(url,method,body)=>{
    if(method==='GET')return d;
    if(url.endsWith('/preview'))return {digest:'fixture',definition:spec,samples:[]};
    if(url.endsWith('/publish')){payload=body;return {pending:false};}
    throw Error(url);
   },onApproved:d=>{approved=d}});
   assert.equal(host.querySelectorAll('[name=enabled]:checked').length,0);
   host.querySelector('[data-v541-no-rules]').click();await tick();
   assert.ok(payload&&approved);assert.equal(payload.chart_id,null);
   assert.equal(payload.setup_confirmed,true);assert.equal(payload.owner_confirmed,false);
   assert.deepEqual([...payload.definition.enabled],[]);
  }finally{close()}
 });
 test('v541 '+width+'px: real owner controls accept or reject; live policy unchanged until decision',async()=>{
  const {w,host,close}=screen(width);
  const next={...spec,enabled:['bonus'],bonus_mode:'ALL_DEFERRED',bonus_rate:1.5};
  const sample={name:'नमुना',payable:'4200',bill:{start:'2027-01-01',end:'2027-01-10',litres:'100',payable:'4200',milk_lines:[],bill_breakdown:{payable:4200,credits:[],deductions:[]}},original_amount:'4200'};
  const p={id:'fixture-id',current:spec,effective_from:'2027-01-01',request:{approval_note:'Reviewed by admin'},before_preview:{samples:[sample]},preview:{definition:next,samples:[sample]}};
  let current=p,payload;
  try{
   const api=async(url,method,body)=>{
    if(method==='POST'){payload=body;current=null;return {};}
    return {...baseData,kapat:{current:spec,next_definition:spec,next_start:'2027-01-01',proposal:current}};
   };
   await w.DairyAIRules.mount(host,{base:'/rules',api});
   assert.match(host.textContent,/मंजुरी बाकी/);assert.match(host.textContent,/सर्वांना दिवाळी/);
   const action=width===390?'reject':'accept';
   host.querySelector('[data-v541-decision='+action+']').click();await tick();
   assert.equal(payload.proposal_id,'fixture-id');assert.equal(payload.accept,action==='accept');
   assert.equal(host.querySelector('[data-v541-decision]'),null);
  }finally{close()}
 });
}
