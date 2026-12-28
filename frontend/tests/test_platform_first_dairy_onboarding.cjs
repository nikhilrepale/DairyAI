'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');

const source=fs.readFileSync(path.resolve(__dirname,'../platform-admin/dairy-onboarding.js'),'utf8');

function screen(dairies,selected){
  const table={hidden:false};
  const container={innerHTML:''};
  const advanced={hidden:false};
  const staff={innerHTML:'',scrollIntoView(){}};
  const feeTab={disabled:false,click(){}};
  const button={disabled:false};
  const feedback={hidden:true,textContent:'',className:''};
  const handlers={};
  const form={reportValidity:()=>true,addEventListener:(name,handler)=>{handlers[name]=handler;},
    querySelector:selector=>selector.includes('button')?button:feedback};
  const panel={querySelector:()=>table,insertBefore:node=>{container.innerHTML=node.innerHTML;}};
  const document={
    querySelector:selector=>selector.includes('.layout >')?panel:selector.includes('[data-admin-tab')?feeTab:null,
    getElementById:id=>id==='staffAdvanced'?advanced:id==='platformStaff'?staff:
      id==='newDairyForm'?form:id==='additionalOwnerForm'?form:null,
    createElement:()=>({innerHTML:''}),
  };
  const values={dairy_name:'Test Dairy',dairy_code:'TEST001',owner_name:'Test Owner',
                owner_phone:'9876543210',owner_email:''};
  const context={window:{},document,FormData:class{*[Symbol.iterator](){yield* Object.entries(values);}}};
  vm.runInNewContext(source,context);
  const calls=[],selectedIds=[],messages=[];
  const api=async(url,method,body)=>{calls.push({url,method,body});return {dairy:{id:42}};};
  const onCreated=async id=>{selectedIds.push(id);};
  const show=message=>{messages.push(message);};
  context.window.DairyAIPlatformOnboarding.mount({api,dairies,selected,onCreated,show});
  return {table,container,advanced,staff,feeTab,handlers,calls,selectedIds,messages};
}

test('empty database makes first dairy/owner creation visible',async()=>{
  const view=screen([],null);
  assert.equal(view.table.hidden,true);
  assert.equal(view.advanced.hidden,true);
  assert.equal(view.feeTab.disabled,true);
  assert.match(view.container.innerHTML,/नवीन डेअरी व पहिला मालक जोडा/);
  assert.match(view.container.innerHTML,/newDairyForm/);
  await view.handlers.submit({preventDefault(){}});
  assert.equal(view.calls[0].url,'/api/platform/dairies');
  assert.equal(view.calls[0].method,'POST');
  assert.equal(view.calls[0].body.owner_phone,'9876543210');
  assert.deepEqual(view.selectedIds,[42]);
  assert.match(view.messages[0],/WhatsApp/);
});

test('existing dairy retains listing and exposes second owner flow',()=>{
  const view=screen([{id:7,name:'Existing dairy'}],7);
  assert.equal(view.table.hidden,false);
  assert.equal(view.advanced.hidden,false);
  assert.match(view.container.innerHTML,/additionalOwnerForm/);
  assert.match(view.container.innerHTML,/Existing dairy/);
});

test('admin HTML loads onboarding before app bootstrap',()=>{
  const html=fs.readFileSync(path.resolve(__dirname,'../platform-admin/index.html'),'utf8');
  const onboarding=html.indexOf('src="/platform-admin/dairy-onboarding.js?v=');
  const app=html.indexOf('src="/platform-admin/app.js?v=');
  assert.ok(onboarding>=0 && app>onboarding);
});
