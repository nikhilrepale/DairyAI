'use strict';
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const source=fs.readFileSync(path.join(root,'frontend/ecosystem/farmers.js'),'utf8');

function el(id){return {id,innerHTML:'',textContent:'',value:'',hidden:false,disabled:false,
  onclick:null,onchange:null,oninput:null,addEventListener(){},querySelector(){return null},querySelectorAll(){return []}};}

(async()=>{
  const elements=new Map(),calls=[],cacheReads=[];
  const get=id=>{if(!elements.has(id))elements.set(id,el(id));return elements.get(id)};
  const me={role:'OWNER',dairy_id:4,user_id:8,dairy:{id:4},user:{id:8}};
  const centers={centers:[{id:3,name:'लोणी केंद्र'}]};
  const farmers={farmers:[{id:22,code:'105',name:'सुनिता पाटील',center_id:3,
    milk_category:'COW1',bachat_per_litre:'1.00'}],next_cursor:null};
  const cache={
    getSession:async token=>token==='owner-token'?me:undefined,
    get:async(scope,apiPath)=>{cacheReads.push([scope,apiPath]);
      if(apiPath==='/api/v3/centers')return centers;
      if(apiPath.startsWith('/api/v3/farmers?'))return farmers;
      return undefined;},
    put:async()=>true,putSession:async()=>true
  };
  const localValues=new Map([['dairyai-owner-device','device-1']]);
  const sandbox={
    document:{getElementById:get},window:{DairyAIOwnerOffline:cache},navigator:{onLine:false},
    sessionStorage:{getItem:key=>key==='dairyai-v3-token'?'owner-token':null,setItem(){},removeItem(){}},
    localStorage:{getItem:key=>localValues.get(key)||null,setItem:(key,value)=>localValues.set(key,value)},
    fetch:async url=>{calls.push(url);throw Error('unexpected offline request');},
    URLSearchParams,FormData:class{},setTimeout,clearTimeout,Promise,console,crypto:{randomUUID:()=> 'device-fallback'}
  };
  vm.runInNewContext(source,sandbox);
  await new Promise(resolve=>setTimeout(resolve,30));

  assert.equal(calls.length,0,'offline farmer-register startup makes no API calls');
  assert.match(get('app').innerHTML,/शेतकरी व्यवस्थापन/,'offline shell and navigation render');
  assert.match(get('farmerRows').innerHTML,/सुनिता पाटील/,'cached scoped farmer register renders');
  assert.equal(cacheReads.length,2,'only centers and the current farmer page are read');
  assert(cacheReads.every(([scope])=>scope==='d4:u8:rOWNER:device:device-1'),
    'offline reads are scoped to dairy, user, role, and device');
  console.log('PASS: owner farmer register opens from scoped cache without offline API calls');
})().catch(error=>{console.error(error);process.exit(1)});
