const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');
test('one decimal entry handles keyboard, paste, Marathi digits and trailing point',()=>{
 const win={};vm.runInNewContext(read('ecosystem/milk-decimal.js'),{window:win});const n=win.DairyAIMilkDecimal;
 assert.equal(n.normalize('4.12','4.1'),'4.1');
 assert.equal(n.normalize('23.5','23.'),'23.5');
 assert.equal(n.normalize('३','', 'fat','insertText'),'3.');
 assert.equal(n.normalize('8.5','8.','snf','insertText'),'8.5');
 assert.equal(n.finish('4.'),'4.0');assert.equal(n.finish(''),'');
 assert.equal(n.normalize('10.5','','fat','insertFromPaste'),'10.5');
 assert.equal(n.normalize('8.51','8.5','snf','insertFromPaste'),'8.5');
 assert.equal(n.normalize('','4.5','fat','deleteContentBackward'),'');
});
for(const role of ['owner','collector','farmer']){
 test(role+' prompt reports installation only after appinstalled',async()=>{
  const events={},opened=[];let installed=false;
  const ui={roleFor:()=>role,names:{[role]:role},open(opts){const h={title:{},detail:{},button:{},later:{},secondary:{},dialog:{addEventListener(){}},showHelp(text){this.help=text},close(){}};opened.push({opts,h});return h}};
  const win={DairyAIPrompt:ui,isSecureContext:true,matchMedia:()=>({matches:installed}),addEventListener:(k,f)=>events[k]=f};
  const nav={userAgent:'Android',serviceWorker:{register:async()=>{}}};
  const doc={head:{querySelector:()=>null,append(){}},createElement:()=>({}),body:{},readyState:'complete'};
  vm.runInNewContext(read('pwa-install.js'),{window:win,navigator:nav,document:doc,location:{pathname:'/'+role+'/activate',search:'?invite=1'},URLSearchParams,sessionStorage:{getItem:()=>null,setItem(){}}});
  win.DairyAIInstall.activationReady(role,{code:'ABCD-EFGH-JKLM'});assert.equal(opened.length,1);
  events.beforeinstallprompt({preventDefault(){},prompt:async()=>{},userChoice:Promise.resolve({outcome:'accepted'})});
  await opened[0].opts.onAction(opened[0].h);
  assert.match(opened[0].h.title.textContent,/जोडले जात/);
  events.appinstalled();assert.match(opened[0].h.title.textContent,/यशस्वीपणे/);
 });
}
test('iPhone manual help includes native Add to Home Screen and fallback code',()=>{
 const events={},opened=[],ui={roleFor:()=> 'farmer',names:{farmer:'Farmer'},open(opts){const h={title:{},detail:{},button:{},later:{},secondary:{},dialog:{addEventListener(){}},showHelp(text){this.help=text},close(){}};opened.push({opts,h});return h}};
 const win={DairyAIPrompt:ui,isSecureContext:true,matchMedia:()=>({matches:false}),addEventListener:(k,f)=>events[k]=f};
 vm.runInNewContext(read('pwa-install.js'),{window:win,navigator:{userAgent:'iPhone',standalone:false},document:{head:{querySelector:()=>null,append(){}},createElement:()=>({}),body:{},readyState:'complete'},location:{pathname:'/farmer/activate',search:'?invite=1'},URLSearchParams,sessionStorage:{getItem:()=>null,setItem(){}}});
 win.DairyAIInstall.activationReady('farmer',{code:'ABCD-EFGH-JKLM'});
 assert.match(opened[0].h.help,/Add to Home Screen/);assert.match(opened[0].h.help,/ABCD-EFGH-JKLM/);
 assert.notEqual(opened[0].h.title.textContent,'ॲप यशस्वीपणे इन्स्टॉल झाले!');
});
