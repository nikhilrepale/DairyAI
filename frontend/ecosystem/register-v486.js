/* Shared owner/collector register enhancements. Existing single-entry workflows remain separate. */
(function(global){
'use strict';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const shift=s=>s==='morning'?'सकाळ':'संध्याकाळ';
const number=n=>n==null||n===''?'—':String(Number(n));
const money=n=>n==null||n===''?'—':'₹'+Number(n).toFixed(2);
const uid=()=>global.crypto?.randomUUID?.()||'r486-'+Date.now()+'-'+Math.random().toString(36).slice(2);
const qs=o=>new URLSearchParams(Object.entries(o).filter(([,v])=>v!==''&&v!=null));
const quality=(field,v)=>Number(v)>0&&((field==='fat'&&(Number(v)<2||Number(v)>10))||(field==='snf'&&(Number(v)<6||Number(v)>12)));
const warning=(kind,q,unit)=>kind==='feed'&&unit==='BAG'&&Number(q)>=100;
function undo(result,api,refresh,notify){
 if(!result?.undo_token)return;
 document.querySelector('.v486-undo')?.remove();
 const node=document.createElement('div');node.className='v486-undo';node.setAttribute('role','status');
 node.innerHTML='नोंद हटवली <button type="button">मागे घ्या</button>';
 document.body.append(node);const remove=()=>node.remove();const timer=setTimeout(remove,(result.undo_seconds||15)*1000);
 node.querySelector('button').onclick=async()=>{clearTimeout(timer);node.querySelector('button').disabled=true;try{await api('/api/v3/register/milk/undo/'+result.undo_token,'POST');await refresh();notify('नोंद परत मिळाली');}catch(e){notify(e.message,true);}finally{remove();}};
}
async function progress(host,options){
 if(!host)return;
 const generation=(host._v486seq||0)+1;host._v486seq=generation;
 const current=()=>host.isConnected&&host._v486seq===generation;
 const params={...options.params,limit:100};
 host.classList.add('v486-progress');host.textContent='नोंदी मोजत आहे…';
 try{
  const data=await options.api('/api/v3/register/progress?'+qs(params));if(!current())return;
  host.innerHTML='<div><span>आज केलेल्या नोंदी</span><b>'+data.today_count+'</b></div><button type="button"><span>बाकी नोंदी</span><b>'+data.remaining+' / '+data.expected+' ›</b></button><small>पूर्ण '+data.completed+' · दूध नाही '+data.no_milk+'</small>';
  host.querySelector('button').onclick=()=>missing(data,params,options);
 }catch(e){if(current())host.textContent='नोंद मोजणीसाठी इंटरनेट आवश्यक';}
}
function missing(first,params,options){
 document.querySelector('.v486-dialog')?.remove();const dialog=document.createElement('div');dialog.className='v486-dialog';dialog.innerHTML='<section role="dialog" aria-modal="true" aria-label="बाकी नोंदी"><header><strong>बाकी नोंदी</strong><button type="button" data-close>×</button></header><div class="v486-missing"></div></section>';document.body.append(dialog);
 const host=dialog.querySelector('.v486-missing');const close=()=>dialog.remove();dialog.querySelector('[data-close]').onclick=close;
 const paint=data=>{
   host.innerHTML='<p>'+data.remaining+' बाकी · '+data.no_milk+' दूध नाही</p>'+data.missing.map((r,i)=>'<div class="v486-missing-row"><span><b>'+esc(r.code)+' · '+esc(r.name)+'</b><small>'+esc(r.date)+' · '+shift(r.shift)+'</small></span><button type="button" data-jump="'+i+'">नोंद करा</button><button type="button" data-skip="'+i+'">दूध नाही</button></div>').join('')+
   (data.skipped_slots||[]).map((r,i)=>'<div class="v486-missing-row"><span><b>'+esc(r.name)+'</b><small>'+esc(r.date)+' · '+shift(r.shift)+' · दूध नाही</small></span><button type="button" data-unskip="'+i+'">मागे घ्या</button></div>').join('')+
   (data.next_offset!=null?'<button type="button" data-more>आणखी नोंदी ›</button>':'')+(params.offset?'<button type="button" data-first>पहिले पान</button>':'');
   host.onclick=async e=>{const b=e.target.closest('button');if(!b)return;
    try{
     if(b.dataset.jump!=null){close();await options.jump(data.missing[Number(b.dataset.jump)]);return;}
     b.disabled=true;
     if(b.dataset.skip!=null||b.dataset.unskip!=null){const marked=b.dataset.skip!=null,r=marked?data.missing[Number(b.dataset.skip)]:data.skipped_slots[Number(b.dataset.unskip)];await options.api('/api/v3/register/no-milk','POST',{farmer_id:r.farmer_id,date:r.date,shift:r.shift,marked});options.refresh?.();}
     if(b.hasAttribute('data-more'))params.offset=data.next_offset;if(b.hasAttribute('data-first'))params.offset=0;
     paint(await options.api('/api/v3/register/progress?'+qs(params)));
    }catch(ex){options.notify(ex.message,true);b.disabled=false;}
   };
 };paint(first);
}
// A row is one date and optional milk type. Both shifts remain visible. Adapters
// own durable persistence and permissions; the grid never writes to the server.
function grid(host,options){
 const fields=['litres','fat','snf'],rows=options.rows,selected=options.selected;
 const state=host._v486grid||(host._v486grid={index:0,col:0});const prev=selected||state;
 const cells=[];rows.forEach((r,i)=>['morning','evening'].forEach((sh,j)=>fields.forEach((f,k)=>{const item=r[sh];if(item?.editable)cells.push({i,col:j*3+k,item,field:f});})));
 let active=cells.find(c=>c.i===prev.index&&c.col===prev.col)||cells[0];
 const val=(item,f)=>item?.values?.[f]??'';
 host.innerHTML='<div class="v486-grid-controls">'+(options.header||'')+'</div><div class="v486-grid-scroll"><table class="v486-milk-grid"><thead><tr><th rowspan="2">दि.</th><th colspan="4">सकाळ</th><th colspan="4">संध्याकाळ</th></tr><tr>'+['लि.','FAT','SNF','दर','लि.','FAT','SNF','दर'].map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+
 rows.map((r,i)=>'<tr><th>'+esc(r.label)+'</th>'+['morning','evening'].map((sh,j)=>{const item=r[sh];return fields.map((f,k)=>'<td><button type="button" '+(!item?.editable?'disabled':'')+' class="'+((f==='litres'&&item?.warning)||quality(f,val(item,f))?'v486-amber':'')+'" data-cell486="'+i+':'+(j*3+k)+'">'+esc(number(val(item,f)))+'</button></td>').join('')+'<td class="v486-rate" data-rate486="'+i+':'+j+'">'+money(item?.rate)+'</td>';}).join('')+'</tr>').join('')+'</tbody></table></div><div class="v486-editor"><div class="v486-selected"></div><div class="v486-inputrow"><input id="v486GridValue" type="text" inputmode="none" autocomplete="off" data-marathi-phonetic="off" aria-label="निवडलेली नोंद"><span class="v486-preview" aria-live="polite"></span><button type="button" data-delete486 hidden aria-label="नोंद हटवा">हटवा</button></div><div class="v486-keypad">'+['1','2','3','←','4','5','6','↑','7','8','9','↓','.','0','⌫','→'].map(k=>'<button type="button" data-key486="'+k+'">'+k+'</button>').join('')+'</div><button type="button" class="v486-save">सर्व बदल जतन करा</button></div>';
 const input=host.querySelector('input'),label=host.querySelector('.v486-selected'),preview=host.querySelector('.v486-preview'),del=host.querySelector('[data-delete486]'),save=host.querySelector('.v486-save');
 let sequence=0,timer,fresh=true;
 const paintPrice=()=>{
   const c=active,s=++sequence;clearTimeout(timer);if(!c)return;preview.textContent=c.item.amount==null?'दर —':money(c.item.rate)+'/लि. · '+money(c.item.amount);
   if(!options.quote||!c.item.changed||!fields.every(f=>Number(val(c.item,f))>0))return;
   preview.textContent='दर मोजत आहे…';timer=setTimeout(async()=>{try{const q=await options.quote(c.item);if(s!==sequence||!host.isConnected)return;c.item.rate=q.rate??q.rate_per_litre;c.item.amount=q.amount;host.querySelector('[data-rate486="'+c.i+':'+Math.floor(c.col/3)+'"]').textContent=money(c.item.rate);preview.textContent=money(c.item.rate)+'/लि. · '+money(c.item.amount);}catch(e){if(s===sequence)preview.textContent=e.message;}},220);
 };
 function pick(c,scroll){if(!c)return;active=c;fresh=true;state.index=c.i;state.col=c.col;host.querySelectorAll('[data-cell486]').forEach(b=>b.classList.toggle('v486-active',b.dataset.cell486===c.i+':'+c.col));label.textContent=rows[c.i].label+' · '+shift(c.col<3?'morning':'evening')+' · '+({litres:'लिटर',fat:'FAT',snf:'SNF'}[c.field]);input.value=val(c.item,c.field);del.hidden=!c.item.deletable;input.disabled=false;paintPrice();if(scroll){input.focus({preventScroll:true});input.select();host.querySelector('[data-cell486="'+c.i+':'+c.col+'"]')?.scrollIntoView({block:'nearest',inline:'nearest'});}}
 function change(v){fresh=false;if(!active||!/^\d*(?:\.\d{0,3})?$/.test(v))return;const c=active;c.item.values[c.field]=v;c.item.changed=true;c.item.rate=null;c.item.amount=null;input.value=v;const b=host.querySelector('[data-cell486="'+c.i+':'+c.col+'"]');b.textContent=number(v);b.classList.toggle('v486-amber',quality(c.field,v)||!!options.warning?.(c.item,v,c.field));host.querySelector('[data-rate486="'+c.i+':'+Math.floor(c.col/3)+'"]').textContent='—';options.change(c.item,c.field,v);paintPrice();}
 function move(key){if(!active)return;let c;if(key==='←'||key==='→'){const d=key==='←'?-1:1,idx=cells.indexOf(active);c=cells[idx+d];}else{const dir=key==='↑'?-1:1;c=cells.filter(x=>x.col===active.col&&(x.i-active.i)*dir>0).sort((a,b)=>Math.abs(a.i-active.i)-Math.abs(b.i-active.i))[0];}pick(c,true);}
 host.onclick=async e=>{const b=e.target.closest('button');if(!b||b.disabled)return;if(b.dataset.cell486){const [i,col]=b.dataset.cell486.split(':').map(Number);pick(cells.find(c=>c.i===i&&c.col===col),true);}
  if(b.dataset.key486){const k=b.dataset.key486;if('←→↑↓'.includes(k))move(k);else change(k==='⌫'?input.value.slice(0,-1):(fresh&&/^[0-9]$/.test(k)?k:input.value+k));}
  if(b===del&&active){b.disabled=true;try{await options.remove(active.item);}catch(ex){options.notify(ex.message,true);b.disabled=false;}}
  if(b===save){const controls=[...host.querySelectorAll('button,input,select')].filter(x=>!x.disabled);controls.forEach(x=>x.disabled=true);try{await options.save();}catch(ex){options.notify(ex.message,true);}finally{controls.forEach(x=>x.disabled=false);}}
 };
 input.oninput=()=>change(input.value);host.onkeydown=e=>{if(!e.target.matches('#v486GridValue,[data-cell486]'))return;const key={ArrowLeft:'←',ArrowRight:'→',ArrowUp:'↑',ArrowDown:'↓',Enter:'→',Tab:e.shiftKey?'←':'→'}[e.key];if(key){e.preventDefault();move(key);}};
 if(active)pick(active);else{input.disabled=true;label.textContent='संपादनासाठी नोंद उपलब्ध नाही';}
}
// A compact multi-entry register; successful rows are removed, failed rows
// retain their idempotency keys and values for retry.
const batchStates=new Map();
function batch(host,opt){
 if(!host||host._v486batch)return;
 const scoped=opt.scope?opt.scope+'|'+opt.kind:null;const state=(scoped&&batchStates.get(scoped))||{rows:[],mode:'date',day:opt.day,buyer:'',farmer:'',busy:false};if(scoped)batchStates.set(scoped,state);host._v486batch=state;
 const milk=opt.kind==='sale',add=()=>state.rows.push({id:uid(),day:state.day,person:state.mode==='person'?state.person||'':'',shift:'morning',type:'cow',product:opt.products?.[0]?.id||'',quantity:'',fat:'',snf:'',price:null,warning:false,error:''});
 const people=()=>'<option value="">शेतकरी निवडा</option>'+opt.people.map(p=>'<option value="'+p.id+'">'+esc(p.code+' · '+p.name)+'</option>').join('');
 if(!state.rows.length)add();
 function paint(){
 host.innerHTML='<details class="v486-batch" '+(state.open?'open':'')+'><summary>अनेक नोंदी · Register</summary><div class="v486-batch-body"><div class="v486-batch-mode"><button type="button" data-mode="date" aria-pressed="'+(state.mode==='date')+'">दिनांकानुसार</button><button type="button" data-mode="person" aria-pressed="'+(state.mode==='person')+'">'+(milk?'खरेदीदारानुसार':'शेतकऱ्यानुसार')+'</button></div><label>'+ (state.mode==='date'?'दिनांक <input type="date" data-common="day" max="'+esc(opt.today)+'" value="'+esc(state.day)+'">':milk?'खरेदीदार <input data-common="person" autocomplete="off" value="'+esc(state.person||'')+'">':'शेतकरी <select data-common="person">'+people()+'</select>')+'</label><div class="v486-batch-rows">'+state.rows.map((r,i)=>'<article data-row486="'+i+'"><div class="v486-batch-line"><b>'+ (i+1)+'</b>'+ (state.mode==='person'?'<input type="date" data-f="day" max="'+esc(opt.today)+'" value="'+esc(r.day)+'">':milk?'<input data-f="person" autocomplete="off" placeholder="खरेदीदार" value="'+esc(r.person)+'">':'<select data-f="person">'+people()+'</select>')+'<button type="button" data-remove aria-label="नोंद हटवा">×</button></div><div class="v486-batch-line">'+(milk?'<select data-f="shift"><option value="morning">सकाळ</option><option value="evening">संध्याकाळ</option></select><select data-f="type"><option value="cow">गाय</option><option value="buffalo">म्हैस</option></select>':'<select data-f="product">'+opt.products.map(p=>'<option value="'+p.id+'">'+esc(p.name)+'</option>').join('')+'</select>')+'</div><div class="v486-batch-line"><label>'+(milk?'लिटर':'प्रमाण')+'<input data-f="quantity" inputmode="decimal" autocomplete="off" value="'+esc(r.quantity)+'"></label>'+(milk?'<label>FAT<input data-f="fat" inputmode="decimal" autocomplete="off" value="'+esc(r.fat)+'"></label><label>SNF<input data-f="snf" inputmode="decimal" autocomplete="off" value="'+esc(r.snf)+'"></label>':'')+'</div><small class="v486-row-price">'+esc(r.error||r.price||'दर —')+'</small><small class="v486-warning" '+(r.warning?'':'hidden')+'>⚠ असामान्य प्रमाण · तपासा</small></article>').join('')+'</div><div class="v486-batch-actions"><button data-add type="button">+ नोंद</button><button data-save type="button" class="v486-save">सर्व जतन करा</button></div></div></details>';
 const details=host.querySelector('details');details.ontoggle=()=>state.open=details.open;
 if(state.mode==='person'&&!milk)host.querySelector('[data-common=person]').value=state.person||'';
 host.querySelectorAll('[data-row486]').forEach(el=>{const r=state.rows[Number(el.dataset.row486)];for(const key of ['person','shift','type','product']){const select=el.querySelector('select[data-f='+key+']');if(select)select.value=r[key]??'';}});
 if(state.busy)host.querySelectorAll('button,input,select').forEach(x=>x.disabled=true);
 }
 const effective=r=>({...r,day:state.mode==='date'?state.day:r.day,person:state.mode==='person'?state.person:r.person});
 const timers=new Map();
 async function calculate(r,el){
  const x=effective(r),p=opt.products?.find(p=>String(p.id)===String(r.product));const ident=JSON.stringify(x);r.warning=warning(opt.kind,r.quantity,p?.unit);if(!milk&&p&&Number(r.quantity)>0)r.price=money(p.price*r.quantity)+' · '+money(p.price)+'/'+p.unit;
  if(!el.isConnected)return;const paintPrice=()=>{el.querySelector('.v486-row-price').textContent=r.error||r.price||'दर —';el.querySelector('.v486-warning').hidden=!r.warning;el.querySelector('[data-f=quantity]').classList.toggle('v486-amber',r.warning);};paintPrice();
  try{if(Number(r.quantity)>0&&x.person){const out=await opt.quote(x);if(ident!==JSON.stringify(effective(r))||!el.isConnected)return;r.warning=!!out.warning||r.warning;r.price=out.price||r.price;paintPrice();}}catch(e){/* Advisory lookup cannot prevent saving. */}
 }
 host.oninput=e=>{if(state.busy)return;const target=e.target,el=target.closest('[data-row486]');if(target.dataset.common){state[target.dataset.common]=target.value;host.querySelectorAll('[data-row486]').forEach(el=>calculate(state.rows[Number(el.dataset.row486)],el));}else if(el&&target.dataset.f){const r=state.rows[Number(el.dataset.row486)];r[target.dataset.f]=target.value;r.error='';r.price=null;clearTimeout(timers.get(r.id));timers.set(r.id,setTimeout(()=>calculate(r,el),220));}};
 host.onclick=async e=>{const b=e.target.closest('button');if(!b||state.busy)return;state.open=true;if(b.dataset.mode){if(state.mode!==b.dataset.mode){state.mode=b.dataset.mode;paint();}return;}if(b.hasAttribute('data-add')){add();paint();return;}if(b.hasAttribute('data-remove')){state.rows.splice(Number(b.closest('[data-row486]').dataset.row486),1);if(!state.rows.length)add();paint();return;}if(b.hasAttribute('data-save')){state.busy=true;paint();try{for(const r of [...state.rows]){try{const x=effective(r);if(!x.person||!x.day||x.day>opt.today||!(Number(x.quantity)>0)||(milk&&!(Number(x.fat)>0&&Number(x.snf)>0)))throw Error('पूर्ण नोंद तपासा');await opt.save(x);state.rows=state.rows.filter(a=>a!==r);}catch(ex){r.error=ex.message;}}if(!state.rows.length){add();opt.notify('नोंदी जतन झाल्या');}await opt.refresh?.();}finally{state.busy=false;paint();}}};
 paint();
}
function advise(input,query,api){
 if(!input)return;let timer,seq=0;const label=document.createElement('small');label.className='v486-warning';label.hidden=true;input.insertAdjacentElement('afterend',label);
 const update=()=>{const id=++seq,q=query();clearTimeout(timer);const show=b=>{input.classList.toggle('v486-amber',b);label.hidden=!b;label.textContent='⚠ असामान्य प्रमाण · तपासा';};show(warning(q.kind,q.quantity,q.unit));if(Number(q.quantity)>0)timer=setTimeout(async()=>{try{const r=await api('/api/v3/register/quantity-warning?'+qs(q));if(id===seq&&input.isConnected)show(r.warning||warning(q.kind,q.quantity,q.unit));}catch(e){}},250);};input.form?.addEventListener('input',update);input.form?.addEventListener('change',update);update();
}
global.DairyAIRegister486={esc,qs,uid,quality,warning,undo,progress,grid,batch,advise};
})(window);
