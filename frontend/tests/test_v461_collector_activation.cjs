const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');
const response=(status,data={})=>({ok:status>=200&&status<300,status,json:async()=>data});
const info={name:'Collector',dairy_name:'Dairy'};
const activated={access_token:'signed-session',role:'COLLECTOR',phone:'9567890123',dairy_code:'AAAA1',name:'Collector',dairy_name:'Dairy'};
function harness(responses,{standalone=false}={}){
  const requests=[],destinations=[],remembered=[],values=new Map();
  const button={disabled:false},error={},pin={value:'',focus(){}},confirm={value:''},input={value:''},controls={};
  const form={elements:{link:input},querySelector(q){return {'button':button,'[role=alert]':error,'#d459Pin':pin,'#d459Confirm':confirm}[q]},reset(){pin.value=confirm.value=''}};
  const host={innerHTML:'',querySelector(q){return q==='form'?form:(controls[q]||=( {} ))}};
  let suppressed=0;
  const window={matchMedia:()=>({matches:standalone}),DairyAIInstall:{installed:()=>standalone,suppress(){suppressed++}},DairyAIRememberedLogin:{remember:(...args)=>remembered.push(args)}};
  const storage={setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)};
  vm.runInNewContext(read('install-flow.js'),{window,navigator:{onLine:true},URL,URLSearchParams,sessionStorage:storage,localStorage:storage,
    location:{origin:'https://dairy.test',replace:p=>destinations.push(p)},fetch:async(p,o)=>{requests.push([p,JSON.parse(o.body)]);const reply=responses.shift();assert.ok(reply,p);return reply}});
  return {activation:window.DairyAIActivation,requests,destinations,remembered,values,host,form,button,error,pin,confirm,input,controls,suppressed:()=>suppressed};
}

for(const standalone of [false,true])test('first launch opens PIN setup in '+(standalone?'standalone':'browser shortcut')+' mode',async()=>{
  const h=harness([response(200,info),response(200,activated)],{standalone});
  assert.equal(await h.activation.check(h.host,'collector'),true);
  assert.match(h.host.innerHTML,/नवीन PIN/);assert.match(h.host.innerHTML,/PIN पुन्हा टाका/);
  assert.equal(h.suppressed(),1);
  h.pin.value='6492';h.confirm.value='7294';await h.form.onsubmit({preventDefault(){}});
  assert.equal(h.requests.length,1);assert.equal(h.error.hidden,false);
  h.confirm.value='6492';await h.form.onsubmit({preventDefault(){}});
  assert.deepEqual(h.requests,[['/api/auth/install/collector/info',{}],['/api/auth/install/collector/activate',{pin:'6492',confirm_pin:'6492'}]]);
  assert.deepEqual(h.destinations,['/collector/?welcome=1']);
  assert.equal(h.values.get('dairyai-collector-token'),'signed-session');
  assert.equal(h.remembered[0][1].identifier,'9567890123');
  assert.ok(![...h.values.values()].includes('6492'));
});
test('transient activation lookup errors keep setup recoverable; missing handoff allows returning login',async()=>{
  const h=harness([response(503),response(200,info)]);
  assert.equal(await h.activation.check(h.host,'collector'),true);
  assert.match(h.host.innerHTML,/पुन्हा प्रयत्न करा/);
  await h.controls['#d461RetrySetup'].onclick();
  assert.match(h.host.innerHTML,/नवीन PIN/);
  const noBridge=harness([response(404)]);
  assert.equal(await noBridge.activation.check(noBridge.host,'collector'),false);
});
test('isolated installation uses the original private invitation once without activation code',async()=>{
  const h=harness([response(200,info),response(200,activated)],{standalone:true});
  h.activation.codeForm(h.host,'collector');
  assert.match(h.host.innerHTML,/वैयक्तिक लिंक/);assert.doesNotMatch(h.host.innerHTML,/ॲप सुरू करण्याचा कोड/);
  const secret='A'.repeat(48);
  h.input.value='https://foreign.test/collector/activate?invite=1#invite='+secret;
  await h.form.onsubmit({preventDefault(){}});assert.equal(h.requests.length,0);
  h.input.value='https://dairy.test/collector/activate?invite=1#invite='+secret;
  await h.form.onsubmit({preventDefault(){}});assert.equal(h.input.value,'');assert.match(h.host.innerHTML,/नवीन PIN/);
  h.pin.value=h.confirm.value='6492';await h.form.onsubmit({preventDefault(){}});
  assert.deepEqual(h.requests,[['/api/auth/install/collector/prepare',{invite:secret}],['/api/auth/install/collector/activate',{pin:'6492',confirm_pin:'6492'}]]);
  assert.deepEqual(h.destinations,['/collector/?welcome=1']);
  assert.ok(![...h.values.values()].includes(secret));
});
test('collector startup checks invitation before opening IndexedDB and restores remembered PIN-only login',()=>{
  const js=read('ecosystem/collector-fast.js');
  const start=js.slice(js.indexOf('async function start(){'),js.indexOf('async function load(',js.indexOf('async function start(){')));
  assert.ok(start.indexOf('DairyAIActivation?.check')>=0&&start.indexOf('DairyAIActivation?.check')<start.indexOf('await initializeCache()'));
  assert.match(js,/const quickLogin=!collectorUseFullLogin&&!!remembered/);
  assert.match(js,/if\(quickLogin\)response=await fetch\('\/api\/auth\/device-pin-login'/);
});
test('collector old shortcut without invitation fragment opens the normal collector shell',async()=>{
  const paths=[];
  await vm.runInNewContext(read('onboarding/staff.js'),{URLSearchParams,location:{pathname:'/collector/activate',hash:'',replace:p=>paths.push(p)}});
  assert.deepEqual(paths,['/collector/']);
});
