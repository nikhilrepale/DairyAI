const {test}=require('node:test');
const assert=require('node:assert/strict');
const {JSDOM}=require('jsdom');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const shared=fs.readFileSync(path.join(__dirname,'../ecosystem/register-v486.js'),'utf8');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
function fixture(desktop=false) {
 const dom=new JSDOM('<form><select id="feed"></select><input id="quantity"></form>',{runScripts:'outside-only'});
 const w=dom.window,d=w.document;
 w.matchMedia=()=>({matches:desktop});
 w.HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','');};
 w.HTMLDialogElement.prototype.close=function(){this.removeAttribute('open');this.dispatchEvent(new w.Event('close'));};
 w.eval(shared);
 const products=Array.from({length:120},(_,i)=>({id:i+1,name:i===119?'Rare Marathi खाद्य':'Product '+(i+1),sales_count:i===1?99:i===2?50:i===3?25:0,price:'100',purchase_price:'70',unit:'BAG',available:'12'}));
 const select=d.querySelector('#feed'),qty=d.querySelector('#quantity');
 select.innerHTML=products.map(p=>'<option value="'+p.id+'">'+p.name+'</option>').join('');
 select.value='2';
 return {dom,w,d,products,select,qty,picker:w.DairyAIRegister486.productChoices};
}
test('mobile catalogue ranks three and permits every remaining product with a single local search',()=>{
 const f=fixture();let changes=0;f.select.addEventListener('change',()=>changes++);
 f.picker(f.select,f.products,(mr,en)=>en,{quantity:f.qty});
 assert.deepEqual([...f.d.querySelectorAll('.v500-product-chips [data-product]')].map(b=>b.dataset.product),['2','3','4']);
 f.d.querySelector('[data-more-products]').click();
 assert.equal(f.d.querySelector('dialog').open,true);
 assert.equal(f.d.querySelectorAll('.v509-catalog-results [data-product]').length,120);
 const search=f.d.querySelector('.v509-product-search');search.value='खाद्य';search.dispatchEvent(new f.w.Event('input',{bubbles:true}));
 const hit=f.d.querySelector('.v509-catalog-results button');assert.equal(hit.dataset.product,'120');assert.match(hit.textContent,/Rare Marathi खाद्य.*100 \/ BAG/);
 hit.click();assert.equal(f.select.value,'120');assert.equal(changes,1);assert.equal(f.d.querySelector('dialog').open,false);assert.equal(f.d.activeElement,f.qty);assert.match(f.d.querySelector('.v500-product-selected').textContent,/Rare Marathi/);
 f.dom.window.close();
});
test('laptop purchase catalogue opens inline, displays purchase rate, and supports keyboard selection',()=>{
 const f=fixture(true);f.picker(f.select,f.products,(mr,en)=>en,{desktopInline:true,purchase:true,quantity:f.qty});
 f.d.querySelector('[data-more-products]').click();
 const dialog=f.d.querySelector('dialog');assert.equal(dialog.classList.contains('v509-inline-catalog'),true);
 const search=f.d.querySelector('.v509-product-search');search.value='Rare';search.dispatchEvent(new f.w.Event('input',{bubbles:true}));
 assert.match(f.d.querySelector('.v509-catalog-results button').textContent,/70 \/ BAG/);
 search.dispatchEvent(new f.w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
 assert.equal(f.select.value,'120');assert.equal(dialog.open,false);assert.equal(f.d.activeElement,f.qty);
 f.dom.window.close();
});
test('feed landing has no nested tabs; history detail has one back to its overview',()=>{
 const ctx=vm.createContext({t:(mr,en)=>en,feedQuickUI:{historyOpen:true},btn:()=>'',dairyNavIcon:()=>'<svg></svg>'});
 const a=app.indexOf('function v517FeedSymbol('),b=app.indexOf('function v509PurchaseHistory()');
 vm.runInContext(app.slice(a,b),ctx);
 const html=ctx.v509FeedHome();
 assert.deepEqual([...html.matchAll(/data-value="([^"]+)"/g)].map(x=>x[1]),['saleHub','purchaseHub','feedTypes','dealers']);
 const detail=ctx.v509FeedHeader('history');assert.doesNotMatch(detail,/id="v500FeedHistoryBack"/);assert.doesNotMatch(detail,/data-value="saleDay"/);
 ctx.feedQuickUI.historyOpen=false;assert.doesNotMatch(ctx.v509FeedHeader('history'),/data-value="saleDay"/);
});
