/* Shared owner/collector register enhancements. Existing single-entry workflows remain separate. */
(function(global){
'use strict';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const shift=s=>s==='morning'?'सकाळ':'संध्याकाळ';
const number=n=>n==null||n===''?'—':String(Number(n));
const gridNumber=(n,field)=>n==null||n===''||!Number.isFinite(Number(n))?'—':Number(n).toFixed(1);
const money=n=>n==null||n===''?'—':'₹'+Number(n).toLocaleString('en-IN',{useGrouping:false,maximumFractionDigits:1});
const rateNumber=n=>n==null||n===''?'—':Number(n).toFixed(2);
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
// A complete, single-day server roster is the baseline, never a guessed
// farmer count. Pending and acknowledged mutations are read together from IDB.
const progressCache=new Map(), progressTTL=45000;
const slotKey=r=>[r.farmer_id,r.date||r.collection_date,r.shift].join('|');
const recordKey=r=>slotKey(r)+'|'+(r.milk_type||'');
function projectProgress(base,changes,params,at=0){
 const projection=base.projection;
 if(!projection)return base;
 let records=projection.records.map(r=>({...r}));
 const roster=projection.scheduled_slots;
 const supply=roster?projection.supply_records.map(r=>({...r})):null;
 const rosterIds=new Set((roster||[]).map(r=>Number(r.farmer_id)));
 const recentStart=new Date(params.start+'T12:00:00Z');recentStart.setUTCDate(recentStart.getUTCDate()-5);
 const from=recentStart.toISOString().slice(0,10);
 const recent=r=>rosterIds.has(Number(r.farmer_id))&&r.date>=from&&r.date<=params.start;
 const originalSlots=new Set(records.map(slotKey));
 const elsewhere=new Set(projection.filled_slots.map(slotKey).filter(k=>!originalSlots.has(k)));
 const inScope=r=>String(r.date||r.collection_date)===params.start&&(!params.shift||r.shift===params.shift)&&(!params.farmer_id||Number(r.farmer_id)===Number(params.farmer_id))&&(!params.center_id||Number(r.center_id)===Number(params.center_id));
 const apply=(body,record,request,ack)=>{
  if(!body||(!body.expected_farmer_id&&!body.farmer_id)||!body.collection_date||!body.milk_type)return;
  const r={...body,...record,source:'v3',farmer_id:record?.farmer_id||body.expected_farmer_id||body.farmer_id,date:record?.date||body.collection_date,shift:record?.shift||body.shift,milk_type:record?.milk_type||body.milk_type,center_id:record?.center_id??body.center_id,litres:record?.litres??record?.quantity_litres??body.quantity_litres,request_id:request,id:record?.id||body.collection_id};
  if(!Number.isFinite(Number(r.litres))||Number(r.litres)<=0)return;
  if(supply&&recent(r)&&(ack||!params.center_id||Number(r.center_id)===Number(params.center_id))){
   const i=supply.findIndex(x=>x.source==='v3'&&((r.id&&Number(x.id)===Number(r.id))||x.request_id===request||recordKey(x)===recordKey(r)));
   if(i>=0){if(ack&&r.id&&Number(supply[i].id)===Number(r.id)&&Number(r.version||0)>Number(supply[i].version||0))supply[i]=r;}
   else if((ack||body.operation!=='CORRECT')&&!supply.some(x=>x.source==='legacy'&&slotKey(x)===slotKey(r)&&(!x.milk_type||x.milk_type===r.milk_type)))supply.push(r);
  }
  if(!inScope(r))return;
  const idx=records.findIndex(x=>x.source==='v3'&&((r.id&&Number(x.id)===Number(r.id))||x.request_id===request||recordKey(x)===recordKey(r)));
  if(idx>=0){
   const existing=records[idx];
   if(ack&&r.id&&Number(existing.id)===Number(r.id)&&Number(r.version||0)>Number(existing.version||0))records[idx]=r;
   else if(!ack&&body.operation==='CORRECT'&&r.id&&Number(existing.id)===Number(r.id)&&Number(body.expected_version)===Number(existing.version))records[idx]={...existing,litres:r.litres};
   return;
  }
  // A legacy slot with no type still blocks a speculative duplicate.
  if(records.some(x=>x.source==='legacy'&&slotKey(x)===slotKey(r)&&(!x.milk_type||x.milk_type===r.milk_type)))return;
  if(body.operation==='CORRECT'&&!ack)return;
  records.push(r);
 };
 for(const a of [...(changes?.receipts||[])].sort((a,b)=>a.savedAt-b.savedAt)){
  if(a.savedAt<at||!a.record?.id||a.record.state==='CANCELLED'||a.record.cancelled)continue;
  apply(a.operation?.body||a.body,a.record,a.operation?.id||a.body?.client_request_id,true);
 }
 for(const q of changes?.queue||[]){
  if(q.status==='REVIEW'||q.error&&!q.retry_exhausted||q.cancelled)continue;
  apply(q.body||q,null,q.id||q.client_request_id,false);
 }
 // A successful delete must remove the row from a cached snapshot even
 // if connectivity drops before the next refresh. A higher version from
 // an undo/replacement is authoritative and bypasses the old tombstone.
 const deletes=(changes?.deletes||[]).filter(d=>d.savedAt>=at);
 records=records.filter(r=>r.source!=='v3'||!deletes.some(d=>Number(d.deleted_id)===Number(r.id)&&Number(r.version||0)<=Number(d.version)));
 const currentSupply=supply?.filter(r=>recent(r)&&Number(r.litres)>0&&(r.source!=='v3'||!deletes.some(d=>Number(d.deleted_id)===Number(r.id)&&Number(r.version||0)<=Number(d.version))));
 const eligible=new Set([...(projection.grace_farmer_ids||[]).map(Number),...(currentSupply||[]).map(r=>Number(r.farmer_id))]);
 const filled=new Set(roster?[...currentSupply.map(slotKey),...records.map(slotKey)]:[...elsewhere,...records.map(slotKey)]),skipped=new Set((projection.all_skipped_slots||projection.skipped_slots).map(slotKey));
 const expectedSlots=roster?roster.filter(r=>eligible.has(Number(r.farmer_id))||skipped.has(slotKey(r))):projection.expected_slots;
 const missing=[],skippedSlots=[];let completed=0;
 for(const r of expectedSlots){const k=slotKey(r);if(filled.has(k))completed++;else if(skipped.has(k))skippedSlots.push(r);else missing.push(r);}
 return {...base,expected:expectedSlots.length,entry_count:records.length,total_litres:Math.round(records.reduce((n,r)=>n+Number(r.litres||0),0)*1000)/1000,completed,remaining:missing.length,no_milk:skippedSlots.length,missing,skipped_slots:skippedSlots,next_offset:null};
}
function invalidateProgress(scope){
 for(const [key,entry] of progressCache)if(key.startsWith(scope+'|')){entry.invalid=true;entry.lastAttempt=0;}
}
function progressPage(data,params){
 const offset=Number(params.offset||0),limit=Number(params.limit||100);
 return {...data,missing:data.missing.slice(offset,offset+limit),skipped_slots:data.skipped_slots.slice(offset,offset+limit),next_offset:offset+limit<Math.max(data.missing.length,data.skipped_slots.length)?offset+limit:null};
}
async function localProgress(host,options,params,current){
 const local=options.local,key=local.scope+'|v525|'+qs({...params,offset:undefined,projection:true});
 let entry=progressCache.get(key);
 if(!entry){if(progressCache.size>=96)progressCache.delete(progressCache.keys().next().value);entry={};progressCache.set(key,entry);entry.loading=Promise.resolve(local.read(key)).then(v=>{if(v?.data?.projection)entry.saved=v;}).catch(()=>{});}
 await entry.loading;
 const paint=async()=>{
  if(!current())return;
  if(!entry.saved){paintProgress(host,{entry_count:'—',remaining:'—',total_litres:null,missing:[],skipped_slots:[]},params,options,false);return;}
  let changes;try{changes=await local.changes();}catch{changes=null;}
  if(!current())return;
  const data=projectProgress(entry.saved.data,changes,params,entry.saved.at);
  paintProgress(host,progressPage(data,params),params,{...options,localData:data},true);
 };
 await paint();
 if(!current())return;
 // No fetch is caused by each new local row. Coalesce cold/aged reads,
 // and refresh in the background when the register remains open.
 const refresh=async()=>{
  if(entry.inflight)return entry.inflight;
  const at=Date.now();entry.invalid=false;entry.lastAttempt=at;
  entry.inflight=Promise.resolve(options.api('/api/v3/register/progress?'+qs({...params,projection:true}))).then(data=>{
   if(!data?.projection)throw Error('Projection unavailable');
   entry.saved={at,data};return Promise.resolve(local.write(key,entry.saved)).catch(()=>{});
  }).catch(()=>{entry.invalid=true;}).finally(()=>{entry.inflight=null;});
  return entry.inflight;
 };
 if((entry.invalid||!entry.saved||Date.now()-entry.saved.at>=progressTTL)&&(!entry.lastAttempt||Date.now()-entry.lastAttempt>=5000||entry.inflight)){await refresh();await paint();}
 if(!current())return;
 clearTimeout(host._v524ProgressTimer);
 host._v524ProgressTimer=setTimeout(()=>{if(current())progress(host,options);},progressTTL);
}
function paintProgress(host,data,params,options,known=true){
 host.innerHTML='<div><span>नोंदी</span><b>'+(data.entry_count??data.today_count??'—')+'</b></div><button type="button" '+(known?'':'disabled')+'><span>बाकी</span><b>'+data.remaining+(known?' ›':'')+'</b></button><div><span>एकूण लि.</span><b>'+(data.total_litres==null?'—':Number(data.total_litres).toLocaleString('en-IN',{minimumFractionDigits:1,maximumFractionDigits:1}))+'</b></div>';
 host.classList.add('v523-progress-total');host.querySelector('button').onclick=()=>{if(known)missing(data,params,options);};
}
async function progress(host,options){
 if(!host)return;
 const generation=(host._v486seq||0)+1;host._v486seq=generation;
 const current=()=>host.isConnected&&host._v486seq===generation;
 const params={...options.params,limit:100};
 const scopeKey=qs(params);host.classList.add('v486-progress');
 if(options.local&&params.start===params.end){clearTimeout(host._v524ProgressTimer);return localProgress(host,options,params,current);}if(!host.children.length||host._v523ProgressScope!==scopeKey)host.textContent='नोंदी मोजत आहे…';
 try{
  const data=await options.api('/api/v3/register/progress?'+qs(params));if(!current())return;host._v523ProgressScope=scopeKey;
  host.innerHTML='<div><span>नोंदी</span><b>'+(data.entry_count??data.today_count)+'</b></div><button type="button"><span>बाकी</span><b>'+data.remaining+' ›</b></button><div><span>एकूण लि.</span><b>'+(data.total_litres==null?'—':Number(data.total_litres).toLocaleString('en-IN',{minimumFractionDigits:1,maximumFractionDigits:1}))+'</b></div>';host.classList.add('v523-progress-total');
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
     if(options.localData&&!b.hasAttribute('data-skip')&&!b.hasAttribute('data-unskip'))paint(progressPage(options.localData,params));
     else{if(options.local){invalidateProgress(options.local.scope);options.refresh?.();options.localData=null;}paint(await options.api('/api/v3/register/progress?'+qs(params)));}
    }catch(ex){options.notify(ex.message,true);b.disabled=false;}
   };
 };paint(first);
}
// A row is one date and optional milk type. Both shifts remain visible. Adapters
// own durable persistence and permissions; the grid never writes to the server.
// Quality values use a fixed decimal keypad; stored values are not reformatted on selection.
function qualityDigits(digits,scale=1){
 if(!/^\d{1,7}$/.test(digits))return '';
 if(scale===1&&digits.length===1)return digits+'.0';
 const d=digits.padStart(scale+1,'0');return String(Number(d.slice(0,-scale)))+'.'+d.slice(-scale);
}
// Only one farmer grid can own the on-screen keypad. Resize the spreadsheet,
// not the selected cell or the keypad, so the active row remains visible.
// The shared listeners never retain a removed register or create per-row
// listeners as the owner/collector loads more farmers.
let visibleGrid=null,visibleGridFrame=0;
function queueGridLayout(){
 if(!visibleGrid)return;
 if(!visibleGrid.host.isConnected||!visibleGrid.host.contains(visibleGrid.scroll)){visibleGrid=null;return;}
 if(visibleGridFrame)return;
 visibleGridFrame=global.requestAnimationFrame(()=>{visibleGridFrame=0;if(visibleGrid?.host.isConnected)visibleGrid.reveal();});
}
if(global.document&&global.requestAnimationFrame){
 global.addEventListener('resize',queueGridLayout);
 global.visualViewport?.addEventListener('resize',queueGridLayout);
 global.document.addEventListener('focusin',e=>{
  if(!visibleGrid||visibleGrid.host.contains(e.target)&&!e.target.matches('.v486-grid-controls input,.v486-grid-controls select'))return;
  visibleGrid.close();
  visibleGrid=null;
 });
}
function grid(host,options){
 const fields=['litres','fat','snf'],rows=options.rows,selected=options.selected;
 const state=host._v486grid||(host._v486grid={index:0,col:0});const prev=selected||state;
 const cells=[];rows.forEach((r,i)=>['morning','evening'].forEach((sh,j)=>fields.forEach((f,k)=>{const item=r[sh];if(item?.editable)cells.push({i,col:j*3+k,item,field:f});})));
 let active=cells.find(c=>c.i===prev.index&&c.col===prev.col)||cells[0];
 const val=(item,f)=>item?.values?.[f]??'';
 host.classList.add('v504-grid-host');host.classList.remove('v504-grid-editing');
 const keyButton=(k,label=k)=>'<button type="button" data-key486="'+k+'" aria-label="'+esc(label)+'">'+k+'</button>';
 host.innerHTML='<div class="v486-grid-controls">'+(options.header||'')+'</div><div class="v486-grid-scroll"><table class="v486-milk-grid v502-show-rates"><colgroup><col class="v504-milk-date">'+[0,1].map(()=>'<col><col><col><col class="v504-milk-rate">').join('')+'</colgroup><thead><tr><th rowspan="2">दि.</th><th colspan="4" data-shift486>सकाळ</th><th colspan="4" data-shift486>संध्याकाळ</th></tr><tr>'+['लि.','FAT','SNF','₹/लि.','लि.','FAT','SNF','₹/लि.'].map(x=>'<th '+(x==='₹/लि.'?'class="v486-rate"':'')+'>'+x+'</th>').join('')+'</tr></thead><tbody>'+
 rows.map((r,i)=>'<tr><th>'+esc(r.label)+'</th>'+['morning','evening'].map((sh,j)=>{const item=r[sh];return fields.map((f,k)=>'<td><button type="button" '+(!item?.editable?'disabled':'')+' class="'+((f==='litres'&&(item?.warning||Number(val(item,f))>200))||quality(f,val(item,f))?'v486-amber':'')+'" data-cell486="'+i+':'+(j*3+k)+'">'+esc(gridNumber(val(item,f),f))+'</button></td>').join('')+'<td class="v486-rate" data-rate486="'+i+':'+j+'">'+rateNumber(item?.rate)+'</td>';}).join('')+'</tr>').join('')+'</tbody></table></div><div class="v486-editor"><div class="v504-valuebar"><div class="v504-value"><div class="v486-selected"></div><input id="v486GridValue" type="text" inputmode="none" autocomplete="off" data-marathi-phonetic="off" aria-label="निवडलेली नोंद"></div><div class="v504-price"><small>दूध दर / लि.</small><strong class="v486-preview" aria-live="polite"></strong><small class="v504-amount"></small></div><button type="button" data-delete486 hidden aria-label="नोंद हटवा">हटवा</button></div><small class="v502-decimal-hint"></small><div class="v486-keypad v513-grid-keypad" hidden>'+[['1','1'],['2','2'],['3','3'],['↑','वर'],['⌫','अंक हटवा'],['4','4'],['5','5'],['6','6'],['←','डावीकडे'],['→','उजवीकडे'],['7','7'],['8','8'],['9','9'],['↓','खाली'],['clear','साफ करा'],['.','दशांश'],['0','0'],['00','00'],['next','पुढील']].map(([k,v])=>'<button type="button" data-key486="'+k+'" aria-label="'+esc(v)+'">'+(k==='clear'?'साफ':k==='next'?'पुढील ↵':k)+'</button>').join('')+'</div><button type="button" class="v486-save">'+esc(options.saveLabel||'जतन करा · पुढील रोल')+'</button></div>';
 const input=host.querySelector('#v486GridValue'),label=host.querySelector('.v486-selected'),preview=host.querySelector('.v486-preview'),del=host.querySelector('[data-delete486]'),save=host.querySelector('.v486-save');
 const scrollBox=host.querySelector('.v486-grid-scroll'),editor=host.querySelector('.v486-editor');
 const updateSaveCount=()=>{const count=rows.reduce((n,r)=>n+Number(!!r.morning?.changed)+Number(!!r.evening?.changed),0);save.textContent=(options.saveLabel||'जतन करा')+' ('+count+')';};updateSaveCount();
 function revealActive(){
  if(!active||!scrollBox.isConnected||!host.contains(scrollBox)||!host.getClientRects().length)return;
  const cell=host.querySelector('[data-cell486="'+active.i+':'+active.col+'"]');
  if(!cell)return;
  if(global.matchMedia('(max-width:720px)').matches){
   const viewport=global.visualViewport,top=viewport?.offsetTop||0;
   let bottom=top+(viewport?.height||global.innerHeight);
   // Account for an actual visible bottom bar only, not a hidden tab.
   for(const footer of document.querySelectorAll('.mobile-nav,.farmer-bottom-nav')){
    if(!footer.getClientRects().length)continue;
    const r=footer.getBoundingClientRect(),pos=global.getComputedStyle(footer).position;
    if((pos==='fixed'||pos==='sticky')&&r.top>top&&r.top<bottom&&r.bottom>=bottom-4)bottom=r.top;
   }
   const header=scrollBox.querySelector('thead').getBoundingClientRect().height;
   const minimum=Math.ceil(header+cell.getBoundingClientRect().height+4);
   let available=bottom-scrollBox.getBoundingClientRect().top-editor.getBoundingClientRect().height-14;
   if(available<minimum){
    // Move the whole grid region into view before shrinking it. The page
    // remains scrollable on exceptionally short viewports.
    scrollBox.scrollIntoView({block:'start',inline:'nearest',behavior:'instant'});
    available=bottom-scrollBox.getBoundingClientRect().top-editor.getBoundingClientRect().height-14;
   }
   scrollBox.style.setProperty('--v486-available-grid',Math.max(minimum,Math.floor(available))+'px');
   if(editor.getBoundingClientRect().bottom>bottom-4)editor.scrollIntoView({block:'end',inline:'nearest',behavior:'instant'});
  }else scrollBox.style.removeProperty('--v486-available-grid');
  const box=scrollBox.getBoundingClientRect(),r=cell.getBoundingClientRect();
  const edge=box.top+scrollBox.querySelector('thead').getBoundingClientRect().height+1;
  if(r.top<edge)scrollBox.scrollTop+=r.top-edge;
  else if(r.bottom>box.bottom-1)scrollBox.scrollTop+=r.bottom-box.bottom+1;
  if(r.left<box.left)scrollBox.scrollLeft+=r.left-box.left;
  else if(r.right>box.right)scrollBox.scrollLeft+=r.right-box.right;
 }
 let fresh=true,digits='',scale=1,manual=false,quoteTimer=0,quoting=false,keyOpen=false;
 const point=host.querySelector('[data-key486="."]'),keypad=host.querySelector('.v486-keypad'),keyToggle=host.querySelector('.v504-key-toggle'),amount=host.querySelector('.v504-amount'),jobs=new Map(),errors=new WeakMap();
 const connected=()=>host.isConnected&&host.contains(scrollBox);
 function setKeypad(open){keyOpen=!!open&&!!active;keypad.hidden=!keyOpen;host.classList.toggle('v504-grid-editing',keyOpen);if(keyOpen){visibleGrid={host,scroll:scrollBox,reveal:revealActive,close:()=>setKeypad(false)};queueGridLayout();}else{scrollBox.style.removeProperty('--v486-available-grid');if(visibleGrid?.scroll===scrollBox)visibleGrid=null;}}

 const isQuality=()=>active&&active.field!=='litres';
 const signature=item=>fields.map(f=>String(val(item,f))).join('|');
 function paintPrice(){if(!active)return;const item=active.item;preview.textContent=item.rate!=null?money(item.rate):errors.has(item)?'—':jobs.has(item)||item._quotePending?'मोजत आहे…':'—';amount.textContent=errors.get(item)|| (item.amount==null?'':money(item.amount));}
 function scheduleQuote(c){
  const item=c.item;errors.delete(item);if(!options.quote||!item.changed||!fields.every(f=>Number.isFinite(Number(val(item,f)))&&Number(val(item,f))>0)){jobs.delete(item);paintPrice();return;}
  const sig=signature(item);if(item._quoteSignature===sig&&item.rate!=null||item._quotePending===sig){paintPrice();return;}
  const local=options.localQuote?.({...item,values:{...item.values}});
  if(local){jobs.delete(item);item.rate=local.rate_per_litre;item.amount=local.amount;item._quoteSignature=sig;const target=host.querySelector('[data-rate486="'+c.i+':'+Math.floor(c.col/3)+'"]');if(target)target.textContent=rateNumber(item.rate);paintPrice();return;}
  if(options.localQuote&&global.navigator?.onLine===false){jobs.delete(item);errors.set(item,'दर पडताळणी बाकी');paintPrice();return;}
  jobs.set(item,{c,sig,due:Date.now()+220});paintPrice();schedulePump();
 }
 function schedulePump(){clearTimeout(quoteTimer);if(quoting||!jobs.size||!connected())return;const due=Math.min(...[...jobs.values()].map(j=>j.due));quoteTimer=setTimeout(pump,Math.max(0,due-Date.now()));}
 async function pump(){
  if(!connected()||quoting)return;const ready=[...jobs.entries()].filter(([,j])=>j.due<=Date.now());if(!ready.length){schedulePump();return;}
  const [item,job]=ready.find(([item])=>item===active?.item)||ready[0];jobs.delete(item);if(signature(item)!==job.sig){schedulePump();return;}
  quoting=true;item._quotePending=job.sig;paintPrice();
  try{const args={...item,values:{...item.values}};const q=options.localQuote?.(args)||await options.quote(args);if(connected()&&signature(item)===job.sig){item.rate=q.rate??q.rate_per_litre??null;item.amount=q.amount??q.total_amount??null;item._quoteSignature=job.sig;host.querySelector('[data-rate486="'+job.c.i+':'+Math.floor(job.c.col/3)+'"]').textContent=rateNumber(item.rate);}}
  catch(e){if(connected()&&signature(item)===job.sig)errors.set(item,e.message);}
  finally{delete item._quotePending;quoting=false;if(connected()){paintPrice();schedulePump();if(keyOpen)queueGridLayout();}}
 }
 function enter(k){
  if(!active)return;
  if(k==='clear'){digits='';scale=1;manual=false;change('');return;}
  if(k==='00'){enter('0');enter('0');return;}
  if(isQuality()&&k==='.'){digits='';scale=1;manual=false;change('');return;}
  if(!fresh&&/^\d+\.\d$/.test(input.value)&&/^\d$/.test(k)){const next=input.value.slice(0,-1)+k;digits=next.replace('.','');change(next);return;}
  if(isQuality()&&!manual){
   if(k==='⌫'){if(fresh){const [whole,frac='']=String(input.value).split('.');scale=Math.max(1,Math.min(3,frac.replace(/0+$/,'').length));digits=whole+frac.padEnd(scale,'0').slice(0,scale);}digits=digits.slice(0,-1);}
   else if(/^\d$/.test(k)){if(fresh)scale=1;digits=(fresh?'':digits)+k;}
   else return;
   const next=digits?qualityDigits(digits,scale):'';if(digits&&!next){digits=digits.slice(0,-1);return;}change(next);return;
  }
  change(k==='⌫'?input.value.slice(0,-1):(fresh&&/^\d$/.test(k)?k:input.value+k));
 }
 function pick(c,scroll){if(!c)return;active=c;fresh=true;state.index=c.i;state.col=c.col;host.querySelectorAll('[data-cell486]').forEach(b=>{b.classList.toggle('v486-active',b.dataset.cell486===c.i+':'+c.col);});host.querySelectorAll('tbody tr').forEach((r,i)=>r.classList.toggle('v504-active-row',i===c.i));label.textContent=rows[c.i].label+' · '+shift(c.col<3?'morning':'evening')+' · '+({litres:'लिटर',fat:'FAT',snf:'SNF'}[c.field]);input.value=val(c.item,c.field);digits='';manual=false;scale=1;point.disabled=isQuality();point.textContent='.';point.setAttribute('aria-label','Decimal point');input.setAttribute('aria-label',isQuality()?c.field.toUpperCase():'लिटर');host.querySelector('.v502-decimal-hint').textContent=isQuality()?(c.field==='fat'?'35 = 3.5':'85 = 8.5')+' · दशांश आपोआप':'';del.hidden=!c.item.deletable;input.disabled=false;paintPrice();if(c.item.changed&&c.item.rate==null&&!jobs.has(c.item)&&!errors.has(c.item))scheduleQuote(c);if(scroll){setKeypad(global.matchMedia('(max-width:720px), (pointer:coarse)').matches);input.focus({preventScroll:true});input.select();queueGridLayout();}}
 function change(v){if(!active||!/^\d*(?:\.\d{0,3})?$/.test(v)||v!==''&&v!=='.'&&!Number.isFinite(Number(v)))return;fresh=false;const c=active;c.item.values[c.field]=v;c.item.changed=true;c.item.rate=null;c.item.amount=null;input.value=v;const b=host.querySelector('[data-cell486="'+c.i+':'+c.col+'"]');b.textContent=gridNumber(v,c.field);b.classList.toggle('v486-amber',quality(c.field,v)||c.field==='litres'&&Number(v)>200||!!options.warning?.(c.item,v,c.field));host.querySelector('[data-rate486="'+c.i+':'+Math.floor(c.col/3)+'"]').textContent='—';options.change(c.item,c.field,v);updateSaveCount();scheduleQuote(c);if(keyOpen)queueGridLayout();}
 function move(key){if(!active)return;let c;if(key==='←'||key==='→'){const d=key==='←'?-1:1,idx=cells.indexOf(active);c=cells[idx+d];}else{const dir=key==='↑'?-1:1;c=cells.filter(x=>x.col===active.col&&(x.i-active.i)*dir>0).sort((a,b)=>Math.abs(a.i-active.i)-Math.abs(b.i-active.i))[0];}pick(c,true);}
 host.onclick=async e=>{const b=e.target.closest('button');if(!b||b.disabled)return;if(b.dataset.cell486){const [i,col]=b.dataset.cell486.split(':').map(Number);pick(cells.find(c=>c.i===i&&c.col===col),true);}
  if(b.dataset.key486){const k=b.dataset.key486;if(k==='next')move('→');else if('←→↑↓'.includes(k))move(k);else enter(k);input.focus({preventScroll:true});}
  if(b===del&&active){b.disabled=true;try{await options.remove(active.item);}catch(ex){options.notify(ex.message,true);b.disabled=false;}}
  if(b===save){const controls=[...host.querySelectorAll('button,input,select')].filter(x=>!x.disabled);controls.forEach(x=>x.disabled=true);try{await options.save();if(connected())setKeypad(false);}catch(ex){options.notify(ex.message,true);}finally{controls.forEach(x=>x.disabled=false);}}
 };
 input.onclick=()=>{if(active&&!keyOpen&&global.matchMedia('(max-width:720px), (pointer:coarse)').matches){setKeypad(true);input.select();}};
 input.oninput=()=>{const v=input.value;if(isQuality()&&/^\d+$/.test(v)){const next=qualityDigits(v,1);if(!next){input.value=val(active.item,active.field);return;}digits=v;scale=1;manual=false;change(next);}else{manual=true;change(v);}};host.onkeydown=e=>{if(!e.target.matches('#v486GridValue,[data-cell486]'))return;const key={ArrowLeft:'←',ArrowRight:'→',ArrowUp:'↑',ArrowDown:'↓',Enter:'→',Tab:e.shiftKey?'←':'→'}[e.key];if(key){e.preventDefault();move(key);return;}if(/^\d$/.test(e.key)||e.key==='Backspace'){e.preventDefault();enter(e.key==='Backspace'?'⌫':e.key);}else if(e.key==='.'&&isQuality()){e.preventDefault();} };
 if(active)pick(active);else{input.disabled=true;save.disabled=true;label.textContent='संपादनासाठी नोंद उपलब्ध नाही';}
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
// v487 shared feed register. Filters belong to the page, not the editor.
// A scope/date/farmer-specific draft survives switching tabs without accidentally
// reusing a date or farmer from a previous register.
const feedDrafts=new Map(), lastFeedProducts=new Map();
const icon=name=>'<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'+(name==='trash'?'<path d="M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6"/>':name==='check'?'<path d="m5 12 4 4L19 6"/>':'<path d="m22 2-7 20-4-9-9-4 20-7zM22 2 11 13"/>')+'</svg>';
function rollMatches(people, value, centre=''){
 const roll=String(value||'').trim().replace(/[०-९]/g,c=>String(c.charCodeAt(0)-0x966));
 if(!roll)return [];
 return people.filter(p=>String(p.code)===roll&&(!centre||String(p.center_id)===String(centre)));
}
function rankedProducts(products){
 return [...products].sort((a,b)=>Number(b.sales_count||0)-Number(a.sales_count||0)||String(a.name||a.product_name).localeCompare(String(b.name||b.product_name))||Number(a.id)-Number(b.id));
}
// The hidden native select remains the canonical submitted value. No search/network
// request is needed to choose an item. The ranking is frozen for this mounted form.
function productChoices(select,products,say=((mr)=>mr),options={}){
 if(!select||select._v500Choices)return;select._v500Choices=true;
 const name=p=>String(p.name||p.product_name||'');
 const unit=p=>say(({BAG:'गोणी',KG:'किलो',TON:'टन',LITRE:'लि.'})[p.unit]||p.unit,p.unit);
 const rate=p=>options.purchase?p.purchase_price:(p.selling_price??p.price);
 const available=p=>p.available_quantity??p.available??p.stock_quantity;
 const allowed=p=>p.active!==false&&(!options.filter||options.filter(p))&&(!options.keyboard||options.purchase||available(p)==null||Number(available(p))>0);
 let list=rankedProducts(products.filter(allowed)),top=list.slice(0,3);
 const host=document.createElement('div');host.className='v500-products v509-picker'+(options.keyboard?' v514-keyboard-product':'');select.insertAdjacentElement('afterend',host);select.hidden=true;select.tabIndex=-1;
 const card=(p,detail=false)=>'<button type="button" data-product="'+esc(p.id)+'" aria-pressed="false"><strong>'+esc(name(p))+'</strong>'+(detail?'<small>'+esc(rate(p)==null?'—':money(rate(p))+' / '+unit(p))+'</small>'+(available(p)!=null?'<small class="'+(p.low_stock||Number(available(p))<=0?'v509-low-stock':'')+'">'+say('साठा','Stock')+' '+esc(number(available(p))+' '+unit(p))+'</small>':''):'')+'</button>';
 host.innerHTML='<div class="v509-picker-heading"><span>'+say('पशुखाद्य','Feed')+'</span><button type="button" data-more-products aria-expanded="false" '+(list.length<=3&&!options.newProduct?'hidden':'')+'>▦ '+say('सर्व खाद्य','All products')+'</button></div><div class="v500-product-chips">'+top.map(p=>card(p)).join('')+'</div><small class="v500-product-selected" role="status"></small><dialog class="v509-catalog-dialog" aria-label="'+say('पशुखाद्य निवडा','Choose feed')+'"><div class="v509-catalog"><div class="v509-catalog-head"><strong>'+say('पशुखाद्य निवडा','Choose feed')+'</strong><button type="button" data-close-product aria-label="'+say('बंद करा','Close')+'">×</button></div><input type="search" class="v509-product-search" placeholder="'+say('नाव शोधा','Search by name')+'" aria-label="'+say('पशुखाद्य शोधा','Search feed')+'"><div class="v509-catalog-results"></div>'+(options.newProduct?'<button type="button" data-new-product class="v509-catalog-new">＋ '+say('नवीन खाद्य','New product')+'</button>':'')+'</div></dialog>';
 const dialog=host.querySelector('dialog'),field=dialog.querySelector('input'),more=host.querySelector('[data-more-products]'),results=dialog.querySelector('.v509-catalog-results');
 const desktop=()=>!!options.desktopInline&&global.matchMedia?.('(min-width:1000px) and (pointer:fine)').matches;
 const paint=()=>{const p=list.find(p=>String(p.id)===select.value);host.querySelectorAll('[data-product]').forEach(b=>{const active=b.dataset.product===select.value;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));});const summary=host.querySelector('.v500-product-selected');summary.hidden=!p;summary.textContent=p?(top.some(x=>String(x.id)===String(p.id))?say(options.purchase?'खरेदी दर':'विक्री दर',options.purchase?'Buy rate':'Sale rate'):('✓ '+name(p)))+' · '+(rate(p)==null?'—':money(rate(p))+' / '+unit(p)):'';};
 const filter=()=>{const q=field.value.trim().toLocaleLowerCase();const rest=list.slice(3).sort((a,b)=>name(a).localeCompare(name(b),'mr',{numeric:true})||Number(a.id)-Number(b.id));
 const matched=[...top,...rest].filter(p=>name(p).toLocaleLowerCase().includes(q));
 results.innerHTML=q?(matched.length?'<div class="v509-catalog-grid">'+matched.map(p=>card(p,true)).join('')+'</div>':'<p>'+say('खाद्य सापडले नाही','No products found')+'</p>'):(top.length?'<small>'+say('नेहमीचे खाद्य','Frequent products')+'</small><div class="v509-catalog-top">'+top.map(p=>card(p,true)).join('')+'</div>':'')+(rest.length?'<small>'+say('बाकी खाद्य','Remaining products')+'</small><div class="v509-catalog-grid">'+rest.map(p=>card(p,true)).join('')+'</div>':'');paint();};
 const close=()=>{if(dialog.open){if(dialog.classList.contains('v509-inline-catalog')){dialog.removeAttribute('open');dialog.classList.remove('v509-inline-catalog');}else dialog.close();}more.setAttribute('aria-expanded','false');};
 const open=()=>{if(select.disabled||dialog.open)return;field.value='';filter();more.setAttribute('aria-expanded','true');if(desktop()){dialog.classList.add('v509-inline-catalog');dialog.setAttribute('open','');field.focus();}else{document.activeElement?.blur();if(dialog.showModal)dialog.showModal();else dialog.setAttribute('open','');dialog.querySelector('[data-close-product]').focus({preventScroll:true});}};
 select._v509Open=open;
 dialog.addEventListener('close',()=>more.setAttribute('aria-expanded','false'));dialog.addEventListener('click',e=>{if(e.target===dialog&&!dialog.classList.contains('v509-inline-catalog'))close();});
 host.onclick=e=>{const b=e.target.closest('button');if(!b||select.disabled)return;e.preventDefault();e.stopPropagation();
 if(b===more){dialog.open?close():open();return;}if(b.hasAttribute('data-close-product')){close();more.focus();return;}if(b.hasAttribute('data-new-product')){close();options.newProduct?.();return;}
 if(b.dataset.product&&list.some(p=>String(p.id)===b.dataset.product)){select.value=b.dataset.product;close();select.dispatchEvent(new Event('change',{bubbles:true}));paint();const qty=options.quantity||select.closest('[data-v487-row]')?.querySelector('[data-field=quantity]');qty?.focus({preventScroll:true});}};
 field.oninput=filter;dialog.onkeydown=e=>{e.stopPropagation();if(e.key==='Escape'&&dialog.classList.contains('v509-inline-catalog')){e.preventDefault();close();more.focus();return;}
 const buttons=[...results.querySelectorAll('[data-product]')],i=buttons.indexOf(document.activeElement);if(e.key==='Enter'&&e.target===field){e.preventDefault();buttons[0]?.click();}else if(['ArrowDown','ArrowUp','ArrowLeft','ArrowRight'].includes(e.key)&&(i>=0||e.target===field&&e.key==='ArrowDown')){e.preventDefault();buttons[i<0?0:(i+(['ArrowDown','ArrowRight'].includes(e.key)?1:-1)+buttons.length)%buttons.length]?.focus();}};
 if(options.keyboard){
 const picker=document.createElement('button');picker.type='button';picker.dataset.v513Chooser='';picker.dataset.v513Label=say('पशुखाद्य','Feed');picker._v513Select=select;
 picker.setAttribute('aria-label',say('पशुखाद्य निवडा (वर / खाली)','Choose feed (up / down)'));
 host.insertBefore(picker,host.querySelector('.v500-product-chips'));
 const meta=document.createElement('small');meta.className='v523-product-meta';if(options.compactMeta){host.classList.add('v523-compact-product');picker.after(meta);}
 const show=()=>{const p=list.find(p=>String(p.id)===select.value),qty=p?available(p):null,pr=p?rate(p):null;const compactRate=pr==null?'—':'₹'+Number(pr).toLocaleString('en-IN',{maximumFractionDigits:1});
 picker.classList.add('v518-product-choice');
 picker.innerHTML='<span class="v518-product-name">'+esc(p?name(p):say('पशुखाद्य निवडा','Choose feed'))+' <small aria-hidden="true">↕</small></span><span class="v518-product-meta">'+(qty==null?'':('<span title="'+say('उपलब्ध साठा','Available stock')+'">'+esc(number(qty))+' '+esc(unit(p))+'</span>'))+(pr==null||options.stockOnly?'':('<b title="'+say('प्रति एकक दर','Rate per unit')+'">'+esc(compactRate)+'/'+esc(unit(p))+'</b>'))+'</span>';
 if(options.compactMeta){const detail=picker.querySelector('.v518-product-meta');meta.replaceChildren(...detail.childNodes);detail.remove();meta.hidden=!p;}
 picker.setAttribute('aria-label',say('पशुखाद्य निवडा (वर / खाली)','Choose feed (up / down)')+(p?' · '+name(p)+' · '+say('साठा','Stock')+' '+(qty??'—')+' · '+compactRate:''));};
 select._v523RefreshCandidates=(auto=true)=>{const prev=select.value;list=rankedProducts(products.filter(allowed));top=list.slice(0,3);select.replaceChildren(new Option(say('खाद्य निवडा','Choose feed'),''),...list.map(p=>new Option(name(p),String(p.id))));select.value=list.some(p=>String(p.id)===prev)?prev:(auto?String(list[0]?.id??''):'');paint();show();if(dialog.open)filter();};
 select._v518UpdateProducts=fresh=>{if(!Array.isArray(fresh))return;products=fresh;const prev=select.value,qty=options.quantity||select.closest('[data-v487-row]')?.querySelector('[data-field=quantity]');select._v523RefreshCandidates(!qty?.value);if(prev!==select.value)select.dispatchEvent(new Event('change',{bubbles:true}));};
 select._v513Focus=()=>{picker.focus({preventScroll:true});};
 select._v513Step=delta=>{if(select.disabled||!list.length)return;const idx=list.findIndex(p=>String(p.id)===select.value),p=list[idx<0?(delta<0?list.length-1:0):(idx+delta+list.length)%list.length];select.value=String(p.id);select.dispatchEvent(new Event('change',{bubbles:true}));show();};
 picker.addEventListener('click',e=>{e.stopPropagation();picker.focus();});select.addEventListener('change',show);select._v523RefreshCandidates(!(options.quantity||select.closest('[data-v487-row]')?.querySelector('[data-field=quantity]'))?.value);
 }
 select.addEventListener('change',paint);paint();
}

