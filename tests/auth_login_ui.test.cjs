/* Minimal dependency-free regression test for the collector login form.
 * Does not replace actual Android/browser integration tests.
 * Run: node tests/auth_login_ui.test.cjs
 */
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const code=fs.readFileSync(path.join(__dirname,'../frontend/ecosystem/collector-fast.js'),'utf8');
const body=code.match(/\bfunction login\([^)]*\)\s*\{[\s\S]*?(?=\n\s*function changeCollectorPassword\()/)?.[0];
assert(body,'collector login function not found');
const sleep=()=>new Promise(resolve=>setImmediate(resolve));
function setup(){
  const elements={}; const store={}; const requests=[];const response={status:401};let started=0;
  const sessionStorage={getItem:k=>store[k]||null,setItem:(k,v)=>{store[k]=v}};
  function make(id){const attrs={};return elements[id]={id,hidden:false,disabled:false,textContent:'',value:'',
    classList:{add(){},remove(){}},setAttribute:(k,v)=>{attrs[k]=v},removeAttribute:k=>{delete attrs[k]},getAttribute:k=>attrs[k]||null,
    addEventListener:(event,handler)=>{elements[id]['on_'+event]=handler},focus(){elements[id].focused=true}}}
  const root={set innerHTML(html){for(const match of html.matchAll(/\bid="([^"]+)"/g))make(match[1]);
    elements.collectorDairy.value='PILOT01';elements.collectorPin.value='';
    elements.authError.hidden=true;elements.authReference.hidden=true;
    for(const id of ['collectorPhone','collectorDairy','collectorPin'])elements[id+'Error'].hidden=true;
  }};
  const $=query=>elements[query.slice(1)]||null;
  const location={search:'?dairy_code=PILOT01'};
  const state={token:null};
  const fetch=async(url,opts)=>{requests.push(JSON.parse(opts.body));return {status:response.status,ok:response.status===200,
    headers:{get:k=>k==='x-request-id'?'trace123':null},json:async()=>response.status===200?{access_token:'test-token'}:{detail:'error'}}};
  const esc=x=>x;
  const run=new Function('$','root','sessionStorage','location','esc','fetch','state','start','AbortController',
    'setTimeout','clearTimeout','window','navigator',`let collectorUseFullLogin=true,collectorDeviceHintChecked=true,collectorLoginNotice='';
${body}; return login;`);
  const login=run($,root,sessionStorage,location,esc,fetch,state,async()=>{started++},AbortController,setTimeout,clearTimeout,{},{});
  login();
  async function submit(){await elements.collectorPassword.on_submit({preventDefault(){}})}
  return {elements,requests,response,submit,state,store,started:()=>started};
}
(async()=>{
 const x=setup();
 assert(x.elements.collectorLoginSubmit,'login must have a submit button');
 assert.match(code,/type="submit" id="collectorLoginSubmit"/);
 x.elements.collectorPhone.value='invalid'; x.elements.collectorPin.value='6093';await x.submit();
 assert.equal(x.requests.length,0,'invalid phone must not hit server');
 assert.equal(x.elements.collectorPhone.getAttribute('aria-invalid'),'true');
 assert.equal(x.elements.authError.hidden,false);
 x.elements.collectorPhone.value='9199999998';
 await x.submit();assert.equal(x.requests.length,1);assert.equal(x.elements.authError.hidden,false);
 assert.match(x.elements.authError.textContent,/जुळत नाही/);assert.match(x.elements.authReference.textContent,/trace123/);
 x.response.status=429;await x.submit();assert.match(x.elements.authError.textContent,/१५ मिनिटांनी/);
 x.response.status=500;await x.submit();assert.match(x.elements.authError.textContent,/सर्व्हरवर त्रुटी/);
 x.response.status=200;await x.submit();assert.equal(x.started(),1);assert.equal(x.state.token,'test-token');
 assert.equal(x.elements.collectorLoginSubmit.disabled,false);
 console.log('PASS collector login: validation, 401, 429, 500, success');
})().catch(error=>{console.error(error);process.exitCode=1});
