const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.join(__dirname,'..');
const read=f=>fs.readFileSync(path.join(root,f),'utf8');

function runtime(){
 const nodes=new Map();
 const document={querySelector(s){
  if(!nodes.has(s))nodes.set(s,{hidden:false,textContent:'',innerHTML:'',classList:{toggle(k,v){this[k]=v}},setAttribute(k,v){this[k]=v},addEventListener(){}});
  return nodes.get(s);
 },querySelectorAll(){return []},addEventListener(){}};
 const storage={getItem(){return null},setItem(){},removeItem(){}};
 const ctx=vm.createContext({document,window:{addEventListener(){}},location:{search:'',protocol:'https:'},navigator:{},localStorage:storage,sessionStorage:storage,matchMedia:()=>({matches:true}),confirm:()=>true});
 vm.runInContext(read('app.js').replace(/\ninit\(\);/,'\n'),ctx);
 return {nodes,run:s=>vm.runInContext(s,ctx)};
}

test('every owner workspace has its own page title and secondary header; only home has the brand and account controls',()=>{
 const {run,nodes}=runtime();
 run("state.lang='en';state.session={role:'OWNER'};buildNav()");
 assert.equal(nodes.get('#ownerPageBack').hidden,true);
 for(const [page,title] of Object.entries({management:'Management',customers:'Farmers',peopleWorkers:'Collectors & staff',milk:'Milk purchase',milkSales:'Milk sales',feed:'Cattle Feed',billing:'Payments & Salary',payroll:'Monthly Salaries',anamat:'Anamat distribution',rebates:'Bakshis / Rebates',rates:'Rate Charts',advances:'Advance',settings:'Settings',reports:'Reports'})){
  run(`state.page='${page}';buildNav()`);
  assert.equal(nodes.get('#pageTitle').textContent,title,page);
  assert.equal(nodes.get('#ownerPageBack').hidden,false);
  assert.equal(nodes.get('#shell').classList['v470-secondary-page'],true);
 }
 run("state.page='home';buildNav()");
 assert.equal(nodes.get('#shell').classList['v470-secondary-page'],false);
 const css=read('owner-adaptive.css');
 assert.match(css,/v470-secondary-page \.topbar \.dairy-brand/);
 assert.match(css,/v470-secondary-page \.header-actions \[data-action="logout"\]/);
 assert.match(css,/v470-secondary-page #dairyai-version-label/);
});

test('back returns to the actual prior page, ignores refreshes and respects unsaved changes',()=>{
 const {run}=runtime();
 run("go=async (page,options={})=>{trackOwnerPage(page);if(page==='milk')state.milkLanding=options.landing||!options.entry;state.page=page;};state.page='home';go('management');go('customers');go('customers')");
 assert.equal(run("ownerPageTrail.join(',')"),'home,management');
 run("ledgerConfirmDiscard=()=>false;ownerPageBack()");
 assert.equal(run('state.page'),'customers');
 assert.equal(run("ownerPageTrail.join(',')"),'home,management');
 run("ledgerConfirmDiscard=()=>true;studioConfirmDiscard=()=>false;ownerPageBack()");
 assert.equal(run('state.page'),'customers');
 run("studioConfirmDiscard=()=>true;milkSaleConfirmDiscard=()=>false;ownerPageBack()");
 assert.equal(run('state.page'),'customers');
 run("milkSaleConfirmDiscard=()=>true;ownerPageBack()");
 assert.equal(run('state.page'),'management');
 run("ownerPageBack()");
 assert.equal(run('state.page'),'home');
 assert.equal(run('ownerPageTrail.length'),0);
 run("go('milk');go('check');ownerPageBack()");
 assert.equal(run('state.page'),'milk');
 run('ownerPageBack()');assert.equal(run('state.page'),'home');
});

test('farmer register keeps roll, savings, difference and interest, with an icon-only accessible share',()=>{
 const {run}=runtime();
 const row=run("farmerRegisterRow({id:1,code:'1',name:'Farmer',center_name:'Centre',phone:'9876543210',bachat_per_litre:2,difference_per_litre:0.5,term_interest_rate:1},false)");
 assert.match(row,/v469-farmer-roll"><b>1<\/b>/);
 assert.match(row,/\+0.5/);
 assert.match(row,/1%/);
 assert.match(row,/data-action="shareAccount"[^>]*aria-label="[^"]+"/);
 assert.match(row,/ui\.svg#send/);
 assert.doesNotMatch(row,/>पाठवा<|>Send</);
 const markup=read('app.js');
 assert.match(markup,/id="farmerRegisterCount"><\/div><div class="v532-tools">/);
 assert.match(markup,/id="v532FarmerEdit"/);
 assert.doesNotMatch(markup,/class="tab milk-work-back"/);
});
