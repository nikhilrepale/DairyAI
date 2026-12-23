'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const app=fs.readFileSync('frontend/app.js','utf8');
const css=fs.readFileSync('frontend/owner-adaptive.css','utf8');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const t=(_mr,en)=>en;
test('fold only blank future days; keep past and today, records, drafts, queue and receipts',()=>{
 const termUI={mode:'farmer',showFuture:false};
 const c=vm.createContext({termUI,dairyDay:()=> '2026-12-21'});
 vm.runInContext(extract('function termDisplayRows','function termMarkActiveRow'),c);
 const rows=[{key:'past',day:'2026-12-20',locked:true},{key:'today',day:'2026-12-21'},
  {key:'future',day:'2026-12-22',locked:true},{key:'future2',day:'2026-12-22',locked:true},
  ...['record','draft','queue','ack'].map((k,i)=>({key:k,day:'2026-12-'+(23+i),locked:true,[k]:{}}))];
 const folded=c.termDisplayRows(rows);
 assert.equal(folded.futureDays,1);
 assert.equal(folded.rows.map(r=>r.key).join(','),'past,today,record,draft,queue,ack');
 assert.equal(c.termDisplayRows(rows,true).rows.length,rows.length);
 termUI.mode='day';assert.equal(c.termDisplayRows(rows).rows.length,rows.length);
});
test('keyboard navigation reveals target original input before moving focus',()=>{
 const doc={activeElement:null},rows=[];
 const body={querySelectorAll:()=>rows.filter(r=>r.classes.has('term-active-row'))};
 for(let i=0;i<3;i++){
  const classes=new Set(),r={classes,dataset:{termKey:String(i)},parentElement:body,classList:{add:x=>classes.add(x),remove:x=>classes.delete(x)}};
  r.input={closest:()=>r,focus:()=>{assert(classes.has('term-active-row'));doc.activeElement=r.input;}};
  rows.push(r);
 }
 doc.activeElement=rows[0].input;rows[0].classes.add('term-active-row');
 let footerUpdates=0;
 const c=vm.createContext({document:doc,termUI:{},window:{scrollY:0,scrollTo(){}},$:()=>null,termUpdateFooter:()=>footerUpdates++});vm.runInContext(extract('function termMarkActiveRow','function termPaintRows'),c);
 c.termFocusCell(rows[1].input);
 assert.equal(doc.activeElement,rows[1].input);assert.equal(body.querySelectorAll().length,1);
 assert.equal(rows[0].classes.size,0);assert.equal(rows[1].classes.size,1);assert.equal(footerUpdates,1);
 rows[2].input.disabled=true;c.termFocusCell(rows[2].input);assert.equal(doc.activeElement,rows[1].input);assert.equal(footerUpdates,1);
});
test('one save action; cached, incomplete and failed drafts remain visible',()=>{
 const nodes={'#termSaveNext':{},'#compactTermStatus':{}},termUI={drafts:new Map([['a',{key:'a',date:'2026-12-21'}]]),errors:new Map(),mode:'day',activeKey:'a',day:'2026-12-21'};
 const c=vm.createContext({termUI,state:{ledgerStart:'2026-12-21',ledgerEnd:'2026-12-31'},dairyDay:()=> '2026-12-21',termDraftComplete:()=>true,$:x=>nodes[x],t});
 vm.runInContext(extract('function termUpdateFooter','const termPriceTimers'),c);
 c.termUpdateFooter();assert.equal(nodes['#termSaveNext'].disabled,false);assert.equal(nodes['#compactTermStatus'].textContent,'');
 termUI.drafts.set('b',{key:'b',date:'2026-12-21'});termUI.cached=true;c.termUpdateFooter();assert.equal(nodes['#compactTermStatus'].textContent,'Other drafts saved on this phone · Cached data');
 termUI.errors.set('b',true);c.termUpdateFooter();assert.match(nodes['#compactTermStatus'].textContent,/need attention/);
 termUI.day='2026-12-22';c.termUpdateFooter();assert.match(nodes['#compactTermStatus'].textContent,/Future date · locked/);
});
test('single-row view is explicitly mobile-keyboard scoped; no input copies or new write route',()=>{
 assert.match(css,/@media\(max-width:720px\)[\s\S]*owner-term-edit \.compact-term-table tbody tr:not\(\.term-active-row\)\{display:none\}/);
 assert.match(app,/termUI.visible=new Map\(list.map/);
 assert.match(app,/termFocusCell\(next\)/);
 assert.match(app,/data-toggle-term-future/);
 assert.match(app,/ownerPendingLabel\(p\)/);
});
