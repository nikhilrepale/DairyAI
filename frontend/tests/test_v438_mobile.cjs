'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {test}=require('node:test');
const path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'../owner-adaptive.css'),'utf8');
function extract(start,end){const a=app.indexOf(start),b=app.indexOf(end,a+1);assert(a>=0&&b>a);return app.slice(a,b);}
const t=(_mr,en)=>en;
const clean=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
test('checking only removes duplicated context when every displayed register row has the same date, shift and centre',()=>{
 const ctxNode={hidden:true,textContent:''};
 let common=false;
 const register={classList:{toggle:(_name,v)=>common=v}};
 const context=vm.createContext({state:{workflowRows:[]},$:id=>id==='#reviewContext'?ctxNode:register,t,centerLabel:id=>'Centre '+id});
 vm.runInContext(extract('function reviewContextText','function reviewDetails'),context);
 const r={id:1,center_id:1,center_name:'Alpha',date:'2026-12-20',shift:'morning'};
 for(const [rows,expected] of [[[r,{...r,id:2}],true],[[r,{...r,id:2,shift:'evening'}],false],[[r,{...r,id:2,date:'2026-12-19'}],false],[[r,{...r,id:2,center_id:2}],false],[[],false]]){
  context.state.workflowRows=rows;context.updateReviewContext();assert.equal(common,expected);assert.equal(ctxNode.hidden,!expected);
  if(expected)assert.equal(ctxNode.textContent,'Alpha · 2026-12-20 · Morning');
 }
 assert.match(css,/review-shared-context \.review-context-row\{display:none\}/);
 assert.match(css,/\.workflow-table td\[data-review-label\]::before\{display:none;content:none\}/);
});
test('recent entries are scoped to owner, centre, selected day and shift, and only acknowledged IDs turn green',()=>{
 const tbody={innerHTML:''},host={hidden:true,querySelector:()=>tbody};
 const context=vm.createContext({$:()=>host,ownerOfflineScope:()=> 'scope-A',value:()=> '1',state:{entryDay:'2026-12-20',entryShift:'morning'},clean,t});
 vm.runInContext(extract('const quickRecentEntries=[]','async function milkPage'),context);
 vm.runInContext(`const base={scope:'scope-A',center_id:1,date:'2026-12-20',shift:'morning',roll:'1',name:'Visible <Farmer>',litres:10,fat:4,snf:8.5,status:'local'};
 quickRecentEntries.push({...base,id:'a'},{...base,scope:'scope-B',id:'b',name:'Other tenant'},{...base,center_id:2,id:'c',name:'Other centre'},{...base,shift:'evening',id:'d',name:'Other shift'},{...base,date:'2026-12-19',id:'e',name:'Other day'});
 renderQuickRecent();`,context);
 assert.equal(host.hidden,false);assert.match(tbody.innerHTML,/Visible &lt;Farmer&gt;/);assert.match(tbody.innerHTML,/On device/);
 assert.doesNotMatch(tbody.innerHTML,/Other (tenant|centre|shift|day)/);
 context.markQuickRecent('scope-B','a','confirmed');assert.match(tbody.innerHTML,/On device/);
 context.markQuickRecent('scope-A','a','confirmed',{created:true,version:1,stage:'CHECK'});assert.match(tbody.innerHTML,/Server/);
 context.markQuickRecent('scope-A','a','confirmed',{created:false,version:2,stage:'SENT'});assert.doesNotMatch(tbody.innerHTML,/<td>10<\/td>/);
 context.state.entryShift='evening';context.renderQuickRecent();assert.match(tbody.innerHTML,/Other shift/);assert.doesNotMatch(tbody.innerHTML,/Visible/);
});
test('four and six digit PIN preserved; no redundant visible recovery block',()=>{
 assert.match(app,/pin-compact/);assert.match(app,/pattern="\[0-9\]\{4\}\|\[0-9\]\{6\}"/);
 assert.match(app,/details class="pin-recovery"/);assert.match(css,/interactive-widget|auth-shell:has\(\.pin-compact\)/);
});
test('compact settlement and bank views keep the full register and export schema',()=>{
 assert.match(app,/data-column-key="\$\{c\[0\]\}"/);
 assert.match(app,/setColumns\(!window\.matchMedia/);
 assert.match(app,/columns\.map\(label\)\.join\(/);
 assert.match(app,/bankPreviewTable\(shown,today\(\)\)/);
 const c=vm.createContext({clean});vm.runInContext(extract('const ICICI_PREVIEW_HEADERS=','async function bankPreviewDialog')+';globalThis.headers=ICICI_PREVIEW_HEADERS;',c);
 assert.equal(c.headers.length,19);
 const html=c.bankPreviewTable([{code:1,name:'Farmer',mode:'NEFT',debit_account_masked:'••••1111',beneficiary_account_masked:'••••2222',ifsc:'ICIC0000001',amount:400}],'2026-12-20');
 assert.equal((html.match(/<th>/g)||[]).length,19);assert.match(html,/20-12-2026/);assert.match(html,/••••2222/);
 assert.match(css,/bankExcelTable\[data-columns="main"\]/);
 assert.match(css,/settlement-expanded/);
});
