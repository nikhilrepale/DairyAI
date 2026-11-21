/* DairyAI offline phonetic Marathi input.
 * Explicitly local/approximate: spellings must be checked before submitting.
 * Never converts numeric roll IDs, phones, banking fields or password inputs.
 */
(() => {
  'use strict';
  const dictionary = Object.freeze({
    nikhil:'निखिल', repale:'रेपाळे', ganesh:'गणेश', shankar:'शंकर', patil:'पाटील',
    pawar:'पवार', jadhav:'जाधव', deshmukh:'देशमुख', shinde:'शिंदे', kadam:'कदम',
    marathi:'मराठी', maharashtra:'महाराष्ट्र', gaon:'गाव', village:'गाव',
    pimpalgaon:'पिंपळगाव', ram:'राम', ramesh:'रमेश', suresh:'सुरेश',
    santosh:'संतोष', anand:'आनंद', sunita:'सुनीता', sonali:'सोनाली',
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
  function wordToMarathi(input) {
    if (!/^[a-z]+$/i.test(input)) return input;
    const original = input.toLowerCase();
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
  const api = Object.freeze({transliterate, wordToMarathi});
  if (typeof window !== 'undefined') window.DairyMarathiTyping = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof document === 'undefined' || !document.addEventListener) return;

  const activeWords = new WeakMap();
  // Every descriptive text field may use the same phonetic editor, not only
  // the AI helper. Never transliterate credentials, identifiers or bank data.
  const excluded = /(?:phone|mobile|email|password|token|code|roll|ifsc|pan|aadhaar|account|beneficiary|amount|rate|price|number|quantity|identifier|username|login|otp|salaryMonth|salaryPaymentDate|bank|serial|reference|device|otp)/i;
  function inMarathiMode() {
    try {
      const selected = localStorage.getItem('dairyai_language');
      if (selected) return selected === 'mr';
    } catch (_) { /* Browser privacy mode: use page language */ }
    return (document.documentElement.lang || '').toLowerCase().startsWith('mr');
  }
  function eligible(el) {
    if (!el || !el.matches || !el.matches('input,textarea') || el.disabled || el.readOnly ||
        el.dataset.marathiPhonetic === 'off') return false;
    if (el.dataset.marathiPhonetic !== 'on') {
      const type=(el.getAttribute('type') || 'text').toLowerCase();
      // Text and search are descriptive by default; phone/email/bank/IDs
      // and numeric inputs remain untouched even in Marathi UI.
      if (!['text','search'].includes(type) && el.tagName !== 'TEXTAREA') return false;
      if (excluded.test(el.id || '') || excluded.test(el.name || '') ||
          ['username','one-time-code','email','tel','cc-number'].includes(el.autocomplete)) return false;
    }
    return inMarathiMode();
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
  document.addEventListener('focusin', event => {
    const el=event.target;
    if (eligible(el) && el.dataset.marathiPhonetic !== 'off' && !el.title) {
      el.title='Type using English keys → मराठी. Please check spelling before saving.';
    }
  });
})();
