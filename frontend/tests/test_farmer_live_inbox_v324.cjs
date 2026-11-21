'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert');
(async()=>{
  const source=fs.readFileSync(require('path').join(__dirname,'../ecosystem/app.js'),'utf8');
  const elements=new Map();
  function el(id){if(!elements.has(id))elements.set(id,{id,innerHTML:'',textContent:'',value:'',hidden:false,style:{},onclick:null,remove(){},append(){},classList:{add(){},remove(){}}});return elements.get(id)}
  const root=el('app');root.querySelector=selector=>el(selector.slice(1));root.querySelectorAll=()=>[];
  let scheduled,notifications=[];
  let broadcasts=[],otherNotes=[];
  const response=value=>Promise.resolve({ok:true,status:200,json:()=>Promise.resolve(value)});
  const fetch=(url)=>{
    if(url==='/api/v3/me')return response({role:'FARMER',farmer_id:1});
    if(url.startsWith('/api/v3/collections'))return response({rows:[]});
    if(url.startsWith('/api/v3/farmer/summary'))return response({litres:'0',milk_earnings:'0'});
    if(url==='/api/v3/notifications')return response({notifications:otherNotes});
    if(url==='/api/v3/messages/mine')return response({messages:broadcasts});
    if(url==='/api/v3/farmer/profile-summary')return response({name:'Nikhil Repale',code:'DEMO-NIKHIL',cow_ids:[]});
    if(url.startsWith('/api/v2/finance/farmer-self/term'))return response({available:false,advance_rates:[]});
    throw new Error('unexpected url '+url);
  };
  function Notification(title,options){notifications.push({title,options})}Notification.permission='granted';Notification.requestPermission=()=>Promise.resolve('granted');
  const document={body:{dataset:{view:'farmer'}},visibilityState:'visible',getElementById:el,addEventListener() {},createElement(){return el('dummy')}};
  const window={matchMedia:()=>({matches:true}),addEventListener(){},Notification};
  const sessionStorage={getItem:key=>key==='dairyai-v3-token'?'demo-farmer-access':null,setItem(){},removeItem(){}};
  const sandbox={document,window,Notification,sessionStorage,navigator:{standalone:false,userAgent:'Mozilla'},location:{search:''},fetch,console,Intl,Date,Promise,URLSearchParams,setInterval:callback=>{scheduled=callback;return 1}};
  vm.runInNewContext(source,sandbox);
  await new Promise(resolve=>setTimeout(resolve,20));
  assert(root.innerHTML.includes('farmerMessagesList'),'farmer messages list rendered');
  assert(typeof scheduled==='function','live polling registered');
  broadcasts=[{id:7,message:'उद्या ७ वाजता दूध संकलन',created_at:'2026-11-14'}];
  scheduled();await new Promise(resolve=>setTimeout(resolve,20));
  assert(el('farmerMessagesList').innerHTML.includes('उद्या ७ वाजता दूध संकलन'),'new message rendered in inbox without page reload');
  assert(el('farmerNoticesList').innerHTML.includes('उद्या ७ वाजता दूध संकलन'),'owner message also appears in notifications list');
  assert(el('farmerInboxNew').hidden===false,'new message banner shown');
  assert(notifications.length===1,'foreground browser notification emitted after opt-in');
  scheduled();await new Promise(resolve=>setTimeout(resolve,20));
  assert(notifications.length===1,'no duplicate browser alerts when unchanged');
  console.log('PASS: in-app inbox refresh, notification opt-in, no duplicate alerts');
})().catch(error=>{console.error(error);process.exit(1)});
