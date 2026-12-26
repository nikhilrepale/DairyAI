const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const app=fs.readFileSync('frontend/app.js','utf8'),css=fs.readFileSync('frontend/owner-adaptive.css','utf8'),admin=fs.readFileSync('frontend/platform-admin/setup.js','utf8');
test('six-column register restores roll, exact financial rates and direct invitation',()=>{
 const c=vm.createContext({farmerRegister:{ruleColumns:null},t:(_mr,en)=>en,clean:v=>String(v).replace(/</g,'&lt;'),btn:(label,action,cls,attrs)=>`<button data-action="${action}" ${attrs}>${label}</button>`,dairyNavIcon:()=>''});
 vm.runInContext(app.slice(app.indexOf('function milkDecimal'),app.indexOf('// Fast one-decimal entry')),c);
 vm.runInContext(app.slice(app.indexOf('function farmerRegisterRow('),app.indexOf('function renderFarmerRegisterRows')),c);
 const row={id:1,code:'99999',name:'Farmer <A>',center_name:'North',bachat_per_litre:'1.1250',difference_per_litre:'-0.1250',term_interest_rate:'0.0000'};
 const html=c.farmerRegisterRow(row,'');
 assert.equal((html.match(/<td/g)||[]).length,6);
 assert.match(html,/99999/); assert.match(html,/Add phone/);assert.match(c.farmerRegisterRow({...row,phone:'9123456789'},''),/shareAccount/);
 assert.match(html,/Farmer &lt;A>/);assert.match(html,/<small>North<\/small>/);
 assert.match(html,/1\.125/);assert.match(html,/>-0\.125<\/td>/);assert.match(html,/0%/);
 assert.match(c.farmerRegisterRow({...row,difference_per_litre:'0.5',term_interest_rate:null},'1'),/\+0\.5.*Dairy rate/s);
 assert.doesNotMatch(c.farmerRegisterRow(row,'1'),/North/);
 assert.match(c.farmerRegisterRow({id:2,name:'Cached'},''),/—/);
 assert.match(css,/\.farmer-financial-register\{display:block/);
 assert.match(css,/\.farmer-financial-register \.compact-directory-table\{width:100%;min-width:0;.*table-layout:fixed/);
});
test('top centre propagates to all inherited rows in the group without overwriting an explicit exception',()=>{
 const c=vm.createContext({});
 vm.runInContext(admin.slice(admin.indexOf('function workbookCentreName'),admin.indexOf('function workbookCanCommit')),c);
 function row(source,selected,initial,status='unmapped'){
   const options=[{value:'default',textContent:initial},{value:'42',textContent:'Exception'}];
   const select={value:selected,options},node={textContent:'select centre'};
   return {dataset:{sourceCenter:source,importStatus:status},select,node,querySelector:key=>key==='[data-import-row-center]'?select:node};
 }
 const a=row('1','default','Select'),b=row('1','default','Select'),override=row('1','42','Select'),other=row('2','default','Other');
 const host={querySelectorAll:()=>[a,b,override,other]};
 const name=c.workbookCentreName({id:7},[{id:7,name:'North'}]);
 c.updateWorkbookInheritedCentres(host,'1',name);
 for(const r of [a,b]){assert.equal(r.select.options[0].textContent,'North');assert.equal(r.select.value,'default');assert.equal(r.node.textContent,'पुन्हा तपासा')}
 assert.equal(override.select.value,'42');assert.equal(override.node.textContent,'select centre');
 assert.equal(other.select.options[0].textContent,'Other');
 c.updateWorkbookInheritedCentres(host,'1','South');
 assert.equal(a.select.options[0].textContent,'South');
 assert.equal(override.select.value,'42');
 c.updateWorkbookInheritedCentres(host,'1','');
 assert.equal(a.select.options[0].textContent,'वर केंद्र निवडा');
 // Default selections must not become explicit per-row IDs at collection time.
 assert.match(admin,/select.value&&select.value!=='default'\?\{id:Number\(select.value\)\}:null/);
});
