/* DairyAI Marathi phonetic input with Azure suggestions and offline fallback.
 * The server keeps Azure credentials; only one Latin word is sent on demand.
 * Never converts numeric roll IDs, phones, banking fields or password inputs.
 */
(() => {
  'use strict';
  const dictionary = Object.freeze({
    shivaji:'शिवाजी', shivajiirao:'शिवाजीराव', shivajirao:'शिवाजीराव',
    tukaram:'तुकाराम', tukaraam:'तुकाराम', vitthal:'विठ्ठल', vithal:'विठ्ठल',
    pandurang:'पांडुरंग', panduranga:'पांडुरंग', bhimrao:'भीमराव',
    sunil:'सुनील', suneel:'सुनील', ajit:'अजित', ajeet:'अजित',
    sachin:'सचिन', sachinrao:'सचिनराव',
    nikhil:'निखिल', repale:'रेपाळे', ganesh:'गणेश', shankar:'शंकर', patil:'पाटील',
    sarika:'सारिका', sarikaa:'सारिका', savita:'सविता', kavita:'कविता',
    saarika:'सारिका', sareeka:'सारिका', sarikaa:'सारिका', sarikaaah:'सारिका',
    nimghare:'निमघरे', nimgare:'निमघरे',
    vaishali:'वैशाली', shraddha:'श्रद्धा', pooja:'पूजा', puja:'पूजा',
    shubhangi:'शुभांगी', sandhya:'संध्या', jyoti:'ज्योती',
    laxmi:'लक्ष्मी', lakshmi:'लक्ष्मी', deepali:'दीपाली', dipali:'दीपाली',
    kalpana:'कल्पना', archana:'अर्चना', priyanka:'प्रियांका',
    prajakta:'प्राजक्ता', anjali:'अंजली', rupali:'रूपाली', roopali:'रूपाली',
    shital:'शीतल', sheetal:'शीतल', ashlesha:'आश्लेषा',
    dnyaneshwar:'ज्ञानेश्वर', gyaneshwar:'ज्ञानेश्वर', rajendra:'राजेंद्र',
    pawar:'पवार', jadhav:'जाधव', deshmukh:'देशमुख', shinde:'शिंदे', kadam:'कदम',
    marathi:'मराठी', maharashtra:'महाराष्ट्र', gaon:'गाव', village:'गाव',
    pimpalgaon:'पिंपळगाव', ram:'राम', ramesh:'रमेश', suresh:'सुरेश',
    santosh:'संतोष', anand:'आनंद', sunita:'सुनीता', sonali:'सोनाली',
    mangala:'मंगला', mangal:'मंगल', mangesh:'मंगेश', manisha:'मनीषा',
    anita:'अनिता', anitha:'अनिता', seema:'सीमा', seemaa:'सीमा',
    sujata:'सुजाता', sujatha:'सुजाता', sangeeta:'संगीता', sangita:'संगीता',
    surekha:'सुरेखा', usha:'उषा', asha:'आशा', rekha:'रेखा',
    komal:'कोमल', meena:'मीना', mina:'मीना', vaidehi:'वैदेही',
    poonam:'पूनम', punam:'पूनम', kavya:'काव्या', tejaswini:'तेजस्विनी',
    swati:'स्वाती', swatee:'स्वाती', sneha:'स्नेहा', priti:'प्रीती', preeti:'प्रीती',
    bhagyashree:'भाग्यश्री', bhagyashri:'भाग्यश्री', aishwarya:'ऐश्वर्या',
    nita:'नीता', neeta:'नीता', neha:'नेहा', dipa:'दीपा', deepa:'दीपा',
    amol:'अमोल', akshay:'अक्षय', akshaya:'अक्षया', akash:'आकाश', aakash:'आकाश',
    prasad:'प्रसाद', prashant:'प्रशांत', prashanth:'प्रशांत', pratik:'प्रतीक',
    swapnil:'स्वप्नील', swpnil:'स्वप्नील', swapnali:'स्वप्नाली',
    rahul:'राहुल', rohit:'रोहित', harshad:'हर्षद', satish:'सतीश',
    shubham:'शुभम', abhishek:'अभिषेक', sanket:'संकेत', vaibhav:'वैभव',
    vishal:'विशाल', vikas:'विकास', vivek:'विवेक', vinay:'विनय',
    vilas:'विलास', vilash:'विलास', yogesh:'योगेश', yogita:'योगिता',
    ravindra:'रवींद्र', ravindr:'रवींद्र', mahadev:'महादेव', nana:'नाना',
    gaikwad:'गायकवाड', gaekwad:'गायकवाड', chavan:'चव्हाण', chavhan:'चव्हाण',
    bhosale:'भोसले', bhonsle:'भोसले', bhosle:'भोसले', more:'मोरे',
    raut:'राऊत', salunkhe:'साळुंखे', kamble:'कांबळे', wagh:'वाघ',
    jagtap:'जगताप', jagdale:'जगदाळे', thorat:'थोरात', kharade:'खराडे',
    mohite:'मोहिते', shirsat:'शिरसाट', ghadge:'घाडगे', ghadage:'घाडगे',
    dhumal:'धुमाळ', dhas:'ढस', bhalerao:'भालेराव', dhondge:'धोंडगे',
    sachin:'सचिन', kiran:'किरण', mahesh:'महेश', nashik:'नाशिक',
    doodh:'दूध', dudh:'दूध', milk:'मिल्क', dhanyawad:'धन्यवाद',
    namaskar:'नमस्कार', shubhechha:'शुभेच्छा', diwali:'दिवाळी'
  });
  const consonants = Object.freeze({
    ksh:'क्ष', chh:'छ', shr:'श्र', kh:'ख', gh:'घ', ch:'च', jh:'झ',
    th:'थ', dh:'ध', ph:'फ', bh:'भ', sh:'श', ss:'ष', ng:'ङ', ny:'ञ',
    tr:'त्र', gy:'ज्ञ', k:'क', g:'ग', c:'च', j:'ज', t:'त', d:'द',
    n:'न', p:'प', b:'ब', m:'म', y:'य', r:'र', l:'ल', v:'व', w:'व',
    s:'स', h:'ह', f:'फ', z:'झ', q:'क', x:'क्स'
  });
  const vowels = Object.freeze({
    aa:['आ','ा'], ii:['ई','ी'], ee:['ई','ी'], uu:['ऊ','ू'], oo:['ऊ','ू'],
    ai:['ऐ','ै'], au:['औ','ौ'], ri:['ऋ','ृ'], a:['अ',''],
    i:['इ','ि'], u:['उ','ु'], e:['ए','े'], o:['ओ','ो']
  });
  const consonantKeys = Object.keys(consonants).sort((a,b) => b.length-a.length);
  const vowelKeys = Object.keys(vowels).sort((a,b) => b.length-a.length);
  function pick(word, index, keys) {
    return keys.find(key => word.startsWith(key, index));
  }
  // Only explicitly corrected spellings are retained locally. Online typing
  // sends at most a single Latin word, never a full farmer/bank record.
  const customKey='dairyai_marathi_custom_words_v1';
  let custom=Object.create(null);
  try {
    const raw=JSON.parse(localStorage.getItem(customKey)||'{}');
    if(raw && typeof raw==='object' && !Array.isArray(raw))
      for(const [key,value] of Object.entries(raw))
        if(/^[a-z]{2,40}$/.test(key) && typeof value==='string' && /^[\u0900-\u097f\s]{1,60}$/.test(value))custom[key]=value;
  } catch(_){ /* Local storage can be blocked; typing still works. */ }
  function learn(latin,marathi){
    const key=String(latin||'').toLowerCase().trim(),word=String(marathi||'').trim();
    if(!/^[a-z]{2,40}$/.test(key)|| !/^[\u0900-\u097f\s]{1,60}$/.test(word))return false;
    custom[key]=word;
    try{localStorage.setItem(customKey,JSON.stringify(custom));}catch(_){}
    return true;
  }
  function wordToMarathi(input) {
    if (!/^[a-z]+$/i.test(input)) return input;
    const original = input.toLowerCase();
    if (custom[original]) return custom[original];
    if (dictionary[original]) return dictionary[original];
    // Natural transliteration is ambiguous. This local fallback is a convenience,
    // not a linguistic validator; the farmer/owner must be able to edit the text.
    let result='', i=0;
    while (i < original.length) {
      const vowel = pick(original, i, vowelKeys);
      if (vowel) {
        result += vowels[vowel][0]; i += vowel.length; continue;
      }
      const consonant = pick(original, i, consonantKeys);
      if (!consonant) { result += original[i++]; continue; }
      i += consonant.length;
      const nextVowel = pick(original, i, vowelKeys);
      if (nextVowel) {
        result += consonants[consonant] + vowels[nextVowel][1];
        i += nextVowel.length;
      } else if (i < original.length) {
        // Anusvara for a nasal before a stop is more natural than forced conjuncts.
        if (consonant === 'n' && /^(k|g|ch|j|t|d|p|b)/.test(original.slice(i))) {
          result += 'ं';
        } else if (/^(r|l|y|v|w|h)/.test(original.slice(i))) {
          result += consonants[consonant] + '्';
        } else {
          result += consonants[consonant];
        }
      } else {
        result += consonants[consonant];
      }
    }
    return result;
  }
  function transliterate(text) {
    return String(text || '').replace(/[A-Za-z]+/g, wordToMarathi);
  }
  function suggest(latin,limit=3) {
    const prefix=String(latin||'').toLowerCase().trim();
    if(!/^[a-z]{2,40}$/.test(prefix))return [];
    const entries=[...Object.entries(custom),...Object.entries(dictionary)];
    const found=new Set();
    return entries.filter(([key,word])=>key.startsWith(prefix) && key!==prefix &&
       !found.has(word) && found.add(word)).slice(0,Math.max(0,Math.min(Number(limit)||3,5)))
      .map(([latin,marathi])=>({latin,marathi}));
  }
  const onlineCache=new Map();
  const onlineMiss=new Map();
  const tokenKeys=['dairyai_token','dairyai-collector-token','dairyai-v3-token'];
  let remoteConfigured=null, remoteStatusExpires=0, statusPending=null;
  async function canUseRemote(token){
    if(remoteConfigured!==null && Date.now()<remoteStatusExpires)return remoteConfigured;
    if(statusPending)return statusPending;
    statusPending=(async()=>{
      try{
        const result=await fetch('/api/v3/transliteration/status',{
          headers:{'Authorization':'Bearer '+token},cache:'no-store'});
        // A V372 backend has no status endpoint; allow its normal POST route.
        if(result.status===404)return true;
        if(!result.ok)return false;
        const body=await result.json();
        return body.configured===true;
      }catch(_){return false;}
    })();
    try{
      remoteConfigured=await statusPending;
      remoteStatusExpires=Date.now()+(remoteConfigured?60_000:5*60_000);
      return remoteConfigured;
    }finally{statusPending=null;}
  }
  async function suggestRemote(latin){
    const word=String(latin||'').toLowerCase().trim();
    if(!/^[a-z]{2,40}$/.test(word) || typeof fetch!=='function' || typeof sessionStorage==='undefined')return null;
    if(onlineCache.has(word))return onlineCache.get(word);
    if(onlineMiss.get(word)>Date.now())return null;
    let token='';try{for(const key of tokenKeys){token=sessionStorage.getItem(key)||'';if(token)break}}catch(_){return null}
    if(!token)return null;
    if(!await canUseRemote(token))return null; // Offline typing always remains available.
    try{
      const result=await fetch('/api/v3/transliteration/mr',{method:'POST',
        headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},
        body:JSON.stringify({text:word})});
      if(!result.ok){onlineMiss.set(word,Date.now()+60000);return null;}
      const answer=await result.json();
      if(typeof answer.marathi!=='string'||!(/^[\u0900-\u097f\s]{1,80}$/.test(answer.marathi)))return null;
      if(onlineCache.size>=200)onlineCache.delete(onlineCache.keys().next().value);
      onlineCache.set(word,answer.marathi);return answer.marathi;
    }catch(_){onlineMiss.set(word,Date.now()+30000);return null}
  }
  const api = Object.freeze({transliterate, wordToMarathi, learn, suggest, suggestRemote});
  if (typeof window !== 'undefined') window.DairyMarathiTyping = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof document === 'undefined' || !document.addEventListener) return;

  const activeWords = new WeakMap();
  let repaint=()=>{};
  // Every descriptive text field may use the same phonetic editor, not only
  // the AI helper. Never transliterate credentials, identifiers or bank data.
  // Bank and beneficiary names are human-readable Marathi text. Only actual
  // bank identifiers (IFSC, account numbers) must remain Latin/numeric.
  const excluded = /(?:phone|mobile|email|password|token|code|roll|ifsc|pan|aadhaar|account|amount|rate|price|number|quantity|identifier|username|login|otp|salaryMonth|salaryPaymentDate|serial|reference|device)/i;
  function inMarathiMode() {
    // Standalone Marathi-only screens have no language toggle, so a previous
    // English selection on the owner dashboard must not silently disable them.
    if (/^\/(platform-admin|onboarding|ecosystem)\//.test(location.pathname)) return true;

    try {
      const selected = localStorage.getItem('dairyai_language');
      if (selected) return selected === 'mr';
    } catch (_) { /* Browser privacy mode: use page language */ }
    return (document.documentElement.lang || '').toLowerCase().startsWith('mr');
  }
  function eligible(el) {
    if (!el || !el.matches || !el.matches('input,textarea') || el.disabled || el.readOnly ||
        el.dataset.marathiPhonetic === 'off' || ['numeric','decimal','tel'].includes(el.inputMode)) return false;
    const type=(el.getAttribute('type') || 'text').toLowerCase();
    // Never convert credentials or numeric/financial fields, even when toggled.
    if (!['text','search'].includes(type) && el.tagName !== 'TEXTAREA') return false;
    if (el.dataset.marathiPhonetic !== 'on' &&
        (excluded.test(el.id || '') || excluded.test(el.name || '') ||
        ['username','one-time-code','email','tel','cc-number'].includes(el.autocomplete))) return false;
    return el.dataset.marathiPhonetic==='on' || inMarathiMode();
  }
  function replace(el, start, end, content) {
    el.setRangeText(content, start, end, 'end');
    // Vanilla UI form/state handlers must see the new Devanagari value.
    el.dispatchEvent(new Event('input', {bubbles:true}));
  }
  document.addEventListener('beforeinput', event => {
    const el = event.target;
    if (!eligible(el) || event.isComposing || event.inputType !== 'insertText') return;
    if (!/^[A-Za-z]$/.test(event.data || '')) {
      const old=activeWords.get(el);
      if(old && el.selectionStart===old.end && el.selectionEnd===old.end &&
         /^[\s,.;]$/.test(event.data||'') && onlineCache.get(old.latin.toLowerCase()) &&
         !dictionary[old.latin.toLowerCase()] && !custom[old.latin.toLowerCase()]){
        const better=onlineCache.get(old.latin.toLowerCase());
        replace(el,old.start,old.end,better);
      }
      activeWords.delete(el); return;
    }
    if (el.selectionStart == null || el.selectionEnd == null) return;
    event.preventDefault();
    let current = activeWords.get(el);
    if (!current || el.selectionStart !== current.end || el.selectionEnd !== current.end) {
      current = {start:el.selectionStart,end:el.selectionEnd,latin:''};
    }
    const latin = current.latin + event.data;
    const devanagari = wordToMarathi(latin);
    replace(el, current.start, current.end, devanagari);
    activeWords.set(el, {start:current.start,end:current.start + devanagari.length,latin});
    if(typeof repaint==='function')repaint();
  }, true);
  document.addEventListener('keydown', event => {
    const el=event.target, item=activeWords.get(el);
    if (!item || !eligible(el)) return;
    if (event.key === 'Backspace' && el.selectionStart === item.end && el.selectionEnd === item.end) {
      event.preventDefault();
      const latin = item.latin.slice(0, -1);
      const word = latin ? wordToMarathi(latin) : '';
      replace(el, item.start, item.end, word);
      if (latin) activeWords.set(el, {start:item.start,end:item.start+word.length,latin});
      else activeWords.delete(el);
    } else if (['ArrowLeft','ArrowRight','Home','End','Delete','Enter','Tab','Escape'].includes(event.key)) {
      activeWords.delete(el);
    }
  }, true);
  document.addEventListener('paste', event => {
    const el=event.target;
    if (!eligible(el) || el.selectionStart == null || !event.clipboardData) return;
    const pasted=event.clipboardData.getData('text');
    if (!/[A-Za-z]/.test(pasted)) return;
    event.preventDefault();activeWords.delete(el);
    replace(el, el.selectionStart, el.selectionEnd, transliterate(pasted));
  }, true);
  // Some Android/Windows keyboards insert composed or autofilled text without
  // ordinary beforeinput keystrokes. Normalize only eligible Marathi fields
  // when editing completes; never change passwords, IFSC or numeric inputs.
  document.addEventListener('focusout', event => {
    const el=event.target;
    if(!eligible(el) || !/[a-z]/i.test(el.value||''))return;
    const converted=transliterate(el.value);
    if(converted!==el.value){el.value=converted;el.dispatchEvent(new Event('input',{bubbles:true}));}
    activeWords.delete(el);
  }, true);
  // Cross-page keyboard support for every modal, including feed corrections,
  // farmer editing, payroll setup, and platform onboarding. The spreadsheet
  // widgets already handle arrow keys, so use Ctrl+arrows inside forms only.
  document.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.isComposing || event.altKey) return;
    const target=event.target;
    const dialog=target?.closest?.('dialog[open]');
    if (!dialog || !target.matches?.('input,select,textarea')) return;
    const fields=[...dialog.querySelectorAll('input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled])')]
      .filter(n=>n.getClientRects().length && !n.readOnly);
    const index=fields.indexOf(target);
    if (index<0) return;
    if (event.ctrlKey && event.key.toLowerCase()==='s') {
      event.preventDefault();
      const action=dialog.querySelector('.dialog-foot .btn.primary,[type=submit]');
      if (action) action.click();
      else dialog.querySelector('form')?.requestSubmit?.();
      return;
    }
    let next=-1;
    if (event.ctrlKey && ['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(event.key))
      next=index+(['ArrowUp','ArrowLeft'].includes(event.key)?-1:1);
    else if (event.key==='Enter' && !event.ctrlKey && !event.shiftKey &&
             target.tagName!=='TEXTAREA' && target.type!=='submit') next=index+1;
    if (next>=0 && next<fields.length) {
      event.preventDefault();fields[next].focus();fields[next].select?.();
    }
  });
  // Small contextual toolbar: owners can switch to Latin for a single field
  // or correct an ambiguous Marathi spelling without changing application language.
  if (typeof document.createElement !== 'function') return;
  const toolbar=document.createElement('div');
  toolbar.id='dairyaiMarathiToolbar';
  // Contextual writing assistance lives in the field's normal layout.
  // Never float over numeric entry, search, submit actions or a native dialog.
  toolbar.style.cssText='position:static;grid-column:1/-1;flex-basis:100%;box-sizing:border-box;max-width:100%;display:flex;flex-wrap:wrap;gap:5px;align-items:center;background:#f1f6f2;border:1px solid #d5e3d8;border-radius:7px;padding:5px;font:13px system-ui,sans-serif';
  toolbar.hidden=true;toolbar.style.display='none';
  const toggle=document.createElement('button'),correct=document.createElement('button');
  for(const b of [toggle,correct]){b.type='button';b.style.cssText='border:0;border-radius:7px;padding:7px 9px;background:#e7f4e9;color:#125e3b;cursor:pointer';}
  const suggestions=document.createElement('span');
  suggestions.className='dairyai-marathi-suggestions';
  toolbar.append(toggle,correct,suggestions);
  (document.body||document.documentElement).appendChild(toolbar);
  let focused=null;
  const userMode=new WeakSet();
  let remoteTimer=0,remotePending='';
  function isTextCandidate(el){
    if(!el || !el.matches?.('input,textarea') || el.disabled || el.readOnly || el.dataset.marathiSuggestions==='off')return false;
    const type=(el.getAttribute('type')||'text').toLowerCase();
    if(el.tagName!=='TEXTAREA' && type!=='text')return false;
    if(['numeric','decimal','tel'].includes(el.inputMode)||
       /(?:search|roll|litres|litre|qty|fat|snf|credit)/i.test(el.id||'')||
       (el.dataset.marathiPhonetic==='off'&&!userMode.has(el)))return false;
    if(excluded.test(el.id||'')||excluded.test(el.name||'')||
       ['username','one-time-code','email','tel','cc-number'].includes(el.autocomplete))return false;
    return true;
  }
  repaint=function(){
    if(focused&&(!focused.isConnected||!isTextCandidate(focused)))focused=null;
    toolbar.hidden=!focused;
    toolbar.style.display=focused?'flex':'none';
    if(!focused){clearTimeout(remoteTimer);remotePending='';return;}
    const field=focused.closest('.field')||focused.closest('label')||focused;
    // Placing it after the field, rather than inside a label, avoids nested
    // interactive labels and keeps the controls inside native modal dialogs.
    if(field.nextElementSibling!==toolbar)field.after(toolbar);
    const mode=eligible(focused);
    toggle.textContent=mode?'अ · मराठी':'EN · English';
    toggle.title='Change typing mode for this field only';
    correct.textContent='शब्द सुधारा';
    correct.disabled=!mode || !(activeWords.get(focused)?.latin);
    correct.title='Correct the last transliterated word and remember this spelling on this device';
    suggestions.replaceChildren();
    const item=activeWords.get(focused);
    if(mode && item?.latin && /(?:name|farmer|owner|worker|village|gaon)/i.test(focused.id+' '+focused.name)){
      const word=item.latin.toLowerCase();
      const online=onlineCache.get(word);
      const choices=[...(online?[{marathi:online}]:[]),...suggest(word,3)]
        .filter((choice,index,all)=>all.findIndex(c=>c.marathi===choice.marathi)===index).slice(0,3);
      for(const candidate of choices){
        const button=document.createElement('button');button.type='button';
        button.textContent=candidate.marathi;button.title='या नावाची योग्य वर्तनी निवडा';
        button.dataset.suggestion=candidate.marathi;
        suggestions.append(button);
      }
      if(word.length>=3 && !online && (onlineMiss.get(word)||0)<Date.now() && remotePending!==word &&
         typeof navigator!=='undefined' && navigator.onLine!==false){
        clearTimeout(remoteTimer);remotePending=word;
        remoteTimer=setTimeout(()=>{const expected=word;
          suggestRemote(expected).then(()=>{
            if(remotePending===expected)remotePending='';
            if(focused && activeWords.get(focused)?.latin.toLowerCase()===expected)repaint();
          });
        },400);
      }
    }
  };
  toolbar.addEventListener('pointerdown',event=>event.preventDefault());
  toggle.addEventListener('click',()=>{
    if(!focused)return;
    userMode.add(focused);focused.dataset.marathiPhonetic=eligible(focused)?'off':'on';
    activeWords.delete(focused);repaint();focused.focus();
  });
  correct.addEventListener('click',()=>{
    const item=focused&&activeWords.get(focused);
    if(!item||!item.latin)return;
    const proposed=window.prompt(`Correct Marathi spelling of ${item.latin}:`,wordToMarathi(item.latin));
    if(proposed===null)return;
    if(!learn(item.latin,proposed)){window.alert('Enter Marathi (Devanagari) text only.');return;}
    replace(focused,item.start,item.end,wordToMarathi(item.latin));
    activeWords.set(focused,{...item,end:item.start+wordToMarathi(item.latin).length});
    focused.focus();repaint();
  });
  suggestions.addEventListener('click',event=>{
    const button=event.target.closest?.('[data-suggestion]');
    const item=focused&&activeWords.get(focused);
    if(!button||!item)return;
    if(learn(item.latin,button.dataset.suggestion)){
      replace(focused,item.start,item.end,button.dataset.suggestion);
      activeWords.delete(focused);focused.focus();repaint();
    }
  });
  document.addEventListener('focusin',event=>{
    if(toolbar.contains(event.target))return;
    focused=isTextCandidate(event.target)?event.target:null;
    repaint();
  });
  document.addEventListener('focusout',event=>{
    if(event.target!==focused&&!toolbar.contains(event.target))return;
    requestAnimationFrame(()=>{
      if(document.activeElement!==focused&&!toolbar.contains(document.activeElement)){
        focused=null;repaint();
      }
    });
  });
  document.addEventListener('input',event=>{
    if(event.target===focused)repaint();
  });
  if(typeof MutationObserver==='function')new MutationObserver(()=>{
    if(focused&&!focused.isConnected){focused=null;repaint();}
  }).observe(document.body||document.documentElement,{childList:true,subtree:true});
  document.addEventListener('focusin', event => {
    const el=event.target;
    if (eligible(el) && el.dataset.marathiPhonetic !== 'off' && !el.title) {
      el.title='Type using English keys → मराठी. Please check spelling before saving.';
    }
  });
})();
