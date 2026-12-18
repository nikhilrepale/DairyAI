/* Dependency-free form-state checks; not a replacement for real mobile PWA tests.
 * Run: node tests/staff_activation_ui.test.cjs
 */
'use strict';
const assert=require('node:assert/strict');const fs=require('node:fs');const vm=require('node:vm');const path=require('node:path');
const js=fs.readFileSync(path.join(__dirname,'../frontend/onboarding/staff.js'),'utf8');
function create(){
 const nodes={};const calls=[];
 for(const id of ['staffInstallLink','staffRememberWarning','staffPinLabel','staffPin','staffPinConfirm','staffError','staffWelcome','staffDairy','staffActivateForm','staffSubmit','staffDone','staffLoginLink']){
   const attributes={};nodes[id]={id,value:'',hidden:id==='staffActivateForm'||id==='staffDone'||id==='staffError',textContent:'',disabled:false,href:'',
     handlers:{},setAttribute:(k,v)=>attributes[k]=v,removeAttribute:k=>delete attributes[k],getAttribute:k=>attributes[k]||null,
     addEventListener(e,cb){this.handlers[e]=cb},focus(){this.focused=true},reset(){this.value=''}};
 }
 const status={activate:401,info:200};
 const fetch=async(path,opts)=>{const body=JSON.parse(opts.body);calls.push({path,body});const isInfo=path.endsWith('/info');const code=isInfo?status.info:status.activate;
   return {ok:code===200,status:code,headers:{get:()=>null},json:async()=>code===200?
     isInfo?{name:'Test Collector',dairy_name:'Test Dairy',role:'COLLECTOR'}:{login_url:'/collector/',role:'COLLECTOR',phone:'9199999998',dairy_code:'DC1',name:'Test Collector',dairy_name:'Test Dairy'}:{detail:'invalid'}};
 };
 const location={hash:'#invite='+('x'.repeat(60)),pathname:'/onboarding/staff.html',origin:'https://test.invalid'};
 vm.runInNewContext(js,{document:{getElementById:id=>nodes[id]},location,URL,window:{DairyAIRememberedLogin:{remember:()=>true,handoff:()=>''}},history:{replaceState(){}},fetch,URLSearchParams,setTimeout,clearTimeout,AbortController,console}, {timeout:3000});
 return {nodes,calls,status,flush:()=>new Promise(resolve=>setImmediate(resolve))};
}
(async()=>{
 const test=create(),e=test.nodes;await test.flush();
 assert.equal(e.staffActivateForm.hidden,false);assert.equal(e.staffError.hidden,true);
 const submit=()=>e.staffActivateForm.handlers.submit({preventDefault(){}});
 e.staffPin.value='123';e.staffPinConfirm.value='123';await submit();
 assert.equal(e.staffPin.getAttribute('aria-invalid'),'true');assert.equal(test.calls.filter(x=>x.path.endsWith('/activate')).length,0);
 e.staffPin.value='6093';e.staffPinConfirm.value='7295';await submit();
 assert.match(e.staffError.textContent,/जुळत नाही/);assert.equal(e.staffPinConfirm.getAttribute('aria-invalid'),'true');
 e.staffPinConfirm.value='6093';await submit();assert.match(e.staffError.textContent,/लिंक वैध नाही/);
 assert.deepEqual(Object.keys(test.calls.at(-1).body).sort(),['confirm_pin','invite','pin']);
 test.status.activate=410;await submit();assert.match(e.staffError.textContent,/मुदत संपली/);
 test.status.activate=200;await submit();assert.equal(e.staffDone.hidden,false);assert.equal(e.staffActivateForm.hidden,true);
 assert.equal(e.staffLoginLink.href,'/collector/?welcome=1');
 console.log('PASS staff activation: invalid inputs, 401, 410, success');
})().catch(err=>{console.error(err);process.exitCode=1});
