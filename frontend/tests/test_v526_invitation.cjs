'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {JSDOM}=require('jsdom');
const script=f=>fs.readFileSync(path.resolve(__dirname,'../'+f),'utf8');
const settle=()=>new Promise(r=>setTimeout(r,25));
test('pending setup: admin can create owner invite, missing mobile still disabled',async()=>{
 const dom=new JSDOM('<main id="platformStaff"></main>',{url:'https://fixture.invalid',runScripts:'outside-only'});
 const w=dom.window;try{
  const calls=[];w.HTMLElement.prototype.scrollIntoView=function(){};
  w.fetch=async(url,opt)=>{calls.push([url,opt.method]);return {ok:true,json:async()=>opt.method==='POST'?{url:'https://fixture.invalid/owner/activate?invite=1#invite=test',message:'Example link',phone:'9876543210',whatsapp_url:'https://wa.me/919876543210'}:{dairy_name:'Dairy',dairy_code:'D1',setup_pending:true,setup_repairable:false,owners:[{name:'Owner',phone:'9876543210',activation:'NEW',user_id:3},{name:'No phone',activation:'NEW',user_id:4}],collectors:[]}};};
  w.eval(script('platform-admin/staff-invites.js'));w.DairyAIStaffInvites.render(1);await settle();
  const buttons=w.document.querySelectorAll('.staff-send');assert.equal(buttons[0].disabled,false);assert.equal(buttons[1].disabled,true);assert.equal(w.document.querySelector('#staffSetupPending').hidden,false);
  buttons[0].click();await settle();assert.ok(calls.some(([url,method])=>method==='POST'&&url.endsWith('/3/invite')));
 }finally{w.close()}
});
for(const role of ['owner','collector'])test(role+' keeps activated session while waiting for billing',async()=>{
 const dom=new JSDOM('<main></main>',{url:'https://fixture.invalid',runScripts:'outside-only'});
 const w=dom.window;try{
  w.eval(script('install-flow.js'));const api=w.DairyAIActivation;assert.equal(api.isPendingBilling({status:409,message:'Dairy setup is pending. Ask the platform administrator to approve billing configuration.'}),true);assert.equal(api.isPendingBilling({status:409,message:'Duplicate entry'}),false);assert.equal(api.isPendingBilling({status:401,message:'Dairy setup is pending'}),false);
  let retry=0,logout=0;const host=w.document.querySelector('main');api.pendingBilling(host,role,async()=>retry++,()=>logout++);
  assert.match(host.textContent,/खाते सुरू झाले आहे/);assert.match(host.textContent,/नवीन PIN किंवा निमंत्रण आवश्यक नाही/);
  host.querySelector('#d526SetupRetry').click();await settle();assert.equal(retry,1);host.querySelector('#d526SetupLogout').click();assert.equal(logout,1);
 }finally{w.close()}
});
