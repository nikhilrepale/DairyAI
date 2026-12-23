const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const app=fs.readFileSync('frontend/app.js','utf8');
const part=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
test('numeric search exactly matches rolls, including Devanagari, while name and center search remain available',()=>{
 const c=vm.createContext({});vm.runInContext(part('function farmerDirectoryMatch','const farmerRegister'),c);
 const rows=['1','10','11','100'].map(code=>({code,name:'Patil',center_name:'Satral'}));
 for(const q of ['1','१',' 1 '])assert.deepEqual(rows.filter(r=>c.farmerDirectoryMatch(r,q)).map(r=>r.code),['1']);
 assert.equal(rows.filter(r=>c.farmerDirectoryMatch(r,'patil')).length,4);
 assert.equal(rows.filter(r=>c.farmerDirectoryMatch(r,'satral')).length,4);
});
test('direct financial values produce changed-only payload, zero disables ghasara and schedules a zero difference',()=>{
 const values={},c=vm.createContext({$:s=>s.slice(1) in values?{}:null,value:id=>values[id]??'',t:(m,e)=>e,profileFocus(){}});
 vm.runInContext(part('function readGhasaraFields','function customerDialog'),c);
 Object.assign(values,{feGhasaraBase:'100',feGhasaraDeduction:'0',farmerDifferenceRate:'0',feEffective:''});
 assert.equal(c.readGhasaraFields('fe',{}),null);
 assert.equal(c.readProfileDifference('farmerDifferenceRate','feEffective','0.0000'),null);
 const g=c.readGhasaraFields('fe',{enabled:true,base_litres:'100',deduction_litres:'2'});
 assert.equal(g.enabled,false);assert.equal(g.deduction_litres,'0');
 assert.equal(c.readProfileDifference('farmerDifferenceRate','feEffective','0.50').per_litre,'0');
 values.feGhasaraDeduction='100';assert.throws(()=>c.readGhasaraFields('fe',{}),/smaller than base/);
});
test('one combined staff page; centre draft is submitted with staff and never independently posted',()=>{
 const save=part('async function workerSave','function workerBankDialog');
 assert.match(save,/new_center_name/);assert.doesNotMatch(save,/post\('\/api\/v3\/centers/);
 assert.match(part('function workerDialog','async function workerSave'),/workerCentreCancel/);
 assert.match(part('async function peopleWorkersPage','async function ownerCollectorDirectory'),/workerLinkCollector/);
 const menu=part('const moreGroups=','function managementPage');
 assert.doesNotMatch(menu,/\['centers',dairyNavIcon/);
});
test('collector registration and reassignment send exactly one atomic request, and ordinary worker omits centre fields',async()=>{
 const values={workerKind:'COLLECTOR',workerName:'Collector Example',workerPhone:'9123456789',workerSalary:'12000',workerCenter:'new',workerNewCenterName:'North'};
 const calls=[],ctx=vm.createContext({value:id=>values[id]??'',check:()=>true,staffUI:{workers:[],bankInitial:{}},
   api:async(path,method,body)=>{calls.push({path,method,body});return {id:1}},post:async(path,body)=>{calls.push({path,method:'POST',body});return {id:1}},
   put:async(path,body)=>{calls.push({path,method:'PUT',body});return {id:1}},state:{page:'peopleWorkers'},closeModal(){},toast(){},go:async()=>{},t:(m,e)=>e});
 vm.runInContext(part('async function workerSave','function workerBankDialog'),ctx);
 await ctx.workerSave({dataset:{id:''}});
 assert.equal(calls.length,1);assert.equal(calls[0].path,'/api/v2/payroll/collector-workers');
 assert.equal(calls[0].body.new_center_name,'North');assert.equal('center_id' in calls[0].body,false);
 values.workerNewCenterName='';await assert.rejects(ctx.workerSave({dataset:{id:''}}),/Select a centre/);assert.equal(calls.length,1);
 values.workerCenter='2';values.workerCollector='7';await ctx.workerSave({dataset:{id:'1'}});
 assert.equal(calls[1].method,'PUT');assert.equal(calls[1].body.center_id,2);assert.equal(calls[1].body.collector_user_id,7);
 values.workerKind='WORKER';await ctx.workerSave({dataset:{id:''}});
 assert.equal(calls[2].path,'/api/v2/payroll/workers');assert.equal('center_id' in calls[2].body,false);assert.equal('new_center_name' in calls[2].body,false);
});
