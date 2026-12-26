const {test}=require('node:test'),assert=require('node:assert/strict');
const pricing=require('../ecosystem/offline-pricing.js'),layout=require('../ecosystem/bill-layout.js');
const chart={id:7,version:2,purpose:'PURCHASE',milk_type:'cow',chart_type:'FAT_SNF_MATRIX',match_policy:'BILINEAR_INTERPOLATION',effective_from:'2026-12-21',effective_to:'2026-12-31',fats:[30000,40000],snfs:[80000,90000],rates:[400000,440000,420000,460000]};
const bundle={schema:1,as_of:'2026-12-25',valid_from:'2026-12-21',valid_until:'2026-12-31',charts:[chart],rules:{'11':[['2026-12-21',15000,15000],['2026-12-27',0,0]]}};
const args={farmer_id:11,milk_type:'cow',collection_date:'2026-12-25',quantity:'50',fat:'3.5',snf:'8.5'};
test('interpolation, deferred premium and high quantities use exact decimal cash rounding',()=>{
 const q=pricing.quote(bundle,args);assert.equal(q.rate_per_litre,'44.5000');assert.equal(q.amount,'2225.00');
 assert.equal(pricing.quote(bundle,{...args,quantity:'250.125'}).amount,'11130.56');
 assert.equal(pricing.quote(bundle,{...args,collection_date:'2026-12-27'}).rate_per_litre,'43.0000');
 assert.equal(pricing.quote(bundle,args,{chart_id:7,adjustment:-10000,withheld:0}).rate_per_litre,'42.0000');
});
test('old or missing original chart, another farmer and dates outside cached coverage never use guessed rates',()=>{
 for(const change of [{farmer_id:12},{collection_date:'2026-12-20'},{collection_date:'2027-01-01'},{milk_type:'buffalo'},{quantity:'0'}])assert.equal(pricing.quote(bundle,{...args,...change}),null);
 assert.equal(pricing.quote(bundle,args,null),null);assert.equal(pricing.quote(bundle,args,{chart_id:6,adjustment:0,withheld:0}),null);
});
test('fixed, exact, nearest lower, nearest and FAT-only policies match the server rules',()=>{
 const withChart=c=>({...bundle,charts:[{...chart,...c}]});
 assert.equal(pricing.quote(withChart({chart_type:'FIXED_RATE',fixed_rate:400001}),args).amount,'2075.01');
 assert.equal(pricing.quote(withChart({match_policy:'EXACT_MATCH'}),args),null);
 for(const policy of ['NEAREST','NEAREST_LOWER'])assert.equal(pricing.quote(withChart({match_policy:policy}),args).rate_per_litre,'41.5000');
 assert.equal(pricing.quote(withChart({chart_type:'FAT_ONLY',match_policy:'INTERPOLATE',snfs:[],rates:[400000,420000]}),args).rate_per_litre,'42.5000');
});
test('signed total preserves carry and advances, omits separate subtotals, includes whole-litre decimal',()=>{
 const h=layout.financeTable({credits:[['दूध रक्कम',150]],deductions:[['उचल हप्ता',250]],payable:-100},{carry_forward:0,advance_outstanding_after:300});
 assert.match(h,/\+150\.00/);assert.match(h,/−250\.00/);assert.match(h,/एकूण देय \/ बाकी<\/th><td>0\.00<\/td><td>400\.00/);
 assert.doesNotMatch(h,/एकूण जमा|एकूण कपात/);assert.equal(layout.compact(50,true),'50.0');
});
test('separate current-price database survives restart, replaces versions and isolates scope',async()=>{
 const vm=require('node:vm'),fs=require('node:fs');
 const {indexedDB}=require('../../scripts/ci/node_modules/fake-indexeddb');
 const source=fs.readFileSync(require.resolve('../ecosystem/offline-pricing.js'),'utf8');
 const window={indexedDB,navigator:{onLine:true}};
 const ctx=vm.createContext({window,Intl,Date,TextEncoder,console});
 vm.runInContext(source,ctx);
 const local=window.DairyAIOfflinePricing;let scope='owner:d1:u1',reads=0,value={...bundle,as_of:local.today()};
 const client=local.createClient({scope:()=>scope,get:async()=>{reads++;return value;}});
 await Promise.all([client.refresh(),client.refresh(),client.refresh()]);assert.equal(reads,1);
 assert.equal(client.current().charts[0].id,7);
 value={...value,charts:[{...chart,id:8}]};await client.refresh(true);assert.equal(client.current().charts[0].id,8);
 window.navigator.onLine=false;
 const restored=local.createClient({scope:()=>scope,get:async()=>{throw Error('offline');}});
 await restored.refresh();assert.equal(restored.current().charts[0].id,8);
 scope='owner:d2:u1';assert.equal(restored.current(),null);await restored.refresh();assert.equal(restored.current(),null);
 scope='owner:d1:u1';await restored.refresh();assert.equal(restored.current().charts[0].id,8);
});
