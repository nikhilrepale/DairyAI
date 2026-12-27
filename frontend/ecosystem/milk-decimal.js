/* Decimal entry policy, shared by all milk entry registers. Never round an
 * already saved reading; reject additional decimals at the point of entry. */
(function(root){
 'use strict';
 const digits=s=>String(s??'').replace(/[०-९]/g,c=>String(c.charCodeAt(0)-0x966)).replace(',','.');
 const normalize=(raw,prior='',kind='litres',inputType='')=>{
   raw=digits(raw);prior=String(prior??'');
   const quality=kind!=='litres',max=kind==='fat'?15:kind==='snf'?20:Infinity;
   if(raw==='')return '';
   if(/^\d+\.\d$/.test(prior)&&raw.length===prior.length+1&&raw.startsWith(prior)&&/\d$/.test(raw)&&!inputType.startsWith('delete')&&!inputType.includes('Paste'))raw=prior.slice(0,-1)+raw.slice(-1);
   if(!/^\d+(?:\.\d?)?$/.test(raw)||Number(raw)>max)return prior;
   if(quality&&/^\d$/.test(raw)&&!inputType.startsWith('delete')&&!inputType.includes('Paste')&&!inputType.includes('Replacement'))return raw+'.';
   return raw;
 };
 const finish=(raw,kind='quality')=>/^\d+\.$/.test(raw)?raw+'0':/^\d+$/.test(raw)?raw+'.0':raw;
 const kind=input=>{
   if(!input?.matches?.('input:not([readonly]):not([disabled])')&&!input?.matches?.('input[data-v518-ime="1"]:not([disabled])'))return null;
   if(input.matches('#quickLitres,#milkSaleLitres,#csLitres,#activeLitres,#sentL,#mQuantity,#cmQuantity,[data-litre],[data-cell="litres"],[data-term-field="litres"],[data-term-input="litres"],#collectionForm input[name="quantity"]'))return 'litres';
   if(input.matches('#quickFat,#milkSaleFat,#csFat,#sentF,#mFat,#cmFat,[data-cell="fat"],[data-term-field="fat"],[data-term-input="fat"],[data-scan-edit="fat"],[data-field="fat"],[data-fat]:not([data-studio-rate])'))return 'fat';
   if(input.matches('#quickSnf,#milkSaleSnf,#csSnf,#sentS,#mSnf,#cmSnf,[data-cell="snf"],[data-term-field="snf"],[data-term-input="snf"],[data-scan-edit="snf"],[data-field="snf"],[data-snf]:not([data-studio-rate])'))return 'snf';
   return null;
 };
 const prior=new WeakMap();
 function setup(input){if(!kind(input))return;if(input.type==='number'){input.type='text';input.inputMode=input.dataset.v518Ime==='1'?'none':'decimal';}
   for(const [key,val] of Object.entries({autocomplete:'off',autocorrect:'off',spellcheck:'false',autocapitalize:'off','data-marathi-phonetic':'off','data-marathi-suggestions':'off'}))if(input.getAttribute(key)!==val)input.setAttribute(key,val);
   if(!prior.has(input))prior.set(input,input.value);
 }
 function finalize(input){if(!kind(input))return;const value=finish(input.value,kind(input));if(value!==input.value){input.value=value;prior.set(input,value);input.dispatchEvent(new Event('input',{bubbles:true}));}}
 if(root.document){
   // Set the browser history/keyboard attributes before first focus, including
   // dynamically generated owner and collector registers. No custom keyboard.
   const prepare=node=>{if(node.nodeType===1&&node.matches('input'))setup(node);node.querySelectorAll?.('input').forEach(setup);};
   prepare(document);
   if(root.MutationObserver)new root.MutationObserver(records=>{for(const r of records)for(const node of r.addedNodes)prepare(node);}).observe(document.documentElement,{childList:true,subtree:true});
   document.addEventListener('focusin',e=>{setup(e.target);if(kind(e.target))prior.set(e.target,e.target.value)},true);
   document.addEventListener('beforeinput',e=>setup(e.target),true);
   document.addEventListener('input',e=>{
     const k=kind(e.target);if(!k||e.isComposing)return;
     const input=e.target;if(!prior.has(input))prior.set(input,input.defaultValue||'');
     const result=normalize(input.value,prior.get(input),k,e.inputType||'');
     if(result!==input.value)input.value=result;
     prior.set(input,result);
   },true);
   document.addEventListener('focusout',e=>finalize(e.target),true);
   document.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key==='Tab')finalize(e.target)},true);
   document.addEventListener('submit',e=>e.target.querySelectorAll('input').forEach(finalize),true);
 }
 root.DairyAIMilkDecimal=Object.freeze({normalize,finish,finalize,kind,display:raw=>{if(raw==null||raw==='')return '—';const value=String(raw);const n=/^\d+\.\d+$/.test(value)?value.replace(/0+$/,'').replace(/\.$/,''):value;return finish(n);},valid:raw=>/^\d+(?:\.\d)?$/.test(String(raw))});
})(typeof window!=='undefined'?window:globalThis);

/* Shared native-keyboard safety net. This file is loaded on owner, collector,
 * farmer, onboarding and admin pages. Existing register-specific focus
 * handling runs first; only a field that is still outside the visible area
 * is moved. The custom milk keypad (inputmode=none) owns its own layout. */
(function(root){
 'use strict';
 const doc=root.document;
 if(!doc||!root.visualViewport||!root.requestAnimationFrame)return;
 const vv=root.visualViewport,html=doc.documentElement;
 let width=root.innerWidth,maximum=vv.height,frame=0;
 const editable=el=>el?.matches?.('textarea:not([readonly]):not([disabled]),input:not([readonly]):not([disabled]):not([inputmode="none"]):not([type=hidden],[type=checkbox],[type=radio],[type=file],[type=button],[type=submit],[type=reset],[type=date],[type=time],[type=range],[type=color]),[contenteditable="true"]');
 function update(){
  if(root.innerWidth!==width){width=root.innerWidth;maximum=vv.height;}
  maximum=Math.max(maximum,vv.height);
  const input=doc.activeElement,mobile=root.matchMedia('(max-width: 900px) and (pointer: coarse)').matches;
  const active=mobile&&Math.abs(vv.scale-1)<.03&&editable(input)&&maximum-vv.height>90;
  html.classList.toggle('dai-native-keyboard',!!active);
  if(!active){html.style.removeProperty('--dai-keyboard-visible');html.style.removeProperty('--dai-keyboard-occlusion');return;}
  html.style.setProperty('--dai-keyboard-visible',Math.floor(vv.height)+'px');
  html.style.setProperty('--dai-keyboard-occlusion',Math.max(0,Math.floor(html.clientHeight-vv.height-vv.offsetTop))+'px');
  const top=vv.offsetTop,bottom=top+vv.height;
  const rect=input.getBoundingClientRect();
  // Scroll the nearest suitable container, including dialog or nested
  // register, without triggering application input/change events.
  if(rect.top<top+8||rect.bottom>bottom-12)input.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
 }
 function schedule(){if(frame)return;frame=root.requestAnimationFrame(()=>{frame=0;update();});}
 root.addEventListener('resize',schedule);
 vv.addEventListener('resize',schedule);
 vv.addEventListener('scroll',schedule);
 doc.addEventListener('focusin',schedule);
 doc.addEventListener('focusout',schedule);
})(typeof window!=='undefined'?window:globalThis);
