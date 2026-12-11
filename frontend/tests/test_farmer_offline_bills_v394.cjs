'use strict';
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const source=fs.readFileSync(path.join(root,'frontend/ecosystem/app.js'),'utf8');

function element(id){return {id,innerHTML:'',textContent:'',value:'',hidden:false,style:{},onclick:null,onsubmit:null,
  addEventListener(){},remove(){},append(){},classList:{add(){},remove(){},toggle(){}},setAttribute(){},isConnected:true};}
function fixture({online, cachedDashboard=null,cachedPath=''}){
  const elements=new Map(), calls=[];
  const get=id=>{if(!elements.has(id))elements.set(id,element(id));return elements.get(id)};
  const rootElement=get('app');rootElement.querySelector=selector=>get(selector.slice(1));rootElement.querySelectorAll=()=>[];
  const values=new Map([['dairyai-farmer-token','farmer-token'],['dairyai-farmer-offline-session',JSON.stringify({
    role:'FARMER',dairy:'चाचणी डेअरी',dairy_id:4,user_id:8,farmer_id:22,name:'सुनिता पाटील'})]]);
  const sessionStorage={getItem:key=>values.get(key)||null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};
  const bill={code:'22',name:'सुनिता पाटील',litres:'18.5',milk_amount:'740',anamat_amount:'18.5',
    total_earnings:'740',feed_amount:'50',advance_principal:'100',advance_interest:'2',total_deductions:'170.50',
    final_payable:'569.50',payable_in_words:'पाचशे एकोणसत्तर रुपये पन्नास पैसे',
    milk_lines:[{date:'2026-12-01',session:'morning',milk_type:'cow',litres:'8.5',fat:'4.2',snf:'8.5',rate:'40',amount:'340'},
      {date:'2026-12-01',session:'evening',milk_type:'cow',litres:'10',fat:'4.1',snf:'8.4',rate:'40',amount:'400'}]};
  const dashboard={collections:{rows:[{collection_date:'2026-12-01',shift:'morning',litres:'8.5',amount:'340'}]},
    summary:{litres:'18.5',milk_earnings:'740'},profile:{name:'सुनिता पाटील',code:'22'},
    finance:{status:'FINALIZED',bill},finalized_bills:[{start:'2026-12-01',end:'2026-12-10',snapshot:bill}]};
  const fetch=async url=>{
    calls.push(url);
    if(url==='/api/v3/me')return {ok:true,status:200,json:async()=>({role:'FARMER',dairy_id:4,user_id:8,farmer_id:22,name:'सुनिता पाटील'})};
    if(url.startsWith('/api/v3/farmer/dashboard?'))return {ok:true,status:200,json:async()=>dashboard};
    throw new Error('Unexpected API request '+url);
  };
  const document={body:{dataset:{view:'farmer'}},visibilityState:'visible',readyState:'complete',hidden:false,
    getElementById:get,querySelectorAll:()=>[],addEventListener(){},createElement:()=>element('created')};
  const cachedApi={get:async(_scope,path)=>path===cachedPath?cachedDashboard:undefined,
    put:async()=>true,clearScope:async()=>{}};
  const window={isSecureContext:false,addEventListener(){},scrollTo(){},DairyAIFarmerOffline:cachedApi};
  const navigator={onLine:online,standalone:false,userAgent:'test'};
  const sandbox={document,window,navigator,sessionStorage,fetch,console,Intl,Date,Promise,URLSearchParams,
    location:{search:'',pathname:'/farmer/'},history:{replaceState(){}},setTimeout,clearTimeout};
  vm.runInNewContext(source,sandbox);
  return {calls,elements,get,rootElement,dashboard};
}

(async()=>{
  const online=fixture({online:true});
  await new Promise(resolve=>setTimeout(resolve,20));
  assert.deepEqual(online.calls.map(url=>url.split('?')[0]),['/api/v3/me','/api/v3/farmer/dashboard'],
    'first online view loads identity and one combined dashboard read, without inbox or extra today reads');
  assert.match(online.rootElement.innerHTML,/तुम्हाला मिळणारी रक्कम/);
  assert.match(online.rootElement.innerHTML,/एकूण दूध 18.5 लि\./);
  assert.match(online.rootElement.innerHTML,/अनामत/,'anamat is displayed as a deduction');
  assert.match(online.rootElement.innerHTML,/farmer-day-shifts/,'bill shows each day with morning and evening in parallel');
  assert.match(online.rootElement.innerHTML,/farmer-day-metrics/,'each shift exposes litres, fat, SNF and rate in separate fields');
  assert.doesNotMatch(online.rootElement.innerHTML,/min-width:560px/,'farmer bill view must not force horizontal scrolling');
  assert.match(online.rootElement.innerHTML,/पाचशे एकोणसत्तर रुपये पन्नास पैसे/,'bill shows its payable amount in Marathi words');
  assert.match(online.rootElement.innerHTML,/दूध नोंदी पहा/);

  online.get('start').value='2026-12-02';online.get('end').value='2026-12-10';
  await online.get('farmerDateForm').onsubmit({preventDefault(){}});
  assert.equal(online.calls.filter(url=>url==='/api/v3/me').length,1,'changing date range reuses authenticated identity');
  assert.equal(online.calls.filter(url=>url.startsWith('/api/v3/farmer/dashboard?')).length,2,'date change makes one combined dashboard request');
  assert.equal(online.calls.filter(url=>url.startsWith('/api/v3/collections')).length,0,'date change does not separately fetch today collections');

  const offline=fixture({online:false,cachedDashboard:online.dashboard,
    cachedPath:online.calls.find(url=>url.startsWith('/api/v3/farmer/dashboard?'))});
  await new Promise(resolve=>setTimeout(resolve,20));
  assert.equal(offline.calls.length,0,'offline startup makes no API requests');
  assert.match(offline.rootElement.innerHTML,/माझी डेअरी/,'offline startup renders the farmer shell');
  assert.match(offline.rootElement.innerHTML,/तुम्हाला मिळणारी रक्कम/,'cached finalized bill is visible offline');
  offline.get('start').value='2026-12-02';offline.get('end').value='2026-12-10';
  await offline.get('farmerDateForm').onsubmit({preventDefault(){}});
  assert.doesNotMatch(offline.rootElement.innerHTML,/8\.50 लि\./,'a cache miss for new dates must not present the prior range as current');
  assert.match(offline.rootElement.innerHTML,/या फोनवर ही माहिती जतन केलेली नाही/,'an unavailable offline range explains the cache miss');
  assert.equal(offline.calls.length,0,'an uncached offline date range still makes no API request');

  const worker=fs.readFileSync(path.join(root,'frontend/service-worker.js'),'utf8');
  const html=fs.readFileSync(path.join(root,'frontend/ecosystem/farmer.html'),'utf8');
  const offlineStore=fs.readFileSync(path.join(root,'frontend/ecosystem/farmer-offline.js'),'utf8');
  assert.match(worker,/dairyai-shell-v396-owner-offline-data/);
  assert.match(worker,/\/ecosystem\/farmer-offline\.js/);
  assert.match(html,/farmer-offline\.js\?v=394/);
  assert.match(offlineStore,/MAX_SCOPE_BYTES = 8 \* 1024 \* 1024/);
  assert.match(offlineStore,/dairyai-farmer-offline/);
  console.log('PASS: farmer offline shell/data, inline bill, and low-call date filtering');
})().catch(error=>{console.error(error);process.exit(1)});
