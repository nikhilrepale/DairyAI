/* DairyAI v513 shared entry navigation. No persistence or network calls here;
 * existing register handlers still own validation, saving and messaging. */
(function(root){
'use strict';
const doc=root.document;if(!doc)return;
const mobile=()=>root.matchMedia?.('(max-width: 720px), (pointer: coarse)').matches;
const bound=new WeakMap();let target=null,pad=null,frame=0;
const inputSelector='#quickRoll,#quickCenter,#quickDate,#quickLitres,#quickFat,#quickSnf,#milkSaleDay,#milkSaleType,#milkSaleShift,#milkSaleLitres,#milkSaleFat,#milkSaleSnf,#farmerSearch,#activeLitres,.entryEditor input[data-fat],.entryEditor input[data-snf],#csDay,#csType,#csShift,#csLitres,#csFat,#csSnf,#v500AdvanceRoll,#v500AdvanceCentre,#v500AdvanceAmount,#v500Installment,#v500AdvanceDay,[data-v513-field],[data-v513-chooser]';
const config=el=>{for(let p=el;p;p=p.parentElement){if(bound.has(p))return bound.get(p);}return null;};
const usable=el=>el&&el.isConnected&&!el.disabled&&(!el.hidden||el._v513Focus)&&!el.closest('[hidden]:not(select)')&&(!el.readOnly||el._v513Focus);
const logical=el=>el?._v513Select||el;
const fields=el=>{
 const c=config(el);if(c)return c.fields().filter(usable);
 const group=el?.closest('#quickMilkForm,#milkSaleForm,#v500AdvanceForm,#collectorSaleForm,.entryEditor,.v482-sale-form,.v487-feed-entry');
 if(group)return [...group.querySelectorAll(inputSelector)].filter(x=>usable(x)&&!x._v513Select);
 return [];
};
const eligible=el=>el?.matches?.(inputSelector)&&usable(el)&&!el.closest('.v504-grid-host');
function setup(el){
 if(!eligible(el))return;
 if(el.matches('input')&&el.type!=='date'&&el.type!=='time'&&mobile()){
  if(!el.dataset.v513InputMode)el.dataset.v513InputMode=el.inputMode||'decimal';
  // Leave number constraints intact; numeric entry is assigned via the same
  // input/change events rather than a simulated system keyboard.
  el.inputMode='none';el.autocomplete='off';
 }else if(el.dataset.v513InputMode&&!mobile()){el.inputMode=el.dataset.v513InputMode;delete el.dataset.v513InputMode;}
}
function focus(el){
 if(!usable(el))return false;
 if(el._v513Focus)el._v513Focus();else el.focus({preventScroll:true});
 return true;
}
function label(el){
 const l=el?.labels?.[0]||el?.closest('label');return (el?.getAttribute('aria-label')||l?.querySelector('span')?.textContent||l?.childNodes[0]?.textContent||el?.dataset?.v513Label||'नोंद').trim();
}
function ensurePad(){
 if(pad)return pad;
 pad=doc.createElement('section');pad.className='v513-entry-keypad';pad.hidden=true;pad.setAttribute('aria-label','DairyAI entry keypad');
 pad.innerHTML='<div class="v513-key-head"><strong aria-live="polite"></strong><button type="button" data-v513-key="close" aria-label="कीपॅड बंद करा">⌄</button></div><div class="v513-key-grid">'+
 [['1','1'],['2','2'],['3','3'],['up','↑'],['back','⌫'],['4','4'],['5','5'],['6','6'],['left','←'],['right','→'],['7','7'],['8','8'],['9','9'],['down','↓'],['clear','साफ'],['.','.'],['0','0'],['00','00'],['next','पुढे ↵']].map(([k,v])=>'<button type="button" data-v513-key="'+k+'" aria-label="'+({up:'वर',down:'खाली',left:'मागील क्षेत्र',right:'पुढील क्षेत्र',back:'अंक काढा',clear:'साफ करा',next:'पुढे'}[k]||v)+'">'+v+'</button>').join('')+'</div>';
 doc.body.append(pad);pad.addEventListener('pointerdown',e=>e.preventDefault());pad.addEventListener('mousedown',e=>e.preventDefault());pad.onclick=e=>{const b=e.target.closest('[data-v513-key]');if(b)press(b.dataset.v513Key);};return pad;
}
function reveal(){
 if(!target?.isConnected||!pad||pad.hidden)return;
 const b=pad.getBoundingClientRect(),r=target.getBoundingClientRect(),top=Math.max(0,doc.querySelector('.topbar,.mobileHead')?.getBoundingClientRect().bottom||0);
 doc.documentElement.style.setProperty('--v513-keypad-space',Math.ceil(b.height+12)+'px');
 if(r.bottom>b.top-8||r.top<top+4){
   const delta=r.bottom>b.top-8?r.bottom-b.top+10:r.top-top-8;
   let sc=target.parentElement;
   while(sc&&sc!==doc.body&&sc!==doc.documentElement){const cs=root.getComputedStyle(sc);if(sc.scrollHeight>sc.clientHeight+2&&/auto|scroll/.test(cs.overflowY)){sc.scrollTop+=delta;return;}sc=sc.parentElement;}
   root.scrollBy?.(0,delta);
 }
}
function schedule(){if(frame)root.cancelAnimationFrame(frame);frame=root.requestAnimationFrame(()=>{frame=0;reveal();});}
function update(){
 const field=logical(target),c=config(target),list=fields(target),last=list.indexOf(field)===list.length-1;
 pad.querySelector('strong').textContent=label(target);
 const next=pad.querySelector('[data-v513-key=next]');next.textContent=last&&(c?.save||target?.closest('form'))?'जतन ↵':'पुढे ↵';
 schedule();
}
function close(blur=false){
 if(pad)pad.hidden=true;doc.documentElement.classList.remove('v513-keypad-open');doc.documentElement.style.removeProperty('--v513-keypad-space');
 if(blur)target?.blur();target=null;
}
function open(el){
 if(!mobile()||!eligible(el))return;
 target=el;setup(el);ensurePad().hidden=false;doc.documentElement.classList.add('v513-keypad-open');update();
}
function navigate(delta,save=false){
 const el=logical(target),c=config(target),list=fields(target),i=list.indexOf(el);
 if(!el||el.disabled)return;
 if(delta>0)root.DairyAIMilkDecimal?.finalize?.(el);
 if(delta>0&&c?.validate&&!c.validate(el)){el.reportValidity?.();return;}
 if(i>=0&&list[i+delta]){focus(list[i+delta]);return;}
 if(delta>0&&save&&c?.save){c.save();return;}
 if(delta>0&&save){
   // Delegate legacy handlers (milk/collector/grid) to their own Enter behavior.
   const accepted=el.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
   if(accepted&&el.closest('form'))el.closest('form').requestSubmit();
 }
}
function step(el,delta){
 if(el?._v513Step){el._v513Step(delta);return;}
 if(el?.tagName==='SELECT'){
   const opts=[...el.options].filter(x=>!x.disabled&&x.value!=='');if(!opts.length)return;
   const i=opts.findIndex(o=>o.value===el.value);
   el.value=opts[Math.max(0,Math.min(opts.length-1,i+delta))].value;el.dispatchEvent(new Event('change',{bubbles:true}));return;
 }
 if(el?.type==='date'){
   if(!el.value)return;const d=new Date(el.value+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+delta);
   const day=d.toISOString().slice(0,10);if((el.min&&day<el.min)||(el.max&&day>el.max))return;
   el.value=day;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));return;
 }
 // Numeric registers: up/down are previous/next fields, not accidental
 // arithmetic. Collector sheet retains row movement using its own handler.
 if(el?.matches('.entryEditor [data-cell]')){el.dispatchEvent(new KeyboardEvent('keydown',{key:delta<0?'ArrowUp':'ArrowDown',bubbles:true,cancelable:true}));return;}
 navigate(delta);
}
function keyValue(el,key){
 if(!el?.matches('input')||el.readOnly||el.disabled||el.type==='date')return;
 const old=el.value,k=root.DairyAIMilkDecimal?.kind?.(el),one=!!k||el.matches('[data-v513-one-decimal]'),numeric=el.type==='number';
 let start=el.selectionStart??old.length,end=el.selectionEnd??start,next;
 if(key==='clear')next='';
 else if(key==='back')next=old.slice(0,start===end?Math.max(0,start-1):start)+old.slice(end);
 else if(key==='.'&&old.includes('.'))return;
 else if(one&&/^\d+\.\d$/.test(old)&&start===end&&start===old.length&&/^\d$/.test(key))next=old.slice(0,-1)+key;
 else next=old.slice(0,start)+key+old.slice(end);
 if(!/^\d*(?:\.\d*)?$/.test(next))return;
 // A number input cannot retain a trailing decimal. Use text numeric controls
 // for register decimals, preserving explicit validation in save handlers.
 if(numeric&&next.endsWith('.')){el.dataset.v513NumberType='number';el.type='text';}
 el.value=next;try{el.setSelectionRange(next.length,next.length)}catch{}
 el.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:key==='back'||key==='clear'?'deleteContentBackward':'insertText',data:key}));
 // Normalizers can append the automatic quality decimal; put the caret
 // after the normalized value, not before the decimal.
 try{el.setSelectionRange(el.value.length,el.value.length)}catch{}
}
function press(key){
 if(key==='close'){close(true);return;}
 if(!target?.isConnected||!usable(target)){close();return;}
 const el=logical(target);
 if(key==='next'){
   if(config(target))navigate(1,true);
   else{const accepted=el.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));if(accepted){const list=fields(target),i=list.indexOf(el);if(i>=0&&list[i+1])focus(list[i+1]);else el.closest('form')?.requestSubmit();}}
 }else if(key==='left'||key==='right')navigate(key==='left'?-1:1,false);
 else if(key==='up'||key==='down')step(el,key==='up'?-1:1);
 else keyValue(el,key);
 if(target?.isConnected&&pad&&!pad.hidden)update();
}
function bind(host,opt){
 if(!host)return;bound.set(host,opt);
 opt.fields().filter(Boolean).forEach(el=>{el.dataset.v513Field='';setup(el);});
 // The product proxy is part of the bound form (select remains logical field).
}
doc.addEventListener('focusin',e=>{if(eligible(e.target))open(e.target);else if(!e.target.closest('.v513-entry-keypad'))close();},true);
doc.addEventListener('pointerdown',e=>{const el=e.target;if(eligible(el))setup(el);},true);
doc.addEventListener('focusout',()=>setTimeout(()=>{if(!eligible(doc.activeElement)&&!doc.activeElement?.closest('.v513-entry-keypad'))close();},0),true);
doc.addEventListener('keydown',e=>{
 if(e.defaultPrevented||e.isComposing||!eligible(e.target))return;
 const el=logical(e.target),c=config(e.target);
 if(c&&e.key==='Enter'){e.preventDefault();e.stopImmediatePropagation();target=e.target;navigate(1,true);}
 else if((c||el._v513Step)&&['ArrowDown','ArrowUp'].includes(e.key)&&(el.tagName==='SELECT'||el.type==='date'||el._v513Step)){e.preventDefault();e.stopImmediatePropagation();target=e.target;step(el,e.key==='ArrowUp'?-1:1);}
 else if(e.altKey&&['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();e.stopImmediatePropagation();target=e.target;navigate(e.key==='ArrowLeft'?-1:1);}
},true);
const prepare=node=>{if(node.nodeType===1&&node.matches(inputSelector))setup(node);node.querySelectorAll?.(inputSelector).forEach(setup);};
prepare(doc);if(root.MutationObserver)new MutationObserver(records=>{for(const rec of records)for(const n of rec.addedNodes)prepare(n);if(target&&!target.isConnected)close();}).observe(doc.documentElement,{childList:true,subtree:true});
root.addEventListener('resize',()=>{prepare(doc);if(!mobile())close();else if(target)schedule();});root.visualViewport?.addEventListener('resize',schedule);
root.DairyAIEntryKeys=Object.freeze({bind,press,close,open});
})(typeof window!=='undefined'?window:globalThis);
