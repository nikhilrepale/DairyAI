/* Spreadsheet navigation for owner's quality entry. Runs after app.js renders. */
(()=>{'use strict';document.addEventListener('keydown',e=>{
 const x=e.target;if(!x.matches('[data-fat],[data-snf]'))return;
 const items=[...document.querySelectorAll('.quality-entry')];const card=x.closest('.quality-entry');const row=items.indexOf(card);
 if(row<0)return;
 const col=x.hasAttribute('data-fat')?0:1;
 if(e.key==='F2'){x.dataset.caret='yes';return}
 if(e.key==='Escape'){delete x.dataset.caret;return}
 if(e.key==='Enter'){e.preventDefault();const submit=card.querySelector('[data-test]');submit?.click();return}
 if(!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)||x.dataset.caret==='yes')return;
 e.preventDefault();const r=Math.max(0,Math.min(items.length-1,row+(e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0)));
 const c=Math.max(0,Math.min(1,col+(e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0)));
 const next=items[r]?.querySelector(c?'[data-snf]':'[data-fat]');next?.focus();next?.select();
 });})();