function feedRegister(host,opt){
 if(!host)return;
 const say=opt.t||((mr)=>mr),single=!!opt.single,byFarmer=opt.mode==='farmer',fixed=opt.fixedFarmer;
 const key=[opt.scope||'demo',single?'quick':'all',opt.mode,opt.start,opt.end,opt.farmer||fixed||''].join('|');
 if(host._v487key===key)return;host._v487key=key;
 let state=feedDrafts.get(key);if(!state){state={rows:[],busy:false};feedDrafts.set(key,state);}
 const fresh=()=>({id:uid(),day:opt.start,person:fixed||'',roll:fixed?opt.people.find(p=>Number(p.id)===Number(fixed))?.code||'':'',product:state.product||lastFeedProducts.get(opt.scope)||rankedProducts(opt.products.filter(p=>p.active!==false))[0]?.id||'',quantity:'',payment_mode:'RECEIVED',payment_amount:'',error:''});
 if(!state.rows.length)state.rows.push(fresh());
 const opts=(list,selected,placeholder,label)=>'<option value="">'+esc(placeholder)+'</option>'+list.map(p=>'<option value="'+esc(p.id)+'" '+(String(p.id)===String(selected)?'selected':'')+'>'+esc(label(p))+'</option>').join('');
 const item=r=>opt.products.find(p=>String(p.id)===String(r.product));
 const effective=r=>({...r,day:byFarmer?r.day:opt.start,person:fixed|| (byFarmer?opt.farmer:r.person)});
 const duplicate=r=>opt.duplicate?.(effective(r));
 const duplicateText=x=>say('खाद्य आधीच नोंदले आहे','Feed already recorded')+(x?' · '+esc(x.quantity)+' · '+money(Number(x.amount||0)):'');
 const price=r=>{const p=item(r);return p&&Number(r.quantity)>0?money(Number(p.price)*Number(r.quantity)):'';};
 const paint=()=>{
  if(!host.isConnected||host._v487key!==key)return;
  host.classList?.toggle('v509-quick-feed',single);
  host.innerHTML='<div class="v486-batch v487-feed-editor" '+(state.busy?'aria-busy="true"':'')+'><div class="v487-feed-drafts">'+state.rows.map((r,i)=>'<div class="v487-feed-entry" data-v487-row="'+i+'"><label class="v487-feed-person">'+(byFarmer?say('दिनांक','Date')+'<input data-field="day" type="date" min="'+esc(opt.start)+'" max="'+esc(opt.end)+'" value="'+esc(r.day)+'">':say('रोल','Roll')+'<input data-field="roll" '+(fixed?'readonly tabindex="-1"':'')+' inputmode="numeric" autocomplete="off" enterkeyhint="next" value="'+esc(r.roll||'')+'" placeholder="'+say('रोल नंबर','Roll number')+'"><small class="v487-roll-name">'+esc(opt.people.find(p=>String(p.id)===String(r.person))?.name||'')+'</small>')+'</label><label><span class="v509-native-label">'+say('पशुखाद्य','Feed')+'</span><select data-field="product">'+opts(opt.products,r.product,say('प्रकार निवडा','Select product'),p=>p.name+' · '+p.unit)+'</select></label><label>'+say('प्रमाण','Qty')+'<input data-field="quantity" inputmode="decimal" autocomplete="off" enterkeyhint="next" value="'+esc(r.quantity)+'" aria-label="'+say('प्रमाण','Quantity')+'"><small class="v536-collector-rate"></small></label><input type="hidden" data-field="payment_mode" value="'+esc(r.payment_mode||'RECEIVED')+'"><label class="v533-total-label">'+say('एकूण रक्कम','Total')+'<output data-v533-total>—</output></label><label class="v533-manual"><span data-v533-amount-label>दिलेली रक्कम ₹</span><input data-field="payment_amount" data-v533-amount inputmode="decimal" autocomplete="off" enterkeyhint="done" value="'+esc(r.payment_amount||'')+'"><small>रिकामे = ₹0 जमा</small></label><div class="v533-payment-result" data-v533-payment-result></div>'+(!single?'<button type="button" class="v487-icon v486-delete" data-remove aria-label="'+say('मसुदा हटवा','Remove draft')+'">'+icon('trash')+'</button>':'')+'<small class="v487-feed-price">'+esc(r.error||(duplicate(r)?duplicateText(duplicate(r)):price(r)))+'</small><small class="v486-warning" '+(warning('feed',r.quantity,item(r)?.unit)?'':'hidden')+'>⚠ '+say('असामान्य प्रमाण','Unusual quantity')+'</small></div>').join('')+'</div><div class="v487-feed-actions">'+(!single?'<button type="button" class="v487-secondary" data-add>＋ '+say('नोंद','Entry')+'</button>':'')+'<button type="button" data-save class="v486-save">'+(single?say('जतन व पुढे','Save & next')+' →':say('सर्व नोंदी जतन करा','Save all entries'))+'</button></div></div>';
  if(byFarmer&&!opt.dateRows){const dates=[];for(let d=new Date(opt.start+'T12:00:00Z');d.toISOString().slice(0,10)<=opt.end&&dates.length<35;d.setUTCDate(d.getUTCDate()+1))dates.push(d.toISOString().slice(0,10));host.querySelector?.('.v487-feed-editor')?.insertAdjacentHTML('afterbegin','<div class="v500-feed-dates">'+dates.map(day=>'<button type="button" data-feed-date="'+day+'" class="'+(state.rows.some(r=>r.day===day)?'active':'')+'">'+day.slice(8)+'/'+day.slice(5,7)+'</button>').join('')+'</div>');}
  host.querySelectorAll('[data-field=product]').forEach(el=>productChoices(el,opt.products,say,{desktopInline:single,keyboard:true,compactMeta:true,stockOnly:true}));
  const count=state.rows.filter(r=>Number(r.quantity)>0).length;const save=host.querySelector?.('[data-save]');if(!single&&save)save.textContent=say('जतन करा','Save entries')+' · '+count;
  host.querySelectorAll('[data-v487-row]').forEach(line=>{const r=state.rows[Number(line.dataset.v487Row)],p=item(r);line.querySelector('.v536-collector-rate').textContent=p?say('विक्री दर','Sale rate')+' '+money(p.price)+' / '+p.unit:'';paintPayment(line,p&&Number(r.quantity)>0?lineTotal(r.quantity,p.price):null,r.payment_mode||'BILL',r.payment_amount);});
  if(global.DairyAIEntryKeys)host.querySelectorAll('[data-v487-row]').forEach(line=>{global.DairyAIEntryKeys.bind(line,{fields:()=>[...(fixed?[]:[byFarmer?'day':'roll']),'product','quantity','payment_amount'].map(k=>line.querySelector('[data-field="'+k+'"]')),validate:el=>el.dataset.field==='roll'?!!state.rows[Number(line.dataset.v487Row)].person:el.dataset.field==='quantity'?Number(el.value)>0:el.dataset.field==='payment_amount'?el.getAttribute('aria-invalid')!=='true':!!el.value,save:()=>{if(single)host.querySelector('[data-save]').click();else{const next=line.nextElementSibling;if(next)next.querySelector('input,select')?.focus();else{host.querySelector('[data-add]').click();host.querySelector('[data-v487-row]:last-child input,[data-v487-row]:last-child select')?.focus();}}}});});
  if(state.busy)host.querySelectorAll('button,input,select').forEach(e=>e.disabled=true);
 };
 const timers=new Map();
 function change(el,remote=false){
  const r=state.rows[Number(el.closest('[data-v487-row]').dataset.v487Row)],field=el.dataset.field;
  if(!r||!field)return;r[field]=el.value;r.error='';if(field==='payment_mode'){r.payment_amount='';el.closest('[data-v487-row]').querySelector('[data-v533-amount]').value='';}if(field==='product'){state.product=el.value;lastFeedProducts.set(opt.scope,el.value);}
  if(field==='roll'){const matches=rollMatches(opt.people,el.value);r.person=matches.length===1?matches[0].id:'';const name=el.closest('[data-v487-row]').querySelector('.v487-roll-name');name.textContent=matches.length===1?matches[0].name:'';if(matches.length>1){name.innerHTML=matches.map(p=>'<button type="button" data-roll-person="'+esc(p.id)+'">'+esc(p.name+' · '+(p.center_name||p.center_id||''))+'</button>').join('');}}
  const line=el.closest('[data-v487-row]'),q=line.querySelector('[data-field=quantity]'),hint=line.querySelector('.v486-warning'),out=line.querySelector('.v487-feed-price'),local=warning('feed',r.quantity,item(r)?.unit);
  const show=v=>{q.classList.toggle('v486-amber',v);hint.hidden=!v;};show(local);const found=duplicate(r);out.textContent=found?duplicateText(found):price(r);out.classList.toggle('v519-duplicate',!!found);q.setAttribute('aria-invalid',String(!!found));line.querySelector('.v536-collector-rate').textContent=item(r)?say('विक्री दर','Sale rate')+' '+money(item(r).price)+' / '+item(r).unit:'';paintPayment(line,item(r)&&Number(r.quantity)>0?lineTotal(r.quantity,item(r).price):null,r.payment_mode||'BILL',r.payment_amount);
  if(!single){host.querySelector('[data-save]').textContent=say('जतन करा','Save entries')+' · '+state.rows.filter(r=>Number(r.quantity)>0).length;}
  if(remote&&['quantity','product','roll','day'].includes(field)&&opt.quote&&Number(r.quantity)>0&&effective(r).person){clearTimeout(timers.get(r.id));const snapshot=JSON.stringify(effective(r));timers.set(r.id,setTimeout(async()=>{try{const res=await opt.quote(effective(r));if(line.isConnected&&snapshot===JSON.stringify(effective(r)))show(local||!!res.warning);}catch{}},200));}
 }
 host._v525Discard=()=>{if(state.busy)return false;feedDrafts.delete(key);host._v487key=null;return true;};
 host._v519Check=()=>{if(!state.busy)host.querySelectorAll('[data-field=quantity]').forEach(el=>change(el));};
 host.oninput=e=>{if(!state.busy&&e.target.dataset.field)change(e.target);};
 host.onchange=e=>{if(!state.busy&&e.target.dataset.field)change(e.target,true);};
 host.onkeydown=e=>{if(e.key==='Enter'&&e.target.matches('[data-field=roll]')){e.preventDefault();const line=e.target.closest('[data-v487-row]'),r=state.rows[Number(line.dataset.v487Row)];if(r.person)line.querySelector('[data-field=product]')?._v513Focus?.();else opt.notify(say('रोल तपासा','Check roll'),true);return;}if(e.key==='Enter'&&e.target.matches('[data-field=quantity]')){e.preventDefault();e.target.closest('[data-v487-row]').querySelector('[data-v533-amount]')?.focus();return;}if(e.key==='Enter'&&e.target.matches('[data-field=payment_mode]')){e.preventDefault();e.target.closest('[data-v487-row]').querySelector('[data-v533-amount]')?.focus();return;}if(e.key==='Enter'&&e.target.matches('[data-field=payment_amount]')){e.preventDefault();if(single)host.querySelector('[data-save]').click();else{const next=e.target.closest('[data-v487-row]').nextElementSibling;if(next)next.querySelector('input,select')?.focus();else{host.querySelector('[data-add]').click();host.querySelector('[data-v487-row]:last-child input,[data-v487-row]:last-child select')?.focus();}}}};
 host.onclick=async e=>{
  const b=e.target.closest('button');if(!b||state.busy)return;
  if(b.dataset.feedDate){let r=state.rows.find(r=>r.day===b.dataset.feedDate&&!r.quantity)||state.rows.find(r=>!r.quantity);if(!r){r=fresh();state.rows.push(r);}r.day=b.dataset.feedDate;paint();host.querySelector('[data-v487-row="'+state.rows.indexOf(r)+'"] [data-field=quantity]')?.focus();return;}
  if(b.dataset.rollPerson){const line=b.closest('[data-v487-row]'),r=state.rows[Number(line.dataset.v487Row)];r.person=b.dataset.rollPerson;line.querySelector('.v487-roll-name').textContent=opt.people.find(p=>String(p.id)===r.person)?.name||'';line.querySelector('[data-field=product]')?._v513Focus?.();return;}
  if(b.hasAttribute('data-add')){state.rows.push(fresh());paint();return;}
  if(b.hasAttribute('data-remove')){state.rows.splice(Number(b.closest('[data-v487-row]').dataset.v487Row),1);if(!state.rows.length)state.rows.push(fresh());paint();return;}
  if(!b.hasAttribute('data-save'))return;
  state.busy=true;paint();let saved=0;
  try{
   for(const r of [...state.rows]){
    const x=effective(r);
    if(!r.quantity&&(byFarmer||!r.person)&&state.rows.length>1){state.rows=state.rows.filter(a=>a!==r);continue;}
    try{
     if(!x.person||!x.product||!/^\d+(?:\.\d{1,3})?$/.test(String(x.quantity))||Number(x.quantity)<=0||x.day<opt.start||x.day>opt.end)throw Error(say('पूर्ण नोंद तपासा','Check all entry fields'));
     const found=duplicate(r);if(found)throw Error(duplicateText(found));
     paymentAllocation(lineTotal(x.quantity,item(r).price),x.payment_mode||'BILL',x.payment_amount);await opt.save(x);state.product=x.product;lastFeedProducts.set(opt.scope,x.product);state.rows=state.rows.filter(a=>a!==r);saved++;
    }catch(ex){r.error=ex.message;}
   }
   if(saved){opt.notify(say('नोंदी जतन झाल्या','Entries saved'));if(host.isConnected&&host._v487key===key)await opt.refresh?.();}
  }catch(ex){opt.notify(ex.message,true);}finally{state.busy=false;if(!state.rows.length)state.rows.push(fresh());for(const [k,v] of feedDrafts)if(k!==key&&!v.busy&&v.rows.every(r=>!r.quantity))feedDrafts.delete(k);paint();if(single&&saved){if(fixed)host.querySelector('[data-field=product]')?._v513Focus?.();else host.querySelector('[data-field=roll]')?.focus();}}
 };
 host._v509AddDate=day=>{if(state.busy||!byFarmer||day<opt.start||day>opt.end)return;let r=state.rows.find(r=>!r.quantity);if(!r){r=fresh();state.rows.push(r);}r.day=day;paint();const product=host.querySelector('[data-v487-row="'+state.rows.indexOf(r)+'"] [data-field=product]');product?._v509Open?.();};
 paint();
}
/* A distinct picker and add form. No free-text buyer is silently submitted. */
function buyerPicker(field,opt){
 if(!field||field._v512BuyerPaint)return;
 const say=opt.say||((mr)=>mr),doc=field.ownerDocument,wrap=doc.createElement('div');
 wrap.className='v512-buyer-picker';field.before(wrap);field.readOnly=true;
 const button=(text,label)=>{const b=doc.createElement('button');b.type='button';b.textContent=text;b.setAttribute('aria-label',label);return b;};
 const prev=button('‹',say('मागील खरेदीदार','Previous buyer')),next=button('›',say('पुढील खरेदीदार','Next buyer')),add=button(say('+ नवीन','+ New'),say('नवीन खरेदीदार जोडा','Add new buyer'));
 wrap.append(prev,field,next);if(opt.add)wrap.append(add);else wrap.classList.add('select-only');field.setAttribute('aria-haspopup','dialog');
 const names=()=>[...new Set([...opt.names(),field.value].map(x=>String(x||'').trim()).filter(Boolean))];
 const disabled=()=>field.disabled||!!opt.busy?.()||!!opt.disabled?.();
 function paint(){const n=names();prev.disabled=next.disabled=disabled()||n.length<2;add.disabled=disabled()||!opt.add;}
 function select(name){if(!field.isConnected)return;field.value=name;field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));paint();}
 function step(delta){if(disabled())return;const n=names();if(!n.length)return;const i=n.indexOf(field.value);select(n[(i<0?0:i+delta+n.length)%n.length]);}
 prev.onclick=()=>step(-1);next.onclick=()=>step(1);
 if(['milkSaleBuyer','csBuyer'].includes(field.id)){
   field.dataset.v513Field='';field._v513Step=step;field._v513Focus=()=>field.focus({preventScroll:true});
 }

 function open(kind){
  if(disabled())return;const dialog=doc.createElement('dialog');dialog.className='v512-buyer-dialog';dialog.setAttribute('aria-label',say('खरेदीदार','Buyer'));
  const head=doc.createElement('div');head.className='v512-buyer-dialog-head';const title=doc.createElement('strong'),close=button('×',say('बंद करा','Close'));head.append(title,close);
  const body=doc.createElement('div');dialog.append(head,body);doc.body.append(dialog);
  let pending=false;const done=()=>{if(pending)return;dialog.close();dialog.remove();if(field.isConnected)field.focus({preventScroll:true});};
  close.onclick=done;dialog.oncancel=e=>{e.preventDefault();done();};dialog.addEventListener('click',e=>{if(e.target===dialog)done();});
  function display(mode){
   title.textContent=mode==='add'?say('नवीन खरेदीदार','New buyer'):say('खरेदीदार निवडा','Choose buyer');body.replaceChildren();
   const input=doc.createElement('input');input.type=mode==='add'?'text':'search';input.maxLength=160;input.autocomplete='off';input.placeholder=mode==='add'?say('खरेदीदाराचे नाव','Buyer name'):say('खरेदीदार शोधा','Search buyers');input.setAttribute('aria-label',input.placeholder);body.append(input);
   if(mode==='add'){
    const error=doc.createElement('p');error.className='v512-buyer-error';error.setAttribute('role','alert');const save=button(say('जतन व निवडा','Save & select'),say('जतन व निवडा','Save & select')),back=button(say('मागे','Back'),say('मागे','Back'));save.className='primary';body.append(error,back,save);back.onclick=()=>display('pick');
    const submit=async()=>{const name=input.value.trim();if(pending||!name||disabled())return;pending=true;save.disabled=back.disabled=close.disabled=input.disabled=true;try{const existing=names().find(x=>x.toLowerCase()===name.toLowerCase());const saved=existing||await opt.add(name);if(!saved)throw Error(say('नाव जतन झाले नाही','Buyer was not saved'));select(saved);pending=false;done();}catch(e){error.textContent=e.message||String(e);pending=false;save.disabled=back.disabled=close.disabled=input.disabled=false;}};save.onclick=submit;input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();void submit();}};
   }else{
    const list=doc.createElement('div');list.className='v512-buyer-list';body.append(list);
    const render=()=>{list.replaceChildren();for(const name of names().filter(x=>x.toLowerCase().includes(input.value.trim().toLowerCase()))){const item=button(name,name);if(name===field.value)item.className='selected';item.onclick=()=>{select(name);done();};list.append(item);}if(!list.children.length){const p=doc.createElement('small');p.textContent=say('खरेदीदार सापडला नाही','No matching buyer');list.append(p);}};
    input.oninput=render;render();if(opt.add){const b=button(say('+ नवीन खरेदीदार जोडा','+ Add new buyer'),say('नवीन खरेदीदार जोडा','Add new buyer'));body.append(b);b.onclick=()=>display('add');}
   }input.focus();
  }
  dialog.showModal();display(kind);
 }
 field.onclick=()=>open('pick');field.addEventListener('keydown',e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();e.stopImmediatePropagation();open('pick');}});
 add.onclick=()=>open('add');field._v512BuyerPaint=paint;paint();
}

