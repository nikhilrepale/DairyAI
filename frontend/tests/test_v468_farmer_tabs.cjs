'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const fields=['Name','Bank','Branch','Ifsc','Number','Confirm','Type','PaymentMode','BankQuery','DraftBank','DraftBranch','DraftIfsc','Picker'];
const original={configured:true,masked_account:'••••1234',beneficiary_name:'Farmer A',bank_name:'State Bank of India',branch_name:'Satral',ifsc:'SBIN0001234',account_type:'CURRENT',payment_mode:'RTGS'};
const rows=[{bank_name:original.bank_name,branch_name:original.branch_name,ifsc:original.ifsc},{bank_name:'Bank of Maharashtra',branch_name:'Rahuri',ifsc:'MAHB0001234'}];
function element(value=''){
 return {value,hidden:false,disabled:false,dataset:{},children:[],isConnected:true,events:{},attrs:{},
  setAttribute(k,v){this.attrs[k]=v;},append(...nodes){this.children.push(...nodes);},replaceChildren(...nodes){this.children=nodes;},
  addEventListener(k,fn){this.events[k]=fn;},focus(){this.focused=true;this.onfocus?.();},contains(){return false;},closest(){return this;},checkValidity(){return true;}};
}
function fixture(prefix='editBank',existing=original){
 const els=new Map(),selects=new Map(),putCalls=[],postCalls=[],focuses=[];
 const configured=!!existing.configured||!!existing.masked_account;
 const nameId=prefix==='newBank'?'cName':'feName';
 const add=(id,v='')=>{const e=element(v);els.set('#'+id,e);return e;};
 const initial={Name:existing.beneficiary_name||'',Bank:existing.bank_name||'',Branch:existing.branch_name||'',Ifsc:existing.ifsc||'',Type:existing.account_type||(!configured?'SAVINGS':''),PaymentMode:existing.payment_mode||'NEFT',BankQuery:[existing.bank_name,existing.branch_name].filter(Boolean).join(' — ')||existing.ifsc||''};
 for(const suffix of fields)add(prefix+suffix,initial[suffix]||'');
 add(nameId,'Farmer A');add('fePayout','BANK');add('cPayout','BANK');
 const editValues={fePhone:'9000000001',feWhatsapp:'',feVillage:'Village',feCenter:'1',feGovId:'',feCategory:'COW1',feBachat:'1.25',feInterest:'2.5',feEffective:'2026-12-21',feCowIds:'',fePan:'',feAadhaar:''};
 const createValues={cPhone:'9000000001',cWhatsapp:'',cVillage:'Village',cCenter:'1',cCategory:'COW1',cBachat:'1.25',cInterest:'2.5',cGovernmentId:'',cCowIds:'',cPan:'',cAadhaar:''};
 for(const [id,v] of Object.entries({...editValues,...createValues}))add(id,v);
 add('feVerified').checked=true;const deductions=add('editSection2');deductions.dataset={managed:'1',enabled:'anamat,interest',anamatInitial:'0',interestInitial:'0'};add('newSection2');
 const root=element();root.dataset.configured=String(configured);els.set('#dialog [data-profile-bank="'+prefix+'"]',root);
 const host=els.get('#'+prefix+'Picker');host.dataset={draftOpen:'false',searchPending:'false'};
 let readCount=0,networkCount=0,scope='tenant';
 const ctx=vm.createContext({window:{},state:{token:'token',session:{role:'OWNER'},customerProfile:{id:7,version:4,term_interest_rate:null,bachat_per_litre:'0',milk_category:'COW1'},farmerOriginalPayout:'BANK',farmerBankConfigured:configured,bankEditInitial:initial},
  localStorage:{},$:selector=>els.get(selector)||null,value:id=>els.get('#'+id)?.value??'',check:id=>!!els.get('#'+id)?.checked,
  clean:s=>String(s??'').replaceAll('&','&amp;').replaceAll('"','&quot;').replaceAll('<','&lt;'),
  input:(id,label,v='',type='text',extra='')=>`<div class="field"><label>${label}</label><input id="${id}" value="${v}" type="${type}" ${extra}></div>`,
  select:(id,label,opts,selected)=>`<select id="${id}">${opts.map(o=>`<option value="${o[0]}" ${o[0]===selected?'selected':''}>${o[1]}</option>`).join('')}</select>`,
  t:(_mr,en)=>en,ownerOfflineScope:()=>scope,storageRead:()=>null,storageWrite(){},
  ownerSnapshot:async()=>{readCount++;return {value:{complete:true,branches:rows}};},ownerSnapshotFresh:()=>true,bankDirectory:async()=>{networkCount++;return {complete:true,branches:rows}},
  bankRefreshes:new Map(),BANK_DIRECTORY_PATH:'/api/v3/banks/directory',BANK_DIRECTORY_TTL:300000,navigator:{onLine:true},
  document:{createElement:()=>element(),activeElement:null},setTimeout,clearTimeout,Promise,profileFocus:id=>focuses.push(id),readAadhaar:()=>null,readGhasaraFields:()=>null,readProfileDifference:()=>null,
  put:async(path,payload)=>{putCalls.push({path,payload});return {id:7}},post:async(path,payload)=>{postCalls.push({path,payload});return {id:8,code:'8'}},
  rememberSavedBankLocally:async()=>{},closeModal(){},refreshCustomers:async()=>{},loadFarmerRegister:async()=>{},go:async()=>{},showModal(){},btn(){return ''},dairyNavIcon(){return ''},toast(){},today:()=> '2026-12-23'});
 vm.runInContext(extract('function profileBankFields','function readBankFields'),ctx);
 const markup=ctx.profileBankFields(prefix,existing);
 const selectors=['.v466-bank-options','[data-bank-draft]','[data-bank-add]','[data-bank-dropdown]','[data-bank-cancel-search]','[data-bank-mask]','[data-bank-account-editor]','[data-bank-holder-editor]','[data-bank-holder-text]','[data-bank-draft-error]','[data-bank-ifsc]','[data-bank-ifsc-card]','[data-bank-branch-status]','[data-bank-select-draft]','[data-bank-change-account]','[data-bank-change-holder]'];
 if(configured)selectors.push('[data-bank-cancel-account]');
 for(const selector of selectors){
  const attribute=selector.startsWith('.')?selector.slice(1):selector.slice(1,-1);
  assert.ok(markup.includes(attribute),selector+' missing from actual markup');
  selects.set(selector,element());
 }
 assert.equal(markup.match(new RegExp('id="'+prefix+'DraftBank"','g')).length,1);
 selects.get('[data-bank-mask]').hidden=!configured;
 selects.get('[data-bank-account-editor]').hidden=configured;
 selects.get('[data-bank-holder-editor]').hidden=true;
 selects.get('[data-bank-draft]').hidden=true;
 selects.get('[data-bank-ifsc-card]').hidden=!initial.Ifsc;
 selects.get('.v466-bank-options').hidden=true;
 const cancelDraft=[element(),element()];root.querySelector=s=>selects.get(s)||null;root.querySelectorAll=s=>s==='[data-bank-cancel-draft]'?cancelDraft:[];
 vm.runInContext(extract('function bankSearchKey','async function rememberSavedBankLocally'),ctx);
 vm.runInContext(extract('function ensureProfileBankSelection','function customerDialog'),ctx);
 vm.runInContext(extract('function readBankFields','function readAadhaar'),ctx);
 vm.runInContext(extract('async function saveCompleteFarmer','async function saveInlineFarmerBank'),ctx);
 vm.runInContext(extract('async function saveCustomer','const BANK_DIRECTORY_PATH'),ctx);
 ctx.attachSavedBankPicker(prefix,nameId);
 return {ctx,markup,putCalls,postCalls,focuses,host,selects,cancelDraft,get:id=>els.get('#'+prefix+id),input:id=>els.get('#'+id),select:s=>selects.get(s),
  setScope:v=>{scope=v;},counts:()=>({readCount,networkCount})};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test('existing profile: manual branch cancel preserves saved selection, masked account, metadata and typed confirmation',async()=>{
 const f=fixture();await tick();
 assert.ok(f.markup.includes(original.masked_account));assert.ok(!f.markup.includes('000012345678'));
 assert.match(f.markup,/data-bank-account-editor hidden/);
 assert.match(f.markup,/data-bank-holder-editor hidden/);
 f.select('[data-bank-change-account]').onclick();f.get('Number').value='000012345678';f.get('Confirm').value='000012345678';
 f.select('[data-bank-add]').onclick();assert.equal(f.host.dataset.draftOpen,'true');
 f.get('DraftBank').value='Mistaken bank';f.get('DraftBranch').value='Village';f.get('DraftIfsc').value='BAD';
 assert.throws(()=>f.ctx.ensureProfileBankSelection('editBank'),/cancel the new branch/);
 f.select('[data-bank-select-draft]').onclick();assert.equal(f.select('[data-bank-draft-error]').hidden,false);
 f.cancelDraft[0].onclick();assert.equal(f.host.dataset.draftOpen,'false');assert.equal(f.get('DraftBank').value,'');
 assert.equal(f.get('Bank').value,original.bank_name);assert.equal(f.get('Branch').value,original.branch_name);
 assert.equal(f.get('Ifsc').value,original.ifsc);assert.equal(f.get('BankQuery').value,'State Bank of India — Satral');
 assert.equal(f.get('Number').value,'000012345678');assert.equal(f.get('Confirm').value,'000012345678');
 assert.equal(f.get('Type').value,'CURRENT');assert.equal(f.get('PaymentMode').value,'RTGS');
 f.select('[data-bank-cancel-account]').onclick();
 await f.ctx.saveCompleteFarmer();
 const sent=f.putCalls[0].payload;assert.equal(sent.bank_details,null);assert.equal(sent.term_changes.annual_interest_rate,'2.5');assert.equal(sent.bachat_per_litre,'1.25');
 assert.ok(!Object.keys(sent).some(k=>k.includes('installment')));assert.equal(f.counts().networkCount,0);
});
test('saved-bank search is local, incomplete search blocks save, replacement requires re-entry and cancel restores original routing',async()=>{
 const f=fixture();await tick();
 f.get('BankQuery').value='rahuri';f.get('BankQuery').oninput();
 assert.equal(f.select('.v466-bank-options').children.length,1);
 await assert.rejects(f.ctx.saveCompleteFarmer(),/cancel the search/);assert.equal(f.putCalls.length,0);
 f.select('.v466-bank-options').children[0].onclick();
 assert.equal(f.get('Ifsc').value,'MAHB0001234');assert.equal(f.get('Ifsc').dataset.savedBranchIfsc,'MAHB0001234');
 assert.equal(f.select('[data-bank-account-editor]').hidden,false);
 await assert.rejects(f.ctx.saveCompleteFarmer(),/enter and confirm/);
 f.get('Number').value='000011112222';f.get('Confirm').value='000011112223';
 await assert.rejects(f.ctx.saveCompleteFarmer(),/matching account numbers/);
 f.get('Confirm').value='000011112222';
 const details=f.ctx.validateProfileBank('editBank',true);
 assert.equal(details.account_number,'000011112222');assert.equal(details.saved_branch_ifsc,'MAHB0001234');assert.equal(details.account_type,'CURRENT');assert.equal(details.payment_mode,'RTGS');
 f.select('[data-bank-cancel-account]').onclick();assert.equal(f.get('Ifsc').value,original.ifsc);assert.equal(f.get('Number').value,'');
 assert.equal(f.get('Ifsc').dataset.savedBranchIfsc,undefined);assert.equal(f.select('[data-bank-account-editor]').hidden,true);
 assert.deepEqual(f.counts(),{readCount:1,networkCount:0});
});
test('new branch is only a local selection until final save; existing IFSC cannot be accidentally renamed',async()=>{
 const f=fixture();await tick();
 f.select('[data-bank-add]').onclick();f.get('DraftBank').value='Wrong bank';f.get('DraftBranch').value='Wrong branch';f.get('DraftIfsc').value=original.ifsc;
 f.select('[data-bank-select-draft]').onclick();assert.match(f.select('[data-bank-draft-error]').textContent,/already saved/);assert.equal(f.host.dataset.draftOpen,'true');
 f.cancelDraft[1].onclick();assert.equal(f.get('Ifsc').value,original.ifsc);
 f.select('[data-bank-add]').onclick();f.get('DraftBank').value='New bank';f.get('DraftBranch').value='New branch';f.get('DraftIfsc').value='NEWB0001234';
 f.select('[data-bank-select-draft]').onclick();assert.equal(f.get('Ifsc').value,'NEWB0001234');assert.equal(f.get('Ifsc').dataset.savedBranchIfsc,undefined);
 assert.equal(f.putCalls.length,0);assert.equal(f.postCalls.length,0);
 f.get('Number').value='000011112222';f.get('Confirm').value='000011112222';await f.ctx.saveCompleteFarmer();
 assert.equal(f.putCalls[0].payload.bank_details.branch_name,'New branch');
});
test('new farmer: defaults and holder autofill, saved branch required for bank; cash never sends bank details',async()=>{
 const f=fixture('newBank',{});await tick();
 assert.equal(f.get('Type').value,'SAVINGS');assert.equal(f.get('PaymentMode').value,'NEFT');assert.equal(f.get('Name').value,'Farmer A');
 f.input('cName').value='New farmer';f.input('cName').events.input();assert.equal(f.get('Name').value,'New farmer');
 f.get('Name').value='Different holder';f.get('Name').events.input();f.input('cName').value='Another name';f.input('cName').events.input();
 assert.equal(f.get('Name').value,'Different holder');
 await assert.rejects(f.ctx.saveCustomer(),/Select or add a bank and branch/);
 f.get('BankQuery').value='sbi';f.get('BankQuery').oninput();f.select('.v466-bank-options').children[0].onclick();
 f.get('Number').value='000011112222';f.get('Confirm').value='000011112222';
 await f.ctx.saveCustomer();assert.equal(f.postCalls[0].payload.bank_details.saved_branch_ifsc,'SBIN0001234');
 f.input('cPayout').value='CASH';f.select('[data-bank-add]').onclick();
 await f.ctx.saveCustomer();assert.equal(f.postCalls[1].payload.bank_details,null);
 assert.ok(!('installment' in f.postCalls[1].payload));
});
test('existing unconfigured legacy bank profile can save contact without forcing a bank account; cash preserves configured account',async()=>{
 const f=fixture('editBank',{});await tick();assert.equal(f.get('Name').value,'Farmer A');
 await f.ctx.saveCompleteFarmer();assert.equal(f.putCalls[0].payload.bank_details,null);
 const g=fixture();await tick();g.input('fePayout').value='CASH';g.select('[data-bank-add]').onclick();
 await g.ctx.saveCompleteFarmer();assert.equal(g.putCalls[0].payload.bank_details,null);assert.equal(g.putCalls[0].payload.payout_method,'CASH');
});
test('approved screens have three tabs, no installment, no advance/Anamat reads; existing repayment page still has term installment',()=>{
 const create=extract('function customerDialog','function togglePayoutBank');
 assert.match(create,/farmerSections\('new',basic,bank,financial\)/);
 assert.ok(create.indexOf('cCategory')>create.indexOf('const financial'));
 const edit=extract('async function customerDetail','async function saveCompleteFarmer');
 assert.match(edit,/profileBankFields\('editBank'/);
 assert.match(edit,/profileEffectiveField\('feEffective'\)/); assert.doesNotMatch(edit,/saveFarmerDifference|feGhasaraEnabled/);
 assert.doesNotMatch(edit,/\/api\/v2\/advances|\/api\/v2\/anamat|advance_installment|aInstallment|हप्ता/);
 const adv=extract('async function advanceDialog','async function saveAdvance');
 assert.match(adv,/aInstallment/);
 const css=fs.readFileSync(path.join(__dirname,'../owner-adaptive.css'),'utf8');
 assert.match(css,/\.v468-bank-search input\{padding-right:46px/);
 assert.match(css,/\.v468-bank-draft \.formgrid/);
});
