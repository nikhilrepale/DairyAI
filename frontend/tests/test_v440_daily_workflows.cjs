'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'../owner-adaptive.css'),'utf8');
const benefits=fs.readFileSync(path.join(__dirname,'../ecosystem/benefits.js'),'utf8');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const t=(_mr,en)=>en,clean=x=>String(x??''),money=x=>'₹'+x;
const directory={complete:true,branches:[{bank_name:'ICICI Bank',branch_name:'Satral',ifsc:'ICIC0123456'}]};
function field(value=''){return {value,isConnected:true,listeners:{},addEventListener(k,f){this.listeners[k]=f},setAttribute(){}}}
const tick=()=>new Promise(r=>setImmediate(r));

test('stock opens with one compact valuation and actionable product cards',()=>{
 const c=vm.createContext({DairyAIRegister486:(()=>{const w={};require('node:vm').runInNewContext(require('node:fs').readFileSync(require('node:path').join(__dirname,'../ecosystem/register-v486.js'),'utf8'),{window:w});return w.DairyAIRegister486;})(),state:{lang:'en'},dairyNavIcon:()=>'<svg></svg>',t,clean,money,num:x=>x,btn:(s,a)=>'<button data-action="'+a+'">'+s+'</button>',table:(cols,rows)=>'<table>'+cols.join('|')+rows+'</table>'});
 vm.runInContext(extract('function v519FeedMoney','function v511MoneyPair')+extract('function feedQuantity','function feedLedgerMarkup')+extract('function feedStockMarkup','async function feedPage'),c);
 const html=c.feedStockMarkup({total_inventory_value:72000,low_stock_alerts:[],products:[{id:1,stock_value:43200,product_name:'Kandi',product_code:'INTERNAL-CODE',available_quantity:36,unit:'BAG',purchase_price:1200,selling_price:1220}]});
 assert.match(html,/Available stock value/);assert.match(html,/₹72,000/);assert.match(html,/Kandi/);
 assert.doesNotMatch(html,/INTERNAL-CODE|Average cost|class="stats"|Low stock/);
 assert.match(html,/data-action="v509StockDetail" data-id="1"/);assert.match(html,/Buy rate/);assert.match(html,/Sell rate/);assert.match(html,/₹43,200/);assert.match(html,/₹1,200/);assert.match(html,/₹1,220/);
});

test('daily sale register shows names; farmer mode shows dates without redundant groups',()=>{
 const c=vm.createContext({DairyAIRegister486:(()=>{const w={};require('node:vm').runInNewContext(require('node:fs').readFileSync(require('node:path').join(__dirname,'../ecosystem/register-v486.js'),'utf8'),{window:w});return w.DairyAIRegister486;})(),state:{lang:'en',session:{role:'OWNER'}},t,clean,money});
 vm.runInContext(extract('function v513PayLabel','function feedQuickMarkup')+extract('function v487FeedRowActions','async function v487DeleteFeed')+extract('function feedQuantity','let feedLedgerSeq'),c);
 const row={item_id:1,date:'2026-12-15',name:'Dilip Repale',code:'ROLL-42',product:'Feed',unit:'BAG',quantity:'1.000',line_total:'1220',editable:true};
 const html=c.feedLedgerMarkup([row,{...row,item_id:2,date:'2026-12-14'},{...row,item_id:3,date:'2026-12-14'}]);
 assert.equal((html.match(/class="feed-date-group"/g)||[]).length,0);
 assert.equal((html.match(/<td>/g)||[]).length,6);
 assert.match(html,/ROLL-42 .* Dilip Repale/);
 assert.doesNotMatch(html,/1\.000|2026-12-15/);
 c.state.feedMode='farmer';assert.match(c.feedLedgerMarkup([row]),/15\/12\/2026/);
 assert.match(css,/\.owner-feed-ledger table\{width:100%;min-width:0;table-layout:fixed/);
});

test('bank directory requires both matching fields and a complete unambiguous directory',()=>{
 const c=vm.createContext({});vm.runInContext(extract('const BANK_DIRECTORY_PATH','async function bankDirectory'),c);
 assert.equal(c.uniqueBankBranch(directory,'icici',' SATral ').ifsc,'ICIC0123456');
 assert.equal(c.uniqueBankBranch(directory,'icici',''),null);
 assert.equal(c.uniqueBankBranch(directory,'icici','Sat'),null);
 assert.equal(c.uniqueBankBranch({...directory,complete:false},'ICICI','Satral'),null);
 assert.equal(c.uniqueBankBranch({complete:true,branches:[...directory.branches,{...directory.branches[0],ifsc:'ICIC0654321'}]},'ICICI','Satral'),null);
});

test('bank autofill uses the scoped cached directory and does not overwrite user edits or stale lookups',async()=>{
 const bank=field(''),branch=field(''),ifsc=field('OLDX0123456');let scope='owner-A',fetches=0,cacheReads=0;
 const fields={'#xBank':bank,'#xBranch':branch,'#xIfsc':ifsc};
 const c=vm.createContext({state:{token:'token'},navigator:{onLine:true},$:key=>fields[key],ownerOfflineScope:()=>scope,
 ownerSnapshot:async(s,p)=>{assert.equal(s,scope);assert.equal(p,'/api/v3/banks/directory');cacheReads++;return {value:directory,savedAt:Date.now()}},
 ownerSnapshotFresh:()=>true,api:async()=>{fetches++;return directory}});
 vm.runInContext(extract('const BANK_DIRECTORY_PATH','function farmerCenterDialog'),c);
 c.attachLegacyBankSuggestions('x');bank.value='ICICI';bank.listeners.input();branch.value='Satral';branch.listeners.input();branch.listeners.blur();await tick();
 assert.equal(ifsc.value,'ICIC0123456');assert.equal(fetches,0);assert.equal(cacheReads,1);
 branch.value='Satral East';branch.listeners.input();assert.equal(ifsc.value,'');
 branch.listeners.blur();await tick();assert.equal(ifsc.value,'');
 branch.value='Satral';branch.listeners.input();branch.listeners.blur();
 ifsc.value='MANU0123456';ifsc.listeners.input();await tick();assert.equal(ifsc.value,'MANU0123456');
 ifsc.value='';ifsc.listeners.input();branch.listeners.blur();scope='owner-B';await tick();assert.equal(ifsc.value,'');
});

test('new forms omit employee number, job title and centre code; Anamat and referral hide legacy copy',()=>{
 const worker=extract('function workerDialog','function workerBankDialog');
 assert.doesNotMatch(worker,/input\('workerCode'|input\('workerRole'/);
 assert.match(worker,/data-marathi-suggestions="off"/);
 assert.doesNotMatch(extract('function ownerNewCenter','async function ownerCollectorDialog'),/ownerCenterCode/);
 const credit=extract('async function settlementCreditsPage','async function anamatDialog');
 assert.doesNotMatch(credit,/oldPartial|earlier partial draft/);assert.match(credit,/Credit the full selected balance/);
 assert.doesNotMatch(benefits,/DairyAI मालक शुल्क|शुल्क वजा करून/);
});