// All calculations are in integer paise. Blank means full selected method;
// zero is an intentional amount. The server revalidates the quoted price.
function paymentAllocation(total,mode,raw){
 const cents=Math.round(Number(total)*100),text=String(raw??'').trim();
 if(!Number.isSafeInteger(cents)||cents<0||!['BILL','CASH','UPI','RECEIVED'].includes(mode))throw Error('रक्कम तपासा');
 if(text!==''&&!/^\d{1,10}(?:\.\d{0,2})?$/.test(text))throw Error('योग्य रक्कम भरा');
 const chosen=text===''?(mode==='RECEIVED'?0:cents):Math.round(Number(text)*100);
 if(!Number.isSafeInteger(chosen)||chosen<0||chosen>cents)throw Error('रक्कम एकूण विक्रीपेक्षा जास्त असू नये');
 const paid=mode==='BILL'?cents-chosen:chosen,bill=cents-paid;
 const fmt=n=>(n/100).toFixed(2);
 return {selected:fmt(chosen),received_amount:fmt(paid),bill_amount:fmt(bill),cash_amount:fmt(mode==='UPI'||mode==='RECEIVED'?0:paid),upi_amount:fmt(mode==='UPI'?paid:0)};
}
function receiptPayment(row){
 const total=Number(row.sale_total??row.total_amount??row.amount??row.line_total??0);
 const received=Number(row.received_amount??(row.payment_mode==='BILL'||!row.payment_mode?0:total));
 return {received_amount:received,bill_amount:Number(row.bill_amount??total-received),cash_amount:Number(row.cash_amount??(['UPI','RECEIVED'].includes(row.payment_mode)?0:received)),upi_amount:Number(row.upi_amount??(row.payment_mode==='UPI'?received:0))};
}
function paymentChooser(el){
 if(!el||el._v513Focus)return;
 const group=el.ownerDocument.createElement('div');group.className='v533-payment-modes';group.setAttribute('role','group');group.setAttribute('aria-label','पेमेंट');
 const buttons=[...el.options].map(o=>{const b=el.ownerDocument.createElement('button');b.type='button';b.textContent=o.value==='BILL'?'दूध बिलातून':o.value==='CASH'?'रोख':'UPI';b.dataset.v513Chooser='';b._v513Select=el;b.onclick=()=>{if(el.disabled||el.value===o.value)return;el.value=o.value;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));};group.append(b);return b;});
 el.classList.add('v514-choice-native');el.tabIndex=-1;el.after(group);
 const sync=()=>buttons.forEach((b,i)=>{const active=el.options[i].value===el.value;b.setAttribute('aria-pressed',String(active));b.disabled=el.disabled;b.tabIndex=active?0:-1;});
 el._v513Focus=()=>{sync();buttons[el.selectedIndex]?.focus({preventScroll:true});};
 // The keypad's up/down selector uses this same canonical value.
 el._v513Step=d=>{el.selectedIndex=(el.selectedIndex+d+el.options.length)%el.options.length;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));};
 el.addEventListener('change',sync);el.addEventListener('input',sync);sync();
}
function paintPayment(line,total,mode,raw){
 const f=line.querySelector('[data-v533-amount]'),out=line.querySelector('[data-v533-payment-result]'),label=line.querySelector('[data-v533-amount-label]'),totalEl=line.querySelector('[data-v533-total]');
 if(label)label.textContent=mode==='BILL'?'बिलातून कपात ₹':mode==='UPI'?'UPI रक्कम ₹':mode==='RECEIVED'?'दिलेली रक्कम ₹':'रोख रक्कम ₹';
 if(totalEl)totalEl.textContent=total==null?'—':money(total);
 if(f)f.placeholder=mode==='RECEIVED'?'0':total==null?'':String(Number(total));
 try{
  const a=total==null?null:paymentAllocation(total,mode,raw);
  if(f)f.setAttribute('aria-invalid','false');
  if(out)out.innerHTML=(mode==='RECEIVED'?'':'<span> '+(mode==='UPI'?'UPI जमा':'रोख जमा')+' <b>'+ (a?money(a.received_amount):'—')+'</b></span>')+'<span>दूध बिलातून कपात <b>'+(a?money(a.bill_amount):'—')+'</b></span>';
  return a;
 }catch(e){if(f)f.setAttribute('aria-invalid','true');if(out)out.textContent=e.message;return null;}
}
function lineTotal(q,rate){return (Number((BigInt(Math.round(Number(q)*1000))*BigInt(Math.round(Number(rate)*100))+500n)/1000n)/100).toFixed(2);}
global.DairyAIRegister486={lineTotal,paymentAllocation,receiptPayment,paymentChooser,paintPayment,buyerPicker,esc,qs,uid,quality,warning,undo,progress,projectProgress,invalidateProgress,grid,qualityDigits,batch,advise,feedRegister,icon,productChoices,rankedProducts,rollMatches};
})(window);
