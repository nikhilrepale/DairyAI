/* DairyAI v514 shared entry navigation. No persistence or network calls here;
 * existing register handlers still own validation, saving and messaging. */
(function(root){
'use strict';
const doc=root.document;if(!doc)return;
const mobile=()=>root.matchMedia?.('(max-width: 720px), (pointer: coarse)').matches;
const bound=new WeakMap();let target=null,pad=null,frame=0;
const inputSelector='#quickRoll,#quickCenter,#quickDate,#quickLitres,#quickFat,#quickSnf,#milkSaleDay,#milkSaleType,#milkSaleShift,#milkSaleLitres,#milkSaleFat,#milkSaleSnf,#farmerSearch,#activeLitres,.entryEditor input[data-fat],.entryEditor input[data-snf],#csDay,#csType,#csShift,#csLitres,#csFat,#csSnf,#v500AdvanceRoll,#v500AdvanceCentre,#v500AdvanceAmount,#v500Installment,#v500AdvanceDay,[data-v513-field],[data-v513-chooser]';
const config=el=>{for(let p=el;p;p=p.parentElement){if(bound.has(p))return bound.get(p);}return null;};
const usable=el=>el&&el.isConnected&&el.type!=='hidden'&&!el.disabled&&(!el.hidden||el._v513Focus)&&!el.closest('[hidden]:not(select)')&&(!el.readOnly||el._v513Focus||el.dataset.v518Ime==='1');
const logical=el=>el?._v513Select||el;
function chooser(el){
 if(!el?.ownerDocument||el._v513Focus||!(el.tagName==='SELECT'||el.type==='date')||el.multiple)return;
 const b=doc.createElement('button');b.type='button';b.className='v514-choice';b.dataset.v513Chooser='';b._v513Select=el;
 b.setAttribute('aria-label',label(el));el.classList.add('v514-choice-native');el.tabIndex=-1;el.insertAdjacentElement('afterend',b);
 const sync=()=>{b.textContent=(el.tagName==='SELECT'?el.selectedOptions[0]?.textContent:el.value?.split('-').reverse().join('/'))||'—';b.disabled=el.disabled;};
 el._v513Focus=()=>{sync();b.focus({preventScroll:true});};el.addEventListener('change',()=>queueMicrotask(sync));b.addEventListener('focus',sync);b.addEventListener('click',()=>{if(mobile())open(b);});sync();
}
const fields=el=>{
 const c=config(el);if(c)return c.fields().filter(usable);
 const group=el?.closest('#quickMilkForm,#milkSaleForm,#v500AdvanceForm,#collectorSaleForm,.entryEditor,.v482-sale-form,.v487-feed-entry');
 if(group)return [...group.querySelectorAll(inputSelector)].filter(x=>usable(x)&&!x._v513Select);
 return [];
};
const eligible=el=>el?.matches?.(inputSelector)&&usable(el)&&!el.closest('.v504-grid-host');
const numericField=el=>el?.matches('input')&&(el.dataset.v518Ime==='1'||el.type==='number'||['numeric','decimal','tel'].includes(el.inputMode));
const customField=el=>!!(el?._v513Select||el?._v513Step||el?.tagName==='SELECT'||el?.type==='date'||numericField(el));
function restoreNative(el){
 if(el.dataset.v518Ime==='1'){el.readOnly=false;delete el.dataset.v518Ime;}
 if(el.dataset.v513InputMode){el.inputMode=el.dataset.v513InputMode;delete el.dataset.v513InputMode;}
}
// Read-only presentation prevents Android IME even when a WebView ignores
// inputmode=none; the canonical input still holds and submits the real value.
function validManaged(el){
 if(el.dataset.v518Ime!=='1')return true;
 const probe=el.cloneNode();probe.readOnly=false;probe.value=el.value;
 return probe.checkValidity();
}
function setup(el){
 if(!mobile()&&el.dataset.v518Ime==='1')restoreNative(el);
 if(!eligible(el))return;
 if(numericField(el)&&mobile()){
  if(!el.dataset.v513InputMode)el.dataset.v513InputMode=el.inputMode||'decimal';
  if(!el.readOnly){el.dataset.v518Ime='1';el.readOnly=true;}
  el.inputMode='none';el.autocomplete='off';
 }else if(!mobile())restoreNative(el);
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
 if(config(target)?.reveal){config(target).reveal(logical(target),b);return;}
 const list=fields(target),last=list.indexOf(logical(target))===list.length-1,submit=last?target.closest('form')?.querySelector('[type=submit]'):null;
 const saveRect=submit?.getClientRects().length?submit.getBoundingClientRect():null,bottom=saveRect&&saveRect.bottom>=r.bottom&&saveRect.bottom-r.top<=b.top-top-18?saveRect.bottom:r.bottom;
 if(bottom>b.top-8||r.top<top+4){
   const delta=bottom>b.top-8?bottom-b.top+10:r.top-top-8;
   let sc=target.parentElement;
   while(sc&&sc!==doc.body&&sc!==doc.documentElement){const cs=root.getComputedStyle(sc);if(sc.scrollHeight>sc.clientHeight+2&&/auto|scroll/.test(cs.overflowY)){sc.scrollTop+=delta;return;}sc=sc.parentElement;}
   root.scrollBy?.(0,delta);
 }
}
function schedule(){if(frame)root.cancelAnimationFrame(frame);frame=root.requestAnimationFrame(()=>{frame=0;reveal();});}
function update(){
 const field=logical(target),c=config(target),list=fields(target),last=list.indexOf(field)===list.length-1;
 pad.querySelector('strong').textContent=label(target);
 const sign=pad.querySelector('[data-v513-key="00"]');if(sign){sign.textContent=field?.dataset.v532Field==='difference'?'±':'00';sign.setAttribute?.('aria-label',sign.textContent);}
 const next=pad.querySelector('[data-v513-key=next]');next.textContent=last&&(c?.save||target?.closest('form'))?'जतन ↵':'पुढे ↵';
 schedule();
}
function close(blur=false){
 if(pad)pad.hidden=true;doc.querySelectorAll('.v518-active-register').forEach(n=>n.classList.remove('v518-active-register'));doc.documentElement.classList.remove('v513-keypad-open');doc.documentElement.style.removeProperty('--v513-keypad-space');
 if(blur)target?.blur();target=null;
}
function open(el){
 if(!mobile()||!eligible(el)||!customField(el)){close();return;}
 target=el;setup(el);doc.querySelectorAll('.v518-active-register').forEach(n=>n.classList.remove('v518-active-register'));el.closest('#quickMilkForm,#milkSaleForm,#collectorSaleForm,#feedQuickForm,#stockQuickForm,.entryEditor,.v509-quick-feed')?.classList.add('v518-active-register');ensurePad().hidden=false;doc.documentElement.classList.add('v513-keypad-open');update();
}
function navigate(delta,save=false){
 const el=logical(target),c=config(target),list=fields(target),i=list.indexOf(el);
 if(!el||el.disabled)return;
 if(delta>0)root.DairyAIMilkDecimal?.finalize?.(el);
 if(delta>0&&(!validManaged(el)||c?.validate&&!c.validate(el))){el.reportValidity?.();return;}
 if(i<0&&delta>0&&list.length){focus(list[0]);return;}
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
 if(!config(target)&&el?.matches('.entryEditor [data-cell]')){el.dispatchEvent(new KeyboardEvent('keydown',{key:delta<0?'ArrowUp':'ArrowDown',bubbles:true,cancelable:true}));return;}
 navigate(delta,delta>0);
}
function keyValue(el,key){
 if(!el?.matches('input')||(el.readOnly&&el.dataset.v518Ime!=='1')||el.disabled||el.type==='date')return;
 const old=el.value,k=root.DairyAIMilkDecimal?.kind?.(el),one=!!k||el.matches('[data-v513-one-decimal]'),numeric=el.type==='number';
 let start=el.selectionStart??old.length,end=el.selectionEnd??start,next;
 if(el.matches('[data-v538-farmer-number]')&&el.dataset.v538Replace==='1'&&/^[0-9.]+$/.test(key)){start=0;end=old.length;}
 const signed=el.dataset.v532Field==='difference';
 if(key==='00'&&signed){next=old.startsWith('-')?old.slice(1):'-'+old;}
 else if(key==='clear')next='';
 else if(key==='back')next=old.slice(0,start===end?Math.max(0,start-1):start)+old.slice(end);
 else if(key==='.'&&old.slice(0,start).concat(old.slice(end)).includes('.'))return;
 else if(one&&!el.matches('[data-v538-farmer-number]')&&/^\d+\.\d$/.test(old)&&start===end&&start===old.length&&/^\d$/.test(key))next=old.slice(0,-1)+key;
 else next=old.slice(0,start)+key+old.slice(end);
 if(!(signed?/^-?\d*(?:\.\d*)?$/:/^\d*(?:\.\d*)?$/).test(next))return;
 if(el.matches('[data-v538-farmer-number]')&&/\.\d{2,}/.test(next))return;
 // A number input cannot retain a trailing decimal. Use text numeric controls
 // for register decimals, preserving explicit validation in save handlers.
 if(numeric&&next.endsWith('.')){el.dataset.v513NumberType='number';el.type='text';}
 const caret=key==='clear'?0:key==='back'?(start===end?Math.max(0,start-1):start):start+key.length;
 el.value=next;try{el.setSelectionRange(config(el)?.preserveCaret?Math.min(caret,next.length):next.length,config(el)?.preserveCaret?Math.min(caret,next.length):next.length)}catch{}
 el.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:key==='back'||key==='clear'?'deleteContentBackward':'insertText',data:key}));
 // Normalizers can append the automatic quality decimal; put the caret
 // after the normalized value, not before the decimal.
 if(!config(el)?.preserveCaret)try{el.setSelectionRange(el.value.length,el.value.length)}catch{}
}
function press(key){
 if(key==='close'){close(true);return;}
 if(!target?.isConnected||!usable(target)){close();return;}
 const el=logical(target),c=config(target);
 if(c?.navigateKey&&['next','left','right','up','down'].includes(key)){c.navigateKey(el,key);if(target?.isConnected&&pad&&!pad.hidden)update();return;}
 if(key==='next'){
   if(config(target))navigate(1,true);
   else{const accepted=el.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));if(accepted){const list=fields(target),i=list.indexOf(el);if(i>=0&&list[i+1])focus(list[i+1]);else el.closest('form')?.requestSubmit();}}
 }else if(key==='left'||key==='right')navigate(key==='left'?-1:1,key==='right');
 else if(key==='up'||key==='down')step(el,key==='up'?-1:1);
 else keyValue(el,key);
 if(target?.isConnected&&pad&&!pad.hidden)update();
}
function bind(host,opt){
 if(!host)return;bound.set(host,opt);
 const controls=new Set([...opt.fields().filter(Boolean),...host.querySelectorAll('select:not([multiple]),input[type=date]')]);
 controls.forEach(el=>{el.dataset.v513Field='';if(!(opt.nativeSelects&&el.tagName==='SELECT'))chooser(el);setup(el);});
 // The product proxy is part of the bound form (select remains logical field).
}
doc.addEventListener('focusin',e=>{if(eligible(e.target))open(e.target);else if(!e.target.closest('.v513-entry-keypad'))close();},true);
doc.addEventListener('pointerdown',e=>{const el=e.target;if(eligible(el))setup(el);},true);
doc.addEventListener('focusout',()=>setTimeout(()=>{if(!eligible(doc.activeElement)&&!doc.activeElement?.closest('.v513-entry-keypad'))close();},0),true);
doc.addEventListener('keydown',e=>{
 if(e.defaultPrevented||e.isComposing||!eligible(e.target))return;
 const el=logical(e.target),c=config(e.target);target=e.target;
 if(el.dataset.v518Ime==='1'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&/^(\d|\.|Backspace|Delete)$/.test(e.key)){
   e.preventDefault();e.stopImmediatePropagation();keyValue(el,e.key==='Backspace'?'back':e.key==='Delete'?'clear':e.key);return;
 }
 if(c?.preserveCaret&&el.matches('input')&&!e.altKey&&['ArrowLeft','ArrowRight'].includes(e.key))return;
 if(c?.navigateKey&&e.altKey&&['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();e.stopImmediatePropagation();c.navigateKey(el,e.key.slice(5).toLowerCase());return;}
 if(c?.navigateKey&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&['Enter','ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();e.stopImmediatePropagation();c.navigateKey(el,e.key==='Enter'?(e.shiftKey?'previous':'next'):e.key.slice(5).toLowerCase());return;}
 if(c&&e.key==='Enter'){e.preventDefault();e.stopImmediatePropagation();target=e.target;navigate(1,true);}
 else if((c||el._v513Step)&&['ArrowDown','ArrowUp'].includes(e.key)&&(el.tagName==='SELECT'||el.type==='date'||el._v513Step)){e.preventDefault();e.stopImmediatePropagation();target=e.target;step(el,e.key==='ArrowUp'?-1:1);}
 else if(c&&['ArrowDown','ArrowUp'].includes(e.key)){e.preventDefault();e.stopImmediatePropagation();target=e.target;navigate(e.key==='ArrowUp'?-1:1,e.key==='ArrowDown');}
 else if(c&&['ArrowLeft','ArrowRight'].includes(e.key)&&(c.forceHorizontal||e.altKey||e.target._v513Select||el.selectionStart==null||(el.selectionStart===el.selectionEnd&&(e.key==='ArrowRight'?el.selectionEnd===el.value.length:el.selectionStart===0)))){e.preventDefault();e.stopImmediatePropagation();target=e.target;navigate(e.key==='ArrowLeft'?-1:1,e.key==='ArrowRight');}
},true);
const prepare=node=>{if(node.nodeType===1&&node.matches(inputSelector))setup(node);node.querySelectorAll?.(inputSelector).forEach(setup);};
prepare(doc);if(root.MutationObserver)new MutationObserver(records=>{for(const rec of records)for(const n of rec.addedNodes)prepare(n);if(target&&!target.isConnected)close();}).observe(doc.documentElement,{childList:true,subtree:true});
root.addEventListener('resize',()=>{prepare(doc);if(!mobile())close();else if(target)schedule();});root.visualViewport?.addEventListener('resize',schedule);
// Name search is explicitly native; numeric roll capture returns to the
// shared keypad without losing the existing name-search feature.
function setRollSearch(el,byName){
 if(!el)return;
 if(doc.activeElement===el)el.blur();
 close();
 restoreNative(el);el.inputMode=byName?'search':'numeric';if(!byName)setup(el);
}
// On mobile/installed PWAs, keep one same-document history entry. Back uses
// the very same guarded app route, including drafts and billing drill-down.
let backHandler=null,backEligible=null,backCanMove=null,backInstalled=false,backActivated=false;
function installBack(handler,eligible,canMove){
 backHandler=handler;backEligible=eligible;backCanMove=canMove;
 const active=()=>mobile()||root.matchMedia?.('(display-mode: standalone)').matches;
 const arm=(force=false)=>{
   if(!active()||!backEligible?.()||(!force&&root.history.state?.v519Back))return;
   try{root.history.pushState({...root.history.state,v519Back:true},'');}catch{}
 };
 if(!backInstalled){
   backInstalled=true;
   // Browsers may skip history entries created before the first user
   // activation. Add one from the actual first gesture as well.
   const activate=e=>{if(!e.isTrusted||backActivated||!active()||!backEligible?.())return;backActivated=true;arm(true);};
   root.addEventListener('click',activate,true);root.addEventListener('keydown',activate,true);
   // Respect the register's own navigation and native typing first.
   root.addEventListener('keydown',e=>{
     if(e.defaultPrevented||e.isComposing||e.ctrlKey||e.metaKey||e.altKey||!backEligible?.())return;
     const el=doc.activeElement,editing=el?.matches('input,textarea,select,[contenteditable="true"]');
     const dialog=doc.querySelector('dialog[open]');
     const visible=n=>!n.disabled&&!n.closest('[hidden],[inert]')&&n.getClientRects().length>0&&root.getComputedStyle(n).visibility!=='hidden';
     if(e.key==='Escape'||e.key==='Backspace'&&!editing){
       if(backCanMove?.(e.key)){e.preventDefault();close(true);backHandler?.(e.key);}
       return;
     }
     if(dialog)return;
     if(e.key.toLowerCase()==='f'&&(!editing||numericField(el))){
       const search=[...doc.querySelectorAll('input[type=search],input[id*=Search],input[id*=search],input[placeholder*="रोल / नाव"],#quickRoll,#v500AdvanceRoll')].find(visible);
       if(search){e.preventDefault();search.focus();search.select?.();}return;
     }
     if(editing||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;
     const area=el?.closest('main,#view,.collector-app,.farmer-app')||doc.querySelector('#view,main');
     if(!area)return;
     const buttons=[...area.querySelectorAll('button:not([tabindex="-1"]),[role=button][tabindex],a[href],summary')].filter(visible);
     if(!buttons.length)return;
     const i=buttons.indexOf(el);let next;
     if(i<0){next=buttons[0];}
     else{
       const r=el.getBoundingClientRect(),x=(r.left+r.right)/2,y=(r.top+r.bottom)/2,horizontal=e.key==='ArrowLeft'||e.key==='ArrowRight',sign=e.key==='ArrowRight'||e.key==='ArrowDown'?1:-1;
       next=buttons.filter(n=>n!==el).map(n=>{const b=n.getBoundingClientRect(),dx=(b.left+b.right)/2-x,dy=(b.top+b.bottom)/2-y;return{n,primary:(horizontal?dx:dy)*sign,secondary:Math.abs(horizontal?dy:dx)};}).filter(c=>c.primary>3).sort((a,b)=>a.secondary*2+a.primary-b.secondary*2-b.primary)[0]?.n;
       if(!next)next=buttons[(i+sign+buttons.length)%buttons.length];
     }
     if(next){e.preventDefault();next.focus();}
   });
   root.addEventListener('popstate',()=>{
     if(!active()||!backEligible?.())return;
     arm(true);close(true);if(backCanMove?.())backHandler?.();
   });
 }
 arm();
}
// Semantic page motion: no DOM clones, detached inputs, history changes or
// artificial delays. A route identity changes only for an actual navigation.
// Keeping animation separate from writing prevents register repaint flicker.
const navMotion=new WeakMap();
function enterRoute(host,key,direction,target=host){
 if(!host||!target||!key)return false;
 let rec=navMotion.get(host);
 if(!rec){navMotion.set(host,{key,trail:[],animation:null});return false;}
 if(rec.key===key)return false;
 const previous=rec.trail.lastIndexOf(key);
 const back=direction==='back'||(direction!=='forward'&&previous>=0);
 if(previous>=0)rec.trail.splice(previous);else rec.trail.push(rec.key);
 if(rec.trail.length>32)rec.trail.shift();
 rec.key=key;if(rec.animation){rec.target?.removeAttribute('data-dai-navigation-motion');try{rec.animation.cancel();}catch{}rec.animation=null;}
 if(root.matchMedia?.('(prefers-reduced-motion: reduce)').matches||typeof target.animate!=='function')return false;
 // WAAPI transforms are compositor-only. Never modify focus, scroll offsets,
 // pointer events, visibility, layout or the native/device back stack.
 const distance=mobile()?Math.min(76,(target.clientWidth||360)*.22):48;
 let animation;try{animation=target.animate([{transform:'translateX('+(back?-distance:distance)+'px)',opacity:1},{transform:'translateX(0)',opacity:1}],{duration:190,easing:'cubic-bezier(.2,.75,.25,1)',fill:'none'});}catch{return false;}
 rec.animation=animation;rec.target=target;target.setAttribute('data-dai-navigation-motion',back?'back':'forward');
 // A superseded animation must not clear the current transition marker.
 animation.onfinish=()=>{if(rec.animation===animation){rec.animation=null;target.removeAttribute('data-dai-navigation-motion');}};
 animation.oncancel=()=>{if(rec.animation===animation){rec.animation=null;target.removeAttribute('data-dai-navigation-motion');}};
 return true;
}
function resetRoute(host){const rec=host&&navMotion.get(host);rec?.target?.removeAttribute('data-dai-navigation-motion');try{rec?.animation?.cancel();}catch{}if(host)navMotion.delete(host);}
root.DairyAINavigationMotion=Object.freeze({enter:enterRoute,reset:resetRoute});
root.DairyAIEntryKeys=Object.freeze({bind,press,close,open,setRollSearch,installBack});
})(typeof window!=='undefined'?window:globalThis);
