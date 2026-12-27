const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const app=fs.readFileSync('frontend/app.js','utf8');
function fixture(){
 const customers=[{id:1,code:'1',name:'A',center_id:1,milk_category:'COW1'},{id:2,code:'2',name:'B',center_id:1,milk_category:'COW1'}];
 const w={};vm.runInNewContext(fs.readFileSync('frontend/ecosystem/register-v486.js','utf8'),{window:w});
 const context=vm.createContext({DairyAIRegister486:w.DairyAIRegister486,v486MilkPending:()=>false,v496WarningLabel:()=>'',state:{customers,ledgerStart:'2026-12-11',ledgerEnd:'2026-12-20'},navigator:{onLine:true},dairyDay:()=> '2026-12-18',centerLabel:()=> 'C1',termDates:()=>['2026-12-17','2026-12-18','2026-12-19'],t:(mr,en)=>en,clean:v=>String(v??'')});
 require('../frontend/tests/v515-fixture-helpers.cjs').attachQuality(context);
 vm.runInContext(app.slice(app.indexOf('function milkDecimal'),app.indexOf('function quickFarmer'))+';'+app.slice(app.indexOf('function workflowVague'),app.indexOf('function workflowVolumeBlur'))+';'+app.slice(app.indexOf('const termUI='),app.indexOf('function termUpdateShiftProgress')),context);
 const run=s=>vm.runInContext(s,context);
 run("termUI.day='2026-12-18';termUI.farmer='1';termUI.masterById=new Map(state.customers.map(f=>[f.id,f]));termUI.visible=new Map()");
 return run;
}
test('one shift at a time and all valid drafts in term are eligible independently of visible day, shift or farmer',()=>{
 const run=fixture();
 run(`for(const [id,date,shift,litres] of [[1,'2026-12-17','morning','7'],[2,'2026-12-18','evening','8'],[2,'2026-12-19','morning','9'],[1,'2026-12-10','morning','4']]){const key=termKey(id,date,shift,'cow');termUI.drafts.set(key,{key,farmer_id:id,date,shift,milk_type:'cow',roll:String(id),center_id:1,litres,fat:'4',snf:'8.5'});}`);
 assert.equal(run('termEligibleDrafts().length'),2);
 assert.equal(run("termRowList().every(r=>r.key.includes('|morning|'))"),true);
 run("termUI.shift='evening';termUI.mode='farmer';termUI.farmer='2'");
 assert.equal(run("termRowList().every(r=>r.key.includes('|evening|'))"),true);
 assert.equal(run('termEligibleDrafts().length'),2);
 run("termUI.locked=[{start:'2026-12-17',end:'2026-12-17'}]");
 assert.equal(run('termEligibleDrafts().length'),1);
});
test('existing record editable inline; conflicts locked; saved corrections need online, complete quality and matching version',()=>{
 const run=fixture();
 run(`termUI.rows=[{id:12,version:2,farmer_id:1,date:'2026-12-18',shift:'morning',milk_type:'cow',litres:'10',fat:'4',snf:'8.5',editable:true,quality_approved:true}];termUI.visible=new Map(termRowList().map(r=>[r.key,r]));`);
 assert.match(run('termRowMarkup(termRowList()[0])'),/data-term-field="litres"/);
 run(`const key=termRowList()[0].key;termUI.drafts.set(key,{key,record_id:12,expected_version:2,priced:true,farmer_id:1,date:'2026-12-18',shift:'morning',litres:'11',fat:'4',snf:'8.5'});`);
 assert.equal(run('termEligibleDrafts().length'),1);
 run('navigator.onLine=false');assert.equal(run('termEligibleDrafts().length'),0);
 run('navigator.onLine=true;termUI.rows[0].version=3');
 assert.equal(run('termEligibleDrafts().length'),0);
 assert.match(run('termRowMarkup(termRowList()[0])'),/Draft conflict/);
 assert.doesNotMatch(run('termRowMarkup(termRowList()[0])'),/data-term-field/);
});
